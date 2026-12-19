# Éjection / déchargement rapides de la QIDI Box (Max 4, firmware 01.01.07.02)
#
# Idées reprises de Valve Oil (GPL-3, github.com/thelegendtubaguy/valve-oil :
# box_eject.py, cold_cut.py, box_flow_recovery.py), réécrites ici en version
# minimale, sans dépendre de Valve Oil.
#
# 1. Éjection sans parcage : quand le flux QIDI ne contient que BOX_EJECT (fil
#    seulement dans la Box, rien n'est passé au-delà du hub, ou c'est un autre
#    slot qui est chargé), QIDI envoie quand même la tête à la goulotte
#    (MOVE_TO_TRASH, avec prise d'origine X/Y) avant ET après le rembobinage.
#    On retire ce MOVE_TO_TRASH : seule la Box bouge.
#
# 2. Décharger / éjecter à froid entre deux impressions : quand le fil est dans
#    la tête (flux 3 = déchargement, 5 et 11 = éjection), QIDI chauffe la buse au
#    haut de la plage du filament avant de couper. Le coupe-fil de la Max 4
#    coupe à froid et l'extrudeuse est au-dessus du coupe-fil : les rétractions
#    ne déplacent que du fil qui n'entre pas dans la buse. Hors impression, on
#    saute les M109, on autorise les rétractions à froid (l'extrusion reste
#    refusée sous min_extrude_temp), on va directement au coupe-fil, et la fin
#    du flux n'attend plus / n'essuie plus la buse (current_flow_temp = None).
#    Pendant une impression ou une pause : comportement QIDI inchangé.
#
# Sécurité (exigence de Perco) : jamais bloquant. Le module ne s'active que si
# multi_color_controller.so a exactement l'empreinte connue (01.01.07.02) ;
# sinon il écrit pourquoi dans klippy.log et ne fait rien. Toute erreur interne
# est attrapée et laisse QIDI faire comme d'habitude. Inclus par un motif
# (glob) depuis printer.cfg : si une MAJ QIDI efface le dossier, rien n'est
# inclus et Klipper démarre normalement.
import contextlib
import hashlib
import logging
import os

# NB : ne JAMAIS nommer un attribut « stats » : extras/statistics.py appelle
# obj.stats(eventtime) sur tout objet qui en a un (shutdown sinon).

LOG = "box_eject_rapide: "
KNOWN_CONTROLLERS = {
    # QD_MAX4 01.01.07.02 (20261123)
    "f87e3141e1d4a6cc393b3fd6bc09f185490dd2cc641ac385eac74d91426d40a0",
}
PARK = "MOVE_TO_TRASH"
EJECT_ONLY = ["BOX_EJECT"]
COLD_STEPS = ("BOX_HEAT", "BOX_CUT", "BOX_UNLOAD", "BOX_EJECT")
UNLOAD_STEPS = ("BOX_CUT", "BOX_UNLOAD")
UNLOAD_MIN_Z = 10.


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class _ParkFilter:
    """L'objet gcode de QIDI, sans le MOVE_TO_TRASH de tête pendant un flux
    d'éjection seule."""

    def __init__(self, gcode, eject_only):
        self._gcode = gcode
        self._eject_only = eject_only

    def run_script_from_command(self, script, *args, **kwargs):
        try:
            if isinstance(script, str) and script.lstrip().startswith(PARK) \
                    and self._eject_only():
                first, _, rest = script.lstrip().partition("\n")
                if first.strip() == PARK:
                    logging.info(LOG + "éjection sans parcage (%r retiré)",
                                 first.strip())
                    script = rest
                    if not script.strip():
                        return None
        except Exception:
            logging.exception(LOG + "filtre de parcage")
        return self._gcode.run_script_from_command(script, *args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._gcode, name)


class BoxEjectRapide:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.sans_parcage = config.getboolean("sans_parcage", True)
        self.froid = config.getboolean("froid", True)
        self.controller = None
        self.manager = None
        self.gcode = None
        self.active = False
        self.reason = "pas encore prêt"
        self._cold_task = None
        self._cold_held = False
        self._counts = {"sans_parcage": 0, "froid": 0}
        self.printer.register_event_handler("klippy:ready", self._ready)

    # ------------------------------------------------------------ activation
    def _ready(self):
        try:
            self._activate()
        except Exception:
            self.reason = "erreur à l'activation (voir klippy.log)"
            logging.exception(LOG + "non activé")

    def _activate(self):
        try:
            import extras.multi_color_controller as mcc
            path = getattr(mcc, "__file__", None)
            digest = _sha256(path) if path and os.path.exists(path) else None
        except Exception:
            digest = None
        if digest not in KNOWN_CONTROLLERS:
            self.reason = "multi_color_controller inconnu (%s) : rien modifié" \
                % ((digest or "?")[:12],)
            logging.info(LOG + self.reason)
            return
        controller = self.printer.lookup_object("multi_color_controller", None)
        manager = getattr(controller, "task_queue_manager", None)
        needed = ("start_flow", "retry", "FLOW_MAP", "method_map")
        if manager is None or not all(hasattr(manager, n) for n in needed):
            self.reason = "gestionnaire de flux QIDI introuvable : rien modifié"
            logging.info(LOG + self.reason)
            return
        self.controller = controller
        self.manager = manager
        self.gcode = self.printer.lookup_object("gcode")
        manager.start_flow = self._wrap(manager.start_flow, "start_flow")
        manager.retry = self._wrap(manager.retry, "retry")
        self.active = True
        self.reason = "actif"
        logging.info(LOG + "actif (sans_parcage=%s, froid=%s)",
                     self.sans_parcage, self.froid)

    # ---------------------------------------------------------------- outils
    def _print_state(self):
        try:
            ps = self.printer.lookup_object("print_stats", None)
            eventtime = self.printer.get_reactor().monotonic()
            return ps.get_status(eventtime).get("state") if ps else None
        except Exception:
            return None

    def _task(self):
        return getattr(self.manager, "current_task", None)

    def _eject_only(self):
        if not self.sans_parcage:
            return False
        try:
            task = self._task()
            return task is not None and list(task.queue) == EJECT_ONLY
        except Exception:
            return False

    def _install_filters(self):
        for owner in (self.controller,
                      getattr(self.controller, "box_adapter", None),
                      getattr(self.manager, "operation_adapter", None)):
            gcode = getattr(owner, "gcode", None)
            if gcode is None or isinstance(gcode, _ParkFilter) or not callable(
                    getattr(gcode, "run_script_from_command", None)):
                continue
            owner.gcode = _ParkFilter(gcode, self._eject_only)
            logging.info(LOG + "filtre posé sur %s", type(owner).__name__)

    def _cold_flow(self, flow_id):
        if not self.froid or self._print_state() in ("printing", "paused"):
            return False
        steps = (getattr(self.manager, "FLOW_MAP", None) or {}).get(flow_id)
        if not steps or "BOX_HEAT" not in steps:
            return False
        return all(step in COLD_STEPS for step in steps)

    @contextlib.contextmanager
    def _swap_command(self, name, handler):
        table = self.gcode.ready_gcode_handlers
        old = table.get(name)
        if old is None:
            yield
            return
        table[name] = handler
        try:
            yield
        finally:
            if table.get(name) is handler:
                table[name] = old

    @contextlib.contextmanager
    def _cold_retracts(self):
        """Rétractions autorisées buse froide ; extrusion toujours refusée
        sous min_extrude_temp (idée de vo_cold_cut)."""
        if self._cold_held:
            yield
            return
        extruder = self.printer.lookup_object("toolhead").get_extruder()
        heater = extruder.get_heater()
        minimum = heater.min_extrude_temp
        had_own = "check_move" in extruder.__dict__
        previous = extruder.__dict__.get("check_move")
        original = extruder.check_move
        command_error = self.printer.command_error

        def check_move(move, *args):
            axis = args[0] if args else 3
            if move.axes_d[axis] > 0. and heater.smoothed_temp < minimum:
                raise command_error(
                    "Extrude below minimum temp\n"
                    "See the 'min_extrude_temp' config option for details")
            return original(move, *args)

        self._cold_held = True
        with heater.lock:
            heater.min_extrude_temp = float("-inf")
            heater.can_extrude = True
        extruder.check_move = check_move
        try:
            yield
        finally:
            if had_own:
                extruder.check_move = previous
            else:
                extruder.__dict__.pop("check_move", None)
            with heater.lock:
                heater.min_extrude_temp = minimum
                heater.can_extrude = minimum <= 0. \
                    or heater.smoothed_temp >= minimum
            self._cold_held = False

    @contextlib.contextmanager
    def _straight_to_cut(self, flow_id):
        """Flux froid qui commence par BOX_HEAT puis BOX_CUT : l'étape de
        chauffe ne va plus à la goulotte, la coupe va droit au coupe-fil."""
        steps = (getattr(self.manager, "FLOW_MAP", None) or {}).get(flow_id) \
            if flow_id is not None else None
        method_map = getattr(self.manager, "method_map", None)
        if not steps or len(steps) < 2 or steps[0] != "BOX_HEAT" \
                or steps[1] != "BOX_CUT" or not isinstance(method_map, dict) \
                or method_map.get("BOX_HEAT") is None:
            yield
            return
        heat_step = method_map["BOX_HEAT"]

        def heat_without_park(*args, **kwargs):
            with self._swap_command(PARK, lambda gcmd: logging.info(
                    LOG + "flux froid : MOVE_TO_TRASH de la chauffe sauté")):
                return heat_step(*args, **kwargs)

        method_map["BOX_HEAT"] = heat_without_park
        try:
            yield
        finally:
            if method_map.get("BOX_HEAT") is heat_without_park:
                method_map["BOX_HEAT"] = heat_step

    @contextlib.contextmanager
    def _cold(self, flow_id):
        def skip_heat(gcmd):
            logging.info(LOG + "flux froid : %s sauté", gcmd.get_commandline())
        with self._cold_retracts(), self._swap_command("M109", skip_heat), \
                self._straight_to_cut(flow_id):
            yield

    def _drop_bed(self, flow_id):
        """Avant une coupe hors impression, la buse à au moins 10 mm du
        plateau (au cas où elle serait restée sur une pièce)."""
        steps = (getattr(self.manager, "FLOW_MAP", None) or {}).get(flow_id) or []
        if not any(step in UNLOAD_STEPS for step in steps):
            return
        toolhead = self.printer.lookup_object("toolhead")
        eventtime = self.printer.get_reactor().monotonic()
        if "z" not in toolhead.get_status(eventtime).get("homed_axes", ""):
            return
        z = toolhead.get_position()[2]
        if z < UNLOAD_MIN_Z:
            self.gcode.run_script_from_command(
                "SAVE_GCODE_STATE NAME=_box_eject_rapide\nG90\n"
                "G1 Z%.1f F600\nRESTORE_GCODE_STATE NAME=_box_eject_rapide"
                % (UNLOAD_MIN_Z,))

    # --------------------------------------------------------------- wrapper
    def _wrap(self, original, name):
        def run(*args, **kwargs):
            cold = False
            flow_id = None
            try:
                self._install_filters()
                if name == "start_flow":
                    flow_id = args[0] if args else kwargs.get("flow_id")
                    self._cold_task = None
                    cold = self._cold_flow(flow_id)
                    if list((self.manager.FLOW_MAP or {}).get(flow_id) or []) \
                            == EJECT_ONLY and self.sans_parcage:
                        self._counts["sans_parcage"] += 1
                else:
                    cold = self._cold_task is not None \
                        and self._task() is self._cold_task
                if cold:
                    if name == "start_flow":
                        self._drop_bed(flow_id)
                    self.manager.current_flow_temp = None
                    self._counts["froid"] += 1
                    logging.info(LOG + "flux %s à froid (%s)", flow_id,
                                 ", ".join(self.manager.FLOW_MAP.get(
                                     flow_id, [])) if flow_id is not None
                                 else "reprise")
            except Exception:
                logging.exception(LOG + "préparation du flux : comportement QIDI")
                cold = False
            if not cold:
                return original(*args, **kwargs)
            try:
                with self._cold(flow_id if name == "start_flow" else None):
                    return original(*args, **kwargs)
            finally:
                task = self._task()
                self._cold_task = task if getattr(task, "is_paused", False) \
                    else None
        return run

    def get_status(self, eventtime):
        return {"active": self.active, "reason": self.reason,
                "sans_parcage": self.sans_parcage, "froid": self.froid,
                "flux_sans_parcage": self._counts["sans_parcage"],
                "flux_froids": self._counts["froid"]}


def load_config(config):
    return BoxEjectRapide(config)
