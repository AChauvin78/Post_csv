"""Courbes d'un graphe : points, traits et bandes de référence, rapides même sur de gros fichiers."""

from dataclasses import dataclass
from itertools import pairwise

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QTransform

from .calculs import Bande
from .couleurs import SYMBOLES
from .legende import OPACITE_ZONE
from .theme import neutre, visible


def preparer(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Retire les points non traçables.

    Un trou dans une mesure continue reste visible. Un capteur échantillonné moins souvent
    que les autres (majorité de cases vides) est relié point à point.
    """
    valides = np.isfinite(x) & np.isfinite(y)
    if len(valides) and valides.mean() < 0.5:
        return x[valides], y[valides]
    presents = np.isfinite(x)
    return x[presents], y[presents]


class NuagePoints(pg.PlotCurveItem):
    """Points dessinés d'un bloc : le nuage standard de pyqtgraph rame sur les gros fichiers."""

    TAILLE = 5  # pixels

    def __init__(
        self,
        x: np.ndarray,
        y: np.ndarray,
        couleur: str,
        symbole: str = "rond",
        taille: float | None = None,
        espacer: bool = False,
        en_colonnes: bool = False,
    ):
        """`espacer` : points posés sur un trait, sans se toucher ; un par colonne si demandé."""
        valides = np.isfinite(x) & np.isfinite(y)
        x, y = x[valides], y[valides]
        self._diametre = taille or (self.TAILLE + 4 if espacer else self.TAILLE)
        super().__init__(x, y, pen=pg.mkPen(visible(couleur), width=self._diametre))
        self._xy, self._symbole = (x, y), symbole
        self._espacer, self._en_colonnes = espacer, en_colonnes
        self.grossir(1)

    def grossir(self, facteur: float) -> None:
        self._taille = self._diametre * facteur
        self.update()

    def paint(self, peintre, *_) -> None:
        x, y = self._sans_doublons(peintre)
        if not len(x):  # tout est hors de la vue : pyqtgraph échoue sur un tableau vide
            return
        peintre.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self._espacer:  # contour clair, pour ressortir sur le trait de même couleur
            contour = self._taille * (1 + 3 / self._diametre)
            self._dessiner(peintre, x, y, contour, neutre("fond"))
        self._dessiner(peintre, x, y, self._taille, self.opts["pen"].color())

    def _dessiner(self, peintre, x: np.ndarray, y: np.ndarray, taille: float, teinte: QColor):
        sommets = SYMBOLES[self._symbole][1]
        if sommets is None:
            stylo = pg.mkPen(teinte, width=taille)
            stylo.setCapStyle(Qt.PenCapStyle.RoundCap)
            peintre.setPen(stylo)
            peintre.drawPoints(pg.functions.arrayToQPolygonF(x, y))
            return
        # Forme de taille fixe à l'écran : la placer en pixels, sans l'échelle du graphe.
        t = peintre.worldTransform()
        rayon = taille / peintre.device().devicePixelRatioF() / 2
        formes = np.array([*sommets, sommets[0]]) * rayon
        xs = (x * t.m11() + t.dx())[:, None] + formes[:, 0]
        ys = (y * t.m22() + t.dy())[:, None] + formes[:, 1]
        relier = np.ones(xs.shape, dtype=np.int32)
        relier[:, -1] = 0
        chemin = pg.arrayToQPath(xs.ravel(), ys.ravel(), connect=relier.ravel())
        chemin.setFillRule(Qt.FillRule.WindingFill)
        peintre.save()
        peintre.setWorldTransform(QTransform())
        peintre.fillPath(chemin, teinte)
        peintre.restore()

    def _sans_doublons(self, peintre) -> tuple[np.ndarray, np.ndarray]:
        """Points visibles, un seul par case de 2 x 2 pixels : le rendu est le même.

        Sur un trait, les cases sont plus grandes pour que les points restent séparés.
        """
        x, y = self._xy
        t, cadre = peintre.worldTransform(), peintre.viewport()
        px, py = x * t.m11() + t.dx(), y * t.m22() + t.dy()
        n = self._taille
        visibles = (px > -n) & (px < cadre.width() + n) & (py > -n) & (py < cadre.height() + n)
        x, y = x[visibles], y[visibles]
        case = 3 * self._diametre if self._espacer else 2
        # Cases fixes par rapport aux données : les points ne sautent pas quand on déplace la vue.
        colonnes = (x * t.m11() // case).astype(np.int64)
        lignes = (y * t.m22() // case).astype(np.int64)
        if self._en_colonnes:
            lignes[:] = 0
        colonnes -= colonnes.min(initial=0)
        lignes -= lignes.min(initial=0)
        _, indices = np.unique(colonnes * 1_000_000 + lignes, return_index=True)
        return x[indices], y[indices]


class ZoneBande(pg.GraphicsObject):
    """Moyenne ± écart-type. Plus claire là où des essais manquent, absente s'il en reste trop peu."""

    def __init__(self, b: Bande, teinte: str):
        super().__init__()
        x, bas, haut = b.temps, b.moyenne - b.ecart, b.moyenne + b.ecart
        self._x, self._bas, self._haut = x, bas, haut
        self._etat = np.isfinite(bas) * (1 + (b.nombre == b.essais))  # 0 : rien, 1 : partiel, 2 : complet
        self._couleur = teinte
        y0, y1 = float(np.nanmin(bas)), float(np.nanmax(haut))
        self._cadre = QRectF(x[0], y0, x[-1] - x[0], y1 - y0)

    def boundingRect(self) -> QRectF:
        return self._cadre

    def paint(self, peintre, *_) -> None:
        t, largeur = peintre.worldTransform(), peintre.viewport().width()
        if not t.m11():
            return
        # Seulement ce qui est visible, et les extrêmes de chaque pixel : le rendu est le même.
        gauche, droite = -t.dx() / t.m11(), (largeur - t.dx()) / t.m11()
        i, j = np.searchsorted(self._x, [gauche, droite])
        n = max(1, (j - i) // max(largeur, 1))
        i, j = max(0, i // n * n - n), min(len(self._x), j + n)
        if j - i < 2:
            return
        x, bas, haut, etat = (v[i:j] for v in (self._x, self._bas, self._haut, self._etat))
        if n > 1:
            debuts = np.arange(0, j - i, n)
            x = x[debuts]
            bas, haut = np.fmin.reduceat(bas, debuts), np.fmax.reduceat(haut, debuts)
            etat = np.where(np.isfinite(bas), np.maximum(np.minimum.reduceat(etat, debuts), 1), 0)
        peintre.setRenderHint(QPainter.RenderHint.Antialiasing)
        peintre.setPen(Qt.PenStyle.NoPen)
        teinte = visible(self._couleur)
        bords = [0, *(np.flatnonzero(np.diff(etat)) + 1), len(etat)]
        for a, b in pairwise(bords):
            if not etat[a]:
                continue
            teinte.setAlphaF(OPACITE_ZONE if etat[a] == 2 else OPACITE_ZONE / 2.5)
            peintre.setBrush(teinte)
            if b < len(etat) and etat[b]:
                b += 1  # jusqu'à la partie suivante, sans fente
            contour = np.concatenate([x[a:b], x[a:b][::-1]]), np.concatenate([bas[a:b], haut[a:b][::-1]])
            peintre.drawPolygon(pg.functions.arrayToQPolygonF(*contour))


class Trait(pg.PlotDataItem):
    """Courbe dont l'étendue vient des mesures, et non de ce qui est dessiné.

    Après un très fort dézoom, pyqtgraph ne dessine plus aucun point : sans cela, « Vue complète »
    ne retrouverait plus la courbe.
    """

    def __init__(self, x: np.ndarray, y: np.ndarray, **options):
        super().__init__(x, y, **options)
        finis = [v[np.isfinite(v)] for v in (x, y)]
        self._etendues = [(float(v.min()), float(v.max())) if len(v) else (None, None) for v in finis]

    def dataBounds(self, ax, frac=1.0, orthoRange=None):
        if frac < 1 or orthoRange is not None:
            return super().dataBounds(ax, frac, orthoRange)
        return self._etendues[ax]


@dataclass
class Aspect:
    """Style d'une courbe, automatique puis corrigé par les réglages faits à la main."""

    couleur: str
    trait: list | None = None
    ligne: bool = True
    symbole: str = ""
    epaisseur: float | None = None  # None : selon le nombre de points
    taille: float | None = None


@dataclass(eq=False)
class Courbe:
    fichier: str
    capteur: str
    x: np.ndarray
    y: np.ndarray
    x_croissant: bool
    couleur: str = ""
    element: pg.GraphicsObject | None = None  # objet affiché dans le graphe
    marques: NuagePoints | None = None  # points posés sur le trait
    epaisseur: float = 2
    rapide: bool = False  # trait d'un pixel réel, pour les gros fichiers
    vue: pg.ViewBox | None = None  # celle de l'axe de gauche ou de droite
    rouge: bool = False  # mise en avant demandée : devant les autres
    bande: Bande | None = None  # moyenne d'un groupe, et non un essai
    zone: ZoneBande | None = None
    opacite: float = 1
    segments: bool = False  # trait dessiné segment par segment : bien plus rapide s'il est bruité
    estompee: bool = False  # derrière la courbe survolée

    def montrer(self, visible: bool) -> None:
        for element in filter(None, (self.element, self.zone)):
            element.setVisible(visible)

    def recolorer(self) -> None:
        """Reprend sa couleur dans le thème actuel. La bande le fait en se dessinant."""
        for element in filter(None, (self.element, self.marques)):
            stylo = pg.mkPen(element.opts["pen"])
            stylo.setColor(visible(self.couleur))
            element.setPen(stylo)

    def grossir(self, facteur: float, facteur_marques: float = 1) -> None:
        """Les traits se mesurent en pixels réels : les adapter à la finesse de l'image."""
        if self.marques:
            self.marques.grossir(facteur_marques)
        if isinstance(self.element, NuagePoints):
            self.element.grossir(facteur)
        else:
            stylo = pg.mkPen(self.element.opts["pen"])
            stylo.setWidthF(self.epaisseur * facteur)
            self.element.setPen(stylo)
