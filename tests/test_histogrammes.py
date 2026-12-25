"""Histogrammes, tableau et passage d'un onglet général à l'autre."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from pilotage import (
    barres,
    cadre,
    choisir_graphes,
    cocher,
    courbes,
    histogramme,
    moyennes,
    noms_graphes,
    titres,
)
from post_csv.configurations import Graphe, Histogramme
from post_csv.donnees import TEMPS
from post_csv.fenetre import FenetrePrincipale
from post_csv.fenetre.commun import CONFIG_AUTO_HISTOGRAMMES, COURBES, HISTOGRAMME
from post_csv.fenetre.dialogues import SerieHistogrammes
from post_csv.reperes import Limite
from post_csv.couleurs import ROUGE


def test_histogramme_par_essai(fenetre):
    f = fenetre
    cocher(f.liste_fichiers, "a.csv", "b.csv")
    histogramme(f)
    assert "capteurs" in f.message_vide.text() and not f.message_vide.isHidden()
    cocher(f.liste_capteurs, "P", "Q")
    assert moyennes(f, "P") == {"a": 2, "b": 5}
    assert moyennes(f, "Q") == {"a": 20}
    assert barres(f).lignes[1].absents == {"Q": "capteur absent"}
    assert not f.defilement_barres.isHidden() and f.defilement.isHidden()
    # Limites communes avec les courbes ; b n'a pas de H1.
    f.debut.definir(Limite("H1"))
    f._tracer()
    assert moyennes(f, "P") == {"a": 3}
    assert "b.csv" in f.statusBar().currentMessage()
    f.debut.definir(Limite("H0"))
    f._definir_origine("H1")  # recaler ne change pas la période : b reste
    f._tracer()
    assert moyennes(f, "P") == {"a": 2.5, "b": 6}
    # Mêmes couleurs que les courbes, et zoom gardé au retour.
    f._definir_origine("")
    f.mode.setCurrentIndex(COURBES)
    cocher(f.liste_y, "P")
    cadre(f).setXRange(0.5, 1.5, padding=0)
    couleurs = {e.nom: e.couleur for e in f.graphes.legende.entrees}
    f.mode.setCurrentIndex(HISTOGRAMME)
    assert {e.nom: e.couleur for e in barres(f).lignes} == couleurs
    f.mode.setCurrentIndex(COURBES)
    assert cadre(f).vb.viewRange()[0] == pytest.approx([0.5, 1.5])


def test_histogramme_par_groupe(fenetre):
    f = fenetre
    for nom, fichiers in {"A": ["a.csv"], "Tous": ["a.csv", "b.csv"]}.items():
        cocher(f.liste_fichiers, *fichiers)
        f.enregistrer_groupe(nom)
    histogramme(f, "P")
    f.reglages_histogramme.barre.setCurrentIndex(f.reglages_histogramme.barre.findData("groupe"))
    assert moyennes(f, "P") == {"A (1)": 2, "Tous (2)": 3.5}
    f.reglages_histogramme.valeur.setCurrentIndex(f.reglages_histogramme.valeur.findData("mini"))
    assert barres(f).lignes[1].cles["P"].mini == 1
    f.mettre_en_rouge("groupe", "A")
    assert [e.couleur == ROUGE for e in barres(f).lignes] == [True, False]
    f.comparer(["A"], ["b.csv"])
    assert moyennes(f, "P") == {"b": 5, "A (1)": 2}
    f.reglages_histogramme.barre.setCurrentIndex(0)
    assert [(e.nom, e.titre) for e in barres(f).lignes] == [("b", False), ("A", True), ("a", False)]
    f.comparer(["A", "Tous"])
    f.reglages_histogramme.barre.setCurrentIndex(1)  # un fichier compte dans tous ses groupes
    assert moyennes(f, "P") == {"A (1)": 2, "Tous (2)": 3.5}
    f.liste_fichiers._cocher_visibles(False)
    assert not f.message_vide.isHidden()


@pytest.mark.parametrize("valeur", ["moyenne", "ecart", "mini", "maxi", "etendue"])
def test_histogramme_dessin(fenetre, valeur):
    """Valeurs négatives, nulles ou uniques, échelle resserrée : toujours dessinable."""
    f = fenetre
    (f.dossier.dossier / "c.csv").write_text("t,P,Q,Z\n0,-5,0,1\n1,-7,0,\n")
    (f.dossier.dossier / "d.csv").write_text("t,Z,V\n0,1,\n")
    f.actualiser()
    cocher(f.liste_fichiers, *f.dossier.fichiers)
    histogramme(f, *f.dossier.capteurs)
    f.reglages_histogramme.valeur.setCurrentIndex(f.reglages_histogramme.valeur.findData(valeur))
    for zero in (True, False):
        f.reglages_histogramme.zero.setChecked(zero)
        for barre in (0, 1):
            f.reglages_histogramme.barre.setCurrentIndex(barre)
            QApplication.processEvents()
            assert not f.histogrammes.image().isNull()
            assert not f.histogrammes.image(300, 200).isNull()


def test_histogramme_survol_tableau_et_excel(fenetre, tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    f = fenetre
    cocher(f.liste_fichiers, "a.csv", "b.csv")
    histogramme(f, "P", "Q")
    QApplication.processEvents()
    x, y = barres(f).width() - 60, 10 + 26 + 5
    essai, capteur = barres(f).reperer(x, y)
    assert (essai.nom, capteur) == ("a", "Q")
    assert "Moyenne : 20" in barres(f).bulle(essai, capteur)
    assert barres(f).reperer(5, 5) == (None, "")
    f.bouton_copier.click()
    assert not QApplication.clipboard().image().isNull()

    f.bouton_tableau.setChecked(True)
    assert f.tableau.rowCount() == 4 and not f.tableau.isHidden()
    f.tableau.sortItems(3, Qt.SortOrder.DescendingOrder)
    assert f.tableau.item(0, 0).text() == "a" and f.tableau.item(0, 1).text() == "Q"
    f.bouton_copier.click()
    lignes = QApplication.clipboard().text().split("\n")
    assert lignes[0].startswith("Essai\tCapteur\tMesures\tMoyenne") and len(lignes) == 5

    f.exporter_excel(str(tmp_path / "v.xlsx"))
    classeur = openpyxl.load_workbook(tmp_path / "v.xlsx")
    assert classeur.sheetnames == [
        "Toutes les valeurs", "Moyenne", "Écart-type", "Minimum", "Maximum", "Étendue", "Informations",
    ]  # fmt: skip
    assert list(classeur["Moyenne"].values) == [("Essai", "P", "Q"), ("a", 2, 20), ("b", 5, None)]


def test_histogramme_retenu(fenetre):
    f = fenetre
    cocher(f.liste_fichiers, "a.csv")
    histogramme(f, "Q")
    f.reglages_histogramme.zero.setChecked(False)
    f.reglages_histogramme.valeur.setCurrentIndex(3)
    g = FenetrePrincipale(f.dossier.dossier, f.reglages)
    assert g.mode.currentIndex() == COURBES
    assert g.liste_capteurs.coches() == ["Q"]
    assert g.reglages_histogramme.valeur.currentData() == "maxi" and not g.reglages_histogramme.zero.isChecked()
    g.close()


def test_configurations_d_histogrammes(fenetre, tmp_path):
    f = fenetre
    cocher(f.liste_fichiers, "a.csv")
    f.onglets.setCurrentIndex(0)
    f.creer_config("Courbes", [Graphe("P", y=["P"])])
    f.mode.setCurrentIndex(HISTOGRAMME)
    # Toujours proposée : un histogramme par capteur. R manque dans a.csv, on ne s'y arrête pas.
    assert f.choix_config.currentText() == CONFIG_AUTO_HISTOGRAMMES
    assert noms_graphes(f) == ["P", "Q", "R"] and titres(f) == [["P"]]
    f.bouton_suivant.click()
    assert titres(f) == [["Q"]] and not f.bouton_suivant.isEnabled()
    f.bouton_precedent.click()
    assert titres(f) == [["P"]] and f.position.text() == "1 / 3"

    # Composer puis ajouter, comme pour un graphe.
    f.creer_config("Bilan")
    f.fin.definir(Limite("H1"))
    f.memoriser_config()
    histogramme(f, "P", "Q")
    f.reglages_histogramme.valeur.setCurrentIndex(3)
    f.enregistrer_graphe()
    assert f.onglets.currentIndex() == 0
    assert noms_graphes(f) == ["P, Q - Maximum par essai"]
    f._ajouter_a_la_config([Histogramme(y=["P"], barre="groupe"), Histogramme(y=["P"], barre="groupe")])
    assert noms_graphes(f)[1:] == ["P - Moyenne par groupe", "P - Moyenne par groupe (2)"]
    assert f.liste_fichiers.coches() == ["a.csv"]

    # Plusieurs à la fois, en image et en tableau.
    f.liste_graphes.selectAll()
    assert titres(f) == [["P", "Q"], ["P"], ["P"]]
    QApplication.processEvents()
    assert not f.histogrammes.image().isNull()
    f.bouton_tableau.setChecked(True)
    assert f.tableau.rowCount() == 2
    f.bouton_barres.setChecked(True)

    # Modifier ne change que celui-là.
    choisir_graphes(f, "P - Moyenne par groupe")
    f._modifier_graphe()
    assert f.onglets.currentIndex() == 1 and f.liste_capteurs.coches() == ["P"]
    f.reglages_histogramme.zero.setChecked(False)
    f.enregistrer_graphe(remplacer=True)
    assert [h.zero for h in f._config().graphes] == [True, False, True]

    # Export de toute la configuration.
    dossier, nb, sans = f.exporter_config(tmp_path / "export")
    assert (nb, sans) == (3, [])
    assert sorted(p.name for p in dossier.iterdir())[0] == "1 - P, Q - Maximum par essai.png"

    # Les graphes et leurs configurations n'ont pas bougé ; tout est retrouvé à l'ouverture.
    f.mode.setCurrentIndex(COURBES)
    assert f.choix_config.currentText() == "Courbes" and noms_graphes(f) == ["P"]
    assert f.fin.valeur() == Limite()
    f.mode.setCurrentIndex(HISTOGRAMME)
    assert f.fin.valeur() == Limite("H1")
    g = FenetrePrincipale(f.dossier.dossier, f.reglages)
    assert g.choix_config.currentText() == "Courbes"
    g.mode.setCurrentIndex(HISTOGRAMME)
    assert g.choix_config.currentText() == "Bilan" and len(g._config().graphes) == 3
    assert g.fin.valeur() == Limite("H1")
    g.close()


def test_serie_d_histogrammes(fenetre):
    d = SerieHistogrammes(fenetre, ["P", "Q"], [Histogramme("x", ["P"])])
    assert d.liste.coches() == ["Q"]  # celui de P existe déjà
    d.reglages.valeur.setCurrentIndex(1)
    assert [(h.y, h.valeur) for h in d.choisis()] == [(["P"], "ecart"), (["Q"], "ecart")]
    d.close()


def test_histogrammes_illisibles(fenetre, monkeypatch):
    f = fenetre
    chemin = f.dossier.dossier / "post_csv_histogrammes.json"
    texte = '{"X": {"graphes": [{"nom": "a", "valeur": "?"}], "debut": {}, "fin": {}}}'
    chemin.write_text(texte)
    messages = []
    monkeypatch.setattr("PySide6.QtWidgets.QMessageBox.warning", lambda *a: messages.append(a[-1]))
    f.ouvrir_dossier(f.dossier.dossier)
    assert "illisible" in messages[0] and f.configurations is not None
    f.mode.setCurrentIndex(HISTOGRAMME)
    assert f.configurations is None and noms_graphes(f) == ["P", "Q", "R"]
    assert not f.bouton_par_capteur.isEnabled()
    assert chemin.read_text() == texte


def test_basculer_entre_courbes_et_histogramme(fenetre):
    f = fenetre
    cocher(f.liste_fichiers, "a.csv", "b.csv")
    f.onglets.setCurrentIndex(0)
    f.creer_config("C", [Graphe("G", x="Q", y=["P"]), Graphe("H", y=["Q", "R"])])
    f._charger_config()
    f.mettre_en_rouge("fichier", "a.csv")
    avant = f.configurations.chemin.read_text(encoding="utf-8")
    f.debut.definir(Limite("H0"))
    f._tracer()
    f.bouton_basculer.click()
    assert f.mode.currentIndex() == HISTOGRAMME and titres(f) == [["P"]]
    assert f.debut.valeur() == Limite("H0") and f.liste_fichiers.coches() == ["a.csv", "b.csv"]
    assert barres(f).lignes[0].couleur == ROUGE
    # Retour : le graphe de départ, avec son axe X, et la période en cours.
    f.fin.definir(Limite("H1"))
    f._tracer()
    f.bouton_basculer.click()
    assert f.mode.currentIndex() == COURBES and f.onglets.currentIndex() == 0
    assert [e.text() for e in f.liste_graphes.selectedItems()] == ["G"]
    assert next(iter(f.graphes._cadres))[1] == "Q"
    assert (f.debut.valeur(), f.fin.valeur()) == (Limite("H0"), Limite("H1"))
    # L'histogramme garde ses réglages, et suit le graphe affiché.
    f.reglages_histogramme.valeur.setCurrentIndex(3)
    choisir_graphes(f, "G", "H")
    f.bouton_basculer.click()
    assert titres(f) == [["P", "Q", "R"]] and barres(f).valeur == "maxi"
    # Capteurs changés : tracés selon le temps, sans toucher à la configuration.
    cocher(f.liste_capteurs, "Q")
    f.bouton_basculer.click()
    assert f.onglets.currentIndex() == 1 and list(courbes(f)) == ["Q"]
    assert f.graphe_compose().x == TEMPS
    assert f.configurations.chemin.read_text(encoding="utf-8") == avant
    # Par les onglets, chacun retrouve ce qu'il montrait.
    f.mode.setCurrentIndex(HISTOGRAMME)
    f.onglets.setCurrentIndex(0)
    f.mode.setCurrentIndex(COURBES)
    assert list(courbes(f)) == ["Q"]
    f.mode.setCurrentIndex(HISTOGRAMME)
    assert f.onglets.currentIndex() == 0 and titres(f) == [["P"]]
    # Rien d'affiché : rien à transposer.
    histogramme(f)
    assert not f.bouton_basculer.isEnabled()
