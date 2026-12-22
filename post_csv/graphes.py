"""Zone de tracé : un ou plusieurs graphes interactifs."""

import html
from dataclasses import dataclass

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QFont, QPainter
from pyqtgraph.graphicsItems.LegendItem import ItemSample

from .configurations import PAR_CAPTEUR, PAR_FICHIER, Configuration
from .donnees import TEMPS
from .style import COULEURS, ENCRE, ENCRE_CLAIRE, FOND, TRAITS, Attribution, style_unique

pg.setConfigOptions(background=FOND, foreground=ENCRE_CLAIRE, antialias=True)

RAYON_SURVOL = 25  # pixels
HAUTEUR_MIN = 190  # pixels par graphe
SEUIL_TRAIT_FIN = 20_000  # points : au-delà, un trait de 1 px est 30 fois plus rapide à dessiner


class NuagePoints(pg.PlotCurveItem):
    """Points dessinés d'un bloc : le nuage standard de pyqtgraph rame sur les gros fichiers."""

    TAILLE = 5  # pixels

    def __init__(self, x: np.ndarray, y: np.ndarray, couleur: str):
        valides = np.isfinite(x) & np.isfinite(y)
        x, y = x[valides], y[valides]
        super().__init__(x, y, pen=pg.mkPen(couleur, width=self.TAILLE))
        self._stylo = pg.mkPen(couleur, width=self.TAILLE)
        self._stylo.setCapStyle(Qt.PenCapStyle.RoundCap)
        self._xy = x, y

    def paint(self, peintre, *_) -> None:
        peintre.setRenderHint(QPainter.RenderHint.Antialiasing)
        peintre.setPen(self._stylo)
        peintre.drawPoints(pg.functions.arrayToQPolygonF(*self._sans_doublons(peintre)))

    def _sans_doublons(self, peintre) -> tuple[np.ndarray, np.ndarray]:
        """Points visibles, un seul par case de 2 x 2 pixels : le rendu est le même."""
        x, y = self._xy
        t, cadre = peintre.worldTransform(), peintre.viewport()
        px, py = x * t.m11() + t.dx(), y * t.m22() + t.dy()
        n = self.TAILLE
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


@dataclass
class Courbe:
    fichier: str
    capteur: str
    x: np.ndarray
    y: np.ndarray
    x_croissant: bool
    element: pg.GraphicsObject | None = None  # objet affiché dans le graphe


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
    def __init__(self):
        super().__init__()
        self._graphes: dict[str, pg.PlotItem] = {}
        self._courbes: dict[str, list[Courbe]] = {}
        self._contexte = None
        self._numeros_fichiers = Attribution()
        self._numeros_capteurs = Attribution()
        self._numeros_couples = Attribution()
        self._survol = None
        self._proxy = pg.SignalProxy(
            self.scene().sigMouseMoved, rateLimit=40, slot=lambda args: self._survoler(args[0])
        )

    # ------------------------------------------------------------------ tracé

    def tracer(self, config: Configuration, donnees: dict[str, dict[str, np.ndarray]]) -> list[str]:
        """Trace la configuration et renvoie les couples fichier / capteur impossibles."""
        courbes, manquants = [], []
        for capteur in config.y:
            for fichier in config.fichiers:
                colonnes = donnees[fichier]
                if capteur not in colonnes or config.x not in colonnes:
                    manquants.append(f"{fichier} / {capteur}")
                    continue
                x, y = preparer(colonnes[config.x], colonnes[capteur])
                if not np.isfinite(y).any():
                    manquants.append(f"{fichier} / {capteur}")
                    continue
                croissant = config.x == TEMPS and bool(np.all(np.diff(x) >= 0))
                courbes.append(Courbe(fichier, capteur, x, y, croissant))

        self._numeros_fichiers.mettre_a_jour(config.fichiers)
        self._numeros_capteurs.mettre_a_jour(config.y)
        self._numeros_couples.mettre_a_jour([(f, c) for c in config.y for f in config.fichiers])

        groupes: dict[str, list[Courbe]] = {}
        for c in courbes:
            cle = {PAR_CAPTEUR: c.capteur, PAR_FICHIER: c.fichier}.get(config.disposition, "")
            groupes.setdefault(cle, []).append(c)
        if config.disposition == PAR_FICHIER:
            groupes = {f: groupes[f] for f in config.fichiers if f in groupes}

        contexte = (config.disposition, config.x)
        zooms = self._lire_zooms() if contexte == self._contexte else {}
        self._contexte = contexte
        self._reconstruire(config, groupes)
        self._restaurer_zooms(zooms)
        return manquants

    def _reconstruire(self, config: Configuration, groupes: dict[str, list[Courbe]]) -> None:
        self._survol = None
        self.clear()
        self._graphes, self._courbes = {}, groupes
        self.setMinimumHeight(HAUTEUR_MIN * len(groupes))
        premier = None
        for ligne, (cle, courbes) in enumerate(groupes.items()):
            graphe = self.addPlot(row=ligne, col=0)
            self._graphes[cle] = graphe
            capteurs = list(dict.fromkeys(c.capteur for c in courbes))
            titre_y = capteurs[0] if len(capteurs) == 1 else ""
            self._habiller(graphe, config.x, titre_y)
            if config.disposition == PAR_FICHIER:
                graphe.setTitle(html.escape(cle), color=ENCRE, size="10pt")

            legende = graphe.addLegend(
                offset=(-10, 10), brush=(255, 255, 255, 215), labelTextColor=ENCRE
            )
            for c in courbes:
                self._ajouter_courbe(graphe, c, config)
            # Un seul élément : son nom reste affiché, sauf si le titre le donne déjà.
            legende.setVisible(len(courbes) > 1 or config.disposition != PAR_FICHIER)

            if premier is None:
                premier = graphe
            else:
                graphe.setXLink(premier)
        self._aligner_axes()

    def _habiller(self, graphe: pg.PlotItem, titre_x: str, titre_y: str) -> None:
        graphe.showGrid(x=True, y=True, alpha=0.15)
        graphe.setMenuEnabled(False)
        for cote, titre in (("bottom", titre_x), ("left", titre_y)):
            axe = graphe.getAxis(cote)
            axe.enableAutoSIPrefix(False)  # garder les unités du fichier
            axe.setTextPen(ENCRE_CLAIRE)
            if titre:
                axe.setLabel(html.escape(titre), color=ENCRE)

    def _aligner_axes(self) -> None:
        """Même largeur d'axe Y partout, pour que les graphes empilés soient alignés."""
        if len(self._graphes) > 1:
            for graphe in self._graphes.values():
                graphe.getAxis("left").setWidth(70)

    def _style(self, c: Courbe, config: Configuration):
        nf, nc = self._numeros_fichiers[c.fichier], self._numeros_capteurs[c.capteur]
        if config.disposition == PAR_CAPTEUR:
            return style_unique(nf)
        if config.disposition == PAR_FICHIER or len(config.fichiers) == 1:
            return style_unique(nc)
        if len(config.y) == 1:
            return style_unique(nf)
        if nf < len(COULEURS) and nc < len(TRAITS):
            return COULEURS[nf], TRAITS[nc]  # couleur = fichier, trait = capteur
        return style_unique(self._numeros_couples[c.fichier, c.capteur])

    def _nom(self, c: Courbe, config: Configuration) -> str:
        fichier = c.fichier.rsplit(".", 1)[0]
        if config.disposition == PAR_FICHIER:
            return c.capteur
        if config.disposition == PAR_CAPTEUR or len(config.y) == 1:
            return fichier  # le capteur est déjà le titre de l'axe Y
        return f"{fichier} · {c.capteur}"

    def _ajouter_courbe(self, graphe: pg.PlotItem, c: Courbe, config: Configuration) -> None:
        couleur, trait = self._style(c, config)
        nom = html.escape(self._nom(c, config))
        if config.points:
            c.element = NuagePoints(c.x, c.y, couleur)
            graphe.addItem(c.element)
            graphe.legend.addItem(LegendePoint(c.element), nom)
            return
        epaisseur = 1 if len(c.x) > SEUIL_TRAIT_FIN else 2
        stylo = pg.mkPen(couleur, width=epaisseur, style=trait)
        c.element = graphe.plot(c.x, c.y, name=nom, connect="finite", pen=stylo)
        if c.x_croissant:
            # Affichage fluide des gros fichiers, sans perdre les pics.
            c.element.setClipToView(True)
            c.element.setDownsampling(auto=True, method="peak")

    # ------------------------------------------------------------------- zoom

    def _lire_zooms(self) -> dict:
        """Zooms choisis à la main, à conserver quand la sélection change."""
        return {
            cle: (g.vb.viewRange(), g.vb.autoRangeEnabled()) for cle, g in self._graphes.items()
        }

    def _restaurer_zooms(self, zooms: dict) -> None:
        # L'axe X est commun à tous les graphes : n'importe quel ancien zoom convient.
        for (plage_x, _), (auto_x, _) in list(zooms.values())[:1]:
            if not auto_x and self._graphes:
                next(iter(self._graphes.values())).setXRange(*plage_x, padding=0)
        for cle, ((_, plage_y), (_, auto_y)) in zooms.items():
            if not auto_y and cle in self._graphes:
                self._graphes[cle].setYRange(*plage_y, padding=0)

    def vue_complete(self) -> None:
        for graphe in self._graphes.values():
            graphe.enableAutoRange()

    # ----------------------------------------------------------------- survol

    def _survoler(self, position: QPointF) -> None:
        """Affiche les valeurs du point le plus proche de la souris."""
        self._effacer_survol()
        for cle, graphe in self._graphes.items():
            if graphe.vb.sceneBoundingRect().contains(position):
                candidates = [c for c in self._courbes[cle] if c.element.isVisible()]
                self._montrer_plus_proche(graphe, candidates, position)
                return

    def _montrer_plus_proche(self, graphe, courbes: list[Courbe], position: QPointF) -> None:
        souris = graphe.vb.mapSceneToView(position)
        dx, dy = graphe.vb.viewPixelSize()
        if not dx or not dy:
            return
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
            return
        c, i = meilleur
        x, y = float(c.x[i]), float(c.y[i])
        (x0, x1), (y0, y1) = graphe.vb.viewRange()
        texte = pg.TextItem(
            f"{c.fichier}\n{c.capteur} = {y:.6g}\n{self._contexte[1]} = {x:.6g}",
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
            graphe.vb.addItem(element, ignoreBounds=True)
        self._survol = (graphe, repere, texte)

    def _effacer_survol(self) -> None:
        if self._survol:
            graphe, *elements = self._survol
            for element in elements:
                graphe.vb.removeItem(element)
            self._survol = None

    def leaveEvent(self, evenement) -> None:
        self._effacer_survol()
        super().leaveEvent(evenement)

    # ----------------------------------------------------------------- export

    def exporter_png(self, chemin: str) -> None:
        self._effacer_survol()
        image = self.grab()
        if not image.save(chemin, "PNG"):
            raise OSError(f"impossible d'écrire {chemin}")
