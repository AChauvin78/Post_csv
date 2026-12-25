"""Fenêtre principale : choix à gauche, graphes à droite."""

import json
import re
from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path

import numpy as np
from PySide6.QtCore import QItemSelectionModel, QSettings, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QCompleter,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .configurations import (
    PAR_CAPTEUR,
    PAR_FICHIER,
    SUPERPOSE,
    Configuration,
    Configurations,
    Graphe,
    Groupes,
)
from .donnees import TEMPS, DossierCsv
from .edition import EditionCourbes
from .graphes import ZoneGraphes, sans_extension
from .legende import largeur_colonne
from .reperes import EXTREMITE, FIXE, Limite, instant
from .style import ROUGE, habiller

PERIODE_AUTO_MS = 2000
CONFIG_AUTO = "Tous les capteurs selon le temps"  # toujours proposée, jamais enregistrée
NOUVELLE_CONFIG = "Nouvelle configuration…"
TAILLE_EXPORT = (1280, 720)  # format 16/9 d'une diapositive
GROUPE, FICHIER = "groupe", "fichier"
AUCUN_ROUGE = ("", "")
SANS_DONNEES = Qt.ItemDataRole.UserRole  # graphe sans capteur dans les fichiers cochés


def nom_de_fichier(texte: str) -> str:
    """Retire les caractères interdits par Windows : « m3/h » devient « m3-h »."""
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", texte)[:100].strip(" .") or "sans nom"


def liste_cherchable(infobulle: str) -> QComboBox:
    """Liste déroulante dans laquelle on peut taper pour chercher."""
    liste = QComboBox(editable=True, insertPolicy=QComboBox.InsertPolicy.NoInsert)
    liste.setToolTip(infobulle)
    liste.completer().setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
    liste.completer().setFilterMode(Qt.MatchFlag.MatchContains)
    liste.lineEdit().editingFinished.connect(lambda: valider_saisie(liste))
    return liste


def choix_axe_x() -> QComboBox:
    return liste_cherchable("Temps ou n'importe quel capteur. On peut taper pour chercher.")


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
            couleur = QColor(ROUGE) if e.text() in rouges else None
            e.setData(
                Qt.ItemDataRole.ForegroundRole, Qt.GlobalColor.gray if remarque else couleur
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


def carte(*contenu) -> QFrame:
    """Cadre blanc aux coins arrondis."""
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
        boutons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        boutons.accepted.connect(self.accept)
        boutons.rejected.connect(self.reject)
        self.valider = boutons.button(QDialogButtonBox.StandardButton.Ok)
        self.valider.setText("Comparer")
        boutons.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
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
        boutons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        boutons.accepted.connect(self.accept)
        boutons.rejected.connect(self.reject)
        self.creer = boutons.button(QDialogButtonBox.StandardButton.Ok)
        boutons.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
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


class FenetrePrincipale(QMainWindow):
    def __init__(self, dossier: Path | None, reglages: QSettings):
        super().__init__()
        self.reglages = reglages
        self.dossier: DossierCsv | None = None
        self.configurations: Configurations | None = None
        self.groupes: Groupes | None = None
        self._dernier_groupe = ""  # proposé pour une mise à jour
        self._compares: list[str] = []  # groupes comparés, une famille de couleurs chacun
        self._styles: dict[tuple, dict] = {}  # courbes réglées à la main
        self._seuls: list[str] = []  # fichiers choisis un par un dans « Comparer… »
        self._rouge: tuple[str, str] = AUCUN_ROUGE  # fichier ou groupe mis en avant
        self._droite: set[str] = set()  # capteurs de « Composer » lus sur l'axe de droite
        self._graphe_modifie: str | None = None  # graphe ouvert dans « Composer »
        self.setWindowTitle("Post CSV")
        ecran = QApplication.primaryScreen().availableSize()
        self.resize(min(1400, ecran.width() * 9 // 10), min(850, ecran.height() * 9 // 10))

        self.separateur = separateur = QSplitter()
        separateur.addWidget(self._creer_panneau_selection())
        separateur.addWidget(self._creer_panneau_graphes())
        separateur.setStretchFactor(1, 1)
        separateur.setSizes([370, 1030])
        separateur.setCollapsible(0, False)
        separateur.setCollapsible(1, False)
        self.setCentralWidget(separateur)
        self.onglets.currentChanged.connect(self._tracer)

        self._minuterie = QTimer(self, interval=PERIODE_AUTO_MS)
        self._minuterie.timeout.connect(self._actualiser_si_besoin)
        self.auto.toggled.connect(
            lambda actif: self._minuterie.start() if actif else self._minuterie.stop()
        )

        if geometrie := reglages.value("geometrie"):
            self.restoreGeometry(geometrie)
        if largeurs := reglages.value("separateur"):
            separateur.restoreState(largeurs)
        self._attente = QTimer(self, singleShot=True, interval=100)
        self._attente.timeout.connect(self._redisposer)
        self.defilement.redimensionnee.connect(self._attente.start)
        if dossier:
            self.ouvrir_dossier(dossier)
        else:
            self._tracer()

    # ----------------------------------------------------------- construction

    def _creer_panneau_selection(self) -> QWidget:
        self.etiquette_dossier = QLabel()
        self.etiquette_dossier.setObjectName("titre")
        self.etiquette_dossier.setMinimumWidth(50)
        choisir = habiller(QPushButton("Choisir un dossier…"), "dossier")
        choisir.clicked.connect(self._choisir_dossier)

        self.liste_fichiers = ListeACocher("Filtrer les fichiers")
        self.liste_fichiers.modifiee.connect(self._tracer)
        self.choix_groupe = QComboBox(placeholderText="Choisir un groupe de fichiers")
        self.choix_groupe.setToolTip("Cocher d'un coup tous les fichiers d'un groupe")
        self.choix_groupe.activated.connect(self._choisir_groupe)
        self.bouton_comparer = habiller(QPushButton("Comparer…"), "comparer")
        self.bouton_comparer.setToolTip(
            "Afficher ensemble des fichiers, des groupes ou les deux, sans rien enregistrer"
        )
        self.bouton_comparer.clicked.connect(self._choisir_comparaison)
        self.choix_groupe.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        groupes = ligne(self.choix_groupe, self.bouton_comparer)
        groupes.setStretch(0, 1)
        self.liste_fichiers.liste.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.liste_fichiers.liste.customContextMenuRequested.connect(self._menu_fichier)
        self.choix_rouge = liste_cherchable(
            "Tracer ce fichier ou ce groupe en rouge, devant les autres. On peut taper pour "
            "chercher, ou faire un clic droit sur un fichier de la liste."
        )
        self.choix_rouge.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.choix_rouge.currentIndexChanged.connect(
            lambda _: self.mettre_en_rouge(*(self.choix_rouge.currentData() or AUCUN_ROUGE))
        )
        rouge = ligne(QLabel("Mettre en rouge"), self.choix_rouge)
        rouge.setStretch(1, 1)
        self.bouton_groupe = habiller(QPushButton("Enregistrer le groupe…"), "enregistrer")
        self.bouton_groupe.setToolTip("Enregistrer les fichiers cochés sous un nom")
        self.bouton_groupe.clicked.connect(self._demander_groupe)
        self.bouton_supprimer_groupe = habiller(QPushButton("Supprimer"), "supprimer")
        self.bouton_supprimer_groupe.setToolTip("Supprimer le groupe choisi, sans toucher aux CSV")
        self.bouton_supprimer_groupe.clicked.connect(self._supprimer_groupe)

        self.onglets = QTabWidget()
        self.onglets.addTab(self._creer_onglet_configuration(), "Configuration")
        self.onglets.addTab(self._creer_onglet_composer(), "Composer un graphe")
        for i in range(self.onglets.count()):
            self.onglets.widget(i).layout().setContentsMargins(3, 9, 3, 3)

        fichiers = QGroupBox("Fichiers", flat=True)
        colonne(
            fichiers,
            groupes,
            self.liste_fichiers,
            rouge,
            etirer(ligne(self.bouton_groupe, self.bouton_supprimer_groupe)),
        )
        fichiers.layout().setContentsMargins(3, 4, 3, 3)

        sections = QSplitter(Qt.Orientation.Vertical)
        sections.setChildrenCollapsible(False)
        sections.setHandleWidth(8)
        sections.addWidget(carte(self.onglets))
        sections.addWidget(carte(fichiers))
        sections.setSizes([420, 330])

        panneau = QWidget()
        panneau.setMinimumWidth(320)
        disposition = QVBoxLayout(panneau)
        disposition.setContentsMargins(10, 10, 4, 4)
        dossier = ligne(self.etiquette_dossier, choisir)
        dossier.setStretch(0, 1)
        disposition.addLayout(dossier)
        disposition.addWidget(sections, 1)
        # Sur un écran trop bas, le panneau défile au lieu d'agrandir la fenêtre.
        defilant = ZoneDefilante()
        defilant.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        defilant.setMinimumWidth(panneau.minimumWidth() + defilant.verticalScrollBar().sizeHint().width())
        defilant.setWidget(panneau)
        return defilant

    def _creer_onglet_configuration(self) -> QWidget:
        self.choix_config = QComboBox(placeholderText="Aucune configuration")
        self.choix_config.currentIndexChanged.connect(self._charger_config)
        nouvelle = habiller(QPushButton("Nouvelle…"), "ajouter")
        nouvelle.clicked.connect(lambda: self._demander_nouvelle_config())
        self.bouton_dupliquer = habiller(QPushButton("Dupliquer…"), "dupliquer")
        self.bouton_dupliquer.setToolTip(
            "Nouvelle configuration avec les mêmes graphes"
        )
        self.bouton_dupliquer.clicked.connect(
            lambda: self._demander_nouvelle_config(self._config().graphes)
        )
        self.bouton_memoriser = habiller(QPushButton("Enregistrer les temps"), "enregistrer")
        self.bouton_memoriser.setToolTip(
            "Retrouver les limites de temps et le recalage actuels en choisissant cette configuration"
        )
        self.bouton_memoriser.clicked.connect(self.memoriser_config)
        self.bouton_supprimer_config = habiller(QPushButton("Supprimer"), "supprimer")
        self.bouton_supprimer_config.clicked.connect(self._supprimer_config)

        self.liste_graphes = QListWidget()
        self.liste_graphes.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.liste_graphes.itemSelectionChanged.connect(self._tracer)
        self.liste_graphes.itemDoubleClicked.connect(lambda _: self._modifier_graphe())
        aide = QLabel("Cliquer pour afficher. Ctrl + clic pour en afficher plusieurs.")
        aide.setWordWrap(True)
        aide.setObjectName("aide")

        ajouter = habiller(QPushButton("Ajouter…", toolTip="Composer un nouveau graphe"), "ajouter")
        ajouter.clicked.connect(self._nouveau_graphe)
        self.bouton_par_capteur = habiller(
            QPushButton("Créer un graphe par capteur…"), "serie", "doux"
        )
        self.bouton_par_capteur.setToolTip(
            "Créer d'un coup le graphe de chaque capteur selon le temps ou un autre capteur"
        )
        self.bouton_par_capteur.clicked.connect(self._creer_serie)
        self.bouton_modifier = habiller(QPushButton("Modifier…"), "modifier")
        self.bouton_modifier.clicked.connect(self._modifier_graphe)
        self.bouton_retirer = habiller(QPushButton("Retirer"), "retirer")
        self.bouton_retirer.clicked.connect(self._retirer_graphes)

        return colonne(
            QWidget(),
            self.choix_config,
            ligne(nouvelle, self.bouton_dupliquer),
            ligne(self.bouton_memoriser, self.bouton_supprimer_config),
            titre("Graphes"),
            self.liste_graphes,
            aide,
            self.bouton_par_capteur,
            ligne(ajouter, self.bouton_modifier, self.bouton_retirer),
        )

    def _creer_onglet_composer(self) -> QWidget:
        self.axe_x = choix_axe_x()
        self.axe_x.currentIndexChanged.connect(self._tracer)
        self.liste_y = ListeACocher("Filtrer les capteurs")
        self.liste_y.modifiee.connect(self._tracer)

        self.disposition_graphes = QComboBox()
        self.disposition_graphes.addItem("Un graphe par capteur", PAR_CAPTEUR)
        self.disposition_graphes.addItem("Un graphe par fichier", PAR_FICHIER)
        self.disposition_graphes.addItem("Tout sur un seul graphe", SUPERPOSE)
        self.disposition_graphes.currentIndexChanged.connect(self._tracer)
        self.points = QCheckBox("Points", toolTip="Tracer des points au lieu de lignes")
        self.points.toggled.connect(self._tracer)
        affichage = ligne(self.disposition_graphes, self.points)
        affichage.setStretch(0, 1)

        self.bouton_droite = habiller(QPushButton(), genre="menu")
        self.bouton_droite.setToolTip(
            "Capteurs à lire sur un second axe Y, à droite, avec sa propre échelle : "
            "par exemple une température avec une pression"
        )
        self.bouton_droite.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._menu_droite = QMenu(self.bouton_droite)
        self._menu_droite.setObjectName("cases")
        self._menu_droite.aboutToShow.connect(self._remplir_menu_droite)
        self.bouton_droite.setMenu(self._menu_droite)

        self.nom_graphe = QLineEdit()
        self.destination = QComboBox(toolTip="Configuration qui recevra le graphe")
        self.bouton_ajouter = habiller(QPushButton("Ajouter"), "ajouter", "")
        self.bouton_ajouter.clicked.connect(lambda: self.enregistrer_graphe())
        self.bouton_remplacer = habiller(QPushButton("Enregistrer la modification"), "", "doux")
        self.bouton_remplacer.clicked.connect(lambda: self.enregistrer_graphe(remplacer=True))

        aide = QLabel("Le graphe s'affiche directement. L'ajouter à une configuration est facultatif.")
        aide.setWordWrap(True)
        aide.setObjectName("aide")
        ajout = ligne(QLabel("Ajouter à"), self.destination, self.bouton_ajouter)
        ajout.setStretch(1, 1)
        axe = ligne(titre("Axe X"), self.axe_x)
        axe.setStretch(1, 1)
        nom = ligne(titre("Nom"), self.nom_graphe)
        self.destination.setMinimumContentsLength(8)
        self.destination.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )

        return colonne(
            QWidget(),
            aide,
            axe,
            titre("Axe Y"),
            self.liste_y,
            self.bouton_droite,
            affichage,
            nom,
            self.bouton_remplacer,
            ajout,
        )

    def _creer_panneau_graphes(self) -> QWidget:
        self.bouton_precedent = habiller(
            QPushButton("Précédent", toolTip="Graphe précédent (Alt + ←)"), "precedent"
        )
        self.bouton_precedent.setShortcut(QKeySequence("Alt+Left"))
        self.bouton_precedent.clicked.connect(lambda: self._defiler(-1))
        self.bouton_suivant = habiller(
            QPushButton("Suivant", toolTip="Graphe suivant (Alt + →)"), "suivant"
        )
        self.bouton_suivant.setLayoutDirection(Qt.LayoutDirection.RightToLeft)  # flèche à droite
        self.bouton_suivant.setShortcut(QKeySequence("Alt+Right"))
        self.bouton_suivant.clicked.connect(lambda: self._defiler(1))
        self.position = QLabel()
        self.navigation = (self.bouton_precedent, self.bouton_suivant, self.position)

        self.debut = ChoixLimite("Afficher de", "Début du fichier")
        self.fin = ChoixLimite("à", "Fin du fichier")
        self.debut.modifiee.connect(self._tracer)
        self.fin.modifiee.connect(self._tracer)

        actualiser = habiller(
            QPushButton("Actualiser", toolTip="Relire les CSV modifiés ou ajoutés (F5)"), "actualiser"
        )
        actualiser.setShortcut(QKeySequence("F5"))
        actualiser.clicked.connect(self.actualiser)
        self.auto = QCheckBox("Auto", toolTip="Actualiser dès qu'un CSV du dossier change")
        vue = habiller(QPushButton("Vue complète", toolTip="Annuler le zoom"), "vue")
        self.bouton_copier = habiller(QPushButton("Copier"), "copier")
        self.bouton_copier.setToolTip(
            "Copier l'image affichée, à coller dans PowerPoint. "
            "Ctrl + C copie seulement le graphe sous la souris."
        )
        self.bouton_copier.clicked.connect(lambda: self.copier())
        QShortcut(QKeySequence("Ctrl+C"), self).activated.connect(
            lambda: self.copier(self.graphes.graphe_sous_souris())
        )
        self.bouton_exporter = habiller(QPushButton("Exporter"), "exporter", "principal")
        menu = QMenu(self.bouton_exporter)
        self.action_exporter_config = menu.addAction("Tous les graphes de la configuration…")
        self.action_exporter_config.triggered.connect(lambda: self._exporter_config())
        self.action_exporter = menu.addAction("L'image affichée…")
        self.action_exporter.triggered.connect(lambda: self._exporter())
        self.bouton_exporter.setMenu(menu)

        self.graphes = ZoneGraphes()
        vue.clicked.connect(self.graphes.vue_complete)
        self.defilement = ZoneDefilante()
        self.defilement.setWidget(self.graphes)
        self.cadre_legende = QScrollArea(widgetResizable=True)
        self.cadre_legende.setFrameShape(QScrollArea.Shape.NoFrame)
        self.cadre_legende.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.cadre_legende.setWidget(self.graphes.legende)
        self.graphes.legende.a_regler.connect(self._modifier_courbes)
        self.bouton_courbes = habiller(QPushButton(), "modifier", "discret")
        self.bouton_courbes.setToolTip(
            "Choisir la couleur, l'épaisseur, le trait ou les points de certaines courbes"
        )
        self.bouton_courbes.clicked.connect(lambda: self._modifier_courbes())
        self.panneau_legende = colonne(QWidget(), self.cadre_legende, self.bouton_courbes)
        self.panneau_legende.layout().setContentsMargins(0, 0, 0, 0)
        self.message_vide = QLabel(alignment=Qt.AlignmentFlag.AlignCenter, wordWrap=True)
        self.message_vide.setObjectName("vide")

        self.origine = QComboBox()
        self.origine.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.origine.setToolTip(
            "Prendre ce temps d'intérêt comme temps 0 de chaque essai, pour les superposer"
        )
        self._proposer_origines([])
        self.origine.currentIndexChanged.connect(self._tracer)

        limites = ligne(self.debut, self.fin, QLabel("Recaler sur"), self.origine)
        limites.addStretch()
        actions = ligne(*self.navigation)
        actions.addStretch()
        for w in (self.auto, actualiser, vue, self.bouton_copier, self.bouton_exporter):
            actions.addWidget(w)

        panneau = QWidget()
        disposition = QVBoxLayout(panneau)
        disposition.setContentsMargins(6, 10, 10, 4)
        disposition.addLayout(actions)
        disposition.addLayout(limites)
        traces = ligne(self.defilement, self.panneau_legende)
        traces.setSpacing(0)
        traces.setStretch(0, 1)
        cadre = carte(traces, self.message_vide)
        cadre.layout().setContentsMargins(4, 4, 4, 4)
        disposition.addWidget(cadre, 1)
        return panneau

    # ---------------------------------------------------------------- dossier

    def _choisir_dossier(self) -> None:
        depart = str(self.dossier.dossier) if self.dossier else ""
        choix = QFileDialog.getExistingDirectory(self, "Dossier contenant les CSV", depart)
        if choix:
            self.ouvrir_dossier(Path(choix))

    def ouvrir_dossier(self, chemin: Path) -> None:
        try:
            dossier = DossierCsv(chemin)
        except OSError as e:
            QMessageBox.warning(self, "Dossier inaccessible", str(e))
            return
        self.dossier = dossier
        try:
            self.configurations = Configurations(chemin)
        except (OSError, ValueError) as e:
            self.configurations = None  # surtout ne pas écraser un fichier abîmé
            QMessageBox.warning(self, "Configurations indisponibles", str(e))
        try:
            self.groupes = Groupes(chemin)
        except (OSError, ValueError) as e:
            self.groupes = None
            QMessageBox.warning(self, "Groupes de fichiers indisponibles", str(e))
        crees = self._separer_fichiers()
        self._dernier_groupe = ""
        self._remplir_groupes()
        self.reglages.setValue("dossier", str(chemin))
        self.etiquette_dossier.setText(Path(chemin).name)
        self.etiquette_dossier.setToolTip(str(chemin))

        fichiers, compares, rouge, seuls = self._derniers_fichiers()
        self._rouge = tuple(rouge)
        self._styles = self._lire_styles().get(str(dossier.dossier), {})
        self._compares = [g for g in compares if self.groupes and g in self.groupes]
        self._seuls = [f for f in seuls if f in dossier.fichiers]
        self.liste_fichiers.remplir(dossier.fichiers, fichiers)
        self.debut.proposer(dossier.reperes)
        self.fin.proposer(dossier.reperes)
        self._proposer_origines(dossier.reperes)
        self.debut.definir(Limite())
        self.fin.definir(Limite())
        self._definir_origine(self.reglages.value("origine", "") or "")
        self._composer(Graphe())
        # Reprendre la dernière configuration utilisée, sinon la première.
        self._remplir_configs(self.reglages.value("configuration", ""))
        self.onglets.setCurrentIndex(0)
        self._charger_config()
        if crees:
            QMessageBox.information(
                self,
                "Configurations et fichiers séparés",
                "Une configuration ne contient plus que des graphes. Les listes de fichiers "
                "enregistrées avec elles sont maintenant des groupes de fichiers :\n"
                + "\n".join(crees),
            )

    def _separer_fichiers(self) -> list[str]:
        if self.configurations is None or self.groupes is None:
            return []
        try:
            return self.configurations.separer_fichiers(self.groupes)
        except OSError as e:
            QMessageBox.warning(self, "Enregistrement impossible", str(e))
            return []

    def _derniers_fichiers(self) -> tuple[list[str], list[str], list[str], list[str]]:
        """Fichiers cochés, groupes comparés, choix en rouge et fichiers comparés seuls.

        Tels qu'à la fermeture dans ce dossier.
        """
        try:
            dossier, fichiers, *suite = json.loads(self.reglages.value("fichiers", ""))
        except (TypeError, ValueError):
            return [], [], AUCUN_ROUGE, []
        if dossier != str(self.dossier.dossier):
            return [], [], AUCUN_ROUGE, []
        # Une version plus ancienne a pu enregistrer moins d'éléments.
        compares, rouge, seuls = [*suite, *[[], AUCUN_ROUGE, []][len(suite) :]]
        return fichiers, compares, rouge, seuls

    def _lire_styles(self) -> dict[str, dict[tuple, dict]]:
        """Courbes réglées à la main, par dossier."""
        try:
            tous = json.loads(self.reglages.value("styles", ""))
            return {d: {tuple(cle): s for cle, s in styles} for d, styles in tous.items()}
        except (AttributeError, TypeError, ValueError):
            return {}

    def _enregistrer_styles(self) -> None:
        tous = {**self._lire_styles(), str(self.dossier.dossier): self._styles}
        tous = {d: [[cle, s] for cle, s in styles.items()] for d, styles in tous.items() if styles}
        self.reglages.setValue("styles", json.dumps(tous))

    def _modifier_courbes(self, cles: Iterable[tuple] = ()) -> None:
        def tracer():
            self._enregistrer_styles()
            self._tracer()

        legende = self.graphes.legende
        EditionCourbes(self, self._styles, lambda: legende.entrees, tracer, cles).exec()

    def _proposer_origines(self, reperes: Iterable[str]) -> None:
        """Met à jour les repères proposés pour le recalage sans changer le choix en cours."""
        choisie = self.origine.currentData() or ""
        self.origine.blockSignals(True)
        self.origine.clear()
        self.origine.addItem("Aucun", "")
        for r in reperes:
            self.origine.addItem(r, r)
        self.origine.blockSignals(False)
        self._definir_origine(choisie)

    def _definir_origine(self, repere: str) -> None:
        self.origine.blockSignals(True)
        if self.origine.findData(repere) < 0:
            self.origine.addItem(f"{repere} (introuvable)", repere)
        self.origine.setCurrentIndex(self.origine.findData(repere))
        self.origine.blockSignals(False)

    def actualiser(self) -> None:
        """Relit les CSV du disque en gardant la sélection et le zoom."""
        if not self.dossier:
            return
        try:
            self.dossier.actualiser()
        except OSError as e:
            self.auto.setChecked(False)
            QMessageBox.warning(self, "Actualisation impossible", str(e))
            return
        self.liste_fichiers.remplir(self.dossier.fichiers, self.liste_fichiers.coches())
        self.debut.proposer(self.dossier.reperes)
        self.fin.proposer(self.dossier.reperes)
        self._proposer_origines(self.dossier.reperes)
        self._composer(self.graphe_compose(), self._graphe_modifie)
        nom = self.choix_config.currentText()
        self._remplir_configs(nom)
        self._remplir_graphes([e.text() for e in self.liste_graphes.selectedItems()])
        self._tracer()

    def _actualiser_si_besoin(self) -> None:
        try:
            if self.dossier and (self.dossier.a_change() or self.dossier.erreurs):
                self.actualiser()
        except OSError:
            pass  # dossier momentanément inaccessible (réseau) : nouvel essai plus tard

    # ------------------------------------------------------------------ tracé

    def _graphes_a_tracer(self) -> list[Graphe]:
        if self.onglets.currentIndex() == 1:
            graphe = self.graphe_compose()
            return [replace(graphe, nom="")] if graphe.y else []
        config = self._config()
        lignes = sorted(i.row() for i in self.liste_graphes.selectedIndexes())
        return [config.graphes[i] for i in lignes] if config else []

    def _ajuster_legende(self) -> None:
        """Largeur du plus long nom, sans dépasser le quart de la place."""
        legende = self.graphes.legende
        barre = 0
        if legende.minimumHeight() > self.defilement.height():
            barre = self.cadre_legende.verticalScrollBar().sizeHint().width()
        largeur = min(largeur_colonne(legende.entrees), self.defilement.parentWidget().width() // 4)
        reglees = sum(any(c in self._styles for c in e.cles) for e in legende.entrees)
        self.bouton_courbes.setText(
            f"Style des courbes ({reglees})…" if reglees else "Style des courbes…"
        )
        self.panneau_legende.setFixedWidth(
            max(largeur + barre, self.bouton_courbes.sizeHint().width())
        )

    def _redisposer(self) -> None:
        self._ajuster_legende()
        if self.defilement.isVisible() and self.graphes.a_redisposer():
            self._tracer()

    def _lire_donnees(self, graphes: list[Graphe], fichiers: list[str]):
        """Données utiles aux graphes, entre les limites et recalées, et fichiers sans repère."""
        origine = Limite(self.origine.currentData())
        donnees, sans_repere = {f: {} for f in fichiers}, []
        utiles = {c for g in graphes for c in (g.x, *g.y)}
        for f in fichiers:
            t0 = instant(self.debut.valeur(), f, self.dossier.reperes, -np.inf)
            t1 = instant(self.fin.valeur(), f, self.dossier.reperes, np.inf)
            zero = instant(origine, f, self.dossier.reperes, 0.0)
            if t0 is None or t1 is None or zero is None:
                sans_repere.append(f)
                continue
            # Un temps fixe se lit sur l'axe affiché, donc après recalage.
            t0 += zero if self.debut.valeur().repere == FIXE else 0
            t1 += zero if self.fin.valeur().repere == FIXE else 0
            colonnes = self.dossier.charger(f)
            if colonnes:
                garder = (colonnes[TEMPS] >= t0) & (colonnes[TEMPS] <= t1)
                donnees[f] = {c: v[garder] for c, v in colonnes.items() if c in utiles}
                if TEMPS in donnees[f]:
                    donnees[f][TEMPS] = donnees[f][TEMPS] - zero
        return donnees, sans_repere

    def _habillage(self) -> dict:
        """Ce qui change l'aspect des graphes sans changer leur liste."""
        origine = self.origine.currentData()
        genre, nom = self._rouge
        groupes = {}
        for g in self._compares:
            for f in self.groupes[g]:
                groupes.setdefault(f, g)  # dans deux groupes : le premier compte
        return {
            "limites": (self.debut.valeur(), self.fin.valeur(), origine),
            "titre_temps": f"Temps depuis {origine} (s)" if origine else TEMPS,
            "groupes": groupes or None,
            "seuls": self._seuls if groupes else [],
            "rouges": self._fichiers_rouges(),
            "styles": self._styles,
            "nom_rouge": nom if genre == GROUPE else nom.rsplit(".", 1)[0],
        }

    def _tracer(self) -> None:
        graphes = self._graphes_a_tracer()
        fichiers = self.liste_fichiers.coches()
        donnees, sans_repere = {}, []
        self._remplir_rouge(fichiers)
        if self.dossier:
            self.reglages.setValue(
                "fichiers",
                json.dumps(
                    [str(self.dossier.dossier), fichiers, self._compares, self._rouge, self._seuls]
                ),
            )
            self.reglages.setValue("origine", self.origine.currentData())
        if self.dossier and fichiers:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                donnees, sans_repere = self._lire_donnees(graphes, fichiers)
            finally:
                QApplication.restoreOverrideCursor()
        # Les couleurs dépendent de tous les fichiers cochés, même sans repère.
        manquants = self.graphes.tracer(graphes, fichiers, donnees, **self._habillage())
        prefixes = tuple(f"{f} / " for f in sans_repere)
        manquants = [m for m in manquants if not m.startswith(prefixes)]
        self._annoter_listes(fichiers)
        self._maj_boutons()

        config = self._config()
        pret = bool(fichiers and graphes) and not self.graphes.vide
        self.bouton_copier.setEnabled(pret)
        self.action_exporter.setEnabled(pret)
        self.action_exporter_config.setEnabled(bool(fichiers and config and config.graphes))
        self.defilement.setVisible(pret)
        self.panneau_legende.setVisible(pret and bool(self.graphes.legende.entrees))
        self._ajuster_legende()
        self.message_vide.setVisible(not pret)
        self.message_vide.setText(self._consigne(fichiers))
        self._afficher_etat(sans_repere, manquants)

    def _consigne(self, fichiers: list[str]) -> str:
        if not self.dossier:
            return "Choisissez le dossier qui contient vos fichiers CSV."
        if not self.dossier.fichiers:
            return "Ce dossier ne contient aucun fichier CSV."
        if self.onglets.currentIndex() == 1:
            if not self.liste_y.coches():
                return "Cochez un ou plusieurs capteurs pour l'axe Y."
        elif not self._config():
            return "Créez une configuration avec « Nouvelle… », puis ajoutez-y des graphes."
        elif not self._config().graphes:
            return "Cette configuration est vide : créez un graphe par capteur, ou composez-en un avec « Ajouter… »."
        elif not self.liste_graphes.selectedItems():
            return "Choisissez un ou plusieurs graphes dans la liste."
        if not fichiers:
            return "Cochez un ou plusieurs fichiers, ou choisissez un groupe."
        return "Aucune donnée à tracer pour ces capteurs dans les fichiers cochés."

    def _annoter_listes(self, fichiers: list[str]) -> None:
        if not self.dossier:
            return
        self.liste_fichiers.annoter(
            {f: f"Lecture impossible : {e}" for f, e in self.dossier.erreurs.items()},
            self._fichiers_rouges(),
        )
        choisis = [self.dossier.capteurs_par_fichier[f] for f in fichiers]
        absents = {
            c: "Absent des fichiers cochés"
            for c in self.dossier.capteurs
            if choisis and not any(c in capteurs for capteurs in choisis)
        }
        self.liste_y.annoter(absents)
        config = self._config()
        self.liste_graphes.blockSignals(True)
        for i, g in enumerate(config.graphes if config else []):
            vide = bool(choisis) and not any(
                (g.x == TEMPS or g.x in capteurs) and any(y in capteurs for y in g.y)
                for capteurs in choisis
            )
            element = self.liste_graphes.item(i)
            element.setData(SANS_DONNEES, vide)
            element.setData(Qt.ItemDataRole.ForegroundRole, Qt.GlobalColor.gray if vide else None)
        self.liste_graphes.blockSignals(False)

    def _afficher_etat(self, sans_repere: list[str], manquants: list[str]) -> None:
        def resume(elements: list[str]) -> str:
            suite = f" et {len(elements) - 3} autres" if len(elements) > 3 else ""
            return ", ".join(elements[:3]) + suite

        messages = []
        if self.dossier and self.dossier.erreurs:
            messages.append("Lecture impossible : " + resume(list(self.dossier.erreurs)))
        if self.dossier:
            messages += [f"{f} : {e}" for f, e in self.dossier.erreurs_reperes.items()]
        if sans_repere:
            messages.append("Temps d'intérêt non défini pour " + resume(sans_repere))
        if manquants:
            messages.append("Pas de données pour " + resume(manquants))
        self.statusBar().showMessage(
            ".  ".join(messages)
            or "Molette : zoom, glisser : déplacer, clic droit + glisser : étirer un axe."
        )

    def _maj_boutons(self) -> None:
        config, modifiable = self._config_enregistree(), self.configurations is not None
        nb = len(self.liste_graphes.selectedItems())
        self.bouton_memoriser.setEnabled(config is not None)
        self.bouton_dupliquer.setEnabled(modifiable and self._config() is not None)
        self.bouton_supprimer_config.setEnabled(config is not None)
        self.bouton_modifier.setEnabled(config is not None and nb == 1)
        self.bouton_par_capteur.setEnabled(
            modifiable and bool(self.dossier.capteurs)
        )
        self.bouton_retirer.setEnabled(config is not None and nb > 0)
        self._maj_groupes()
        self._maj_navigation()
        compose = self.graphe_compose()
        self.nom_graphe.setPlaceholderText(self._nom_par_defaut(compose))
        self.bouton_droite.setText("Axe Y de droite : " + (", ".join(compose.droite) or "aucun"))
        self.bouton_droite.setEnabled(len(compose.y) > 1)
        self.bouton_ajouter.setEnabled(modifiable and bool(compose.y))
        self.bouton_remplacer.setEnabled(bool(compose.y))
        self.bouton_remplacer.setVisible(self._graphe_modifie is not None)

    # ------------------------------------------------------------- défilement

    def _voisin(self, sens: int) -> int | None:
        """Ligne du graphe suivant (1) ou précédent (-1) qui a des données, None s'il n'y en a pas."""
        lignes = [i.row() for i in self.liste_graphes.selectedIndexes()]
        nb = self.liste_graphes.count()
        if sens > 0:
            candidats = range(max(lignes, default=-1) + 1, nb)
        else:
            candidats = range(min(lignes, default=0) - 1, -1, -1)
        return next((i for i in candidats if not self.liste_graphes.item(i).data(SANS_DONNEES)), None)

    def _defiler(self, sens: int) -> None:
        cible = self._voisin(sens)
        if cible is not None:
            self.liste_graphes.setCurrentRow(
                cible, QItemSelectionModel.SelectionFlag.ClearAndSelect
            )

    def _maj_navigation(self) -> None:
        for w in self.navigation:
            w.setVisible(self.onglets.currentIndex() == 0)
        self.bouton_precedent.setEnabled(self._voisin(-1) is not None)
        self.bouton_suivant.setEnabled(self._voisin(1) is not None)
        lignes = [i.row() + 1 for i in self.liste_graphes.selectedIndexes()]
        nb = self.liste_graphes.count()
        if len(lignes) == 1:
            self.position.setText(f"{lignes[0]} / {nb}")
        else:
            self.position.setText(f"{len(lignes)} graphes" if lignes else "")

    # ---------------------------------------------------- groupes de fichiers

    def _groupe_actuel(self) -> str:
        """Nom du groupe qui correspond exactement aux fichiers cochés, sinon vide."""
        coches = set(self.liste_fichiers.coches())
        if not self.groupes or not coches or self._compares:
            return ""
        presents = set(self.dossier.fichiers)
        noms = [n for n in self.groupes.noms if set(self.groupes[n]) & presents == coches]
        return self._dernier_groupe if self._dernier_groupe in noms else next(iter(noms), "")

    def _remplir_groupes(self) -> None:
        self.choix_groupe.clear()
        self.choix_groupe.addItems(self.groupes.noms if self.groupes else [])

    def _maj_groupes(self) -> None:
        actuel = self._groupe_actuel()
        self.choix_groupe.setCurrentIndex(self.choix_groupe.findText(actuel) if actuel else -1)
        self.choix_groupe.setPlaceholderText(
            "Comparaison : " + ", ".join(self._comparaison())
            if self._compares
            else "Choisir un groupe de fichiers"
        )
        self.choix_groupe.setEnabled(self.choix_groupe.count() > 0)
        self.bouton_comparer.setEnabled(bool(self.dossier) and len(self.dossier.fichiers) > 1)
        self.bouton_groupe.setEnabled(
            self.groupes is not None and bool(self.liste_fichiers.coches())
        )
        self.bouton_supprimer_groupe.setEnabled(bool(actuel))

    def _comparaison(self) -> list[str]:
        """Noms des groupes comparés et des fichiers seuls face à eux ; vide sans groupe."""
        return self._compares + [sans_extension(f) for f in self._seuls] if self._compares else []

    def _choisir_comparaison(self) -> None:
        # Repartir de la comparaison affichée, mais pas d'une ancienne que l'on a quittée.
        seuls = self._seuls
        if not self._compares and set(seuls) != set(self.liste_fichiers.coches()):
            seuls = []
        groupes = self.groupes.noms if self.groupes else []
        choix = ChoixComparaison(self, groupes, self.dossier.fichiers, self._compares, seuls)
        if choix.exec():
            self.comparer(choix.groupes.coches(), choix.fichiers.coches())

    def comparer(self, groupes: list[str], seuls: Iterable[str] = ()) -> None:
        """Coche ces groupes et ces fichiers, avec une famille de couleurs par élément.

        Sans groupe, ou avec un groupe et rien d'autre, chaque fichier a simplement sa couleur.
        """
        self._seuls = list(seuls)
        self._compares = groupes if len(groupes) + len(self._seuls) > 1 else []
        self._cocher_fichiers([*(f for g in groupes for f in self.groupes[g]), *self._seuls])

    def _choisir_groupe(self) -> None:
        self._dernier_groupe = self.choix_groupe.currentText()
        self._compares, self._seuls = [], []
        self._cocher_fichiers(self.groupes[self._dernier_groupe])

    def _cocher_fichiers(self, fichiers: list[str]) -> None:
        self.liste_fichiers.remplir(self.dossier.fichiers, fichiers)
        self._tracer()
        introuvables = [f for f in fichiers if f not in self.dossier.fichiers]
        if introuvables:
            QMessageBox.warning(
                self,
                "Groupe incomplet",
                "Fichiers introuvables dans le dossier :\n" + "\n".join(introuvables),
            )

    def _remplir_rouge(self, fichiers: list[str]) -> None:
        """Propose les fichiers cochés et les groupes qui en contiennent une partie."""
        coches = set(fichiers)
        choix = [("Aucun", AUCUN_ROUGE)]
        if len(coches) > 1:
            for g in self.groupes.noms if self.groupes else []:
                if 0 < len(coches & set(self.groupes[g])) < len(coches):
                    choix.append((f"Groupe {g}", (GROUPE, g)))
            choix += [(f, (FICHIER, f)) for f in fichiers]
        if self._rouge not in [c for _, c in choix]:
            choix.append((f"{self._rouge[1]} (sans effet ici)", self._rouge))
        liste = self.choix_rouge
        liste.blockSignals(True)
        if [liste.itemText(i) for i in range(liste.count())] != [t for t, _ in choix]:
            liste.clear()
            for texte, valeur in choix:
                liste.addItem(texte, valeur)
        liste.setCurrentIndex([c for _, c in choix].index(self._rouge))
        liste.setEnabled(len(choix) > 1)
        liste.blockSignals(False)

    def _fichiers_rouges(self) -> frozenset[str]:
        """Fichiers cochés à tracer en rouge ; aucun s'il ne reste rien à quoi les comparer."""
        genre, nom = self._rouge
        coches = set(self.liste_fichiers.coches())
        if genre == GROUPE:
            choisis = set(self.groupes[nom]) if self.groupes and nom in self.groupes else set()
        else:
            choisis = {nom}
        rouges = coches & choisis
        return frozenset(rouges if rouges != coches else ())

    def mettre_en_rouge(self, genre: str = "", nom: str = "") -> None:
        """Met en avant un fichier ou un groupe, ou rien sans argument."""
        self._rouge = (genre, nom)
        self._tracer()

    def _menu_fichier(self, position) -> None:
        liste = self.liste_fichiers.liste
        element = liste.itemAt(position)
        if element:
            menu = QMenu(liste)
            deja = self._rouge == (FICHIER, element.text())
            action = menu.addAction("Ne plus mettre en rouge" if deja else "Mettre en rouge")
            if menu.exec(liste.viewport().mapToGlobal(position)) is action:
                self._basculer_rouge(element)

    def _basculer_rouge(self, element: QListWidgetItem) -> None:
        if self._rouge == (FICHIER, element.text()):
            self.mettre_en_rouge()
            return
        self._rouge = (FICHIER, element.text())
        if element.checkState() == Qt.CheckState.Checked:
            self._tracer()
        else:
            element.setCheckState(Qt.CheckState.Checked)  # retrace aussi

    def _demander_groupe(self) -> None:
        noms = self.groupes.noms
        propose = self._groupe_actuel() or self._dernier_groupe
        nom, valide = QInputDialog.getItem(
            self,
            "Enregistrer le groupe de fichiers",
            "Nouveau nom, ou groupe existant à mettre à jour :",
            ["", *noms],
            noms.index(propose) + 1 if propose in noms else 0,
            True,
        )
        nom = nom.strip()
        if not valide or not nom:
            return
        nb = len(self.liste_fichiers.coches())
        if nom in self.groupes and not self._confirmer(
            f"Remplacer les fichiers du groupe « {nom} » par les {nb} fichiers cochés ?"
        ):
            return
        self.enregistrer_groupe(nom)

    def enregistrer_groupe(self, nom: str) -> None:
        fichiers = self.liste_fichiers.coches()
        try:
            self.groupes.enregistrer(nom, fichiers)
        except OSError as e:
            QMessageBox.warning(self, "Enregistrement impossible", str(e))
            return
        self._dernier_groupe = nom
        self._remplir_groupes()
        self._tracer()
        self.statusBar().showMessage(f"Groupe « {nom} » enregistré ({len(fichiers)} fichiers).", 5000)

    def _supprimer_groupe(self) -> None:
        nom = self._groupe_actuel()
        if not self._confirmer(
            f"Supprimer le groupe « {nom} » ? Les CSV ne sont pas touchés."
        ):
            return
        try:
            self.groupes.supprimer(nom)
        except OSError as e:
            QMessageBox.warning(self, "Suppression impossible", str(e))
            return
        self._dernier_groupe = ""
        self._remplir_groupes()
        self._maj_groupes()

    # --------------------------------------------------------- configurations

    def _config_enregistree(self) -> Configuration | None:
        nom = self.choix_config.currentText()
        if self.configurations and nom in self.configurations:
            return self.configurations[nom]
        return None

    def _config(self) -> Configuration | None:
        """Configuration affichée : enregistrée, ou celle construite avec tous les capteurs."""
        config = self._config_enregistree()
        if config is None and self.choix_config.currentText() == CONFIG_AUTO:
            return Configuration([Graphe(c, y=[c]) for c in self.dossier.capteurs])
        return config

    def _remplir_configs(self, choisie: str) -> None:
        noms = self.configurations.noms if self.configurations else []
        self.choix_config.blockSignals(True)
        self.choix_config.clear()
        self.choix_config.addItems(noms)
        if self.dossier.capteurs and CONFIG_AUTO not in noms:
            self.choix_config.addItem(CONFIG_AUTO)
        index = max(0, self.choix_config.findText(choisie))
        self.choix_config.setCurrentIndex(index if self.choix_config.count() else -1)
        self.choix_config.blockSignals(False)
        self.destination.clear()
        self.destination.addItems(noms)
        self.destination.addItem(NOUVELLE_CONFIG)
        self._proposer_destination()

    def _proposer_destination(self) -> None:
        """Par défaut, ajouter à la configuration affichée ; sinon à une nouvelle."""
        index = self.choix_config.currentIndex() if self._config_enregistree() else -1
        self.destination.setCurrentIndex(index if index >= 0 else self.destination.count() - 1)

    def _remplir_graphes(self, choisis: Iterable[str]) -> None:
        choisis = set(choisis)
        self.liste_graphes.blockSignals(True)
        self.liste_graphes.clear()
        for g in self._config().graphes if self._config() else []:
            element = QListWidgetItem(g.nom)
            droite = f"\naxe de droite : {', '.join(g.droite)}" if g.droite else ""
            element.setToolTip(f"{', '.join(g.y)}\nen fonction de {g.x}{droite}")
            self.liste_graphes.addItem(element)
            if g.nom in choisis:
                self.liste_graphes.setCurrentItem(element, QItemSelectionModel.SelectionFlag.Select)
        self.liste_graphes.blockSignals(False)

    def _charger_config(self) -> None:
        """Affiche la configuration choisie, en commençant par son premier graphe."""
        config = self._config()
        self._graphe_modifie = None
        self._remplir_graphes([g.nom for g in config.graphes[:1]] if config else [])
        self._proposer_destination()
        if config:
            self.reglages.setValue("configuration", self.choix_config.currentText())
        if self._config_enregistree():  # l'automatique garde les limites en cours
            self.debut.definir(config.debut)
            self.fin.definir(config.fin)
            if config.origine is not None:
                self._definir_origine(config.origine)
        self._tracer()

    def _ecrire_config(self, nom: str, config: Configuration) -> bool:
        try:
            self.configurations.enregistrer(nom, config)
        except OSError as e:
            QMessageBox.warning(self, "Enregistrement impossible", str(e))
            return False
        return True

    def _demander_nouvelle_config(self, graphes: Iterable[Graphe] = ()) -> bool:
        if not self.configurations:
            return False
        nom, valide = QInputDialog.getText(
            self, "Nouvelle configuration", "Nom de la configuration :"
        )
        nom = nom.strip()
        if not valide or not nom:
            return False
        if nom in self.configurations or nom == CONFIG_AUTO:
            QMessageBox.warning(self, "Nom déjà utilisé", f"« {nom} » existe déjà.")
            return False
        return self.creer_config(nom, graphes)

    def creer_config(self, nom: str, graphes: Iterable[Graphe] = ()) -> bool:
        """Configuration avec ces graphes et les limites de temps actuelles."""
        affiches = [e.text() for e in self.liste_graphes.selectedItems()]
        config = Configuration(
            list(graphes), self.debut.valeur(), self.fin.valeur(), self.origine.currentData()
        )
        if not self._ecrire_config(nom, config):
            return False
        self._remplir_configs(nom)
        self._remplir_graphes(affiches)
        self.reglages.setValue("configuration", nom)
        self._tracer()
        return True

    def memoriser_config(self) -> None:
        nom = self.choix_config.currentText()
        config = replace(
            self._config(),
            debut=self.debut.valeur(),
            fin=self.fin.valeur(),
            origine=self.origine.currentData(),
        )
        if self._ecrire_config(nom, config):
            self.statusBar().showMessage(f"Limites de temps et recalage enregistrés dans « {nom} ».", 5000)

    def _supprimer_config(self) -> None:
        nom = self.choix_config.currentText()
        if self._confirmer(
            f"Supprimer la configuration « {nom} » et ses graphes ? Les CSV ne sont pas touchés."
        ):
            try:
                self.configurations.supprimer(nom)
            except OSError as e:
                QMessageBox.warning(self, "Suppression impossible", str(e))
                return
            self._remplir_configs("")
            self._charger_config()

    # ------------------------------------------------- graphes d'une configuration

    def graphe_compose(self) -> Graphe:
        """Le graphe décrit par l'onglet « Composer »."""
        return Graphe(
            nom=self.nom_graphe.text().strip(),
            x=self.axe_x.itemText(self.axe_x.currentIndex()) or TEMPS,
            y=self.liste_y.coches(),
            disposition=self.disposition_graphes.currentData(),
            points=self.points.isChecked(),
            droite=[c for c in self.liste_y.coches() if c in self._droite],
        )

    def _remplir_menu_droite(self) -> None:
        self._menu_droite.clear()
        for capteur in self.liste_y.coches():
            action = self._menu_droite.addAction(capteur.replace("&", "&&"))
            action.setCheckable(True)
            action.setChecked(capteur in self._droite)
            action.toggled.connect(lambda oui, c=capteur: self.mettre_a_droite(c, oui))

    def mettre_a_droite(self, capteur: str, oui: bool = True) -> None:
        """Lit ce capteur sur l'axe de droite. Il faut alors une figure commune."""
        self._droite = self._droite | {capteur} if oui else self._droite - {capteur}
        if oui and self.disposition_graphes.currentData() == PAR_CAPTEUR:
            self.disposition_graphes.blockSignals(True)
            self.disposition_graphes.setCurrentIndex(self.disposition_graphes.findData(SUPERPOSE))
            self.disposition_graphes.blockSignals(False)
        self._tracer()

    @staticmethod
    def _nom_par_defaut(graphe: Graphe) -> str:
        if not graphe.y:
            return ""
        nom = ", ".join(graphe.y)
        return nom if graphe.x == TEMPS else f"{nom} / {graphe.x}"

    def _composer(self, graphe: Graphe, modifie: str | None = None) -> None:
        """Remplit l'onglet « Composer ». `modifie` : nom du graphe existant à remplacer."""
        self._graphe_modifie = modifie
        capteurs = self.dossier.capteurs
        self.nom_graphe.setText(graphe.nom)
        self.liste_y.remplir(capteurs, graphe.y)
        self._droite = set(graphe.droite)
        for widget in (self.axe_x, self.disposition_graphes, self.points):
            widget.blockSignals(True)
        self.axe_x.clear()
        self.axe_x.addItems([TEMPS, *capteurs])
        self.axe_x.setCurrentIndex(max(0, self.axe_x.findText(graphe.x)))
        self.disposition_graphes.setCurrentIndex(
            max(0, self.disposition_graphes.findData(graphe.disposition))
        )
        self.points.setChecked(graphe.points)
        for widget in (self.axe_x, self.disposition_graphes, self.points):
            widget.blockSignals(False)

    def _nouveau_graphe(self) -> None:
        if self.dossier:
            self._composer(Graphe())
            self.onglets.setCurrentIndex(1)

    def _modifier_graphe(self) -> None:
        lignes = self.liste_graphes.selectedIndexes()
        if len(lignes) != 1 or not self._config_enregistree():
            return
        graphe = self._config().graphes[lignes[0].row()]
        absents = [c for c in (graphe.x, *graphe.y) if c not in (TEMPS, *self.dossier.capteurs)]
        if absents:
            # Enregistrer depuis « Composer » ferait perdre ces capteurs.
            QMessageBox.warning(
                self,
                "Modification impossible",
                "Capteurs introuvables dans ce dossier :\n" + "\n".join(absents),
            )
            return
        self._composer(graphe, graphe.nom)
        self.onglets.setCurrentIndex(1)

    def enregistrer_graphe(self, remplacer: bool = False) -> None:
        """Ajoute le graphe composé à la configuration choisie, ou remplace celui qu'on modifie."""
        if remplacer:
            nom_config = self.choix_config.currentText()
        elif self.destination.currentIndex() < self.destination.count() - 1:
            nom_config = self.destination.currentText()
        elif self._demander_nouvelle_config():
            nom_config = self.choix_config.currentText()
        else:
            return
        config = self.configurations[nom_config]
        graphe = self.graphe_compose()
        graphe.nom = graphe.nom or self._nom_par_defaut(graphe)
        ancien = self._graphe_modifie if remplacer else None
        if any(g.nom == graphe.nom != ancien for g in config.graphes):
            QMessageBox.warning(
                self,
                "Nom déjà utilisé",
                f"« {nom_config} » contient déjà un graphe « {graphe.nom} ». "
                "Donnez un autre nom.",
            )
            return
        if remplacer:
            graphes = [graphe if g.nom == ancien else g for g in config.graphes]
        else:
            graphes = [*config.graphes, graphe]
        if self._ecrire_config(nom_config, replace(config, graphes=graphes)):
            self._composer(Graphe())
            self._remplir_configs(nom_config)
            self.reglages.setValue("configuration", nom_config)
            self._remplir_graphes([graphe.nom])
            self.onglets.setCurrentIndex(0)

    def _capteurs_disponibles(self) -> list[str]:
        """Capteurs présents dans au moins un des fichiers cochés (ou du dossier si aucun)."""
        fichiers = self.liste_fichiers.coches() or self.dossier.fichiers
        presents = {c for f in fichiers for c in self.dossier.capteurs_par_fichier[f]}
        return [c for c in self.dossier.capteurs if c in presents]

    def _creer_serie(self) -> None:
        if not self._config_enregistree() and not self._demander_nouvelle_config():
            return
        choix = ChoixCapteurs(self, self._capteurs_disponibles(), self._config().graphes)
        if choix.exec():
            self.ajouter_serie(choix.liste.coches(), choix.x(), choix.points.isChecked())

    def ajouter_serie(self, capteurs: list[str], x: str = TEMPS, points: bool = False) -> None:
        """Ajoute à la configuration un graphe par capteur, tous en fonction de x."""
        config = self._config()
        noms = {g.nom for g in config.graphes}
        nouveaux = []
        for capteur in capteurs:
            graphe = Graphe(x=x, y=[capteur], points=points)
            base = nom = self._nom_par_defaut(graphe)
            n = 2
            while nom in noms:
                nom, n = f"{base} ({n})", n + 1
            graphe.nom = nom
            noms.add(nom)
            nouveaux.append(graphe)
        graphes = [*config.graphes, *nouveaux]
        if self._ecrire_config(self.choix_config.currentText(), replace(config, graphes=graphes)):
            self._remplir_graphes([g.nom for g in nouveaux[:1]])
            self._tracer()

    def _retirer_graphes(self) -> None:
        noms = [e.text() for e in self.liste_graphes.selectedItems()]
        if not self._confirmer("Retirer de la configuration :\n" + "\n".join(noms)):
            return
        config = self._config()
        graphes = [g for g in config.graphes if g.nom not in noms]
        if self._ecrire_config(self.choix_config.currentText(), replace(config, graphes=graphes)):
            self._remplir_graphes([g.nom for g in graphes[:1]])
            self._tracer()

    # -------------------------------------------------------- copie et export

    def copier(self, nom: str | None = None) -> None:
        """Met dans le presse-papiers le graphe nommé, ou tout ce qui est affiché."""
        if self.defilement.isHidden():
            return
        QApplication.clipboard().setImage(self.graphes.image(nom))
        quoi = f"Graphe « {nom} » copié" if nom else "Image copiée"
        self.statusBar().showMessage(f"{quoi} : Ctrl + V pour coller dans PowerPoint ou Word.", 5000)

    def _exporter_config(self) -> None:
        choix = QFileDialog.getExistingDirectory(
            self, "Dossier d'export", self.reglages.value("export", "")
        )
        if not choix:
            return
        self.reglages.setValue("export", choix)
        try:
            dossier, nb, sans_donnees = self.exporter_config(Path(choix))
        except OSError as e:
            QMessageBox.warning(self, "Export impossible", str(e))
            return
        texte = f"{nb} graphes enregistrés dans :\n{dossier}"
        if sans_donnees:
            texte += "\n\nSans données dans les fichiers cochés, non exportés :\n"
            texte += "\n".join(sans_donnees)
        message = QMessageBox(QMessageBox.Icon.Information, "Export", texte, parent=self)
        ouvrir = message.addButton("Ouvrir le dossier", QMessageBox.ButtonRole.ActionRole)
        message.addButton(QMessageBox.StandardButton.Close).setText("Fermer")
        message.exec()
        if message.clickedButton() is ouvrir:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(dossier)))

    def exporter_config(self, parent: Path) -> tuple[Path, int, list[str]]:
        """Une image par graphe de la configuration, dans un nouveau sous-dossier.

        Renvoie ce sous-dossier, le nombre d'images et les graphes sans données.
        """
        graphes, fichiers = self._config().graphes, self.liste_fichiers.coches()
        groupe = " + ".join(self._comparaison()) or self._groupe_actuel() or f"{len(fichiers)} fichiers"
        base = nom_de_fichier(f"{self.choix_config.currentText()} - {groupe}")
        dossier, n = parent / base, 2
        while dossier.exists():  # ne jamais écraser un export précédent
            dossier, n = parent / f"{base} ({n})", n + 1
        dossier.mkdir(parents=True)

        zone = ZoneGraphes()
        zone.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        zone.reprendre_couleurs(self.graphes)
        zone.show()
        avancement = QProgressDialog("Export des graphes…", "Annuler", 0, len(graphes), self)
        avancement.setWindowModality(Qt.WindowModality.WindowModal)
        self._minuterie.stop()  # pas de relecture des CSV pendant l'export
        nb, sans_donnees = 0, []
        chiffres = len(str(len(graphes)))
        largeur, hauteur = TAILLE_EXPORT
        try:
            for i, graphe in enumerate(graphes):
                avancement.setValue(i)
                if avancement.wasCanceled():
                    break
                donnees, _ = self._lire_donnees([graphe], fichiers)
                zone.tracer([graphe], fichiers, donnees, **self._habillage())
                if zone.vide:
                    sans_donnees.append(graphe.nom)
                    continue
                h = max(hauteur, zone.nb_cadres * hauteur // 2)
                zone.resize(largeur - zone.largeur_legende(largeur, h), h)
                QApplication.processEvents()  # mise en page avant l'image
                nom = f"{i + 1:0{chiffres}d} - {nom_de_fichier(graphe.nom)}.png"
                zone.exporter_png(str(dossier / nom))
                nb += 1
        finally:
            avancement.close()
            zone.close()
            if self.auto.isChecked():
                self._minuterie.start()
        return dossier, nb, sans_donnees

    # ----------------------------------------------------------------- divers

    def _confirmer(self, question: str) -> bool:
        reponse = QMessageBox.question(self, "Confirmation", question)
        return reponse == QMessageBox.StandardButton.Yes

    def _exporter(self) -> None:
        chemin, _ = QFileDialog.getSaveFileName(
            self, "Exporter les graphes", "graphes.png", "Image PNG (*.png)"
        )
        if chemin:
            try:
                self.graphes.exporter_png(chemin)
            except OSError as e:
                QMessageBox.warning(self, "Export impossible", str(e))

    def closeEvent(self, evenement) -> None:
        self.reglages.setValue("geometrie", self.saveGeometry())
        self.reglages.setValue("separateur", self.separateur.saveState())
        super().closeEvent(evenement)
