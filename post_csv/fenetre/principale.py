"""Fenêtre principale : choix à gauche, graphes à droite."""

import json
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QMainWindow,
    QMessageBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ..capteurs import EditionCalcules, ReglageLissage
from ..configurations import CapteursCalcules, Configurations, Graphe, Groupes, Histogramme
from ..donnees import TEMPS, DossierCsv
from ..edition import EditionCourbes
from ..reperes import Limite
from ..theme import appliquer_theme
from ..widgets import ouvrir
from .affichage import Affichage
from .choix_configurations import ChoixConfigurations
from .choix_fichiers import ChoixFichiers
from .commun import AUCUN_ROUGE, CONFIG_AUTO, CONFIG_AUTO_HISTOGRAMMES, COURBES, HISTOGRAMME
from .export import Export
from .panneaux import Panneaux
from .valeurs import Valeurs

PERIODE_AUTO_MS = 2000  # entre deux vérifications du dossier, avec « Auto »


@dataclass
class Etat:
    """Ce qu'un onglet général retrouve quand on y revient."""

    config: str
    choisis: list[str]
    limites: tuple[Limite, Limite, str]
    composer: bool
    nom: str
    modifie: str | None


class FenetrePrincipale(
    Panneaux, ChoixFichiers, ChoixConfigurations, Affichage, Valeurs, Export, QMainWindow
):
    """État de l'outil, dossier ouvert et onglets généraux.

    Le reste est réparti par thème dans les classes parentes, une par fichier de ce dossier.
    Elles partagent toutes le même objet : les attributs sont créés ici ou dans `Panneaux`.
    """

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

    # -------------------------------------------------------------------- dossier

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

    # ----------------------------------------------------------- réglages retenus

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

    # --------------------------------------------------------- boîtes de dialogue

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

    # ------------------------------------------------------------------- recalage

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

    # -------------------------------------------------------------- actualisation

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

    # ----------------------------------------------------------- onglets généraux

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

    # --------------------------------------------------------------------- divers

    def changer_theme(self, sombre: bool) -> None:
        """Passe en clair ou en sombre, sans rien changer à ce qui est affiché."""
        appliquer_theme(QApplication.instance(), sombre)
        self.reglages.setValue("theme", "sombre" if sombre else "clair")
        self._nommer_theme()
        self.graphes.recolorer()
        self._annoter_listes(self.liste_fichiers.coches())

    def _confirmer(self, question: str) -> bool:
        reponse = QMessageBox.question(self, "Confirmation", question)
        return reponse == QMessageBox.StandardButton.Yes

    def closeEvent(self, evenement) -> None:
        self.reglages.setValue("geometrie", self.saveGeometry())
        self.reglages.setValue("separateur", self.separateur.saveState())
        super().closeEvent(evenement)
