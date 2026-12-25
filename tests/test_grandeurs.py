"""Lissage et grandeurs calculées dans la fenêtre."""

import pytest

from pilotage import barres, cocher, courbes, histogramme, legende, moyennes
from post_csv.capteurs import EditionCalcules, ReglageLissage
from post_csv.configurations import SUPERPOSE
from post_csv.fenetre import FenetrePrincipale
from post_csv.fenetre.commun import COURBES
from post_csv.reperes import Limite


def test_lissage_affiche_et_signale(fenetre):
    f = fenetre
    (f.dossier.dossier / "a.csv").write_text("t,P,Q\n0,0,1\n1,3,1\n2,0,1\n3,3,1\n4,0,1\n")
    f.actualiser()
    cocher(f.liste_fichiers, "a.csv")
    cocher(f.liste_y, "P", "Q")
    dialogue = ReglageLissage(f, {}, ["P", "Q"], ["P"], 1.0, lambda l: (setattr(f, "_lissages", l), f._tracer()))
    assert dialogue.liste.coches() == ["P"]
    dialogue.duree.setValue(2)
    assert f._lissages == {"P": 2}
    # Lissé avant de couper à la limite : la première valeur affichée tient compte de t = 0.
    f.debut.definir(Limite("fixe", 1))
    f._tracer()
    assert courbes(f)["P"][0][1] == pytest.approx([1, 2, 1, 1.5])
    assert courbes(f)["Q"][0][1] == [1, 1, 1, 1]
    titres = [c.getAxis("left").labelText for c in f.graphes._cadres.values()]
    assert titres == ["P (lissé 2 s)", "Q"]
    assert "1 capteur" in f.bouton_lissage.text()
    f.disposition_graphes.setCurrentIndex(f.disposition_graphes.findData(SUPERPOSE))
    assert "P (lissé 2 s)" in " ".join(legende(f))
    histogramme(f, "P")  # valeurs clés sur les mesures brutes
    assert barres(f).lignes[0].cles["P"].maxi == 3
    f.mode.setCurrentIndex(COURBES)
    dialogue.duree.setValue(0)
    assert f._lissages == {} and "lissé" not in " ".join(legende(f))


def test_capteur_calcule_partout(fenetre, monkeypatch):
    f = fenetre
    erreurs = []

    def changer():
        f.dossier.definir_calcules(f.calcules.formules)
        f._rafraichir()

    cocher(f.liste_fichiers, "a.csv", "b.csv")
    d = EditionCalcules(f, f.calcules, f.dossier, changer, lambda _: [])
    for nom, formule in [("", "[P]"), ("P", "[Q]"), ("X", "[Inconnu]"), ("X", "[X] + 1"), ("X", "[P")]:
        d.nom.setText(nom)
        d.formule.setText(formule)
        erreurs.append(d.etat.text())
        assert not d.bouton_enregistrer.isEnabled()
    assert "existe déjà" in erreurs[1] and "inconnu" in erreurs[2]
    d.nom.setText("Somme")
    d.formule.setText("")
    for morceau in ("P", "Q"):
        d.inserer(morceau)
        if morceau == "P":
            d.formule.insert(" + ")
    assert "1 fichiers sur 2" in d.etat.text() and "de 11 à 33" in d.etat.text()
    d.bouton_enregistrer.click()
    assert f.dossier.capteurs == ["P", "Q", "R", "Somme"]
    cocher(f.liste_y, "Somme")
    assert courbes(f) == {"Somme": [([0, 1, 2], [11, 22, 33])]}
    assert "b.csv / Somme" in f.statusBar().currentMessage()
    # Une boucle entre deux capteurs calculés est refusée.
    d._vider()
    d.nom.setText("Double")
    d.formule.setText("2 * [Somme]")
    d.bouton_enregistrer.click()
    d.nom.setText("Somme")
    d.formule.setText("[Double] - [P]")
    assert "en rond" in d.etat.text() and not d.bouton_enregistrer.isEnabled()
    histogramme(f, "Double")
    assert moyennes(f, "Double") == {"a": 44}
    # Retrouvé à l'ouverture, puis supprimé sans rien casser.
    g = FenetrePrincipale(f.dossier.dossier, f.reglages)
    assert "Double" in g.dossier.capteurs
    g.close()
    d.supprimer("Somme")
    assert f.dossier.capteurs == ["P", "Q", "R"] and f.histogrammes.vide
    d.close()


def test_formules_illisibles(fenetre, monkeypatch):
    chemin = fenetre.dossier.dossier / "post_csv_capteurs_calcules.json"
    chemin.write_text('{"X": "[P"}')
    messages = []
    monkeypatch.setattr("PySide6.QtWidgets.QMessageBox.warning", lambda *a: messages.append(a[-1]))
    fenetre.ouvrir_dossier(fenetre.dossier.dossier)
    assert "illisible" in messages[0]
    fenetre._ouvrir_calcules()  # sans effet : ne pas écraser le fichier
    assert chemin.read_text() == '{"X": "[P"}'
