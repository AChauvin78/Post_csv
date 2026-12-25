"""Configurations de graphes, limites de temps, recalage et défilement."""

import json

import pytest

from pilotage import cadre, choisir_graphes, choisir_origine, cocher, composer, courbes
from post_csv.configurations import Configuration
from post_csv.donnees import TEMPS
from post_csv.fenetre.commun import CONFIG_AUTO
from post_csv.reperes import Limite


def test_configurations(fenetre):
    f = fenetre
    cocher(f.liste_fichiers, "a.csv")
    f.creer_config("A")
    composer(f, "", TEMPS, "P")
    f.enregistrer_graphe()
    assert f.onglets.currentIndex() == 0  # retour à la liste, nouveau graphe affiché
    assert courbes(f) == {"P": [([0, 1, 2], [1, 2, 3])]}
    f._nouveau_graphe()
    composer(f, "PQ", "Q", "P")
    f.enregistrer_graphe()
    assert [g.nom for g in f._config().graphes] == ["P", "PQ"]
    choisir_graphes(f, "P", "PQ")
    assert len(f.graphes._cadres) == 2

    # Modifier : remplace au lieu d'ajouter, et permet de renommer.
    choisir_graphes(f, "PQ")
    f._modifier_graphe()
    assert (f.graphe_compose().x, f.graphe_compose().y) == ("Q", ["P"])
    composer(f, "QT", TEMPS, "Q")
    f.enregistrer_graphe(remplacer=True)
    assert [(g.nom, g.y) for g in f._config().graphes] == [("P", ["P"]), ("QT", ["Q"])]

    cocher(f.liste_fichiers, "b.csv")
    f.creer_config("B")
    assert f.liste_graphes.count() == 0
    f.choix_config.setCurrentText("A")
    assert f.liste_fichiers.coches() == ["b.csv"]  # une configuration ne touche pas aux fichiers
    assert courbes(f) == {"P": [([0, 1, 2], [4, 5, 6])]}  # premier graphe affiché d'office

    # À la réouverture du dossier, la dernière configuration et les derniers fichiers reviennent.
    f.ouvrir_dossier(f.dossier.dossier)
    assert f.choix_config.currentText() == "A"
    assert courbes(f) == {"P": [([0, 1, 2], [4, 5, 6])]}


def test_limites_temporelles(fenetre):
    f = fenetre
    cocher(f.liste_fichiers, "a.csv", "b.csv")
    composer(f, "", TEMPS, "P")
    f.debut.repere.setCurrentIndex(f.debut.repere.findData("H0"))
    assert courbes(f) == {"P": [([1, 2], [2, 3]), ([2], [6])]}
    f.debut.decalage.setValue(-1)
    assert courbes(f) == {"P": [([0, 1, 2], [1, 2, 3]), ([1, 2], [5, 6])]}
    composer(f, "", "Q", "P")  # aussi pour un graphe capteur contre capteur
    f.debut.decalage.setValue(0)
    assert courbes(f) == {"P": [([20, 30], [2, 3])]}

    composer(f, "", TEMPS, "P")
    f.fin.repere.setCurrentIndex(f.fin.repere.findData("H1"))
    assert courbes(f) == {"P": [([1, 2], [2, 3])]}
    assert "Temps d'intérêt non défini pour b.csv" in f.statusBar().currentMessage()

    f.creer_config("avec limites")
    f.debut.definir(Limite())
    f._charger_config()
    assert (f.debut.valeur(), f.fin.valeur()) == (Limite("H0"), Limite("H1"))
    (f.dossier.dossier / "H1.csv").unlink()
    f.actualiser()
    assert f.fin.valeur() == Limite("H1")
    assert courbes(f) == {}


def test_actualiser_garde_selection_et_zoom(fenetre):
    cocher(fenetre.liste_fichiers, "a.csv")
    cocher(fenetre.liste_y, "P")
    cadre(fenetre).setXRange(0.5, 1.5, padding=0)
    chemin = fenetre.dossier.dossier / "a.csv"
    chemin.write_text("t,P,Q\n0,1,10\n1,2,20\n2,3,30\n3,9,40\n")
    fenetre._actualiser_si_besoin()
    assert courbes(fenetre)["P"][0] == ([0, 1, 2, 3], [1, 2, 3, 9])
    assert cadre(fenetre).vb.viewRange()[0] == pytest.approx([0.5, 1.5])


def test_defiler_les_graphes(fenetre):
    f = fenetre
    cocher(f.liste_fichiers, "a.csv", "b.csv")
    f.creer_config("A")
    for y in ("P", "Q", "R"):
        f._nouveau_graphe()
        composer(f, "", TEMPS, y)
        f.enregistrer_graphe()
    choisir_graphes(f, "P")

    def affiches():
        return [e.text() for e in f.liste_graphes.selectedItems()]

    assert not f.bouton_precedent.isEnabled()
    cadre(f).setXRange(0.5, 1.5, padding=0)
    f.bouton_suivant.click()
    assert (affiches(), f.position.text()) == (["Q"], "2 / 3")
    assert courbes(f) == {"Q": [([0, 1, 2], [10, 20, 30])]}
    assert cadre(f).vb.viewRange()[0] == pytest.approx([0.5, 1.5])
    f.bouton_suivant.click()
    assert affiches() == ["R"] and not f.bouton_suivant.isEnabled()
    f.bouton_precedent.click()
    assert affiches() == ["Q"]
    choisir_graphes(f, "P", "Q")  # depuis plusieurs graphes : celui qui suit le dernier
    assert f.position.text() == "2 graphes"
    f.bouton_suivant.click()
    assert affiches() == ["R"]
    f.liste_graphes.clearSelection()
    f.bouton_suivant.click()
    assert affiches() == ["P"]
    f.onglets.setCurrentIndex(1)
    assert f.bouton_suivant.isHidden()


def test_dupliquer_pour_une_autre_machine(fenetre, monkeypatch):
    f = fenetre
    cocher(f.liste_fichiers, "a.csv")
    f.creer_config("Machine A")
    composer(f, "", TEMPS, "P")
    f.enregistrer_graphe()
    cocher(f.liste_fichiers, "b.csv")
    monkeypatch.setattr(
        "PySide6.QtWidgets.QInputDialog.getText", lambda *_: ("Machine B", True)
    )
    f.action_dupliquer.trigger()
    assert f.choix_config.currentText() == "Machine B"
    assert courbes(f) == {"P": [([0, 1, 2], [4, 5, 6])]}

    f.ouvrir_dossier(f.dossier.dossier)  # relu depuis le disque
    a, b = f.configurations["Machine A"], f.configurations["Machine B"]
    assert a.graphes == b.graphes and len(a.graphes) == 1


def test_un_graphe_par_capteur(fenetre, monkeypatch):
    f = fenetre
    cocher(f.liste_fichiers, "a.csv")
    f.creer_config("A")
    composer(f, "Q", "P", "Q")  # graphe non temporel qui occupe déjà le nom « Q »
    f.enregistrer_graphe()

    proposes = []

    def accepter(dialogue):
        proposes.append(dialogue.liste.coches())
        return True

    monkeypatch.setattr("post_csv.fenetre.dialogues.ChoixCapteurs.exec", accepter)
    f.bouton_par_capteur.click()
    assert proposes == [["P", "Q"]]  # R n'existe pas dans a.csv
    assert [(g.nom, g.x, g.y) for g in f._config().graphes] == [
        ("Q", "P", ["Q"]), ("P", TEMPS, ["P"]), ("Q (2)", TEMPS, ["Q"]),
    ]  # fmt: skip
    assert courbes(f) == {"P": [([0, 1, 2], [1, 2, 3])]}  # premier nouveau graphe affiché

    cocher(f.liste_fichiers, "a.csv", "b.csv")
    f.bouton_par_capteur.click()
    assert proposes[-1] == ["R"]  # seulement ce qui manque


def test_serie_selon_un_capteur(fenetre, monkeypatch):
    f = fenetre
    cocher(f.liste_fichiers, "a.csv", "b.csv")
    f.creer_config("A")
    f.onglets.setCurrentIndex(0)

    def accepter(dialogue):
        dialogue.axe_x.setCurrentIndex(dialogue.axe_x.findText("Q"))
        assert dialogue.liste.coches() == ["P", "R"]  # pas Q en fonction de lui-même
        return True

    monkeypatch.setattr("post_csv.fenetre.dialogues.ChoixCapteurs.exec", accepter)
    f.bouton_par_capteur.click()
    assert [(g.nom, g.x, g.y, g.points) for g in f._config().graphes] == [
        ("P / Q", "Q", ["P"], True), ("R / Q", "Q", ["R"], True),
    ]  # fmt: skip
    # Q n'existe que dans a.csv, R que dans b.csv.
    assert courbes(f) == {"P": [([10, 20, 30], [1, 2, 3])]}
    choisir_graphes(f, "R / Q")
    assert courbes(f) == {} and not f.message_vide.isHidden()


def test_configuration_automatique(fenetre):
    f = fenetre
    f.onglets.setCurrentIndex(0)
    assert f.choix_config.currentText() == CONFIG_AUTO  # aucune configuration enregistrée
    assert not f.action_memoriser.isEnabled() and not f.bouton_retirer.isEnabled()
    cocher(f.liste_fichiers, "a.csv", "b.csv")
    vus = [courbes(f)]
    for _ in range(2):
        f.bouton_suivant.click()
        vus.append(courbes(f))
    assert not f.bouton_suivant.isEnabled()
    t = [0, 1, 2]
    assert vus == [
        {"P": [(t, [1, 2, 3]), (t, [4, 5, 6])]},
        {"Q": [(t, [10, 20, 30])]},
        {"R": [(t, [1, 2, 3])]},
    ]

    # Un nouveau capteur apparaît tout seul, un capteur sans données est sauté.
    (f.dossier.dossier / "c.csv").write_text("t,S\n0,7\n1,8\n")
    f.actualiser()
    assert f.liste_graphes.count() == 4
    cocher(f.liste_fichiers, "a.csv", "c.csv")
    choisir_graphes(f, "Q")
    f.bouton_suivant.click()
    assert courbes(f) == {"S": [([0, 1], [7, 8])]}

    f.creer_config("Copie", f._config().graphes)
    assert len(f._config_enregistree().graphes) == 4
    f.choix_config.setCurrentText(CONFIG_AUTO)
    assert f.liste_fichiers.coches() == ["a.csv", "c.csv"]


def test_anciennes_configurations_avec_fichiers(fenetre, monkeypatch):
    f = fenetre
    d = f.dossier.dossier
    messages = []
    monkeypatch.setattr(
        "PySide6.QtWidgets.QMessageBox.information", lambda *a: messages.append(a[2])
    )

    def ancienne(fichiers, groupe=""):
        limite = {"repere": "", "decalage": 0.0}
        graphes = [{"nom": "P", "x": TEMPS, "y": ["P"], "disposition": "par_capteur", "points": False}]
        return {"graphes": graphes, "fichiers": fichiers, "debut": limite, "fin": limite, "groupe": groupe}

    (d / "post_csv_groupes.json").write_text(json.dumps({"M1": ["a.csv"], "Deux": ["b.csv"]}))
    contenu = {
        "Un": ancienne(["a.csv"]),  # même liste que M1 : pas de doublon
        "Deux": ancienne(["a.csv", "b.csv"]),  # nom déjà pris par une autre liste
        "Trois": ancienne(["disparu.csv"], "M1"),  # suivait M1
        "Quatre": ancienne([]),
    }
    (d / "post_csv_configurations.json").write_text(json.dumps(contenu))
    f.ouvrir_dossier(d)
    assert {n: f.groupes[n] for n in f.groupes.noms} == {
        "M1": ["a.csv"], "Deux": ["b.csv"], "Deux (2)": ["a.csv", "b.csv"],
    }  # fmt: skip
    assert len(messages) == 1 and "Deux (2)" in messages[0]
    assert f.configurations.noms == ["Deux", "Quatre", "Trois", "Un"]
    assert "fichiers" not in (d / "post_csv_configurations.json").read_text()
    f.ouvrir_dossier(d)
    assert len(messages) == 1  # une seule fois


def test_anciennes_listes_gardees_si_groupes_illisibles(fenetre, monkeypatch):
    f = fenetre
    d = f.dossier.dossier
    monkeypatch.setattr("PySide6.QtWidgets.QMessageBox.warning", lambda *_: None)
    limite = {"repere": "", "decalage": 0.0}
    c = {"graphes": [], "fichiers": ["a.csv"], "debut": limite, "fin": limite}
    (d / "post_csv_configurations.json").write_text(json.dumps({"A": c}))
    (d / "post_csv_groupes.json").write_text("{abime")
    f.ouvrir_dossier(d)
    f.creer_config("B")
    assert json.loads((d / "post_csv_configurations.json").read_text())["A"]["fichiers"] == ["a.csv"]


def test_ajouter_a_une_autre_configuration(fenetre, monkeypatch):
    f = fenetre
    cocher(f.liste_fichiers, "a.csv")
    composer(f, "", TEMPS, "P")
    assert courbes(f) == {"P": [([0, 1, 2], [1, 2, 3])]}  # tracé sans aucune configuration
    f.creer_config("A")
    f.creer_config("B")
    assert f.destination.currentText() == "B"
    f.destination.setCurrentText("A")
    f.enregistrer_graphe()
    assert f.choix_config.currentText() == "A"
    assert ([g.nom for g in f._config().graphes], f.configurations["B"].graphes) == (["P"], [])
    composer(f, "", TEMPS, "Q")
    f.destination.setCurrentIndex(f.destination.count() - 1)
    monkeypatch.setattr("PySide6.QtWidgets.QInputDialog.getText", lambda *_: ("C", True))
    f.enregistrer_graphe()
    assert [g.nom for g in f.configurations["C"].graphes] == ["Q"]


def test_recaler_sur_un_temps_d_interet(fenetre):
    f = fenetre  # H0 : a = 1, b = 2 ; H1 : a = 2
    cocher(f.liste_fichiers, "a.csv", "b.csv")
    composer(f, "", TEMPS, "P")
    choisir_origine(f, "H0")
    assert courbes(f) == {"P": [([-1, 0, 1], [1, 2, 3]), ([-2, -1, 0], [4, 5, 6])]}
    assert cadre(f).getAxis("bottom").labelText == "Temps depuis H0 (s)"
    f.debut.definir(Limite("fixe", 0))  # après recalage
    f._tracer()
    assert courbes(f) == {"P": [([0, 1], [2, 3]), ([0], [6])]}
    f.debut.definir(Limite("H0", -1))
    f._tracer()
    assert courbes(f) == {"P": [([-1, 0, 1], [1, 2, 3]), ([-1, 0], [5, 6])]}
    choisir_origine(f, "H1")
    assert courbes(f) == {"P": [([-2, -1, 0], [1, 2, 3])]}
    assert "b.csv" in f.statusBar().currentMessage()

    # Enregistré avec la configuration ; une ancienne configuration garde le choix en cours.
    f.creer_config("A")
    f.configurations.enregistrer("Ancienne", Configuration())
    f._remplir_configs("A")
    choisir_origine(f, "H0")
    f.choix_config.setCurrentText("Ancienne")
    assert f.origine.currentData() == "H0"
    f.choix_config.setCurrentText("A")
    assert f.origine.currentData() == "H1"
    f.ouvrir_dossier(f.dossier.dossier)
    assert f.origine.currentData() == "H1"


def test_menus_de_gestion(fenetre, monkeypatch):
    f = fenetre
    f.onglets.setCurrentIndex(0)
    noms = lambda bouton: [a.text() for a in bouton.menu().actions()]
    assert noms(f.menu_config) == ["Nouvelle…", "Dupliquer…", "Enregistrer les temps", "Supprimer"]
    assert noms(f.menu_groupes) == ["Enregistrer les fichiers cochés…", "Supprimer le groupe choisi"]
    # Sans configuration enregistrée, il reste possible d'en créer une.
    assert [a.isEnabled() for a in f.menu_config.menu().actions()] == [True, True, False, False]
