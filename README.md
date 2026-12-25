# Post CSV

Outil Windows pour tracer et comparer des essais enregistrés dans des fichiers CSV, sans écrire de code. Il est fait pour les campagnes de mesures : des dizaines de fichiers, des dizaines de capteurs par fichier.

![Deux groupes d'essais comparés, avec une famille de couleurs par groupe](docs/captures/courbes.png)

*Toutes les données montrées ici sont fictives.*

## Ce qu'il fait

- **Tracer n'importe quel capteur**, selon le temps ou selon un autre capteur, avec un second axe Y si besoin.
- **Préparer des listes de graphes** à réutiliser sur d'autres essais, et créer d'un coup un graphe par capteur.
- **Grouper les fichiers**, par exemple tous les essais d'une machine, et comparer des groupes ou des essais seuls.
- **Recaler les essais** sur un temps d'intérêt (H0, H1…) et limiter la période affichée.
- **Repérer un essai qui s'écarte des autres** : le mettre en rouge, face à la moyenne des autres et à leur écart-type.
- **Comparer les valeurs clés** en barres ou en tableau : moyenne, écart-type, minimum, maximum et étendue.
- **Calculer et lisser** : grandeurs obtenues par une formule entre capteurs, moyenne glissante. Les CSV ne sont jamais modifiés.
- **Copier et exporter** : une image dans PowerPoint avec Ctrl + C, toute une série en PNG, les valeurs vers Excel.

| Un essai face à la moyenne des autres | Valeurs clés par essai |
|---|---|
| ![Bande de référence et essai en rouge](docs/captures/bande_de_reference.png) | ![Histogrammes de quatre capteurs](docs/captures/histogramme.png) |

Un mode sombre est disponible. Les images copiées et exportées restent sur fond blanc.

![La même comparaison en mode sombre](docs/captures/mode_sombre.png)

## Installation

1. Installer [Python](https://www.python.org/downloads/) 3.11 ou plus récent, en 64 bits (Anaconda convient aussi).
2. Télécharger ce projet : bouton **Code**, puis **Download ZIP**, et extraire le dossier. Ou, avec Git : `git clone https://github.com/AChauvin78/Post_csv.git`
3. Double-cliquer sur `Lancer_Post_csv.bat`.

Le premier lancement installe les composants nécessaires dans le dossier `.venv` : il faut Internet et quelques minutes. Les suivants sont directs.

## Premiers pas

Au premier démarrage, l'outil ouvre les essais d'exemple d'une pompe.

1. Cocher des fichiers en bas à gauche.
2. Choisir une configuration en haut à gauche, puis passer d'un graphe à l'autre avec « Suivant ».
3. Dans « Recaler sur », choisir H0 pour superposer les démarrages.
4. Cliquer sur « Comparer… » pour opposer des essais ou des groupes.
5. Appuyer sur Ctrl + C au-dessus d'un graphe, puis le coller dans PowerPoint.

Pour ses propres essais : « Choisir un dossier… ». La première colonne de chaque CSV est le temps en secondes, les autres sont les capteurs, avec leurs titres sur la première ligne. Le séparateur et la virgule décimale sont reconnus automatiquement.

**Tout le reste est dans le [mode d'emploi](docs/mode_d_emploi.md)** : [format des CSV et fichiers H0, H1…](docs/mode_d_emploi.md#format-des-csv), [groupes de fichiers](docs/mode_d_emploi.md#groupes-de-fichiers), [configurations](docs/mode_d_emploi.md#configurations-de-graphes), [bande de référence](docs/mode_d_emploi.md#bande-de-référence), [grandeurs calculées](docs/mode_d_emploi.md#grandeurs-calculées), [export](docs/mode_d_emploi.md#copier-et-exporter).

## Données d'exemple

`donnees_exemple` contient des essais **fictifs** d'une pompe, neuve ou usée, à plusieurs régimes. H0 est le démarrage, H1 le début de fermeture de la vanne et H2 la fin. Certains fichiers ont volontairement un capteur absent, une coupure de mesure, une cadence différente ou le format d'Excel français.

Pour tester avec beaucoup de données (40 essais, 50 capteurs, environ 70 Mo), lancer `.venv\Scripts\python outils\generer_gros_exemple.py`, puis ouvrir le dossier `donnees_exemple_40_essais`.

## Pour modifier l'outil

Le code est en Python, avec [PySide6](https://doc.qt.io/qtforpython-6/) pour les fenêtres et [pyqtgraph](https://www.pyqtgraph.org/) pour les graphes. Les noms et les commentaires sont en français.

| Fichier de `post_csv/` | Rôle |
|---|---|
| `donnees.py`, `donnees_format.py` | Lecture des CSV, détection de l'encodage et du séparateur |
| `reperes.py` | Temps d'intérêt et limites de temps |
| `configurations.py` | Enregistrement des configurations, des groupes et des formules |
| `calculs.py` | Valeurs clés, lissage, bande de référence et formules |
| `couleurs.py` | Couleurs et types de trait des courbes |
| `theme.py`, `theme.qss` | Thèmes clair et sombre, apparence des fenêtres |
| `graphes.py` | Zone de tracé : disposition, survol et images |
| `habillage.py` | Couleur, trait et ligne de légende de chaque courbe |
| `courbes.py`, `vues.py` | Dessin des courbes ; zoom et axes |
| `legende.py` | Légende à côté des graphes |
| `histogramme.py`, `tableau.py` | Barres ; tableau et classeur Excel |
| `edition.py`, `capteurs.py` | Fenêtres « Style des courbes », « Lissage » et « Grandeurs calculées » |
| `widgets.py` | Éléments d'interface communs |

| Fichier de `post_csv/fenetre/` | Rôle dans la fenêtre principale |
|---|---|
| `principale.py` | Dossier ouvert, réglages retenus et onglets généraux |
| `panneaux.py` | Construction des boutons et des listes |
| `choix_fichiers.py` | Groupes, comparaison et mise en rouge |
| `choix_configurations.py` | Configurations, défilement et onglet « Composer » |
| `affichage.py` | Lecture des mesures choisies, tracé et messages |
| `valeurs.py` | Préparation des histogrammes |
| `export.py` | Copie et export |
| `dialogues.py`, `commun.py` | Boîtes de dialogue ; constantes partagées |

Tests : `.venv\Scripts\python -m pip install pytest`, puis `.venv\Scripts\python -m pytest`.

`outils/` contient les programmes qui recréent les données d'exemple et les captures de cette page.
