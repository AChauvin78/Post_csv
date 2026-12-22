"""Post CSV : outil de post-traitement et de comparaison de fichiers CSV."""

import ctypes
import os
import sys

if sys.platform == "win32":
    # Qt a besoin de la bibliothèque ICU de Windows. Avec un Python issu d'Anaconda, c'est
    # celle d'Anaconda, incompatible, qui serait trouvée en premier. Charger d'abord celle
    # de Windows évite l'erreur « DLL load failed while importing QtCore ».
    try:
        ctypes.WinDLL(os.path.join(os.environ["SystemRoot"], "System32", "icuuc.dll"))
    except (KeyError, OSError):
        pass
