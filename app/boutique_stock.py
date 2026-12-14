"""Variantes Matière × Couleur des fiches de la boutique, tirées des bobines en stock.

Une fiche WooCommerce variable porte la méta `_printlab_mats` (JSON) : pour chaque matière de base, les grammes
de la pièce et le prix TTC, par ex. {"PLA": {"g": 22.8, "price": 9.90}, "ABS": {...}}.

`sync_product(wc_id)` :
  - lit les bobines actives des marques retenues (réglage `shop_vendors`, Bambu Lab par défaut) ;
  - en fait des matières de vente (finition comprise : « PLA », « PLA mat », « PLA Silk », « PLA Marbre »…)
    et des couleurs (nom français, teinte de la bobine) ;
  - crée les termes manquants dans WooCommerce (pastille de couleur comprise), puis les variations manquantes ;
  - met chaque variation en stock seulement s'il reste assez de filament : grammes de la pièce + marge
    (réglage `shop_margin_g`, 100 g par défaut) ; sinon elle est en rupture (pastille barrée sur la fiche).
Une variation n'est jamais supprimée : une couleur épuisée reste barrée et revient avec la bobine suivante.

`sync_all()` passe sur toutes les fiches portant `_printlab_mats` ; `loop()` le fait toutes les 15 min.
Rien n'est jamais envoyé à l'imprimante.
"""

import asyncio
import hashlib
import html
import json
import re
import traceback
from pathlib import Path

import httpx

from . import catalogue, db

ATTR_MATIERE, ATTR_COULEUR = 1, 2
DEFAULT_VENDORS = ["Bambu Lab"]
DEFAULT_MARGIN_G = 100
BAMBU = json.loads((Path(__file__).parent / "bambu_colors.json").read_text())["colors"]
PALETTE_SLUG = "nos-couleurs"
PALETTE_MIN_G = 150          # sur la page des couleurs : assez pour une petite pièce

FINISH_SUFFIX = {"basic": "", "": "", "matte": " mat", "silk": " Silk", "silk+": " Silk", "marble": " Marbre",
                 "sparkle": " pailleté", "metal": " métal", "glow": " phosphorescent", "galaxy": " Galaxy",
                 "translucent": " translucide", "hf": " HF"}

EN_FR = {"black": "Noir", "white": "Blanc", "grey": "Gris", "gray": "Gris", "dark gray": "Gris foncé",
         "light gray": "Gris clair", "blue": "Bleu", "blue grey": "Bleu gris", "cobalt blue": "Bleu cobalt",
         "red": "Rouge", "maroon red": "Rouge bordeaux", "green": "Vert", "bright green": "Vert vif",
         "mistletoe green": "Vert gui", "yellow": "Jaune", "sunflower yellow": "Jaune tournesol",
         "orange": "Orange", "pumpkin orange": "Orange citrouille", "pink": "Rose", "hot pink": "Rose vif",
         "magenta": "Magenta", "purple": "Violet", "indigo purple": "Violet indigo", "turquoise": "Turquoise",
         "gold": "Or", "bronze": "Bronze", "silver": "Argenté", "brown": "Marron", "beige": "Beige", "cyan": "Cyan"}


def _settings():
    c = db.connect()
    try:
        out = {}
        for k in ("shop_vendors", "shop_margin_g"):
            r = c.execute("SELECT value FROM settings WHERE key=?", (k,)).fetchone()
            out[k] = json.loads(r["value"]) if r and r["value"] else None
        return out["shop_vendors"] or DEFAULT_VENDORS, float(out["shop_margin_g"] or DEFAULT_MARGIN_G)
    finally:
        c.close()


def colour_name(name, material, finish):
    """« Basic Blanc de jade (10100) » → « Blanc de jade » ; « PLA Basic Mistletoe Green » → « Vert gui »."""
    n = re.sub(r"\s*\(\d+\)\s*$", "", name or "").strip()
    for w in (material or "", finish or "", "Basic"):
        if w and n.lower().startswith(w.lower() + " "):
            n = n[len(w) + 1:].strip()
    n = EN_FR.get(n.lower(), n)
    return n[:1].upper() + n[1:]


def offers():
    """Matières de vente × couleurs disponibles, avec le reste de filament (g) toutes bobines confondues."""
    vendors, _ = _settings()
    c = db.connect()
    try:
        rows = c.execute(f"""SELECT f.id, f.name, f.material, f.finish, f.color_hex, f.external_id AS code, v.name AS vendor,
                    SUM(COALESCE(s.initial_weight, f.weight, 1000) - s.used_weight) AS rest
                FROM filaments f JOIN vendors v ON v.id = f.vendor_id
                JOIN spools s ON s.filament_id = f.id AND s.archived = 0
                WHERE v.name IN ({','.join('?' * len(vendors))}) GROUP BY f.id""", vendors).fetchall()
    finally:
        c.close()
    out = {}
    for r in rows:
        base = (r["material"] or "").upper().strip()
        if not base:
            continue
        fin = (r["finish"] or "").strip().lower()
        mat = base + FINISH_SUFFIX.get(fin, " " + r["finish"])
        col = colour_name(r["name"], r["material"], r["finish"])
        k = (mat, col)
        cat = BAMBU.get(str(r["code"] or "")) if r["vendor"] == "Bambu Lab" else None
        o = out.setdefault(k, {"matiere": mat, "base": base, "couleur": col, "hex": "#" + (r["color_hex"] or "888888")[:6], "rest": 0.0,
                               "fid": r["id"],
                               "finish": fin, "vendor": r["vendor"], "code": r["code"] if cat else None,
                               "gamme": cat[0] if cat else f"{base} {r['finish'] or ''}".strip(),
                               "hexes": ["#" + h for h in cat[3]] if cat else ["#" + (r["color_hex"] or "888888")[:6]]})
        o["rest"] += max(r["rest"] or 0, 0)
    return sorted(out.values(), key=lambda o: (o["matiere"], o["couleur"]))


BASE_ORDER = ["PLA", "PLA+", "PETG", "ABS", "ASA", "TPU"]
SUFFIX_ORDER = ["", " mat", " Silk", " Marbre"]


def mat_key(name):
    base, _, suf = name.partition(" ")
    suf = " " + suf if suf else ""
    return (BASE_ORDER.index(base) if base in BASE_ORDER else 99, SUFFIX_ORDER.index(suf) if suf in SUFFIX_ORDER else 9, name)


def colour_key(hexcol):
    """Blancs → gris → noirs, puis les couleurs dans l'ordre de l'arc-en-ciel."""
    import colorsys
    h = (hexcol or "#888888").lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    hue, light, sat = colorsys.rgb_to_hls(r, g, b)
    if sat < 0.18 or light > 0.93 or light < 0.06:
        return (0, -light, 0)
    return (1, round(((hue + 0.02) % 1) * 24), -light)


def _order_terms(attr, terms, names, key):
    for i, n in enumerate(sorted(names, key=key)):
        t = terms.get(n)
        if t and t.get("menu_order") != i:
            terms[n] = catalogue.woo("PUT", f"products/attributes/{attr}/terms/{t['id']}", json={"menu_order": i})


def _terms(attr):
    out, page = {}, 1
    while True:
        r = catalogue.woo("GET", f"products/attributes/{attr}/terms", params={"per_page": 100, "page": page})
        out.update({t["name"]: t for t in r})
        if len(r) < 100:
            return out
        page += 1


def _ensure_terms(attr, names, hexes=None):
    terms = _terms(attr)
    for n in names:
        if n not in terms:
            body = {"name": n}
            if hexes:
                body["woo_variation_swatches"] = {"primary_color": hexes[n]}
            terms[n] = catalogue.woo("POST", f"products/attributes/{attr}/terms", json=body)
        elif hexes and n in hexes and (terms[n].get("woo_variation_swatches") or {}).get("primary_color", "").lower() != hexes[n].lower():
            terms[n] = catalogue.woo("PUT", f"products/attributes/{attr}/terms/{terms[n]['id']}",
                                     json={"woo_variation_swatches": {"primary_color": hexes[n]}})
    return terms


def _all_variations(wc_id):
    out, page = [], 1
    while True:
        r = catalogue.woo("GET", f"products/{wc_id}/variations", params={"per_page": 100, "page": page})
        out += r
        if len(r) < 100:
            return out
        page += 1


def _attr(v, aid):
    return next((a["option"] for a in v["attributes"] if a["id"] == aid), None)


def sync_product(wc_id, product=None):
    """Aligne les variations d'une fiche sur le stock. Renvoie un résumé."""
    _, margin = _settings()
    p = product or catalogue.woo("GET", f"products/{wc_id}")
    meta = next((m["value"] for m in p["meta_data"] if m["key"] == "_printlab_mats"), None)
    mats = json.loads(meta) if isinstance(meta, str) else (meta or {})
    if not mats:
        return {"id": wc_id, "skip": "pas de _printlab_mats"}
    offs = [o for o in offers() if o["base"] in mats]
    variations = _all_variations(wc_id)
    have = {(_attr(v, ATTR_MATIERE), _attr(v, ATTR_COULEUR)): v for v in variations}
    want = {(o["matiere"], o["couleur"]): o for o in offs}

    mat_names = sorted({o["matiere"] for o in offs} | {k[0] for k in have if k[0]}, key=lambda m: (m.split()[0], m))
    col_names = list(dict.fromkeys([o["couleur"] for o in offs] + [k[1] for k in have if k[1]]))
    mt = _ensure_terms(ATTR_MATIERE, mat_names)
    _order_terms(ATTR_MATIERE, mt, list(mt), mat_key)
    ct = _ensure_terms(ATTR_COULEUR, col_names, {o["couleur"]: o["hex"] for o in offs})
    _order_terms(ATTR_COULEUR, ct, list(ct), lambda n: colour_key((ct[n].get("woo_variation_swatches") or {}).get("primary_color")))
    mat_names.sort(key=mat_key)
    col_names.sort(key=lambda n: colour_key((ct[n].get("woo_variation_swatches") or {}).get("primary_color")))

    attrs = [a for a in p["attributes"] if a["id"] not in (ATTR_MATIERE, ATTR_COULEUR)]
    attrs = [{"id": ATTR_MATIERE, "visible": True, "variation": True, "options": mat_names, "position": 0},
             {"id": ATTR_COULEUR, "visible": True, "variation": True, "options": col_names, "position": 1}] + \
            [dict(a, position=i + 2) for i, a in enumerate(attrs)]
    upd = {"type": "variable", "attributes": attrs}
    if not p.get("default_attributes") and offs:
        # matière seule : une couleur par défaut grise les matières qui ne l'ont pas
        upd["default_attributes"] = [{"id": ATTR_MATIERE, "option": mat_names[0]}]
    catalogue.woo("PUT", f"products/{wc_id}", json=upd)

    create, update = [], []
    for k, o in want.items():
        m = mats[o["base"]]
        status = "instock" if o["rest"] >= float(m.get("g") or 0) + margin else "outofstock"
        body = {"regular_price": f"{float(m['price']):.2f}", "stock_status": status, "manage_stock": False,
                "weight": f"{(float(m.get('g') or 0) + 60) / 1000:.3f}"}
        if k in have:
            v = have[k]
            if v["stock_status"] != status or v["regular_price"] != body["regular_price"]:
                update.append({"id": v["id"], "stock_status": status, "regular_price": body["regular_price"]})
        else:
            create.append(dict(body, attributes=[{"id": ATTR_MATIERE, "option": o["matiere"]}, {"id": ATTR_COULEUR, "option": o["couleur"]}]))
    for k, v in have.items():          # bobine épuisée ou retirée : la couleur reste, barrée
        if k not in want and v["stock_status"] == "instock":
            update.append({"id": v["id"], "stock_status": "outofstock"})
    for i in range(0, max(len(create), len(update)), 100):
        catalogue.woo("POST", f"products/{wc_id}/variations/batch",
                      json={"create": create[i:i + 100], "update": update[i:i + 100]})
    return {"id": wc_id, "created": len(create), "updated": len(update),
            "instock": sum(1 for k, o in want.items() if o["rest"] >= float(mats[o["base"]].get("g") or 0) + margin)}


# ---------- Page « Nos couleurs » ----------

MATIERE_TXT = {
    "PLA": "Le plus courant : rigide, léger brillant, idéal en intérieur.",
    "PLA mat": "Aspect mat et velouté qui masque les couches d'impression.",
    "PLA Silk": "Brillant soyeux à reflets métallisés, pour la déco.",
    "PLA Marbre": "Effet pierre moucheté, chaque pièce est unique.",
    "PETG": "Plus résistant et un peu souple ; supporte l'humidité et le soleil (jusqu'à ~70 °C).",
    "PETG mat": "Les qualités du PETG avec un fini mat.",
    "ABS": "Résiste à la chaleur (~90 °C) et aux chocs : garage, voiture, atelier.",
}


def _chip_class(finish, gamme):
    g = (gamme or "").lower()
    for k in ("silk", "marble", "matte", "sparkle", "metal", "galaxy", "translucent", "glow"):
        if k in g or k in (finish or ""):
            return k
    return "basic"


def _visuals(offs):
    """Photo officielle de chaque couleur (celle de la fiche filament de PrintLab, prise sur la boutique du fabricant),
    recadrée sans le logo RFID et envoyée une seule fois dans la médiathèque WordPress. Renvoie {fid: url}."""
    import io
    from PIL import Image
    c = db.connect()
    try:
        r = c.execute("SELECT value FROM settings WHERE key='shop_visuals'").fetchone()
        known = json.loads(r["value"]) if r and r["value"] else {}
        out, changed = {}, False
        for o in offs:
            f = db.DATA_DIR / "images" / f"f{o['fid']}.jpg"
            if not f.exists():
                continue
            key = f"v2:{o['fid']}:{int(f.stat().st_mtime)}"
            if key not in known:
                im = Image.open(f).convert("RGB")
                w, h = im.size
                from PIL import ImageDraw
                d = ImageDraw.Draw(im)              # logos des coins (RFID, badge) effacés avec le fond voisin
                for x0, x1, sx in ((0, int(w * .27), 3), (int(w * .73), w, w - 4)):
                    d.rectangle((x0, 0, x1, int(h * .24)), fill=im.getpixel((sx, int(h * .26))))
                side = int(min(w, h) * 0.84)            # le vase, sans le logo RFID en haut à gauche
                left, top = (w - side) // 2, h - side - int(h * 0.02)
                im = im.crop((left, top, left + side, top + side)).resize((360, 360), Image.LANCZOS)
                tmp = db.DATA_DIR / "catalogue" / f"_visuel_{o['fid']}.jpg"
                tmp.parent.mkdir(parents=True, exist_ok=True)
                im.save(tmp, "JPEG", quality=86)
                mid = catalogue.wp_media(tmp, f"couleur-{o['code'] or o['fid']}", f"{o['gamme']} {o['couleur']} — visuel Bambu Lab")
                tmp.unlink(missing_ok=True)
                m = httpx.get(catalogue.WOO_URL + f"/wp-json/wp/v2/media/{mid}", auth=(catalogue.WP_USER, catalogue.WP_PASS), timeout=30).json()
                known[key] = m["source_url"]
                changed = True
            out[o["fid"]] = known[key]
        if changed:
            c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('shop_visuals', ?)", (json.dumps(known),))
            c.commit()
        return out
    finally:
        c.close()


def palette_html(offs):
    """Contenu de la page : une section par matière de vente, une pastille par couleur disponible."""
    mt, ct = _terms(ATTR_MATIERE), _terms(ATTR_COULEUR)
    try:
        vis = _visuals(offs)
    except Exception:
        traceback.print_exc()
        vis = {}
    by = {}
    for o in offs:
        by.setdefault(o["matiere"], []).append(o)
    out = ['<div class="pl-palette">',
           '<p class="pl-intro">Les couleurs ci-dessous sont celles que nous avons en stock en ce moment : '
           'nous imprimons avec des filaments Bambu Lab (visuels : Bambu Lab). Le rendu réel peut varier légèrement selon votre écran.</p>']
    for mat in sorted(by, key=mat_key):
        cols = sorted(by[mat], key=lambda o: colour_key(o["hex"]))
        ms = (mt.get(mat) or {}).get("slug", "")
        out.append(f'<section class="pl-mat" data-matiere="{html.escape(ms)}"><h2>{html.escape(mat)} '
                   f'<span>{len(cols)} couleur{"s" if len(cols) > 1 else ""}</span></h2>')
        if mat in MATIERE_TXT:
            out.append(f'<p class="pl-mat-txt">{html.escape(MATIERE_TXT[mat])}</p>')
        out.append('<ul class="pl-grid">')
        for o in cols:
            hx = o["hexes"] if len(o["hexes"]) > 1 else [o["hex"]]     # même teinte que la pastille de la fiche
            bg = hx[0] if len(hx) == 1 else f"linear-gradient(135deg,{','.join(hx)})"
            cs = (ct.get(o["couleur"]) or {}).get("slug", "")
            ref = f'{html.escape(o["gamme"])}' + (f' · réf. {html.escape(str(o["code"]))}' if o["code"] else "")
            out.append(f'<li class="pl-col" data-matiere="{html.escape(ms)}" data-couleur="{html.escape(cs)}" title="{html.escape(o["couleur"])}">'
                       + (f'<img class="pl-photo" src="{html.escape(vis[o["fid"]])}" alt="{html.escape(o["gamme"] + " " + o["couleur"])}" loading="lazy" width="180" height="180">'
                          if o["fid"] in vis else
                          f'<span class="pl-chip pl-{_chip_class(o["finish"], o["gamme"])}" style="--c:{hx[0]};background:{bg}"></span>') +
                       f'<strong>{html.escape(o["couleur"])}</strong><small>{ref}</small></li>')
        out.append('</ul></section>')
    out.append('</div>')
    return "\n".join(out)


def publish_palette():
    """Met à jour la page WordPress « Nos couleurs » si l'offre a changé."""
    if not (catalogue.WP_USER and catalogue.WP_PASS):
        return {"skip": "WP_USER / WP_APP_PASSWORD absents"}
    offs = [o for o in offers() if o["rest"] >= PALETTE_MIN_G]
    content = palette_html(offs)
    digest = hashlib.sha1(content.encode()).hexdigest()
    auth, base = (catalogue.WP_USER, catalogue.WP_PASS), catalogue.WOO_URL + "/wp-json/wp/v2/pages"
    r = httpx.get(base, params={"slug": PALETTE_SLUG, "status": "publish,draft,private", "context": "edit"}, auth=auth, timeout=30)
    r.raise_for_status()
    pages = r.json()
    if pages and hashlib.sha1(pages[0]["content"]["raw"].encode()).hexdigest() == digest:
        return {"page": pages[0]["id"], "changed": False, "colours": len(offs)}
    body = {"content": content, "title": "Nos couleurs", "slug": PALETTE_SLUG, "status": "publish"}
    r = httpx.post(base + (f"/{pages[0]['id']}" if pages else ""), json=body, auth=auth, timeout=30)
    r.raise_for_status()
    return {"page": r.json()["id"], "changed": True, "colours": len(offs)}


def sync_all():
    out, page = [], 1
    while True:
        r = catalogue.woo("GET", "products", params={"per_page": 50, "page": page, "status": "any", "type": "variable"})
        for p in r:
            if any(m["key"] == "_printlab_mats" for m in p["meta_data"]):
                try:
                    out.append(sync_product(p["id"], p))
                except Exception as e:
                    traceback.print_exc()
                    out.append({"id": p["id"], "error": str(e)})
        if len(r) < 50:
            break
        page += 1
    try:
        out.append({"palette": publish_palette()})
    except Exception as e:
        traceback.print_exc()
        out.append({"palette_error": str(e)})
    return out


async def loop(every=900):
    await asyncio.sleep(60)
    while True:
        if catalogue.WOO_URL and catalogue.WOO_KEY:
            try:
                await asyncio.to_thread(sync_all)
            except Exception:
                traceback.print_exc()
        await asyncio.sleep(every)
