"""Copie et export des images."""

import gc

import pyqtgraph as pg
from PySide6.QtCore import QEvent, QTimer
from PySide6.QtGui import QClipboard, QImage
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox

from pilotage import choisir_graphes, cocher
from post_csv.configurations import Graphe
from post_csv.donnees import TEMPS
from post_csv.legende import largeur_colonne


def test_exporter_toute_la_configuration(fenetre, tmp_path):
    f = fenetre
    cocher(f.liste_fichiers, "a.csv")
    f.enregistrer_groupe("M1")
    f.creer_config("Vitesse m/s")
    f.ajouter_serie(["P", "R"])
    f.ajouter_serie(["P"], "Q", True)
    dossier, nb, sans_donnees = f.exporter_config(tmp_path / "export")
    assert (dossier.name, nb, sans_donnees) == ("Vitesse m-s - M1", 2, ["R"])
    assert sorted(p.name for p in dossier.iterdir()) == ["1 - P.png", "3 - P - Q.png"]
    image = QImage(str(dossier / "1 - P.png"))
    assert (image.width(), image.height()) == (2560, 1440)
    assert f.exporter_config(tmp_path / "export")[0].name == "Vitesse m-s - M1 (2)"


def test_copier(fenetre, monkeypatch):
    f = fenetre
    copies = []
    monkeypatch.setattr(QClipboard, "setImage", lambda _, image: copies.append(image))
    f.copier()
    assert copies == []  # rien d'affiché
    f.onglets.setCurrentIndex(0)
    cocher(f.liste_fichiers, "a.csv")
    f.creer_config("A")
    f.ajouter_serie(["P", "Q"])
    choisir_graphes(f, "P", "Q")
    QApplication.processEvents()
    f.bouton_copier.click()
    f.copier("Q")
    tout, un = copies
    assert tout.width() > 2 * f.graphes.width()  # la légende est à côté
    assert tout.width() - 2 * f.graphes.width() == 2 * largeur_colonne(f.graphes.legende.entrees)
    assert un.height() < 0.6 * tout.height()


def test_export_et_dialogues_liberent_la_memoire(fenetre, tmp_path):
    f = fenetre
    f.onglets.setCurrentIndex(0)
    cocher(f.liste_fichiers, "a.csv", "b.csv")
    f.creer_config("Mesures", f._config().graphes)

    def restants():
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        gc.collect()
        return (
            sum(isinstance(o, pg.PlotItem) for o in gc.get_objects()),
            len(f.findChildren(QDialog)),
        )

    avant = restants()
    for _ in range(3):
        f.exporter_config(tmp_path / "export")
        QTimer.singleShot(0, lambda: QApplication.activeModalWidget().accept())
        f._regler_lissage()
    assert restants() == avant


def test_chemins_d_export_ouvrables_par_windows(fenetre, tmp_path):
    f = fenetre
    f.onglets.setCurrentIndex(0)
    cocher(f.liste_fichiers, "a.csv", "b.csv")
    f.creer_config("C" * 150, [Graphe("G" * 150, TEMPS, ["P"], "superpose", False)])
    parent = tmp_path / ("d" * max(1, 120 - len(str(tmp_path))))
    dossier, nb, _ = f.exporter_config(parent)
    images = list(dossier.iterdir())
    assert nb == len(images) == 1 and len(str(images[0])) < 260


def test_message_de_fin_d_export(fenetre, tmp_path, monkeypatch):
    f = fenetre
    f.onglets.setCurrentIndex(0)
    cocher(f.liste_fichiers, "a.csv")
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_: str(tmp_path / "export"))
    textes = []

    monkeypatch.setattr(QMessageBox, "exec", lambda m: textes.append(m.text()))
    f._exporter_config()
    assert len(textes) == 1 and "2 images enregistrées" in textes[0]
