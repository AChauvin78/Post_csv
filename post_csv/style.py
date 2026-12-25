"""Couleurs, types de trait et apparence générale."""

from functools import cache
from pathlib import Path

import numpy as np
from PySide6.QtGui import QColor, QPalette

ENCRE = "#191919"
ENCRE_CLAIRE = "#666666"
FOND = "#ffffff"
GRIS = ["#9a9a9a", "#5c5c5c", "#c0c0c0", "#7a7a7a", "#404040", "#adadad"]  # hors des groupes comparés

ROUGE = "#e60000"  # réservé à l'essai ou au groupe mis en avant

# Premières couleurs, choisies à la main. Les suivantes sont calculées par `couleur`.
COULEURS = ["#257de0", "#e09600", "#00b894", "#6a4ce2", "#ee7fac", "#008a17"]
# Groupes comparés : teinte centrale de chaque famille, en degrés (bleu, ocre, vert, violet…).
FAMILLES = [255, 75, 145, 310, 200, 345]
DEMI_FAMILLE = 24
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
def _candidates() -> tuple[np.ndarray, np.ndarray]:
    """Couleurs utilisables (RVB et OKLab), sans rouge, gris ni teintes trop pâles sur du blanc."""
    niveaux = np.arange(0, 256, 15)
    rvb = np.stack(np.meshgrid(niveaux, niveaux, niveaux, indexing="ij"), -1).reshape(-1, 3)
    lab = _oklab(rvb / 255)
    clarte, saturation = lab[:, 0], np.hypot(lab[:, 1], lab[:, 2])
    loin_du_rouge = np.linalg.norm(lab - _oklab(_lire([ROUGE])), axis=1) > 0.2
    garder = (clarte > 0.3) & (clarte < 0.82) & (saturation > 0.06) & loin_du_rouge
    return rvb[garder], lab[garder]


def _espacer(choisies: list[str], rvb: np.ndarray, lab: np.ndarray) -> list[str]:
    """Complète la liste, avec à chaque fois la couleur la plus éloignée des précédentes."""
    choisies = list(choisies)
    ecarts = np.linalg.norm(lab[:, None] - _oklab(_lire(choisies)), axis=2).min(axis=1)
    while ecarts.max() > 1e-6:
        i = int(ecarts.argmax())
        choisies.append("#%02x%02x%02x" % tuple(rvb[i]))
        ecarts = np.minimum(ecarts, np.linalg.norm(lab - lab[i], axis=1))
    return choisies


@cache
def _palette() -> list[str]:
    return _espacer(COULEURS, *_candidates())


def couleur(numero: int) -> str:
    """Couleur propre à ce numéro (plus de mille avant la première répétition)."""
    palette = _palette()
    return palette[numero % len(palette)]


@cache
def _famille(groupe: int, nb_groupes: int) -> list[str]:
    """Nuances d'un groupe : des teintes voisines, que les autres groupes n'utilisent pas."""
    if nb_groupes <= len(FAMILLES):
        centres = np.array(FAMILLES[:nb_groupes], float)
    else:
        centres = np.linspace(60, 345, nb_groupes)
    ecart = np.diff(np.sort(centres)).min() if nb_groupes > 1 else 360
    rvb, lab = _candidates()
    teinte = np.degrees(np.arctan2(lab[:, 2], lab[:, 1]))
    distance = np.abs((teinte - centres[groupe] + 180) % 360 - 180)
    garder = (distance < min(DEMI_FAMILLE, ecart / 2)) & (np.hypot(lab[:, 1], lab[:, 2]) > 0.09)
    if not garder.any():  # des dizaines de groupes : au moins la teinte la plus proche
        garder = distance == distance.min()
    rvb, lab, distance = rvb[garder], lab[garder], distance[garder]
    # Première nuance : franche et ni claire ni foncée, elle représente aussi le groupe.
    saturation = np.hypot(lab[:, 1], lab[:, 2])
    base = int(np.argmin(np.abs(lab[:, 0] - 0.6) + distance / 100 - saturation))
    return _espacer(["#%02x%02x%02x" % tuple(rvb[base])], rvb, lab)


def nuance(groupe: int, nb_groupes: int, numero: int) -> str:
    """Couleur d'un fichier dans la famille de son groupe."""
    famille = _famille(groupe, nb_groupes)
    return famille[numero % len(famille)]


def gris(numero: int) -> str:
    """Nuances des fichiers hors des groupes comparés."""
    return GRIS[numero % len(GRIS)]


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
