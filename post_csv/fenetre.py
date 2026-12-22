"""Fenêtre principale : sélection à gauche, graphes à droite."""

from collections.abc import Iterable
from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QCompleter,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from .configurations import PAR_CAPTEUR, PAR_FICHIER, SUPERPOSE, Configuration, Configurations
from .donnees import TEMPS, DossierCsv
from .graphes import ZoneGraphes

PERIODE_AUTO_MS = 2000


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

    def annoter(self, remarques: dict[str, str]) -> None:
        """Grise les éléments cités et affiche la remarque en infobulle."""
        self.liste.blockSignals(True)
        for e in self._elements():
            remarque = remarques.get(e.text(), "")
            e.setToolTip(remarque or e.text())
            e.setData(
                Qt.ItemDataRole.ForegroundRole,
                Qt.GlobalColor.gray if remarque else None,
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


class FenetrePrincipale(QMainWindow):
    def __init__(self, dossier: Path | None, reglages: QSettings):
        super().__init__()
        self.reglages = reglages
        self.dossier: DossierCsv | None = None
        self.configurations: Configurations | None = None
        self.setWindowTitle("Post CSV")
        self.resize(1400, 850)

        separateur = QSplitter()
        separateur.addWidget(self._creer_panneau_selection())
        separateur.addWidget(self._creer_panneau_graphes())
        separateur.setStretchFactor(1, 1)
        separateur.setSizes([370, 1030])
        separateur.setCollapsible(0, False)
        separateur.setCollapsible(1, False)
        self.setCentralWidget(separateur)

        self._minuterie = QTimer(self, interval=PERIODE_AUTO_MS)
        self._minuterie.timeout.connect(self._actualiser_si_besoin)
        self.auto.toggled.connect(
            lambda actif: self._minuterie.start() if actif else self._minuterie.stop()
        )

        if geometrie := reglages.value("geometrie"):
            self.restoreGeometry(geometrie)
        if dossier:
            self.ouvrir_dossier(dossier)
        else:
            self._tracer()

    # ----------------------------------------------------------- construction

    def _creer_panneau_selection(self) -> QWidget:
        self.etiquette_dossier = QLabel()
        self.etiquette_dossier.setMinimumWidth(50)
        choisir = QPushButton("Choisir un dossier…")
        choisir.clicked.connect(self._choisir_dossier)

        self.liste_fichiers = ListeACocher("Filtrer les fichiers")
        self.liste_fichiers.modifiee.connect(self._tracer)

        self.axe_x = QComboBox(editable=True, insertPolicy=QComboBox.InsertPolicy.NoInsert)
        self.axe_x.setToolTip("Temps ou n'importe quel capteur. On peut taper pour chercher.")
        self.axe_x.completer().setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.axe_x.completer().setFilterMode(Qt.MatchFlag.MatchContains)
        self.axe_x.currentIndexChanged.connect(self._tracer)
        self.axe_x.lineEdit().editingFinished.connect(self._valider_axe_x)
        self.liste_y = ListeACocher("Filtrer les capteurs")
        self.liste_y.modifiee.connect(self._tracer)

        self.liste_configs = QListWidget()
        self.liste_configs.setToolTip("Double-cliquer pour charger la configuration")
        self.liste_configs.itemDoubleClicked.connect(lambda _: self._charger_config())
        self.liste_configs.itemSelectionChanged.connect(self._maj_boutons_config)
        self.bouton_charger = QPushButton("Charger")
        self.bouton_charger.setToolTip("Reprendre les fichiers, les capteurs et l'affichage")
        self.bouton_charger.clicked.connect(lambda: self._charger_config())
        self.bouton_groupe = QPushButton("Fichiers seuls")
        self.bouton_groupe.setToolTip("Changer de groupe de fichiers en gardant les capteurs")
        self.bouton_groupe.clicked.connect(lambda: self._charger_config(fichiers_seuls=True))
        self.bouton_supprimer = QPushButton("Supprimer")
        self.bouton_supprimer.clicked.connect(self._supprimer_config)
        self.bouton_enregistrer = QPushButton("Enregistrer la sélection…")
        self.bouton_enregistrer.clicked.connect(self._demander_enregistrement)

        def groupe(titre: str, *contenu) -> QGroupBox:
            boite = QGroupBox(titre, flat=True)
            disposition = QVBoxLayout(boite)
            disposition.setContentsMargins(0, 4, 0, 0)
            for c in contenu:
                if isinstance(c, QWidget):
                    disposition.addWidget(c)
                else:
                    disposition.addLayout(c)
            return boite

        def ligne(*widgets: QWidget) -> QHBoxLayout:
            disposition = QHBoxLayout()
            for w in widgets:
                disposition.addWidget(w)
            return disposition

        sections = QSplitter(Qt.Orientation.Vertical)
        sections.setChildrenCollapsible(False)
        sections.addWidget(groupe("Fichiers", self.liste_fichiers))
        sections.addWidget(
            groupe("Capteurs", QLabel("Axe X"), self.axe_x, QLabel("Axe Y"), self.liste_y)
        )
        sections.addWidget(
            groupe(
                "Configurations",
                self.bouton_enregistrer,
                self.liste_configs,
                ligne(self.bouton_charger, self.bouton_groupe, self.bouton_supprimer),
            )
        )
        sections.setSizes([240, 330, 210])

        panneau = QWidget()
        panneau.setMinimumWidth(300)
        disposition = QVBoxLayout(panneau)
        disposition.addWidget(choisir)
        disposition.addWidget(self.etiquette_dossier)
        disposition.addWidget(sections, 1)
        return panneau

    def _creer_panneau_graphes(self) -> QWidget:
        self.disposition_graphes = QComboBox()
        self.disposition_graphes.addItem("Un graphe par capteur", PAR_CAPTEUR)
        self.disposition_graphes.addItem("Un graphe par fichier", PAR_FICHIER)
        self.disposition_graphes.addItem("Tout sur un seul graphe", SUPERPOSE)
        self.disposition_graphes.currentIndexChanged.connect(self._tracer)
        self.points = QCheckBox("Points", toolTip="Tracer des points au lieu de lignes")
        self.points.toggled.connect(self._tracer)

        actualiser = QPushButton("Actualiser (F5)", toolTip="Relire les CSV modifiés ou ajoutés")
        actualiser.setShortcut(QKeySequence("F5"))
        actualiser.clicked.connect(self.actualiser)
        self.auto = QCheckBox("Auto", toolTip="Actualiser dès qu'un CSV du dossier change")
        vue = QPushButton("Vue complète", toolTip="Annuler le zoom")
        exporter = QPushButton("Exporter en PNG…")
        exporter.clicked.connect(self._exporter)

        self.graphes = ZoneGraphes()
        vue.clicked.connect(self.graphes.vue_complete)
        self.defilement = QScrollArea(widgetResizable=True)
        self.defilement.setFrameShape(QScrollArea.Shape.NoFrame)
        self.defilement.setWidget(self.graphes)
        self.message_vide = QLabel(alignment=Qt.AlignmentFlag.AlignCenter, wordWrap=True)
        self.message_vide.setStyleSheet("color: #666666; font-size: 14pt; background: white;")

        barre = QHBoxLayout()
        for w in (self.disposition_graphes, self.points):
            barre.addWidget(w)
        barre.addStretch()
        for w in (self.auto, actualiser, vue, exporter):
            barre.addWidget(w)

        panneau = QWidget()
        disposition = QVBoxLayout(panneau)
        disposition.addLayout(barre)
        disposition.addWidget(self.defilement, 1)
        disposition.addWidget(self.message_vide, 1)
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
        self.reglages.setValue("dossier", str(chemin))
        self.etiquette_dossier.setText(Path(chemin).name)
        self.etiquette_dossier.setToolTip(str(chemin))
        self.bouton_enregistrer.setEnabled(self.configurations is not None)
        self._remplir_listes(Configuration())
        self._remplir_configs()
        self._tracer()

    def actualiser(self) -> None:
        """Relit les CSV du disque en gardant la sélection et le zoom."""
        if not self.dossier:
            return
        selection = self.selection()
        try:
            self.dossier.actualiser()
        except OSError as e:
            self.auto.setChecked(False)
            QMessageBox.warning(self, "Actualisation impossible", str(e))
            return
        self._remplir_listes(selection)
        self._tracer()

    def _actualiser_si_besoin(self) -> None:
        try:
            if self.dossier and (self.dossier.a_change() or self.dossier.erreurs):
                self.actualiser()
        except OSError:
            pass  # dossier momentanément inaccessible (réseau) : nouvel essai plus tard

    # -------------------------------------------------------------- sélection

    def selection(self) -> Configuration:
        return Configuration(
            fichiers=self.liste_fichiers.coches(),
            x=self.axe_x.itemText(self.axe_x.currentIndex()) or TEMPS,
            y=self.liste_y.coches(),
            disposition=self.disposition_graphes.currentData(),
            points=self.points.isChecked(),
        )

    def _valider_axe_x(self) -> None:
        """Accepte un nom tapé au clavier, sinon revient au choix précédent."""
        index = self.axe_x.findText(self.axe_x.currentText())
        if index >= 0:
            self.axe_x.setCurrentIndex(index)
        else:
            self.axe_x.setEditText(self.axe_x.itemText(self.axe_x.currentIndex()))

    def _remplir_listes(self, config: Configuration) -> None:
        capteurs = self.dossier.capteurs
        self.liste_fichiers.remplir(self.dossier.fichiers, config.fichiers)
        self.liste_y.remplir(capteurs, config.y)
        self.axe_x.blockSignals(True)
        self.axe_x.clear()
        self.axe_x.addItems([TEMPS, *capteurs])
        self.axe_x.setCurrentIndex(max(0, self.axe_x.findText(config.x)))
        self.axe_x.blockSignals(False)

    def _tracer(self) -> None:
        config = self.selection()
        donnees = {}
        if self.dossier and config.fichiers:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                donnees = {f: self.dossier.charger(f) for f in config.fichiers}
            finally:
                QApplication.restoreOverrideCursor()
        manquants = self.graphes.tracer(config, donnees)
        self._annoter_listes(config)

        pret = bool(config.fichiers and config.y)
        self.defilement.setVisible(pret)
        self.message_vide.setVisible(not pret)
        self.message_vide.setText(self._consigne(config))
        self._afficher_etat(config, manquants)

    def _consigne(self, config: Configuration) -> str:
        if not self.dossier:
            return "Choisissez le dossier qui contient vos fichiers CSV."
        if not self.dossier.fichiers:
            return "Ce dossier ne contient aucun fichier CSV."
        if not config.fichiers:
            return "Cochez un ou plusieurs fichiers, ou chargez une configuration."
        return "Cochez un ou plusieurs capteurs pour l'axe Y."

    def _annoter_listes(self, config: Configuration) -> None:
        if not self.dossier:
            return
        self.liste_fichiers.annoter(
            {f: f"Lecture impossible : {e}" for f, e in self.dossier.erreurs.items()}
        )
        choisis = [self.dossier.capteurs_par_fichier[f] for f in config.fichiers]
        absents = {
            c: "Absent des fichiers cochés"
            for c in self.dossier.capteurs
            if choisis and not any(c in capteurs for capteurs in choisis)
        }
        self.liste_y.annoter(absents)

    def _afficher_etat(self, config: Configuration, manquants: list[str]) -> None:
        messages = []
        if self.dossier and self.dossier.erreurs:
            messages.append("Lecture impossible : " + ", ".join(self.dossier.erreurs))
        if manquants:
            suite = f" et {len(manquants) - 3} autres" if len(manquants) > 3 else ""
            messages.append("Pas de données pour " + ", ".join(manquants[:3]) + suite)
        if not messages:
            messages.append(
                f"Fichiers cochés : {len(config.fichiers)}, capteurs en Y : {len(config.y)}. "
                "Molette : zoom, glisser : déplacer, clic droit + glisser : étirer un axe."
            )
        self.statusBar().showMessage(".  ".join(messages))

    # --------------------------------------------------------- configurations

    def _remplir_configs(self, selectionnee: str = "") -> None:
        self.liste_configs.clear()
        if self.configurations:
            self.liste_configs.addItems(self.configurations.noms)
        for e in self.liste_configs.findItems(selectionnee, Qt.MatchFlag.MatchExactly):
            self.liste_configs.setCurrentItem(e)
        self._maj_boutons_config()

    def _config_choisie(self) -> str | None:
        elements = self.liste_configs.selectedItems()
        return elements[0].text() if elements else None

    def _maj_boutons_config(self) -> None:
        for b in (self.bouton_charger, self.bouton_groupe, self.bouton_supprimer):
            b.setEnabled(self._config_choisie() is not None)

    def _demander_enregistrement(self) -> None:
        nom, valide = QInputDialog.getText(
            self, "Enregistrer la sélection", "Nom de la configuration :",
            text=self._config_choisie() or "",
        )  # fmt: skip
        nom = nom.strip()
        if not valide or not nom:
            return
        if nom in self.configurations and not self._confirmer(
            f"La configuration « {nom} » existe déjà. La remplacer ?"
        ):
            return
        self.enregistrer_config(nom)

    def enregistrer_config(self, nom: str) -> None:
        try:
            self.configurations.enregistrer(nom, self.selection())
        except OSError as e:
            QMessageBox.warning(self, "Enregistrement impossible", str(e))
            return
        self._remplir_configs(nom)

    def _supprimer_config(self) -> None:
        nom = self._config_choisie()
        if self._confirmer(f"Supprimer la configuration « {nom} » ? Les CSV ne sont pas touchés."):
            try:
                self.configurations.supprimer(nom)
            except OSError as e:
                QMessageBox.warning(self, "Suppression impossible", str(e))
            self._remplir_configs()

    def _charger_config(self, fichiers_seuls: bool = False) -> None:
        nom = self._config_choisie()
        if nom is None:
            return
        config = self.configurations[nom]
        if fichiers_seuls:
            actuelle = self.selection()
            actuelle.fichiers = config.fichiers
        else:
            actuelle = config
            for widget in (self.disposition_graphes, self.points):
                widget.blockSignals(True)
            index = self.disposition_graphes.findData(config.disposition)
            self.disposition_graphes.setCurrentIndex(max(0, index))
            self.points.setChecked(config.points)
            for widget in (self.disposition_graphes, self.points):
                widget.blockSignals(False)
        self._remplir_listes(actuelle)
        self._tracer()

        connus = {TEMPS, *self.dossier.capteurs}
        introuvables = [f for f in actuelle.fichiers if f not in self.dossier.fichiers]
        introuvables += [c for c in (actuelle.x, *actuelle.y) if c not in connus]
        if introuvables:
            QMessageBox.warning(
                self,
                "Configuration incomplète",
                "Introuvable dans le dossier :\n" + "\n".join(introuvables),
            )

    def _confirmer(self, question: str) -> bool:
        reponse = QMessageBox.question(self, "Confirmation", question)
        return reponse == QMessageBox.StandardButton.Yes

    # ----------------------------------------------------------------- divers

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
        super().closeEvent(evenement)
