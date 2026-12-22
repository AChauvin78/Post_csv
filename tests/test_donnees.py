import os

import numpy as np
import pytest

from post_csv.configurations import NOM_FICHIER, Configuration, Configurations
from post_csv.donnees import TEMPS, DossierCsv, charger_csv
from post_csv.style import Attribution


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


def test_configurations(tmp_path):
    configs = Configurations(tmp_path)
    c = Configuration(["é.csv"], x="Débit", y=["P"], disposition="superpose", points=True)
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


def test_couleurs_stables():
    a = Attribution()
    a.mettre_a_jour(["f1", "f2", "f3"])
    a.mettre_a_jour(["f2", "f3"])
    assert (a["f2"], a["f3"]) == (1, 2)
    a.mettre_a_jour(["f0", "f2", "f3"])
    assert a["f0"] == 0
