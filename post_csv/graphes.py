"""Zone de tracé : un ou plusieurs graphes interactifs."""

import html
from collections.abc import Callable, Iterable

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QPointF, QRectF, QSize
from PySide6.QtGui import QCursor, QFont, QImage, QPainter

from .calculs import bande
from .configurations import PAR_CAPTEUR, PAR_FICHIER, Graphe
from .couleurs import ENCRE, ROUGE, Attribution
from .courbes import Courbe, NuagePoints, Trait, ZoneBande, preparer
from .donnees import TEMPS
from .habillage import AUTRES, BANDE, BANDE_SEULE, CAPTEUR, SEUL, Habillage
from .legende import LIGNE_MIN, MARGE, Legende, dessiner, hauteur_ligne, largeur_colonne
from .theme import en_clair, est_sombre, neutre, visible
from .vues import Vue, VueDroite

pg.setConfigOptions(antialias=True)

RAYON_SURVOL = 25  # pixels
HAUTEUR_MIN = 190  # pixels par cadre
HAUTEUR_CONFORT = 300  # en dessous, un écran assez large passe sur plusieurs colonnes
LARGEUR_COLONNE = 800
ETIREMENT_MAX = 5  # largeur / hauteur d'un cadre
PART_LEGENDE = 0.4  # largeur maximale de la légende d'une image, par rapport aux graphes
ECHELLE_IMAGE = 2  # images deux fois plus fines que l'écran, nettes dans un document
OPACITE_ESSAIS = 0.35
SEUIL_ESTOMPER = 6  # courbes par cadre : au-delà, le survol estompe les autres
SEUIL_TRAIT_FIN = 20_000  # points par cadre : au-delà, un trait de 1 px est 30 fois plus rapide à dessiner


def bande_possible(graphe: Graphe) -> bool:
    """Une moyenne à chaque instant n'a de sens que pour des essais superposés selon le temps."""
    return graphe.x == TEMPS and graphe.disposition != PAR_FICHIER


class ZoneGraphes(Habillage, pg.GraphicsLayoutWidget):
    """Affiche une liste de graphes. Un graphe peut occuper plusieurs cadres empilés."""

    def __init__(self):
        super().__init__()
        # Un cadre est repéré par (nom du graphe, axe X, disposition, capteur ou fichier).
        self._cadres: dict[tuple, pg.PlotItem] = {}
        self._teintes: list[Callable[[], None]] = []  # à refaire quand le thème change
        self.setBackground(neutre("fond"))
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

    # ---------------------------------------------------------------------- tracé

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
        self._cadres, self._courbes, self._teintes = {}, {}, []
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

    def _teinter(self, action: Callable[[], None]) -> None:
        """Donne une couleur, maintenant et à chaque changement de thème."""
        action()
        self._teintes.append(action)

    def recolorer(self) -> None:
        """Reprend les couleurs du thème, sans rien retracer : le zoom ne bouge pas."""
        self._effacer_survol()
        self.setBackground(neutre("fond"))
        for action in self._teintes:
            action()
        self.legende.update()

    def _oublier_souris(self) -> None:
        """pyqtgraph garde les objets survolés ou déplacés, que le nouveau tracé va supprimer."""
        scene = self.scene()
        scene.dragItem = scene.lastHoverEvent = None
        scene.hoverItems.clear()

    # ---------------------------------------------------------------- disposition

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

    # -------------------------------------------------------------------- courbes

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
                self._teinter(
                    lambda cadre=cadre, texte=html.escape(" · ".join(titres)), encre=encre: (
                        cadre.setTitle(texte, color=visible(encre), size="10pt")
                    )
                )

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
                self._teintes.append(c.recolorer)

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
            # Place fixe d'un graphe à l'autre, sinon le titre peut chevaucher les graduations.
            axe.setStyle(autoReduceTextSpace=False)
            encre, chiffres = ENCRE, None  # chiffres : couleur des graduations si elle a un sens
            if droite and len(seuls.get(cote, ())) == 1 and self._sens_couleur(graphe) == CAPTEUR:
                # La couleur désigne le capteur : l'axe prend celle de sa courbe.
                sienne = next(c for c in courbes if c.capteur == seuls[cote][0])
                encre = self._aspect(sienne, graphe).couleur
                chiffres = encre
            self._teinter(
                lambda axe=axe, titre=html.escape(titre), encre=encre, chiffres=chiffres: (
                    self._teinter_axe(axe, titre, encre, chiffres)
                )
            )

    @staticmethod
    def _teinter_axe(axe: pg.AxisItem, titre: str, encre: str, chiffres: str | None) -> None:
        axe.setPen(neutre("encre_claire"))
        axe.setTextPen(visible(chiffres) if chiffres else neutre("encre_claire"))
        if titre:
            axe.setLabel(titre, color=visible(encre).name())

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
        c.couleur = a.couleur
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
        stylo = pg.mkPen(visible(a.couleur), width=c.epaisseur, dash=trait)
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

    # ----------------------------------------------------------------------- zoom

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

    # --------------------------------------------------------------------- survol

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
        fond = neutre("fond")
        fond.setAlpha(235)
        texte = pg.TextItem(
            f"{titre}\n{self._nommer(c.capteur)} = {valeur}\n{self._titre_x(nom_x)} = {x:.6g}",
            color=neutre("encre"), fill=fond, border=pg.mkPen(neutre("bord_bulle")),
            anchor=(1.05 if x > (x0 + x1) / 2 else -0.05, -0.1 if y > (y0 + y1) / 2 else 1.1),
        )  # fmt: skip
        texte.setFont(QFont("Segoe UI", 9))
        texte.setZValue(100)
        texte.setPos(x, y)
        repere = pg.ScatterPlotItem(
            [x], [y], size=10, brush=neutre("encre"), pen=pg.mkPen(neutre("fond"), width=2)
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

    # --------------------------------------------------------------------- export

    def reprendre_couleurs(self, autre: "ZoneGraphes") -> None:
        """Mêmes couleurs par fichier que dans l'autre zone."""
        self._numeros_fichiers = autre._numeros_fichiers

    def liberer(self) -> None:
        """Ferme une zone qui n'a servi qu'à un export."""
        self.legende.remplir([])
        self._cadres, self._courbes, self._teintes = {}, {}, []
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
        """Image des graphes affichés, ou d'un seul si son nom est donné, et de leur légende.

        Toujours sur fond blanc, même en mode sombre.
        """
        self._effacer_survol()
        if not est_sombre():
            return self._dessiner_image(nom)
        try:
            with en_clair():
                self.recolorer()
                return self._dessiner_image(nom)
        finally:
            self.recolorer()

    def _dessiner_image(self, nom: str | None) -> QImage:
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
        image.fill(neutre("fond"))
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
