"""Couleurs, types de trait et apparence générale."""

from functools import cache
from pathlib import Path

import numpy as np
from PySide6.QtGui import QColor, QPalette

ENCRE = "#191919"
ENCRE_CLAIRE = "#666666"
FOND = "#ffffff"
COULEUR_AUTRES = "#9a9a9a"  # fichiers hors des groupes comparés

ROUGE = "#e60000"  # réservé à l'essai ou au groupe mis en avant

# Premières couleurs, choisies à la main. Les suivantes sont calculées par `couleur`.
COULEURS = ["#257de0", "#e09600", "#00b894", "#6a4ce2", "#ee7fac", "#008a17"]
# Le type de trait distingue seulement les capteurs : longueurs trait, vide, trait, vide…
TRAITS = [None, [5, 3], [1.5, 2], [5, 2, 1.5, 2], [12, 3], [12, 3, 1.5, 3]]


def _oklab(rvb: np.ndarray) -> np.ndarray:
    """Espace où la distance entre deux couleurs suit la différence perçue par l'œil."""
    lineaire = np.where(rvb <= 0.04045, rvb / 12.92, ((rvb + 0.055) / 1.055) ** 2.4)
    cones = lineaire @ np.array([
        [0.4122214708, 0.2119034982, 0.0883024619],
        [0.5363325363, 0.6806995451, 0.2817188376],
        [0.0514459929, 0.1073969566, 0.6299787005],
    ])  # fmt: skip
    return np.cbrt(cones) @ np.array([
        [0.2104542553, 1.9779984951, 0.0259040371],
        [0.7936177850, -2.4285922050, 0.7827717662],
        [-0.0040720468, 0.4505937099, -0.8086757660],
    ])  # fmt: skip


def _lire(couleurs: list[str]) -> np.ndarray:
    return np.array([[int(c[i : i + 2], 16) for i in (1, 3, 5)] for c in couleurs]) / 255


@cache
def _palette() -> list[str]:
    """Couleurs toutes différentes, chacune la plus éloignée possible des précédentes.

    Le rouge, le gris et les teintes trop pâles pour un fond blanc sont écartés.
    """
    niveaux = np.arange(0, 256, 15)
    rvb = np.stack(np.meshgrid(niveaux, niveaux, niveaux, indexing="ij"), -1).reshape(-1, 3)
    lab = _oklab(rvb / 255)
    clarte, saturation = lab[:, 0], np.hypot(lab[:, 1], lab[:, 2])
    loin_du_rouge = np.linalg.norm(lab - _oklab(_lire([ROUGE])), axis=1) > 0.2
    garder = (clarte > 0.3) & (clarte < 0.82) & (saturation > 0.06) & loin_du_rouge
    rvb, lab = rvb[garder], lab[garder]
    choisies = list(COULEURS)
    ecarts = np.linalg.norm(lab[:, None] - _oklab(_lire(choisies)), axis=2).min(axis=1)
    while ecarts.max() > 0:
        i = int(ecarts.argmax())
        choisies.append("#%02x%02x%02x" % tuple(rvb[i]))
        ecarts = np.minimum(ecarts, np.linalg.norm(lab - lab[i], axis=1))
    return choisies


def couleur(numero: int) -> str:
    """Couleur propre à ce numéro (plus de mille avant la première répétition)."""
    palette = _palette()
    return palette[numero % len(palette)]


class Attribution:
    """Donne un numéro stable à chaque élément tracé.

    Retirer un fichier ne change donc pas la couleur des autres.
    """

    def __init__(self):
        self._numeros: dict = {}

    def mettre_a_jour(self, elements) -> None:
        self._numeros = {e: n for e, n in self._numeros.items() if e in elements}
        for e in elements:
            if e not in self._numeros:
                pris = set(self._numeros.values())
                self._numeros[e] = next(n for n in range(len(pris) + 1) if n not in pris)

    def __getitem__(self, element) -> int:
        return self._numeros[element]


def appliquer_style(app) -> None:
    app.setStyle("Fusion")
    p = QPalette()
    for role, couleur in {
        QPalette.ColorRole.Window: "#f4f5f7",
        QPalette.ColorRole.Base: FOND,
        QPalette.ColorRole.AlternateBase: "#f4f5f7",
        QPalette.ColorRole.Button: "#fbfbfc",
        QPalette.ColorRole.WindowText: ENCRE,
        QPalette.ColorRole.Text: ENCRE,
        QPalette.ColorRole.ButtonText: ENCRE,
        QPalette.ColorRole.ToolTipBase: FOND,
        QPalette.ColorRole.ToolTipText: ENCRE,
        QPalette.ColorRole.PlaceholderText: "#8a8a8a",
        QPalette.ColorRole.Highlight: "#257de0",
        QPalette.ColorRole.HighlightedText: FOND,
    }.items():
        p.setColor(role, QColor(couleur))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText):
        p.setColor(QPalette.ColorGroup.Disabled, role, QColor("#a0a0a0"))
    app.setPalette(p)
    coche = (Path(__file__).parent / "coche.svg").as_posix()
    app.setStyleSheet(
        "QGroupBox { font-weight: 600; margin-top: 18px; }"
        "QGroupBox::title { subcontrol-origin: margin; left: 2px; }"
        "QCheckBox::indicator, QListView::indicator { width: 14px; height: 14px;"
        " border: 1px solid #7a7a7a; border-radius: 3px; background: white; }"
        "QCheckBox::indicator:hover, QListView::indicator:hover { border-color: #257de0; }"
        "QCheckBox::indicator:checked, QListView::indicator:checked {"
        f" border-color: #257de0; background: #257de0; image: url('{coche}'); }}"
    )
