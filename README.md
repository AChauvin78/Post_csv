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

### Au quotidien : onglet « Configuration »

Une configuration réunit un groupe de fichiers CSV et un groupe de graphes, par exemple tous les essais d'une campagne sur une machine.

1. Choisir une configuration. Elle coche ses fichiers, règle les limites de temps et liste ses graphes.
2. Cliquer sur un graphe pour l'afficher. Ctrl + clic ou Maj + clic pour en afficher plusieurs, Ctrl + A pour tous.
3. Faire défiler les graphes avec « Précédent » et « Suivant », ou Alt + ← et Alt + →. Un zoom sur l'axe X est gardé si le graphe suivant a le même axe X.

### Groupes de fichiers

Un groupe est une liste de CSV enregistrée sous un nom, par exemple tous les essais de la machine 1.

- **Créer** : cocher les fichiers, puis « Enregistrer le groupe… ». Pour aller vite, taper « machine1 » dans le filtre et cliquer sur « Tout ».
- **Utiliser** : le choisir dans la liste déroulante au-dessus des fichiers. Il remplace les fichiers cochés, et les graphes affichés restent les mêmes.
- **Mettre à jour** : le choisir, cocher ou décocher des fichiers, puis l'enregistrer sous le même nom. Un nouveau CSV n'est pas ajouté tout seul.

Une configuration créée ou enregistrée pendant qu'un groupe est choisi reste liée à ce groupe : elle suit ses mises à jour.

### Créer une configuration

- **Nouvelle…** : cocher les fichiers, créer la configuration, puis y ajouter des graphes.
- **Dupliquer…** : reprendre les mêmes graphes pour une autre machine ou une autre campagne. Cocher les fichiers de cette machine, puis dupliquer : la nouvelle configuration reçoit les graphes et les fichiers cochés, et celle d'origine ne change pas.

Cocher d'autres fichiers ou changer les limites ne modifie pas la configuration, sauf en cliquant sur « Enregistrer ». « Garder ces fichiers en changeant de configuration » permet d'appliquer les graphes d'une autre configuration aux fichiers déjà cochés.

### Tracer tous les capteurs d'un coup

- **« Tous les capteurs selon le temps »** : cette configuration est toujours proposée, sans rien créer. Elle contient un graphe temporel pour chaque capteur du dossier et s'applique aux fichiers déjà cochés. Elle ne se modifie pas : la dupliquer pour en faire une version à soi.
- **« Créer un graphe par capteur… »** : ajoute à la configuration un graphe par capteur, avec le même axe X. Choisir le temps, ou un capteur comme la vitesse de rotation pour tracer tous les autres en fonction d'elle. Tous les capteurs sont cochés au départ, et ceux qui ont déjà leur graphe ne sont pas proposés.

Un capteur peut manquer dans certains CSV : les fichiers qui l'ont sont tracés, et le bas de la fenêtre signale les autres. Un graphe grisé n'a aucune donnée dans les fichiers cochés, et le défilement le saute.

### Ajouter un graphe : onglet « Composer un graphe »

Choisir l'axe X (le temps ou un capteur), les capteurs en Y et l'affichage : un graphe par capteur, un graphe par fichier, ou tout sur un seul graphe. L'aperçu suit chaque clic. « Ajouter à la configuration » enregistre aussitôt le graphe.

Pour changer un graphe existant, double-cliquer dessus ou utiliser « Modifier… ».

### Limites de temps

Au-dessus des graphes, choisir le début et la fin : un temps d'intérêt avec un décalage (par exemple H1 - 2 s), ou un temps fixe. Elles s'appliquent à tous les graphes, y compris capteur contre capteur. Un essai qui n'a pas le temps demandé n'est pas tracé, et le bas de la fenêtre le signale.

### Lire les graphes

- **Zoom** : molette pour zoomer, glisser pour déplacer, clic droit + glisser pour étirer un axe. « Vue complète » annule le zoom.
- **Lire une valeur** : passer la souris près d'une courbe.
- **Masquer une courbe** : cliquer sur son trait dans la légende. La légende peut être déplacée.
- **Actualiser (F5)** : relit les CSV modifiés, ajoutés ou supprimés, en gardant la sélection et le zoom. Avec « Auto », c'est fait dès qu'un fichier change.
- **Exporter en PNG** : enregistre les graphes affichés.

Les configurations sont enregistrées dans `post_csv_configurations.json` et les groupes de fichiers dans `post_csv_groupes.json`, dans le dossier des CSV.

## Données d'exemple

`donnees_exemple` contient des essais **fictifs** d'une pompe, neuve ou usée, à plusieurs régimes. H0 est le démarrage, H1 le début de fermeture de la vanne et H2 la fin. Certains fichiers ont volontairement un capteur absent, une coupure de mesure, une cadence différente ou le format d'Excel français. Pour les recréer : `.venv\Scripts\python outils\generer_exemples.py`.

## Organisation du code

| Fichier | Rôle |
|---|---|
| `post_csv/donnees.py` | Lecture des CSV |
| `post_csv/donnees_format.py` | Détection de l'encodage et du séparateur |
| `post_csv/reperes.py` | Temps d'intérêt et limites de temps |
| `post_csv/configurations.py` | Enregistrement des configurations et des groupes de fichiers |
| `post_csv/graphes.py` | Tracé des courbes |
| `post_csv/fenetre.py` | Fenêtre et boutons |
| `post_csv/style.py` | Couleurs et apparence |

Tests : `.venv\Scripts\python -m pip install pytest`, puis `.venv\Scripts\python -m pytest`.
