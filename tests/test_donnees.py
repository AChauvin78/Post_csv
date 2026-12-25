import os

import numpy as np
import pytest

from post_csv.configurations import NOM_FICHIER, Configuration, Configurations, Graphe
from post_csv.donnees import TEMPS, DossierCsv, charger_csv
from post_csv.reperes import Limite, instant, lire_repere
from post_csv.couleurs import ROUGE, Attribution, couleur, nuance


def ecrire(chemin, texte, encodage="utf-8"):
    chemin.write_bytes(texte.encode(encodage))
    return chemin


@pytest.mark.parametrize(
    "texte, encodage",
    [
        ("t,Température,P\n0,1.5,2\n1,2.5,3\n", "utf-8"),
        ("t,Température,P\n0,1.5,2\n1,2.5,3\n", "utf-8-sig"),
        ("t;Température;P\n0;1,5;2\n1;2,5;3\n", "cp1252"),
        ("t;Température;P;\n0;1.5;2;\n1;2.5;3;\n", "utf-8"),
        ("t\tTempérature\tP\r\n0\t1,5\t2\r\n1\t2,5\t3\r\n", "utf-8"),
    ],
)
def test_formats(tmp_path, texte, encodage):
    d = charger_csv(ecrire(tmp_path / "a.csv", texte, encodage))
    assert list(d) == [TEMPS, "Température", "P"]
    assert d[TEMPS].tolist() == [0, 1]
    assert d["Température"].tolist() == [1.5, 2.5]
    assert d["P"].tolist() == [2, 3]


def test_valeurs_illisibles_et_temps_manquant(tmp_path):
    d = charger_csv(ecrire(tmp_path / "a.csv", "t,A\ns,bar\n0,1\n1,erreur\n2,\n,9\n3,4\n"))
    assert d[TEMPS].tolist() == [0, 1, 2, 3]
    np.testing.assert_array_equal(d["A"], [1, np.nan, np.nan, 4])


def test_actualisation(tmp_path):
    a = ecrire(tmp_path / "a.csv", "t,A\n0,1\n")
    dossier = DossierCsv(tmp_path)
    assert dossier.charger("a.csv")["A"].tolist() == [1]
    assert not dossier.a_change()

    ecrire(a, "t,A,B\n0,1,5\n1,2,6\n")
    ecrire(tmp_path / "b.CSV", "t,C\n0,1\n")
    assert dossier.a_change()
    dossier.actualiser()
    assert dossier.capteurs == ["A", "B", "C"]
    assert dossier.charger("a.csv")["A"].tolist() == [1, 2]

    # Fichier vidé (en cours de réécriture) : on garde les dernières valeurs lues.
    ecrire(a, "")
    dossier.actualiser()
    assert dossier.charger("a.csv")["A"].tolist() == [1, 2]
    assert "a.csv" in dossier.erreurs

    ecrire(a, "t,A\n0,7\n")
    dossier.actualiser()
    assert dossier.charger("a.csv")["A"].tolist() == [7]
    assert not dossier.erreurs

    os.remove(a)
    dossier.actualiser()
    assert dossier.fichiers == ["b.CSV"]


@pytest.mark.parametrize(
    "texte, attendu",
    [
        ("Fichier,Temps\nessai1.csv,1.5\nessai2.csv,2\n", {"essai1.csv": 1.5, "essai2.csv": 2}),
        ("essai1;1,5\nESSAI2;2\nautre;9\n", {"essai1.csv": 1.5, "essai2.csv": 2}),
        ("Fichier;Temps\nessai1;12,5\n", {"essai1.csv": 12.5}),
        ("essai1.csv,1.5\nessai2,2\n", {"essai1.csv": 1.5, "essai2.csv": 2}),
        ("N°;H0;Essai\n1;1,5;essai1\n2;2;essai2.csv\n", {"essai1.csv": 1.5, "essai2.csv": 2}),
        ("D:\\mesures\\essai1.csv;1,5\n", {"essai1.csv": 1.5}),
        ("essai1,essai2\n1.5,2\n", {"essai1.csv": 1.5, "essai2.csv": 2}),
        ("12.5\n", {"essai1.csv": 12.5, "essai2.csv": 12.5}),
        ("12,5", {"essai1.csv": 12.5, "essai2.csv": 12.5}),
        ("Temps (s)\n12,5\n", {"essai1.csv": 12.5, "essai2.csv": 12.5}),
        ("Temps,Commentaire\n12.5,ouverture\n", {"essai1.csv": 12.5, "essai2.csv": 12.5}),
    ],
)
def test_formats_de_reperes(tmp_path, texte, attendu):
    chemin = ecrire(tmp_path / "H0.csv", texte)
    assert lire_repere(chemin, ["essai1.csv", "essai2.csv"]) == attendu


def test_repere_ambigu(tmp_path):
    with pytest.raises(ValueError):
        lire_repere(ecrire(tmp_path / "H0.csv", "t\n1\n2\n"), ["essai1.csv"])


def test_reperes_du_dossier(tmp_path):
    ecrire(tmp_path / "essai.csv", "t,A\n0,1\n")
    ecrire(tmp_path / "H10.csv", "essai,10\n")
    ecrire(tmp_path / "h2.csv", "essai,2\n")
    ecrire(tmp_path / "H3.csv", "x\ny\n")
    dossier = DossierCsv(tmp_path)
    assert dossier.fichiers == ["essai.csv"]
    assert dossier.capteurs == ["A"]
    assert list(dossier.reperes) == ["H2", "H10"]
    assert list(dossier.erreurs_reperes) == ["H3.csv"]
    assert instant(Limite("H10", -1.5), "essai.csv", dossier.reperes, 0) == 8.5
    assert instant(Limite("H10"), "inconnu.csv", dossier.reperes, 0) is None
    assert instant(Limite("fixe", 4), "essai.csv", dossier.reperes, 0) == 4
    ecrire(tmp_path / "h2.csv", "essai,2.25\n")
    assert dossier.a_change()
    dossier.actualiser()
    assert dossier.reperes["H2"] == {"essai.csv": 2.25}


def test_configurations(tmp_path):
    configs = Configurations(tmp_path)
    graphes = [Graphe("g1", x="Débit", y=["P"], disposition="superpose", points=True), Graphe("g2")]
    c = Configuration(graphes, Limite("H0", -1), Limite("fixe", 8))
    configs.enregistrer("Été", c)
    configs.enregistrer("b", Configuration())
    relu = Configurations(tmp_path)
    assert relu.noms == ["b", "Été"]
    assert relu["Été"] == c
    relu.supprimer("b")
    assert Configurations(tmp_path).noms == ["Été"]

    (tmp_path / NOM_FICHIER).write_text("{abîmé", encoding="utf-8")
    with pytest.raises(ValueError):
        Configurations(tmp_path)


def test_configuration_de_la_premiere_version(tmp_path):
    ecrire(
        tmp_path / NOM_FICHIER,
        '{"c": {"fichiers": ["a.csv"], "x": "Q", "y": ["P"],'
        ' "disposition": "superpose", "points": true}}',
    )
    assert Configurations(tmp_path)["c"] == Configuration(
        [Graphe("c", "Q", ["P"], "superpose", True)]
    )


def test_couleurs_stables():
    a = Attribution()
    a.mettre_a_jour(["f1", "f2", "f3"])
    a.mettre_a_jour(["f2", "f3"])
    assert (a["f2"], a["f3"]) == (1, 2)
    a.mettre_a_jour(["f0", "f2", "f3"])
    assert a["f0"] == 0


def test_couleurs_sans_repetition_ni_rouge():
    teintes = [couleur(i) for i in range(200)]
    assert len(set(teintes)) == 200
    assert ROUGE not in teintes


def test_nuances_distinctes_par_groupe():
    for nb_groupes in (1, 2, 6, 12):
        familles = [{nuance(g, nb_groupes, n) for n in range(20)} for g in range(nb_groupes)]
        if nb_groupes <= 6:
            assert all(len(f) == 20 for f in familles)
        assert len(set().union(*familles)) == sum(map(len, familles))  # aucune en commun
        assert ROUGE not in set().union(*familles)
