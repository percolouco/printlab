#!/usr/bin/env python3
"""Icônes de la barre d'outils du Slicer reprises d'OrcaSlicer (resources/images, AGPL-3.0 comme PrintLab).

À lancer dans le conteneur (Orca installé dans /opt/orca) :
    docker cp scripts/gen_orca_icons.py printlab:/tmp/ && docker exec printlab /venv/bin/python /tmp/gen_orca_icons.py > app/slicer/static/js/orca-icons.js
Les couleurs sont rendues dynamiques : trait principal -> currentColor (suit le thème), vert Orca -> accent PrintLab.
"""
import json, re, sys
from pathlib import Path

SRC = Path('/opt/orca/resources/images')
NAMES = ['align_x_center', 'align_x_max', 'align_x_min', 'align_y_center', 'align_y_max', 'align_y_min', 'filament', 'instance_add', 'instance_remove', 'mmu_segmentation', 'plate_arrange', 'plate_close', 'plate_name_edit', 'plate_orient', 'plate_settings', 'printer', 'process', 'split_objects', 'split_parts', 'tab_3d_active', 'tab_monitor_active', 'tab_preview_active', 'toolbar_add_plate', 'toolbar_arrange', 'toolbar_assembly', 'toolbar_brimears', 'toolbar_cut', 'toolbar_flatten', 'toolbar_fuzzy_skin_paint', 'toolbar_measure', 'toolbar_meshboolean', 'toolbar_move', 'toolbar_open', 'toolbar_orient', 'toolbar_rotate', 'toolbar_scale', 'toolbar_seam', 'toolbar_support', 'toolbar_text', 'toolbar_texture_displacement', 'toolbar_variable_layer_height', 'topbar_redo', 'topbar_undo']
MAIN = r'#(?:2b3436|262e30|949494|fff|ffffff|7c8282|b6b6b6|545454)\b'
# Autre jeu d'icônes : noms en arguments, nom de l'export dans ORCA_EXPORT (ex. icônes des groupes de réglages)
import os
if len(sys.argv) > 1:
    NAMES = sys.argv[1:]
EXPORT = os.environ.get('ORCA_EXPORT', 'ORCA_ICONS')
out = {}
for n in NAMES:
    s = (SRC / f'{n}.svg').read_text()
    s = re.sub(r'<\?xml[^>]*>\s*', '', s)
    s = re.sub(r'<sodipodi:namedview[^>]*?(/>|>.*?</sodipodi:namedview>)', '', s, flags=re.S)  # métadonnées Inkscape
    s = re.sub(r'\s(?:xmlns:(?:inkscape|sodipodi)|inkscape:[\w-]+|sodipodi:[\w-]+|id)="[^"]*"', '', s)  # ids : uniques dans la page
    s = re.sub(r'\s(width|height)="[^"]*"', '', s, count=2)  # taille fixée par le CSS
    s = re.sub(r'#009688\b', 'var(--accent)', s, flags=re.I)
    s = re.sub(MAIN, 'currentColor', s, flags=re.I)
    s = re.sub(r'#e9e9e9\b', 'var(--plate-ico-bg, #e9e9e9)', s, flags=re.I)  # fond des icônes posées sur le plateau
    s = re.sub(r'fill="#b9c7ce"', 'fill="currentColor" fill-opacity=".25"', s, flags=re.I)
    s = s.replace('<svg ', '<svg class="orca-ico" aria-hidden="true" ', 1)
    out[n] = re.sub(r'\s+', ' ', s).strip()
sys.stdout.write('// Généré par scripts/gen_orca_icons.py depuis OrcaSlicer (resources/images, AGPL-3.0) : ne pas modifier à la main.\n'
                 'export const ' + EXPORT + ' = ' + json.dumps(out, ensure_ascii=False, indent=0) + ';\n')
