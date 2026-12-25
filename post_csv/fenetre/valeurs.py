"""Histogrammes de la fenêtre principale : valeurs clés par essai ou par groupe."""

from dataclasses import asdict, replace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from ..calculs import VALEURS, rassembler, valeurs_cles
from ..configurations import PAR_ESSAI, PAR_GROUPE, Histogramme
from ..couleurs import ROUGE, nuance
from ..habillage import AUTRES, sans_extension
from ..histogramme import Ligne
from ..tableau import tableau
from .commun import GROUPE


class Valeurs:
    """Prépare les lignes des histogrammes et du tableau. Partie de `FenetrePrincipale`."""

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
