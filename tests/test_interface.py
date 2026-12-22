"""Pilote la vraie fenêtre, sans l'afficher à l'écran."""

import pytest

import post_csv  # noqa: F401  (à importer avant PySide6)
from PySide6.QtCore import QPointF, QSettings, Qt
from PySide6.QtWidgets import QApplication

from post_csv.configurations import PAR_FICHIER, SUPERPOSE
from post_csv.donnees import TEMPS
from post_csv.fenetre import FenetrePrincipale
from post_csv.graphes import NuagePoints


@pytest.fixture
def fenetre(tmp_path):
    app = QApplication.instance() or QApplication([])
    donnees = tmp_path / "essais"
    donnees.mkdir()
    (donnees / "a.csv").write_text("t,P,Q\n0,1,10\n1,2,20\n2,3,30\n")
    (donnees / "b.csv").write_text("t,P,R\n0,4,1\n1,5,2\n2,6,3\n")
    reglages = QSettings(str(tmp_path / "reglages.ini"), QSettings.Format.IniFormat)
    f = FenetrePrincipale(donnees, reglages)
    f.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    f.show()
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
    """{graphe: [(x, y), ...]} tel que transmis aux objets affichés (avant rognage au zoom)."""

    def donnees(element):
        points = isinstance(element, NuagePoints)
        return element.getData() if points else element.getOriginalDataset()

    return {
        cle: [tuple(v.tolist() for v in donnees(c.element)) for c in cs]
        for cle, cs in f.graphes._courbes.items()
    }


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

    g = fenetre.graphes._graphes["P"]
    assert len(g.legend.items) == 2
    point = g.vb.mapViewToScene(QPointF(1, 5))
    fenetre.graphes._survoler(point)
    assert "b.csv\nP = 5\n" in fenetre.graphes._survol[2].toPlainText()
    fenetre.graphes._courbes["P"][1].element.setVisible(False)
    fenetre.graphes._survoler(point)
    assert fenetre.graphes._survol is None


def test_configurations(fenetre):
    cocher(fenetre.liste_fichiers, "a.csv")
    cocher(fenetre.liste_y, "P")
    choisir_x(fenetre, "Q")
    fenetre.enregistrer_config("groupe A")

    cocher(fenetre.liste_fichiers, "b.csv")
    cocher(fenetre.liste_y, "R")
    choisir_x(fenetre, TEMPS)
    fenetre._charger_config(fichiers_seuls=True)
    s = fenetre.selection()
    assert (s.fichiers, s.x, s.y) == (["a.csv"], TEMPS, ["R"])
    fenetre._charger_config()
    s = fenetre.selection()
    assert (s.fichiers, s.x, s.y) == (["a.csv"], "Q", ["P"])


def test_actualiser_garde_selection_et_zoom(fenetre):
    cocher(fenetre.liste_fichiers, "a.csv")
    cocher(fenetre.liste_y, "P")
    fenetre.graphes._graphes["P"].setXRange(0.5, 1.5, padding=0)
    chemin = fenetre.dossier.dossier / "a.csv"
    chemin.write_text("t,P,Q\n0,1,10\n1,2,20\n2,3,30\n3,9,40\n")
    fenetre._actualiser_si_besoin()
    assert courbes(fenetre)["P"][0] == ([0, 1, 2, 3], [1, 2, 3, 9])
    assert fenetre.graphes._graphes["P"].vb.viewRange()[0] == pytest.approx([0.5, 1.5])
