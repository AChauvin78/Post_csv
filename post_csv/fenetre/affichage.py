"""Lecture des mesures choisies, affichage et messages de la fenêtre principale."""

import json
from dataclasses import replace

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from ..calculs import lisser
from ..configurations import Graphe
from ..donnees import TEMPS
from ..graphes import bande_possible
from ..legende import largeur_colonne
from ..reperes import EXTREMITE, FIXE, Limite, instant
from ..theme import neutre
from .commun import SANS_DONNEES


class Affichage:
    """Des fichiers et des graphes choisis à ce qui est affiché. Partie de `FenetrePrincipale`."""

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
        self.bouton_lissage.setText(
            f"Lissage ({nb} capteur{'s' if nb > 1 else ''})…" if nb else "Lissage…"
        )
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

    # ------------------------------------------------------------------ affichage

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
            return (
                f"Créez une configuration avec « Gérer », « Nouvelle… », puis ajoutez-y des {mot}s."
            )
        elif not self._config().graphes:
            return (
                f"Cette configuration est vide : créez un {mot} par capteur, "
                "ou composez-en un avec « Ajouter… »."
            )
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
            element.setData(Qt.ItemDataRole.ForegroundRole, neutre("encre_inactive") if vide else None)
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
