"""Couleurs, types de trait et apparence générale."""

from functools import cache
from pathlib import Path

import numpy as np
from PySide6.QtGui import QColor, QIcon, QPalette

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
# Réglages à la main : traits proposés, et symboles avec leurs sommets autour du point.
TRAITS_NOMMES = {
    "Continu": None,
    "Tirets": [5, 3],
    "Pointillés": [1.5, 2],
    "Tirets et points": [5, 2, 1.5, 2],
    "Longs tirets": [12, 3],
}
SANS = "sans"  # pas de trait, ou pas de points
SYMBOLES = {
    "rond": ("Ronds", None),
    "carre": ("Carrés", [(-0.85, -0.85), (0.85, -0.85), (0.85, 0.85), (-0.85, 0.85)]),
    "triangle": ("Triangles", [(0, -1.1), (1.05, 0.75), (-1.05, 0.75)]),
    "losange": ("Losanges", [(0, -1.2), (1.2, 0), (0, 1.2), (-1.2, 0)]),
}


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


ICONES = Path(__file__).parent / "icones"
BLEU, LIGNE, FOND_FENETRE = "#257de0", "#d5dae2", "#f1f3f7"

FEUILLE = """
QFrame#carte { background: white; border: 1px solid #e0e4ea; border-radius: 10px; }
QLabel#titre, QGroupBox { font-weight: 600; }
QLabel#aide { color: #6b7280; }
QLabel#vide { color: #6b7280; font-size: 13pt; }
QGroupBox { border: none; margin-top: 22px; }
QGroupBox::title { subcontrol-origin: margin; left: 0; top: 2px; }
QStatusBar { color: #6b7280; }

QPushButton {
    background: white; border: 1px solid LIGNE; border-radius: 6px; padding: 5px 8px;
}
QPushButton:hover { background: #f3f7fd; border-color: #9dc1ee; }
QPushButton:pressed { background: #e2edfb; }
QPushButton:focus { border-color: BLEU; }
QPushButton:disabled { background: #f7f8fa; border-color: #e6e9ee; color: #a3a9b3; }
QPushButton::menu-indicator {
    image: url(ICONES/bas.svg); width: 10px; height: 10px;
    subcontrol-origin: padding; subcontrol-position: center right; right: 8px;
}
QPushButton[genre="discret"] { background: transparent; border-color: transparent; color: #6b7280; }
QPushButton[genre="discret"]:hover { background: #f3f7fd; color: #1b62b8; }
QPushButton[genre="menu"] { padding-right: 24px; }
QPushButton[genre="doux"] { background: #e8f1fc; border-color: #c9dff8; color: #1b62b8; }
QPushButton[genre="doux"]:hover { background: #dae9fb; border-color: #9dc1ee; }
QPushButton[genre="principal"], QDialog QPushButton:default {
    background: BLEU; border-color: BLEU; color: white; font-weight: 600;
}
QPushButton[genre="principal"] { padding-right: 26px; }
QPushButton[genre="principal"]::menu-indicator { image: url(ICONES/bas_blanc.svg); }
QPushButton[genre="principal"]:hover, QDialog QPushButton:default:hover { background: #1b6bc7; }
QPushButton[genre="principal"]:disabled, QPushButton[genre="doux"]:disabled,
QDialog QPushButton:default:disabled {
    background: #dfe4eb; border-color: #dfe4eb; color: #8d95a1;
}

QLineEdit, QComboBox, QAbstractSpinBox {
    background: white; border: 1px solid LIGNE; border-radius: 6px; padding: 4px 6px;
    selection-background-color: BLEU; selection-color: white;
}
QLineEdit:hover, QComboBox:hover, QAbstractSpinBox:hover { border-color: #9dc1ee; }
QLineEdit:focus, QComboBox:focus, QAbstractSpinBox:focus { border-color: BLEU; }
QLineEdit:disabled, QComboBox:disabled, QAbstractSpinBox:disabled {
    background: #f7f8fa; border-color: #e6e9ee; color: #a3a9b3;
}
QComboBox QLineEdit { border: none; padding: 0; background: transparent; }
QComboBox::drop-down { border: none; width: 18px; }
QComboBox::down-arrow { image: url(ICONES/bas.svg); width: 10px; height: 10px; }
QComboBox QAbstractItemView {
    background: white; border: 1px solid LIGNE; outline: none;
    selection-background-color: #dbe9fb; selection-color: ENCRE;
}
QAbstractSpinBox { padding-right: 18px; }
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {
    subcontrol-origin: border; width: 18px; border: none; background: transparent;
}
QAbstractSpinBox::up-button { subcontrol-position: top right; }
QAbstractSpinBox::down-button { subcontrol-position: bottom right; }
QAbstractSpinBox::up-arrow { image: url(ICONES/haut.svg); width: 9px; height: 9px; }
QAbstractSpinBox::down-arrow { image: url(ICONES/bas.svg); width: 9px; height: 9px; }

QListWidget { background: white; border: 1px solid LIGNE; border-radius: 6px; padding: 3px; outline: none; }
QListWidget::item { padding: 1px 4px; border-radius: 4px; }
QListWidget::item:hover { background: #f1f5fb; }
QListWidget::item:selected { background: #dbe9fb; color: #124a8c; }

QCheckBox { spacing: 6px; }
QCheckBox::indicator, QListView::indicator {
    width: 14px; height: 14px; border: 1px solid #98a2b0; border-radius: 4px; background: white;
}
QCheckBox::indicator:hover, QListView::indicator:hover { border-color: BLEU; }
QCheckBox::indicator:checked, QListView::indicator:checked {
    border-color: BLEU; background: BLEU; image: url(ICONES/coche.svg);
}

QTabWidget::pane { border: none; border-top: 1px solid #e0e4ea; }
QTabBar { qproperty-drawBase: 0; }
QTabBar::tab {
    background: transparent; border: none; border-bottom: 2px solid transparent;
    color: #6b7280; padding: 6px 12px 7px 12px;
}
QTabBar::tab:hover { color: ENCRE; }
QTabBar::tab:selected { color: #1b62b8; border-bottom-color: BLEU; }

QTabBar#general::tab { font-size: 11pt; font-weight: 600; padding: 6px 16px 8px 16px; }

QPushButton:checked { background: #e8f1fc; border-color: #9dc1ee; color: #1b62b8; }

QTableWidget { background: white; alternate-background-color: #f7f9fc; gridline-color: #e6e9ee; }
QTableWidget::item { padding: 2px 6px; }
QTableWidget::item:selected { background: #dbe9fb; color: #124a8c; }
QHeaderView::section {
    background: #f1f3f7; border: none; border-right: 1px solid #e0e4ea;
    border-bottom: 1px solid #e0e4ea; padding: 5px 18px 5px 6px; font-weight: 600;
}

QMenu { background: white; border: 1px solid LIGNE; padding: 4px; }
QMenu::item { padding: 6px 22px 6px 12px; border-radius: 4px; }
QMenu::item:selected { background: #dbe9fb; color: #124a8c; }
QMenu::item:disabled { color: #a3a9b3; }
QMenu::indicator { width: 14px; height: 14px; left: 6px; border: 1px solid #98a2b0; border-radius: 4px; }
QMenu::indicator:checked { border-color: BLEU; background: BLEU; image: url(ICONES/coche.svg); }
QMenu#cases::item { padding-left: 30px; }

QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 0; }
QScrollBar::handle { background: #c5ccd6; border-radius: 3px; margin: 2px; }
QScrollBar::handle:hover { background: #9aa4b2; }
QScrollBar::handle:vertical { min-height: 28px; }
QScrollBar::handle:horizontal { min-width: 28px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

QSplitter::handle { background: transparent; }
QSplitter::handle:hover { background: #cfdff4; }
QToolTip { background: white; color: ENCRE; border: 1px solid LIGNE; padding: 4px; }
"""


def icone(nom: str) -> QIcon:
    return QIcon(str(ICONES / f"{nom}.svg"))


def habiller(bouton, nom_icone: str = "", genre: str = ""):
    """Ajoute une icône au bouton et choisit son importance : principal, doux, discret, menu ou normal."""
    if nom_icone:
        bouton.setIcon(icone(nom_icone))
    if genre:
        bouton.setProperty("genre", genre)
    return bouton


def appliquer_style(app) -> None:
    app.setStyle("Fusion")
    app.setWindowIcon(icone("application"))
    p = QPalette()
    for role, couleur_role in {
        QPalette.ColorRole.Window: FOND_FENETRE,
        QPalette.ColorRole.Base: FOND,
        QPalette.ColorRole.AlternateBase: FOND_FENETRE,
        QPalette.ColorRole.Button: "#fbfbfc",
        QPalette.ColorRole.WindowText: ENCRE,
        QPalette.ColorRole.Text: ENCRE,
        QPalette.ColorRole.ButtonText: ENCRE,
        QPalette.ColorRole.ToolTipBase: FOND,
        QPalette.ColorRole.ToolTipText: ENCRE,
        QPalette.ColorRole.PlaceholderText: "#8a8a8a",
        QPalette.ColorRole.Highlight: BLEU,
        QPalette.ColorRole.HighlightedText: FOND,
    }.items():
        p.setColor(role, QColor(couleur_role))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText):
        p.setColor(QPalette.ColorGroup.Disabled, role, QColor("#a0a0a0"))
    app.setPalette(p)
    feuille = FEUILLE
    for nom, valeur in {
        "ICONES": f'"{ICONES.as_posix()}',
        "LIGNE": LIGNE,
        "BLEU": BLEU,
        "ENCRE": ENCRE,
    }.items():
        feuille = feuille.replace(nom, valeur)
    app.setStyleSheet(feuille.replace(".svg)", '.svg")'))
