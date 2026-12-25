"""Refait les captures d'écran du README avec les données d'exemple, dans docs/captures/.

Usage : python outils/generer_captures.py
Travaille sur une copie temporaire : ni les exemples ni les réglages de l'outil ne changent.
"""

import shutil
import sys
import tempfile
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
import post_csv  # noqa: E402, F401  (à importer avant PySide6)
from PySide6.QtCore import QSettings, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from generer_exemples import enregistrer_configurations  # noqa: E402
from post_csv.fenetre import FenetrePrincipale  # noqa: E402
from post_csv.fenetre.commun import COURBES, FICHIER, HISTOGRAMME  # noqa: E402
from post_csv.habillage import BANDE_SEULE  # noqa: E402
from post_csv.theme import appliquer_theme  # noqa: E402

SORTIE = RACINE / "docs" / "captures"
NEUVE = [f"pompe_neuve_{n}rpm.csv" for n in (2000, 2500, 3000)]
USEE = [f"pompe_usee_{n}rpm.csv" for n in (2000, 2500, 3000)]


def main() -> None:
    SORTIE.mkdir(parents=True, exist_ok=True)
    app = QApplication(sys.argv[:1])
    appliquer_theme(app)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporaire:
        dossier = Path(temporaire) / "donnees_exemple"
        dossier.mkdir()
        for csv in (RACINE / "donnees_exemple").glob("*.csv"):
            shutil.copy(csv, dossier)
        enregistrer_configurations(dossier)
        reglages = QSettings(str(Path(temporaire) / "reglages.ini"), QSettings.Format.IniFormat)
        f = FenetrePrincipale(dossier, reglages)
        f.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        f.resize(1360, 800)
        f.show()

        def capturer(nom: str) -> None:
            for _ in range(8):  # laisser la mise en page se terminer
                app.processEvents()
            f.grab().save(str(SORTIE / f"{nom}.png"))

        for nom, fichiers in (("Pompe neuve", NEUVE), ("Pompe usée", USEE)):
            f.liste_fichiers.remplir(f.dossier.fichiers, fichiers)
            f.enregistrer_groupe(nom)
        f.choix_config.setCurrentIndex(f.choix_config.findText("Essai complet"))
        f.origine.setCurrentIndex(f.origine.findData("H0"))
        f.comparer(["Pompe neuve", "Pompe usée"])
        capturer("courbes")
        f.changer_theme(True)
        capturer("mode_sombre")
        f.changer_theme(False)

        f.liste_fichiers.remplir(f.dossier.fichiers, [*NEUVE, USEE[2]])
        f.comparer([], [*NEUVE, USEE[2]])
        f.choix_bande.setCurrentIndex(f.choix_bande.findData(BANDE_SEULE))
        f.mettre_en_rouge(FICHIER, USEE[2])
        capturer("bande_de_reference")

        f.mettre_en_rouge()
        f.comparer(["Pompe neuve", "Pompe usée"])
        f.mode.setCurrentIndex(HISTOGRAMME)
        f.onglets.setCurrentIndex(1)  # « Composer »
        capteurs = ["Débit (m3/h)", "Pression sortie (bar)", "Température palier (°C)", "Vibrations (mm/s)"]
        f.liste_capteurs.remplir(f.dossier.capteurs, capteurs)
        f.liste_capteurs.modifiee.emit()
        capturer("histogramme")
        f.mode.setCurrentIndex(COURBES)
        f.close()


if __name__ == "__main__":
    main()
