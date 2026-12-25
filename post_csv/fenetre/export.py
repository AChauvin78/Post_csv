"""Copie et export des images et des valeurs depuis la fenêtre principale."""

import re
from pathlib import Path

from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QProgressDialog

from ..configurations import Graphe, Histogramme
from ..graphes import ZoneGraphes
from ..histogramme import ZoneHistogrammes
from ..tableau import ecrire_excel
from ..widgets import ouvrir

CHEMIN_MAX = 245  # caractères, avec une marge pour l'extension et le numéro
TAILLE_EXPORT = (1280, 720)  # format 16/9 d'une diapositive


def nom_de_fichier(texte: str, longueur: int = 100) -> str:
    """Retire les caractères interdits par Windows : « m3/h » devient « m3-h »."""
    nom = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", texte)
    return nom[: min(100, max(20, longueur))].strip(" .") or "sans nom"


class Export:
    """Presse-papiers, images PNG et classeur Excel. Partie de `FenetrePrincipale`."""

    def copier(self, nom: str | None = None) -> None:
        """Met dans le presse-papiers le graphe nommé, ou tout ce qui est affiché."""
        if not self.tableau.isHidden():
            QApplication.clipboard().setText(self.tableau.texte())
            self.statusBar().showMessage("Tableau copié : Ctrl + V pour coller dans Excel.", 5000)
            return
        if not self.defilement_barres.isHidden():
            QApplication.clipboard().setImage(self.histogrammes.image())
            quoi = "Image copiée"
        elif self.defilement.isHidden():
            return
        else:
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

    # ---------------------------------------------------------------------- Excel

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
