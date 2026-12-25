"""Zone de tracé : un ou plusieurs graphes interactifs."""

import html
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import pairwise

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QCursor, QFont, QImage, QPainter, QTransform

from .calculs import Bande, bande
from .configurations import PAR_CAPTEUR, PAR_FICHIER, Graphe
from .donnees import TEMPS
from .legende import LIGNE_MIN, MARGE, OPACITE_ZONE, Entree, Legende, dessiner, hauteur_ligne, largeur_colonne
from .style import (
    ENCRE,
    ENCRE_CLAIRE,
    FOND,
    ROUGE,
    SANS,
    SYMBOLES,
    TRAITS,
    TRAITS_NOMMES,
    Attribution,
    couleur,
    gris,
    nuance,
)

pg.setConfigOptions(background=FOND, foreground=ENCRE_CLAIRE, antialias=True)

RAYON_SURVOL = 25  # pixels
HAUTEUR_MIN = 190  # pixels par cadre
HAUTEUR_CONFORT = 300  # en dessous, un écran assez large passe sur plusieurs colonnes
LARGEUR_COLONNE = 800
ETIREMENT_MAX = 5  # largeur / hauteur d'un cadre
PART_LEGENDE = 0.4  # largeur maximale de la légende d'une image, par rapport aux graphes
ECHELLE_IMAGE = 2  # images deux fois plus fines que l'écran, nettes dans un document
CAPTEUR, FICHIER, COUPLE = "capteur", "fichier", "couple"  # sens de la couleur dans un graphe
REGLABLES = frozenset({"couleur", "epaisseur", "trait", "symbole", "taille"})
REGLABLES_FICHIER = frozenset({"couleur", "epaisseur"})  # quand le trait désigne le capteur
REGLABLES_CAPTEUR = REGLABLES - REGLABLES_FICHIER
AUTRES = "Autres fichiers"  # hors des groupes comparés
SEUL = "\0"  # devant le nom d'un fichier comparé seul, pour ne pas le confondre avec un groupe
BANDE = "\1"  # devant le nom d'un groupe, à la place d'un fichier : sa bande de référence
BANDE_SEULE, BANDE_ET_COURBES = "seule", "avec"  # essais du groupe masqués, ou pâles derrière
GRIS_BANDE = "#404040"  # sur des essais de toutes les couleurs
OPACITE_ESSAIS = 0.35
SEUIL_ESTOMPER = 6  # courbes par cadre : au-delà, le survol estompe les autres
SEUIL_TRAIT_FIN = 20_000  # points par cadre : au-delà, un trait de 1 px est 30 fois plus rapide à dessiner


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
        super().__init__(x, y, pen=pg.mkPen(couleur, width=self._diametre))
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
            self._dessiner(peintre, x, y, contour, QColor(FOND))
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
        self._teinte = QColor(teinte)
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
        bords = [0, *(np.flatnonzero(np.diff(etat)) + 1), len(etat)]
        for a, b in pairwise(bords):
            if not etat[a]:
                continue
            self._teinte.setAlphaF(OPACITE_ZONE if etat[a] == 2 else OPACITE_ZONE / 2.5)
            peintre.setBrush(self._teinte)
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


def bande_possible(graphe: Graphe) -> bool:
    """Une moyenne à chaque instant n'a de sens que pour des essais superposés selon le temps."""
    return graphe.x == TEMPS and graphe.disposition != PAR_FICHIER


def sans_extension(fichier: str) -> str:
    return fichier.rsplit(".", 1)[0]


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


class Vue(pg.ViewBox):
    """Vue principale d'un cadre, avec si besoin une seconde échelle Y à droite.

    La souris agit sur les deux échelles dans le graphe, et sur une seule au-dessus de son axe.
    """

    droite: "VueDroite | None" = None

    def __init__(self):
        super().__init__()
        self.liees: list[pg.ViewBox] = []  # vues qui suivent l'axe X de celle-ci
        self.a_la_souris = False

    def wheelEvent(self, evenement, axis=None) -> None:
        self._suivre(lambda: super(Vue, self).wheelEvent(evenement, axis), axis)

    def mouseDragEvent(self, evenement, axis=None) -> None:
        self._suivre(lambda: super(Vue, self).mouseDragEvent(evenement, axis), axis)

    def _suivre(self, action, axis) -> None:
        """Applique aussi le zoom ou le déplacement vertical à l'échelle de droite."""
        a, b = self.viewRange()[1]
        self.a_la_souris = True
        try:
            action()
        finally:
            self.a_la_souris = False
        a2, b2 = self.viewRange()[1]
        if self.droite and axis is None and (a, b) != (a2, b2):
            c, d = self.droite.viewRange()[1]
            k = (d - c) / (b - a)
            self.droite.setYRange(c + (a2 - a) * k, c + (b2 - a) * k, padding=0)

    def linkedViewChanged(self, vue, axe) -> None:
        """Une vue qui suit celle-ci ne change son étendue que si on la zoome à la souris."""
        if vue not in self.liees or getattr(vue, "a_la_souris", False):
            super().linkedViewChanged(vue, axe)

    def childrenBounds(self, *args, **options):
        """L'étendue en X tient compte de toutes les courbes de même axe X."""
        x, y = super().childrenBounds(*args, **options)
        for vue in self.liees:
            autre = vue.childrenBounds(*args, **options)[0]
            if x and autre:
                x = [min(x[0], autre[0]), max(x[1], autre[1])]
            x = x or autre
        return [x, y]


class VueDroite(pg.ViewBox):
    """Seconde échelle Y, superposée à la vue principale qui reçoit la souris à sa place."""

    def __init__(self, cadre: pg.PlotItem):
        super().__init__(enableMenu=False)
        self.setParentItem(cadre)  # après l'initialisation, sinon l'échelle ne s'ajuste pas seule
        self._principale = cadre.vb
        self.placer(False)
        cadre.vb.droite = self
        cadre.vb.liees.append(self)
        self.setXLink(cadre.vb)
        cadre.vb.sigResized.connect(self._caler)
        self._caler()

    def placer(self, devant: bool) -> None:
        self.setZValue(self._principale.zValue() + (1 if devant else -1))

    def _caler(self) -> None:
        self.setGeometry(self._principale.geometry())
        self.linkedViewChanged(self._principale, self.XAxis)

    def wheelEvent(self, evenement, axis=None) -> None:
        if axis is None:
            evenement.ignore()
        else:
            super().wheelEvent(evenement, axis)

    def mouseDragEvent(self, evenement, axis=None) -> None:
        if axis is None:
            evenement.ignore()
        else:
            super().mouseDragEvent(evenement, axis)


class ZoneGraphes(pg.GraphicsLayoutWidget):
    """Affiche une liste de graphes. Un graphe peut occuper plusieurs cadres empilés."""

    def __init__(self):
        super().__init__()
        # Un cadre est repéré par (nom du graphe, axe X, disposition, capteur ou fichier).
        self._cadres: dict[tuple, pg.PlotItem] = {}
        self._courbes: dict[tuple, list[Courbe]] = {}
        self._graphes: dict[str, Graphe] = {}
        self._fichiers: list[str] = []
        self._nb_fichiers = 0
        self.legende = Legende()  # à placer à côté
        self.legende.survolee.connect(self._mettre_en_avant)
        self._numeros_fichiers = Attribution()
        self._numeros_capteurs: dict[str, Attribution] = {}
        self._numeros_couples: dict[str, Attribution] = {}
        self._limites = None
        self._colonnes, self._tailles, self._finesse = 1, [], 1.0
        self._survol = None
        self._en_avant: str | None = None  # fichier survolé
        self._groupes: dict[str, str] | None = None
        self._styles: dict[tuple, dict] = {}
        self._rouges: frozenset[str] = frozenset()
        self._nom_rouge = ""
        self._titre_temps = TEMPS
        self._lissages: dict[str, float] = {}
        self._bande, self._nom_groupe = "", ""
        self._proxy = pg.SignalProxy(
            self.scene().sigMouseMoved, rateLimit=40, slot=lambda args: self._survoler(args[0])
        )

    # ------------------------------------------------------------------ tracé

    def tracer(
        self,
        graphes: list[Graphe],
        fichiers: list[str],
        donnees: dict[str, dict[str, np.ndarray]],
        limites=None,
        titre_temps: str = TEMPS,
        groupes: dict[str, str] | None = None,
        seuls: Iterable[str] = (),
        rouges: frozenset[str] = frozenset(),
        nom_rouge: str = "",
        styles: dict[tuple, dict] | None = None,
        lissages: dict[str, float] | None = None,
        bande: str = "",
        nom_groupe: str = "",
    ) -> list[str]:
        """Trace les graphes et renvoie les couples fichier / capteur sans données.

        `lissages` ({capteur: durée}) : capteurs déjà lissés dans `donnees`, à signaler.
        `bande` : BANDE_SEULE ou BANDE_ET_COURBES pour résumer chaque groupe comparé, ou tous les
        fichiers s'il n'y en a pas (`nom_groupe` les désigne), par sa moyenne et son écart-type.
        Voir `attribuer` pour les autres réglages.
        Le zoom est conservé d'un appel à l'autre, sauf si les limites temporelles changent.
        """
        garder = limites == self._limites
        zooms = self._lire_zooms() if garder else {}
        zooms_droite = self._lire_zooms_droite() if garder else {}
        self._effacer_survol()
        self._limites, self._titre_temps, self._lissages = limites, titre_temps, lissages or {}
        self._bande, self._nom_groupe = bande, nom_groupe
        self.attribuer(fichiers, groupes, seuls, rouges, nom_rouge, styles)
        self._graphes = {g.nom: g for g in graphes}
        self._oublier_souris()
        self.clear()
        self._cadres, self._courbes = {}, {}
        manquants, a_placer = [], []
        for graphe in graphes:
            nom = graphe.nom
            couples = [(f, c) for c in graphe.y for f in fichiers]
            if bande and bande_possible(graphe):
                couples = [(BANDE, c) for c in graphe.y] + couples
            self._numeros_capteurs.setdefault(nom, Attribution()).mettre_a_jour(graphe.y)
            self._numeros_couples.setdefault(nom, Attribution()).mettre_a_jour(couples)
            cadres, absents = self._grouper(graphe, fichiers, donnees)
            manquants += absents
            if cadres:
                a_placer.append((graphe, cadres))
        self._placer(a_placer)
        self.legende.remplir(self._entrees([g.nom for g, _ in a_placer]))
        self._lier_axes()
        self._restaurer_zooms(zooms)
        for cle, plage in zooms_droite.items():
            if cle in self._cadres and self._cadres[cle].vb.droite:
                self._cadres[cle].vb.droite.setYRange(*plage, padding=0)
        return list(dict.fromkeys(manquants))

    def _oublier_souris(self) -> None:
        """pyqtgraph garde les objets survolés ou déplacés, que le nouveau tracé va supprimer."""
        scene = self.scene()
        scene.dragItem = scene.lastHoverEvent = None
        scene.hoverItems.clear()

    def attribuer(
        self,
        fichiers: list[str],
        groupes: dict[str, str] | None = None,
        seuls: Iterable[str] = (),
        rouges: frozenset[str] = frozenset(),
        nom_rouge: str = "",
        styles: dict[tuple, dict] | None = None,
    ) -> None:
        """Choisit la couleur de chaque fichier, sans rien tracer.

        `groupes` ({fichier: groupe}) donne une famille de couleurs à chaque groupe.
        Les fichiers `seuls` ont chacun la leur, même s'ils sont aussi dans un groupe.
        `rouges` : fichiers mis en avant en rouge, sous le nom `nom_rouge` dans la légende.
        `styles` : réglages à la main, par fichier (FICHIER, f), par capteur (CAPTEUR, c) ou par
        courbe (COUPLE, f, c), selon ce que désigne sa ligne de légende.
        """
        if groupes:
            seuls = {f: SEUL + f for f in seuls}
            groupes = {f: g for f, g in groupes.items() if f not in seuls} | seuls
        self._groupes = groupes
        self._rouges, self._nom_rouge, self._styles = rouges, nom_rouge, styles or {}
        self._numeros_groupes = {g: i for i, g in enumerate(dict.fromkeys((groupes or {}).values()))}
        self._rangs, tailles = {}, dict.fromkeys(self._numeros_groupes, 0)
        for f, g in (groupes or {}).items():  # rang stable, même si des fichiers sont décochés
            self._rangs[f] = tailles[g]
            tailles[g] += 1
        self._fichiers, self._nb_fichiers = list(fichiers), len(fichiers)
        self._numeros_fichiers.mettre_a_jour(fichiers)

    def section(self, fichier: str) -> str:
        """Groupe comparé auquel le fichier appartient ; vide pour un fichier seul."""
        if not self._groupes:
            return ""
        groupe = self._groupes.get(fichier, AUTRES)
        return "" if groupe.startswith(SEUL) else groupe

    def couleur_groupe(self, groupe: str) -> str:
        n = self._numeros_groupes.get(groupe)
        return gris(1) if n is None else nuance(n, len(self._numeros_groupes), 0)

    def couleur_fichier(self, fichier: str) -> str:
        """Couleur du fichier dans un graphe où elle le désigne, réglage à la main compris."""
        if fichier in self._rouges:
            return ROUGE
        return self._styles.get((FICHIER, fichier), {}).get("couleur") or self._teinte(fichier)

    def _teinte(self, fichier: str, nb: int = 1, i: int = 0) -> str:
        """Couleur automatique ; `i` parmi `nb` si le fichier a plusieurs couleurs."""
        groupe = (self._groupes or {}).get(fichier)
        rang = self._rangs[fichier] if groupe else self._numeros_fichiers[fichier]
        rang = rang * nb + i
        if groupe:
            return nuance(self._numeros_groupes[groupe], len(self._numeros_groupes), rang)
        return gris(rang) if self._groupes else couleur(rang)

    def _placer(self, a_placer: list[tuple]) -> None:
        """Empile les cadres, ou les range en colonnes si l'écran est large.

        Les cadres d'un même graphe restent empilés, sauf s'il est seul affiché.
        """
        for rangee in range(self.ci.layout.rowCount()):
            self.ci.layout.setRowStretchFactor(rangee, 0)
        seul = len(a_placer) == 1
        tailles = [len(groupes) for _, groupes in a_placer]
        self._tailles = [1] * tailles[0] if seul else tailles
        self._colonnes = n = self._nb_colonnes()
        self._finesse = self.devicePixelRatioF()
        rang = 0
        for i, (graphe, groupes) in enumerate(a_placer):
            if seul or n == 1:
                places = [(self, (rang + k) // n, (rang + k) % n) for k in range(len(groupes))]
                rang += len(groupes)
            else:
                case = self.addLayout(row=i // n, col=i % n)
                case.setContentsMargins(0, 0, 0, 0)
                places = [(case, k, 0) for k in range(len(groupes))]
                self.ci.layout.setRowStretchFactor(i // n, self._hauteurs(n)[i // n])
            self._ajouter_graphe(graphe, groupes, places)
        self.setMinimumHeight(HAUTEUR_MIN * sum(self._hauteurs(n)))

    def _hauteurs(self, colonnes: int) -> list[int]:
        """Nombre de cadres empilés dans chaque rangée."""
        t = self._tailles
        return [max(t[i : i + colonnes]) for i in range(0, len(t), colonnes)]

    def _nb_colonnes(self) -> int:
        """Le moins de colonnes possible sans cadres trop bas ni trop étirés."""
        cadre = self.parentWidget()
        if cadre is None or not self._tailles:
            return 1
        maximum = max(1, min(len(self._tailles), cadre.width() // LARGEUR_COLONNE))
        for n in range(1, maximum):
            hauteur = cadre.height() / sum(self._hauteurs(n))
            if hauteur >= max(HAUTEUR_CONFORT, cadre.width() / n / ETIREMENT_MAX):
                return n
        return maximum

    def a_redisposer(self) -> bool:
        """Vrai si la fenêtre a changé de taille ou d'écran au point de changer la disposition."""
        return (self._nb_colonnes(), self.devicePixelRatioF()) != (self._colonnes, self._finesse)

    @property
    def vide(self) -> bool:
        return not self._cadres

    def _grouper(self, graphe: Graphe, fichiers: list[str], donnees):
        """Répartit les courbes par cadre."""
        groupes: dict[str, list[Courbe]] = {}
        manquants = []
        if graphe.disposition == PAR_FICHIER:
            couples = [(f, c) for f in fichiers for c in graphe.y]
        else:
            couples = [(f, c) for c in graphe.y for f in fichiers]
        for fichier, capteur in couples:
            colonnes = donnees[fichier]
            x, y = colonnes.get(graphe.x), colonnes.get(capteur)
            if x is not None and y is not None:
                x, y = preparer(x, y)
            if x is None or y is None or not np.isfinite(y).any():
                manquants.append(f"{fichier} / {capteur}")
                continue
            croissant = graphe.x == TEMPS and bool(np.all(np.diff(x) >= 0))
            cle = {PAR_CAPTEUR: capteur, PAR_FICHIER: fichier}.get(graphe.disposition, "")
            groupes.setdefault(cle, []).append(
                Courbe(fichier, capteur, x, y, croissant, rouge=fichier in self._rouges)
            )
        if self._bande and bande_possible(graphe):
            for cle, courbes in groupes.items():
                groupes[cle] = self._resumer(courbes, graphe)
        return groupes, manquants

    def _resumer(self, courbes: list[Courbe], graphe: Graphe) -> list[Courbe]:
        """Ajoute les bandes de référence, à la place des essais résumés ou devant eux.

        Le rouge et les fichiers comparés seuls n'y comptent pas : ils s'y comparent.
        """
        familles: dict[tuple, list[Courbe]] = {}
        for c in courbes:
            groupe = (self._groupes or {}).get(c.fichier, AUTRES if self._groupes else "")
            if not c.rouge and groupe != AUTRES and not groupe.startswith(SEUL):
                familles.setdefault((groupe, c.capteur), []).append(c)
        bandes, resumees = [], set()
        for (groupe, capteur), siennes in familles.items():
            if b := bande((c.x, c.y) for c in siennes):
                bandes.append(Courbe(BANDE + groupe, capteur, b.temps, b.moyenne, True, bande=b))
                resumees |= {id(c) for c in siennes}
        for c in courbes:
            c.opacite = OPACITE_ESSAIS if id(c) in resumees else 1
        if self._bande == BANDE_SEULE:
            courbes = [c for c in courbes if id(c) not in resumees]
        return courbes + bandes

    @property
    def bandes(self) -> list[Courbe]:
        return [c for courbes in self._courbes.values() for c in courbes if c.bande]

    def _ajouter_graphe(
        self, graphe: Graphe, groupes: dict[str, list[Courbe]], places: list[tuple]
    ) -> None:
        for rang, (sous_cle, courbes) in enumerate(groupes.items()):
            conteneur, rangee, colonne = places[rang]
            cadre = conteneur.addPlot(row=rangee, col=colonne, viewBox=Vue())
            cle = (graphe.nom, graphe.x, graphe.disposition, sous_cle)
            self._cadres[cle], self._courbes[cle] = cadre, courbes

            self._habiller(cadre, graphe, courbes)
            par_fichier = graphe.disposition == PAR_FICHIER
            titres = [graphe.nom] if rang == 0 and graphe.nom else []
            titres += [sous_cle] if par_fichier else []
            if titres:
                encre = ROUGE if par_fichier and courbes[0].rouge else ENCRE
                cadre.setTitle(html.escape(" · ".join(titres)), color=encre, size="10pt")

            fin = sum(len(c.x) for c in courbes) > SEUIL_TRAIT_FIN
            rouges = [c for c in courbes if c.rouge and not par_fichier]
            rouge_fin = sum(len(c.x) for c in rouges) > SEUIL_TRAIT_FIN
            for c in courbes:
                c.epaisseur = 1 if fin else 2
                if c.rouge and rouges and not rouge_fin:
                    c.epaisseur = 3
                if c.bande:
                    c.epaisseur = 2 if self._bande == BANDE_SEULE else 3
                c.rapide = c.epaisseur == 1
                self._ajouter_courbe(cadre, c, graphe)
                self._ajuster_trait(c, self._finesse)

    def _titre_x(self, x: str) -> str:
        return self._titre_temps if x == TEMPS else self._nommer(x)

    def _nommer(self, capteur: str) -> str:
        """Nom affiché partout : il signale un capteur lissé, à l'écran comme dans les images."""
        duree = self._lissages.get(capteur)
        return f"{capteur} (lissé {duree:g} s)" if duree else capteur

    def _habiller(self, cadre: pg.PlotItem, graphe: Graphe, courbes: list[Courbe]) -> None:
        """Axes, titres et grille. L'axe de droite n'existe que s'il reste une courbe à gauche."""
        capteurs = list(dict.fromkeys(c.capteur for c in courbes))
        droite = [c for c in capteurs if c in graphe.droite]
        gauche = [c for c in capteurs if c not in graphe.droite]
        if not droite or not gauche:
            gauche, droite = capteurs, []
        for c in courbes:
            c.vue = cadre.vb
        cadre.showGrid(x=True, y=True, alpha=0.15)
        cadre.setMenuEnabled(False)
        titres = {
            "bottom": self._titre_x(graphe.x),
            "left": ", ".join(map(self._nommer, gauche)) if droite or len(gauche) == 1 else "",
        }
        if droite:
            vue = VueDroite(cadre)
            for c in courbes:
                if c.capteur in droite:
                    c.vue = vue
            cadre.showAxis("right")
            cadre.getAxis("right").linkToView(vue)
            cadre.getAxis("right").setGrid(False)
            titres["right"] = ", ".join(map(self._nommer, droite))
        seuls = {"left": gauche, "right": droite}
        for cote, titre in titres.items():
            axe = cadre.getAxis(cote)
            axe.enableAutoSIPrefix(False)  # garder les unités du fichier
            axe.setTextPen(ENCRE_CLAIRE)
            # Place fixe d'un graphe à l'autre, sinon le titre peut chevaucher les graduations.
            axe.setStyle(autoReduceTextSpace=False)
            encre = ENCRE
            if droite and len(seuls.get(cote, ())) == 1 and self._sens_couleur(graphe) == CAPTEUR:
                # La couleur désigne le capteur : l'axe prend celle de sa courbe.
                sienne = next(c for c in courbes if c.capteur == seuls[cote][0])
                encre = self._aspect(sienne, graphe).couleur
                axe.setTextPen(encre)
            if titre:
                axe.setLabel(html.escape(titre), color=encre)

    def _lier_axes(self) -> None:
        """Zoom commun pour les cadres de même axe X, et axes Y alignés."""
        premiers: dict[str, pg.PlotItem] = {}
        for (_, x, _, _), cadre in self._cadres.items():
            if x in premiers:
                premiers[x].vb.liees.append(cadre.vb)  # avant la liaison, qui a un effet immédiat
                cadre.setXLink(premiers[x])
            premiers.setdefault(x, cadre)
            if len(self._cadres) > 1:
                cadre.getAxis("left").setWidth(70)
        if len(self._cadres) > 1 and any(c.vb.droite for c in self._cadres.values()):
            for cadre in self._cadres.values():
                axe = cadre.getAxis("right")
                if not cadre.vb.droite:  # même largeur de tracé que les autres
                    cadre.showAxis("right")
                    axe.setGrid(False)
                    axe.setStyle(showValues=False, tickLength=0)
                    axe.setPen(None)
                axe.setWidth(70)

    # ------------------------------------------------------ couleurs et légende

    def _sens_couleur(self, graphe: Graphe) -> str:
        """Ce que la couleur distingue dans ce graphe : CAPTEUR, FICHIER ou les deux (COUPLE)."""
        plusieurs = len(graphe.y) > 1
        if graphe.disposition == PAR_FICHIER or (self._nb_fichiers == 1 and plusieurs):
            return CAPTEUR
        superpose = plusieurs and graphe.disposition != PAR_CAPTEUR
        if superpose and (graphe.points or len(graphe.y) > len(TRAITS)):
            return COUPLE  # le trait ne suffit pas à distinguer les capteurs
        return FICHIER

    def _style(self, c: Courbe, graphe: Graphe) -> tuple[str, list | None]:
        """Couleur, et type de trait s'il y a plusieurs capteurs dans le cadre."""
        nc = self._numeros_capteurs[graphe.nom][c.capteur]
        sens = self._sens_couleur(graphe)
        if sens == CAPTEUR:
            return couleur(nc), None
        plusieurs = graphe.disposition != PAR_CAPTEUR and len(graphe.y) > 1
        trait = TRAITS[nc % len(TRAITS)] if plusieurs else None
        if c.bande:
            return self._teinte_bande(c, graphe), trait
        if c.rouge:
            return ROUGE, trait
        if sens != COUPLE:
            return self._teinte(c.fichier), trait
        if self._groupes:
            return self._teinte(c.fichier, len(graphe.y), graphe.y.index(c.capteur)), trait
        return couleur(self._numeros_couples[graphe.nom][c.fichier, c.capteur]), trait

    def _teinte_bande(self, c: Courbe, graphe: Graphe) -> str:
        """Couleur du groupe. Devant ses essais, une autre nuance que les leurs."""
        groupe, seule = c.fichier.removeprefix(BANDE), self._bande == BANDE_SEULE
        couple = self._sens_couleur(graphe) == COUPLE
        if groupe:
            rang = 0 if seule else sum(g == groupe for g in self._groupes.values())
            if couple:
                rang = rang * len(graphe.y) + graphe.y.index(c.capteur)
            return nuance(self._numeros_groupes[groupe], len(self._numeros_groupes), rang)
        if couple:
            return couleur(self._numeros_couples[graphe.nom][BANDE, c.capteur])
        return couleur(0) if seule else GRIS_BANDE

    def _separe(self, graphe: Graphe) -> bool:
        """Vrai si la couleur désigne le fichier et le trait le capteur, chacun sur sa ligne."""
        plusieurs = len(graphe.y) > 1 and graphe.disposition != PAR_CAPTEUR
        return plusieurs and self._sens_couleur(graphe) == FICHIER

    def _aspect(self, c: Courbe, graphe: Graphe) -> Aspect:
        teinte, trait = self._style(c, graphe)
        if c.bande:
            regle = self._styles.get((CAPTEUR, c.capteur), {}) if self._separe(graphe) else {}
            return Aspect(teinte, TRAITS_NOMMES.get(regle["trait"]) if "trait" in regle else trait)
        a = Aspect(teinte, trait, not graphe.points, "rond" if graphe.points else "")
        sens = self._sens_couleur(graphe)
        if graphe.points and c.rouge and sens == COUPLE:  # ni couleur ni trait pour les distinguer
            formes = list(SYMBOLES)
            a.symbole = formes[self._numeros_capteurs[graphe.nom][c.capteur] % len(formes)]
        if self._separe(graphe):
            du_fichier = self._styles.get((FICHIER, c.fichier), {})
            du_capteur = self._styles.get((CAPTEUR, c.capteur), {})
            regle = {p: v for p, v in du_fichier.items() if p in REGLABLES_FICHIER}
            regle |= {p: v for p, v in du_capteur.items() if p in REGLABLES_CAPTEUR}
        else:
            cle = {CAPTEUR: (CAPTEUR, c.capteur), FICHIER: (FICHIER, c.fichier)}.get(sens)
            regle = self._styles.get(cle or (COUPLE, c.fichier, c.capteur), {})
        if "couleur" in regle and not (c.rouge and sens != CAPTEUR):
            a.couleur = regle["couleur"]
        if "trait" in regle:
            a.ligne = regle["trait"] != SANS
            a.trait = TRAITS_NOMMES.get(regle["trait"])
        if "symbole" in regle:
            a.symbole = "" if regle["symbole"] == SANS else regle["symbole"]
        if not a.ligne and not a.symbole:
            a.symbole = "rond"  # ni trait ni points : la courbe disparaîtrait
        a.epaisseur, a.taille = regle.get("epaisseur"), regle.get("taille")
        return a

    def _entrees(self, noms: list[str]) -> list[Entree]:
        """Légende commune à ces graphes : une seule ligne par fichier, même s'il est dans tous."""
        par_graphe = {n: [] for n in noms}
        for cle, courbes in self._courbes.items():
            if cle[0] in par_graphe:
                par_graphe[cle[0]] += courbes
        sens = {n: self._sens_couleur(self._graphes[n]) for n in noms}
        communs = [n for n in noms if sens[n] == FICHIER]
        entrees = self._lignes_fichiers([c for n in communs for c in par_graphe[n]], communs)
        for n in noms:
            graphe, courbes = self._graphes[n], par_graphe[n]
            titre = n if len(noms) > 1 else ""
            if sens[n] == COUPLE:
                lignes = self._lignes_fichiers(courbes, [n], avec_capteur=True)
            elif len(graphe.y) == 1 or (sens[n] == FICHIER and graphe.disposition == PAR_CAPTEUR):
                continue  # le capteur est déjà le titre de l'axe Y
            else:
                if sens[n] == CAPTEUR and graphe.disposition != PAR_FICHIER and courbes:
                    seul = sans_extension(courbes[0].fichier)
                    titre = f"{titre} · {seul}" if titre else seul
                titre = titre or ("Capteurs" if entrees else "")
                lignes = []
                for y in graphe.y:
                    siennes = [c for c in courbes if c.capteur == y]
                    if siennes:
                        a = self._aspect(siennes[0], graphe)
                        propre = sens[n] == CAPTEUR
                        lignes.append(
                            Entree(
                                self._nommer(y) + self._cote(siennes[0]),
                                a.couleur if propre else ENCRE,
                                a.trait,
                                a.ligne,
                                a.symbole,
                                a.epaisseur if propre else None,
                                cles=((CAPTEUR, y),),
                                reglables=REGLABLES if propre else REGLABLES_CAPTEUR,
                                courbes=siennes,
                            )
                        )
            entrees += [Entree(titre, titre=True)] if titre and lignes else []
            entrees += lignes
        toutes = [c for courbes in par_graphe.values() for c in courbes]
        if any(c.bande for c in toutes):
            entrees += [Entree(note, ligne=False) for note in self._notes_bande(toutes)]
        return entrees

    def _notes_bande(self, courbes: list[Courbe]) -> list[str]:
        """Comment lire la bande : dans la légende, donc aussi dans les images."""
        notes = ["Zone : ± 1 écart-type"]
        if any(c.bande and (c.bande.nombre < c.bande.essais).any() for c in courbes):
            notes.append("Clair : essais incomplets")
        if any(c.rouge for c in courbes):
            notes.append("Rouge exclu de la moyenne")
        if self._titre_temps == TEMPS:
            notes.append("Attention : essais non recalés")
        return notes

    @staticmethod
    def _cote(c: Courbe) -> str:
        """Axe sur lequel lire la courbe, quand le cadre en a deux."""
        if isinstance(c.vue, VueDroite):
            return " (axe droit)"
        return " (axe gauche)" if c.vue.droite else ""

    def _lignes_fichiers(
        self, courbes: list[Courbe], noms: list[str], avec_capteur: bool = False
    ) -> list[Entree]:
        """Une ligne par fichier (ou par courbe), le rouge en tête puis groupe par groupe."""
        lignes: dict = {}
        sections: dict[str, list[Courbe]] = {}
        separe = all(self._separe(self._graphes[n]) for n in noms)
        for c in courbes:
            groupe = (self._groupes or {}).get(c.fichier, AUTRES) if self._groupes else ""
            groupe = c.fichier.removeprefix(BANDE) if c.bande else groupe
            section = "" if c.rouge else groupe
            sections.setdefault(section, []).append(c)
            nom = self._nom_rouge if c.rouge else sans_extension(c.fichier)
            nom = c.fichier if c.bande else nom
            capteur = c.capteur if avec_capteur else ""
            cle = (section, nom, capteur)
            if cle not in lignes:
                graphe = next(g for g in map(self._graphes.get, noms) if c.capteur in g.y)
                a = self._aspect(c, graphe)
                if self._separe(graphe):  # le trait et les points sont sur la ligne du capteur
                    a.trait, a.ligne, a.symbole = None, True, ""
                if c.bande:  # le même groupe peut avoir moins d'essais pour certains capteurs
                    nb = sorted({b.bande.essais for b in courbes if b.bande and b.fichier == nom
                                 and capteur in ("", b.capteur)})  # fmt: skip
                    nom = f"Moyenne de {' à '.join(map(str, dict.fromkeys((nb[0], nb[-1]))))} essais"
                lignes[cle] = Entree(
                    f"{nom} · {self._nommer(capteur)}{self._cote(c)}" if capteur else nom,
                    a.couleur,
                    a.trait,
                    a.ligne,
                    a.symbole,
                    a.epaisseur,
                    reglables=(REGLABLES_FICHIER if separe else REGLABLES)
                    - ({"couleur"} if c.rouge else set()),
                    zone=c.bande is not None,
                    fichier=c.fichier,
                )
            entree = lignes[cle]
            reglee = (COUPLE, c.fichier, c.capteur) if avec_capteur else (FICHIER, c.fichier)
            if reglee not in entree.cles and not c.bande:
                entree.cles += (reglee,)
            entree.courbes.append(c)
            if entree.fichier != c.fichier:
                entree.fichier = None  # groupe entier en rouge
        # Les fichiers seuls n'ont pas de titre : avant les groupes, pour ne pas sembler en faire partie.
        ordre = ["", *sorted(self._numeros_groupes, key=lambda g: not g.startswith(SEUL)), AUTRES]
        entrees = []
        for section in sorted(sections, key=ordre.index):
            siennes = [e for cle, e in lignes.items() if cle[0] == section]
            if section and not section.startswith(SEUL):
                teinte = self.couleur_groupe(section)
                entrees.append(Entree(section, teinte, titre=True, courbes=sections[section]))
            siennes.sort(
                key=lambda e: (
                    not e.courbes[0].rouge,
                    not e.zone,
                    0 if e.zone else self._fichiers.index(e.courbes[0].fichier),
                )
            )
            if not section and self._nom_groupe and any(e.zone for e in siennes):
                premiere = next(i for i, e in enumerate(siennes) if e.zone)
                siennes.insert(premiere, Entree(self._nom_groupe, titre=True))
            entrees += siennes
        return entrees

    def _ajuster_trait(self, c: Courbe, finesse: float, devant: bool = False) -> None:
        """Même épaisseur apparente à l'écran, agrandi ou non par Windows, et dans une image."""
        points = isinstance(c.element, NuagePoints)
        if devant:
            facteur = 1.5 if points else max(3, c.epaisseur + 1) / c.epaisseur
            c.grossir(finesse * facteur, finesse * 1.5)
            return
        if c.estompee and c.segments:
            c.grossir(1 / c.epaisseur, finesse)  # un pixel, rapide aussi sans les segments
            return
        c.grossir(1 if c.rapide and not points else finesse, finesse)

    def _allonger(self, c: Courbe, cadre: pg.PlotItem) -> float:
        """Allonge les tirets d'une mesure bruitée, dont le tracé en zigzag les rendrait invisibles.

        Rapport entre la longueur du tracé et celle de la courbe lissée, pour un cadre courant.
        """
        voisines = [v for cs in self._courbes.values() for v in cs if v.vue is c.vue]
        xs = [v.x for v in self._courbes_du_cadre(cadre)]
        largeur = max(map(np.nanmax, xs)) - min(map(np.nanmin, xs))
        hauteur = max(np.nanmax(v.y) for v in voisines) - min(np.nanmin(v.y) for v in voisines)
        valides = np.isfinite(c.x) & np.isfinite(c.y)
        if not largeur or not hauteur or valides.sum() < 200:
            return 1
        points = np.column_stack([c.x[valides] * 900 / largeur, c.y[valides] * 600 / hauteur])

        def longueur(p: np.ndarray) -> float:
            return float(np.hypot(*np.diff(p, axis=0).T).sum())

        lissee = np.array([bloc.mean(axis=0) for bloc in np.array_split(points, 100)])
        return float(np.clip(longueur(points) / max(longueur(lissee), 1), 1, 15))

    def _courbes_du_cadre(self, cadre: pg.PlotItem) -> list[Courbe]:
        return next(self._courbes[cle] for cle, autre in self._cadres.items() if autre is cadre)

    def _plan(self, c: Courbe) -> int:
        """Ordre d'affichage : le rouge devant, puis les fichiers seuls, sous la courbe survolée."""
        if c.rouge:
            return 5
        if c.bande:
            return 4
        return 3 if (self._groupes or {}).get(c.fichier, "").startswith(SEUL) else 0

    def _ajouter_courbe(self, cadre: pg.PlotItem, c: Courbe, graphe: Graphe) -> None:
        a = self._aspect(c, graphe)
        if c.bande:
            c.zone = ZoneBande(c.bande, a.couleur)
            c.zone.setZValue(-5)
            (cadre if c.vue is cadre.vb else c.vue).addItem(c.zone)
        trait = a.trait
        if a.epaisseur:
            c.epaisseur, c.rapide = a.epaisseur, False
        if not a.ligne:
            c.element = NuagePoints(c.x, c.y, a.couleur, a.symbole, a.taille)
            c.element.setZValue(self._plan(c))
            c.element.setOpacity(c.opacite)
            (cadre if c.vue is cadre.vb else c.vue).addItem(c.element)
            return
        if trait:
            facteur = self._allonger(c, cadre) * 2 / min(c.epaisseur, 3)
            trait = [v * facteur for v in trait]
        stylo = pg.mkPen(a.couleur, width=c.epaisseur, dash=trait)
        c.element = Trait(c.x, c.y, connect="finite", pen=stylo)
        (cadre if c.vue is cadre.vb else c.vue).addItem(c.element)
        c.element.setZValue(self._plan(c))
        c.element.setOpacity(c.opacite)
        # Transparents, les segments se verraient là où ils se recouvrent.
        c.segments = trait is None and c.epaisseur > 1 and c.opacite == 1
        if c.segments:
            c.element.curve.setSegmentedLineMode("on")
        if c.x_croissant:
            # Affichage fluide des gros fichiers, sans perdre les pics.
            c.element.setClipToView(True)
            c.element.setDownsampling(auto=True, method="peak")
        if a.symbole:
            c.marques = NuagePoints(
                c.x, c.y, a.couleur, a.symbole, a.taille, espacer=True, en_colonnes=c.x_croissant
            )
            c.marques.setParentItem(c.element)  # masqué, estompé et mis devant avec le trait

    # ------------------------------------------------------------------- zoom

    def _lire_zooms(self) -> dict:
        """Zooms choisis à la main, à conserver quand la sélection change."""
        return {
            cle: (cadre.vb.viewRange(), self._echelles_auto(cadre.vb))
            for cle, cadre in self._cadres.items()
        }

    @staticmethod
    def _echelles_auto(vue: pg.ViewBox) -> tuple[bool, bool]:
        """Un cadre qui suit l'axe X d'un autre n'a pas de zoom X à lui."""
        x, y = vue.autoRangeEnabled()
        return bool(x) or vue.linkedView(pg.ViewBox.XAxis) is not None, bool(y)

    def _lire_zooms_droite(self) -> dict:
        return {
            cle: cadre.vb.droite.viewRange()[1]
            for cle, cadre in self._cadres.items()
            if cadre.vb.droite and not cadre.vb.droite.autoRangeEnabled()[1]
        }

    def _restaurer_zooms(self, zooms: dict) -> None:
        plages_x = {
            cle[1]: plage_x for cle, ((plage_x, _), (auto_x, _)) in zooms.items() if not auto_x
        }
        for cle, cadre in self._cadres.items():
            if cle[1] in plages_x:
                cadre.setXRange(*plages_x[cle[1]], padding=0)
            if cle in zooms:
                (_, plage_y), (_, auto_y) = zooms[cle]
                if not auto_y:
                    cadre.setYRange(*plage_y, padding=0)

    def vue_complete(self) -> None:
        for cadre in self._cadres.values():
            cadre.enableAutoRange()
            if cadre.vb.droite:
                cadre.vb.droite.enableAutoRange(axis=pg.ViewBox.YAxis)

    # ----------------------------------------------------------------- survol

    def _survoler(self, position: QPointF) -> None:
        """Affiche les valeurs du point le plus proche de la souris."""
        self._effacer_bulle()
        proche = None
        for cle, cadre in self._cadres.items():
            if cadre.vb.sceneBoundingRect().contains(position):
                candidates = [c for c in self._courbes[cle] if c.element.isVisible()]
                proche = self._montrer_plus_proche(cadre, cle[1], candidates, position)
                break
        self._mettre_en_avant(proche.fichier if proche else None)

    def _mettre_en_avant(self, fichier: str | None) -> None:
        """Épaissit les courbes du fichier dans tous les cadres, et estompe les autres."""
        if fichier == self._en_avant:
            return
        ancien, self._en_avant = self._en_avant, fichier
        self.legende.mettre_en_avant(fichier)
        for courbes in self._courbes.values():
            estomper = fichier is not None and len(courbes) > SEUIL_ESTOMPER
            estomper = estomper and any(c.fichier == fichier for c in courbes)
            for c in courbes:
                devant = c.fichier == fichier
                efface = estomper and not devant and not c.rouge
                c.element.setOpacity(0.2 if efface else 1 if devant else c.opacite)
                change = efface != c.estompee
                c.estompee = efface
                if change and c.segments:
                    c.element.curve.setSegmentedLineMode("off" if efface else "on")
                if devant or c.fichier == ancien:
                    c.element.setZValue(10 if devant else self._plan(c))
                if devant or c.fichier == ancien or (change and c.segments):
                    self._ajuster_trait(c, self._finesse, devant)

    def _montrer_plus_proche(self, cadre, nom_x: str, courbes: list[Courbe], position):
        """Affiche la bulle du point le plus proche et renvoie sa courbe, s'il y en a un."""
        reperes = {}
        for vue in {c.vue for c in courbes}:
            reperes[vue] = (vue.mapSceneToView(position), *vue.viewPixelSize())
            if not all(reperes[vue][1:]):
                return None
        meilleur, distance_min = None, RAYON_SURVOL**2
        for c in courbes:
            souris, dx, dy = reperes[c.vue]
            debut, fin = 0, len(c.x)
            if c.x_croissant:
                marge = RAYON_SURVOL * dx
                debut, fin = np.searchsorted(c.x, [souris.x() - marge, souris.x() + marge])
            distances = ((c.x[debut:fin] - souris.x()) / dx) ** 2
            distances = distances + ((c.y[debut:fin] - souris.y()) / dy) ** 2
            if not np.isfinite(distances).any():
                continue
            i = int(np.nanargmin(distances))
            if distances[i] < distance_min:
                distance_min, meilleur = distances[i], (c, debut + i)
        if meilleur is None:
            return None
        c, i = meilleur
        x, y = float(c.x[i]), float(c.y[i])
        (x0, x1), (y0, y1) = c.vue.viewRange()
        groupe = (self._groupes or {}).get(c.fichier, SEUL)
        groupe = "" if groupe.startswith(SEUL) else f"  ({groupe})"
        titre, valeur = f"{c.fichier}{groupe}", f"{y:.6g}"
        if c.bande:
            nom = c.fichier.removeprefix(BANDE) or self._nom_groupe
            titre = f"Moyenne de {c.bande.nombre[i]} essais sur {c.bande.essais}"
            titre += f"  ({nom})" if nom else ""
            valeur += f" ± {c.bande.ecart[i]:.3g}"
        texte = pg.TextItem(
            f"{titre}\n{self._nommer(c.capteur)} = {valeur}\n{self._titre_x(nom_x)} = {x:.6g}",
            color=ENCRE, fill=pg.mkBrush(255, 255, 255, 235), border=pg.mkPen("#c8c8c8"),
            anchor=(1.05 if x > (x0 + x1) / 2 else -0.05, -0.1 if y > (y0 + y1) / 2 else 1.1),
        )  # fmt: skip
        texte.setFont(QFont("Segoe UI", 9))
        texte.setZValue(100)
        texte.setPos(x, y)
        repere = pg.ScatterPlotItem(
            [x], [y], size=10, brush=pg.mkBrush(ENCRE), pen=pg.mkPen(FOND, width=2)
        )
        repere.setZValue(99)
        for element in (repere, texte):
            c.vue.addItem(element, ignoreBounds=True)
        if cadre.vb.droite:
            cadre.vb.droite.placer(devant=c.vue is not cadre.vb)
        self._survol = (c.vue, repere, texte)
        return c

    def _effacer_survol(self) -> None:
        self._effacer_bulle()
        self._mettre_en_avant(None)

    def _effacer_bulle(self) -> None:
        if self._survol:
            vue, *elements = self._survol
            for element in elements:
                vue.removeItem(element)
            if isinstance(vue, VueDroite):
                vue.placer(devant=False)
            self._survol = None

    def leaveEvent(self, evenement) -> None:
        self._effacer_survol()
        super().leaveEvent(evenement)

    # ----------------------------------------------------------------- export

    def reprendre_couleurs(self, autre: "ZoneGraphes") -> None:
        """Mêmes couleurs par fichier que dans l'autre zone."""
        self._numeros_fichiers = autre._numeros_fichiers

    def liberer(self) -> None:
        """Ferme une zone qui n'a servi qu'à un export."""
        self.legende.remplir([])
        self._cadres, self._courbes = {}, {}
        self._proxy.disconnect()
        self.close()
        self.deleteLater()

    @property
    def nb_cadres(self) -> int:
        return len(self._cadres)

    def graphe_sous_souris(self) -> str | None:
        position = self.mapFromGlobal(QCursor.pos())
        if self.isVisible() and self.rect().contains(position):
            for cle, cadre in self._cadres.items():
                if cadre.sceneBoundingRect().contains(self.mapToScene(position)):
                    return cle[0]
        return None

    def _colonnes_legende(self, noms: list[str], largeur: int, hauteur: int) -> tuple[list, bool]:
        """Colonnes de légende d'une image, et vrai s'il faut les mettre sous les graphes.

        À droite, avec le moins de colonnes possible ; dessous si elles y prendraient trop de place.
        """
        entrees = [e for e in self._entrees(noms) if e.visible]
        if not entrees:
            return [], False
        lignes = max(1, int((hauteur - 2 * MARGE) // LIGNE_MIN))
        nb = -(-len(entrees) // lignes)
        dessous = nb * largeur_colonne(entrees) > PART_LEGENDE * largeur
        if dessous:
            nb = max(1, min(len(entrees), largeur // largeur_colonne(entrees)))
        lignes = -(-len(entrees) // nb)
        return [entrees[i : i + lignes] for i in range(0, len(entrees), lignes)], dessous

    def largeur_legende(self, largeur: int, hauteur: int) -> int:
        """Place à garder à droite pour la légende dans une image de cette taille."""
        colonnes, dessous = self._colonnes_legende(list(self._noms()), largeur, hauteur)
        return 0 if dessous else sum(map(largeur_colonne, colonnes))

    def _noms(self) -> dict[str, None]:
        return dict.fromkeys(cle[0] for cle in self._cadres)

    def image(self, nom: str | None = None) -> QImage:
        """Image des graphes affichés, ou d'un seul si son nom est donné, et de leur légende."""
        self._effacer_survol()
        zone = QRectF(self.rect())
        if nom is not None:
            zone = QRectF()
            for cle, cadre in self._cadres.items():
                if cle[0] == nom:
                    zone = zone.united(cadre.sceneBoundingRect())
        source = zone.toAlignedRect().intersected(self.rect())
        noms = list(self._noms()) if nom is None else [nom]
        l, h = source.width(), source.height()
        legende, dessous = self._colonnes_legende(noms, l, h)
        largeurs = [largeur_colonne(c) for c in legende]
        if dessous:
            h_legende = max(map(len, legende)) * LIGNE_MIN + 2 * MARGE
            x, y, taille = 0, h, QSize(max(l, sum(largeurs)), h + h_legende)
        else:
            x, y, h_legende, taille = l, 0, h, QSize(l + sum(largeurs), h)
        image = QImage(taille * ECHELLE_IMAGE, QImage.Format.Format_RGB32)
        image.setDevicePixelRatio(ECHELLE_IMAGE)
        image.fill(FOND)
        peintre = QPainter(image)
        courbes = [c for cs in self._courbes.values() for c in cs]
        for c in courbes:
            self._ajuster_trait(c, ECHELLE_IMAGE)
        self.render(peintre, QRectF(0, 0, l, h), source)
        h_ligne = hauteur_ligne(max(map(len, legende), default=0), h_legende)
        for colonne, largeur in zip(legende, largeurs, strict=True):
            dessiner(peintre, colonne, QRectF(x, y, largeur, h_legende), h_ligne)
            x += largeur
        peintre.end()
        for c in courbes:
            self._ajuster_trait(c, self._finesse)
        # Taille annoncée aux autres logiciels : celle de l'écran, à 96 points par pouce.
        image.setDevicePixelRatio(1)
        points_par_metre = round(96 * ECHELLE_IMAGE / 0.0254)
        image.setDotsPerMeterX(points_par_metre)
        image.setDotsPerMeterY(points_par_metre)
        return image

    def exporter_png(self, chemin: str) -> None:
        if not self.image().save(chemin, "PNG"):
            raise OSError(f"impossible d'écrire {chemin}")
