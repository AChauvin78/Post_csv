"""Point d'entrée : python -m post_csv [dossier_de_travail]"""

import ctypes
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QMessageBox

from .fenetre import FenetrePrincipale
from .style import appliquer_style


def _afficher_erreur(type_, valeur, trace):
    """Sans console (pythonw), une erreur imprévue doit rester visible."""
    texte = "".join(traceback.format_exception(type_, valeur, trace))
    if sys.stderr:
        sys.stderr.write(texte)
    QMessageBox.critical(None, "Erreur inattendue", texte[-2000:])


def main() -> int:
    if sys.platform == "win32":
        # Sans cela, la barre des tâches montre l'icône de Python au lieu de celle de l'outil.
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Post_csv")
    app = QApplication(sys.argv)
    appliquer_style(app)
    sys.excepthook = _afficher_erreur

    reglages = QSettings("Post_csv", "Post_csv")
    exemples = Path(__file__).resolve().parent.parent / "donnees_exemple"
    candidats = [*app.arguments()[1:2], reglages.value("dossier", ""), exemples]
    dossier = next((Path(c) for c in candidats if c and Path(c).is_dir()), None)

    fenetre = FenetrePrincipale(dossier, reglages)
    fenetre.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
