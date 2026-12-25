"""Fenêtres « Grandeurs calculées » et « Lissage »."""

from collections.abc import Callable, Iterable

import numpy as np
from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QDialog,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QWidget,
)

from .calculs import FONCTIONS, Formule, valeurs_cles
from .configurations import CapteursCalcules
from .donnees import TEMPS, DossierCsv
from .theme import habiller, visible
from .couleurs import ROUGE
from .widgets import ListeACocher, colonne, etirer, ligne, titre


class EditionCalcules(QDialog):
    """Crée, modifie et supprime les grandeurs calculées. `changer` est appelée après chaque écriture."""

    def __init__(
        self,
        parent: QWidget,
        calcules: CapteursCalcules,
        dossier: DossierCsv,
        changer: Callable[[], None],
        graphes_utilisant: Callable[[str], list[str]],
    ):
        super().__init__(parent)
        self._calcules, self._dossier, self._changer = calcules, dossier, changer
        self._graphes_utilisant = graphes_utilisant
        self.setWindowTitle("Grandeurs calculées")
        self.resize(860, 560)

        self.liste = QListWidget()
        self.liste.currentItemChanged.connect(lambda *_: self._montrer())
        self.nouveau = habiller(QPushButton("Nouveau"), "ajouter")
        self.nouveau.clicked.connect(self._vider)
        self.bouton_supprimer = habiller(QPushButton("Supprimer"), "supprimer")
        self.bouton_supprimer.clicked.connect(self._demander_suppression)
        gauche = colonne(
            QWidget(), titre("Grandeurs calculées"), self.liste, ligne(self.nouveau, self.bouton_supprimer)
        )

        self.nom = QLineEdit(placeholderText="Par exemple : Écart de pression (bar)")
        self.formule = QLineEdit(placeholderText="Par exemple : [Sortie (bar)] - [Entrée (bar)]")
        self.nom.textChanged.connect(self._verifier)
        self.formule.textChanged.connect(self._verifier)
        aide = QLabel(
            "Opérations : + - * / ^ et parenthèses. Fonctions : "
            + ", ".join(FONCTIONS)
            + ". Exemple : max([A] ; [B]).",
            wordWrap=True,
        )
        aide.setObjectName("aide")
        self.filtre = QLineEdit(placeholderText="Filtrer les capteurs", clearButtonEnabled=True)
        self.filtre.textChanged.connect(self._filtrer)
        self.capteurs = QListWidget()
        self.capteurs.setToolTip("Double-cliquer pour insérer le capteur dans la formule")
        self.capteurs.itemDoubleClicked.connect(lambda e: self.inserer(e.text()))
        self.etat = QLabel(wordWrap=True)
        self.etat.setMinimumHeight(48)
        self.etat.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.bouton_enregistrer = habiller(QPushButton(), "enregistrer", "doux")
        self.bouton_enregistrer.clicked.connect(self.enregistrer)
        fermer = QPushButton("Fermer")
        fermer.clicked.connect(self.accept)
        for bouton in (self.nouveau, self.bouton_supprimer, self.bouton_enregistrer, fermer):
            bouton.setAutoDefault(False)
        droite = colonne(
            QWidget(),
            titre("Nom, avec l'unité"),
            self.nom,
            titre("Formule"),
            self.formule,
            aide,
            self.etat,
            titre("Double-cliquer pour insérer un capteur"),
            self.filtre,
            self.capteurs,
            etirer(ligne(self.bouton_enregistrer, fermer)),
        )
        disposition = QHBoxLayout(self)
        disposition.addWidget(gauche, 2)
        disposition.addWidget(droite, 3)
        self._remplir("")
        if self.liste.count():
            self.liste.setCurrentRow(0)
        self._montrer()

    # -------------------------------------------------------------- contenu

    def _remplir(self, choisi: str) -> None:
        with QSignalBlocker(self.liste):
            self.liste.clear()
            self.liste.addItems(self._calcules.formules)
            for e in self.liste.findItems(choisi, Qt.MatchFlag.MatchExactly):
                self.liste.setCurrentItem(e)
        self.capteurs.clear()
        self.capteurs.addItems([TEMPS, *self._dossier.capteurs])
        self._filtrer()

    def _filtrer(self) -> None:
        texte = self.filtre.text().lower()
        for i in range(self.capteurs.count()):
            e = self.capteurs.item(i)
            e.setHidden(texte not in e.text().lower())

    def _choisi(self) -> str:
        element = self.liste.currentItem()
        return element.text() if element else ""

    def _montrer(self) -> None:
        nom = self._choisi()
        self.nom.setText(nom)
        self.formule.setText(self._calcules.formules[nom].texte if nom else "")
        self._verifier()

    def _vider(self) -> None:
        self.liste.setCurrentRow(-1)
        self._montrer()
        self.nom.setFocus()

    def inserer(self, capteur: str) -> None:
        self.formule.insert(f"[{capteur}]")
        self.formule.setFocus()

    # --------------------------------------------------------- vérification

    def _lire(self) -> tuple[str, Formule]:
        """Nom et formule saisis ; ValueError s'ils ne conviennent pas."""
        nom, formule = self.nom.text().strip(), Formule(self.formule.text())
        connus = {TEMPS, *self._dossier.capteurs, *self._calcules.formules}
        if inconnus := [c for c in formule.capteurs if c not in connus]:
            raise ValueError("capteur inconnu : " + ", ".join(inconnus))
        if not nom:
            raise ValueError("il reste à donner un nom à cette grandeur")
        if nom.count("[") != nom.count("]"):
            raise ValueError("le nom a un crochet ouvert ou fermé en trop")
        if nom == TEMPS or (nom in self._dossier.capteurs and nom not in self._dossier.calcules):
            raise ValueError(f"« {nom} » existe déjà dans les CSV, choisir un autre nom")
        if boucle := {nom, *self._calcules.utilisateurs(nom)} & set(formule.capteurs):
            raise ValueError(f"« {min(boucle)} » dépend de « {nom} » : le calcul tournerait en rond")
        return nom, formule

    def _verifier(self) -> None:
        nom = self.nom.text().strip()
        existe = nom in self._calcules.formules
        self.bouton_supprimer.setEnabled(bool(self._choisi()))
        self.bouton_enregistrer.setText("Enregistrer la modification" if existe else "Créer cette grandeur")
        vide = not self.formule.text().strip()
        try:
            _, formule = self._lire()
            texte, valable = self._essayer(formule), True
        except ValueError as e:
            texte, valable = "" if vide else f"À corriger : {e}.", False
        self.etat.setStyleSheet("" if valable else f"color: {visible(ROUGE).name()};")
        self.etat.setText(texte)
        self.bouton_enregistrer.setEnabled(valable)

    def _essayer(self, formule: Formule) -> str:
        """Où le calcul est possible, avec un exemple pour repérer une erreur d'unité."""
        par_fichier = self._dossier.capteurs_par_fichier
        possibles = [f for f, c in par_fichier.items() if {TEMPS, *c}.issuperset(formule.capteurs)]
        texte = f"Calculable dans {len(possibles)} fichiers sur {len(par_fichier)}."
        for f in possibles[:1]:
            colonnes = self._dossier.charger(f)
            if not colonnes:
                continue
            cles = valeurs_cles(formule.calculer(colonnes))
            texte += f"\nExemple, {f} : " + (
                f"de {cles.mini:.5g} à {cles.maxi:.5g}, moyenne {cles.moyenne:.5g}."
                if cles
                else "aucune valeur, le calcul est impossible ou les capteurs ne sont pas "
                "mesurés aux mêmes instants."
            )
        return texte

    # ------------------------------------------------------------- écriture

    def enregistrer(self) -> None:
        nom, formule = self._lire()
        try:
            self._calcules.enregistrer(nom, formule)
        except OSError as e:
            QMessageBox.warning(self, "Enregistrement impossible", str(e))
            return
        self._changer()
        self._remplir(nom)
        self._montrer()

    def _demander_suppression(self) -> None:
        nom = self._choisi()
        utilisations = [f"grandeur « {n} »" for n in sorted(self._calcules.utilisateurs(nom))]
        utilisations += [f"graphe ou histogramme « {g} »" for g in self._graphes_utilisant(nom)]
        question = f"Supprimer la grandeur calculée « {nom} » ?"
        if utilisations:
            question += "\n\nElle ne sera plus disponible pour :\n" + "\n".join(utilisations[:10])
            if len(utilisations) > 10:
                question += f"\net {len(utilisations) - 10} de plus"
        if QMessageBox.question(self, "Confirmation", question) == QMessageBox.StandardButton.Yes:
            self.supprimer(nom)

    def supprimer(self, nom: str) -> None:
        try:
            self._calcules.supprimer(nom)
        except OSError as e:
            QMessageBox.warning(self, "Suppression impossible", str(e))
            return
        self._changer()
        self._remplir("")
        self._vider()


class ReglageLissage(QDialog):
    """Durée de la moyenne glissante et capteurs concernés. Chaque changement s'affiche aussitôt."""

    def __init__(
        self,
        parent: QWidget,
        lissages: dict[str, float],
        capteurs: list[str],
        affiches: Iterable[str],
        cadence: float,
        appliquer: Callable[[dict[str, float]], None],
    ):
        super().__init__(parent)
        self._appliquer = appliquer
        self.setWindowTitle("Lissage")
        self.resize(420, 520)
        affiches = [c for c in capteurs if c in set(affiches)]
        aide = QLabel(
            "Remplace chaque mesure par la moyenne des mesures voisines, sur la durée choisie. "
            "Les CSV ne changent pas, le nom du capteur indique qu'il est lissé, et l'onglet "
            "« Histogramme » garde les mesures brutes.",
            wordWrap=True,
        )
        aide.setObjectName("aide")
        self.duree = QDoubleSpinBox(decimals=3, maximum=1e6, suffix=" s", specialValueText="Aucun")
        self.duree.setStepType(QAbstractSpinBox.StepType.AdaptiveDecimalStepType)
        self.duree.setKeyboardTracking(False)
        self.duree.setValue(max(lissages.values(), default=0.0))
        repere = QLabel(
            f"Une mesure toutes les {cadence:.3g} s environ : en dessous de {2 * cadence:.3g} s, "
            "le lissage n'a pas d'effet."
            if np.isfinite(cadence)
            else "",
            wordWrap=True,
        )
        repere.setObjectName("aide")
        self.liste = ListeACocher("Filtrer les capteurs")
        # Les capteurs affichés d'abord : ce sont en général eux que l'on veut lisser.
        self.liste.remplir(dict.fromkeys([*affiches, *capteurs]), lissages or affiches)
        self.duree.valueChanged.connect(lambda _: self._changer())
        self.liste.modifiee.connect(self._changer)
        arreter = QPushButton("Ne plus lisser")
        arreter.clicked.connect(lambda: self.duree.setValue(0))
        fermer = QPushButton("Fermer")
        fermer.clicked.connect(self.accept)
        colonne(
            self,
            aide,
            etirer(ligne(titre("Durée"), self.duree)),
            repere,
            titre("Capteurs à lisser"),
            self.liste,
            ligne(arreter, fermer),
        )
        for bouton in self.findChildren(QPushButton):  # Entrée valide la durée, rien d'autre
            bouton.setAutoDefault(False)

    def _changer(self) -> None:
        duree = self.duree.value()
        self._appliquer({c: duree for c in self.liste.coches()} if duree else {})
