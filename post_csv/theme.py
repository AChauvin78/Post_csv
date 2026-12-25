"""Thème clair ou sombre : couleurs, icônes et apparence des fenêtres."""

from contextlib import contextmanager
from pathlib import Path
from string import Template

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer

from .couleurs import ENCRE, GRIS_BANDE, ROUGE, eclaircir

ICONES = Path(__file__).parent / "icones"
FEUILLE = Path(__file__).parent / "theme.qss"
TAILLES_ICONE = (16, 20, 24, 32, 40, 48, 64)

# Tout ce qui n'est pas une courbe : (thème clair, thème sombre).
NEUTRES = {
    # fonds
    "fond": ("#ffffff", "#1e2127"),
    "fond_fenetre": ("#f1f3f7", "#15171b"),
    "inactif": ("#f7f8fa", "#23262d"),
    # textes et icônes
    "encre": (ENCRE, "#e4e6ea"),
    "encre_claire": ("#666666", "#a4a9b2"),
    "encre_douce": ("#6b7280", "#9aa1ad"),
    "encre_inactive": ("#a3a9b3", "#757c88"),
    "icone": ("#4a5568", "#b4bbc7"),
    # traits
    "ligne": ("#d5dae2", "#3a3f49"),
    "cadre": ("#e0e4ea", "#2d3138"),
    "grille": ("#e6e9ee", "#30343c"),
    "zero": ("#b9c0ca", "#5a616d"),
    "case": ("#98a2b0", "#6b7380"),
    "poignee": ("#c5ccd6", "#444a55"),
    "poignee_survol": ("#9aa4b2", "#5e6572"),
    "separateur": ("#cfdff4", "#2c4462"),
    # bleu des boutons et des choix
    "bleu": ("#257de0", "#2f7fdb"),
    "bleu_survol": ("#1b6bc7", "#4390e8"),
    "sur_bleu": ("#ffffff", "#ffffff"),
    "bleu_pale": ("#9dc1ee", "#3f6ea6"),
    "bleu_texte": ("#1b62b8", "#7db4f5"),
    "survol": ("#f3f7fd", "#282d36"),
    "appui": ("#e2edfb", "#2b3a4e"),
    "doux": ("#e8f1fc", "#22324a"),
    "doux_bord": ("#c9dff8", "#30496c"),
    "doux_survol": ("#dae9fb", "#293d5a"),
    "choix": ("#dbe9fb", "#28405f"),
    "choix_texte": ("#124a8c", "#cfe2fb"),
    "plein_inactif": ("#dfe4eb", "#2b2f37"),
    "encre_plein_inactif": ("#8d95a1", "#707783"),
    # graphes, légende et histogrammes
    "bord_bulle": ("#c8c8c8", "#4a505b"),
    "masque": ("#b0b0b0", "#5d636e"),
    "survol_legende": ("#e4ebf5", "#2d3644"),
    "survol_barre": ("#edf2f9", "#272d37"),
    "essai": ("#3a3f47", "#e4e6ea"),
}
# Courbes trop foncées ou trop particulières pour être simplement éclaircies.
COURBES_SOMBRES = {ENCRE: "#e4e6ea", GRIS_BANDE: "#d2d5da", ROUGE: "#ff4d4d"}

_sombre = False


def est_sombre() -> bool:
    return _sombre


def neutre(nom: str) -> QColor:
    """Couleur de l'interface dans le thème actuel."""
    return QColor(NEUTRES[nom][_sombre])


def visible(teinte: str) -> QColor:
    """Couleur à l'écran d'une courbe ou d'un texte dont la teinte a un sens."""
    if not _sombre:
        return QColor(teinte)
    return QColor(COURBES_SOMBRES.get(teinte) or eclaircir(teinte))


@contextmanager
def en_clair():
    """Le temps de dessiner une image : elle ira dans un document à fond blanc."""
    global _sombre
    avant, _sombre = _sombre, False
    try:
        yield
    finally:
        _sombre = avant


def icone(nom: str) -> QIcon:
    chemin = ICONES / f"{nom}.svg"
    if not _sombre:
        return QIcon(str(chemin))
    svg = chemin.read_text(encoding="utf-8")
    for clair, sombre in (NEUTRES["icone"], NEUTRES["bleu_texte"]):
        svg = svg.replace(clair, sombre)
    dessin = QSvgRenderer(QByteArray(svg.encode()))
    resultat = QIcon()
    for taille in TAILLES_ICONE:
        image = QPixmap(QSize(taille, taille))
        image.fill(Qt.GlobalColor.transparent)
        peintre = QPainter(image)
        dessin.render(peintre)
        peintre.end()
        resultat.addPixmap(image)
    return resultat


def poser_icone(cible, nom: str) -> None:
    """Icône d'un bouton ou d'une action, qui suivra les changements de thème."""
    cible.setProperty("icone", nom)
    cible.setIcon(icone(nom))


def habiller(bouton, nom_icone: str = "", genre: str = ""):
    """Ajoute une icône au bouton et choisit son importance : principal, doux, discret, menu ou normal."""
    if nom_icone:
        poser_icone(bouton, nom_icone)
    if genre:
        bouton.setProperty("genre", genre)
    return bouton


def _palette() -> QPalette:
    p = QPalette()
    for role, nom in {
        QPalette.ColorRole.Window: "fond_fenetre",
        QPalette.ColorRole.Base: "fond",
        QPalette.ColorRole.AlternateBase: "fond_fenetre",
        QPalette.ColorRole.Button: "inactif",
        QPalette.ColorRole.WindowText: "encre",
        QPalette.ColorRole.Text: "encre",
        QPalette.ColorRole.ButtonText: "encre",
        QPalette.ColorRole.ToolTipBase: "fond",
        QPalette.ColorRole.ToolTipText: "encre",
        QPalette.ColorRole.PlaceholderText: "encre_douce",
        QPalette.ColorRole.Highlight: "bleu",
        QPalette.ColorRole.HighlightedText: "sur_bleu",
    }.items():
        p.setColor(role, neutre(nom))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
        p.setColor(QPalette.ColorGroup.Disabled, role, neutre("encre_inactive"))
    return p


def appliquer_theme(app, sombre: bool = False) -> None:
    """Habille toute l'application, y compris les fenêtres déjà ouvertes."""
    global _sombre
    _sombre = sombre
    app.setStyle("Fusion")
    if hasattr(app.styleHints(), "setColorScheme"):  # barre de titre, à partir de Qt 6.8
        app.styleHints().setColorScheme(Qt.ColorScheme.Dark if sombre else Qt.ColorScheme.Light)
    app.setPalette(_palette())
    app.setStyleSheet(
        Template(FEUILLE.read_text(encoding="utf-8")).substitute(
            {nom: couleurs[sombre] for nom, couleurs in NEUTRES.items()},
            icones=ICONES.as_posix(),
            bas="bas_blanc" if sombre else "bas",
            haut="haut_blanc" if sombre else "haut",
        )
    )
    for widget in app.allWidgets():
        for cible in (widget, *widget.actions()):
            if nom := cible.property("icone"):
                cible.setIcon(icone(nom))
