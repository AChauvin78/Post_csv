"""Fenêtre à piloter, jamais affichée à l'écran, et garde-fous.

Un test qui boucle s'arrête avant de saturer la mémoire du PC.
"""

import ctypes
import faulthandler
import os
import sys
import threading
import time

import pytest

import post_csv  # noqa: F401  (à importer avant PySide6)
from PySide6.QtCore import QEvent, QSettings, Qt
from PySide6.QtWidgets import QApplication

from pilotage import cocher
from post_csv.fenetre import FenetrePrincipale

MEMOIRE_MAX_MO = 2500
DUREE_MAX_S = 60  # par test


class _Memoire(ctypes.Structure):
    _fields_ = [("taille", ctypes.c_ulong), ("defauts", ctypes.c_ulong)] + [
        (f"champ{i}", ctypes.c_size_t) for i in range(9)  # le dernier : mémoire réservée au programme
    ]


def _memoire_mo() -> float:
    noyau = ctypes.WinDLL("kernel32")
    noyau.GetCurrentProcess.restype = ctypes.c_void_p
    lire = noyau.K32GetProcessMemoryInfo
    lire.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong]
    m = _Memoire()
    m.taille = ctypes.sizeof(m)
    if not lire(noyau.GetCurrentProcess(), ctypes.byref(m), m.taille):
        raise OSError("mémoire illisible")
    return m.champ8 / 2**20


def _surveiller() -> None:
    while True:
        try:
            mo = _memoire_mo()
        except BaseException:  # sans mesure, plus de protection : arrêter aussi
            mo = float("inf")
        if mo > MEMOIRE_MAX_MO:
            os.write(2, f"\nTests arrêtés : {mo:.0f} Mo de mémoire.\n".encode())
            faulthandler.dump_traceback(sys.__stderr__)
            os._exit(3)
        time.sleep(0.1)


if sys.platform == "win32":
    threading.Thread(target=_surveiller, daemon=True).start()


@pytest.fixture(autouse=True)
def _duree_limitee():
    faulthandler.dump_traceback_later(DUREE_MAX_S, exit=True, file=sys.__stderr__)
    yield
    faulthandler.cancel_dump_traceback_later()


@pytest.fixture
def fenetre(tmp_path):
    app = QApplication.instance() or QApplication([])
    donnees = tmp_path / "essais"
    donnees.mkdir()
    (donnees / "a.csv").write_text("t,P,Q\n0,1,10\n1,2,20\n2,3,30\n")
    (donnees / "b.csv").write_text("t,P,R\n0,4,1\n1,5,2\n2,6,3\n")
    (donnees / "H0.csv").write_text("a,1\nb,2\n")
    (donnees / "H1.csv").write_text("a,2\n")
    reglages = QSettings(str(tmp_path / "reglages.ini"), QSettings.Format.IniFormat)
    f = FenetrePrincipale(donnees, reglages)
    f.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    f.show()
    f.onglets.setCurrentIndex(1)  # « Composer »
    app.processEvents()
    yield f
    f.close()
    f.deleteLater()  # sinon les fenêtres des tests précédents ralentissent les suivants
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture
def famille(fenetre):
    """Quatre essais e1 à e4 (P = numéro + temps), décalés selon H0, cochés et recalés."""
    dossier = fenetre.dossier.dossier
    for n in range(1, 5):
        lignes = [f"{t + n},{n + t},{10 * n}" for t in range(5)]
        (dossier / f"e{n}.csv").write_text("\n".join(["t,P,Q", *lignes]))
    (dossier / "H0.csv").write_text("\n".join(f"e{n},{n}" for n in range(1, 5)))
    fenetre.actualiser()
    fenetre.origine.setCurrentIndex(fenetre.origine.findData("H0"))
    cocher(fenetre.liste_fichiers, *(f"e{n}.csv" for n in range(1, 5)))
    cocher(fenetre.liste_y, "P")
    return fenetre
