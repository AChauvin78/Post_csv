"""Configurations de la fenêtre principale : liste de graphes, défilement et onglet « Composer »."""

from collections.abc import Iterable
from dataclasses import replace

from PySide6.QtCore import QItemSelectionModel
from PySide6.QtWidgets import QInputDialog, QListWidgetItem, QMessageBox

from ..configurations import PAR_CAPTEUR, SUPERPOSE, Configuration, Graphe, Histogramme
from ..donnees import TEMPS
from ..widgets import ouvrir
from .commun import NOUVELLE_CONFIG, SANS_DONNEES
from .dialogues import ChoixCapteurs, SerieHistogrammes


class ChoixConfigurations:
    """Pour les graphes comme pour les histogrammes. Partie de `FenetrePrincipale`."""

    # ------------------------------------------------------------- configurations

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

    # -------------------------------------------------------- onglet « Composer »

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

    # ------------------------------------------------ graphes d'une configuration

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

    # ----------------------------------------------------------------- défilement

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
