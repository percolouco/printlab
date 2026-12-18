// Préférences partagées entre appareils : thème, menus masqués, réglages et projet en cours du Slicer…
// Le navigateur garde sa copie (localStorage) ; ce script la synchronise avec le serveur (/api/prefs), clé par clé,
// la modification la plus récente gagnant. Chargé de façon BLOQUANTE en tête de page, avant tout autre script, pour
// que la page démarre directement avec les préférences à jour (aucun rechargement).
(function () {
  'use strict';
  var KEYS = ['pl-theme', 'pl-dash-days', 'pl-msites', 'slicer-lang', 'slicer-folded',
    'slicer-keymap', 'slicer-tour-done', 'orca-web-state-v1', 'slicer-bed-lock'];
  var META = 'pl-sync-meta';   // horodatage local de chaque clé (non synchronisé)
  var LEGACY = 2;               // valeur présente avant la synchronisation : plus ancienne que toute modification datée
  var EMPTY = 1;                // projet Slicer vide enregistré automatiquement : ne doit jamais écraser un vrai projet
  var PROJECT = 'orca-web-state-v1';
  var LS;
  try { LS = window.localStorage; LS.getItem(META); } catch (e) { return; }
  var P = Storage.prototype, setI = P.setItem, remI = P.removeItem, getI = P.getItem;
  var meta = {};
  try { meta = JSON.parse(getI.call(LS, META) || '{}') || {}; } catch (e) { meta = {}; }
  var saveMeta = function () { try { setI.call(LS, META, JSON.stringify(meta)); } catch (e) { } };
  var dirty = {}, timer = null;

  // 1) Récupération (synchrone) de la version du serveur
  try {
    var x = new XMLHttpRequest();
    x.open('GET', '/api/prefs', false);
    x.send();
    if (x.status === 200) {
      var srv = JSON.parse(x.responseText) || {};
      KEYS.forEach(function (k) {
        var s = srv[k], local = getI.call(LS, k);
        if (local != null && !meta[k]) meta[k] = LEGACY;
        var lt = meta[k] || 0;
        if (k === PROJECT && lt > EMPTY && local != null) {   // un projet vide ne prime jamais sur celui du serveur
          try { var o = JSON.parse(local); if (!o || !(o.objects || []).length) lt = meta[k] = EMPTY; } catch (e) { }
        }
        if (s && s.t > lt) {                       // le serveur est plus récent : on l'adopte
          try { if (s.v == null) remI.call(LS, k); else setI.call(LS, k, s.v); } catch (e) { }
          meta[k] = s.t;
        } else if ((!s && local != null) || (s && s.t < lt)) {   // ce navigateur est plus récent : on l'envoie
          dirty[k] = 1;
        }
      });
      saveMeta();
    }
  } catch (e) { }

  // 2) Envoi des modifications (regroupées)
  function push() {
    timer = null;
    var body = {}, n = 0;
    Object.keys(dirty).forEach(function (k) { body[k] = { v: getI.call(LS, k), t: meta[k] || LEGACY }; n++; });
    if (!n) return;
    dirty = {};
    fetch('/api/prefs', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), credentials: 'same-origin' })
      .then(function (r) { if (!r.ok) throw new Error(r.status); })
      .catch(function () { Object.keys(body).forEach(function (k) { dirty[k] = 1; }); schedule(10000); });
  }
  function schedule(ms) { if (!timer) timer = setTimeout(push, ms); }
  function touched(k) {
    if (KEYS.indexOf(k) < 0) return;
    var t = Date.now();
    if (k === PROJECT && (meta[k] || 0) <= LEGACY) {   // projet jamais synchronisé : un projet vide reste « faible »
      try { var o = JSON.parse(getI.call(LS, k) || 'null'); if (!o || !(o.objects || []).length) t = EMPTY; } catch (e) { }
    }
    meta[k] = t; saveMeta(); dirty[k] = 1; schedule(1500);
  }
  // Seule une vraie modification compte (les pages réécrivent parfois la même valeur au démarrage)
  P.setItem = function (k, v) {
    var same = this === LS && getI.call(this, k) === String(v);
    setI.call(this, k, v);
    if (this === LS && !same) touched(String(k));
  };
  P.removeItem = function (k) {
    var had = this === LS && getI.call(this, k) != null;
    remI.call(this, k);
    if (had) touched(String(k));
  };
  if (Object.keys(dirty).length) schedule(500);
  window.addEventListener('pagehide', function () { if (timer) { clearTimeout(timer); push(); } });
})();
