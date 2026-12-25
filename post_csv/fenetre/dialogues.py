"""Éléments de saisie et boîtes de dialogue de la fenêtre principale."""

from collections.abc import Iterable

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QLabel,
    QPushButton,
    QWidget,
)

from ..calculs import VALEURS
from ..configurations import PAR_ESSAI, PAR_GROUPE, Graphe, Histogramme
from ..donnees import TEMPS
from ..habillage import sans_extension
from ..reperes import EXTREMITE, FIXE, Limite
from ..widgets import ListeACocher, colonne, etirer, ligne, liste_cherchable, titre


def choix_axe_x() -> QComboBox:
    return liste_cherchable("Temps ou n'importe quel capteur. On peut taper pour chercher.")


def valider_ou_annuler(fenetre: QDialog) -> tuple[QPushButton, QDialogButtonBox]:
    """Boutons du bas d'une boîte de dialogue, et celui qui valide, à nommer."""
    boutons = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
    )
    boutons.accepted.connect(fenetre.accept)
    boutons.rejected.connect(fenetre.reject)
    boutons.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
    return boutons.button(QDialogButtonBox.StandardButton.Ok), boutons


class ChoixLimite(QWidget):
    """Début ou fin de la plage de temps : un repère et un décalage en secondes."""

    modifiee = Signal()

    def __init__(self, texte: str, extremite: str):
        super().__init__()
        self._extremite = extremite
        self.repere = QComboBox()
        self.repere.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.decalage = QDoubleSpinBox(decimals=3, minimum=-1e9, maximum=1e9, suffix=" s")
        self.decalage.setKeyboardTracking(False)  # retracer une fois la saisie terminée
        self.decalage.setMinimumWidth(80)
        self.decalage.setMaximumWidth(110)
        self.proposer([])
        self.repere.currentIndexChanged.connect(self._changer)
        self.decalage.valueChanged.connect(lambda _: self.modifiee.emit())
        disposition = ligne(QLabel(texte), self.repere, self.decalage)
        disposition.setContentsMargins(0, 0, 0, 0)
        self.setLayout(disposition)

    def _changer(self) -> None:
        self._activer_decalage()
        self.modifiee.emit()

    def _activer_decalage(self) -> None:
        repere = self.repere.currentData()
        self.decalage.setVisible(repere != EXTREMITE)
        self.decalage.setToolTip(
            "Temps en secondes" if repere == FIXE else f"Décalage par rapport à {repere}"
        )

    def proposer(self, reperes: Iterable[str]) -> None:
        """Met à jour les repères disponibles sans changer le choix en cours."""
        self._reperes = list(reperes)
        self.definir(self.valeur())

    def valeur(self) -> Limite:
        repere = self.repere.currentData() or EXTREMITE
        return Limite(repere, 0.0 if repere == EXTREMITE else self.decalage.value())

    def definir(self, limite: Limite) -> None:
        self.repere.blockSignals(True)
        self.decalage.blockSignals(True)
        self.repere.clear()
        self.repere.addItem(self._extremite, EXTREMITE)
        self.repere.addItem("Temps fixe", FIXE)
        for r in self._reperes:
            self.repere.addItem(r, r)
        if self.repere.findData(limite.repere) < 0:
            self.repere.addItem(f"{limite.repere} (introuvable)", limite.repere)
        self.repere.setCurrentIndex(self.repere.findData(limite.repere))
        self.decalage.setValue(limite.decalage)
        self._activer_decalage()
        self.repere.blockSignals(False)
        self.decalage.blockSignals(False)


class ReglagesHistogramme(QWidget):
    """Valeur affichée, une barre par essai ou par groupe, et options."""

    modifies = Signal()

    def __init__(self):
        super().__init__()
        self.valeur = QComboBox(toolTip="Le tableau et Excel donnent toutes les valeurs")
        for cle, nom in VALEURS.items():
            self.valeur.addItem(nom, cle)
        self.barre = QComboBox()
        self.barre.addItem("Une barre par essai", PAR_ESSAI)
        self.barre.addItem("Une barre par groupe", PAR_GROUPE)
        self.barre.setToolTip(
            "Par groupe : ceux de « Comparer… », sinon tous ceux qui contiennent des fichiers cochés"
        )
        self.ecart = QCheckBox("Écart-type", checked=True)
        self.ecart.setToolTip("Ajouter un trait de ± 1 écart-type autour de la moyenne")
        self.zero = QCheckBox("Échelle depuis zéro", checked=True)
        self.zero.setToolTip(
            "Décocher pour mieux voir de petits écarts entre de grandes valeurs, "
            "par exemple des températures vers 300 K"
        )
        for liste in (self.valeur, self.barre):
            liste.currentIndexChanged.connect(self._signaler)
        for case in (self.ecart, self.zero):
            case.toggled.connect(self._signaler)
        options = ligne(self.ecart, self.zero)
        options.addStretch()
        colonne(self, etirer(ligne(self.valeur, self.barre)), options)
        self.layout().setContentsMargins(0, 0, 0, 0)

    def _signaler(self) -> None:
        self.ecart.setEnabled(self.valeur.currentData() == "moyenne")
        self.modifies.emit()

    def lire(self, capteurs: list[str], nom: str = "") -> Histogramme:
        return Histogramme(
            nom,
            capteurs,
            self.valeur.currentData(),
            self.barre.currentData(),
            self.ecart.isChecked(),
            self.zero.isChecked(),
        )

    def definir(self, h: Histogramme) -> None:
        self.blockSignals(True)
        self.valeur.setCurrentIndex(self.valeur.findData(h.valeur))
        self.barre.setCurrentIndex(self.barre.findData(h.barre))
        self.ecart.setChecked(h.ecart)
        self.zero.setChecked(h.zero)
        self.blockSignals(False)


class ChoixComparaison(QDialog):
    """Groupes et fichiers seuls à afficher ensemble, sans rien enregistrer."""

    def __init__(
        self,
        parent: QWidget,
        groupes: list[str],
        fichiers: list[str],
        groupes_coches: list[str],
        fichiers_coches: list[str],
    ):
        super().__init__(parent)
        self.setWindowTitle("Comparer")
        self.resize(440, 620 if groupes else 460)
        self.fichiers = ListeACocher("Filtrer les fichiers")
        self.fichiers.remplir(fichiers, fichiers_coches)
        self.groupes = ListeACocher("Filtrer les groupes")
        self.groupes.remplir(groupes, groupes_coches)
        # Un filtre peut masquer des éléments cochés : le choix reste écrit en toutes lettres.
        self.resume = QLabel(wordWrap=True)
        self.resume.setObjectName("aide")
        self.valider, boutons = valider_ou_annuler(self)
        self.valider.setText("Comparer")
        contenu = [titre("Fichiers"), self.fichiers]
        if groupes:
            contenu += [titre("Groupes"), self.groupes]
        disposition = colonne(self, *contenu, self.resume, boutons).layout()
        disposition.setStretchFactor(self.fichiers, 3)
        if groupes:
            disposition.setStretchFactor(self.groupes, 2)
        for liste in (self.fichiers, self.groupes):
            liste.modifiee.connect(self._resumer)
        self._resumer()
        self.fichiers.filtre.setFocus()

    def _resumer(self) -> None:
        noms = self.groupes.coches() + [sans_extension(f) for f in self.fichiers.coches()]
        texte = ", ".join(noms[:6]) + (f" et {len(noms) - 6} de plus" if len(noms) > 6 else "")
        self.resume.setText(
            f"Choisis : {texte}" if noms else "Cocher les essais à comparer, avec ou sans groupe."
        )
        self.valider.setEnabled(bool(noms))


class ChoixCapteurs(QDialog):
    """Série de graphes à créer : un axe X commun et un graphe par capteur coché."""

    def __init__(self, parent: QWidget, capteurs: list[str], graphes: list[Graphe]):
        super().__init__(parent)
        self._capteurs, self._graphes = capteurs, graphes
        self.setWindowTitle("Un graphe par capteur")
        self.resize(420, 560)
        explication = QLabel(
            "Crée un graphe pour chaque capteur coché, avec tous les fichiers superposés. "
            "Les graphes que la configuration contient déjà ne sont pas proposés."
        )
        explication.setWordWrap(True)
        self.axe_x = choix_axe_x()
        self.axe_x.addItems([TEMPS, *capteurs])
        self.axe_x.currentIndexChanged.connect(self._changer_x)
        self.points = QCheckBox("Points", toolTip="Tracer des points au lieu de lignes")
        self.liste = ListeACocher("Filtrer les capteurs")
        self.liste.modifiee.connect(self._compter)
        self.creer, boutons = valider_ou_annuler(self)
        axe = ligne(self.axe_x, self.points)
        axe.setStretch(0, 1)
        colonne(
            self, explication, QLabel("Axe X"), axe, QLabel("Capteurs en Y"), self.liste, boutons
        )
        self._changer_x()

    def x(self) -> str:
        return self.axe_x.itemText(self.axe_x.currentIndex())

    def _changer_x(self) -> None:
        x = self.x()
        deja = {g.y[0] for g in self._graphes if g.x == x and len(g.y) == 1}
        proposes = [c for c in self._capteurs if c != x and c not in deja]
        self.liste.remplir(proposes, proposes)
        self.points.setChecked(x != TEMPS)  # capteur contre capteur : plus lisible en points
        self._compter()

    def _compter(self) -> None:
        nb = len(self.liste.coches())
        self.creer.setText(f"Créer {nb} graphe{'s' if nb > 1 else ''}")
        self.creer.setEnabled(nb > 0)


class SerieHistogrammes(QDialog):
    """Série d'histogrammes à créer : un par capteur coché, avec les mêmes réglages."""

    def __init__(self, parent: QWidget, capteurs: list[str], histogrammes: list[Histogramme]):
        super().__init__(parent)
        self._capteurs, self._histogrammes = capteurs, histogrammes
        self.setWindowTitle("Un histogramme par capteur")
        self.resize(420, 560)
        explication = QLabel(
            "Crée un histogramme pour chaque capteur coché. "
            "Ceux que la configuration contient déjà ne sont pas proposés.",
            wordWrap=True,
        )
        self.reglages = ReglagesHistogramme()
        self.reglages.modifies.connect(self._proposer)
        self.liste = ListeACocher("Filtrer les capteurs")
        self.liste.modifiee.connect(self._compter)
        self.creer, boutons = valider_ou_annuler(self)
        colonne(self, explication, self.reglages, titre("Capteurs"), self.liste, boutons)
        self._proposer()

    def _proposer(self) -> None:
        modele = self.reglages.lire([])
        deja = {
            h.y[0]
            for h in self._histogrammes
            if len(h.y) == 1 and (h.valeur, h.barre) == (modele.valeur, modele.barre)
        }
        proposes = [c for c in self._capteurs if c not in deja]
        self.liste.remplir(proposes, proposes)
        self._compter()

    def _compter(self) -> None:
        nb = len(self.liste.coches())
        self.creer.setText(f"Créer {nb} histogramme{'s' if nb > 1 else ''}")
        self.creer.setEnabled(nb > 0)

    def choisis(self) -> list[Histogramme]:
        return [self.reglages.lire([c]) for c in self.liste.coches()]
