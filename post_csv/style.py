"""Couleurs, types de trait et apparence générale."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette

ENCRE = "#191919"
ENCRE_CLAIRE = "#666666"
FOND = "#ffffff"
COULEUR_AUTRES = "#9a9a9a"  # fichiers hors des groupes comparés

# Ordre choisi pour rester lisible en cas de daltonisme (couleurs voisines bien distinctes).
COULEURS = [
    "#257de0", "#f47230", "#00b894", "#f2a600",
    "#ee7fac", "#008a17", "#6a4ce2", "#ec4647",
]  # fmt: skip
TRAITS = [
    Qt.PenStyle.SolidLine,
    Qt.PenStyle.DashLine,
    Qt.PenStyle.DotLine,
    Qt.PenStyle.DashDotLine,
]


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


def style_unique(numero: int) -> tuple[str, Qt.PenStyle]:
    """Couleur, puis type de trait différent quand les couleurs sont épuisées."""
    n = len(COULEURS)
    return COULEURS[numero % n], TRAITS[(numero // n) % len(TRAITS)]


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
