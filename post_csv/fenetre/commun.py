"""Constantes partagées par les différentes parties de la fenêtre principale."""

from PySide6.QtCore import Qt

COURBES, HISTOGRAMME = 0, 1  # onglets généraux
# Configurations toujours proposées, jamais enregistrées.
CONFIG_AUTO = "Tous les capteurs selon le temps"
CONFIG_AUTO_HISTOGRAMMES = "Tous les capteurs, moyenne par essai"
NOUVELLE_CONFIG = "Nouvelle configuration…"
# Ce qui est mis en rouge : (genre, nom).
GROUPE, FICHIER = "groupe", "fichier"
AUCUN_ROUGE = ("", "")
SANS_DONNEES = Qt.ItemDataRole.UserRole  # graphe sans capteur dans les fichiers cochés
