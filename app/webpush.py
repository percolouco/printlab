"""Notifications Web Push envoyées directement par PrintLab, sans Home Assistant.

Chaque appareil (iPhone avec PrintLab sur l'écran d'accueil, Android, navigateur de bureau) s'abonne depuis
Paramètres → Alertes. L'abonnement (endpoint + clés) est rangé dans la table push_subs. Les clés VAPID du
serveur sont créées au premier usage dans DATA_DIR/vapid_private.pem.

iOS (16.4 et plus) : seulement si PrintLab est ouvert depuis l'écran d'accueil, et l'autorisation doit être
demandée après un appui de l'utilisateur.
"""
import asyncio
import base64
import json
import os
import time

from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid01
from pywebpush import WebPushException, webpush

# « sub » obligatoire : adresse mailto: de contact de l'émetteur, transmise aux services de push.
# Apple refuse (BadJwtToken) un domaine invalide comme @localhost : garder un domaine réel ou réservé (example.com).
VAPID_SUB = os.environ.get("PUSH_CONTACT", "mailto:printlab@example.com")


class WebPush:
    def __init__(self, db, rows, data_dir):
        self.db, self.rows = db, rows
        self.key_file = data_dir / "vapid_private.pem"
        self._vapid = None
        db.execute("CREATE TABLE IF NOT EXISTS push_subs(endpoint TEXT PRIMARY KEY, sub TEXT NOT NULL, label TEXT, created REAL)")
        db.commit()

    # ---- clés du serveur ----
    def vapid(self):
        if self._vapid is None:
            if self.key_file.exists():
                self._vapid = Vapid01.from_file(str(self.key_file))
            else:
                v = Vapid01()
                v.generate_keys()
                v.save_key(str(self.key_file))
                self.key_file.chmod(0o600)
                self._vapid = v
        return self._vapid

    def public_key(self):
        raw = self.vapid().public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    # ---- abonnements ----
    def subscribe(self, sub, label=""):
        ep = str((sub or {}).get("endpoint") or "")
        keys = (sub or {}).get("keys") or {}
        if not ep.startswith("https://") or not keys.get("p256dh") or not keys.get("auth"):
            raise ValueError("Abonnement invalide")
        self.db.execute("INSERT INTO push_subs(endpoint,sub,label,created) VALUES(?,?,?,?) "
                        "ON CONFLICT(endpoint) DO UPDATE SET sub=excluded.sub,label=excluded.label",
                        (ep, json.dumps({"endpoint": ep, "keys": {"p256dh": keys["p256dh"], "auth": keys["auth"]}}), str(label)[:80], time.time()))
        self.db.commit()

    def unsubscribe(self, endpoint):
        self.db.execute("DELETE FROM push_subs WHERE endpoint=?", (str(endpoint),))
        self.db.commit()

    def count(self):
        return len(self.rows("SELECT endpoint FROM push_subs"))

    # ---- envoi ----
    def _send_one(self, sub, payload):
        try:
            webpush(subscription_info=sub, data=payload, vapid_private_key=self.vapid(),
                    vapid_claims={"sub": VAPID_SUB}, ttl=6 * 3600, timeout=10, headers={"Urgency": "high"})
            return None
        except WebPushException as e:
            code = getattr(e.response, "status_code", None)
            if code in (404, 410):            # abonnement expiré ou appli retirée de l'écran d'accueil
                return "gone"
            return f"HTTP {code}" if code else str(e)[:120]
        except Exception as e:
            return str(e)[:120]

    async def send(self, title, message, url="/", only=None):
        """Envoie à tous les appareils abonnés (ou au seul endpoint `only`). Renvoie la liste des erreurs."""
        subs = [json.loads(r["sub"]) for r in self.rows("SELECT sub FROM push_subs")]
        if only:
            subs = [s for s in subs if s["endpoint"] == only]
        payload = json.dumps({"title": title, "body": message, "url": url})
        errs = []
        for sub in subs:
            err = await asyncio.to_thread(self._send_one, sub, payload)
            if err == "gone":
                self.unsubscribe(sub["endpoint"])
            elif err:
                errs.append(f"push : {err}")
        return errs
