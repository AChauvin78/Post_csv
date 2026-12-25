"""Construction des panneaux de la fenêtre principale."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMenu,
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

from ..configurations import PAR_CAPTEUR, PAR_FICHIER, SUPERPOSE
from ..graphes import ZoneGraphes
from ..habillage import BANDE_ET_COURBES, BANDE_SEULE
from ..histogramme import ZoneHistogrammes
from ..tableau import Tableau
from ..theme import est_sombre, habiller, poser_icone
from ..widgets import (
    BoutonMenu,
    ListeACocher,
    ZoneDefilante,
    carte,
    colonne,
    ligne,
    liste_cherchable,
    titre,
)
from .commun import AUCUN_ROUGE, HISTOGRAMME
from .dialogues import ChoixLimite, ReglagesHistogramme, choix_axe_x


class Panneaux:
    """Barre du haut, choix à gauche, graphes à droite. Partie de `FenetrePrincipale`."""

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
        self.bouton_theme = QPushButton()
        self.bouton_theme.clicked.connect(lambda: self.changer_theme(not est_sombre()))
        self._nommer_theme()
        self.bouton_basculer = QPushButton()
        self.bouton_basculer.clicked.connect(self.basculer)
        barre = ligne(self.mode)
        barre.addSpacing(12)
        barre.addWidget(self.bouton_basculer)
        barre.addStretch()
        barre.addWidget(self.etiquette_dossier)
        barre.addSpacing(6)
        barre.addWidget(choisir)
        barre.addSpacing(2)
        barre.addWidget(self.bouton_theme)
        barre.setContentsMargins(10, 6, 10, 0)
        return barre

    def _creer_panneau_selection(self) -> QWidget:
        """Configurations et composition en haut, fichiers en bas."""
        self.onglets = QTabWidget()
        self.onglets.addTab(self._creer_onglet_configuration(), "Configuration")
        self.onglets.addTab(self._creer_onglet_composer(), "Composer un graphe")
        for i in range(self.onglets.count()):
            self.onglets.widget(i).layout().setContentsMargins(3, 9, 3, 3)

        sections = QSplitter(Qt.Orientation.Vertical)
        sections.setChildrenCollapsible(False)
        sections.setHandleWidth(8)
        sections.addWidget(carte(self.onglets))
        sections.addWidget(carte(self._creer_choix_fichiers()))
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

    def _creer_choix_fichiers(self) -> QWidget:
        """Groupes, liste des fichiers, mise en rouge et bande de référence."""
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
            "Elle est plus claire là où il manque des essais, et s'arrête là où il reste moins de "
            "3 essais, ou moins de la moitié du groupe."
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
        return fichiers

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
        self.bouton_par_capteur = habiller(QPushButton(), "serie", "doux")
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
        """Commandes et limites de temps, au-dessus des graphes ou des histogrammes."""
        affichage = self._creer_affichage()
        panneau = QWidget()
        disposition = QVBoxLayout(panneau)
        disposition.setContentsMargins(6, 10, 10, 4)
        disposition.addLayout(self._creer_commandes())
        disposition.addLayout(self._creer_limites())
        disposition.addWidget(affichage, 1)
        return panneau

    def _creer_commandes(self) -> QHBoxLayout:
        """Défilement, actualisation, copie et export."""
        self.bouton_precedent = habiller(QPushButton("Précédent", toolTip="Alt + ←"), "precedent")
        self.bouton_precedent.setShortcut(QKeySequence("Alt+Left"))
        self.bouton_precedent.clicked.connect(lambda: self._defiler(-1))
        self.bouton_suivant = habiller(QPushButton("Suivant", toolTip="Alt + →"), "suivant")
        self.bouton_suivant.setLayoutDirection(Qt.LayoutDirection.RightToLeft)  # flèche à droite
        self.bouton_suivant.setShortcut(QKeySequence("Alt+Right"))
        self.bouton_suivant.clicked.connect(lambda: self._defiler(1))
        self.position = QLabel()
        self.navigation = (self.bouton_precedent, self.bouton_suivant, self.position)

        actualiser = habiller(
            QPushButton("Actualiser", toolTip="Relire les CSV modifiés ou ajoutés (F5)"), "actualiser"
        )
        actualiser.setShortcut(QKeySequence("F5"))
        actualiser.clicked.connect(self.actualiser)
        self.auto = QCheckBox("Auto", toolTip="Actualiser dès qu'un CSV du dossier change")
        self.bouton_vue = habiller(QPushButton("Vue complète", toolTip="Annuler le zoom"), "vue")
        self.bouton_vue.clicked.connect(self.graphes.vue_complete)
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

        actions = ligne(*self.navigation)
        vues = ligne(self.bouton_barres, self.bouton_tableau)
        vues.setSpacing(0)
        actions.addLayout(vues)
        actions.addStretch()
        for w in (self.auto, actualiser, self.bouton_vue, self.bouton_copier, self.bouton_exporter):
            actions.addWidget(w)
        return actions

    def _creer_limites(self) -> QHBoxLayout:
        """Début, fin et recalage des essais."""
        self.debut = ChoixLimite("Afficher de", "Début du fichier")
        self.fin = ChoixLimite("à", "Fin du fichier")
        self.debut.modifiee.connect(self._tracer)
        self.fin.modifiee.connect(self._tracer)

        self.origine = QComboBox()
        self.origine.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.origine.setToolTip(
            "Prendre ce temps d'intérêt comme temps 0 de chaque essai, pour les superposer"
        )
        self._proposer_origines([])
        self.origine.currentIndexChanged.connect(self._tracer)

        limites = ligne(self.debut, self.fin, QLabel("Recaler sur"), self.origine)
        limites.addStretch()
        return limites

    def _creer_affichage(self) -> QWidget:
        """Graphes et leur légende, histogrammes, tableau, ou message s'il n'y a rien à montrer."""
        self.graphes = ZoneGraphes()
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

        traces = ligne(self.defilement, self.panneau_legende)
        traces.setSpacing(0)
        traces.setStretch(0, 1)
        cadre = carte(traces, self.defilement_barres, self.tableau, self.message_vide)
        cadre.layout().setContentsMargins(4, 4, 4, 4)
        return cadre

    def _nommer_theme(self) -> None:
        """Le bouton montre le thème qu'il propose."""
        poser_icone(self.bouton_theme, "soleil" if est_sombre() else "lune")
        self.bouton_theme.setToolTip(
            "Passer en mode clair"
            if est_sombre()
            else "Passer en mode sombre. Les images copiées et exportées restent sur fond blanc."
        )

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
        poser_icone(self.bouton_basculer, "courbes" if self._histogramme else "barres")
        self.bouton_basculer.setToolTip(
            "Les mêmes capteurs et les mêmes fichiers, sur la même période. "
            "Recliquer ramène ici, sans rien changer aux configurations."
        )
        self.action_exporter_config.setText(f"Tous les {mot}s de la configuration…")
