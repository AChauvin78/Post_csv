"""Fenêtre principale : choix à gauche, graphes à droite."""

import json
import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import numpy as np
from PySide6.QtCore import QItemSelectionModel, QSettings, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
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
    QStackedWidget,
    QTabBar,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .calculs import VALEURS, lisser, rassembler, valeurs_cles
from .capteurs import EditionCalcules, ReglageLissage
from .configurations import (
    PAR_CAPTEUR,
    PAR_FICHIER,
    PAR_ESSAI,
    PAR_GROUPE,
    SUPERPOSE,
    CapteursCalcules,
    Configuration,
    Configurations,
    Graphe,
    Groupes,
    Histogramme,
)
from .donnees import TEMPS, DossierCsv
from .edition import EditionCourbes
from .graphes import (
    AUTRES,
    BANDE_ET_COURBES,
    BANDE_SEULE,
    ZoneGraphes,
    bande_possible,
    sans_extension,
)
from .histogramme import Ligne, Tableau, ZoneHistogrammes, ecrire_excel, tableau
from .legende import largeur_colonne
from .reperes import EXTREMITE, FIXE, Limite, instant
from .style import ROUGE, habiller, icone, nuance
from .widgets import (
    BoutonMenu,
    ListeACocher,
    ZoneDefilante,
    carte,
    colonne,
    etirer,
    ligne,
    liste_cherchable,
    ouvrir,
    titre,
)

CHEMIN_MAX = 245  # caractères, avec une marge pour l'extension et le numéro
PERIODE_AUTO_MS = 2000
# Configurations toujours proposées, jamais enregistrées.
CONFIG_AUTO = "Tous les capteurs selon le temps"
CONFIG_AUTO_HISTOGRAMMES = "Tous les capteurs, moyenne par essai"
NOUVELLE_CONFIG = "Nouvelle configuration…"
TAILLE_EXPORT = (1280, 720)  # format 16/9 d'une diapositive
COURBES, HISTOGRAMME = 0, 1  # onglets généraux
GROUPE, FICHIER = "groupe", "fichier"
AUCUN_ROUGE = ("", "")
SANS_DONNEES = Qt.ItemDataRole.UserRole  # graphe sans capteur dans les fichiers cochés


def nom_de_fichier(texte: str, longueur: int = 100) -> str:
    """Retire les caractères interdits par Windows : « m3/h » devient « m3-h »."""
    nom = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", texte)
    return nom[: min(100, max(20, longueur))].strip(" .") or "sans nom"


def choix_axe_x() -> QComboBox:
    return liste_cherchable("Temps ou n'importe quel capteur. On peut taper pour chercher.")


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
        boutons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        boutons.accepted.connect(self.accept)
        boutons.rejected.connect(self.reject)
        self.creer = boutons.button(QDialogButtonBox.StandardButton.Ok)
        boutons.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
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


@dataclass
class Etat:
    """Ce qu'un onglet général retrouve quand on y revient."""

    config: str
    choisis: list[str]
    limites: tuple[Limite, Limite, str]
    composer: bool
    nom: str
    modifie: str | None


class FenetrePrincipale(QMainWindow):
    def __init__(self, dossier: Path | None, reglages: QSettings):
        super().__init__()
        self.reglages = reglages
        self.dossier: DossierCsv | None = None
        # Une par onglet général : graphes, puis histogrammes.
        self._toutes_configurations: list[Configurations | None] = [None, None]
        self._mode_affiche = COURBES
        self._etats: dict[int, Etat] = {}
        # Onglet quitté avec « Voir en… » et capteurs qui y étaient affichés, pour y revenir.
        self._depart: tuple[int, set[str]] | None = None
        self.groupes: Groupes | None = None
        self._dernier_groupe = ""  # proposé pour une mise à jour
        self._compares: list[str] = []  # groupes comparés, une famille de couleurs chacun
        self._styles: dict[tuple, dict] = {}  # courbes réglées à la main
        self.calcules: CapteursCalcules | None = None
        self._lissages: dict[str, float] = {}  # {capteur: durée en secondes}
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
        contenu = QWidget()
        disposition = QVBoxLayout(contenu)
        disposition.setContentsMargins(0, 0, 0, 0)
        disposition.setSpacing(0)
        disposition.addLayout(self._creer_barre())
        disposition.addWidget(separateur, 1)
        self.setCentralWidget(contenu)
        self._nommer_selon_mode()
        self.onglets.currentChanged.connect(self._tracer)
        self.mode.currentChanged.connect(self._changer_mode)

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

    @property
    def configurations(self) -> Configurations | None:
        """Celles de l'onglet général affiché."""
        return self._toutes_configurations[self._mode_affiche]

    @property
    def _histogramme(self) -> bool:
        return self._mode_affiche == HISTOGRAMME

    @property
    def _config_auto(self) -> str:
        return CONFIG_AUTO_HISTOGRAMMES if self._histogramme else CONFIG_AUTO

    @property
    def _cle_config(self) -> str:
        """Réglage qui retient la dernière configuration utilisée."""
        return "configuration_histogrammes" if self._histogramme else "configuration"

    # ----------------------------------------------------------- construction

    def _creer_barre(self) -> QHBoxLayout:
        """Onglets généraux et dossier ouvert, en haut de la fenêtre."""
        self.mode = QTabBar()
        self.mode.setObjectName("general")
        self.mode.setExpanding(False)
        self.mode.addTab("Courbes")
        self.mode.addTab("Histogramme")
        self.mode.setTabToolTip(HISTOGRAMME, "Comparer la moyenne, l'écart-type, le minimum ou le maximum")
        self.etiquette_dossier = QLabel()
        self.etiquette_dossier.setObjectName("titre")
        choisir = habiller(QPushButton("Choisir un dossier…"), "dossier")
        choisir.clicked.connect(self._choisir_dossier)
        self.bouton_basculer = QPushButton()
        self.bouton_basculer.clicked.connect(self.basculer)
        barre = ligne(self.mode)
        barre.addSpacing(12)
        barre.addWidget(self.bouton_basculer)
        barre.addStretch()
        barre.addWidget(self.etiquette_dossier)
        barre.addSpacing(6)
        barre.addWidget(choisir)
        barre.setContentsMargins(10, 6, 10, 0)
        return barre

    def _creer_panneau_selection(self) -> QWidget:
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
        self.choix_bande = QComboBox()
        self.choix_bande.addItem("Aucune", "")
        self.choix_bande.addItem("À la place des essais", BANDE_SEULE)
        self.choix_bande.addItem("Avec les essais", BANDE_ET_COURBES)
        self.choix_bande.setToolTip(
            "Résumer les essais par leur moyenne et une zone de ± 1 écart-type, à chaque instant.\n"
            "Une bande par groupe comparé. Les essais en rouge ou comparés seuls n'y comptent pas.\n"
            "Elle est plus claire là où il manque des essais, et s'arrête là où il reste moins de 3 essais, ou moins de la moitié du groupe."
        )
        self.choix_bande.currentIndexChanged.connect(self._changer_bande)
        self.etiquette_bande = QLabel("Bande de référence")
        reference = ligne(self.etiquette_bande, self.choix_bande)
        reference.setStretch(1, 1)
        self.remarque_bande = QLabel(wordWrap=True, visible=False)
        self.remarque_bande.setObjectName("aide")
        self.menu_groupes = BoutonMenu("Gérer les groupes")
        self.action_groupe = self.menu_groupes.ajouter(
            "Enregistrer les fichiers cochés…",
            "enregistrer",
            self._demander_groupe,
            "Retrouver ces fichiers d'un coup, sous un nom de groupe",
        )
        self.action_supprimer_groupe = self.menu_groupes.ajouter(
            "Supprimer le groupe choisi",
            "supprimer",
            self._supprimer_groupe,
            "Les CSV ne sont pas touchés",
        )

        self.onglets = QTabWidget()
        self.onglets.addTab(self._creer_onglet_configuration(), "Configuration")
        self.onglets.addTab(self._creer_onglet_composer(), "Composer un graphe")
        for i in range(self.onglets.count()):
            self.onglets.widget(i).layout().setContentsMargins(3, 9, 3, 3)

        fichiers = QWidget()
        entete = ligne(titre("Fichiers"), self.menu_groupes)
        entete.setStretch(0, 1)
        colonne(
            fichiers,
            entete,
            groupes,
            self.liste_fichiers,
            rouge,
            reference,
            self.remarque_bande,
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
        disposition.addWidget(sections, 1)
        # Sur un écran trop bas, le panneau défile au lieu d'agrandir la fenêtre.
        defilant = ZoneDefilante()
        defilant.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        defilant.setMinimumWidth(panneau.minimumWidth() + defilant.verticalScrollBar().sizeHint().width())
        defilant.setWidget(panneau)
        return defilant

    def _bouton_calcules(self) -> QPushButton:
        bouton = habiller(QPushButton("Grandeurs calculées…"), "calcul", "discret")
        bouton.setToolTip(
            "Créer une grandeur à partir des capteurs, par exemple un écart de pression ou un rendement"
        )
        bouton.clicked.connect(self._ouvrir_calcules)
        return bouton

    def _creer_choix_histogramme(self) -> QWidget:
        self.liste_capteurs = ListeACocher("Filtrer les capteurs")
        self.liste_capteurs.modifiee.connect(self._tracer)
        self.reglages_histogramme = ReglagesHistogramme()
        self.reglages_histogramme.modifies.connect(self._tracer)
        return colonne(
            QWidget(),
            self.reglages_histogramme,
            titre("Capteurs"),
            self.liste_capteurs,
            self._bouton_calcules(),
        )

    def _creer_onglet_configuration(self) -> QWidget:
        self.choix_config = QComboBox(placeholderText="Aucune configuration")
        self.choix_config.currentIndexChanged.connect(self._charger_config)
        self.choix_config.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.menu_config = BoutonMenu("Gérer")
        self.menu_config.ajouter("Nouvelle…", "ajouter", lambda: self._demander_nouvelle_config())
        self.action_dupliquer = self.menu_config.ajouter(
            "Dupliquer…",
            "dupliquer",
            lambda: self._demander_nouvelle_config(self._config().graphes),
            "Nouvelle configuration avec le même contenu",
        )
        self.action_memoriser = self.menu_config.ajouter(
            "Enregistrer les temps",
            "enregistrer",
            self.memoriser_config,
            "Retrouver les limites de temps et le recalage actuels en choisissant cette configuration",
        )
        self.action_supprimer_config = self.menu_config.ajouter(
            "Supprimer", "supprimer", self._supprimer_config
        )
        choix = ligne(self.choix_config, self.menu_config)
        choix.setStretch(0, 1)

        self.liste_graphes = QListWidget()
        self.liste_graphes.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.liste_graphes.itemSelectionChanged.connect(self._tracer)
        self.liste_graphes.itemDoubleClicked.connect(lambda _: self._modifier_graphe())
        aide = QLabel("Cliquer pour afficher. Ctrl + clic pour en afficher plusieurs.")
        aide.setWordWrap(True)
        aide.setObjectName("aide")

        self.titre_liste = titre("")
        self.bouton_nouveau = ajouter = habiller(QPushButton("Ajouter…"), "ajouter")
        ajouter.clicked.connect(self._nouveau_graphe)
        self.bouton_par_capteur = habiller(
            QPushButton(), "serie", "doux"
        )
        self.bouton_par_capteur.clicked.connect(self._creer_serie)
        self.bouton_modifier = habiller(QPushButton("Modifier…"), "modifier")
        self.bouton_modifier.clicked.connect(self._modifier_graphe)
        self.bouton_retirer = habiller(QPushButton("Retirer"), "retirer")
        self.bouton_retirer.clicked.connect(self._retirer_graphes)

        return colonne(
            QWidget(),
            choix,
            self.titre_liste,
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
        self.destination = QComboBox(toolTip="Configuration à compléter")
        self.bouton_ajouter = habiller(QPushButton("Ajouter"), "ajouter", "")
        self.bouton_ajouter.clicked.connect(lambda: self.enregistrer_graphe())
        self.bouton_remplacer = habiller(QPushButton("Enregistrer la modification"), "", "doux")
        self.bouton_remplacer.clicked.connect(lambda: self.enregistrer_graphe(remplacer=True))

        self.aide_composer = aide = QLabel(wordWrap=True)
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

        courbes = colonne(
            QWidget(),
            axe,
            titre("Axe Y"),
            self.liste_y,
            self._bouton_calcules(),
            self.bouton_droite,
            affichage,
        )
        self.pages_composer = QStackedWidget()
        for page in (courbes, self._creer_choix_histogramme()):
            page.layout().setContentsMargins(0, 0, 0, 0)
            self.pages_composer.addWidget(page)
        return colonne(
            QWidget(),
            aide,
            self.pages_composer,
            nom,
            self.bouton_remplacer,
            ajout,
        )

    def _creer_panneau_graphes(self) -> QWidget:
        self.bouton_precedent = habiller(
            QPushButton("Précédent", toolTip="Alt + ←"), "precedent"
        )
        self.bouton_precedent.setShortcut(QKeySequence("Alt+Left"))
        self.bouton_precedent.clicked.connect(lambda: self._defiler(-1))
        self.bouton_suivant = habiller(
            QPushButton("Suivant", toolTip="Alt + →"), "suivant"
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
        self.bouton_vue = habiller(QPushButton("Vue complète", toolTip="Annuler le zoom"), "vue")
        self.bouton_barres = QPushButton("Barres", checkable=True, checked=True)
        self.bouton_tableau = QPushButton("Tableau", checkable=True)
        self.bouton_tableau.setToolTip("Toutes les valeurs clés en chiffres")
        self._vues = QButtonGroup(self)
        for bouton in (self.bouton_barres, self.bouton_tableau):
            self._vues.addButton(bouton)
        self.bouton_tableau.toggled.connect(self._tracer)
        self.bouton_copier = habiller(QPushButton("Copier"), "copier")
        self.bouton_copier.setToolTip(
            "Copier ce qui est affiché, à coller dans PowerPoint. Pour des courbes, "
            "Ctrl + C copie seulement le graphe sous la souris."
        )
        self.bouton_copier.clicked.connect(lambda: self.copier())
        QShortcut(QKeySequence("Ctrl+C"), self).activated.connect(
            lambda: self.copier(self.graphes.graphe_sous_souris())
        )
        self.bouton_exporter = habiller(QPushButton("Exporter"), "exporter", "principal")
        menu = QMenu(self.bouton_exporter)
        self.action_exporter_config = menu.addAction("")
        self.action_exporter_config.triggered.connect(lambda: self._exporter_config())
        self.action_exporter = menu.addAction("L'image affichée…")
        self.action_exporter.triggered.connect(lambda: self._exporter())
        self.action_excel = menu.addAction("Les valeurs vers Excel…")
        self.action_excel.triggered.connect(lambda: self._exporter_excel())
        self.bouton_exporter.setMenu(menu)

        self.graphes = ZoneGraphes()
        self.bouton_vue.clicked.connect(self.graphes.vue_complete)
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
        self.bouton_lissage = habiller(QPushButton(), "lissage", "discret")
        self.bouton_lissage.setToolTip("Lisser les capteurs bruités, sans changer les CSV")
        self.bouton_lissage.clicked.connect(self._regler_lissage)
        self.panneau_legende = colonne(
            QWidget(), self.cadre_legende, self.bouton_lissage, self.bouton_courbes
        )
        self.panneau_legende.layout().setSpacing(0)
        self.panneau_legende.layout().setContentsMargins(0, 0, 0, 0)
        self.message_vide = QLabel(alignment=Qt.AlignmentFlag.AlignCenter, wordWrap=True)
        self.message_vide.setObjectName("vide")
        self.histogrammes = ZoneHistogrammes()
        self.defilement_barres = ZoneDefilante()
        self.defilement_barres.setWidget(self.histogrammes)
        self.defilement_barres.redimensionnee.connect(self.histogrammes.ajuster)
        self.tableau = Tableau()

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
        vues = ligne(self.bouton_barres, self.bouton_tableau)
        vues.setSpacing(0)
        actions.addLayout(vues)
        actions.addStretch()
        for w in (self.auto, actualiser, self.bouton_vue, self.bouton_copier, self.bouton_exporter):
            actions.addWidget(w)

        panneau = QWidget()
        disposition = QVBoxLayout(panneau)
        disposition.setContentsMargins(6, 10, 10, 4)
        disposition.addLayout(actions)
        disposition.addLayout(limites)
        traces = ligne(self.defilement, self.panneau_legende)
        traces.setSpacing(0)
        traces.setStretch(0, 1)
        cadre = carte(traces, self.defilement_barres, self.tableau, self.message_vide)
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
        self._etats, self._depart = {}, None
        for mode, genre in ((COURBES, Graphe), (HISTOGRAMME, Histogramme)):
            try:
                self._toutes_configurations[mode] = Configurations(chemin, genre)
            except (OSError, ValueError) as e:
                self._toutes_configurations[mode] = None  # surtout ne pas écraser un fichier abîmé
                QMessageBox.warning(self, "Configurations indisponibles", str(e))
        try:
            self.groupes = Groupes(chemin)
        except (OSError, ValueError) as e:
            self.groupes = None
            QMessageBox.warning(self, "Groupes de fichiers indisponibles", str(e))
        try:
            self.calcules = CapteursCalcules(chemin)
            dossier.definir_calcules(self.calcules.formules)
        except (OSError, ValueError) as e:
            self.calcules = None
            QMessageBox.warning(self, "Grandeurs calculées indisponibles", str(e))
        crees = self._separer_fichiers()
        self._dernier_groupe = ""
        self._remplir_groupes()
        self.reglages.setValue("dossier", str(chemin))
        self.etiquette_dossier.setText(Path(chemin).name)
        self.etiquette_dossier.setToolTip(str(chemin))

        fichiers, compares, rouge, seuls = self._derniers_fichiers()
        self._rouge = tuple(rouge)
        self._styles = {tuple(cle): s for cle, s in self._lire_reglage("styles", [])}
        self._lissages = dict(self._lire_reglage("lissages", {}))
        self.choix_bande.blockSignals(True)
        self.choix_bande.setCurrentIndex(
            max(0, self.choix_bande.findData(self._lire_reglage("bande", "")))
        )
        self.choix_bande.blockSignals(False)
        self._compares = [g for g in compares if self.groupes and g in self.groupes]
        self._seuls = [f for f in seuls if f in dossier.fichiers]
        self.liste_fichiers.remplir(dossier.fichiers, fichiers)
        self.debut.proposer(dossier.reperes)
        self.fin.proposer(dossier.reperes)
        self._proposer_origines(dossier.reperes)
        self.debut.definir(Limite())
        self.fin.definir(Limite())
        self._definir_origine(self.reglages.value("origine", "") or "")
        self._graphe_modifie = None
        self.nom_graphe.clear()
        self._remplir_composition(Graphe())
        self._reprendre_histogramme()
        # Reprendre la dernière configuration utilisée, sinon la première.
        self._remplir_configs(self.reglages.value(self._cle_config, ""))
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
        configurations = self._toutes_configurations[COURBES]
        if configurations is None or self.groupes is None:
            return []
        try:
            return configurations.separer_fichiers(self.groupes)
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

    def _lire_reglage(self, cle: str, defaut):
        """Réglage retenu sur ce PC pour le dossier ouvert."""
        try:
            valeur = json.loads(self.reglages.value(cle, "")).get(str(self.dossier.dossier), defaut)
        except (AttributeError, TypeError, ValueError):
            return defaut
        return valeur if isinstance(valeur, type(defaut)) else defaut

    def _ecrire_reglage(self, cle: str, valeur) -> None:
        try:
            tous = dict(json.loads(self.reglages.value(cle, "")))
        except (TypeError, ValueError):
            tous = {}
        tous[str(self.dossier.dossier)] = valeur
        self.reglages.setValue(cle, json.dumps({d: v for d, v in tous.items() if v}))

    def _enregistrer_styles(self) -> None:
        self._ecrire_reglage("styles", [[cle, s] for cle, s in self._styles.items()])

    def _modifier_courbes(self, cles: Iterable[tuple] = ()) -> None:
        def tracer():
            self._enregistrer_styles()
            self._tracer()

        legende = self.graphes.legende
        ouvrir(EditionCourbes(self, self._styles, lambda: legende.entrees, tracer, cles))

    def _regler_lissage(self) -> None:
        def appliquer(lissages: dict[str, float]) -> None:
            self._lissages = lissages
            self._ecrire_reglage("lissages", lissages)
            self._tracer()

        affiches = {c for g in self._graphes_a_tracer() for c in (g.x, *g.y)}
        fichiers = self.liste_fichiers.coches()
        temps = self.dossier.charger(fichiers[0]).get(TEMPS, np.array([])) if fichiers else np.array([])
        cadence = float(np.median(np.diff(temps))) if len(temps) > 1 else np.nan
        ouvrir(
            ReglageLissage(
                self, self._lissages, self.dossier.capteurs, affiches, cadence, appliquer
            )
        )

    def _ouvrir_calcules(self) -> None:
        if not self.dossier or self.calcules is None:
            return

        def changer() -> None:
            self.dossier.definir_calcules(self.calcules.formules)
            self._rafraichir()

        def graphes_utilisant(capteur: str) -> list[str]:
            return [
                g.nom
                for configs in filter(None, self._toutes_configurations)
                for n in configs.noms
                for g in configs[n].graphes
                if capteur in (g.x, *g.y)
            ]

        ouvrir(EditionCalcules(self, self.calcules, self.dossier, changer, graphes_utilisant))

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
        self._rafraichir()

    def _rafraichir(self) -> None:
        """Remplit de nouveau les listes, en gardant les choix en cours, puis retrace."""
        self.liste_fichiers.remplir(self.dossier.fichiers, self.liste_fichiers.coches())
        self.debut.proposer(self.dossier.reperes)
        self.fin.proposer(self.dossier.reperes)
        self._proposer_origines(self.dossier.reperes)
        self._remplir_composition(self._graphe_saisi())
        self._remplir_composition(self._histogramme_saisi())
        nom = self.choix_config.currentText()
        self._remplir_configs(nom)
        self._remplir_graphes([e.text() for e in self.liste_graphes.selectedItems()])
        self._tracer()

    def _actualiser_si_besoin(self) -> None:
        if QApplication.mouseButtons():
            return  # ne pas retracer un graphe que l'on déplace : au prochain passage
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
        nb = len(self._lissages)
        self.bouton_lissage.setText(f"Lissage ({nb} capteur{'s' if nb > 1 else ''})…" if nb else "Lissage…")
        boutons = max(b.sizeHint().width() for b in (self.bouton_courbes, self.bouton_lissage))
        self.panneau_legende.setFixedWidth(max(largeur + barre, boutons))

    def _redisposer(self) -> None:
        self._ajuster_legende()
        if self.defilement.isVisible() and self.graphes.a_redisposer():
            self._tracer()

    def _lire_donnees(self, capteurs: set[str], fichiers: list[str], lissages: dict[str, float]):
        """Mesures de ces capteurs, entre les limites et recalées, et fichiers sans repère."""
        origine = Limite(self._origine_utile())
        donnees, sans_repere = {f: {} for f in fichiers}, []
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
                temps = colonnes[TEMPS]
                garder = (temps >= t0) & (temps <= t1)
                for c in capteurs & colonnes.keys():
                    # Lisser avant de couper : les limites ne changent pas les valeurs.
                    v = lisser(temps, colonnes[c], lissages[c]) if c in lissages else colonnes[c]
                    donnees[f][c] = v[garder]
                if TEMPS in donnees[f]:
                    donnees[f][TEMPS] = donnees[f][TEMPS] - zero
        return donnees, sans_repere

    def _origine_utile(self) -> str:
        """Repère de recalage. Les valeurs clés n'en dépendent que si une limite est un temps fixe."""
        fixe = FIXE in (self.debut.valeur().repere, self.fin.valeur().repere)
        return self.origine.currentData() if fixe or not self._histogramme else EXTREMITE

    def _lire_courbes(self, graphes: list[Graphe], fichiers: list[str]):
        utiles = {c for g in graphes for c in (g.x, *g.y)}
        return self._lire_donnees(utiles, fichiers, self._lissages)

    def _habillage(self) -> dict:
        """Ce qui change l'aspect des graphes sans changer leur liste."""
        origine = self.origine.currentData()
        return {
            "limites": (self.debut.valeur(), self.fin.valeur(), origine),
            "titre_temps": f"Temps depuis {origine} (s)" if origine else TEMPS,
            "lissages": self._lissages,
            "bande": self.choix_bande.currentData(),
            "nom_groupe": self._groupe_resume(),
            **self._attributions(),
        }

    def _groupe_resume(self) -> str:
        """Groupe formé par les fichiers cochés, avec ou sans ceux en rouge ; vide sinon."""
        if not self.groupes or self._compares:
            return ""
        presents = set(self.dossier.fichiers)
        reste = set(self.liste_fichiers.coches()) - self._fichiers_rouges()
        exacts = (n for n in self.groupes.noms if set(self.groupes[n]) & presents == reste)
        return self._groupe_actuel() or next(exacts, "")

    def _changer_bande(self) -> None:
        if self.dossier:
            self._ecrire_reglage("bande", self.choix_bande.currentData())
        self._tracer()

    def _commenter_bande(self, graphes: list[Graphe]) -> None:
        """Dit pourquoi une bande manque, ou ce qui la rend trompeuse."""
        texte, possibles = "", [g for g in graphes if bande_possible(g)]
        if self.choix_bande.currentData() and graphes and self.liste_fichiers.coches():
            if not possibles:
                texte = "Pas de bande ici : il faut un graphe selon le temps, avec les essais superposés."
            elif not self.graphes.bandes:
                texte = "Pas de bande ici : il faut au moins 3 essais à résumer, sans compter le rouge."
            elif not self.origine.currentData():
                texte = (
                    "Attention : les essais ne sont pas recalés, la moyenne peut mélanger des instants "
                    "différents. Choisir par exemple H0 dans « Recaler sur »."
                )
        self.remarque_bande.setText(texte)
        self.remarque_bande.setVisible(bool(texte))

    def _attributions(self) -> dict:
        """Ce qui donne à chaque fichier sa couleur."""
        genre, nom = self._rouge
        groupes = {}
        for g in self._compares:
            for f in self.groupes[g]:
                groupes.setdefault(f, g)  # dans deux groupes : le premier compte
        return {
            "groupes": groupes or None,
            "seuls": self._seuls if groupes else [],
            "rouges": self._fichiers_rouges(),
            "styles": self._styles,
            "nom_rouge": nom if genre == GROUPE else nom.rsplit(".", 1)[0],
        }

    def basculer(self) -> None:
        """Montre les mêmes capteurs et fichiers, sur la même période, dans l'autre onglet général.

        Revenir sans avoir changé de capteurs retrouve l'affichage de départ, axe X compris.
        """
        capteurs, origine = self._capteurs_affiches(), self._mode_affiche
        mode = HISTOGRAMME if origine == COURBES else COURBES
        retour = self._depart == (mode, set(capteurs))
        self._depart = (origine, set(capteurs))
        self.mode.blockSignals(True)
        self.mode.setCurrentIndex(mode)
        self.mode.blockSignals(False)
        self._afficher_mode(mode, garder_periode=True, capteurs=None if retour else capteurs)

    def _capteurs_affiches(self) -> list[str]:
        """Capteurs des graphes ou histogrammes affichés, présents dans le dossier."""
        if not self.dossier:
            return []
        demandes = {c for g in self._graphes_a_tracer() for c in g.y}
        return [c for c in self.dossier.capteurs if c in demandes]

    def _changer_mode(self, mode: int) -> None:
        self._depart = None
        self._afficher_mode(mode)

    def _afficher_mode(
        self, mode: int, garder_periode: bool = False, capteurs: list[str] | None = None
    ) -> None:
        """Chaque onglet général a ses configurations, et retrouve la sienne comme on l'a laissée.

        La période suit d'un onglet à l'autre, sauf si une configuration enregistrée y est affichée.
        `capteurs` : les montrer dans « Composer » au lieu de ce qui y était.
        """
        if self.dossier:
            self._etats[self._mode_affiche] = Etat(
                self.choix_config.currentText(),
                [e.text() for e in self.liste_graphes.selectedItems()],
                (self.debut.valeur(), self.fin.valeur(), self.origine.currentData()),
                self.onglets.currentIndex() == 1,
                self.nom_graphe.text(),
                self._graphe_modifie,
            )
        self._mode_affiche = mode
        self._nommer_selon_mode()
        if not self.dossier:
            self._tracer()
            return
        etat = self._etats.get(mode)
        self.nom_graphe.setText(etat.nom if etat else "")
        self.onglets.blockSignals(True)
        self.onglets.setCurrentIndex(int(etat.composer) if etat else 0)
        self.onglets.blockSignals(False)
        self._remplir_configs(etat.config if etat else self.reglages.value(self._cle_config, ""))
        if capteurs is not None:
            config = self._config()
            premiers = [g.nom for g in config.graphes[:1]] if config else []
            self._remplir_graphes(etat.choisis if etat else premiers)
            self._composer(
                replace(self._histogramme_saisi(), y=capteurs) if self._histogramme else Graphe(y=capteurs)
            )
            self.onglets.blockSignals(True)
            self.onglets.setCurrentIndex(1)
            self.onglets.blockSignals(False)
        elif etat is None:
            self._charger_config()
            return
        else:
            self._graphe_modifie = etat.modifie
            self._remplir_graphes(etat.choisis)
            if self._config_enregistree() and not etat.composer and not garder_periode:
                debut, fin, origine = etat.limites
                self.debut.definir(debut)
                self.fin.definir(fin)
                self._definir_origine(origine)
        self._tracer()

    def _nommer_selon_mode(self) -> None:
        """Mêmes boutons pour les graphes et les histogrammes, avec le mot qui convient."""
        mot = "histogramme" if self._histogramme else "graphe"
        self.pages_composer.setCurrentIndex(self._mode_affiche)
        self.onglets.setTabText(1, f"Composer un {mot}")
        self.titre_liste.setText(f"{mot.capitalize()}s")
        self.bouton_nouveau.setToolTip(f"Composer un nouveau {mot}")
        self.bouton_par_capteur.setText(f"Créer un {mot} par capteur…")
        self.bouton_par_capteur.setToolTip(
            "Créer d'un coup l'histogramme de chaque capteur, avec les mêmes réglages"
            if self._histogramme
            else "Créer d'un coup le graphe de chaque capteur selon le temps ou un autre capteur"
        )
        article = "L'histogramme" if self._histogramme else "Le graphe"
        self.aide_composer.setText(
            f"{article} s'affiche directement. L'ajouter à une configuration est facultatif."
        )
        autre = "courbes" if self._histogramme else "histogramme"
        self.bouton_basculer.setText(f"Voir en {autre}")
        self.bouton_basculer.setIcon(icone("courbes" if self._histogramme else "barres"))
        self.bouton_basculer.setToolTip(
            "Les mêmes capteurs et les mêmes fichiers, sur la même période. "
            "Recliquer ramène ici, sans rien changer aux configurations."
        )
        self.action_exporter_config.setText(f"Tous les {mot}s de la configuration…")

    def _tracer(self) -> None:
        histogramme = self._histogramme
        fichiers = self.liste_fichiers.coches()
        self._remplir_rouge(fichiers)
        if self.dossier:
            self.reglages.setValue(
                "fichiers",
                json.dumps(
                    [str(self.dossier.dossier), fichiers, self._compares, self._rouge, self._seuls]
                ),
            )
            self.reglages.setValue("origine", self.origine.currentData())
        for w in (self.bouton_vue, self.etiquette_bande, self.choix_bande):
            w.setVisible(not histogramme)
        if histogramme:
            self.remarque_bande.hide()
        for w in (self.bouton_barres, self.bouton_tableau, self.action_excel):
            w.setVisible(histogramme)
        for w in (self.defilement, self.panneau_legende) if histogramme else (
            self.defilement_barres,
            self.tableau,
        ):
            w.hide()
        if histogramme:
            self._montrer_histogramme(fichiers)
        else:
            self._tracer_courbes(fichiers)

    def _tracer_courbes(self, fichiers: list[str]) -> None:
        graphes, donnees, sans_repere = self._graphes_a_tracer(), {}, []
        if self.dossier and fichiers:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                donnees, sans_repere = self._lire_courbes(graphes, fichiers)
            finally:
                QApplication.restoreOverrideCursor()
        # Les couleurs dépendent de tous les fichiers cochés, même sans repère.
        manquants = self.graphes.tracer(graphes, fichiers, donnees, **self._habillage())
        prefixes = tuple(f"{f} / " for f in sans_repere)
        manquants = [m for m in manquants if not m.startswith(prefixes)]
        self._annoter_listes(fichiers)
        self._maj_boutons()
        self._commenter_bande(graphes)

        pret = bool(fichiers and graphes) and not self.graphes.vide
        self.bouton_copier.setEnabled(pret)
        self.action_exporter.setEnabled(pret)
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
        mot = "histogramme" if self._histogramme else "graphe"
        if self.onglets.currentIndex() == 1:
            if self._histogramme:
                if not self.liste_capteurs.coches():
                    return "Cochez un ou plusieurs capteurs à comparer."
            elif not self.liste_y.coches():
                return "Cochez un ou plusieurs capteurs pour l'axe Y."
        elif not self._config():
            return f"Créez une configuration avec « Gérer », « Nouvelle… », puis ajoutez-y des {mot}s."
        elif not self._config().graphes:
            return f"Cette configuration est vide : créez un {mot} par capteur, ou composez-en un avec « Ajouter… »."
        elif not self.liste_graphes.selectedItems():
            return f"Choisissez un ou plusieurs {mot}s dans la liste."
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
        self.liste_capteurs.annoter(absents)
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
            or "Passer la souris sur une barre donne toutes ses valeurs."
            if messages or self._histogramme
            else "Molette : zoom, glisser : déplacer, clic droit + glisser : étirer un axe."
        )

    def _maj_boutons(self) -> None:
        config, modifiable = self._config_enregistree(), self.configurations is not None
        nb = len(self.liste_graphes.selectedItems())
        affichee = self._config()
        self.action_exporter_config.setEnabled(
            bool(self.liste_fichiers.coches() and affichee and affichee.graphes)
        )
        self.bouton_basculer.setEnabled(bool(self._capteurs_affiches()))
        self.action_memoriser.setEnabled(config is not None)
        self.action_dupliquer.setEnabled(modifiable and self._config() is not None)
        self.action_supprimer_config.setEnabled(config is not None)
        self.bouton_modifier.setEnabled(config is not None and nb == 1)
        self.bouton_par_capteur.setEnabled(
            modifiable and bool(self.dossier.capteurs)
        )
        self.bouton_retirer.setEnabled(config is not None and nb > 0)
        self._maj_groupes()
        self._maj_navigation()
        compose = self.graphe_compose()
        self.nom_graphe.setPlaceholderText(compose.nom_par_defaut)
        if not self._histogramme:
            self.bouton_droite.setText("Axe Y de droite : " + (", ".join(compose.droite) or "aucun"))
            self.bouton_droite.setEnabled(len(compose.y) > 1)
        self.bouton_ajouter.setEnabled(modifiable and bool(compose.y))
        self.bouton_remplacer.setEnabled(bool(compose.y))
        self.bouton_remplacer.setVisible(self._graphe_modifie is not None)

    # ------------------------------------------------------------ histogramme

    def _reprendre_histogramme(self) -> None:
        """Histogramme en cours de composition à la dernière utilisation de ce dossier."""
        try:
            retenu = Histogramme(**self._lire_reglage("histogramme", {}))
        except (TypeError, ValueError):
            retenu = Histogramme()
        self._remplir_composition(retenu)

    def _montrer_histogramme(self, fichiers: list[str]) -> None:
        histogrammes, lignes, sans_repere, manquants = self._graphes_a_tracer(), [], [], []
        if self.dossier:
            self._ecrire_reglage("histogramme", asdict(replace(self._histogramme_saisi(), nom="")))
        if histogrammes and fichiers:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                lignes, sans_repere, manquants = self._lignes_histogrammes(histogrammes, fichiers)
            finally:
                QApplication.restoreOverrideCursor()
        self.histogrammes.remplir(
            (siennes, h, self._note_histogramme(h))
            for siennes, h in zip(lignes, histogrammes)
        )
        self._annoter_listes(fichiers)
        self._maj_boutons()
        pret, en_tableau = not self.histogrammes.vide, self.bouton_tableau.isChecked()
        if pret and en_tableau:
            self.tableau.remplir(*tableau(*self._valeurs_affichees()))
        self.defilement_barres.setVisible(pret and not en_tableau)
        self.tableau.setVisible(pret and en_tableau)
        self.message_vide.setVisible(not pret)
        self.message_vide.setText(self._consigne(fichiers))
        self.bouton_copier.setEnabled(pret)
        self.action_exporter.setEnabled(pret and not en_tableau)
        self.action_excel.setEnabled(pret)
        self._afficher_etat(sans_repere, manquants)

    def _valeurs_affichees(self) -> tuple[list[Ligne], list[str], bool]:
        """Lignes et capteurs du tableau, et vrai s'il est par groupe.

        Avec plusieurs histogrammes, leurs capteurs sont réunis. S'ils mélangent essais et groupes,
        le tableau suit le premier.
        """
        premier = self.histogrammes.zones[0]
        capteurs = dict.fromkeys(c for z in self.histogrammes.zones for c in z.capteurs)
        lignes = premier.lignes
        if len(self.histogrammes.zones) > 1:
            commun = Histogramme(y=list(capteurs), barre=PAR_GROUPE if premier.par_groupe else PAR_ESSAI)
            lignes = self._lignes_histogrammes([commun], self.liste_fichiers.coches())[0][0]
        return lignes, list(capteurs), premier.par_groupe

    def _lignes_histogrammes(
        self, histogrammes: list[Histogramme], fichiers: list[str]
    ) -> tuple[list[list[Ligne]], list[str], list[str]]:
        """Lignes de chaque histogramme : valeurs clés des mesures brutes, par essai ou par groupe.

        Renvoie aussi les fichiers sans repère et les couples fichier / capteur sans données.
        """
        capteurs = list(dict.fromkeys(c for h in histogrammes for c in h.y))
        donnees, sans_repere = self._lire_donnees(set(capteurs), fichiers, {})
        self.graphes.attribuer(fichiers, **self._attributions())  # mêmes couleurs que les courbes
        essais, manquants = {}, []
        for f in fichiers:
            essai = Ligne(
                sans_extension(f), self.graphes.couleur_fichier(f), groupe=self.graphes.section(f)
            )
            for c in capteurs:
                if c in donnees[f] and (cles := valeurs_cles(donnees[f][c])):
                    essai.cles[c] = cles
                    continue
                if f in self.dossier.erreurs:
                    essai.absents[c] = "lecture impossible"
                elif c not in self.dossier.capteurs_par_fichier[f]:
                    essai.absents[c] = "capteur absent"
                elif f in sans_repere:
                    essai.absents[c] = "temps d'intérêt non défini"
                else:
                    essai.absents[c] = "aucune mesure"
                if f not in sans_repere:
                    manquants.append(f"{f} / {c}")
            essais[f] = essai
        lignes = [
            self._lignes_groupes(h.y, essais) if h.barre == PAR_GROUPE else self._lignes_essais(essais)
            for h in histogrammes
        ]
        return lignes, sans_repere, manquants

    def _lignes_essais(self, essais: dict[str, Ligne]) -> list[Ligne]:
        """Une ligne par essai, sous le nom de son groupe si l'on compare des groupes."""
        if not self._compares:
            return list(essais.values())
        sections: dict[str, list[Ligne]] = {}
        for essai in essais.values():
            sections.setdefault(essai.groupe, []).append(essai)
        lignes = sections.pop("", [])  # fichiers seuls, comme dans la légende des courbes
        for groupe in [g for g in [*self._compares, AUTRES] if g in sections]:
            lignes.append(Ligne(groupe, self.graphes.couleur_groupe(groupe), titre=True))
            lignes += sections[groupe]
        return lignes

    def _lignes_groupes(self, capteurs: list[str], essais: dict[str, Ligne]) -> list[Ligne]:
        """Une ligne par groupe comparé, sinon par groupe qui contient des fichiers cochés."""
        noms = self._compares or (self.groupes.noms if self.groupes else [])
        groupes = {g: [f for f in dict.fromkeys(self.groupes[g]) if f in essais] for g in noms}
        groupes = {g: fichiers for g, fichiers in groupes.items() if fichiers}
        ranges = {f for fichiers in groupes.values() for f in fichiers}
        seuls = [f for f in self._seuls if f in essais] if self._compares else []
        rouges = self._fichiers_rouges()
        lignes = [
            replace(essais[f], essais={c: [(cles, f in rouges)] for c, cles in essais[f].cles.items()})
            for f in seuls
        ]
        if autres := [f for f in essais if f not in ranges and f not in seuls]:
            groupes[AUTRES] = autres
        for i, (g, fichiers) in enumerate(groupes.items()):
            if self._rouge == (GROUPE, g) and rouges:
                teinte = ROUGE
            elif self._compares or g == AUTRES:
                teinte = self.graphes.couleur_groupe(g)
            else:
                teinte = nuance(i, len(groupes), 0)
            total = len(set(self.groupes[g]) & set(self.dossier.fichiers)) if g != AUTRES else len(fichiers)
            nb = f"{len(fichiers)} sur {total}" if len(fichiers) < total else str(total)
            groupe = Ligne(f"{g} ({nb})", teinte)
            for c in capteurs:
                siens = [(essais[f].cles[c], f in rouges) for f in fichiers if c in essais[f].cles]
                if siens:
                    groupe.essais[c] = siens
                    groupe.cles[c] = rassembler([cles for cles, _ in siens])
                else:
                    groupe.absents[c] = "aucune mesure"
            lignes.append(groupe)
        return lignes

    def _texte_limites(self) -> str:
        def ecrire(limite: Limite, extremite: str) -> str:
            if limite.repere == EXTREMITE:
                return extremite
            if limite.repere == FIXE:
                return f"{limite.decalage:g} s"
            signe = "+" if limite.decalage > 0 else "-"
            return limite.repere + (f" {signe} {abs(limite.decalage):g} s" if limite.decalage else "")

        debut, fin = self.debut.valeur(), self.fin.valeur()
        if debut.repere == fin.repere == EXTREMITE:
            return "sur toute la durée des essais"
        origine = f" (temps depuis {self._origine_utile()})" if self._origine_utile() else ""
        return f"de {ecrire(debut, 'début du fichier')} à {ecrire(fin, 'fin du fichier')}{origine}"

    def _note_histogramme(self, h: Histogramme) -> str:
        """Comment lire les barres : écrit sous le graphique, donc aussi dans les images."""
        valeur, limites = h.valeur, self._texte_limites()
        if h.barre == PAR_GROUPE:
            notes = [
                {
                    "moyenne": "Moyenne des moyennes des essais du groupe, chaque essai compte autant",
                    "ecart": "Moyenne des écarts-types des essais du groupe",
                    "mini": "Plus petite mesure du groupe",
                    "maxi": "Plus grande mesure du groupe",
                    "etendue": "Plus grande mesure du groupe moins la plus petite",
                }[valeur]
                + f", {limites}.",
                "Points : valeur de chaque essai.",
            ]
            trait = "Trait fin : ± 1 écart-type entre les moyennes des essais."
        else:
            notes = [f"{VALEURS[valeur]} de chaque essai, {limites}."]
            trait = "Trait fin : ± 1 écart-type des mesures de l'essai."
        if valeur == "moyenne" and h.ecart:
            notes.append(trait)
        if not h.zero:
            notes.append("Attention : l'échelle ne part pas de zéro.")
        return " ".join([*notes, "Calculé sur les mesures brutes, sans lissage."])

    def _exporter_excel(self) -> None:
        depart = Path(self.reglages.value("export", "") or "") / "valeurs cles.xlsx"
        chemin, _ = QFileDialog.getSaveFileName(
            self, "Enregistrer les valeurs", str(depart), "Classeur Excel (*.xlsx)"
        )
        if not chemin:
            return
        try:
            self.exporter_excel(chemin)
        except ImportError:
            QMessageBox.warning(
                self,
                "Export Excel indisponible",
                "Il manque un composant. Fermez l'outil puis relancez-le avec Lancer_Post_csv.bat, "
                "connecté à Internet, pour l'installer.\n\nEn attendant, « Copier » dans la vue "
                "« Tableau » permet de coller les valeurs dans Excel.",
            )
        except OSError as e:
            QMessageBox.warning(
                self, "Export impossible", f"{e}\n\nLe fichier est peut-être ouvert dans Excel."
            )
        else:
            self.statusBar().showMessage(f"Valeurs enregistrées dans {chemin}", 8000)

    def exporter_excel(self, chemin: str) -> None:
        """Toutes les valeurs clés des capteurs affichés."""
        lignes, capteurs, par_groupe = self._valeurs_affichees()
        informations = [
            ("Dossier", str(self.dossier.dossier)),
            ("Période", self._texte_limites()),
            ("Mesures", "Brutes, sans lissage"),
            ("Écart-type", "Comme ECARTYPE.STANDARD d'Excel"),
        ]
        if par_groupe:
            informations += [
                ("Moyenne d'un groupe", "Moyenne des moyennes des essais, chaque essai compte autant"),
                ("Écart-type d'un groupe", "Moyenne des écarts-types des essais"),
                ("Écart-type entre essais", "Écart-type des moyennes des essais"),
                ("Minimum et maximum d'un groupe", "Extrêmes de toutes les mesures du groupe"),
            ]
        for nom, formule in self.dossier.calcules.items():
            informations.append((f"Grandeur calculée : {nom}", formule.texte))
        ecrire_excel(chemin, lignes, capteurs, par_groupe, informations)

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
            mot = "affichés" if self._histogramme else "graphes"
            self.position.setText(f"{len(lignes)} {mot}" if lignes else "")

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
        self.action_groupe.setEnabled(
            self.groupes is not None and bool(self.liste_fichiers.coches())
        )
        self.action_supprimer_groupe.setEnabled(bool(actuel))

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
        if ouvrir(choix):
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
            choisie = menu.exec(liste.viewport().mapToGlobal(position))
            menu.deleteLater()
            if choisie is action:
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
        if config is None and self.choix_config.currentText() == self._config_auto:
            if self._histogramme:
                return Configuration([Histogramme(c, y=[c]) for c in self.dossier.capteurs])
            return Configuration([Graphe(c, y=[c]) for c in self.dossier.capteurs])
        return config

    def _remplir_configs(self, choisie: str) -> None:
        noms = self.configurations.noms if self.configurations else []
        self.choix_config.blockSignals(True)
        self.choix_config.clear()
        self.choix_config.addItems(noms)
        if self.dossier.capteurs and self._config_auto not in noms:
            self.choix_config.addItem(self._config_auto)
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
            element.setToolTip(g.description)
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
            self.reglages.setValue(self._cle_config, self.choix_config.currentText())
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
        if nom in self.configurations or nom == self._config_auto:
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
        self.reglages.setValue(self._cle_config, nom)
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
            f"Supprimer la configuration « {nom} » et son contenu ? Les CSV ne sont pas touchés."
        ):
            try:
                self.configurations.supprimer(nom)
            except OSError as e:
                QMessageBox.warning(self, "Suppression impossible", str(e))
                return
            self._remplir_configs("")
            self._charger_config()

    # ------------------------------------------------- graphes d'une configuration

    def graphe_compose(self) -> Graphe | Histogramme:
        """Le graphe ou l'histogramme décrit par l'onglet « Composer »."""
        compose = self._histogramme_saisi() if self._histogramme else self._graphe_saisi()
        return replace(compose, nom=self.nom_graphe.text().strip())

    def _histogramme_saisi(self) -> Histogramme:
        return self.reglages_histogramme.lire(self.liste_capteurs.coches())

    def _graphe_saisi(self) -> Graphe:
        return Graphe(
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

    def _composer(
        self, graphe: Graphe | Histogramme | None = None, modifie: str | None = None
    ) -> None:
        """Remplit l'onglet « Composer ». `modifie` : nom du graphe existant à remplacer."""
        graphe = graphe or (Histogramme() if self._histogramme else Graphe())
        self._graphe_modifie = modifie
        self.nom_graphe.setText(graphe.nom)
        self._remplir_composition(graphe)

    def _remplir_composition(self, graphe: Graphe | Histogramme) -> None:
        capteurs = self.dossier.capteurs
        if isinstance(graphe, Histogramme):
            self.liste_capteurs.remplir(capteurs, graphe.y)
            self.reglages_histogramme.definir(graphe)
            return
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
            self._composer()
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
        graphe.nom = graphe.nom or graphe.nom_par_defaut
        ancien = self._graphe_modifie if remplacer else None
        if any(g.nom == graphe.nom != ancien for g in config.graphes):
            QMessageBox.warning(
                self,
                "Nom déjà utilisé",
                f"« {nom_config} » contient déjà « {graphe.nom} ». "
                "Donnez un autre nom.",
            )
            return
        if remplacer:
            graphes = [graphe if g.nom == ancien else g for g in config.graphes]
        else:
            graphes = [*config.graphes, graphe]
        if self._ecrire_config(nom_config, replace(config, graphes=graphes)):
            self._composer()
            self._remplir_configs(nom_config)
            self.reglages.setValue(self._cle_config, nom_config)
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
        if self._histogramme:
            serie = SerieHistogrammes(self, self._capteurs_disponibles(), self._config().graphes)
            if ouvrir(serie):
                self._ajouter_a_la_config(serie.choisis())
            return
        choix = ChoixCapteurs(self, self._capteurs_disponibles(), self._config().graphes)
        if ouvrir(choix):
            self.ajouter_serie(choix.liste.coches(), choix.x(), choix.points.isChecked())

    def ajouter_serie(self, capteurs: list[str], x: str = TEMPS, points: bool = False) -> None:
        """Ajoute à la configuration un graphe par capteur, tous en fonction de x."""
        self._ajouter_a_la_config([Graphe(x=x, y=[c], points=points) for c in capteurs])

    def _ajouter_a_la_config(self, nouveaux: list[Graphe] | list[Histogramme]) -> None:
        """Donne à chacun son nom automatique, numéroté s'il est déjà pris."""
        config = self._config()
        noms = {g.nom for g in config.graphes}
        for graphe in nouveaux:
            base = nom = graphe.nom_par_defaut
            n = 2
            while nom in noms:
                nom, n = f"{base} ({n})", n + 1
            graphe.nom = nom
            noms.add(nom)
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
        if not self.tableau.isHidden():
            QApplication.clipboard().setText(self.tableau.texte())
            self.statusBar().showMessage("Tableau copié : Ctrl + V pour coller dans Excel.", 5000)
            return
        if not self.defilement_barres.isHidden():
            QApplication.clipboard().setImage(self.histogrammes.image())
            self.statusBar().showMessage("Image copiée : Ctrl + V pour coller dans PowerPoint ou Word.", 5000)
            return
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
        texte = f"{nb} images enregistrées dans :\n{dossier}"
        if sans_donnees:
            texte += "\n\nSans données dans les fichiers cochés, non exportés :\n"
            texte += "\n".join(sans_donnees)
        message = QMessageBox(QMessageBox.Icon.Information, "Export", texte, parent=self)
        montrer = message.addButton("Ouvrir le dossier", QMessageBox.ButtonRole.ActionRole)
        message.addButton(QMessageBox.StandardButton.Close).setText("Fermer")
        ouvrir(message)
        if message.clickedButton() is montrer:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(dossier)))

    def exporter_config(self, parent: Path) -> tuple[Path, int, list[str]]:
        """Une image par graphe de la configuration, dans un nouveau sous-dossier.

        Renvoie ce sous-dossier, le nombre d'images et les graphes sans données.
        """
        graphes, fichiers = self._config().graphes, self.liste_fichiers.coches()
        groupe = " + ".join(self._comparaison()) or self._groupe_actuel() or f"{len(fichiers)} fichiers"
        # Windows n'ouvre pas un fichier dont le chemin complet dépasse 259 caractères.
        place = CHEMIN_MAX - len(str(parent.absolute()))
        base = nom_de_fichier(f"{self.choix_config.currentText()} - {groupe}", place // 2)
        dossier, n = parent / base, 2
        while dossier.exists():  # ne jamais écraser un export précédent
            dossier, n = parent / f"{base} ({n})", n + 1
        dossier.mkdir(parents=True)

        zone = ZoneHistogrammes() if self._histogramme else ZoneGraphes()
        if not self._histogramme:
            zone.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
            zone.reprendre_couleurs(self.graphes)
            zone.show()
        avancement = QProgressDialog("Export des images…", "Annuler", 0, len(graphes), self)
        avancement.setWindowModality(Qt.WindowModality.WindowModal)
        self._minuterie.stop()  # pas de relecture des CSV pendant l'export
        nb, sans_donnees = 0, []
        chiffres = len(str(len(graphes)))
        place = CHEMIN_MAX - len(str(dossier.absolute())) - chiffres
        try:
            for i, graphe in enumerate(graphes):
                avancement.setValue(i)
                if avancement.wasCanceled():
                    break
                nom = str(dossier / f"{i + 1:0{chiffres}d} - {nom_de_fichier(graphe.nom, place)}.png")
                exporter = self._exporter_histogramme if self._histogramme else self._exporter_graphe
                if not exporter(zone, graphe, fichiers, nom):
                    sans_donnees.append(graphe.nom)
                    continue
                nb += 1
        finally:
            avancement.close()
            avancement.deleteLater()
            zone.liberer()
            if self.auto.isChecked():
                self._minuterie.start()
        return dossier, nb, sans_donnees

    def _exporter_graphe(self, zone: ZoneGraphes, graphe: Graphe, fichiers, chemin: str) -> bool:
        """Enregistre l'image du graphe. Faux s'il n'a pas de données."""
        largeur, hauteur = TAILLE_EXPORT
        donnees, _ = self._lire_courbes([graphe], fichiers)
        zone.tracer([graphe], fichiers, donnees, **self._habillage())
        if zone.vide:
            return False
        h = max(hauteur, zone.nb_cadres * hauteur // 2)
        zone.resize(largeur - zone.largeur_legende(largeur, h), h)
        QApplication.processEvents()  # mise en page avant l'image
        zone.exporter_png(chemin)
        return True

    def _exporter_histogramme(
        self, zone: ZoneHistogrammes, h: Histogramme, fichiers, chemin: str
    ) -> bool:
        lignes = self._lignes_histogrammes([h], fichiers)[0][0]
        zone.remplir([(lignes, h, self._note_histogramme(h))])
        if zone.vide:
            return False
        zone.exporter_png(chemin, *TAILLE_EXPORT)
        QApplication.processEvents()  # laisser vivre la fenêtre et son bouton « Annuler »
        return True

    # ----------------------------------------------------------------- divers

    def _confirmer(self, question: str) -> bool:
        reponse = QMessageBox.question(self, "Confirmation", question)
        return reponse == QMessageBox.StandardButton.Yes

    def _exporter(self) -> None:
        histogramme = self._histogramme
        chemin, _ = QFileDialog.getSaveFileName(
            self,
            "Exporter l'image",
            "histogramme.png" if histogramme else "graphes.png",
            "Image PNG (*.png)",
        )
        if chemin:
            try:
                (self.histogrammes if histogramme else self.graphes).exporter_png(chemin)
            except OSError as e:
                QMessageBox.warning(self, "Export impossible", str(e))

    def closeEvent(self, evenement) -> None:
        self.reglages.setValue("geometrie", self.saveGeometry())
        self.reglages.setValue("separateur", self.separateur.saveState())
        super().closeEvent(evenement)
