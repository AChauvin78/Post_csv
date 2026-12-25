"""Petits éléments d'interface communs aux fenêtres."""

from collections.abc import Iterable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QComboBox,
    QCompleter,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .couleurs import ROUGE
from .theme import habiller, neutre, poser_icone, visible


def liste_cherchable(infobulle: str) -> QComboBox:
    """Liste déroulante dans laquelle on peut taper pour chercher."""
    liste = QComboBox(editable=True, insertPolicy=QComboBox.InsertPolicy.NoInsert)
    liste.setToolTip(infobulle)
    liste.completer().setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
    liste.completer().setFilterMode(Qt.MatchFlag.MatchContains)
    liste.lineEdit().editingFinished.connect(lambda: valider_saisie(liste))
    return liste


def valider_saisie(liste: QComboBox) -> None:
    """Accepte un nom tapé au clavier, sinon revient au choix précédent."""
    index = liste.findText(liste.currentText())
    if index >= 0:
        liste.setCurrentIndex(index)
    else:
        liste.setEditText(liste.itemText(liste.currentIndex()))


def titre(texte: str) -> QLabel:
    etiquette = QLabel(texte)
    etiquette.setObjectName("titre")
    return etiquette


def ligne(*widgets: QWidget) -> QHBoxLayout:
    disposition = QHBoxLayout()
    for w in widgets:
        disposition.addWidget(w)
    return disposition


def etirer(disposition: QHBoxLayout) -> QHBoxLayout:
    """Le premier élément prend la place libre."""
    disposition.setStretch(0, 1)
    return disposition


def colonne(conteneur: QWidget, *contenu) -> QWidget:
    """Empile des widgets et des lignes dans le conteneur."""
    disposition = QVBoxLayout(conteneur)
    for c in contenu:
        if isinstance(c, QWidget):
            disposition.addWidget(c)
        else:
            disposition.addLayout(c)
    return conteneur


class ListeACocher(QWidget):
    """Liste filtrable de cases à cocher, avec boutons Tout / Aucun."""

    modifiee = Signal()

    def __init__(self, indication: str):
        super().__init__()
        self.filtre = QLineEdit(placeholderText=indication, clearButtonEnabled=True)
        self.filtre.textChanged.connect(self._filtrer)
        tout = QPushButton("Tout", toolTip="Cocher tous les éléments affichés")
        aucun = QPushButton("Aucun", toolTip="Décocher tous les éléments affichés")
        tout.clicked.connect(lambda: self._cocher_visibles(True))
        aucun.clicked.connect(lambda: self._cocher_visibles(False))
        self.liste = QListWidget()
        self.liste.itemChanged.connect(lambda _: self.modifiee.emit())
        self.liste.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.liste.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        barre = QHBoxLayout()
        barre.addWidget(self.filtre, 1)
        barre.addWidget(tout)
        barre.addWidget(aucun)
        disposition = QVBoxLayout(self)
        disposition.setContentsMargins(0, 0, 0, 0)
        disposition.addLayout(barre)
        disposition.addWidget(self.liste)

    def _elements(self) -> list[QListWidgetItem]:
        return [self.liste.item(i) for i in range(self.liste.count())]

    def coches(self) -> list[str]:
        return [e.text() for e in self._elements() if e.checkState() == Qt.CheckState.Checked]

    def remplir(self, noms: Iterable[str], coches: Iterable[str]) -> None:
        coches = set(coches)
        self.liste.blockSignals(True)
        self.liste.clear()
        for nom in noms:
            element = QListWidgetItem(nom)
            element.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            element.setCheckState(
                Qt.CheckState.Checked if nom in coches else Qt.CheckState.Unchecked
            )
            self.liste.addItem(element)
        self.liste.blockSignals(False)
        self._filtrer()

    def annoter(self, remarques: dict[str, str], rouges: Iterable[str] = ()) -> None:
        """Grise les éléments cités, remarque en infobulle, et écrit les autres choisis en rouge."""
        self.liste.blockSignals(True)
        for e in self._elements():
            remarque = remarques.get(e.text(), "")
            e.setToolTip(remarque or e.text())
            couleur = visible(ROUGE) if e.text() in rouges else None
            e.setData(
                Qt.ItemDataRole.ForegroundRole, neutre("encre_inactive") if remarque else couleur
            )
        self.liste.blockSignals(False)

    def _filtrer(self) -> None:
        texte = self.filtre.text().lower()
        for e in self._elements():
            e.setHidden(texte not in e.text().lower())

    def _cocher_visibles(self, cocher: bool) -> None:
        etat = Qt.CheckState.Checked if cocher else Qt.CheckState.Unchecked
        self.liste.blockSignals(True)
        for e in self._elements():
            if not e.isHidden():
                e.setCheckState(etat)
        self.liste.blockSignals(False)
        self.modifiee.emit()


class BoutonMenu(QPushButton):
    """Bouton qui ouvre une liste d'actions."""

    def __init__(self, texte: str):
        super().__init__(texte)
        habiller(self, genre="menu")
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        self.setMenu(menu)

    def ajouter(self, texte: str, nom_icone: str, action, aide: str = "") -> QAction:
        ajoutee = self.menu().addAction(texte)
        poser_icone(ajoutee, nom_icone)
        ajoutee.setToolTip(aide)
        ajoutee.triggered.connect(lambda: action())
        return ajoutee


def ouvrir(fenetre) -> int:
    """Ouvre une boîte de dialogue ou un message, et libère sa mémoire une fois fermée.

    Sans cela, Qt la garde jusqu'à la fermeture de la fenêtre principale.
    """
    try:
        return fenetre.exec()
    finally:
        fenetre.deleteLater()


def carte(*contenu) -> QFrame:
    """Cadre aux coins arrondis."""
    cadre = QFrame()
    cadre.setObjectName("carte")
    colonne(cadre, *contenu)
    return cadre


class ZoneDefilante(QScrollArea):
    """Zone de défilement qui signale ses changements de taille."""

    redimensionnee = Signal()

    def __init__(self):
        super().__init__(widgetResizable=True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)

    def resizeEvent(self, evenement) -> None:
        super().resizeEvent(evenement)
        self.redimensionnee.emit()
