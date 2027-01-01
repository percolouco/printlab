"""Catalogue de la boutique : propositions de modèles 3D → validation → fiche produit WooCommerce.

Chaîne :
  1. une proposition arrive (veille du soir ou ajout manuel) : `propose()` lit le modèle sur Thingiverse
     (licence, auteur, remix, photo) ;
  2. Valider : `process()` (tâche de fond) revérifie la licence et en garde une preuve datée, télécharge les fichiers,
     les découpe avec Orca pour chaque matière en stock (grammes et temps réels), calcule le prix de revient
     et crée la fiche produit en **brouillon** dans WooCommerce, crédit de l'auteur compris ;
  3. Refuser : la proposition est archivée et ne revient plus.

Cloudflare protège Thingiverse (API, CDN) : les requêtes passent avec les cookies obtenus par FlareSolverr
(variable FLARESOLVERR_URL). Rien n'est jamais envoyé à l'imprimante.
"""
import hashlib
import io
import json
import math
import os
import re
import threading
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import httpx
from curl_cffi import requests as creq
from PIL import Image

from . import db

DATA = db.DATA_DIR / "catalogue"
FLARE = os.environ.get("FLARESOLVERR_URL", "").rstrip("/")
TV_TOKEN = os.environ.get("THINGIVERSE_TOKEN", "").strip()
WOO_URL = os.environ.get("WOO_URL", "").rstrip("/")
WOO_KEY, WOO_SECRET = os.environ.get("WOO_KEY", ""), os.environ.get("WOO_SECRET", "")
WP_USER, WP_PASS = os.environ.get("WP_USER", ""), os.environ.get("WP_APP_PASSWORD", "")
SELF = "http://127.0.0.1:8000"
API_TOKEN = os.environ.get("API_TOKEN", "")
PRINTABLE = {".stl", ".3mf", ".obj", ".step", ".stp"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS cat_items(
  id INTEGER PRIMARY KEY, source TEXT NOT NULL, source_id TEXT NOT NULL, url TEXT, title TEXT, name_fr TEXT, pitch TEXT,
  author TEXT, author_url TEXT, licence TEXT, verdict TEXT, remix_of TEXT, image TEXT, likes INTEGER, downloads INTEGER,
  category_id INTEGER, decor INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'proposed', step TEXT, error TEXT,
  proposed_at TEXT, decided_at TEXT, files TEXT, stats TEXT, prices TEXT, wc_id INTEGER, wc_status TEXT, note TEXT,
  UNIQUE(source, source_id));
"""

# Réglages du calcul (modifiables dans Paramètres de la page Boutique). Méthode : feuille de devis de CNC Kitchen
# (github.com/CNCKitchen/3D-Printing-costs) : matière + électricité + usure + préparation/finition + consommables,
# majorés du taux d'échec, puis multipliés par la marge.
COST_DEFAULTS = {
    "kwh_price": None,        # €/kWh ; None = moyenne mesurée sur les impressions (compteur Home Assistant)
    "printer_kw": None,       # puissance moyenne ; None = moyenne mesurée
    "wear_h": 0.30,           # usure / amortissement / entretien €/h (Max 4 ~ 800 € sur 3 000 h + pièces)
    "hourly": 15.0,           # ton temps, €/h
    "prep_min": 5,            # préparation : découpe, plateau, lancement
    "post_min": 5,            # finition : retrait, supports, contrôle
    "pack_min": 5,            # emballage
    "consumables": 0.20,      # colle, alcool, buse…
    "packaging": 0.60,        # carton / enveloppe, papier
    "packaging_g": 60,        # poids de l'emballage, pour le poids d'expédition
    "purge_pct": 5,           # purge, jupe, ratés de début
    "fail_pct": 10,           # taux d'échec
    "markup": 2.5,            # marge appliquée au coût
    "markup_labour": 0,       # 0 = ton temps est payé au taux horaire sans être multiplié par la marge ; 1 = marge sur tout (CNC Kitchen)
    "vat_pct": 20,
    "stripe_pct": 1.5, "stripe_fixed": 0.25,
    "round_to": 0.90,         # prix TTC arrondis à x,90
    "default_kg": {"PLA": 20, "PLA+": 22, "PETG": 22, "ABS": 22, "ASA": 25, "TPU": 30, "PC": 35},
}
# matière PrintLab → profil Orca pour la Max 4
ORCA_FIL = {"PLA": "Generic PLA @Qidi X-Max 4 0.4 nozzle", "PLA+": "Generic PLA+ @Qidi X-Max 4 0.4 nozzle",
            "PETG": "Generic PETG @Qidi X-Max 4 0.4 nozzle", "ABS": "Generic ABS @Qidi X-Max 4 0.4 nozzle",
            "ASA": "Generic ASA @System", "PC": "Generic PC @Qidi X-Max 4 0.4 nozzle", "TPU": "Generic TPU 95A @Qidi X-Max 4 0.4 nozzle"}
DECOR_NOTICE = ("<p><em>Objet décoratif, ce n'est pas un jouet. Ne pas laisser à la portée des enfants de moins de 36 mois : "
                "petites pièces, risque d'étouffement. Ne pas mettre à la bouche.</em></p>")

_lock = threading.Lock()


def conn():
    c = db.connect()
    c.executescript(SCHEMA)
    return c


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------- Cloudflare (FlareSolverr) ----------

class CF:
    """Cookies Cloudflare par hôte, obtenus via FlareSolverr et réutilisés ~20 min avec le même User-Agent."""
    def __init__(self):
        self.jar, self.ua = {}, "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/156.0.0.0 Safari/537.36"

    def _solve(self, url):
        if not FLARE:
            raise RuntimeError("FlareSolverr non configuré (variable FLARESOLVERR_URL)")
        r = httpx.post(FLARE + "/v1", json={"cmd": "request.get", "url": url, "maxTimeout": 60000}, timeout=90)
        sol = r.json().get("solution") or {}
        if not sol:
            raise RuntimeError("FlareSolverr : " + r.json().get("message", "échec"))
        self.ua = sol.get("userAgent") or self.ua
        self.jar[urlparse(url).hostname] = ({c["name"]: c["value"] for c in sol.get("cookies", [])}, time.time())

    def get(self, url, headers=None, **kw):
        """Empreinte TLS de Chrome (curl_cffi) : suffit pour l'API et le CDN de Thingiverse. En cas de défi JavaScript
        (403), on passe par FlareSolverr et on rejoue la requête avec ses cookies et son User-Agent."""
        host = urlparse(url).hostname
        r = None
        for attempt in (0, 1):
            ck, t = self.jar.get(host, ({}, 0))
            if attempt:
                self._solve(f"https://{host}/" if host.startswith("api.") else url)
                ck, _ = self.jar[host]
            h = dict(headers or {})
            if ck:
                h["User-Agent"] = self.ua
            r = creq.get(url, headers=h, cookies=ck or None, impersonate="chrome", timeout=60, allow_redirects=True, **kw)
            if r.status_code != 403 or not FLARE:
                return r
        return r


cf = CF()


def tv(path):
    if not TV_TOKEN:
        raise RuntimeError("Jeton Thingiverse absent (THINGIVERSE_TOKEN)")
    r = cf.get("https://api.thingiverse.com/" + path.lstrip("/"), headers={"Authorization": "Bearer " + TV_TOKEN})
    r.raise_for_status()
    return r.json()


def tv_search(q, limit=24):
    d = tv(f"search/{q}?type=things&per_page={limit}&sort=relevant")
    return [{"title": h["name"], "url": h["public_url"], "image": h.get("preview_image") or h.get("thumbnail"),
             "author": (h.get("creator") or {}).get("name"), "likes": h.get("like_count"), "downloads": None} for h in d.get("hits", [])]


# ---------- licences ----------

def licence_verdict(lic, is_remix=False, ancestors_lic=()):
    """OUI = revente des impressions permise ; NON = clause non commerciale ; A_VERIFIER sinon."""
    s = (lic or "").lower()
    if "non-commercial" in s or "noncommercial" in s or "non commercial" in s:
        return "NON"
    ok = any(k in s for k in ("attribution", "public domain", "gnu", "gpl", "bsd", "cc0", "creative commons - public"))
    if not ok:
        return "A_VERIFIER"
    if any(licence_verdict(a) == "NON" for a in ancestors_lic):
        return "NON"           # remix d'un modèle NC : la licence affichée ne suffit pas
    return "A_VERIFIER" if is_remix and not ancestors_lic else "OUI"


def licence_verdict_any(lic, is_remix=False, ancestors_lic=()):
    """Comme licence_verdict, avec les licences maison des sites : la « Standard Digital File License » de MakerWorld
    (et ses variantes exclusives) interdit la vente des impressions ; un parent de remix inconnu impose une vérification."""
    s = (lic or "").lower()
    if "standard digital file" in s or "exclusive" in s:
        return "NON"
    v = licence_verdict(lic, is_remix, [a for a in ancestors_lic if a != "?"])
    if v == "OUI" and "?" in ancestors_lic:
        return "A_VERIFIER"
    return v


def thing_info(tid):
    d = tv(f"things/{int(tid)}")
    anc = d.get("ancestors") or []
    anc_lic = []
    for a in anc[:5]:
        try:
            anc_lic.append(tv(f"things/{int(a['id'])}").get("license") or "")
        except Exception:
            anc_lic.append("?")
    creator = d.get("creator") or {}
    img = (d.get("default_image") or {}).get("url") or d.get("thumbnail")
    return d, {
        "url": d.get("public_url"), "title": d.get("name"), "author": creator.get("name"), "author_url": creator.get("public_url"),
        "licence": d.get("license"), "verdict": licence_verdict_any(d.get("license"), bool(d.get("is_derivative")), anc_lic),
        "remix_of": ", ".join(f"{a.get('name')} ({a.get('public_url')}, {l})" for a, l in zip(anc, anc_lic)) or None,
        "image": img, "likes": d.get("like_count"), "downloads": d.get("download_count")}


# ---------- Printables et MakerWorld ----------
# Perco se connecte à ces sites avec Google : on réutilise les cookies de session de son navigateur, exportés au
# format cookies.txt dans DATA_DIR/secrets/{printables,makerworld}.txt (lecture seule pour l'appli). Ils ne servent
# qu'à télécharger les fichiers des modèles validés ; la lecture des fiches et des licences est publique.

SECRETS = db.DATA_DIR / "secrets"
PR_API = "https://api.printables.com/graphql/"
MW_API = "https://makerworld.com/api/v1/"


def session_cookies(site):
    f = SECRETS / f"{site}.txt"
    out = {}
    if f.exists():
        for line in f.read_text(errors="replace").splitlines():
            line = line.replace("#HttpOnly_", "", 1)
            p = line.split("\t")
            if len(p) >= 7 and not line.startswith("#"):
                out[p[5]] = (p[6], int(p[4] or 0))
    return out


def _jwt_exp(tok):
    """Échéance (epoch) d'un jeton JWT, lue dans sa charge utile (sans vérifier la signature)."""
    try:
        import base64
        pl = tok.split(".")[1]
        return int(float(json.loads(base64.urlsafe_b64decode(pl + "=" * (-len(pl) % 4))).get("exp") or 0))
    except Exception:
        return 0


def sessions_status():
    """Échéance des sessions Printables / MakerWorld (pour la page Boutique). Pour Printables, c'est le jeton de
    renouvellement qui compte : le jeton d'accès (1 h) est renouvelé automatiquement."""
    st = {}
    for site, key in (("printables", "auth.refresh_token"), ("makerworld", "token")):
        v = session_cookies(site).get(key)
        exp = (_jwt_exp(v[0]) or v[1]) if v else None
        st[site] = {"ok": bool(v) and (not exp or exp > time.time()), "expires": exp}
    return st


_pr_lock = threading.Lock()


def _printables_refresh():
    """Nouveau jeton d'accès Printables à partir du jeton de renouvellement (GET /auth/refresh, qui renvoie aussi un
    nouveau jeton de renouvellement) ; les cookies sont réécrits dans le fichier de session."""
    f = SECRETS / "printables.txt"
    ck = session_cookies("printables")
    rt = ck.get("auth.refresh_token")
    if not rt:
        raise RuntimeError(f"Session Printables expirée et pas de jeton de renouvellement (auth.refresh_token) dans {f}")
    r = creq.get("https://www.printables.com/auth/refresh", cookies={"auth.refresh_token": rt[0]}, impersonate="chrome",
                 timeout=30, allow_redirects=False)
    jar = {c.name: (c.value, c.path) for c in r.cookies.jar if c.name.startswith("auth.")}
    if "auth.access_token" not in jar:
        raise RuntimeError(f"Renouvellement de la session Printables refusé ({r.status_code}) : réexporte les cookies")
    keep = [l for l in f.read_text().splitlines() if len(l.split("\t")) >= 7 and l.replace("#HttpOnly_", "").split("\t")[5] not in jar
            and not l.startswith("# ")]
    new = [f".printables.com\tTRUE\t{p or '/'}\tTRUE\t{_jwt_exp(v) or int(time.time()) + 3600}\t{k}\t{v}" for k, (v, p) in jar.items()]
    tmp = f.with_suffix(".tmp")
    tmp.write_text("# Netscape HTTP Cookie File\n" + "\n".join(keep + new) + "\n")
    tmp.chmod(0o600)
    tmp.replace(f)
    return jar["auth.access_token"][0]


def _session_token(site, key):
    v = session_cookies(site).get(key)
    if site == "printables":
        with _pr_lock:
            v = session_cookies(site).get(key)
            if not v or (_jwt_exp(v[0]) or v[1]) < time.time() + 120:
                return _printables_refresh()
            return v[0]
    if not v:
        raise RuntimeError(f"Pas de session {site} : exporte les cookies du site (cookies.txt) dans {SECRETS}/{site}.txt")
    exp = _jwt_exp(v[0]) or v[1]
    if exp and exp < time.time():
        raise RuntimeError(f"Session {site} expirée le {datetime.fromtimestamp(exp):%d/%m/%Y %H:%M} : réexporte les cookies")
    return v[0]


def pr_gql(query, variables=None, auth=False):
    h = {"Authorization": "Bearer " + _session_token("printables", "auth.access_token")} if auth else {}
    r = creq.post(PR_API, json={"query": query, "variables": variables or {}}, headers=h, impersonate="chrome", timeout=60)
    r.raise_for_status()
    d = r.json()
    if d.get("errors"):
        raise RuntimeError("Printables : " + "; ".join(e.get("message", "") for e in d["errors"])[:300])
    return d["data"]


def mw_get(path, auth=False):
    h = {"Authorization": "Bearer " + _session_token("makerworld", "token")} if auth else {}
    r = creq.get(MW_API + path.lstrip("/"), headers=h, impersonate="chrome", timeout=60)
    r.raise_for_status()
    return r.json()


def _tv_licence_of(url):
    m = re.search(r"thing:(\d+)", url or "")
    if not m:
        return "?"
    try:
        return tv(f"things/{m.group(1)}").get("license") or "?"
    except Exception:
        return "?"


PR_FIELDS = """id name slug license{ name abbreviation } user{ publicUsername handle } likesCount downloadCount
               image{ filePath } remixParents{ url parentPrint{ id name slug license{ name } } }"""


def printables_info(pid):
    d = pr_gql(f"query M($id: ID!){{ print(id:$id){{ {PR_FIELDS} }} }}", {"id": str(pid)})["print"]
    if not d:
        raise RuntimeError(f"Modèle Printables {pid} introuvable")
    anc, anc_lic = [], []
    for p in d.get("remixParents") or []:
        pp = p.get("parentPrint")
        if pp:
            anc.append((pp["name"], f"https://www.printables.com/model/{pp['id']}-{pp['slug']}"))
            anc_lic.append((pp.get("license") or {}).get("name") or "?")
        else:
            anc.append((p.get("url"), p.get("url")))
            anc_lic.append(_tv_licence_of(p.get("url")))
    lic = (d.get("license") or {}).get("name")
    user = d.get("user") or {}
    img = d.get("image") or {}
    return d, {
        "url": f"https://www.printables.com/model/{d['id']}-{d['slug']}", "title": d["name"], "author": user.get("publicUsername"),
        "author_url": f"https://www.printables.com/@{user.get('handle')}" if user.get("handle") else None,
        "licence": lic, "verdict": licence_verdict_any(lic, bool(anc), anc_lic),
        "remix_of": ", ".join(f"{n} ({u}, {l})" for (n, u), l in zip(anc, anc_lic)) or None,
        "image": "https://media.printables.com/" + img["filePath"] if img.get("filePath") else None,
        "likes": d.get("likesCount"), "downloads": d.get("downloadCount")}


def _mw_licence(lic):
    """Licences MakerWorld (« BY-NC-SA », « CC0 », « Standard Digital File License »…) → libellé type Thingiverse."""
    s = (lic or "").strip()
    u = s.upper()
    if u.startswith("BY") or u.startswith("CC-BY") or u.startswith("CC BY"):
        parts = [x for x in re.split(r"[-\s]+", u.replace("CC", "")) if x]
        lab = "Creative Commons - Attribution"
        if "NC" in parts:
            lab += " - Non-Commercial"
        if "SA" in parts:
            lab += " - Share Alike"
        if "ND" in parts:
            lab += " - No Derivatives"
        return lab
    if u in ("CC0", "CC-0", "PUBLIC DOMAIN"):
        return "Creative Commons - Public Domain Dedication"
    return s


def makerworld_info(did):
    d = mw_get(f"design-service/design/{int(did)}")
    origins = d.get("originals") or []
    anc, anc_lic = [], []
    for o in origins[:5]:
        oid = o.get("id") or o.get("designId") if isinstance(o, dict) else None
        try:
            od = mw_get(f"design-service/design/{int(oid)}") if oid else {}
            anc.append((od.get("title") or str(oid), f"https://makerworld.com/models/{oid}"))
            anc_lic.append(_mw_licence(od.get("license")) or "?")
        except Exception:
            anc.append((str(oid), None)); anc_lic.append("?")
    lic = _mw_licence(d.get("license"))
    cr = d.get("designCreator") or {}
    return d, {
        "url": f"https://makerworld.com/models/{d['id']}", "title": d.get("title"), "author": cr.get("name"),
        "author_url": f"https://makerworld.com/@{cr.get('handle')}" if cr.get("handle") else None,
        "licence": lic, "verdict": licence_verdict_any(lic, bool(origins), anc_lic),
        "remix_of": ", ".join(f"{n} ({u}, {l})" for (n, u), l in zip(anc, anc_lic)) or None,
        "image": d.get("coverUrl"), "likes": d.get("likeCount"), "downloads": d.get("downloadCount")}


def parse_model_url(url):
    """Lien d'un modèle → (source, identifiant)."""
    u = (url or "").strip()
    for src, pat in (("thingiverse", r"thingiverse\.com/thing:(\d+)"), ("printables", r"printables\.com/(?:[a-z]{2}/)?model/(\d+)"),
                     ("makerworld", r"makerworld\.com/(?:[a-z]{2}/)?models/(\d+)")):
        m = re.search(pat, u)
        if m:
            return src, m.group(1)
    return None, None


SOURCES = {"thingiverse": thing_info, "printables": printables_info, "makerworld": makerworld_info}


def model_info(source, sid):
    if source not in SOURCES:
        raise ValueError(f"Source inconnue : {source}")
    return SOURCES[source](sid)


def download_files(source, sid, raw, dest: Path):
    """Télécharge les fichiers imprimables du modèle dans dest ; renvoie la liste des fichiers."""
    out = []

    def keep(name, fetch):
        if Path(name).suffix.lower() not in PRINTABLE:
            return
        dst = dest / _safe(name)
        if not dst.exists():
            dst.write_bytes(fetch())
        out.append({"name": dst.name, "size": dst.stat().st_size, "use": True})

    if source == "thingiverse":
        for f in tv(f"things/{int(sid)}/files"):
            def fetch(f=f):
                r = cf.get(f.get("direct_url") or f["download_url"], headers={"Authorization": "Bearer " + TV_TOKEN})
                r.raise_for_status()
                return r.content
            keep(f["name"], fetch)
    elif source == "printables":
        d = pr_gql("query F($id: ID!){ print(id:$id){ stls{ id name } } }", {"id": str(sid)})["print"]
        q = ("mutation G($id: ID!, $printId: ID!, $fileType: DownloadFileTypeEnum!, $source: DownloadSourceEnum!){ "
             "getDownloadLink(id:$id, printId:$printId, fileType:$fileType, source:$source){ ok errors{ messages } output{ link } } }")
        for f in d.get("stls") or []:
            def fetch(f=f):
                g = pr_gql(q, {"id": f["id"], "printId": str(sid), "fileType": "stl", "source": "model_detail"}, auth=True)["getDownloadLink"]
                if not g.get("ok"):
                    raise RuntimeError("Printables refuse le téléchargement : " + json.dumps(g.get("errors"))[:200])
                r = creq.get(g["output"]["link"], impersonate="chrome", timeout=120)
                r.raise_for_status()
                return r.content
            keep(f["name"], fetch)
    elif source == "makerworld":
        # un fichier .3mf par « profil d'impression » publié : on prend le plus téléchargé (ou celui par défaut)
        inst = sorted(raw.get("instances") or [], key=lambda i: (i.get("id") != raw.get("defaultInstanceId"), -(i.get("downloadCount") or 0)))
        if inst:
            j = mw_get(f"design-service/instance/{inst[0]['id']}/f3mf?type=download", auth=True)

            def fetch():
                r = creq.get(j["url"], impersonate="chrome", timeout=180)
                r.raise_for_status()
                return r.content
            keep(j.get("name") or f"makerworld-{sid}.3mf", fetch)
    # un STEP publié à côté d'un STL / 3MF est la même pièce en version CAO : on ne le découpe pas (sinon poids doublé)
    if any(Path(f["name"]).suffix.lower() in (".stl", ".3mf", ".obj") for f in out):
        for f in out:
            if Path(f["name"]).suffix.lower() in (".step", ".stp"):
                f["use"] = False
    return out


def propose(source, source_id, name_fr=None, pitch=None, category_id=None, decor=False, note=None):
    _, info = model_info(source, source_id)
    c = conn()
    try:
        old = c.execute("SELECT id,status FROM cat_items WHERE source=? AND source_id=?", (source, str(source_id))).fetchone()
        if old:
            return {"id": old["id"], "status": old["status"], "duplicate": True}
        cur = c.execute("""INSERT INTO cat_items(source,source_id,url,title,name_fr,pitch,author,author_url,licence,verdict,remix_of,image,
                           likes,downloads,category_id,decor,status,proposed_at,note) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (source, str(source_id), info["url"], info["title"], name_fr, pitch, info["author"], info["author_url"], info["licence"],
                         info["verdict"], info["remix_of"], info["image"], info["likes"], info["downloads"], category_id, int(bool(decor)),
                         "proposed" if info["verdict"] != "NON" else "rejected", now(), note))
        c.commit()
        save_image(cur.lastrowid, info["image"])
        return {"id": cur.lastrowid, "verdict": info["verdict"]}
    finally:
        c.close()


def save_image(iid, url):
    """Photo gardée localement : le CDN de Thingiverse refuse souvent l'affichage direct."""
    if not url:
        return
    try:
        r = cf.get(url)
        # le CDN de MakerWorld sert ses photos en application/octet-stream : c'est PIL qui juge si c'est une image
        if r.status_code == 200 and len(r.content) > 500:
            d = DATA / str(iid)
            d.mkdir(parents=True, exist_ok=True)
            im = Image.open(io.BytesIO(r.content))       # le CDN renvoie souvent du WebP : tout est converti en JPEG
            im.thumbnail((1600, 1600))
            im.convert("RGB").save(d / "image.jpg", "JPEG", quality=88)
    except Exception:
        traceback.print_exc()


# ---------- calcul du prix ----------

def cost_params(settings_value):
    p = dict(COST_DEFAULTS)
    p.update({k: v for k, v in (settings_value or {}).items() if k in COST_DEFAULTS and v not in ("",)})
    return p


def measured_power():
    """Puissance moyenne (kW) et prix du kWh mesurés sur les impressions suivies (Home Assistant)."""
    c = conn()
    try:
        kwh = eur = h = 0.0
        for r in c.execute("SELECT started,ended,meta FROM tracks WHERE meta LIKE '%kwh%' ORDER BY id DESC LIMIT 200"):
            try:
                el = json.loads(r["meta"]).get("elec") or {}
            except Exception:
                continue
            dur = ((r["ended"] or 0) - (r["started"] or 0)) / 3600
            if dur > 0.25 and el.get("kwh"):
                kwh += el["kwh"]; eur += el.get("eur") or 0; h += dur
        return {"kw": round(kwh / h, 3) if h else None, "kwh_price": round(eur / kwh, 4) if kwh and eur else None, "hours": round(h, 1)}
    finally:
        c.close()


def material_prices(p):
    """€/kg par matière, d'après les bobines actives (prix payé / poids), sinon le prix par défaut."""
    c = conn()
    try:
        out, stock = {}, {}
        for r in c.execute("""SELECT f.material m, s.price sp, s.initial_weight w, f.price fp, f.weight fw,
                              COALESCE(s.initial_weight,f.weight,1000)-s.used_weight AS rest, f.color_hex hex, f.name name, s.id sid
                              FROM spools s JOIN filaments f ON f.id=s.filament_id WHERE s.archived=0"""):
            m = (r["m"] or "").upper().strip()
            if not m:
                continue
            price, w = (r["sp"], r["w"]) if r["sp"] else (r["fp"], r["fw"])
            if price and w:
                out.setdefault(m, []).append(price / w * 1000)
            stock.setdefault(m, []).append({"spool": r["sid"], "name": r["name"], "hex": r["hex"], "rest": round(r["rest"] or 0)})
        kg = {m: round(sum(v) / len(v), 2) for m, v in out.items()}
        for m, v in p["default_kg"].items():
            kg.setdefault(m.upper(), v)
        return kg, stock
    finally:
        c.close()


def price_for(grams, hours, eur_kg, p, power):
    kw = p["printer_kw"] or power.get("kw") or 0.27
    kwh = p["kwh_price"] or power.get("kwh_price") or 0.20
    parts = {
        "matiere": grams / 1000 * eur_kg * (1 + p["purge_pct"] / 100),
        "electricite": hours * kw * kwh,
        "usure": hours * p["wear_h"],
        "main_oeuvre": (p["prep_min"] + p["post_min"] + p["pack_min"]) / 60 * p["hourly"],
        "consommables": p["consumables"] + p["packaging"],
    }
    sub = sum(parts.values())
    fail = 1 + p["fail_pct"] / 100
    with_fail = sub * fail
    ht = with_fail * p["markup"] if p["markup_labour"] else (sub - parts["main_oeuvre"]) * fail * p["markup"] + parts["main_oeuvre"] * fail
    ttc = ht * (1 + p["vat_pct"] / 100)
    ttc = (ttc + p["stripe_fixed"]) / (1 - p["stripe_pct"] / 100)        # frais Stripe répercutés
    r = p["round_to"]
    final = math.floor(ttc) + r if ttc - math.floor(ttc) <= r else math.floor(ttc) + 1 + r
    return {"parts": {k: round(v, 2) for k, v in parts.items()}, "cost": round(with_fail, 2), "ht": round(ht, 2),
            "ttc_calc": round(ttc, 2), "ttc": round(final, 2), "margin_eur": round(final / (1 + p["vat_pct"] / 100) - with_fail
                                                                                  - (final * p["stripe_pct"] / 100 + p["stripe_fixed"]), 2)}


def compute_prices(stats, p):
    """stats = {matière: {g, s}} → prix par matière."""
    power = measured_power()
    kg, _ = material_prices(p)
    return {m: {"g": round(s["g"], 1), "h": round(s["s"] / 3600, 2), "eur_kg": kg.get(m, 22), **price_for(s["g"], s["s"] / 3600, kg.get(m, 22), p, power)}
            for m, s in stats.items() if s.get("g")}


# ---------- traitement d'une validation ----------

def _set(c, iid, **kw):
    c.execute(f"UPDATE cat_items SET {', '.join(k + '=?' for k in kw)} WHERE id=?", (*kw.values(), iid))
    c.commit()


def _safe(name):
    return re.sub(r"[^\w.\- ]+", "_", name)[:120]


def _self(method, path, **kw):
    return httpx.request(method, SELF + path, headers={"Authorization": "Bearer " + API_TOKEN}, timeout=900, **kw)


def _seconds(t):
    """« 1h 2m 3s » / « 1d 2h 3m » → secondes."""
    mult = {"d": 86400, "h": 3600, "m": 60, "s": 1}
    return sum(int(n) * mult[u] for n, u in re.findall(r"(\d+)\s*([dhms])", t or ""))


def slice_file(path: Path, material):
    with open(path, "rb") as f:
        r = _self("POST", "/slicer/api/models", files={"file": (path.name, f)})
    if r.status_code != 200:
        raise RuntimeError(f"import de {path.name} : {r.text[:200]}")
    up = r.json()
    mid = up["id"]
    r = _self("POST", "/slicer/api/agent/slice", json={"model_ids": [mid], "filaments": [ORCA_FIL.get(material, ORCA_FIL["PLA"])], "start": False})
    if r.status_code != 200:
        raise RuntimeError(f"découpe de {path.name} en {material} : {r.text[:200]}")
    st = r.json().get("stats") or {}
    g = st.get("total_g") or (st.get("filament_g") or [0])[0]
    sizes = [o.get("size") for o in up.get("objects") or [] if o.get("size")]
    return {"g": float(g or 0), "s": _seconds(st.get("time")), "model_id": mid, "size": sizes[0] if len(sizes) == 1 else None}


def process(iid, settings_value, materials=None):
    """Tâche de fond lancée par « Valider »."""
    with _lock:
        c = conn()
        try:
            it = dict(c.execute("SELECT * FROM cat_items WHERE id=?", (iid,)).fetchone())
            d = DATA / str(iid)
            (d / "files").mkdir(parents=True, exist_ok=True)
            _set(c, iid, status="processing", step="Vérification de la licence", error=None, decided_at=now())
            raw, info = model_info(it["source"], it["source_id"])
            proof = d / f"licence-{datetime.now():%Y%m%d-%H%M%S}.json"
            blob = json.dumps({"checked_at": now(), "url": info["url"], "licence": info["licence"], "verdict": info["verdict"],
                               "remix_of": info["remix_of"], "author": info["author"], "api": raw}, ensure_ascii=False, indent=1)
            proof.write_text(blob)
            (d / (proof.name + ".sha256")).write_text(hashlib.sha256(blob.encode()).hexdigest() + "\n")
            _set(c, iid, licence=info["licence"], verdict=info["verdict"], remix_of=info["remix_of"])
            if info["verdict"] == "NON":
                raise RuntimeError(f"Licence non commerciale : {info['licence']}")

            _set(c, iid, step="Téléchargement des fichiers")
            files = download_files(it["source"], it["source_id"], raw, d / "files")
            if not files:
                raise RuntimeError("Aucun fichier imprimable (STL / 3MF / STEP) dans ce modèle")
            if not (d / "image.jpg").exists():
                save_image(iid, info["image"])
            _set(c, iid, files=json.dumps(files))
            run_slices(c, iid, settings_value, materials)
            _set(c, iid, step="Création de la fiche produit")
            woo_sync(c, iid, settings_value)
            _set(c, iid, status="draft", step=None)
        except Exception as e:
            _set(c, iid, status="error", step=None, error=f"{type(e).__name__}: {e}"[:600])
            traceback.print_exc()
        finally:
            c.close()


def run_slices(c, iid, settings_value, materials=None):
    p = cost_params(settings_value)
    it = dict(c.execute("SELECT * FROM cat_items WHERE id=?", (iid,)).fetchone())
    files = json.loads(it["files"] or "[]")
    _, stock = material_prices(p)
    mats = materials or [m for m in ("PLA", "PETG", "ABS", "ASA", "PLA+") if any(s["rest"] > 150 for s in stock.get(m, []))] or ["PLA"]
    stats = {}
    for m in mats:
        tot = {"g": 0.0, "s": 0, "per_file": {}}
        for f in files:
            if not f.get("use", True):
                continue
            _set(c, iid, step=f"Découpe {f['name']} en {m}")
            r = slice_file(DATA / str(iid) / "files" / f["name"], m)
            tot["g"] += r["g"]; tot["s"] += r["s"]; tot["per_file"][f["name"]] = {"g": r["g"], "s": r["s"], "size": r["size"]}
        stats[m] = tot
    _set(c, iid, stats=json.dumps(stats), prices=json.dumps(compute_prices(stats, p)), step=None)


# ---------- WooCommerce ----------

def woo(method, path, **kw):
    if not (WOO_URL and WOO_KEY):
        raise RuntimeError("WooCommerce non configuré (WOO_URL / WOO_KEY / WOO_SECRET)")
    r = httpx.request(method, WOO_URL + "/wp-json/wc/v3/" + path.lstrip("/"), auth=(WOO_KEY, WOO_SECRET), timeout=60, **kw)
    if r.status_code >= 400:
        raise RuntimeError(f"WooCommerce {r.status_code} : {r.text[:300]}")
    return r.json()


def woo_weight(g):
    """Poids de la pièce seule, dans l'unité réglée dans la boutique (l'emballage est compté par le mode de livraison)."""
    unit = woo("GET", "settings/products/woocommerce_weight_unit").get("value", "kg")
    k = {"g": 1, "kg": 1000, "lbs": 453.592, "oz": 28.3495}.get(unit, 1000)
    return f"{float(g or 0) / k:.0f}" if unit == "g" else f"{float(g or 0) / k:.3f}"


def wp_media(path: Path, title, alt):
    r = httpx.post(WOO_URL + "/wp-json/wp/v2/media", auth=(WP_USER, WP_PASS), timeout=120, content=path.read_bytes(),
                   headers={"Content-Disposition": f'attachment; filename="{_safe(title)[:60]}.jpg"', "Content-Type": "image/jpeg"})
    if r.status_code >= 400:
        raise RuntimeError(f"Envoi de la photo : {r.status_code} {r.text[:200]}")
    mid = r.json()["id"]
    httpx.post(WOO_URL + f"/wp-json/wp/v2/media/{mid}", auth=(WP_USER, WP_PASS), timeout=30,
               json={"alt_text": alt, "caption": alt})
    return mid


def esc(s):
    return (str(s or "")).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def product_payload(it, settings_value):
    p = cost_params(settings_value)
    prices = json.loads(it["prices"] or "{}")
    mats = list(prices)
    base = prices.get("PLA") or (prices[mats[0]] if mats else None)
    lic = it["licence"] or "?"
    credit = (f'<p class="credit-modele">Modèle 3D : « {esc(it["title"])} » par <a href="{esc(it["author_url"])}" rel="nofollow">{esc(it["author"])}</a>, '
              f'publié sur <a href="{esc(it["url"])}" rel="nofollow">Thingiverse</a> sous licence {esc(lic)}. '
              f'Imprimé et vendu par nos soins dans le respect de cette licence.</p>')
    mat_txt = ", ".join(mats) if mats else "PLA"
    desc = (f"<p>{esc(it['pitch'] or '')}</p>" if it["pitch"] else "") + \
           f"<p><strong>Matières disponibles :</strong> {esc(mat_txt)}. Imprimé en 3D à la commande dans notre atelier.</p>" + \
           (DECOR_NOTICE if it["decor"] else "") + credit
    g = (base or {}).get("g") or 0
    pay = {"name": it["name_fr"] or it["title"], "type": "simple", "status": "draft", "description": desc,
           "short_description": esc(it["pitch"] or ""), "regular_price": f"{base['ttc']:.2f}" if base else "",
           "weight": woo_weight(g),
           "attributes": [{"name": "Matière", "visible": True, "variation": False, "options": mats or ["PLA"]}],
           "meta_data": [{"key": "_printlab_item", "value": str(it["id"])}, {"key": "_printlab_source", "value": it["url"]},
                         {"key": "_printlab_licence", "value": lic}]}
    if it["category_id"]:
        pay["categories"] = [{"id": int(it["category_id"])}]
    return pay


def woo_sync(c, iid, settings_value):
    it = dict(c.execute("SELECT * FROM cat_items WHERE id=?", (iid,)).fetchone())
    pay = product_payload(it, settings_value)
    if it["wc_id"]:
        pay.pop("status", None)          # ne jamais repasser en brouillon une fiche publiée
        res = woo("PUT", f"products/{it['wc_id']}", json=pay)
    else:
        img = DATA / str(iid) / "image.jpg"
        if img.exists() and WP_PASS:
            try:
                pay["images"] = [{"id": wp_media(img, pay["name"], f"{pay['name']} — photo : {it['author']} (Thingiverse, {it['licence']})")}]
            except Exception:
                traceback.print_exc()
        res = woo("POST", "products", json=pay)
    _set(c, iid, wc_id=res["id"], wc_status=res.get("status"))
    return res


def woo_refresh_status(c):
    """Statut des fiches (brouillon / publiée…) relu dans WooCommerce."""
    ids = [r["wc_id"] for r in c.execute("SELECT wc_id FROM cat_items WHERE wc_id IS NOT NULL")]
    for i in range(0, len(ids), 50):
        chunk = ids[i:i + 50]
        for p in woo("GET", "products", params={"include": ",".join(map(str, chunk)), "per_page": 50, "status": "any"}):
            c.execute("UPDATE cat_items SET wc_status=? WHERE wc_id=?", (p["status"], p["id"]))
    c.commit()


def woo_categories():
    out, page = [], 1
    while True:
        r = woo("GET", "products/categories", params={"per_page": 100, "page": page})
        out += [{"id": x["id"], "name": x["name"].replace("&amp;", "&"), "parent": x["parent"]} for x in r]
        if len(r) < 100:
            return out
        page += 1
