"""Choix des fichiers dans la fenêtre principale : groupes, comparaison et mise en rouge."""

from collections.abc import Iterable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QInputDialog, QListWidgetItem, QMenu, QMessageBox

from ..habillage import sans_extension
from ..widgets import ouvrir
from .commun import AUCUN_ROUGE, FICHIER, GROUPE
from .dialogues import ChoixComparaison


class ChoixFichiers:
    """Quels fichiers sont affichés, et ce qui leur donne leur couleur. Partie de `FenetrePrincipale`."""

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

    def _groupe_resume(self) -> str:
        """Groupe formé par les fichiers cochés, avec ou sans ceux en rouge ; vide sinon."""
        if not self.groupes or self._compares:
            return ""
        presents = set(self.dossier.fichiers)
        reste = set(self.liste_fichiers.coches()) - self._fichiers_rouges()
        exacts = (n for n in self.groupes.noms if set(self.groupes[n]) & presents == reste)
        return self._groupe_actuel() or next(exacts, "")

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

    # -------------------------------------------------------------- mise en rouge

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
