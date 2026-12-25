"""Garde-fous : un test qui boucle s'arrête avant de saturer la mémoire du PC."""

import ctypes
import faulthandler
import os
import sys
import threading
import time

import pytest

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
