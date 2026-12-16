# mu-plugins de la boutique WooCommerce

Copies versionnées des mu-plugins installés dans `wp-content/mu-plugins/` de la boutique.

- `boutique-variantes.php` : variantes Matière × Couleur (seuil AJAX, matières toujours cliquables).
- `boutique-couleurs.php` : lien « Choisir sa couleur » et fenêtre du nuancier.
- `boutique-style.php` + `boutique-style/style.css` : style « atelier technique » (graphite / orange, fond quadrillé,
  repères de coin, libellés en JetBrains Mono, titres en Space Grotesk, texte en Geist) et bouton thème clair/sombre
  dans le header. Par défaut le thème suit l'OS (`prefers-color-scheme`) ; le choix du visiteur est mémorisé
  (`localStorage` `bt-theme`). La palette Kadence (`--global-paletteN`) est branchée sur les variables `--bt-*`.
  Polices auto-hébergées (licence OFL, aucune requête vers Google) dans `boutique-style/fonts/`, non versionnées :
  `https://cdn.jsdelivr.net/fontsource/fonts/<space-grotesk|geist|jetbrains-mono>@latest/<latin|latin-ext>-<poids>-normal.woff2`
  (poids : Space Grotesk 500/700, Geist 400/500/600, JetBrains Mono 400/600), nommées `<police>-<sous-ensemble>-<poids>.woff2`.
