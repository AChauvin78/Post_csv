"""Point d'entrée : python -m post_csv [dossier_de_travail]"""

import ctypes
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import QLibraryInfo, QSettings, QTimer, QTranslator
from PySide6.QtWidgets import QApplication, QMessageBox

from .fenetre import FenetrePrincipale
from .theme import appliquer_theme, icone


_erreur_affichee = False


def _afficher_erreur(type_, valeur, trace):
    """Sans console (pythonw), une erreur imprévue doit rester visible."""
    global _erreur_affichee
    texte = "".join(traceback.format_exception(type_, valeur, trace))
    if sys.stderr:
        sys.stderr.write(texte)
    if _erreur_affichee:  # une erreur de dessin se répète à chaque rafraîchissement
        return
    _erreur_affichee = True

    def montrer():
        global _erreur_affichee
        QMessageBox.critical(None, "Erreur inattendue", texte[-2000:])
        _erreur_affichee = False

    # Attendre la fin du dessin en cours : ouvrir une fenêtre au milieu causerait d'autres erreurs.
    QTimer.singleShot(0, montrer)


def main() -> int:
    if sys.platform == "win32":
        # Sans cela, la barre des tâches montre l'icône de Python au lieu de celle de l'outil.
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Post_csv")
    app = QApplication(sys.argv)
    traduction = QTranslator(app)  # fenêtres fournies par Qt, comme le choix d'une couleur
    if traduction.load("qtbase_fr", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(traduction)
    sys.excepthook = _afficher_erreur

    reglages = QSettings("Post_csv", "Post_csv")
    app.setWindowIcon(icone("application"))
    appliquer_theme(app, sombre=reglages.value("theme") == "sombre")
    exemples = Path(__file__).resolve().parent.parent / "donnees_exemple"
    candidats = [*app.arguments()[1:2], reglages.value("dossier", ""), exemples]
    dossier = next((Path(c).resolve() for c in candidats if c and Path(c).is_dir()), None)

    fenetre = FenetrePrincipale(dossier, reglages)
    fenetre.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
