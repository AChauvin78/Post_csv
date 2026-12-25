"""Pilote la vraie fenêtre, sans l'afficher à l'écran."""

import gc
import json

import pytest

import post_csv  # noqa: F401  (à importer avant PySide6)
import pyqtgraph as pg
from PySide6.QtCore import QEvent, QPoint, QPointF, QSettings, Qt, QTimer
from PySide6.QtGui import QClipboard, QImage, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox

from post_csv.capteurs import EditionCalcules, ReglageLissage
from post_csv.configurations import PAR_FICHIER, SUPERPOSE, Configuration, Graphe, Histogramme
from post_csv.donnees import TEMPS
from post_csv.edition import EditionCourbes
from post_csv.fenetre import (
    CONFIG_AUTO,
    CONFIG_AUTO_HISTOGRAMMES,
    COURBES,
    HISTOGRAMME,
    FenetrePrincipale,
    SerieHistogrammes,
)
from post_csv.graphes import NuagePoints
from post_csv.legende import MARGE, hauteur_ligne, largeur_colonne
from post_csv.reperes import Limite
from post_csv.style import ENCRE, GRIS, ROUGE, SYMBOLES, nuance


@pytest.fixture
def fenetre(tmp_path):
    app = QApplication.instance() or QApplication([])
    donnees = tmp_path / "essais"
    donnees.mkdir()
    (donnees / "a.csv").write_text("t,P,Q\n0,1,10\n1,2,20\n2,3,30\n")
    (donnees / "b.csv").write_text("t,P,R\n0,4,1\n1,5,2\n2,6,3\n")
    (donnees / "H0.csv").write_text("a,1\nb,2\n")
    (donnees / "H1.csv").write_text("a,2\n")
    reglages = QSettings(str(tmp_path / "reglages.ini"), QSettings.Format.IniFormat)
    f = FenetrePrincipale(donnees, reglages)
    f.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    f.show()
    f.onglets.setCurrentIndex(1)  # « Composer »
    app.processEvents()
    yield f
    f.close()


def cocher(liste, *noms):
    for i in range(liste.liste.count()):
        e = liste.liste.item(i)
        e.setCheckState(Qt.CheckState.Checked if e.text() in noms else Qt.CheckState.Unchecked)


def choisir_x(f, nom):
    """Tape le nom dans la liste déroulante et valide."""
    f.axe_x.setEditText(nom)
    f.axe_x.lineEdit().editingFinished.emit()


def courbes(f):
    """{capteur ou fichier: [(x, y), ...]} tel que transmis aux objets affichés (avant rognage au zoom)."""

    def donnees(element):
        points = isinstance(element, NuagePoints)
        return element.getData() if points else element.getOriginalDataset()

    return {
        cle[-1]: [tuple(v.tolist() for v in donnees(c.element)) for c in cs]
        for cle, cs in f.graphes._courbes.items()
    }


def cadre(f):
    return next(iter(f.graphes._cadres.values()))


def legende(f):
    return [e.nom for e in f.graphes.legende.entrees]


def cliquer_legende(f, nom):
    """Vrai clic au milieu de la ligne."""
    QApplication.processEvents()
    zone, i = f.graphes.legende, legende(f).index(nom)
    h = hauteur_ligne(len(zone.entrees), zone.height())
    y = round(MARGE + (i + 0.5) * h)
    QTest.mouseClick(zone, Qt.MouseButton.LeftButton, pos=QPoint(20, y))


def molette(f, point_scene):
    """Un cran de molette vers l'avant."""
    vue = f.graphes.viewport()
    local = QPointF(f.graphes.mapFromScene(point_scene))
    evenement = QWheelEvent(
        local, QPointF(vue.mapToGlobal(local.toPoint())), QPoint(), QPoint(0, 120),
        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase, False,
    )  # fmt: skip
    QApplication.sendEvent(vue, evenement)
    QApplication.processEvents()


def composer(f, nom, x, *y):
    f.nom_graphe.setText(nom)
    choisir_x(f, x)
    cocher(f.liste_y, *y)


def choisir_graphes(f, *noms):
    f.liste_graphes.clearSelection()
    for i in range(f.liste_graphes.count()):
        if f.liste_graphes.item(i).text() in noms:
            f.liste_graphes.item(i).setSelected(True)


def test_mise_a_jour_immediate_et_dispositions(fenetre):
    assert not fenetre.message_vide.isHidden()
    cocher(fenetre.liste_fichiers, "a.csv", "b.csv")
    cocher(fenetre.liste_y, "P", "Q")
    t = [0, 1, 2]
    assert courbes(fenetre) == {"P": [(t, [1, 2, 3]), (t, [4, 5, 6])], "Q": [(t, [10, 20, 30])]}
    assert "b.csv / Q" in fenetre.statusBar().currentMessage()

    fenetre.disposition_graphes.setCurrentIndex(
        fenetre.disposition_graphes.findData(PAR_FICHIER)
    )
    assert {k: len(v) for k, v in courbes(fenetre).items()} == {"a.csv": 2, "b.csv": 1}
    fenetre.disposition_graphes.setCurrentIndex(fenetre.disposition_graphes.findData(SUPERPOSE))
    assert {k: len(v) for k, v in courbes(fenetre).items()} == {"": 3}


def test_capteur_en_x(fenetre):
    cocher(fenetre.liste_fichiers, "a.csv")
    cocher(fenetre.liste_y, "P")
    choisir_x(fenetre, "Q")
    assert courbes(fenetre) == {"P": [([10, 20, 30], [1, 2, 3])]}


def test_points_et_courbe_masquee(fenetre):
    cocher(fenetre.liste_fichiers, "a.csv", "b.csv")
    cocher(fenetre.liste_y, "P")
    fenetre.points.setChecked(True)
    QApplication.processEvents()
    assert not fenetre.grab().isNull()
    assert courbes(fenetre)["P"][1] == ([0, 1, 2], [4, 5, 6])

    g = cadre(fenetre)
    assert legende(fenetre) == ["a", "b"]
    point = g.vb.mapViewToScene(QPointF(1, 5))
    fenetre.graphes._survoler(point)
    assert "b.csv\nP = 5\n" in fenetre.graphes._survol[2].toPlainText()
    next(iter(fenetre.graphes._courbes.values()))[1].element.setVisible(False)
    fenetre.graphes._survoler(point)
    assert fenetre.graphes._survol is None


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
        "post_csv.fenetre.QInputDialog.getText", lambda *_: ("Machine B", True)
    )
    f.action_dupliquer.trigger()
    assert f.choix_config.currentText() == "Machine B"
    assert courbes(f) == {"P": [([0, 1, 2], [4, 5, 6])]}

    f.ouvrir_dossier(f.dossier.dossier)  # relu depuis le disque
    a, b = f.configurations["Machine A"], f.configurations["Machine B"]
    assert a.graphes == b.graphes and len(a.graphes) == 1


def test_groupes_de_fichiers(fenetre, monkeypatch):
    f = fenetre
    monkeypatch.setattr(f, "_confirmer", lambda _: True)

    def choisir_groupe(nom):
        f.choix_groupe.setCurrentText(nom)
        f.choix_groupe.activated.emit(f.choix_groupe.currentIndex())

    def saisir(nom):
        monkeypatch.setattr("post_csv.fenetre.QInputDialog.getItem", lambda *_: (nom, True))
        f.action_groupe.trigger()

    assert not f.action_groupe.isEnabled()
    cocher(f.liste_fichiers, "a.csv")
    composer(f, "", TEMPS, "P")
    saisir("Machine 1")
    f.creer_config("Campagne")
    f.enregistrer_graphe()
    cocher(f.liste_fichiers, "b.csv")
    assert f.choix_groupe.currentIndex() == -1  # la sélection ne correspond plus au groupe
    saisir("Machine 2")

    choisir_groupe("Machine 1")
    assert f.liste_fichiers.coches() == ["a.csv"]
    choisir_groupe("Machine 2")
    assert courbes(f) == {"P": [([0, 1, 2], [4, 5, 6])]}  # même graphe, autres fichiers

    # Mise à jour du groupe, relue après réouverture.
    choisir_groupe("Machine 1")
    cocher(f.liste_fichiers, "a.csv", "b.csv")
    saisir("Machine 1")
    f.ouvrir_dossier(f.dossier.dossier)
    assert f.liste_fichiers.coches() == ["a.csv", "b.csv"]
    assert f.choix_groupe.currentText() == "Machine 1"

    # Supprimer le groupe ne décoche pas les fichiers.
    f.action_supprimer_groupe.trigger()
    f.ouvrir_dossier(f.dossier.dossier)
    assert f.groupes.noms == ["Machine 2"]
    assert f.liste_fichiers.coches() == ["a.csv", "b.csv"]


def test_groupes_illisibles_ne_sont_pas_ecrases(fenetre, monkeypatch):
    f = fenetre
    chemin = f.dossier.dossier / "post_csv_groupes.json"
    chemin.write_text("{abime")
    monkeypatch.setattr("post_csv.fenetre.QMessageBox.warning", lambda *_: None)
    f.ouvrir_dossier(f.dossier.dossier)
    cocher(f.liste_fichiers, "a.csv")
    assert not f.action_groupe.isEnabled()
    assert chemin.read_text() == "{abime"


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

    monkeypatch.setattr("post_csv.fenetre.ChoixCapteurs.exec", accepter)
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

    monkeypatch.setattr("post_csv.fenetre.ChoixCapteurs.exec", accepter)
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


def test_csv_incomplets_sans_plantage(fenetre):
    f = fenetre
    d = f.dossier.dossier
    (d / "vide.csv").write_text("")
    (d / "titres.csv").write_text("t,P,Q\n")
    (d / "texte.csv").write_text("t,P,Q\n0,abc,\n1,,x\n")
    (d / "temps_seul.csv").write_text("t\n0\n1\n")
    f.actualiser()
    cocher(f.liste_fichiers, *f.dossier.fichiers)
    f.creer_config("Tout")
    f.ajouter_serie(["P", "Q", "R"])
    f.ajouter_serie(["P", "R"], "Q", True)
    f.ajouter_serie(["P", "Q"], "R")
    f.onglets.setCurrentIndex(0)
    for i in range(f.liste_graphes.count()):
        f.liste_graphes.clearSelection()
        f.liste_graphes.item(i).setSelected(True)
        f.grab()
    f.liste_graphes.selectAll()
    f.grab()
    assert {k: len(v) for k, v in courbes(f).items()}["P"] >= 1
    f.onglets.setCurrentIndex(1)
    composer(f, "", TEMPS, "P", "Q", "R")
    for i in range(f.disposition_graphes.count()):
        f.disposition_graphes.setCurrentIndex(i)
        f.grab()
        assert sum(len(v) for v in courbes(f).values()) == 4  # a/P, a/Q, b/P, b/R


def test_anciennes_configurations_avec_fichiers(fenetre, monkeypatch):
    f = fenetre
    d = f.dossier.dossier
    messages = []
    monkeypatch.setattr(
        "post_csv.fenetre.QMessageBox.information", lambda *a: messages.append(a[2])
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
    monkeypatch.setattr("post_csv.fenetre.QMessageBox.warning", lambda *_: None)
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
    monkeypatch.setattr("post_csv.fenetre.QInputDialog.getText", lambda *_: ("C", True))
    f.enregistrer_graphe()
    assert [g.nom for g in f.configurations["C"].graphes] == ["Q"]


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


def test_colonnes_sur_ecran_large(fenetre):
    f = fenetre
    f.onglets.setCurrentIndex(0)
    cocher(f.liste_fichiers, "a.csv", "b.csv")
    f.creer_config("A")
    f.ajouter_serie(["P", "Q", "R"])
    f.ajouter_serie(["P"], "Q")
    choisir_graphes(f, *(g.nom for g in f._config().graphes))

    def colonnes(largeur, hauteur):
        f.resize(largeur, hauteur)
        QTest.qWait(200)
        return len({round(c.sceneBoundingRect().x()) for c in f.graphes._cadres.values()})

    assert colonnes(1300, 700) == 1
    cadre(f).setXRange(0.5, 1.5, padding=0)
    assert colonnes(3440, 1000) == 2  # 2 x 2 suffit pour une hauteur confortable
    assert cadre(f).vb.viewRange()[0] == pytest.approx([0.5, 1.5])
    choisir_graphes(f, "P")
    QTest.qWait(200)
    assert colonnes(3440, 1000) == 1
    f.resize(1, 1)
    assert f.height() <= 500  # tient sur un petit écran agrandi


def choisir_origine(f, repere):
    f.origine.setCurrentIndex(f.origine.findData(repere))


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


def test_comparer_des_groupes(fenetre, monkeypatch, tmp_path):
    f = fenetre
    d = f.dossier.dossier
    (d / "c.csv").write_text("t,P\n0,7\n1,8\n")
    (d / "d.csv").write_text("t,P\n0,9\n1,9\n")
    f.actualiser()
    cocher(f.liste_fichiers, "a.csv", "b.csv")
    f.enregistrer_groupe("M1")
    cocher(f.liste_fichiers, "c.csv")
    f.enregistrer_groupe("M2")

    def accepter(dialogue):
        cocher(dialogue.groupes, "M1", "M2")
        return True

    monkeypatch.setattr("post_csv.fenetre.ChoixComparaison.exec", accepter)
    f.bouton_comparer.click()
    assert f.liste_fichiers.coches() == ["a.csv", "b.csv", "c.csv"]
    assert "M1, M2" in f.choix_groupe.placeholderText()
    cocher(f.liste_fichiers, "a.csv", "b.csv", "c.csv", "d.csv")  # d n'est dans aucun groupe
    composer(f, "", TEMPS, "P")
    a, b, c, d_ = (aspects(f)[n, "P"][0] for n in ("a.csv", "b.csv", "c.csv", "d.csv"))
    assert {a, b} == {nuance(0, 2, 0), nuance(0, 2, 1)} and c == nuance(1, 2, 0) and d_ in GRIS
    assert legende(f) == ["M1", "a", "b", "M2", "c", "Autres fichiers", "d"]
    cocher(f.liste_fichiers, "b.csv", "c.csv", "d.csv")
    assert aspects(f)["b.csv", "P"][0] == b  # décocher un fichier ne change pas les autres
    cocher(f.liste_fichiers, "a.csv", "b.csv", "c.csv", "d.csv")
    visibles = lambda: [c.element.isVisible() for c in next(iter(f.graphes._courbes.values()))]  # noqa: E731
    cliquer_legende(f, "M1")
    assert visibles() == [False, False, True, True]  # tout le groupe
    cliquer_legende(f, "M1")
    cliquer_legende(f, "b")
    assert visibles() == [True, False, True, True]
    cliquer_legende(f, "b")
    assert visibles() == [True] * 4

    f.creer_config("A", [Graphe("P", y=["P"])])
    assert f.exporter_config(tmp_path / "e")[0].name == "A - M1 + M2"
    f.ouvrir_dossier(d)
    assert f._compares == ["M1", "M2"]
    f.choix_groupe.setCurrentText("M1")
    f.choix_groupe.activated.emit(f.choix_groupe.currentIndex())
    assert f._compares == [] and f.liste_fichiers.coches() == ["a.csv", "b.csv"]


def test_comparer_des_fichiers(fenetre, monkeypatch, tmp_path):
    f = fenetre
    d = f.dossier.dossier
    (d / "c.csv").write_text("t,P\n0,7\n1,8\n")
    (d / "d.csv").write_text("t,P\n0,9\n1,9\n")
    f.actualiser()
    composer(f, "", TEMPS, "P")
    vus = []

    def comparer(groupes, fichiers):
        def accepter(dialogue):
            vus.append((dialogue.groupes.coches(), dialogue.fichiers.coches()))
            cocher(dialogue.groupes, *groupes)
            cocher(dialogue.fichiers)
            assert not groupes == [] or not dialogue.valider.isEnabled()
            for nom in fichiers:  # un filtre après l'autre, sans perdre les choix précédents
                dialogue.fichiers.filtre.setText(nom)
                cocher(dialogue.fichiers, *dialogue.fichiers.coches(), nom)
            assert dialogue.valider.isEnabled()
            assert all(n.removesuffix(".csv") in dialogue.resume.text() for n in fichiers)
            return True

        monkeypatch.setattr("post_csv.fenetre.ChoixComparaison.exec", accepter)
        f.bouton_comparer.click()

    # Deux essais, sans aucun groupe dans le dossier.
    comparer([], ["a.csv", "c.csv"])
    assert f.liste_fichiers.coches() == ["a.csv", "c.csv"] and legende(f) == ["a", "c"]
    assert aspects(f)["a.csv", "P"][0] != aspects(f)["c.csv", "P"][0]
    assert f.groupes.noms == []

    # Un essai face à un groupe dont il fait partie : il en sort, avec sa propre couleur.
    cocher(f.liste_fichiers, "a.csv", "b.csv", "c.csv")
    f.enregistrer_groupe("M1")
    comparer(["M1"], ["c.csv", "d.csv"])
    assert vus[-1] == ([], [])  # l'ancienne comparaison a été quittée
    assert f.liste_fichiers.coches() == ["a.csv", "b.csv", "c.csv", "d.csv"]
    assert legende(f) == ["c", "d", "M1", "a", "b"]
    couleurs = {n: aspects(f)[n, "P"][0] for n in f.liste_fichiers.coches()}
    assert couleurs["c.csv"] == nuance(1, 3, 0) and couleurs["d.csv"] == nuance(2, 3, 0)
    assert len(set(couleurs.values())) == 4
    courbes = next(iter(f.graphes._courbes.values()))
    plans = {c.fichier: c.element.zValue() for c in courbes}
    assert plans["c.csv"] == plans["d.csv"] > plans["a.csv"]
    cliquer_legende(f, "M1")
    assert [c.fichier for c in courbes if c.element.isVisible()] == ["c.csv", "d.csv"]
    cliquer_legende(f, "M1")
    assert "M1, c, d" in f.choix_groupe.placeholderText()
    f.creer_config("A", [Graphe("P", y=["P"])])
    assert f.exporter_config(tmp_path / "e")[0].name == "A - M1 + c + d"

    f.ouvrir_dossier(d)  # retrouvée à la réouverture, dans la fenêtre aussi
    assert legende(f) == ["c", "d", "M1", "a", "b"]
    comparer([], ["b.csv", "d.csv"])
    assert vus[-1] == (["M1"], ["c.csv", "d.csv"])
    comparer([], ["b.csv", "d.csv"])
    assert vus[-1] == ([], ["b.csv", "d.csv"])
    assert f.groupes.noms == ["M1"]  # rien n'est enregistré


@pytest.mark.parametrize("points", [False, True])
def test_zoom_hors_des_courbes(fenetre, monkeypatch, points):
    """Une courbe entièrement hors de la vue, ou toutes, ne doit pas empêcher le dessin."""
    f = fenetre
    erreurs = []
    monkeypatch.setattr("sys.excepthook", lambda *e: erreurs.append(e[1]))
    cocher(f.liste_fichiers, "a.csv", "b.csv")
    composer(f, "", TEMPS, "P")
    f.points.setChecked(points)
    f.mettre_en_rouge("fichier", "a.csv")
    courbes = next(iter(f.graphes._courbes.values()))
    for y0, y1 in [(courbes[0].y.min() - 0.1, courbes[0].y.min() + 0.1), (1e6, 2e6)]:
        cadre(f).vb.setRange(xRange=(-1, 5), yRange=(y0, y1), padding=0)
        for survole in ("a.csv", "b.csv", None):
            f.graphes._mettre_en_avant(survole)
            f.graphes.grab()
        f.graphes.image()
    assert erreurs == []


def test_survol_met_la_courbe_en_avant(fenetre):
    f = fenetre
    d = f.dossier.dossier
    for i in range(8):
        (d / f"e{i}.csv").write_text(f"t,P,Q\n0,{i},{i}\n1,{i},{i}\n2,{i},{i}\n")
    f.actualiser()
    cocher(f.liste_fichiers, *(f"e{i}.csv" for i in range(8)))
    composer(f, "", TEMPS, "P", "Q")
    QApplication.processEvents()
    vb = cadre(f).vb
    f.graphes._survoler(vb.mapViewToScene(QPointF(1, 3)))
    for cs in f.graphes._courbes.values():  # aussi dans l'autre cadre
        assert [c.element.opacity() for c in cs] == [1 if i == 3 else 0.2 for i in range(8)]
    f.graphes._effacer_survol()
    toutes = [c for cs in f.graphes._courbes.values() for c in cs]
    assert {c.element.opacity() for c in toutes} == {1}
    assert len({c.element.opts["pen"].widthF() for c in toutes}) == 1


def aspects(f):
    """{(fichier, capteur): (couleur, type de trait)} des courbes affichées."""
    return {
        (c.fichier, c.capteur): (
            c.element.opts["pen"].color().name(),
            tuple(c.element.opts["pen"].dashPattern()),
        )
        for cs in f.graphes._courbes.values()
        for c in cs
    }


def test_modifier_des_courbes(fenetre):
    f = fenetre
    cocher(f.liste_fichiers, "a.csv", "b.csv")
    composer(f, "", TEMPS, "P")
    auto = aspects(f)
    entrees = lambda: f.graphes.legende.entrees  # noqa: E731
    ouvrir = lambda *cles: EditionCourbes(f, f._styles, entrees, tracer, cles)  # noqa: E731

    def tracer():
        f._enregistrer_styles()
        f._tracer()

    d = ouvrir(("fichier", "b.csv"))
    assert [i.text() for i in d.liste.selectedItems()] == ["b"]
    d.pastilles[ENCRE].click()
    d.epaisseur.setValue(5)
    d.trait.setCurrentText("Tirets")
    d.trait.activated.emit(d.trait.currentIndex())
    d.symbole.setCurrentText("Carrés")
    d.symbole.activated.emit(d.symbole.currentIndex())
    a, b = next(iter(f.graphes._courbes.values()))
    stylo = b.element.opts["pen"]
    assert stylo.color().name() == ENCRE and b.epaisseur == 5 and stylo.dashPattern()
    assert b.marques and a.marques is None
    assert aspects(f)["a.csv", "P"] == auto["a.csv", "P"]  # l'autre reste automatique
    e = entrees()[1]
    assert (e.couleur, e.symbole, e.ligne, e.epaisseur) == (ENCRE, "carre", True, 5) and e.trait
    assert "(1)" in f.bouton_courbes.text()
    assert not f.graphes.image().isNull()

    # Retenu à la réouverture du dossier, et aussi dans les autres graphes.
    f.ouvrir_dossier(f.dossier.dossier)
    f.onglets.setCurrentIndex(1)
    composer(f, "", "Q", "P")
    composer(f, "", TEMPS, "P")
    assert aspects(f)["b.csv", "P"][0] == ENCRE

    d = ouvrir(("fichier", "b.csv"))
    d.couleur_auto.click()  # la couleur seulement
    assert aspects(f)["b.csv", "P"][0] == auto["b.csv", "P"][0] and d.epaisseur.value() == 5
    d.regler("couleur", ENCRE)

    # Mis en rouge, il est rouge ; la couleur choisie revient ensuite.
    f.mettre_en_rouge("fichier", "b.csv")
    assert aspects(f)["b.csv", "P"][0] == ROUGE
    d = ouvrir(("fichier", "b.csv"))
    assert not d.couleurs.isEnabled() and d.epaisseur.isEnabled()
    f.mettre_en_rouge()
    assert aspects(f)["b.csv", "P"][0] == ENCRE

    # Sans trait ni points, la courbe reste visible.
    d = ouvrir(("fichier", "b.csv"))
    d.regler("symbole", "sans")
    d.regler("trait", "sans")
    b = next(iter(f.graphes._courbes.values()))[1]
    assert isinstance(b.element, NuagePoints)

    d.retablir.click()
    assert aspects(f) == auto and not f._styles
    assert f.bouton_courbes.text() == "Style des courbes…"

    # Plusieurs lignes à la fois, puis tout remettre en automatique.
    d.liste.selectAll()
    d.regler("epaisseur", 4)
    assert {c.epaisseur for c in next(iter(f.graphes._courbes.values()))} == {4}
    d.tout_retablir.click()
    assert aspects(f) == auto and not d.tout_retablir.isEnabled()


def test_modifier_fichiers_et_capteurs(fenetre, monkeypatch):
    """Quand le trait désigne le capteur, chaque ligne de légende ne règle que ce qui la concerne."""
    f = fenetre
    (f.dossier.dossier / "b.csv").write_text("t,P,Q\n0,4,1\n1,5,2\n2,6,3\n")
    f.actualiser()
    cocher(f.liste_fichiers, "a.csv", "b.csv")
    composer(f, "", TEMPS, "P", "Q")
    f.disposition_graphes.setCurrentIndex(f.disposition_graphes.findData("superpose"))
    entrees = {e.nom: e for e in f.graphes.legende.entrees if e.cles}
    assert entrees["a"].reglables == {"couleur", "epaisseur"}
    assert entrees["Q"].reglables == {"trait", "symbole", "taille"}
    f._styles |= {
        ("fichier", "a.csv"): {"couleur": ENCRE, "trait": "Tirets"},
        ("capteur", "Q"): {"trait": "Continu", "symbole": "losange", "couleur": "#123456"},
    }
    f._tracer()
    vus = aspects(f)
    assert vus["a.csv", "P"] == vus["a.csv", "Q"] == (ENCRE, ())
    assert vus["b.csv", "Q"][0] != "#123456"
    for c in next(iter(f.graphes._courbes.values())):
        assert bool(c.marques) == (c.capteur == "Q")
    for nom in SYMBOLES:  # toutes les formes se dessinent, avec ou sans trait, même hors de la vue
        f._styles["capteur", "Q"] = {"symbole": nom, "taille": 9}
        f._styles["capteur", "P"] = {"symbole": nom, "trait": "sans"}
        f._tracer()
        f.graphes.image()
        cadre(f).vb.setYRange(1e6, 2e6)
        f.graphes.image()
        f.graphes.vue_complete()

    # Un clic droit sur une ligne de la légende ouvre la fenêtre sur cette courbe.
    vues = []

    def montrer(dialogue):
        vues.append([i.text() for i in dialogue.liste.selectedItems()])

    monkeypatch.setattr("post_csv.edition.EditionCourbes.exec", montrer)
    f.graphes.legende.a_regler.emit([("fichier", "b.csv")])
    f.bouton_courbes.click()
    assert vues == [["b"], ["a  (réglé à la main)"]]


def ajouter_essais(f, nb):
    noms = [f"e{i:02d}.csv" for i in range(nb)]
    for i, nom in enumerate(noms):
        (f.dossier.dossier / nom).write_text(f"t,P,Q\n0,{i},{i}\n1,{i},{i + 1}\n2,{i},{i}\n")
    f.actualiser()
    cocher(f.liste_fichiers, *noms)
    return noms


def test_couleur_par_fichier_et_trait_par_capteur(fenetre):
    f = fenetre
    ajouter_essais(f, 45)
    composer(f, "", TEMPS, "P")
    styles = list(aspects(f).values())
    assert len({c for c, _ in styles}) == 45 and ROUGE not in {c for c, _ in styles}
    assert {t for _, t in styles} == {()}  # un seul capteur : trait plein

    composer(f, "", TEMPS, "P", "Q")
    assert {t for _, t in aspects(f).values()} == {()}  # un graphe par capteur
    f.disposition_graphes.setCurrentIndex(f.disposition_graphes.findData(SUPERPOSE))
    a = aspects(f)
    assert a["e40.csv", "P"][0] == a["e40.csv", "Q"][0] != a["e39.csv", "P"][0]
    assert {t for (_, c), (_, t) in a.items() if c == "P"} == {()}
    assert len({t for (_, c), (_, t) in a.items() if c == "Q"} - {()}) == 1
    f.points.setChecked(True)  # pas de trait : une couleur par courbe
    assert len({c for c, _ in aspects(f).values()}) == 90


def test_mettre_en_rouge(fenetre, tmp_path):
    f = fenetre
    noms = ajouter_essais(f, 8)
    composer(f, "", TEMPS, "P")
    avant = aspects(f)

    def rouges():
        return [c for (c, _), (teinte, _) in aspects(f).items() if teinte == ROUGE]

    f.choix_rouge.setCurrentIndex(f.choix_rouge.findText("e03.csv"))
    assert rouges() == ["e03.csv"]
    assert all(aspects(f)[k] == avant[k] for k in avant if k[0] != "e03.csv")
    cs = next(iter(f.graphes._courbes.values()))
    assert max(cs, key=lambda c: c.element.zValue()).fichier == "e03.csv"
    assert legende(f)[0] == "e03"  # en tête de légende
    # Survoler une autre courbe n'estompe pas la rouge, qui reste ensuite devant.
    QApplication.processEvents()
    f.graphes._survoler(cadre(f).vb.mapViewToScene(QPointF(1, 6)))
    assert [c.element.opacity() for c in cs if c.fichier in ("e03.csv", "e05.csv")] == [1, 0.2]
    image = f.graphes.image()  # la copie garde le rouge
    teintes = {image.pixelColor(x, y).name() for x in range(0, image.width(), 40) for y in range(image.height())}
    assert ROUGE in teintes
    assert max(cs, key=lambda c: c.element.zValue()).fichier == "e03.csv"

    # Un groupe entier, y compris pendant une comparaison.
    cocher(f.liste_fichiers, *noms[:3])
    f.enregistrer_groupe("M1")
    assert "sans effet" in f.choix_rouge.currentText() and rouges() == []
    cocher(f.liste_fichiers, *noms[3:])
    f.enregistrer_groupe("M2")
    assert rouges() == ["e03.csv"]
    f.comparer(["M1", "M2"])
    assert legende(f) == ["e03", "M1", "e00", "e01", "e02", "M2", "e04", "e05", "e06", "e07"]
    f.choix_rouge.setCurrentIndex(f.choix_rouge.findText("Groupe M1"))
    assert rouges() == noms[:3]
    assert legende(f)[:3] == ["M1", "M2", "e03"]

    # Retrouvé à la réouverture ; sans effet si tout serait rouge.
    f.ouvrir_dossier(f.dossier.dossier)
    f.onglets.setCurrentIndex(1)
    composer(f, "", TEMPS, "P")
    assert rouges() == noms[:3]
    f.comparer(["M1"])
    assert rouges() == []

    # Clic droit sur un fichier non coché : il est ajouté.
    f._basculer_rouge(f.liste_fichiers.liste.item(f.dossier.fichiers.index("e07.csv")))
    assert "e07.csv" in f.liste_fichiers.coches() and rouges() == ["e07.csv"]
    f._basculer_rouge(f.liste_fichiers.liste.item(f.dossier.fichiers.index("e07.csv")))
    assert rouges() == [] and f.choix_rouge.currentText() == "Aucun"


def test_legende_commune_et_compacte(fenetre, monkeypatch):
    f = fenetre
    ajouter_essais(f, 45)
    f.creer_config("A")
    f.ajouter_serie(["P", "Q"])
    f.onglets.setCurrentIndex(0)
    choisir_graphes(f, "P", "Q")
    assert len(legende(f)) == 45  # une ligne par fichier, pas une par graphe
    cliquer_legende(f, "e01")
    assert [cs[1].element.isVisible() for cs in f.graphes._courbes.values()] == [False, False]
    f.graphes.legende.survolee.emit("e40.csv")
    assert all(cs[40].element.opacity() == 1 and cs[39].element.opacity() == 0.2
               for cs in f.graphes._courbes.values())  # fmt: skip
    f.graphes.legende.survolee.emit(None)
    # Copie d'un graphe bas : la légende passe dessous si elle prend trop de largeur.
    a_droite = f.graphes.image("P")
    monkeypatch.setattr("post_csv.graphes.PART_LEGENDE", 0.1)
    dessous = f.graphes.image("P")
    assert dessous.width() < a_droite.width() and dessous.height() > a_droite.height()

    f.onglets.setCurrentIndex(1)
    composer(f, "", TEMPS, "P", "Q")
    f.disposition_graphes.setCurrentIndex(f.disposition_graphes.findData(SUPERPOSE))
    assert legende(f)[45:] == ["Capteurs", "P", "Q"]  # pas 90 lignes
    cliquer_legende(f, "Q")
    visibles = {c.capteur: c.element.isVisible() for cs in f.graphes._courbes.values() for c in cs}
    assert visibles == {"P": True, "Q": False}
    f.disposition_graphes.setCurrentIndex(f.disposition_graphes.findData(PAR_FICHIER))
    assert legende(f) == ["P", "Q"]
    cocher(f.liste_fichiers, "e00.csv")
    f.disposition_graphes.setCurrentIndex(f.disposition_graphes.findData(SUPERPOSE))
    assert legende(f) == ["e00", "P", "Q"]


def test_second_axe_y(fenetre):
    f = fenetre
    (f.dossier.dossier / "pt.csv").write_text("t,p,T\n0,2,300\n1,2.1,310\n2,2.2,305\n3,,302\n")
    f.actualiser()
    cocher(f.liste_fichiers, "pt.csv")
    composer(f, "", TEMPS, "p", "T")
    f._remplir_menu_droite()
    f._menu_droite.actions()[1].trigger()  # T ; passe sur une figure commune
    assert f.disposition_graphes.currentData() == SUPERPOSE
    QApplication.processEvents()
    c = cadre(f)
    gauche, droite = c.vb, c.vb.droite
    (y0, y1), (d0, d1) = gauche.viewRange()[1], droite.viewRange()[1]
    assert 1.9 < y0 < 2 and 2.2 < y1 < 2.3 and 299 < d0 < 300 and 310 < d1 < 311
    assert gauche.viewRange()[0] == pytest.approx(droite.viewRange()[0])
    assert gauche.viewRange()[0][1] >= 3  # T va plus loin que p
    assert gauche.sceneBoundingRect() == droite.sceneBoundingRect()
    assert [c.getAxis(a).labelText for a in ("left", "right")] == ["p", "T"]
    assert legende(f) == ["pt", "p (axe gauche)", "T (axe droit)"]

    # Survol d'une courbe de droite : ses propres valeurs.
    f.graphes._survoler(droite.mapViewToScene(QPointF(1, 310)))
    assert "T = 310\n" in f.graphes._survol[2].toPlainText()
    f.graphes._survoler(gauche.mapViewToScene(QPointF(0, 2)))
    f.graphes._effacer_survol()

    def etendues():
        return [b - a for a, b in (gauche.viewRange()[1], droite.viewRange()[1])]

    avant = etendues()
    molette(f, c.getAxis("right").sceneBoundingRect().center())
    apres = etendues()
    assert apres[0] == pytest.approx(avant[0]) and apres[1] < avant[1]
    r = gauche.sceneBoundingRect()  # la grille fait déborder le cadre de l'axe sur le graphe
    molette(f, QPointF(r.left() - 15, r.center().y()))
    assert etendues()[0] < apres[0] and etendues()[1] == pytest.approx(apres[1])
    avant = etendues()
    molette(f, gauche.sceneBoundingRect().center())  # dans le graphe : les deux ensemble
    apres = etendues()
    assert apres[0] / avant[0] == pytest.approx(apres[1] / avant[1]) and apres[0] < avant[0]
    zoom = droite.viewRange()[1]
    f.actualiser()
    assert cadre(f).vb.droite.viewRange()[1] == pytest.approx(zoom)
    f.graphes.vue_complete()
    QApplication.processEvents()
    assert cadre(f).vb.droite.viewRange()[1] == pytest.approx([d0, d1], abs=0.05)

    # Enregistré avec le graphe, repris en modification.
    f.creer_config("A")
    f.enregistrer_graphe()
    f.ajouter_serie(["p"])
    f.ouvrir_dossier(f.dossier.dossier)
    assert f._config().graphes[0].droite == ["T"]
    contenu = json.loads((f.dossier.dossier / "post_csv_configurations.json").read_text())
    assert ["droite" in g for g in contenu["A"]["graphes"]] == [True, False]
    choisir_graphes(f, *(g.nom for g in f._config().graphes))  # avec un graphe à un seul axe
    QApplication.processEvents()
    cadres = [k.vb.sceneBoundingRect() for k in f.graphes._cadres.values()]
    assert cadres[0].width() == pytest.approx(cadres[1].width(), abs=1)
    assert not f.graphes.image().isNull()
    choisir_graphes(f, "p, T")
    f._modifier_graphe()
    assert f.graphe_compose().droite == ["T"] and "T" in f.bouton_droite.text()
    f.mettre_a_droite("p")  # tout à droite : un seul axe suffit
    assert cadre(f).vb.droite is None and len(f.graphes._courbes[next(iter(f.graphes._courbes))]) == 2


def test_axe_x_commun_couvre_tous_les_cadres(fenetre):
    f = fenetre
    (f.dossier.dossier / "long.csv").write_text("t,P\n0,1\n9,2\n")
    f.actualiser()
    cocher(f.liste_fichiers, "a.csv", "long.csv")
    composer(f, "", TEMPS, "P")
    f.disposition_graphes.setCurrentIndex(f.disposition_graphes.findData(PAR_FICHIER))
    for _ in range(2):  # y compris après une relecture
        QApplication.processEvents()
        assert [c.vb.viewRange()[0][1] >= 9 for c in f.graphes._cadres.values()] == [True, True]
        f.actualiser()
    # Un tracé fait sans attendre l'affichage du précédent garde aussi l'étendue complète.
    f.graphes.tracer([], [], {})
    f._tracer()
    f._tracer()
    QApplication.processEvents()
    assert cadre(f).vb.viewRange()[0][1] >= 9
    assert cadre(f).vb.autoRangeEnabled()[0]
    # Zoomer un cadre à la souris zoome aussi l'autre, et ce zoom est gardé.
    premier, second = f.graphes._cadres.values()
    molette(f, second.vb.sceneBoundingRect().center())
    zoom = second.vb.viewRange()[0]
    assert zoom[1] < 9 and premier.vb.viewRange()[0] == pytest.approx(zoom, abs=0.05)
    f.actualiser()
    QApplication.processEvents()
    assert cadre(f).vb.viewRange()[0] == pytest.approx(zoom, abs=0.05)
    f.graphes.vue_complete()
    QApplication.processEvents()
    assert cadre(f).vb.viewRange()[0][1] >= 9
    cocher(f.liste_fichiers, "a.csv")  # l'étendue suivie par un autre cadre n'est pas un zoom
    QApplication.processEvents()
    assert cadre(f).vb.viewRange()[0][1] < 3


# ------------------------------------------------ histogramme, lissage, capteurs calculés


def histogramme(f, *capteurs):
    f.mode.setCurrentIndex(HISTOGRAMME)
    f.onglets.setCurrentIndex(1)  # « Composer »
    cocher(f.liste_capteurs, *capteurs)


def barres(f):
    return f.histogrammes.zones[0]


def moyennes(f, capteur):
    return {e.nom: e.cles[capteur].moyenne for e in barres(f).lignes if capteur in e.cles}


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
    monkeypatch.setattr("post_csv.fenetre.QMessageBox.warning", lambda *a: messages.append(a[-1]))
    fenetre.ouvrir_dossier(fenetre.dossier.dossier)
    assert "illisible" in messages[0]
    fenetre._ouvrir_calcules()  # sans effet : ne pas écraser le fichier
    assert chemin.read_text() == '{"X": "[P"}'


# ---------------------------------------------------------- configurations d'histogrammes


def noms_graphes(f):
    return [f.liste_graphes.item(i).text() for i in range(f.liste_graphes.count())]


def titres(f):
    return [z.capteurs for z in f.histogrammes.zones]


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
    monkeypatch.setattr("post_csv.fenetre.QMessageBox.warning", lambda *a: messages.append(a[-1]))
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


@pytest.fixture
def famille(fenetre):
    """Quatre essais e1 à e4 (P = numéro + temps), décalés selon H0, cochés et recalés."""
    dossier = fenetre.dossier.dossier
    for n in range(1, 5):
        lignes = [f"{t + n},{n + t},{10 * n}" for t in range(5)]
        (dossier / f"e{n}.csv").write_text("\n".join(["t,P,Q", *lignes]))
    (dossier / "H0.csv").write_text("\n".join(f"e{n},{n}" for n in range(1, 5)))
    fenetre.actualiser()
    fenetre.origine.setCurrentIndex(fenetre.origine.findData("H0"))
    cocher(fenetre.liste_fichiers, *(f"e{n}.csv" for n in range(1, 5)))
    cocher(fenetre.liste_y, "P")
    return fenetre


def choisir_bande(f, valeur):
    f.choix_bande.setCurrentIndex(f.choix_bande.findData(valeur))


def test_bande_de_reference(famille, tmp_path):
    f = famille
    f.mettre_en_rouge("fichier", "e4.csv")
    choisir_bande(f, "seule")
    # Le rouge reste tracé, sans compter dans la moyenne.
    t = [0, 1, 2, 3, 4]
    assert courbes(f)["P"] == [(t, [4, 5, 6, 7, 8]), (t, [2, 3, 4, 5, 6])]
    (b,) = f.graphes.bandes
    assert b.bande.ecart.tolist() == [1] * 5 and b.bande.essais == 3
    assert legende(f) == [
        "e4", "Moyenne de 3 essais", "Zone : ± 1 écart-type", "Rouge exclu de la moyenne"
    ]  # fmt: skip
    assert f.remarque_bande.isHidden()

    choisir_bande(f, "avec")
    assert len(courbes(f)["P"]) == 5
    assert "e1" in legende(f)
    teintes = [e.couleur for e in f.graphes.legende.entrees if e.courbes]
    assert len(set(teintes)) == len(teintes)

    # Masquer la ligne masque aussi la zone, à l'écran comme dans l'image.
    b = f.graphes.bandes[0]
    avec = f.graphes.image()
    cliquer_legende(f, "Moyenne de 3 essais")
    assert not b.element.isVisible() and not b.zone.isVisible()
    assert f.graphes.image() != avec
    cliquer_legende(f, "Moyenne de 3 essais")
    assert b.zone.isVisible()

    # Le survol donne le nombre d'essais et l'écart-type.
    choisir_bande(f, "seule")  # e2 passe exactement par la moyenne
    QApplication.processEvents()
    f.graphes._survoler(f.graphes.bandes[0].vue.mapViewToScene(QPointF(2, 4)))
    textes = [e.toPlainText() for e in f.graphes._survol if hasattr(e, "toPlainText")]
    assert any("Moyenne de 3 essais sur 3" in x and "4 ± 1" in x for x in textes)

    # Retenue pour ce dossier.
    autre = FenetrePrincipale(f.dossier.dossier, f.reglages)
    assert autre.choix_bande.currentData() == "seule"
    autre.close()


def test_bande_avertissements(famille):
    f = famille
    choisir_bande(f, "seule")
    f.origine.setCurrentIndex(0)
    assert "recalés" in f.remarque_bande.text() and "Attention : essais non recalés" in legende(f)
    f.origine.setCurrentIndex(f.origine.findData("H0"))

    choisir_x(f, "Q")  # capteur contre capteur : les essais restent tracés
    assert not f.graphes.bandes and len(courbes(f)["P"]) == 4
    assert "selon le temps" in f.remarque_bande.text()
    choisir_x(f, TEMPS)
    f.disposition_graphes.setCurrentIndex(f.disposition_graphes.findData(PAR_FICHIER))
    assert not f.graphes.bandes and len(courbes(f)) == 4
    f.disposition_graphes.setCurrentIndex(0)

    cocher(f.liste_fichiers, "e1.csv", "e2.csv")  # trop peu d'essais : ne rien masquer
    assert not f.graphes.bandes and len(courbes(f)["P"]) == 2
    assert "au moins 3 essais" in f.remarque_bande.text()

    f.mode.setCurrentIndex(HISTOGRAMME)
    assert f.choix_bande.isHidden() and f.remarque_bande.isHidden()
    f.mode.setCurrentIndex(COURBES)
    assert not f.choix_bande.isHidden()


@pytest.mark.parametrize("valeur", ["seule", "avec"])
def test_bande_par_groupe_et_plusieurs_capteurs(famille, tmp_path, valeur):
    f = famille
    f.groupes.enregistrer("Famille", ["e1.csv", "e2.csv", "e3.csv", "e4.csv"])
    f.groupes.enregistrer("Paire", ["a.csv", "b.csv"])
    choisir_bande(f, valeur)
    f.comparer(["Famille"], ["e4.csv"])
    # L'essai comparé seul n'est pas dans la moyenne de son propre groupe.
    (b,) = f.graphes.bandes
    assert b.bande.essais == 3
    assert legende(f)[:3] == ["e4", "Famille", "Moyenne de 3 essais"]

    # Un groupe trop petit garde ses courbes.
    f.origine.setCurrentIndex(0)
    f.comparer(["Famille", "Paire"])
    assert len(f.graphes.bandes) == 1 and {"a", "b"} <= set(legende(f))

    f.comparer(["Famille"])
    assert "Famille" in legende(f)
    cocher(f.liste_y, "P", "Q")
    f.disposition_graphes.setCurrentIndex(f.disposition_graphes.findData(SUPERPOSE))
    for points in (False, True):  # avec des points, une couleur par courbe
        f.points.setChecked(points)
        assert len(f.graphes.bandes) == 2
        if points:
            teintes = [e.couleur for e in f.graphes.legende.entrees if e.courbes]
            assert len(set(teintes)) == len(teintes)
        QApplication.processEvents()
        assert not f.graphes.image().isNull()
    f.mettre_a_droite("Q")
    assert {b.vue is cadre(f).vb for b in f.graphes.bandes} == {True, False}
    f.onglets.setCurrentIndex(0)
    f.choix_config.setCurrentText(CONFIG_AUTO)
    assert f.exporter_config(tmp_path)[1] >= 2


def test_menus_de_gestion(fenetre, monkeypatch):
    f = fenetre
    f.onglets.setCurrentIndex(0)
    noms = lambda bouton: [a.text() for a in bouton.menu().actions()]
    assert noms(f.menu_config) == ["Nouvelle…", "Dupliquer…", "Enregistrer les temps", "Supprimer"]
    assert noms(f.menu_groupes) == ["Enregistrer les fichiers cochés…", "Supprimer le groupe choisi"]
    # Sans configuration enregistrée, il reste possible d'en créer une.
    assert [a.isEnabled() for a in f.menu_config.menu().actions()] == [True, True, False, False]


def test_deplacer_un_graphe_pendant_une_mise_a_jour(fenetre):
    f = fenetre
    f.onglets.setCurrentIndex(0)
    cocher(f.liste_fichiers, "a.csv")
    cadre = next(iter(f.graphes._cadres.values()))
    scene = f.graphes.scene()
    scene.dragItem, scene.lastHoverEvent = cadre.vb, object()
    scene.hoverItems[cadre.vb] = None
    f.actualiser()
    # Ces objets n'existent plus : pyqtgraph ne doit plus s'en servir.
    assert scene.dragItem is None and scene.lastHoverEvent is None and not scene.hoverItems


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


def test_points_rouges_de_plusieurs_capteurs(fenetre):
    f = fenetre
    cocher(f.liste_fichiers, "a.csv", "b.csv")
    f.onglets.setCurrentIndex(1)
    f._remplir_composition(Graphe("", TEMPS, ["P", "Q"], "superpose", True))
    f.mettre_en_rouge("fichier", "a.csv")
    rouges = [e for e in f.graphes.legende.entrees if e.couleur == ROUGE and e.courbes]
    assert len(rouges) == 2 and len({e.symbole for e in rouges}) == 2


def test_trait_bruite_rapide_et_uniforme(fenetre):
    """Segments : dix fois plus rapide. Mais pas quand le trait est estompé, ils se verraient."""
    f = fenetre
    for i in range(12):
        (f.dossier.dossier / f"e{i}.csv").write_text("t,P\n0,1\n1,2\n2,1\n")
    f.actualiser()
    f.onglets.setCurrentIndex(0)
    cocher(f.liste_fichiers, *(f"e{i}.csv" for i in range(12)))
    c = f.graphes._courbes[next(iter(f.graphes._courbes))]
    mode = lambda i: c[i].element.curve.opts["segmentedLineMode"]
    largeur = c[1].element.opts["pen"].widthF()
    assert mode(1) == "on"
    f.graphes._mettre_en_avant(c[0].fichier)
    assert (mode(0), mode(1)) == ("on", "off") and c[1].element.opts["pen"].widthF() == 1
    f.graphes._mettre_en_avant(None)
    assert mode(1) == "on" and c[1].element.opts["pen"].widthF() == largeur


def test_vue_complete_apres_un_tres_fort_dezoom(fenetre):
    f = fenetre
    f.onglets.setCurrentIndex(0)
    cocher(f.liste_fichiers, "a.csv")
    vue = next(iter(f.graphes._cadres.values())).vb
    vue.updateAutoRange()
    avant = vue.viewRange()
    vue.scaleBy((1e8, 1e8))
    QApplication.processEvents()
    f.graphes.vue_complete()
    vue.updateAutoRange()
    assert sum(vue.viewRange(), []) == pytest.approx(sum(avant, []), rel=0.05, abs=0.05)


def test_message_de_fin_d_export(fenetre, tmp_path, monkeypatch):
    f = fenetre
    f.onglets.setCurrentIndex(0)
    cocher(f.liste_fichiers, "a.csv")
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_: str(tmp_path / "export"))
    textes = []

    monkeypatch.setattr(QMessageBox, "exec", lambda m: textes.append(m.text()))
    f._exporter_config()
    assert len(textes) == 1 and "2 images enregistrées" in textes[0]
