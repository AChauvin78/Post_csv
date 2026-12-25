"""Onglet « Histogramme » : valeurs clés des capteurs, en barres."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from math import ceil, floor, isfinite, log10

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFontMetricsF, QImage, QPainter, QPen
from PySide6.QtWidgets import QToolTip, QWidget

from .calculs import VALEURS, Cles
from .configurations import PAR_GROUPE, Histogramme
from .couleurs import ENCRE, ROUGE
from .legende import police
from .theme import en_clair, neutre, visible

NOM_MAX = 260  # largeur au-delà de laquelle le milieu d'un nom est coupé
PANNEAU_MIN = 250  # largeur d'un capteur
LIGNE_MIN, LIGNE_MAX = 17, 44
NOM = 24  # hauteur du nom de l'histogramme
TITRE, AXE, ESPACE = 26, 22, 14  # hauteurs au-dessus et au-dessous des barres d'un capteur
MARGE = 10
ECHELLE_IMAGE = 2
HAUTEUR_IMAGE_MAX = 32_000  # limite des images de Qt


@dataclass(eq=False)
class Ligne:
    """Une barre par capteur : un essai ou un groupe d'essais. Ou un titre de section."""

    nom: str
    couleur: str = ENCRE
    titre: bool = False
    groupe: str = ""  # section de l'essai, quand on compare des groupes
    cles: dict[str, Cles] = field(default_factory=dict)
    absents: dict[str, str] = field(default_factory=dict)  # {capteur: raison}
    # Dans un groupe : valeurs de chaque essai, avec vrai s'il est mis en rouge.
    essais: dict[str, list[tuple[Cles, bool]]] = field(default_factory=dict)


def nombre(valeur: float) -> str:
    return f"{valeur:.5g}" if isfinite(valeur) else ""


def graduations(debut: float, fin: float, nb: int) -> list[float]:
    """Valeurs rondes entre les deux bornes, au plus nb + 1 environ."""
    pas = (fin - debut) / max(nb, 1)
    base = 10.0 ** floor(log10(pas))
    pas = next(m * base for m in (1, 2, 2.5, 5, 10) if m * base >= pas * 0.999)
    return [round(i * pas, 12) + 0.0 for i in range(ceil(debut / pas - 1e-9), floor(fin / pas + 1e-9) + 1)]


class ZoneBarres(QWidget):
    """Une ligne par essai ou par groupe, une colonne par capteur avec sa propre échelle."""

    def __init__(self):
        super().__init__()
        self.lignes: list[Ligne] = []
        self.capteurs: list[str] = []
        self.valeur, self.barres_ecart, self.depuis_zero = "moyenne", True, True
        self.par_groupe = False
        self.titre = self.note = ""
        self._survolee: Ligne | None = None
        self.setMouseTracking(True)

    def remplir(self, lignes: list[Ligne], histogramme: Histogramme, note: str) -> None:
        self.lignes, self.note, self._survolee = lignes, note, None
        self.capteurs, self.valeur = list(histogramme.y), histogramme.valeur
        self.par_groupe, self.depuis_zero = histogramme.barre == PAR_GROUPE, histogramme.zero
        self.barres_ecart = histogramme.ecart and self.valeur == "moyenne"
        # Le nom du seul capteur est déjà au-dessus de ses barres.
        self.titre = "" if self.capteurs == [histogramme.nom] else histogramme.nom
        self.update()

    @property
    def vide(self) -> bool:
        return not any(c in ligne.cles for ligne in self.lignes for c in self.capteurs)

    @property
    def _haut(self) -> int:
        return MARGE + (NOM if self.titre else 0)

    # ----------------------------------------------------------- disposition

    def _largeur_noms(self) -> float:
        largeurs = [
            QFontMetricsF(police(e.titre)).horizontalAdvance(e.nom) for e in self.lignes
        ]
        return min(NOM_MAX, max(largeurs, default=0)) + 10

    def _disposer(self, largeur: float, hauteur: float) -> tuple[int, float, float]:
        """Nombre de capteurs par rangée, hauteur d'une ligne et hauteur de la note."""
        nb = len(self.capteurs)
        place = largeur - 2 * MARGE - self._largeur_noms()
        par_rangee = max(1, min(nb, int(place // PANNEAU_MIN)))
        rangees = ceil(nb / par_rangee) if nb else 0
        par_rangee = ceil(nb / rangees) if rangees else 1  # des rangées équilibrées
        note = QFontMetricsF(police()).boundingRect(
            QRectF(0, 0, largeur - 2 * MARGE, 1000), Qt.TextFlag.TextWordWrap, self.note
        ).height() + MARGE
        libre = hauteur - self._haut - MARGE - note - rangees * (TITRE + AXE + ESPACE)
        h = libre / max(1, rangees * len(self.lignes))
        return par_rangee, min(LIGNE_MAX, max(LIGNE_MIN, h)), note

    def _hauteur(self, par_rangee: int, h: float, note: float) -> int:
        rangees = ceil(len(self.capteurs) / par_rangee)
        return ceil(rangees * (TITRE + len(self.lignes) * h + AXE + ESPACE) + note + self._haut + MARGE)

    def ajuster(self, largeur: int) -> None:
        """Hauteur nécessaire pour cette largeur, dans la zone de défilement."""
        par_rangee, _, note = self._disposer(largeur, 0)
        self.setMinimumHeight(self._hauteur(par_rangee, LIGNE_MIN, note))

    @property
    def poids(self) -> int:
        """Part de la hauteur à donner à cet histogramme quand il y en a plusieurs."""
        return max(1, len(self.lignes) * ceil(len(self.capteurs) / 3))

    # ----------------------------------------------------------------- dessin

    def _etendue(self, capteur: str) -> tuple[float, float]:
        """Valeurs extrêmes à montrer pour ce capteur, barres d'écart-type et points compris."""
        valeurs = []
        for ligne in self.lignes:
            if cles := ligne.cles.get(capteur):
                v, marge = getattr(cles, self.valeur), self._marge(cles)
                valeurs += [v - marge, v + marge]
                valeurs += [getattr(c, self.valeur) for c, _ in ligne.essais.get(capteur, [])]
        valeurs = [v for v in valeurs if isfinite(v)]
        if not valeurs:
            return 0.0, 1.0
        a, b = min(valeurs), max(valeurs)
        if self.depuis_zero:
            a, b = min(a, 0.0), max(b, 0.0)
        if b - a <= 1e-9 * max(abs(a), abs(b)):
            a, b = a - (abs(a) * 0.05 or 1.0), b + (abs(b) * 0.05 or 1.0)
            return (0.0, b) if self.depuis_zero and a < 0 < b else (a, b)
        return a if self.depuis_zero else a - (b - a) * 0.15, b

    def _marge(self, cles: Cles) -> float:
        """Demi-longueur de la barre d'écart-type."""
        if not self.barres_ecart:
            return 0.0
        ecart = cles.dispersion if self.par_groupe else cles.ecart
        return ecart if isfinite(ecart) else 0.0

    def dessiner(self, peintre: QPainter, largeur: float, hauteur: float, survol=None) -> None:
        peintre.setRenderHint(QPainter.RenderHint.Antialiasing)
        par_rangee, h, note = self._disposer(largeur, hauteur)
        noms = self._largeur_noms()
        l_panneau = (largeur - 2 * MARGE - noms) / par_rangee
        bloc = TITRE + len(self.lignes) * h + AXE + ESPACE
        if self.titre:
            place = QRectF(MARGE, MARGE - 4, largeur - 2 * MARGE, NOM)
            self._ecrire(peintre, place, self.titre, neutre("encre"), Qt.AlignmentFlag.AlignHCenter, True)
        for debut in range(0, len(self.capteurs), par_rangee):
            y0 = self._haut + debut // par_rangee * bloc + TITRE
            for i, ligne in enumerate(self.lignes):
                y = y0 + i * h
                if ligne is survol:
                    peintre.fillRect(QRectF(MARGE - 4, y, largeur - 2 * MARGE + 8, h), neutre("survol_barre"))
                colore = ligne.titre or ligne.couleur == ROUGE
                self._ecrire(
                    peintre, QRectF(MARGE, y, noms - 10, h), ligne.nom,
                    visible(ligne.couleur) if colore else neutre("encre"),
                    Qt.AlignmentFlag.AlignLeft if ligne.titre else Qt.AlignmentFlag.AlignRight,
                    gras=ligne.titre,
                )  # fmt: skip
            for j, capteur in enumerate(self.capteurs[debut : debut + par_rangee]):
                x = MARGE + noms + j * l_panneau
                cadre = QRectF(x, y0, l_panneau - 12, len(self.lignes) * h)
                self._dessiner_capteur(peintre, capteur, cadre, h)
        peintre.setFont(police())
        peintre.setPen(neutre("encre_claire"))
        bas = self._haut + ceil(len(self.capteurs) / par_rangee) * bloc
        peintre.drawText(
            QRectF(MARGE, bas, largeur - 2 * MARGE, note), Qt.TextFlag.TextWordWrap, self.note
        )

    @staticmethod
    def _ecrire(peintre, cadre: QRectF, texte: str, couleur: QColor, cote, gras: bool = False) -> None:
        peintre.setFont(police(gras))
        peintre.setPen(couleur)
        texte = QFontMetricsF(peintre.font()).elidedText(
            texte, Qt.TextElideMode.ElideMiddle, cadre.width()
        )
        peintre.drawText(cadre, Qt.AlignmentFlag.AlignVCenter | cote, texte)

    def _dessiner_capteur(self, peintre: QPainter, capteur: str, cadre: QRectF, h: float) -> None:
        titre = QRectF(cadre.x(), cadre.y() - TITRE, cadre.width(), TITRE - 4)
        self._ecrire(peintre, titre, capteur, neutre("encre"), Qt.AlignmentFlag.AlignLeft, gras=True)
        a, b = self._etendue(capteur)
        # Place des nombres écrits au bout des barres.
        metrique = QFontMetricsF(police())
        textes = [
            nombre(getattr(e.cles[capteur], self.valeur)) for e in self.lignes if capteur in e.cles
        ]
        reserve = max(map(metrique.horizontalAdvance, textes), default=0) + 10
        gauche = cadre.x() + (reserve if a < 0 and self.depuis_zero else 0)
        echelle = (cadre.right() - reserve - gauche) / (b - a)

        def abscisse(v: float) -> float:
            return gauche + (v - a) * echelle

        for v in graduations(a, b, int((b - a) * echelle // 65)):
            x = abscisse(v)
            peintre.setPen(QPen(neutre("zero" if v == 0 else "grille"), 1))
            peintre.drawLine(QPointF(x, cadre.top()), QPointF(x, cadre.bottom() + 3))
            place = QRectF(x - 40, cadre.bottom() + 3, 80, AXE - 5)
            self._ecrire(peintre, place, f"{v:.6g}", neutre("encre_claire"), Qt.AlignmentFlag.AlignHCenter)

        base = abscisse(0.0 if self.depuis_zero else a)
        for i, ligne in enumerate(self.lignes):
            if ligne.titre:
                continue
            bande = QRectF(cadre.x(), cadre.y() + i * h, cadre.width(), h)
            cles = ligne.cles.get(capteur)
            valeur = getattr(cles, self.valeur) if cles else float("nan")
            if not isfinite(valeur):
                raison = ligne.absents.get(capteur, "non défini")
                place = bande.adjusted(max(base - cadre.x(), 0) + 5, 0, 0, 0)
                self._ecrire(peintre, place, raison, neutre("encre_inactive"), Qt.AlignmentFlag.AlignLeft)
                continue
            bout, milieu = abscisse(valeur), bande.center().y()
            epaisseur = min(h * 0.72, 26)
            peintre.fillRect(
                QRectF(min(base, bout), milieu - epaisseur / 2, abs(bout - base), epaisseur),
                visible(ligne.couleur),
            )
            extremes = [bout]
            # Groupe : l'écart-type au-dessus, la valeur de chaque essai en dessous.
            decalage = epaisseur / 4 if capteur in ligne.essais and self.barres_ecart else 0
            if marge := self._marge(cles):
                extremes += [abscisse(valeur - marge), abscisse(valeur + marge)]
                y = milieu - decalage
                self._trait_ecart(peintre, extremes[1], extremes[2], y, min(4, h / 5))
            for essai, rouge in ligne.essais.get(capteur, []):
                v = getattr(essai, self.valeur)
                if isfinite(v):
                    extremes.append(abscisse(v) + 3)
                    peintre.setPen(QPen(neutre("fond"), 1))
                    peintre.setBrush(visible(ROUGE) if rouge else neutre("essai"))
                    peintre.drawEllipse(QPointF(abscisse(v), milieu + decalage), 3, 3)
            if self.depuis_zero and valeur < 0:
                place = QRectF(min(extremes) - reserve, bande.y(), reserve - 5, h)
                cote = Qt.AlignmentFlag.AlignRight
            else:
                place = QRectF(max(extremes) + 5, bande.y(), reserve, h)
                cote = Qt.AlignmentFlag.AlignLeft
            self._ecrire(peintre, place, nombre(valeur), neutre("encre"), cote)

    @staticmethod
    def _trait_ecart(peintre: QPainter, x0: float, x1: float, y: float, demi: float) -> None:
        # Contour clair : lisible sur la barre comme à côté.
        for couleur, epaisseur in (("fond", 3.5), ("encre", 1.3)):
            peintre.setPen(QPen(neutre(couleur), epaisseur))
            peintre.drawLine(QPointF(x0, y), QPointF(x1, y))
            for x in (x0, x1):
                peintre.drawLine(QPointF(x, y - demi), QPointF(x, y + demi))

    def paintEvent(self, _) -> None:
        peintre = QPainter(self)
        peintre.fillRect(self.rect(), neutre("fond"))
        self.dessiner(peintre, self.width(), self.height(), self._survolee)
        peintre.end()

    # ----------------------------------------------------------------- survol

    def reperer(self, x: float, y: float) -> tuple[Ligne | None, str]:
        """Ligne et capteur à cet endroit."""
        if not self.capteurs or not self.lignes:
            return None, ""
        par_rangee, h, _ = self._disposer(self.width(), self.height())
        rangee, reste = divmod(y - self._haut, TITRE + len(self.lignes) * h + AXE + ESPACE)
        i = int((reste - TITRE) // h)
        noms = self._largeur_noms()
        j = int((x - MARGE - noms) // ((self.width() - 2 * MARGE - noms) / par_rangee))
        rang = int(rangee) * par_rangee + j
        if not 0 <= i < len(self.lignes) or rangee < 0 or self.lignes[i].titre:
            return None, ""
        dedans = 0 <= j < par_rangee and rang < len(self.capteurs)
        return self.lignes[i], self.capteurs[rang] if dedans else ""

    @staticmethod
    def bulle(ligne: Ligne, capteur: str) -> str:
        cles = ligne.cles.get(capteur)
        if not cles:
            return "\n".join(filter(None, [ligne.nom, capteur, ligne.absents.get(capteur)]))
        textes = [ligne.nom, capteur]
        textes += [f"{t} : {nombre(getattr(cles, v)) or 'non défini'}" for v, t in VALEURS.items()]
        if capteur in ligne.essais:
            textes.append(f"Écart-type entre essais : {nombre(cles.dispersion) or 'non défini'}")
            textes.append(f"{cles.essais} essai{'s' if cles.essais > 1 else ''}")
        return "\n".join([*textes, f"{cles.points} mesures"])

    def mouseMoveEvent(self, evenement) -> None:
        ligne, capteur = self.reperer(evenement.position().x(), evenement.position().y())
        if ligne is not self._survolee:
            self._survolee = ligne
            self.update()
        if ligne and capteur:
            QToolTip.showText(evenement.globalPosition().toPoint(), self.bulle(ligne, capteur), self)
        else:
            QToolTip.hideText()

    def leaveEvent(self, evenement) -> None:
        self._survolee = None
        self.update()
        super().leaveEvent(evenement)


class ZoneHistogrammes(QWidget):
    """Un ou plusieurs histogrammes, l'un sous l'autre."""

    def __init__(self):
        super().__init__()
        self.zones: list[ZoneBarres] = []

    def remplir(self, contenus: Iterable[tuple[list[Ligne], Histogramme, str]]) -> None:
        contenus = list(contenus)
        while len(self.zones) < len(contenus):
            self.zones.append(ZoneBarres())
            self.zones[-1].setParent(self)
            self.zones[-1].show()
        while len(self.zones) > len(contenus):
            zone = self.zones.pop()
            zone.setParent(None)
            zone.deleteLater()
        for zone, contenu in zip(self.zones, contenus, strict=True):
            zone.remplir(*contenu)
        self.ajuster()

    def liberer(self) -> None:
        """Ferme une zone qui n'a servi qu'à un export."""
        self.close()
        self.deleteLater()

    def ajuster(self) -> None:
        cadre = self.parentWidget()
        for zone in self.zones:
            zone.ajuster(cadre.width() if cadre else self.width())
        self.setMinimumHeight(sum(zone.minimumHeight() for zone in self.zones))
        self._placer()

    def _placer(self) -> None:
        """Partage la hauteur selon le nombre de barres, sans descendre sous le minimum de chacun."""
        libre = max(0, self.height() - self.minimumHeight())
        total, y = sum(zone.poids for zone in self.zones), 0
        for zone in self.zones:
            h = zone.minimumHeight() + libre * zone.poids // total
            zone.setGeometry(0, y, self.width(), h)
            y += h

    def resizeEvent(self, evenement) -> None:
        super().resizeEvent(evenement)
        self._placer()

    @property
    def vide(self) -> bool:
        return all(zone.vide for zone in self.zones)

    def image(self, largeur: int | None = None, hauteur: int | None = None) -> QImage:
        """Image à la taille donnée, sinon celle de l'écran ; plus haute s'il le faut."""
        with en_clair():
            return self._dessiner_image(largeur, hauteur)

    def _dessiner_image(self, largeur: int | None, hauteur: int | None) -> QImage:
        zones = [z for z in self.zones if not z.vide]
        largeur = largeur or self.width()
        tailles = []
        for z in zones:
            h = hauteur // len(zones) if hauteur else z.height()
            tailles.append(z._hauteur(*z._disposer(largeur, h)))
        total = max(1, sum(tailles))
        echelle = min(ECHELLE_IMAGE, HAUTEUR_IMAGE_MAX / total)
        image = QImage(QSize(largeur, total) * echelle, QImage.Format.Format_RGB32)
        image.fill(neutre("fond"))
        points_par_metre = round(96 * echelle / 0.0254)
        image.setDotsPerMeterX(points_par_metre)
        image.setDotsPerMeterY(points_par_metre)
        peintre = QPainter(image)
        peintre.scale(echelle, echelle)
        for z, h in zip(zones, tailles, strict=True):
            peintre.save()
            z.dessiner(peintre, largeur, h)
            peintre.restore()
            peintre.translate(0, h)
        peintre.end()
        return image

    def exporter_png(self, chemin: str, largeur: int | None = None, hauteur: int | None = None):
        if not self.image(largeur, hauteur).save(chemin, "PNG"):
            raise OSError(f"impossible d'écrire {chemin}")
