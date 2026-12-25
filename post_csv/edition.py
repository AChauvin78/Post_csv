"""Réglage à la main de l'aspect de certaines courbes, pour les cas particuliers."""

from collections.abc import Callable, Iterable

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QColorDialog,
    QComboBox,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .couleurs import ENCRE, SANS, SYMBOLES, TRAITS_NOMMES, couleur
from .legende import SYMBOLE, Entree, dessiner_symbole
from .theme import neutre, visible

AUTOMATIQUE = "Automatique"
NB_COULEURS = 7  # proposées directement, avant « Autre… »


class EditionCourbes(QDialog):
    """Une ligne par entrée de la légende. Chaque changement s'affiche tout de suite.

    `styles` ({clé de courbe: {propriété: valeur}}) est modifié sur place, puis `tracer` appelée.
    """

    def __init__(
        self,
        parent: QWidget,
        styles: dict[tuple, dict],
        lire: Callable[[], list[Entree]],
        tracer: Callable[[], None],
        choisies: Iterable[tuple] = (),
    ):
        super().__init__(parent)
        self._styles, self._lire, self._tracer = styles, lire, tracer
        self.setWindowTitle("Style des courbes")
        self.resize(460, 560)
        aide = QLabel(
            "Pour un cas particulier. Ctrl + clic pour en régler plusieurs à la fois. "
            "Les réglages suivent la courbe dans tous les graphes et dans les images.",
            wordWrap=True,
        )
        aide.setObjectName("aide")
        self.liste = QListWidget()
        self.liste.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.liste.setIconSize(QSize(SYMBOLE, 18))
        self.liste.itemSelectionChanged.connect(self._montrer)

        self.couleurs = QWidget()
        barre = QHBoxLayout(self.couleurs)
        barre.setContentsMargins(0, 0, 0, 0)
        barre.setSpacing(4)
        self.pastilles: dict[str, QToolButton] = {}
        for teinte in [ENCRE, *(couleur(i) for i in range(NB_COULEURS))]:
            pastille = QToolButton(checkable=True, toolTip=teinte)
            pastille.setFixedSize(22, 22)
            pastille.setStyleSheet(
                f"QToolButton {{ background: {visible(teinte).name()}; border-radius: 11px;"
                f" border: 2px solid {neutre('fond').name()}; }}"
                f"QToolButton:hover {{ border-color: {neutre('poignee').name()}; }}"
                f"QToolButton:checked {{ border-color: {neutre('encre').name()}; }}"
                f"QToolButton:disabled {{ background: {neutre('plein_inactif').name()}; }}"
            )
            pastille.clicked.connect(lambda _, t=teinte: self.regler("couleur", t))
            self.pastilles[teinte] = pastille
            barre.addWidget(pastille)
        autre = QPushButton("Autre…")
        autre.clicked.connect(self._autre_couleur)
        barre.addWidget(autre)
        self.couleur_auto = QPushButton(AUTOMATIQUE, toolTip="Revenir à la couleur automatique")
        self.couleur_auto.clicked.connect(lambda: self.regler("couleur", None))
        barre.addWidget(self.couleur_auto)
        barre.addStretch()

        self.epaisseur = self._nombre("epaisseur", 12)
        self.trait = self._choix("trait", {n: n for n in TRAITS_NOMMES} | {SANS: "Aucun"})
        self.symbole = self._choix(
            "symbole", {SANS: "Aucun"} | {cle: nom for cle, (nom, _) in SYMBOLES.items()}
        )
        self.symbole.setToolTip("Sur un trait, les points trop serrés sont espacés pour rester lisibles")
        self.taille = self._nombre("taille", 30)
        self.champs = {
            "couleur": self.couleurs,
            "epaisseur": self.epaisseur,
            "trait": self.trait,
            "symbole": self.symbole,
            "taille": self.taille,
        }
        grille = QGridLayout()
        grille.setColumnStretch(1, 1)
        libelles = ["Couleur", "Épaisseur du trait", "Type de trait", "Points", "Taille des points"]
        for i, (libelle, champ) in enumerate(zip(libelles, self.champs.values(), strict=True)):
            grille.addWidget(QLabel(libelle), i, 0)
            grille.addWidget(champ, i, 1)
        self.remarque = QLabel(wordWrap=True)
        self.remarque.setObjectName("aide")

        self.retablir = QPushButton("Style automatique", toolTip="Pour les courbes choisies")
        self.retablir.clicked.connect(lambda: self._retablir(self._cles()))
        self.tout_retablir = QPushButton(
            "Tout remettre en automatique", toolTip="Y compris les courbes qui ne sont pas affichées"
        )
        self.tout_retablir.clicked.connect(lambda: self._retablir(list(self._styles)))
        fermer = QPushButton("Fermer", default=True)
        fermer.clicked.connect(self.accept)
        boutons = QHBoxLayout()
        boutons.addWidget(self.retablir)
        boutons.addWidget(self.tout_retablir)
        boutons.addStretch()
        boutons.addWidget(fermer)

        disposition = QVBoxLayout(self)
        disposition.addWidget(aide)
        disposition.addWidget(self.liste, 1)
        disposition.addLayout(grille)
        disposition.addWidget(self.remarque)
        disposition.addLayout(boutons)

        self._remplir()
        choisies = set(choisies)
        for i, e in enumerate(self._entrees):
            if choisies & set(e.cles):
                self.liste.item(i).setSelected(True)
        if not self.liste.selectedItems() and self.liste.count():
            self.liste.setCurrentRow(0)
        elif self.liste.selectedItems():
            self.liste.scrollToItem(self.liste.selectedItems()[0])
        self._montrer()

    def _choix(self, propriete: str, valeurs: dict[str, str]) -> QComboBox:
        liste = QComboBox()
        liste.addItem(AUTOMATIQUE, None)
        for valeur, nom in valeurs.items():
            liste.addItem(nom, valeur)
        liste.activated.connect(lambda _: self.regler(propriete, liste.currentData()))
        return liste

    def _nombre(self, propriete: str, maximum: int) -> QSpinBox:
        nombre = QSpinBox(minimum=0, maximum=maximum, suffix=" px", specialValueText=AUTOMATIQUE)
        nombre.setKeyboardTracking(False)
        nombre.valueChanged.connect(lambda v: self.regler(propriete, v or None))
        return nombre

    def _remplir(self) -> None:
        """Met à jour la liste sans perdre la sélection : le style ne change pas l'ordre des lignes."""
        self._entrees = [e for e in self._lire() if e.cles]
        self.liste.blockSignals(True)
        while self.liste.count() < len(self._entrees):
            self.liste.addItem(QListWidgetItem())
        for i, e in enumerate(self._entrees):
            element = self.liste.item(i)
            regle = any(c in self._styles for c in e.cles)
            element.setText(e.nom + ("  (réglé à la main)" if regle else ""))
            element.setIcon(self._icone(e))
        self.liste.blockSignals(False)

    def _icone(self, e: Entree) -> QIcon:
        finesse = self.devicePixelRatioF()
        image = QPixmap(QSize(SYMBOLE, 18) * finesse)
        image.setDevicePixelRatio(finesse)
        image.fill(Qt.GlobalColor.transparent)
        peintre = QPainter(image)
        peintre.setRenderHint(QPainter.RenderHint.Antialiasing)
        dessiner_symbole(peintre, e, QRectF(2, 0, SYMBOLE, 18), visible(e.couleur))
        peintre.end()
        # Même image une fois la ligne choisie, sinon Windows la teinte en bleu.
        icone = QIcon(image)
        icone.addPixmap(image, QIcon.Mode.Selected)
        return icone

    def _choisies(self) -> list[Entree]:
        return [self._entrees[i.row()] for i in self.liste.selectedIndexes()]

    def _cles(self, propriete: str = "") -> list[tuple]:
        return [
            c for e in self._choisies() if not propriete or propriete in e.reglables for c in e.cles
        ]

    def _montrer(self) -> None:
        """Affiche les réglages de la première courbe choisie."""
        choisies = self._choisies()
        style = self._styles.get(choisies[0].cles[0], {}) if choisies else {}
        for nom, champ in self.champs.items():
            champ.setEnabled(any(nom in e.reglables for e in choisies))
        for champ, valeur in (
            (self.epaisseur, style.get("epaisseur", 0)),
            (self.taille, style.get("taille", 0)),
        ):
            champ.blockSignals(True)
            champ.setValue(valeur)
            champ.blockSignals(False)
        for liste, valeur in ((self.trait, style.get("trait")), (self.symbole, style.get("symbole"))):
            liste.setCurrentIndex(max(0, liste.findData(valeur)))
        for teinte, pastille in self.pastilles.items():
            pastille.setChecked(bool(choisies) and choisies[0].couleur == teinte)
        self.couleur_auto.setEnabled(
            any("couleur" in self._styles.get(c, {}) for c in self._cles("couleur"))
        )
        remarques = []
        if any(e.courbes[0].rouge and "couleur" not in e.reglables for e in choisies):
            remarques.append("La couleur se règle après avoir retiré « Mettre en rouge ».")
        elif choisies and not self.couleurs.isEnabled():
            remarques.append("Sur ce graphe, la couleur se règle sur la ligne du fichier.")
        elif choisies and not self.trait.isEnabled():
            remarques.append("Sur ce graphe, le trait et les points se règlent sur la ligne du capteur.")
        self.remarque.setText(" ".join(remarques))
        self.remarque.setVisible(bool(remarques))
        self.retablir.setEnabled(any(c in self._styles for c in self._cles()))
        self.tout_retablir.setEnabled(bool(self._styles))

    def regler(self, propriete: str, valeur) -> None:
        """Change une propriété des courbes choisies ; None la rend automatique."""
        for cle in self._cles(propriete):
            style = {**self._styles.get(cle, {}), propriete: valeur}
            style = {p: v for p, v in style.items() if v is not None}
            if style:
                self._styles[cle] = style
            else:
                self._styles.pop(cle, None)
        self._actualiser()

    def _autre_couleur(self) -> None:
        depart = QColor(self._choisies()[0].couleur)
        choix = QColorDialog.getColor(depart, self, "Couleur de la courbe")
        if choix.isValid():
            self.regler("couleur", choix.name())

    def _retablir(self, cles: Iterable[tuple]) -> None:
        for cle in cles:
            self._styles.pop(cle, None)
        self._actualiser()

    def _actualiser(self) -> None:
        self._tracer()
        self._remplir()
        self._montrer()
