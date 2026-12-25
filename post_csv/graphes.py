"""Zone de tracé : un ou plusieurs graphes interactifs."""

import html
from dataclasses import dataclass

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QCursor, QFont, QImage, QPainter
from pyqtgraph.graphicsItems.LegendItem import ItemSample

from .configurations import PAR_CAPTEUR, PAR_FICHIER, Graphe
from .donnees import TEMPS
from .style import COULEUR_AUTRES, ENCRE, ENCRE_CLAIRE, FOND, ROUGE, TRAITS, Attribution, couleur

pg.setConfigOptions(background=FOND, foreground=ENCRE_CLAIRE, antialias=True)

RAYON_SURVOL = 25  # pixels
HAUTEUR_MIN = 190  # pixels par cadre
HAUTEUR_CONFORT = 300  # en dessous, un écran assez large passe sur plusieurs colonnes
LARGEUR_COLONNE = 800
ETIREMENT_MAX = 5  # largeur / hauteur d'un cadre
ECHELLE_IMAGE = 2  # images deux fois plus fines que l'écran, nettes dans un document
LIGNES_LEGENDE = 18  # au-delà, la légende passe sur plusieurs colonnes
SEUIL_ESTOMPER = 6  # courbes par cadre : au-delà, le survol estompe les autres
SEUIL_TRAIT_FIN = 20_000  # points par cadre : au-delà, un trait de 1 px est 30 fois plus rapide à dessiner


class NuagePoints(pg.PlotCurveItem):
    """Points dessinés d'un bloc : le nuage standard de pyqtgraph rame sur les gros fichiers."""

    TAILLE = 5  # pixels

    def __init__(self, x: np.ndarray, y: np.ndarray, couleur: str):
        valides = np.isfinite(x) & np.isfinite(y)
        x, y = x[valides], y[valides]
        super().__init__(x, y, pen=pg.mkPen(couleur, width=self.TAILLE))
        self._xy = x, y

    def grossir(self, facteur: float) -> None:
        self._taille = self.TAILLE * facteur
        self._stylo = pg.mkPen(self.opts["pen"].color(), width=self._taille)
        self._stylo.setCapStyle(Qt.PenCapStyle.RoundCap)
        self.update()

    def paint(self, peintre, *_) -> None:
        peintre.setRenderHint(QPainter.RenderHint.Antialiasing)
        peintre.setPen(self._stylo)
        peintre.drawPoints(pg.functions.arrayToQPolygonF(*self._sans_doublons(peintre)))

    def _sans_doublons(self, peintre) -> tuple[np.ndarray, np.ndarray]:
        """Points visibles, un seul par case de 2 x 2 pixels : le rendu est le même."""
        x, y = self._xy
        t, cadre = peintre.worldTransform(), peintre.viewport()
        px, py = x * t.m11() + t.dx(), y * t.m22() + t.dy()
        n = self._taille
        visibles = (px > -n) & (px < cadre.width() + n) & (py > -n) & (py < cadre.height() + n)
        x, y = x[visibles], y[visibles]
        colonnes = (px[visibles] // 2).astype(np.int64)
        lignes = (py[visibles] // 2).astype(np.int64)
        _, indices = np.unique(colonnes * 1_000_000 + lignes, return_index=True)
        return x[indices], y[indices]


class LegendePoint(ItemSample):
    """Pastille dans la légende (un clic masque le nuage, comme pour une ligne)."""

    def paint(self, peintre, *_) -> None:
        if self.item.isVisible():
            peintre.setRenderHint(QPainter.RenderHint.Antialiasing)
            peintre.setPen(Qt.PenStyle.NoPen)
            peintre.setBrush(self.item.opts["pen"].color())
            peintre.drawEllipse(QPointF(10, 10), 4, 4)


class LegendeCommune:
    """Un clic dans la légende masque toutes les courbes de l'entrée, pas seulement la première."""

    elements: list = ()

    def mouseClickEvent(self, evenement) -> None:
        if evenement.button() == Qt.MouseButton.LeftButton:
            visible = not self.item.isVisible()
            for element in self.elements or [self.item]:
                element.setVisible(visible)
            evenement.accept()
            self.update()


class LegendeLignes(LegendeCommune, ItemSample):
    pass


class LegendePoints(LegendeCommune, LegendePoint):
    pass


@dataclass
class Courbe:
    fichier: str
    capteur: str
    x: np.ndarray
    y: np.ndarray
    x_croissant: bool
    element: pg.GraphicsObject | None = None  # objet affiché dans le graphe
    epaisseur: int = 2
    rouge: bool = False  # mise en avant demandée : devant les autres

    def grossir(self, facteur: float) -> None:
        """Les traits se mesurent en pixels réels : les adapter à la finesse de l'image."""
        if isinstance(self.element, NuagePoints):
            self.element.grossir(facteur)
        else:
            stylo = pg.mkPen(self.element.opts["pen"])
            stylo.setWidthF(self.epaisseur * facteur)
            self.element.setPen(stylo)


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


class ZoneGraphes(pg.GraphicsLayoutWidget):
    """Affiche une liste de graphes. Un graphe peut occuper plusieurs cadres empilés."""

    def __init__(self):
        super().__init__()
        # Un cadre est repéré par (nom du graphe, axe X, disposition, capteur ou fichier).
        self._cadres: dict[tuple, pg.PlotItem] = {}
        self._courbes: dict[tuple, list[Courbe]] = {}
        self._numeros_fichiers = Attribution()
        self._numeros_capteurs: dict[str, Attribution] = {}
        self._numeros_couples: dict[str, Attribution] = {}
        self._limites = None
        self._colonnes, self._tailles, self._finesse = 1, [], 1.0
        self._survol = None
        self._en_avant: str | None = None  # fichier survolé
        self._groupes: dict[str, str] | None = None
        self._rouges: frozenset[str] = frozenset()
        self._nom_rouge = ""
        self._titre_temps = TEMPS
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
        rouges: frozenset[str] = frozenset(),
        nom_rouge: str = "",
    ) -> list[str]:
        """Trace les graphes et renvoie les couples fichier / capteur sans données.

        `groupes` ({fichier: groupe}) donne une couleur par groupe au lieu d'une par fichier.
        `rouges` : fichiers mis en avant en rouge, sous le nom `nom_rouge` dans la légende.
        Le zoom est conservé d'un appel à l'autre, sauf si les limites temporelles changent.
        """
        zooms = self._lire_zooms() if limites == self._limites else {}
        self._limites, self._titre_temps, self._groupes = limites, titre_temps, groupes
        self._rouges, self._nom_rouge = rouges, nom_rouge
        self._numeros_groupes = {g: i for i, g in enumerate(dict.fromkeys((groupes or {}).values()))}
        self._numeros_fichiers.mettre_a_jour(fichiers)
        self._effacer_survol()
        self.clear()
        self._cadres, self._courbes = {}, {}
        manquants, a_placer = [], []
        for graphe in graphes:
            nom = graphe.nom
            couples = [(f, c) for c in graphe.y for f in fichiers]
            self._numeros_capteurs.setdefault(nom, Attribution()).mettre_a_jour(graphe.y)
            self._numeros_couples.setdefault(nom, Attribution()).mettre_a_jour(couples)
            cadres, absents = self._grouper(graphe, fichiers, donnees)
            manquants += absents
            if cadres:
                a_placer.append((graphe, cadres))
        self._placer(a_placer, len(fichiers))
        self._lier_axes()
        self._restaurer_zooms(zooms)
        return list(dict.fromkeys(manquants))

    def _placer(self, a_placer: list[tuple], nb_fichiers: int) -> None:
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
            self._ajouter_graphe(graphe, groupes, nb_fichiers, places)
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
        return groupes, manquants

    def _ajouter_graphe(
        self, graphe: Graphe, groupes: dict[str, list[Courbe]], nb: int, places: list[tuple]
    ) -> None:
        for rang, (sous_cle, courbes) in enumerate(groupes.items()):
            conteneur, rangee, colonne = places[rang]
            cadre = conteneur.addPlot(row=rangee, col=colonne)
            cle = (graphe.nom, graphe.x, graphe.disposition, sous_cle)
            self._cadres[cle], self._courbes[cle] = cadre, courbes

            capteurs = list(dict.fromkeys(c.capteur for c in courbes))
            self._habiller(cadre, self._titre_x(graphe.x), capteurs[0] if len(capteurs) == 1 else "")
            par_fichier = graphe.disposition == PAR_FICHIER
            titres = [graphe.nom] if rang == 0 and graphe.nom else []
            titres += [sous_cle] if par_fichier else []
            if titres:
                encre = ROUGE if par_fichier and courbes[0].rouge else ENCRE
                cadre.setTitle(html.escape(" · ".join(titres)), color=encre, size="10pt")

            legende = cadre.addLegend(
                offset=(-10, 10),
                brush=(255, 255, 255, 140),
                labelTextColor=ENCRE,
                colCount=(len({self._nom(c, graphe) for c in courbes}) - 1) // LIGNES_LEGENDE + 1,
            )
            entrees: dict[str, list[Courbe]] = {}
            fin = sum(len(c.x) for c in courbes) > SEUIL_TRAIT_FIN
            rouges = [c for c in courbes if c.rouge and not par_fichier]
            rouge_fin = sum(len(c.x) for c in rouges) > SEUIL_TRAIT_FIN
            for c in sorted(courbes, key=lambda c: not c.rouge):  # le rouge en tête de légende
                c.epaisseur = 1 if fin else 2
                if c.rouge and rouges and not rouge_fin:
                    c.epaisseur = 3
                self._ajouter_courbe(cadre, c, graphe, nb)
                self._ajuster_trait(c, self._finesse)
                entrees.setdefault(self._nom(c, graphe), []).append(c)
            for nom, communes in entrees.items():
                elements = [c.element for c in communes]
                symbole = (LegendePoints if graphe.points else LegendeLignes)(elements[0])
                symbole.elements = elements
                legende.addItem(symbole, html.escape(nom))
            # Une seule courbe : son nom reste affiché, sauf si le titre et l'axe suffisent.
            legende.setVisible(len(courbes) > 1 or not par_fichier)

    def _titre_x(self, x: str) -> str:
        return self._titre_temps if x == TEMPS else x

    def _habiller(self, cadre: pg.PlotItem, titre_x: str, titre_y: str) -> None:
        cadre.showGrid(x=True, y=True, alpha=0.15)
        cadre.setMenuEnabled(False)
        for cote, titre in (("bottom", titre_x), ("left", titre_y)):
            axe = cadre.getAxis(cote)
            axe.enableAutoSIPrefix(False)  # garder les unités du fichier
            axe.setTextPen(ENCRE_CLAIRE)
            # Place fixe d'un graphe à l'autre, sinon le titre peut chevaucher les graduations.
            axe.setStyle(autoReduceTextSpace=False)
            if titre:
                axe.setLabel(html.escape(titre), color=ENCRE)

    def _lier_axes(self) -> None:
        """Zoom commun pour les cadres de même axe X, et axes Y alignés."""
        premiers: dict[str, pg.PlotItem] = {}
        for (_, x, _, _), cadre in self._cadres.items():
            if x in premiers:
                cadre.setXLink(premiers[x])
            premiers.setdefault(x, cadre)
            if len(self._cadres) > 1:
                cadre.getAxis("left").setWidth(70)

    def _style(self, c: Courbe, graphe: Graphe, nb_fichiers: int) -> tuple[str, list | None]:
        """Couleur du fichier ou du groupe, et type de trait du capteur s'il y en a plusieurs."""
        nf = self._numeros_fichiers[c.fichier]
        nc = self._numeros_capteurs[graphe.nom][c.capteur]
        if graphe.disposition == PAR_FICHIER or (nb_fichiers == 1 and len(graphe.y) > 1):
            return couleur(nc), None  # un seul fichier dans le cadre : une couleur par capteur
        plusieurs = graphe.disposition != PAR_CAPTEUR and len(graphe.y) > 1
        trait = TRAITS[nc % len(TRAITS)] if plusieurs else None
        if c.rouge:
            return ROUGE, trait
        if self._groupes:
            groupe = self._groupes.get(c.fichier)
            return couleur(self._numeros_groupes[groupe]) if groupe else COULEUR_AUTRES, trait
        if plusieurs and (graphe.points or len(graphe.y) > len(TRAITS)):
            # Le trait ne suffit pas à distinguer les capteurs : une couleur par courbe.
            return couleur(self._numeros_couples[graphe.nom][c.fichier, c.capteur]), trait
        return couleur(nf), trait

    def _nom(self, c: Courbe, graphe: Graphe) -> str:
        fichier = c.fichier.rsplit(".", 1)[0]
        if self._groupes:
            fichier = self._groupes.get(c.fichier, "Autres fichiers")
        if c.rouge:
            fichier = self._nom_rouge
        if graphe.disposition == PAR_FICHIER:
            return c.capteur
        if graphe.disposition == PAR_CAPTEUR or len(graphe.y) == 1:
            return fichier  # le capteur est déjà le titre de l'axe Y
        return f"{fichier} · {c.capteur}"

    def _ajuster_trait(self, c: Courbe, finesse: float, devant: bool = False) -> None:
        """Même épaisseur apparente à l'écran, agrandi ou non par Windows, et dans une image."""
        points = isinstance(c.element, NuagePoints)
        if devant:
            c.grossir(finesse * (1.5 if points else max(3, c.epaisseur + 1) / c.epaisseur))
            return
        rapide = c.epaisseur == 1 and not points
        c.grossir(1 if rapide else finesse)

    @staticmethod
    def _plan(c: Courbe) -> int:
        """Ordre d'affichage : le rouge devant, sous la courbe survolée."""
        return 5 if c.rouge else 0

    def _ajouter_courbe(self, cadre: pg.PlotItem, c: Courbe, graphe: Graphe, nb: int) -> None:
        teinte, trait = self._style(c, graphe, nb)
        if graphe.points:
            c.element = NuagePoints(c.x, c.y, teinte)
            c.element.setZValue(self._plan(c))
            cadre.addItem(c.element)
            return
        stylo = pg.mkPen(teinte, width=c.epaisseur, dash=trait)
        c.element = cadre.plot(c.x, c.y, connect="finite", pen=stylo)
        c.element.setZValue(self._plan(c))
        if c.rouge and trait is None:
            c.element.curve.setSegmentedLineMode("on")  # trait épais bien plus rapide à dessiner
        if c.x_croissant:
            # Affichage fluide des gros fichiers, sans perdre les pics.
            c.element.setClipToView(True)
            c.element.setDownsampling(auto=True, method="peak")

    # ------------------------------------------------------------------- zoom

    def _lire_zooms(self) -> dict:
        """Zooms choisis à la main, à conserver quand la sélection change."""
        return {
            cle: (cadre.vb.viewRange(), cadre.vb.autoRangeEnabled())
            for cle, cadre in self._cadres.items()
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
        for courbes in self._courbes.values():
            estomper = fichier is not None and len(courbes) > SEUIL_ESTOMPER
            estomper = estomper and any(c.fichier == fichier for c in courbes)
            for c in courbes:
                devant = c.fichier == fichier
                c.element.setOpacity(0.2 if estomper and not devant and not c.rouge else 1)
                if devant or c.fichier == ancien:
                    c.element.setZValue(10 if devant else self._plan(c))
                    self._ajuster_trait(c, self._finesse, devant)

    def _montrer_plus_proche(self, cadre, nom_x: str, courbes: list[Courbe], position):
        """Affiche la bulle du point le plus proche et renvoie sa courbe, s'il y en a un."""
        souris = cadre.vb.mapSceneToView(position)
        dx, dy = cadre.vb.viewPixelSize()
        if not dx or not dy:
            return None
        meilleur, distance_min = None, RAYON_SURVOL**2
        for c in courbes:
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
        (x0, x1), (y0, y1) = cadre.vb.viewRange()
        groupe = f"  ({self._groupes[c.fichier]})" if c.fichier in (self._groupes or {}) else ""
        texte = pg.TextItem(
            f"{c.fichier}{groupe}\n{c.capteur} = {y:.6g}\n{self._titre_x(nom_x)} = {x:.6g}",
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
            cadre.vb.addItem(element, ignoreBounds=True)
        self._survol = (cadre, repere, texte)
        return c

    def _effacer_survol(self) -> None:
        self._effacer_bulle()
        self._mettre_en_avant(None)

    def _effacer_bulle(self) -> None:
        if self._survol:
            cadre, *elements = self._survol
            for element in elements:
                cadre.vb.removeItem(element)
            self._survol = None

    def leaveEvent(self, evenement) -> None:
        self._effacer_survol()
        super().leaveEvent(evenement)

    # ----------------------------------------------------------------- export

    def reprendre_couleurs(self, autre: "ZoneGraphes") -> None:
        """Mêmes couleurs par fichier que dans l'autre zone."""
        self._numeros_fichiers = autre._numeros_fichiers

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

    def image(self, nom: str | None = None) -> QImage:
        """Image des graphes affichés, ou d'un seul si son nom est donné."""
        self._effacer_survol()
        zone = QRectF(self.rect())
        if nom is not None:
            zone = QRectF()
            for cle, cadre in self._cadres.items():
                if cle[0] == nom:
                    zone = zone.united(cadre.sceneBoundingRect())
        source = zone.toAlignedRect().intersected(self.rect())
        image = QImage(source.size() * ECHELLE_IMAGE, QImage.Format.Format_RGB32)
        image.setDevicePixelRatio(ECHELLE_IMAGE)
        image.fill(FOND)
        peintre = QPainter(image)
        courbes = [c for cs in self._courbes.values() for c in cs]
        for c in courbes:
            self._ajuster_trait(c, ECHELLE_IMAGE)
        self.render(peintre, QRectF(0, 0, source.width(), source.height()), source)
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
