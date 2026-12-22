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

## Utilisation

- **Tracer** : cocher des fichiers et des capteurs. Les graphes se mettent à jour à chaque clic.
- **Axe X** : le temps par défaut, ou n'importe quel capteur.
- **Affichage** : un graphe par capteur, un graphe par fichier, ou tout sur un seul graphe.
- **Zoom** : molette pour zoomer, glisser pour déplacer, clic droit + glisser pour étirer un axe. « Vue complète » annule le zoom.
- **Lire une valeur** : passer la souris près d'une courbe.
- **Masquer une courbe** : cliquer sur son trait dans la légende. La légende peut être déplacée.
- **Actualiser (F5)** : relit les CSV modifiés, ajoutés ou supprimés, en gardant la sélection et le zoom. Avec « Auto », c'est fait dès qu'un fichier change.
- **Exporter en PNG** : enregistre les graphes affichés.

### Configurations

« Enregistrer la sélection… » mémorise les fichiers cochés, les capteurs, l'axe X et l'affichage.

- **Charger** (ou double-clic) reprend tout.
- **Fichiers seuls** reprend uniquement le groupe de fichiers et garde les capteurs affichés. C'est pratique pour passer d'un groupe d'essais à un autre.

Elles sont enregistrées dans `post_csv_configurations.json`, dans le dossier des CSV.

## Données d'exemple

`donnees_exemple` contient des essais **fictifs** d'une pompe, neuve ou usée, à plusieurs régimes. Certains fichiers ont volontairement un capteur absent, une coupure de mesure, une cadence différente ou le format d'Excel français. Pour les recréer : `.venv\Scripts\python outils\generer_exemples.py`.

## Organisation du code

| Fichier | Rôle |
|---|---|
| `post_csv/donnees.py` | Lecture des CSV |
| `post_csv/configurations.py` | Enregistrement des configurations |
| `post_csv/graphes.py` | Tracé des courbes |
| `post_csv/fenetre.py` | Fenêtre et boutons |
| `post_csv/style.py` | Couleurs et apparence |

Tests : `.venv\Scripts\python -m pip install pytest`, puis `.venv\Scripts\python -m pytest`.
