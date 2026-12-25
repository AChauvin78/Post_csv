# Post CSV

Outil avec interface graphique pour tracer et comparer des mesures enregistrées dans des fichiers CSV.

## Installation et lancement (Windows)

1. Installer [Python](https://www.python.org/downloads/) 3.11 ou plus récent (Anaconda convient aussi).
2. Double-cliquer sur `Lancer_Post_csv.bat`. Le premier lancement installe les dépendances dans le dossier `.venv` et prend quelques minutes. Les suivants sont directs.

Au premier démarrage, l'outil ouvre `donnees_exemple`. Ensuite, il rouvre le dernier dossier utilisé.

## Format des CSV

- Tous les fichiers sont dans un même dossier. Les sous-dossiers ne sont pas lus.
- La première ligne contient les titres des colonnes.
- La première colonne est le temps en secondes, quel que soit son titre. Les autres sont des capteurs.
- Séparateur virgule, point-virgule ou tabulation, décimales avec point ou virgule : c'est détecté automatiquement.
- Les fichiers peuvent avoir des capteurs, des durées et des cadences différents. Un même capteur doit porter exactement le même titre dans tous les fichiers.

### Temps d'intérêt (H0, H1, etc.)

Les fichiers `H0.csv`, `H1.csv`, etc., placés dans le même dossier, donnent les temps d'intérêt. Ils n'apparaissent pas dans la liste des essais. Formats acceptés, avec ou sans ligne de titres :

- une ligne par essai : nom du fichier d'essai, puis temps en secondes ;
- une colonne par essai : noms en titres, temps sur la ligne suivante ;
- un seul temps, valable pour tous les essais.

## Utilisation

Deux onglets en haut de la fenêtre : **Courbes**, pour tracer les mesures, et **Histogramme**, pour comparer leurs valeurs clés. Les fichiers cochés, les groupes, la mise en rouge et les limites de temps sont communs aux deux.

### Au quotidien

1. Choisir une **configuration** : c'est une liste de graphes, avec ses limites de temps.
2. Choisir un **groupe de fichiers** au-dessus de la liste des fichiers, ou cocher des fichiers.
3. Faire défiler les graphes avec « Précédent » et « Suivant », ou Alt + ← et Alt + →. Un zoom sur l'axe X est gardé si le graphe suivant a le même axe X.

Les deux choix sont indépendants : changer de configuration garde les fichiers, et changer de groupe garde les graphes. Pour afficher plusieurs graphes ensemble : Ctrl + clic ou Maj + clic dans la liste, Ctrl + A pour tous. Sur un écran large, ils se rangent en colonnes. L'outil rouvre la dernière configuration et les derniers fichiers utilisés.

### Groupes de fichiers

Un groupe est une liste de CSV enregistrée sous un nom, par exemple tous les essais de la machine 1.

- **Créer** : cocher les fichiers, puis « Gérer les groupes > Enregistrer les fichiers cochés… ». Pour aller vite, taper « machine1 » dans le filtre et cliquer sur « Tout ».
- **Mettre à jour** : le choisir, cocher ou décocher des fichiers, puis l'enregistrer sous le même nom. Un nouveau CSV n'est pas ajouté tout seul.

- **Comparer…** : cocher ce qu'on veut voir ensemble, sans rien enregistrer.
  - Des fichiers seuls, pour une vérification rapide entre deux essais. Le filtre aide à les trouver, et aucun groupe n'est nécessaire.
  - Un fichier face à un groupe, par exemple un essai et toute la machine 1. Il a sa propre couleur et passe devant, même s'il fait partie du groupe.
  - Plusieurs groupes, par exemple la machine 1 et la machine 2, avec une famille de couleurs par groupe (des bleus, des ocres, des verts…) et une nuance par fichier. Un clic sur le nom du groupe dans la légende le masque en entier, un clic sur un fichier ne masque que lui. Un fichier présent dans deux groupes prend la couleur du premier. Pour revenir à des couleurs sans lien avec les groupes, choisir un seul groupe dans la liste.

### Mettre un essai ou une machine en rouge

« Mettre en rouge », sous la liste des fichiers, trace un fichier ou un groupe en rouge devant les autres, pour le comparer à toute la famille. Un clic droit sur un fichier fait la même chose. Le rouge est réservé à cet usage et se retrouve dans les images copiées et exportées. Exemple : cocher tous les fichiers, puis choisir le groupe de la machine 1.

Seuls les fichiers cochés et les groupes qui en contiennent une partie sont proposés : si tout était en rouge, il n'y aurait plus rien à comparer.

### Bande de référence

« Bande de référence », sous la liste des fichiers, résume les essais au lieu de tracer toutes leurs courbes : une ligne pour leur moyenne à chaque instant, et une zone colorée de ± 1 écart-type entre les essais. Exemple : choisir le groupe de la machine 1, mettre en rouge l'essai à vérifier, recaler sur H0 et choisir « À la place des essais ». Là où le rouge sort de la zone, il s'écarte des autres. C'est un repère, pas une preuve de défaut : un essai normal en sort aussi par moments.

- **Avec les essais** : garde aussi leurs courbes, plus pâles.
- **Essais comptés** : les fichiers cochés, sauf celui ou ceux en rouge. En comparant des groupes, il y a une bande par groupe, et les fichiers comparés seuls n'y comptent pas.
- **Essais de durées ou de cadences différentes** : chaque essai est interpolé entre ses mesures, jamais prolongé. La zone est plus claire là où il manque des essais : la moyenne peut y faire un saut quand un essai commence ou se termine. Elle s'arrête là où il reste moins de 3 essais, ou moins de la moitié du groupe. Passer la souris sur la moyenne donne le nombre d'essais.
- **Recalage** : sans « Recaler sur », la moyenne peut mélanger des instants différents. La légende le signale, y compris dans les images.
- Elle n'existe que pour les graphes selon le temps, avec les essais superposés. En fonction d'un autre capteur, l'axe X peut repasser plusieurs fois par la même valeur, et une moyenne n'aurait pas de sens clair.

Le lissage est appliqué avant le calcul. Le choix est retenu pour ce dossier sur ce PC, et la bande se retrouve dans les images copiées et exportées.

### Configurations de graphes

Le bouton « Gérer », à côté du choix de la configuration :

- **Nouvelle…** crée une configuration vide, **Dupliquer…** reprend les graphes de celle affichée.
- **Enregistrer les temps** : retrouver les limites de temps et le recalage actuels à chaque fois que cette configuration est choisie.

Dans les versions précédentes, une configuration contenait aussi des fichiers. À l'ouverture, ces listes sont transformées en groupes de fichiers.

### Tracer tous les capteurs d'un coup

- **« Tous les capteurs selon le temps »** : cette configuration est toujours proposée, sans rien créer. Elle contient un graphe temporel pour chaque capteur du dossier et s'applique aux fichiers déjà cochés. Elle ne se modifie pas : la dupliquer pour en faire une version à soi.
- **« Créer un graphe par capteur… »** : ajoute à la configuration un graphe par capteur, avec le même axe X. Choisir le temps, ou un capteur comme la vitesse de rotation pour tracer tous les autres en fonction d'elle. Tous les capteurs sont cochés au départ, et ceux qui ont déjà leur graphe ne sont pas proposés.

Un capteur peut manquer dans certains CSV : les fichiers qui l'ont sont tracés, et le bas de la fenêtre signale les autres. Un graphe grisé n'a aucune donnée dans les fichiers cochés, et le défilement le saute.

### Tracer un graphe particulier : onglet « Composer un graphe »

Choisir l'axe X (le temps ou un capteur), les capteurs en Y et l'affichage : un graphe par capteur, un graphe par fichier, ou tout sur un seul graphe. Le graphe s'affiche directement avec les fichiers cochés.

**Deux échelles différentes** : pour tracer ensemble une pression vers 2 bar et une température vers 300 K, cocher les deux capteurs, puis choisir la température dans « Axe Y de droite ». Elle a alors sa propre échelle, et la légende indique l'axe de chaque capteur. Ce choix est enregistré avec le graphe. La molette dans le graphe zoome les deux échelles ; au-dessus d'un axe, seulement la sienne.

L'enregistrer est facultatif : « Ajouter » le met dans une configuration existante ou dans une nouvelle. Pour changer un graphe existant, double-cliquer dessus ou utiliser « Modifier… ».

### Comparer les valeurs clés : onglet « Histogramme »

**Configurations d'histogrammes** : elles s'utilisent comme celles des graphes, avec les mêmes boutons, et sont enregistrées à part. Choisir une configuration et un groupe de fichiers, puis faire défiler avec « Précédent » et « Suivant ». Chaque histogramme retient ses capteurs, sa valeur, une barre par essai ou par groupe, et ses options. « Tous les capteurs, moyenne par essai » est toujours proposée. « Créer un histogramme par capteur… » en ajoute une série d'un coup, et « Exporter > Tous les histogrammes de la configuration… » en fait des images.

**Passer des courbes à l'histogramme** : « Voir en histogramme », en haut de la fenêtre, montre les capteurs affichés en Y avec les mêmes fichiers et la même période. « Voir en courbes » fait l'inverse, selon le temps. Recliquer ramène au graphe de départ, avec son axe X, tant qu'on n'a pas changé de capteurs. Les configurations enregistrées ne changent pas.

Les onglets « Courbes » et « Histogramme », eux, gardent chacun leur configuration et retrouvent ce qu'ils affichaient. La période suit d'un onglet à l'autre, sauf vers une configuration enregistrée, qui retrouve la sienne.

Dans « Composer un histogramme », cocher les capteurs et choisir la valeur : moyenne, écart-type, minimum, maximum ou étendue (maximum - minimum). Chaque capteur a sa propre échelle, donc une pression et une température se comparent côte à côte. Les couleurs sont celles des courbes. Passer la souris sur une barre donne toutes ses valeurs.

- **Une barre par essai** : chaque fichier coché, rangé par groupe si on en compare.
- **Une barre par groupe** : pour comparer des machines ou des campagnes. Ce sont les groupes choisis dans « Comparer… », sinon tous ceux qui contiennent des fichiers cochés, et seuls les fichiers cochés comptent. Des points montrent la valeur de chaque essai. La moyenne d'un groupe est la moyenne des moyennes de ses essais : un essai long ne pèse pas plus qu'un court. Son écart-type est la moyenne de ceux des essais. Le minimum et le maximum sont ceux de tout le groupe.
- **Écart-type** : ajoute aux moyennes un trait de ± 1 écart-type, celui des mesures de l'essai, ou celui entre les moyennes des essais pour un groupe.
- **Échelle depuis zéro** : à décocher pour voir de petits écarts entre de grandes valeurs, par exemple des températures vers 300 K.
- **Tableau** : toutes les valeurs en chiffres. Cliquer sur un titre pour trier. « Copier » les met dans le presse-papiers, à coller dans Excel.
- **Exporter > Les valeurs vers Excel…** : un classeur avec toutes les valeurs, une feuille par valeur clé (essais en lignes, capteurs en colonnes) et le rappel de la période.

Le calcul porte toujours sur les mesures brutes entre les limites de temps, même si les courbes sont lissées. L'écart-type est celui d'ECARTYPE.STANDARD dans Excel.

### Lisser une mesure bruitée

« Lissage… », sous la légende des courbes : choisir une durée et les capteurs. Chaque mesure est remplacée par la moyenne des mesures voisines sur cette durée (moyenne glissante centrée, qui ne décale pas la courbe dans le temps, mais arrondit les pics plus courts que la durée). Les CSV ne changent pas. Le nom du capteur indique « lissé 0.5 s » sur le graphe et dans les images. Le réglage est retenu pour ce dossier sur ce PC.

### Grandeurs calculées

« Grandeurs calculées… », sous les listes de capteurs, crée une grandeur à partir des capteurs. Double-cliquer sur un capteur l'insère entre crochets dans la formule :

- écart de pression : `[Pression sortie (bar)] - [Pression entrée (bar)]`
- conversion : `[Température (°C)] + 273,15`

Opérations : `+ - * / ^` et parenthèses. Fonctions : `racine`, `abs`, `exp`, `ln`, `log10`, `sin`, `cos`, `tan` (en radians), `min` et `max` (deux valeurs séparées par « ; »), et la constante `pi`. Le calcul se fait instant par instant, sur les mesures brutes. Une grandeur calculée s'utilise ensuite comme un capteur, y compris dans une autre formule. Elle n'existe que dans les fichiers qui ont tous les capteurs nécessaires. Enregistrer sous un autre nom en crée une deuxième. Les formules sont dans `post_csv_capteurs_calcules.json`, dans le dossier des CSV.

### Copier et exporter

- **Copier** : met l'image affichée dans le presse-papiers, à coller dans PowerPoint ou Word. Avec Ctrl + C, seul le graphe sous la souris est copié.
- **Exporter > Tous les graphes de la configuration…** : enregistre une image PNG par graphe, avec les fichiers cochés, dans un nouveau sous-dossier « configuration - groupe » du dossier choisi. Les limites de temps s'appliquent, pas le zoom.
- **Exporter > L'image affichée…** : enregistre ce qui est à l'écran, zoom compris.

### Limites de temps

Au-dessus des graphes, choisir le début et la fin : un temps d'intérêt avec un décalage (par exemple H1 - 2 s), ou un temps fixe. Elles s'appliquent à tous les graphes, y compris capteur contre capteur. Un essai qui n'a pas le temps demandé n'est pas tracé, et le bas de la fenêtre le signale.

### Recaler les essais

« Recaler sur » H0 (ou H1, etc.) prend ce temps d'intérêt comme temps 0 de chaque essai : les courbes se superposent même si les essais ont démarré à des instants différents. Un temps fixe dans les limites se lit alors après recalage. Un essai sans valeur dans H0.csv n'est pas tracé, et le bas de la fenêtre le signale.

### Lire les graphes

- **Zoom** : molette pour zoomer, glisser pour déplacer, clic droit + glisser pour étirer un axe. « Vue complète » annule le zoom.
- **Couleurs** : chaque fichier a sa propre couleur, sans répétition. Le type de trait (plein, tirets, points…) distingue seulement les capteurs, quand il y en a plusieurs sur le même graphe. Avec un seul fichier, ou un graphe par fichier, c'est la couleur qui distingue les capteurs.
- **Lire une valeur** : passer la souris près d'une courbe. Elle s'épaissit et passe au premier plan, avec le nom de son fichier. Au-delà de 6 courbes, les autres s'estompent.
- **Style des courbes…**, sous la légende : pour un cas particulier, choisir à la main la couleur, l'épaisseur, le type de trait et les points de certaines courbes. Un clic droit sur une ligne de la légende l'ouvre directement sur cette courbe. Le réglage vaut pour tous les graphes et les images exportées, et il est retenu pour ce dossier sur ce PC. « Style automatique » l'annule.
- **Légende** : à droite des graphes, et commune à tous ceux affichés. Passer la souris sur une ligne met la courbe en avant, cliquer la masque ou la remontre. Elle est aussi à côté du graphe dans les images copiées et exportées, sans les courbes masquées.
- **Actualiser (F5)** : relit les CSV modifiés, ajoutés ou supprimés, en gardant la sélection et le zoom. Avec « Auto », c'est fait dès qu'un fichier change.

Les configurations de graphes sont enregistrées dans `post_csv_configurations.json`, celles d'histogrammes dans `post_csv_histogrammes.json` et les groupes de fichiers dans `post_csv_groupes.json`, dans le dossier des CSV.

## Données d'exemple

`donnees_exemple` contient des essais **fictifs** d'une pompe, neuve ou usée, à plusieurs régimes. H0 est le démarrage, H1 le début de fermeture de la vanne et H2 la fin. Certains fichiers ont volontairement un capteur absent, une coupure de mesure, une cadence différente ou le format d'Excel français. Pour les recréer : `.venv\Scripts\python outils\generer_exemples.py`.

Pour tester avec beaucoup de données (40 essais, 50 capteurs, environ 70 Mo) : `.venv\Scripts\python outils\generer_gros_exemple.py`, puis ouvrir le dossier `donnees_exemple_40_essais`.

## Organisation du code

| Fichier | Rôle |
|---|---|
| `post_csv/donnees.py` | Lecture des CSV |
| `post_csv/donnees_format.py` | Détection de l'encodage et du séparateur |
| `post_csv/reperes.py` | Temps d'intérêt et limites de temps |
| `post_csv/configurations.py` | Enregistrement des configurations et des groupes de fichiers |
| `post_csv/calculs.py` | Valeurs clés, lissage, bande de référence et formules |
| `post_csv/graphes.py` | Tracé des courbes |
| `post_csv/histogramme.py` | Barres, tableau et export Excel |
| `post_csv/capteurs.py` | Fenêtres « Grandeurs calculées » et « Lissage » |
| `post_csv/widgets.py` | Éléments d'interface communs |
| `post_csv/fenetre.py` | Fenêtre et boutons |
| `post_csv/edition.py` | Réglage à la main de certaines courbes |
| `post_csv/legende.py` | Légende à côté des graphes |
| `post_csv/style.py` | Couleurs et apparence |

Tests : `.venv\Scripts\python -m pip install pytest`, puis `.venv\Scripts\python -m pytest`.
