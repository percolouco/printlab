# Changelog

Toutes les évolutions notables de PrintLab. Format inspiré de [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/),
versions selon [SemVer](https://semver.org/lang/fr/).

## [Non publié]

### Ajouté
- Slicer : **cadenas** à côté du type de plateau. Fermé, le plateau reste celui posé sur l'imprimante : un projet .3mf ouvert ou les réglages d'un plateau ne peuvent plus le changer (avertissement si le projet en prévoyait un autre). Réglage partagé entre appareils.
- Slicer, outil **Pivoter comme Orca** (GLGizmoRotate) : trois cercles complets X/Y/Z autour de la pièce (rayon =
  demi-diagonale de la boîte englobante + 5 mm) avec une poignée sur le zéro, à la place des demi-anneaux et des anneaux
  extérieurs de TransformControls. Au survol ou au glisser d'un cercle : graduation fixe (trait tous les 5°, long tous
  les 10°), 8 rayons de cran, rayon de référence, arc et poignée sur l'angle, bulle « Z: 45.00 » ; seul le cercle utilisé
  reste affiché pendant le glisser. Crans d'Orca : 45° entre 1/3 et 2/3 du rayon, 5° sur la bande des graduations, libre
  ailleurs ; rotation au-delà de 180° possible. Cercle vu par la tranche : rotation de TransformControls par crans de 5°.
- Boutique : **variantes Matière × Couleur tirées du stock** (`app/boutique_stock.py`). Une fiche variable portant la méta
  `_printlab_mats` (grammes et prix par matière) reçoit une variante par bobine active des marques retenues (réglage
  `shop_vendors`, Bambu Lab par défaut) ; la finition devient une matière de vente (« PLA mat », « PLA Silk », « PLA Marbre »),
  la couleur prend son nom français et la teinte de la bobine (pastille), matières et couleurs sont triées. Une variante
  passe en rupture quand il reste moins que la pièce + 100 g (réglage `shop_margin_g`) et revient avec la bobine suivante.
  Synchro toutes les 15 min et `POST /api/catalogue/stock-sync` ; `GET /api/catalogue/stock-offers` liste l'offre.
- Boutique : page **« Nos couleurs »** (`/nos-couleurs/`) régénérée par la même synchro : une pastille par couleur en
  stock (≥ 150 g), rangée par matière de vente, avec la gamme et la référence Bambu Lab (`bambu_colors.json`) et un rendu
  : visuel officiel du fabricant (photo de la fiche filament, logos des coins effacés, envoyée une fois dans la
  médiathèque), pastille dessinée selon la finition à défaut. Mise à jour seulement quand l'offre change.
- **Boutique** (menu Boutique) : propositions de modèles Thingiverse à valider ou refuser ; une validation revérifie la licence
  (preuve datée), télécharge et conserve les fichiers, les découpe avec Orca pour chaque matière et crée la fiche produit en
  brouillon dans WooCommerce (photo, prix, poids, crédit de l'auteur). Calcul du prix de revient (méthode CNC Kitchen) avec
  le prix payé des bobines et la consommation électrique mesurée, réglages et simulateur.
- Boutique : modèles **Printables** et **MakerWorld** (lien collé ou API) en plus de Thingiverse ; licence vérifiée remix
  compris (la « Standard Digital File License » de MakerWorld est refusée), téléchargement avec la session du navigateur
  (cookies), renouvelée automatiquement pour Printables ; alerte quand une session expire. Un STEP publié avec un STL
  n'est plus découpé en double. Les photos MakerWorld (servies sans type d'image) sont gardées.

### Corrigé
- Boutique : un remix Thingiverse dont le modèle d’origine n’a pas pu être lu (délai dépassé) passait en « OUI » ; il est désormais
  « à vérifier », comme pour Printables et MakerWorld.
- Slicer : sans WebGL (accélération graphique coupée, pilote bloqué), un message explique comment réactiver la 3D au lieu d'un écran vide.
- Recherche Thingiverse : Cloudflare bloquait l'API depuis le serveur (empreinte TLS de Chrome via curl_cffi).

- **Notifications Web Push**, envoyées directement par PrintLab sans Home Assistant : Paramètres → Alertes →
  « Notifications sur cet appareil » → Activer (iPhone : iOS 16.4 ou plus, PrintLab ouvert depuis l'écran d'accueil).
  Plusieurs appareils peuvent s'abonner. Un appareil désinstallé est retiré tout seul. Les canaux Home Assistant
  restent utilisables en plus.
- Nouvelles alertes : **impression terminée** (avec la durée), **impression en erreur ou annulée**, **impression en pause**.
  Un appui sur la notification ouvre la page Imprimante.
- Paramètres → Alertes : interrupteur **« Alertes via Home Assistant »** pour couper les canaux HA sans effacer leur liste.
- Réglages partagés entre appareils : le thème, la période du tableau de bord, les réglages du Slicer (langue, panneaux repliés, raccourcis) et le projet en cours du Slicer sont maintenant enregistrés sur le serveur (`/api/prefs`). On les retrouve sur n'importe quel PC ou téléphone. Quand ils diffèrent, c'est la modification la plus récente qui gagne. Un projet Slicer vide n'écrase jamais un projet qui contient des objets.
- Slicer : **flèche au bord du plateau pour masquer / afficher le panneau latéral** (imprimante, filaments, réglages), afin de donner tout l'écran au plateau. Sur téléphone, la flèche est en bas. Raccourci Maj+Tab. L'état est mémorisé sur chaque appareil.
- Slicer : **plateau translucide vu de dessous** (Préparer et Aperçu), comme dans OrcaSlicer, pour voir la face inférieure des pièces. Il redevient opaque dès que la caméra repasse au-dessus.
- Slicer : **barre d'outils avec les icônes d'OrcaSlicer** (reprises de `resources/images` d'Orca, AGPL-3.0, couleurs adaptées au thème et à l'accent PrintLab ; `scripts/gen_orca_icons.py`), boutons rangés dans l'ordre d'Orca.
- Slicer : **souris comme dans Orca** : glisser un objet au clic gauche le déplace directement sur le plateau, glisser dans le vide fait tourner la vue, le bouton du milieu déplace la vue (comme le clic droit), la molette zoome. Rappel dans la fenêtre des raccourcis.
- Slicer : **barre d'outils identique à celle d'Orca** (même ordre, mêmes outils) : ajouter un plateau, ajouter / retirer une instance, séparer en objets, séparer en pièces, hauteur de couche variable, un bouton par peinture (supports, couture, fuzzy skin, couleurs). Les outils absents de la barre d'Orca passent dans un **menu clic droit sur l'objet** (supprimer, centrer, modificateur, SVG, simplifier, aligner, plages de hauteur, assembler). Annuler / rétablir, vues, raccourcis et aide sont en haut à droite, à côté de « Projet ».
- Slicer : **menu clic droit d'Orca** sur une pièce : Cloner… (nombre de copies + disposition, Ctrl+K), Instances ▸ (ajouter, retirer, définir le nombre), Centrer, Transformer ▸ (miroirs, orienter, poser sur une face), Aligner/Répartir, Modifier ▸ (séparer, couper, booléen, simplifier, réparer, texture, assembler, export STL), Supprimer, Ajouter une pièce / partie négative / modificateur / bloqueur / générateur de supports ▸ (charger, cube, cylindre, sphère, cône, disque, tore, texte, SVG), Modificateur de plage de hauteur, Changer de filament ▸, paramètres de l'objet (modifier, copier, coller), Plus ▸ (peintures, hauteur variable, oreilles…). Nouvelles formes : cône, disque, tore.
- Slicer : en mode Déplacer, **la pièce reste posée sur le plateau** (plus de flèche verticale ni de poignée libre).
- Slicer façon Orca, **barre du haut** : onglets Préparer / Aperçu / Imprimante avec les icônes d'Orca, à gauche ; boutons **« Découper le plateau »** et **« Imprimer le plateau »** en haut à droite avec leur flèche d'options (découper tous les plateaux ; envoyer sans lancer, file d'attente, exporter le G-code ou le 3MF).
  Comme dans Orca, « Découper » est grisé quand le plateau est déjà découpé et à jour, et « Imprimer » tant qu'il ne l'est pas. Déplacer, ajouter ou modifier une pièce après la découpe marque l'aperçu comme périmé (bandeau « Modifié depuis la découpe »).
- Slicer : **le panneau latéral reste affiché dans l'Aperçu** (comme Orca). La légende et l'estimation sont regroupées dans une colonne sombre à droite, façon Orca.
- Slicer : **cadrage de caméra d'Orca** (de face, plongée de 40°, plateau entier, champ étroit) dans Préparer et l'Aperçu. L'Aperçu garde le plateau entier au lieu de zoomer sur la pièce.
- Slicer : **panneaux d'outil d'Orca**. Déplacer (M), Pivoter (R) et Redimensionner (S) ouvrent un panneau sous la barre d'outils : Monde X/Y/Z, Position ; rotation Relative / Absolue ; Échelle % / Taille mm / échelle uniforme ; bouton Terminé. Un second clic, Échap ou Terminé ferme l'outil. Au départ aucun outil n'est actif : on sélectionne et on glisse les pièces directement, comme dans Orca.
- Slicer : **infos de l'objet en bas à droite** (nom, taille, volume, triangles), comme Orca. Le panneau peut être réduit ou fermé.
- Slicer : **repères sur chaque plateau** (Orca). Nom en haut à gauche (« Sans titre », clic pour renommer), colonne d'icônes à droite (supprimer, orienter, disposer, réglages du plateau) et grand numéro « 01 » posé sur le plateau, même avec un seul plateau.
- Slicer : en mode « Objet », **la liste des objets passe dans le panneau latéral**, au-dessus des réglages de l'objet (mode Objects d'Orca). Le bouton Objet s'active dès qu'il y a une pièce et sélectionne la première si besoin.
- Slicer : **icônes d'Orca devant chaque groupe de réglages** (Hauteur de couche, Couture, Précision…), d'après la table de `Tab.cpp` d'Orca. Les réglages sont en retrait sous leur groupe, comme dans Orca.
- Slicer : **cube de navigation** en bas à gauche de Préparer et de l'Aperçu (Dessus, Face, Droite…), comme le navigateur 3D d'Orca. Il suit la caméra ; un clic sur une face oriente la vue.
  Les libellés longs (« Dessous », « Arrière ») sont réduits pour tenir dans la face.
- Slicer : **équerres de sélection** blanches aux coins de la boîte englobante de la pièce sélectionnée (Orca).
- Slicer : **surbrillance au survol**. La pièce sous la souris s'éclaircit, comme dans Orca.
- Slicer : **Préparer et l'Aperçu partagent la caméra**, comme Orca. Passer d'un onglet à l'autre garde le même point de vue.
- Slicer : **touches 0 à 6 sans Ctrl pour changer de vue**, comme Orca (défaut, dessus, dessous, face, arrière, gauche, droite). Ctrl+0…6 marche toujours. L'Aperçu accepte maintenant toutes ces vues.
- Slicer : panneau Déplacer, **ligne « Plateau » d'Orca** : aligner la pièce à gauche, au centre ou à droite du plateau, et à l'avant, au centre ou à l'arrière (icônes d'Orca, marge de 2 mm).
- Slicer : en-têtes du panneau latéral avec les icônes d'Orca (Imprimante, Filaments, Traitement). La section « Réglages » s'appelle maintenant **« Traitement »**, comme dans Orca (« Process » en anglais).
- Slicer, Aperçu : la légende « Type de ligne » affiche, comme Orca, les colonnes **Temps, %, Utilisation (m et g)** pour chaque type de ligne. Les valeurs sont identiques à celles d'Orca.
- Slicer, Aperçu : **vignettes des plateaux en haut à gauche**, comme Orca. Un clic affiche l'aperçu de ce plateau, ou le découpe s'il ne l'est pas encore (vignette grisée).
- Séchage : « chauffe douce ». La température de la résistance de la Box est plafonnée à la consigne + 15 °C (70 °C au maximum). Le chauffage est coupé au-delà de ce plafond, puis relancé quand elle est redescendue de 8 °C. Auparavant, l'air soufflé sur les bobines dépassait 100 °C pour une consigne de 45 °C.

### Modifié
- Séchage de la Box : température réglable par pas de 5 °C ; valeur par défaut 45 °C (adaptée au PLA) au lieu de 50 °C.

### Corrigé
- Slicer : Échap annule maintenant « Poser sur une face » (le mode restait actif et empêchait de glisser les pièces).
- Slicer en anglais : 108 libellés récents du Slicer (menu clic droit, outils, etc.) manquaient dans le dictionnaire commun et restaient en français ; `scripts/sync_slicer_i18n.mjs` les recopie.
- Box : une bobine associée à la main à un emplacement n'est plus remplacée par l'association automatique quand la Box
  garde les infos de la bobine précédente (puce RFID illisible ou arrachée). L'association automatique reprend dès que la
  Box annonce autre chose (nouvelle puce lue, synchronisation).

## [1.3.0] — 2026-11-21

### Ajouté
- Slicer : **cadenas** à côté du type de plateau. Fermé, le plateau reste celui posé sur l'imprimante : un projet .3mf ouvert ou les réglages d'un plateau ne peuvent plus le changer (avertissement si le projet en prévoyait un autre). Réglage partagé entre appareils.
- **Appli installable (PWA)** : icône sur l'écran d'accueil (iOS, Android), plein écran, barre d'onglets en bas sur téléphone,
  session prolongée à chaque utilisation.
- Lecture des puces d'origine Bambu Lab documentée : elle repose sur le micrologiciel de Box et le module Klipper du projet
  [Valve Oil](https://github.com/thelegendtubaguy/valve-oil) (GPL-3.0, thelegendtubaguy), non inclus dans PrintLab.

### Modifié
- Le choix de la langue passe de la barre du haut à **Paramètres → Apparence → Langue**.
- README et docs/RFID.md : nouvelles fonctions décrites, guide d'installation de la lecture des puces Bambu Lab avec le micrologiciel
  de Box de Valve Oil, crédits Valve Oil.

## [1.2.0] — 2026-11-21

### Ajouté
- Slicer : **cadenas** à côté du type de plateau. Fermé, le plateau reste celui posé sur l'imprimante : un projet .3mf ouvert ou les réglages d'un plateau ne peuvent plus le changer (avertissement si le projet en prévoyait un autre). Réglage partagé entre appareils.
- **Séchage au lancement d'une impression** : dans la fenêtre « Lancer l'impression », sécher la Box **avant** (l'impression
  démarre automatiquement à la fin du séchage, avec une alerte) ou **pendant** l'impression. Température et durée proposées
  selon les matières du fichier ; impression programmée visible et annulable sur la page Box.
- **RFID Bambu Lab** : avec le micrologiciel de Box du projet [Valve Oil](https://github.com/thelegendtubaguy/valve-oil) (GPL-3.0, thelegendtubaguy), les puces d'origine des bobines Bambu Lab sont lues et la bobine
  correspondante du stock est associée automatiquement à l'emplacement (voir docs/RFID.md).
- **Fichiers à imprimer** : glisser-déposer vers un dossier, fenêtre « Déplacer » avec arborescence, vignette de dossier en
  mosaïque, actions au survol (sélection, imprimer, renommer, supprimer) et actions groupées.

### Corrigé
- Erreurs 500 aléatoires : une connexion SQLite par thread.
- Unités Mo/Go/Ko affichées MB/GB/KB en anglais.

## [1.1.0] — 2026-11-20

### Ajouté
- Slicer : **cadenas** à côté du type de plateau. Fermé, le plateau reste celui posé sur l'imprimante : un projet .3mf ouvert ou les réglages d'un plateau ne peuvent plus le changer (avertissement si le projet en prévoyait un autre). Réglage partagé entre appareils.
- **Interface en anglais** : bouton EN / FR dans la barre du haut, pour toute l'application, Slicer compris
  (langue du navigateur par défaut). Pages, fenêtres, confirmations, messages d'erreur du serveur et contenus de l'Atelier.
- Dates et nombres affichés au format de la langue choisie.
- README en anglais ([README.en.md](README.en.md)).

## [1.0.0] — 2026-11-19

Première version publique.

### Ajouté
- Slicer : **cadenas** à côté du type de plateau. Fermé, le plateau reste celui posé sur l'imprimante : un projet .3mf ouvert ou les réglages d'un plateau ne peuvent plus le changer (avertissement si le projet en prévoyait un autre). Réglage partagé entre appareils.
- Gestion des bobines, filaments et fabricants : assistant avec catalogue intégré (SpoolmanDB), pesée, fiabilité du poids,
  photos officielles, historique modifiable, export CSV, alertes de stock bas.
- Factures PDF : lecture, récapitulatif à valider, intégration au stock avec le prix réellement payé.
- Imprimante Klipper/Moonraker : vue en direct dessinée, caméra, temps restant fiable, fichiers à imprimer, journal des impressions
  (coût matière et électrique), sauvegardes de configuration, actions d'écriture optionnelles avec garde-fous.
- QIDI Box : vue dessinée avec niveau des bobines, association emplacement ↔ bobine, synchronisation avec l'imprimante,
  bobine de relais, suivi de consommation par emplacement, séchage, étiquettes RFID.
- Slicer web basé sur le moteur OrcaSlicer : plateaux multiples, projets 3MF compatibles Orca, multi-couleurs, peinture,
  outils 3D, aperçu des couches, calibrations, envoi à l'imprimante avec choix des emplacements de la Box.
- Atelier (entretien), recherche de modèles 3D, alertes Home Assistant, API compatible Spoolman, import Spoolman, thèmes.
