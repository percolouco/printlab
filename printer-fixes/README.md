# Correctifs côté imprimante (QIDI Max 4)

> **19/12/2026 : Valve Oil complet est installé sur la Max 4.** Les deux correctifs ci-dessous ont été retirés de l'imprimante (Valve Oil fait la même chose) ; ils restent ici pour mémoire.

## eject_slot_fix.py — déchargement Box qui met Klipper en shutdown

- **Symptôme** : « Décharger » un slot de la QIDI Box → `!! Internal error on command:"EJECT_FILAMENT_CONTROL"`, Klipper en shutdown
  (`TypeError: can only concatenate str (not "NoneType") to str`, `BoxAdapterV1.eject`, ligne 1106). Vu le 2026-11-03 et le 2026-11-10.
- **Cause** (firmware SOC 01.01.07.01, `multi_color_controller.so`) : quand rien n'est chargé dans la tête (`last_load_slot = slot16`)
  et que le capteur de sortie de la Box est libre, `flow_decision_func('EJECT', slot)` choisit le flux 0 sans renseigner
  `task_queue_manager.targer_eject_slot` ; `eject()` fait ensuite `'box_stepper ' + None`.
- **Correctif** : module Klipper (dossier `eject_slot_fix/`) qui enveloppe `flow_decision_func` et renseigne la cible `slotN` si elle est restée vide. Il n'échoue jamais : en cas de souci il écrit dans klippy.log et ne fait rien.
- **Installation** : copier le dossier `eject_slot_fix/` dans `~/klipper/klippy/extras/` sur l'imprimante, puis ajouter dans `printer.cfg`, après `[multi_color_controller]` :
  `[include /home/qidi/klipper/klippy/extras/eject_slot_fix/*.cfg]`, puis `FIRMWARE_RESTART`.
- **Sans dépendance après une mise à jour QIDI** : la section `[eject_slot_fix]` est dans `eject_slot_fix.cfg`, à côté du code, et `printer.cfg` l'inclut par un motif (`*.cfg`).
  Klipper accepte un motif qui ne trouve rien : si la mise à jour efface le dossier, Klipper démarre normalement, sans le correctif. Si elle le garde, le correctif continue de fonctionner.
  Vérifié avec le parseur de config de Klipper (dossier présent / dossier effacé).

## box_eject_rapide — éjection sans parcage et déchargement à froid (2026-12-19)

Idées reprises de [Valve Oil](https://github.com/thelegendtubaguy/valve-oil) (GPL-3 : `box_eject.py`, `cold_cut.py`, `box_flow_recovery.py`), réécrites en version minimale sans dépendre de Valve Oil.

- **Fil seulement dans la Box** (flux QIDI 4 = `BOX_EJECT` seul) : QIDI fait l'origine X/Y et envoie la tête à la goulotte avant ET après le rembobinage. Le module retire ces `MOVE_TO_TRASH` : seule la Box bouge.
- **Fil dans la tête, hors impression** (flux 3 = décharger, 5 et 11 = éjecter) : plus de chauffe. Les `M109` sont sautés, les rétractions sont permises buse froide (l'extrusion reste refusée sous `min_extrude_temp`), la tête va droit au coupe-fil, sans attente ni essuyage à la fin. Avant la coupe, la buse est remontée à 10 mm si elle était plus bas.
- **Pendant une impression ou une pause** : comportement QIDI inchangé.
- **Garde-fous** : actif seulement si `multi_color_controller.so` a l'empreinte connue (01.01.07.02, `f87e3141…`), sinon il ne fait rien et le dit dans klippy.log. Toute erreur interne laisse QIDI faire. État lisible : objet `box_eject_rapide` (`active`, `reason`, compteurs). Options `sans_parcage` / `froid` dans `box_eject_rapide.cfg`.
- **Installation** : dossier `box_eject_rapide/` dans `~/klipper/klippy/extras/`, puis dans `printer.cfg` `[include /home/qidi/klipper/klippy/extras/box_eject_rapide/*.cfg]` (motif : si une MAJ efface le dossier, Klipper démarre normalement), puis `FIRMWARE_RESTART`.
- **Piège rencontré** : ne jamais donner à un module un attribut `stats` : `extras/statistics.py` appelle `obj.stats(eventtime)` sur tout objet qui en a un, et un dict à cet endroit met Klipper en shutdown.
