"""Traducteur des macros de l'imprimante : chaque ligne de G-code d'une macro Klipper devient une phrase en français,
avec vitesses, durées estimées et pistes d'optimisation.

Lecture seule : la configuration vient de Moonraker (objet `configfile`, GET). Rien n'est envoyé à l'imprimante.
Le Jinja des macros n'est pas exécuté : les paramètres prennent leur valeur par défaut, les variables connues
(`km.*` = _km_globals) leur valeur réelle, et les conditions sont affichées en clair.
"""
import math
import re

# ---------- repères de la Max 4 ----------
HEAT_RATE = 3.5      # °C/s mesuré sur la buse (150 → 250 °C en ~30 s, historique HA)
COOL_RATE = 1.2      # °C/s en refroidissement ventilé (estimation)
AMBIENT = 25

# Rôle des macros (titres et fonctions de l'écran). Clé = nom en minuscules.
ROLES = {
    "m603": ("Décharger le filament", "écran", "Bouton « Décharger » de l'écran (Filament → Décharger)."),
    "m604": ("Charger le filament", "écran", "Bouton « Charger » de l'écran. T=0 : préparation + chargement depuis la Box ; T=1 : pousser 80 mm ; T=2 : purger et nettoyer."),
    "clear_nozzle": ("Nettoyer la buse", "écran", "Purge puis frotte la buse sur la brosse (début d'impression et bouton de l'écran)."),
    "cut_filament_1": ("Couper le filament", "box", "La tête vient appuyer sur le levier du couteau, à gauche."),
    "move_to_trash": ("Aller à la poubelle", "box", "Amène la tête au-dessus de la goulotte de purge, à l'arrière."),
    "extrusion_and_flush": ("Purger après un chargement", "box", "Pousse du filament neuf pour chasser l'ancienne couleur."),
    "try_into_extruder": ("Aider le filament à entrer dans l'extrudeur", "box", "Secoue la tête en poussant un peu de filament."),
    "drop_trash": ("Faire tomber les déchets", "box", "Fait glisser la purge accrochée à la buse dans la goulotte."),
    "wipe_nozzle_drop": ("Essuyer la buse et faire tomber la purge", "box", ""),
    "move_another_point_change_filament": ("Changer de bobine (point de relais)", "box", ""),
    "print_start": ("Début d'impression", "impression", "Appelée par le G-code du slicer au début de chaque impression."),
    "print_end": ("Fin d'impression", "impression", ""),
    "cancel_print": ("Annuler l'impression", "impression", ""),
    "pause": ("Pause", "impression", ""), "resume": ("Reprise", "impression", ""), "m600": ("Changement de filament manuel (M600)", "impression", ""),
    "g28": ("Mise à l'origine", "utilitaire", ""), "g29": ("Nivellement du plateau", "utilitaire", ""), "bed_mesh_calibrate": ("Mesure du plateau", "utilitaire", ""),
    "prepare_filament_dry": ("Séchage du filament", "box", ""),
}
for _i in range(16):
    ROLES[f"t{_i}"] = (f"Passer au filament {_i + 1}", "box", "Appelée par le slicer pour changer de couleur : délègue à T_MANAGER (code compilé QIDI).")

# Commandes compilées (modules Python de QIDI, pas de G-code lisible). Détail obtenu le 18/11/2026 en exécutant
# les modules à blanc (voir docs du dépôt privé : qidi-box-reverse.md). Les vitesses viennent de saved_variables.
NATIVE = {
    "T_MANAGER": {"title": "Changement de couleur par la Box (code compilé QIDI)", "steps": [
        "Décharge l'ancien filament jusqu'au hub de la Box : {multi_extruder_unload_length_1} mm à {multi_extruder_unload_speed_1} mm/s puis jusqu'à {multi_extruder_unload_length_2} mm à {multi_extruder_unload_speed_2} mm/s, arrêt dès que le capteur du hub ne voit plus de filament",
        "Range le filament dans la Box : {extruder_unload_length_2} mm à 80 mm/s",
        "Va à la poubelle",
        "Amène le nouveau filament jusqu'au hub : jusqu'à 3000 mm à 85 mm/s, arrêt au capteur du hub",
        "Monte jusqu'à la tête en 3 temps : 550 mm à 85 mm/s, 380 mm à 65 mm/s, puis 240 mm à 10 mm/s (approche lente du capteur de tête)",
        "Pousse le filament dans la buse par petits coups (25, 5, 10, 5, 20 mm…) jusqu'à ce que le capteur de pression détecte la buse pleine",
        "Remet le tampon de la Box en marche"],
        "params": ["multi_extruder_unload_length_1", "multi_extruder_unload_speed_1", "multi_extruder_unload_length_2", "multi_extruder_unload_speed_2", "extruder_unload_length_2"]},
    "E_UNLOAD": {"title": "Ramener le filament dans la Box (code compilé QIDI)", "steps": [
        "Le moteur de la Box tire le filament vers l'arrière jusqu'au hub (mêmes réglages que le déchargement du changement de couleur)",
        "Range le filament dans sa bobine"], "params": ["multi_extruder_unload_speed_1", "multi_extruder_unload_speed_2"]},
    "E_LOAD": {"title": "Amener le filament de la Box à la tête (code compilé QIDI)", "steps": [
        "Pousse le filament jusqu'au hub (85 mm/s) puis jusqu'à la tête en 3 temps (85, 65 puis 10 mm/s)",
        "Chauffe la buse et pousse par petits coups jusqu'à la détection de la buse pleine"], "params": []},
    "CLEAR_OOZE": {"title": "Nettoyer le filet de purge (code compilé QIDI)", "steps": ["Mouvement d'essuyage au-dessus de la goulotte"], "params": []},
    "CLEAR_FLUSH": {"title": "Évacuer la purge (code compilé QIDI)", "steps": ["Fait tomber la purge dans la goulotte"], "params": []},
    "_CG28": {"title": "Mise à l'origine si nécessaire (QIDI)", "steps": ["Fait la mise à l'origine seulement si les axes ne sont pas déjà référencés"], "params": []},
    "BOX_AUTOFEED": {"title": "Tampon de la Box", "steps": [], "params": []},
}

STATUS = {
    "filament_unload_7": "déchargement", "filament_load_6": "chargement", "ready": "prête", "cut_filamenting": "coupe du filament",
    "unload_filamenting": "déchargement du filament", "push_filamenting": "poussée du filament", "clean_filamenting": "nettoyage",
    "clear_nozzle": "nettoyage de la buse", "box_filament_exhausted": "bobine de la Box vide", "ext_filament_exhausted": "bobine externe vide",
}

CONDS = [
    (r"printer\.save_variables\.variables\.box_count\s*>\s*0", "une Box est branchée"),
    (r"printer\[\"box_extras\"\]", "le module Box est actif"),
    (r"printer\.save_variables\.variables\.enable_box\s*==\s*1", "la Box est activée"),
    (r"printer\.pause_resume\.is_paused", "l'impression est en pause"),
    (r"printer\['filament_switch_sensor filament_switch_sensor'\]\.filament_detected\s*==\s*False", "le capteur ne détecte plus de filament"),
    (r"\(?printer\.gcode_move\.position\.x\)?", "position X actuelle"),
    (r"\(?printer\.gcode_move\.position\.y\)?", "position Y actuelle"),
    (r"\bnot\b", "pas"), (r"\band\b", "et"), (r"\bor\b", "ou"), (r"==", "="),
]


class Km(dict):
    __getattr__ = dict.get


def _defaults_pass(expr):
    """params.X|default(V)|int → V ; supprime les filtres de conversion."""
    expr = re.sub(r"params\.(\w+)\s*\|\s*default\(([^()]*)\)", r"(\2)", expr)
    expr = re.sub(r"params\[['\"](\w+)['\"]\]\s*\|\s*default\(([^()]*)\)", r"(\2)", expr)
    expr = re.sub(r"\|\s*(int|float|string|lower|upper|round(\(\d*\))?|abs)\b", "", expr)
    return expr


def _eval(expr, env):
    e = _defaults_pass(expr.strip())
    try:
        v = eval(e, {"__builtins__": {}, "range": range, "min": min, "max": max}, env)   # noqa: S307 — expressions de macros, sans builtins
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        return v
    except Exception:
        return None


def _render_line(line, env):
    """Remplace {expr} par sa valeur quand elle est calculable ; renvoie (ligne, inconnues)."""
    unknown = []

    def sub(m):
        v = _eval(m.group(1), env)
        if v is None:
            unknown.append(m.group(1).strip())
            return "{" + m.group(1).strip() + "}"
        return str(round(v, 3) if isinstance(v, float) else v)
    return re.sub(r"\{(?!%)([^{}]+)\}", sub, line), unknown


def _cond_fr(c, env):
    c = _defaults_pass(c)
    km = env.get("km") or {}

    def kmv(m):
        v = km.get(m.group(1))
        if v is None:
            return m.group(0)
        if m.group(2) is not None and isinstance(v, (list, tuple)):
            try:
                v = v[int(m.group(2))]
            except (IndexError, ValueError):
                return m.group(0)
        return _fmt(v) if isinstance(v, (int, float)) else str(v)
    c = re.sub(r"km\.(\w+)(?:\[(\d+)\])?", kmv, c)
    for k, v in env.items():
        if isinstance(v, (int, float, str)) and re.fullmatch(r"\w+", k):
            c = re.sub(rf"\b{k}\b", f"{k} ({v})" if not isinstance(v, str) else f"{k} (« {v} »)", c)
    for pat, rep in CONDS:
        c = re.sub(pat, rep, c)
    return c.strip()


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _fmt(v, d=1):
    if v is None:
        return "?"
    if isinstance(v, float):
        s = f"{v:.{d}f}"
        if "." in s:
            s = s.rstrip("0").rstrip(".")
    else:
        s = str(v)
    return s.replace(".", ",")


def _mtime(dist, v, a):
    """Durée d'un mouvement en trapèze (accélération a, vitesse v)."""
    if not dist or not v:
        return 0.0
    a = a or 5000
    ta = v / a
    da = v * ta
    return 2 * math.sqrt(dist / a) if dist < da else 2 * ta + (dist - da) / v


def _dur(s):
    if s is None:
        return None
    return round(s, 1)


def _parse_params(parts):
    p = {}
    for t in parts:
        if "=" in t:
            k, _, v = t.partition("=")
            p[k.upper()] = v
        elif t[:1].isalpha():
            p[t[0].upper()] = t[1:]
    return p


class Translator:
    def __init__(self, macros, km, svars, known):
        self.cache = {}
        self.busy = set()
        self.macros = macros      # nom minuscule → gcode
        self.km = km
        self.svars = svars
        self.known = known        # noms de macros (minuscules)

    def place(self, x, y):
        k = self.km
        if x is not None and y is not None and k.get("park_x") is not None and abs(x - k["park_x"]) < 1 and abs(y - k.get("park_y", -999)) < 1:
            return " (poubelle)"
        if x is not None and x <= 4:
            return " (levier du couteau)"
        if y is not None and y >= 380:
            return " (arrière, zone de la goulotte)"
        return ""

    def translate(self, name):
        key = name.lower()
        if key in self.cache:
            return self.cache[key]
        src = self.macros.get(key)
        if src is None or key in self.busy:
            return None
        self.busy.add(key)
        try:
            r = self._translate(name, src)
        finally:
            self.busy.discard(key)
        self.cache[key] = r
        return r

    def _translate(self, name, src):
        env = {"km": self.km}
        st = {"abs": True, "eabs": False, "f": None, "x": None, "y": None, "z": None, "temp": None, "reached": None, "accel": None}
        root = {"steps": []}
        stack = [root]
        notes = []

        def add(step):
            stack[-1]["steps"].append(step)
            return step

        for raw in src.splitlines():
            line = raw.strip()
            if not line or line.startswith(("#", ";")):
                continue
            m = re.match(r"\{%-?\s*(\w+)\s*(.*?)\s*-?%\}$", line)
            if m:
                kw, rest = m.group(1), m.group(2)
                if kw == "set":
                    mm = re.match(r"(\w+)\s*=\s*(.+)", rest)
                    if mm:
                        v = self.km if "_km_globals" in mm.group(2) else _eval(mm.group(2), env)
                        if v is not None or mm.group(1) not in env:
                            env[mm.group(1)] = v if v is not None else Km()
                        pm = re.search(r"params\.(\w+)\s*\|\s*default\(([^()]*)\)", mm.group(2))
                        if pm and v is not None:
                            add({"kind": "param", "text": f"Paramètre {pm.group(1)} : {_fmt(v) if not isinstance(v, str) else v} par défaut"})
                elif kw == "if":
                    blk = add({"kind": "if", "text": "Si " + _cond_fr(rest, env), "steps": []})
                    stack.append(blk)
                elif kw in ("elif", "else"):
                    if len(stack) > 1:
                        stack.pop()
                    blk = add({"kind": "if", "text": ("Sinon, si " + _cond_fr(rest, env)) if kw == "elif" else "Sinon", "steps": []})
                    stack.append(blk)
                elif kw == "for":
                    mm = re.match(r"(\w+)\s+in\s+(.+)", rest)
                    n = None
                    if mm:
                        rg = _eval(mm.group(2), env)
                        n = len(list(rg)) if rg is not None else None
                    blk = add({"kind": "loop", "text": f"Répète {n} fois" if n else "Répète", "steps": [], "times": n or 1})
                    stack.append(blk)
                elif kw in ("endif", "endfor") and len(stack) > 1:
                    stack.pop()
                continue
            if line.startswith("{%"):
                continue
            line, unknown = _render_line(line, env)
            line = line.split(";")[0].strip()
            if not line:
                continue
            step = self.command(line, st)
            if unknown:
                step["unknown"] = unknown
            add(step)
        total = self.total(root["steps"])
        notes = self.advise(name.lower(), root["steps"])
        title, cat, info = ROLES.get(name.lower(), (None, None, ""))
        return {"name": name.upper(), "title": title, "cat": cat or ("interne" if name.startswith("_") else "autre"), "info": info,
                "steps": root["steps"], "total": total, "notes": notes, "source": src.strip("\n"),
                "end": {a: st[a] for a in ("x", "y", "z")}}

    def total(self, steps):
        """Somme des durées ; pour un Si / Sinon, on compte la branche la plus longue."""
        t, unk = 0.0, False
        grp = None
        for s in steps:
            if s.get("kind") == "if":
                sub, u = self.total(s["steps"])
                unk = unk or u
                if s["text"].startswith("Sinon") and grp is not None:
                    if sub > grp:
                        t += sub - grp
                        grp = sub
                else:
                    t += sub
                    grp = sub
                continue
            grp = None
            if "steps" in s:
                sub, u = self.total(s["steps"])
                t += sub * (s.get("times") or 1)
                unk = unk or u
            elif s.get("t") is not None:
                t += s["t"]
            elif s.get("tvar"):
                unk = True
        return round(t, 1), unk

    def command(self, line, st):
        parts = line.split()
        cmd = parts[0].upper()
        p = _parse_params(parts[1:])
        out = {"code": line, "kind": "cmd"}
        if cmd in ("G0", "G1"):
            return self.move(p, st, out)
        if cmd in ("G2", "G3"):
            f = _num(p.get("F")) or st["f"]
            if f:
                st["f"] = f
            r = math.hypot(_num(p.get("I")) or 0, _num(p.get("J")) or 0)
            t = 2 * math.pi * r / (f / 60) if f and r else None
            out.update(text=f"Petit cercle de {_fmt(r * 2, 2)} mm de diamètre ({'horaire' if cmd == 'G2' else 'antihoraire'}) à {_fmt(f / 60 if f else None)} mm/s — frotte la buse", t=_dur(t), cat="move")
            return out
        if cmd == "G4":
            ms = _num(p.get("P")) or 0
            out.update(text=f"Pause de {_fmt(ms / 1000, 1)} s", t=ms / 1000, cat="wait")
            return out
        if cmd == "G28":
            axes = "".join(a for a in "XYZ" if a in p) or "XYZ"
            out.update(text=("Mise à l'origine " + " ".join(axes)) + (" (seulement si pas déjà faite)" if "O" in p else ""), t=None, tvar=True, cat="home")
            return out
        if cmd == "G90":
            st["abs"] = True
            out.update(text="Coordonnées absolues", cat="detail")
            return out
        if cmd == "G91":
            st["abs"] = False
            out.update(text="Coordonnées relatives (déplacements à partir de la position actuelle)", cat="detail")
            return out
        if cmd == "M82":
            st["eabs"] = True
            out.update(text="Filament en mode absolu", cat="detail")
            return out
        if cmd == "M83":
            st["eabs"] = False
            out.update(text="Filament en mode relatif", cat="detail")
            return out
        if cmd == "G92":
            out.update(text="Remet à zéro le compteur de filament" if "E" in p else "Redéfinit la position actuelle", cat="detail")
            return out
        if cmd in ("M104", "M109"):
            t = _num(p.get("S"))
            prev = st["reached"]
            st["temp"] = t
            if cmd == "M109":
                st["reached"] = t
            if cmd == "M104":
                out.update(text="Coupe la chauffe de la buse" if t == 0 else f"Consigne de la buse : {_fmt(t)} °C (sans attendre)", cat="heat")
            else:
                heat = None if t is None else max(0, t - (prev if prev is not None else AMBIENT)) / HEAT_RATE
                out.update(text=(f"Chauffe la buse à {_fmt(t)} °C" if t is not None else "Chauffe la buse à la température demandée") + " et attend qu'elle y soit", t=_dur(heat), tvar=True, cat="heat",
                           tnote=f"≈ {_fmt(heat, 0)} s {'depuis ' + _fmt(prev) + ' °C' if prev is not None else 'si la buse part de 25 °C'} (≈ {_fmt(HEAT_RATE)} °C/s) ; moins si elle est déjà chaude")
            return out
        if cmd in ("M140", "M190"):
            t = _num(p.get("S"))
            out.update(text=(f"Chauffe le plateau à {_fmt(t)} °C" + (" et attend" if cmd == "M190" else " (sans attendre)")) if t else "Coupe la chauffe du plateau", cat="heat", tvar=cmd == "M190")
            return out
        if cmd in ("M141", "M191"):
            t = _num(p.get("S"))
            out.update(text=f"Chauffe la chambre à {_fmt(t)} °C" + (" et attend" if cmd == "M191" else ""), cat="heat", tvar=cmd == "M191")
            return out
        if cmd == "TEMPERATURE_WAIT":
            sen = p.get("SENSOR", "")
            mx, mn = _num(p.get("MAXIMUM")), _num(p.get("MINIMUM"))
            who = "la buse" if sen == "extruder" else sen
            if mx is not None:
                cur = st["reached"] if st["reached"] is not None else st["temp"]
                cool = max(0, cur - mx) / COOL_RATE if cur else None
                out.update(text=f"Attend que {who} refroidisse sous {_fmt(mx)} °C", t=_dur(cool), tvar=True, cat="wait",
                           tnote=f"≈ {_fmt(cool, 0)} s, refroidissement ventilé, estimation" if cool else "")
                st["reached"] = mx
            else:
                out.update(text=f"Attend que {who} atteigne {_fmt(mn)} °C", tvar=True, cat="wait")
            return out
        if cmd in ("M106", "M107"):
            s = 0 if cmd == "M107" else (_num(p.get("S")) if p.get("S") is not None else 255)
            pidx = p.get("P")
            who = "ventilateur de pièce" if pidx in (None, "0") else f"ventilateur {pidx}"
            out.update(text=f"Coupe le {who}" if not s else f"{who.capitalize()} à {round(100 * s / 255)} %", cat="fan")
            return out
        if cmd == "M204":
            st["accel"] = _num(p.get("S"))
            out.update(text=f"Accélération : {_fmt(_num(p.get('S')))} mm/s²", cat="detail")
            return out
        if cmd == "M400":
            out.update(text="Attend la fin des mouvements en cours", cat="detail")
            return out
        if cmd in ("M118", "RESPOND"):
            out.update(text="Message : « " + line.split(None, 1)[1].replace("MSG=", "").strip('"') + " »" if len(parts) > 1 else "Message", cat="detail")
            return out
        if cmd in ("SET_PRINT_MAIN_STATUS", "SET_PRINT_SUB_STATUS"):
            v = (p.get("MAIN_STATUS") or p.get("SUB_STATUS") or "").strip('"')
            out.update(text=f"Écran : état « {STATUS.get(v, v) or 'aucun'} »", cat="detail")
            return out
        if cmd == "SET_STEPPER_ENABLE":
            on = p.get("ENABLE", "1") not in ("0",)
            who = "l'extrudeur" if p.get("STEPPER") == "extruder" else p.get("STEPPER", "")
            out.update(text=f"{'Active' if on else 'Relâche'} le moteur de {who}" + ("" if on else " (roue libre : le filament peut glisser pendant la coupe)"), cat="detail")
            return out
        if cmd in ("DISABLE_ALL_SENSOR", "ENABLE_ALL_SENSOR"):
            out.update(text=("Désactive" if cmd.startswith("DIS") else "Réactive") + " les capteurs de filament (évite une fausse alerte « plus de filament »)", cat="detail")
            return out
        if cmd == "_KM_BEEP_IF_AVAILABLE":
            out.update(text=f"Bip × {p.get('BEEPS', '1')}", cat="detail")
            return out
        if cmd == "SAVE_VARIABLE":
            out.update(text=f"Mémorise {p.get('VARIABLE')} = {p.get('VALUE')}", cat="detail")
            return out
        if cmd in ("SAVE_GCODE_STATE", "RESTORE_GCODE_STATE"):
            out.update(text=("Mémorise" if cmd.startswith("SAVE") else "Restaure") + " l'état (position, vitesses, modes)", cat="detail")
            return out
        if cmd == "PAUSE":
            out.update(text="Met l'impression en pause", cat="print")
            return out
        if cmd in ("E_UNLOAD", "E_LOAD") or cmd in NATIVE:
            n = NATIVE.get(cmd, {})
            steps = []
            for s in n.get("steps", []):
                try:
                    steps.append(s.format(**{k: self.svars.get(k, "?") for k in n.get("params", [])}))
                except (KeyError, IndexError):
                    steps.append(s)
            out.update(text=n.get("title", cmd) + (f" — {', '.join(f'{k}={v}' for k, v in p.items())}" if p else ""), cat="native", native=steps, tvar=True)
            return out
        if cmd.lower() in self.known:
            title = ROLES.get(cmd.lower(), (None,))[0]
            out.update(text=f"Exécute {cmd}" + (f" — {title}" if title else "") + (f" ({', '.join(f'{k}={v}' for k, v in p.items())})" if p else ""), cat="call", call=cmd)
            sub = self.translate(cmd)
            if sub:
                t, unk = sub["total"]
                out["t"] = t
                out["tvar"] = unk
                for a in ("x", "y", "z"):
                    if sub["end"].get(a) is not None:
                        st[a] = sub["end"][a]
            return out
        out.update(text=f"Commande {cmd}" + (" " + " ".join(parts[1:]) if len(parts) > 1 else ""), cat="other")
        return out

    def move(self, p, st, out):
        f = _num(p.get("F"))
        if f:
            st["f"] = f
        v = (st["f"] or 0) / 60
        e = _num(p.get("E"))
        nx, ny, nz = (_num(p.get(a)) for a in "XYZ")
        # nouvelle position
        tgt = {}
        for a, val in (("x", nx), ("y", ny), ("z", nz)):
            if val is None:
                continue
            if st["abs"]:
                tgt[a] = val
            else:
                tgt[a] = (st[a] + val) if st[a] is not None else None
        dist = None
        if tgt:
            d2, ok = 0.0, True
            for a in tgt:
                if st["abs"]:
                    if st[a] is None or tgt[a] is None:
                        ok = False
                        break
                    d2 += (tgt[a] - st[a]) ** 2
                else:
                    d2 += ({"x": nx, "y": ny, "z": nz}[a] or 0) ** 2
            dist = math.sqrt(d2) if ok else None
        for a in tgt:
            st[a] = tgt[a]
        if not tgt and e is not None:
            if st["eabs"]:
                out.update(text=f"Filament jusqu'à la position E{_fmt(e)} à {_fmt(v)} mm/s", cat="extrude")
                return out
            t = abs(e) / v if v else None
            verb = "Pousse" if e > 0 else "Rembobine (retire)"
            out.update(text=f"{verb} {_fmt(abs(e))} mm de filament à {_fmt(v)} mm/s", t=_dur(t), cat="extrude" if e > 0 else "retract", e=e, v=v)
            return out
        where = ", ".join(f"{a.upper()}={_fmt(val)}" for a, val in (("x", nx), ("y", ny), ("z", nz)) if val is not None)
        rel = "" if st["abs"] else " (relatif)"
        t = _mtime(dist, v, st["accel"]) if dist is not None and v else None
        txt = f"Déplace la tête{rel} vers {where}{self.place(st['x'], st['y']) if st['abs'] else ''} à {_fmt(v, 0)} mm/s"
        if dist is not None:
            txt += f" ({_fmt(dist, 0)} mm)"
        if e:
            txt += f", en poussant {_fmt(e)} mm de filament" if e > 0 else f", en retirant {_fmt(-e)} mm de filament"
        if nz is not None and nx is None and ny is None:
            txt = f"Monte/descend le plateau : Z={_fmt(nz)}{rel} à {_fmt(v, 1)} mm/s"
        out.update(text=txt, t=_dur(t), cat="move")
        return out

    # ---------- pistes d'optimisation ----------
    def advise(self, name, steps):
        notes = []
        flat = []

        def walk(ss):
            for s in ss:
                if "steps" in s:
                    walk(s["steps"])
                else:
                    flat.append(s)
        walk(steps)
        heats = [s for s in flat if s.get("code", "").upper().startswith("M109")]
        retr = [s for s in flat if s.get("cat") == "retract" and abs(s.get("e", 0)) >= 20 and s.get("v") and s["v"] <= 8]
        for s in retr:
            fast = 25.0
            gain = abs(s["e"]) / s["v"] - abs(s["e"]) / fast
            notes.append({"level": "gain", "code": s["code"], "text": (
                f"Rembobinage lent : {_fmt(abs(s['e']))} mm à {_fmt(s['v'])} mm/s = {_fmt(abs(s['e']) / s['v'], 0)} s. "
                f"Le filament est déjà coupé et froid au-dessus de la zone de chauffe : l'extrudeur peut le retirer bien plus vite. "
                f"À {_fmt(fast, 0)} mm/s : {_fmt(abs(s['e']) / fast, 0)} s, soit ~{_fmt(gain, 0)} s gagnées. "
                "Risque : un bout ramolli qui accroche si on retire trop vite juste après la coupe ; à tester d'abord à 15 mm/s.")})
        purge = [s for s in flat if s.get("cat") == "extrude" and (s.get("e") or 0) >= 40]
        for s in purge:
            flow = s["v"] * 2.405
            notes.append({"level": "info", "code": s["code"], "text": (
                f"Purge de {_fmt(s['e'])} mm à {_fmt(s['v'])} mm/s ({_fmt(flow, 0)} mm³/s) : la vitesse est limitée par ce que la buse peut fondre ; "
                "l'accélérer donne une purge mal fondue. Gain possible seulement sur la longueur (moins de mm si la couleur change peu).")})
        if heats and name == "m603":
            notes.append({"level": "why", "code": heats[0]["code"], "text": (
                "Pourquoi chauffer pour décharger ? Le bout du filament est figé dans la buse (fondu puis refroidi). "
                "Sans chauffe, le premier « Rembobine 10 mm » forcerait sur un bouchon solide : l'extrudeur patine ou le fil casse dans la tête. "
                "La chauffe n'est utile que pour ces 10 premiers mm. Piste : chauffer moins haut (ex. 200-220 °C pour de l'ABS/PLA suffit à ramollir) "
                "= ~10-15 s de chauffe en moins, et couper la chauffe juste après la coupe (déjà fait : M104 S0 après le rembobinage).")})
        dwell = [s for s in flat if s.get("cat") == "wait" and s.get("code", "").upper().startswith("G4") and (s.get("t") or 0) >= 2]
        for s in dwell:
            notes.append({"level": "check", "code": s["code"], "text": f"Pause fixe de {_fmt(s['t'])} s : temps de sécurité (laisser refroidir la purge, le couteau revenir ou le moteur se stabiliser). Réductible, mais à tester avec prudence."})
        calls = [s.get("call") for s in flat if s.get("call")]
        if calls.count("MOVE_TO_TRASH") >= 2:
            notes.append({"level": "check", "code": "MOVE_TO_TRASH", "text": f"MOVE_TO_TRASH est appelée {calls.count('MOVE_TO_TRASH')} fois : chaque appel refait le chemin d'approche de la poubelle (avec un passage lent à 33 mm/s). Les appels successifs sans déplacement entre-deux sont inutiles."})
        shakes, run = [], []
        for s in flat + [{}]:
            c = s.get("code", "").upper().split()
            if s.get("cat") == "move" and len(c) >= 2 and c[0] == "G1" and c[1].startswith("X") and all(x[0] in "XF" for x in c[1:]):
                run.append(s)
                continue
            if len(run) >= 6 and len({r["code"].split()[1] for r in run}) <= 3:
                shakes += run
            run = []
        if shakes:
            tt = sum(s.get("t") or 0 for s in shakes)
            if tt:
                notes.append({"level": "info", "code": "", "text": f"Allers-retours de la tête ({len(shakes)} mouvements, ~{_fmt(tt, 0)} s) : ils essuient la buse sur la brosse/goulotte. Peu de gain possible, mais utiles pour éviter qu'un fil de purge tombe sur le plateau."})
        return notes


async def collect(mr):
    """Lit la config et les variables utiles via Moonraker (GET uniquement)."""
    q = await mr("/printer/objects/query", {"configfile": "settings", "save_variables": "", "gcode_macro _km_globals": ""}, timeout=15)
    stt = q["status"]
    settings = stt["configfile"]["settings"]
    macros = {k[12:]: v.get("gcode", "") for k, v in settings.items() if k.startswith("gcode_macro ")}
    km = Km({k: v for k, v in (stt.get("gcode_macro _km_globals") or {}).items()})
    svars = (stt.get("save_variables") or {}).get("variables") or {}
    return macros, km, svars


def build(macros, km, svars, only=None):
    tr = Translator(macros, km, svars, set(macros))
    names = [only.lower()] if only else sorted(macros, key=lambda n: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", n)])
    out = []
    for n in names:
        r = tr.translate(n)
        if r:
            out.append(r)
    return out
