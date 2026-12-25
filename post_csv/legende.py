"""Légende placée à côté des graphes, à l'écran comme dans les images."""

from dataclasses import dataclass, field
from math import ceil

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import QWidget

from .style import ENCRE

LIGNE_MIN, LIGNE_MAX = 15, 20  # hauteur d'une ligne, en pixels
SYMBOLE = 24  # largeur réservée au trait ou à la pastille
MARGE = 8
NOM_MAX = 230  # au-delà, le milieu du nom est coupé
MASQUE = "#b0b0b0"


@dataclass(eq=False)
class Entree:
    """Une ligne de légende et les courbes qu'elle désigne."""

    nom: str
    couleur: str = ENCRE
    trait: list | None = None
    points: bool = False
    titre: bool = False  # nom de groupe ou de graphe, en gras
    fichier: str | None = None
    courbes: list = field(default_factory=list)

    @property
    def visible(self) -> bool:
        return not self.courbes or any(c.element.isVisible() for c in self.courbes)


def police(gras: bool = False) -> QFont:
    p = QFont("Segoe UI")
    p.setPixelSize(11)
    p.setBold(gras)
    return p


def largeur_colonne(entrees: list[Entree]) -> int:
    noms = [
        min(NOM_MAX, QFontMetricsF(police(e.titre)).horizontalAdvance(e.nom))
        + (0 if e.titre else SYMBOLE)
        for e in entrees
    ]
    return ceil(max(noms, default=0)) + 1 + 2 * MARGE


def hauteur_ligne(nb: int, hauteur: float) -> float:
    return min(LIGNE_MAX, max(LIGNE_MIN, (hauteur - 2 * MARGE) / max(nb, 1)))


def dessiner(peintre: QPainter, entrees: list[Entree], cadre: QRectF, h: float, survol=()) -> None:
    """Dessine une colonne de légende dans le cadre, avec des lignes de hauteur h."""
    peintre.setRenderHint(QPainter.RenderHint.Antialiasing)
    for i, e in enumerate(entrees):
        ligne = QRectF(cadre.x() + MARGE, cadre.y() + MARGE + i * h, cadre.width() - 2 * MARGE, h)
        if e in survol:
            peintre.fillRect(ligne.adjusted(-4, 0, 4, 0), QColor("#e4ebf5"))
        couleur = QColor(e.couleur if e.visible else MASQUE)
        decalage = 0 if e.titre else SYMBOLE
        if not e.titre:
            milieu = ligne.center().y()
            if e.points:
                peintre.setPen(Qt.PenStyle.NoPen)
                peintre.setBrush(couleur)
                peintre.drawEllipse(QPointF(ligne.x() + 9, milieu), 4, 4)
            else:
                stylo = QPen(couleur, 2.5 if e.trait is None else 1.5)
                stylo.setCapStyle(Qt.PenCapStyle.FlatCap)
                if e.trait:
                    stylo.setDashPattern(e.trait)
                peintre.setPen(stylo)
                peintre.drawLine(QPointF(ligne.x(), milieu), QPointF(ligne.x() + 18, milieu))
        peintre.setFont(police(e.titre))
        peintre.setPen(couleur if e.titre or not e.visible else QColor(ENCRE))
        texte = QFontMetricsF(peintre.font()).elidedText(
            e.nom, Qt.TextElideMode.ElideMiddle, ligne.width() - decalage
        )
        peintre.drawText(
            ligne.adjusted(decalage, 0, 0, 0),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            texte,
        )


class Legende(QWidget):
    """Un clic masque les courbes de la ligne, le survol les met en avant."""

    survolee = Signal(object)  # fichier, ou None

    def __init__(self):
        super().__init__()
        self.entrees: list[Entree] = []
        self._fichier: str | None = None
        self.setMouseTracking(True)

    def remplir(self, entrees: list[Entree]) -> None:
        self.entrees = entrees
        self.setMinimumHeight(len(entrees) * LIGNE_MIN + 2 * MARGE if entrees else 0)
        self.update()

    def mettre_en_avant(self, fichier: str | None) -> None:
        if fichier != self._fichier:
            self._fichier = fichier
            self.update()

    def _entree(self, y: float) -> Entree | None:
        i = int((y - MARGE) // hauteur_ligne(len(self.entrees), self.height()))
        return self.entrees[i] if 0 <= i < len(self.entrees) else None

    def basculer(self, entree: Entree) -> None:
        """Masque toutes les courbes de l'entrée, ou les remontre."""
        visible = not entree.visible
        for c in entree.courbes:
            c.element.setVisible(visible)
        self.update()

    def paintEvent(self, _) -> None:
        peintre = QPainter(self)
        peintre.fillRect(self.rect(), Qt.GlobalColor.white)
        survol = [e for e in self.entrees if self._fichier and e.fichier == self._fichier]
        h = hauteur_ligne(len(self.entrees), self.height())
        dessiner(peintre, self.entrees, QRectF(self.rect()), h, survol)
        peintre.end()

    def mousePressEvent(self, evenement) -> None:
        entree = self._entree(evenement.position().y())
        if entree and entree.courbes and evenement.button() == Qt.MouseButton.LeftButton:
            self.basculer(entree)

    def mouseMoveEvent(self, evenement) -> None:
        entree = self._entree(evenement.position().y())
        cliquable = entree is not None and bool(entree.courbes)
        self.setCursor(
            Qt.CursorShape.PointingHandCursor if cliquable else Qt.CursorShape.ArrowCursor
        )
        self.setToolTip(f"{entree.nom}\nCliquer pour masquer ou afficher" if cliquable else "")
        self.survolee.emit(entree.fichier if entree and entree.visible else None)

    def leaveEvent(self, evenement) -> None:
        self.survolee.emit(None)
        super().leaveEvent(evenement)
