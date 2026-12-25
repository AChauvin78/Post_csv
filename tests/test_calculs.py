import numpy as np
import pytest

from post_csv.calculs import Formule, lisser, rassembler, valeurs_cles
from post_csv.configurations import CapteursCalcules
from post_csv.donnees import TEMPS, DossierCsv

A, B = np.array([1.0, 4.0, 9.0]), np.array([2.0, 0.0, 3.0])


@pytest.mark.parametrize(
    "texte, attendu",
    [
        ("[A] - [B]", [-1, 4, 6]),
        ("1,5 * [A] + 2 * 3", [7.5, 12, 19.5]),
        ("-[A]^2", [-1, -16, -81]),
        ("2^3^2 * [A] / 512", [1, 4, 9]),
        ("[A] - [B] - 1", [-2, 3, 5]),
        ("([A] + [B]) / 2", [1.5, 2, 6]),
        ("racine([A]) ** 2", [1, 4, 9]),
        ("max([A];[B])", [2, 4, 9]),
        ("min([A] ; 3,5)", [1, 3.5, 3.5]),
        ("[A] * COS(pi)", [-1, -4, -9]),
        ("[A] / [B]", [0.5, np.nan, 3]),
        ("1e1*[P [bar]]", [10, 40, 90]),
    ],
)
def test_formules(texte, attendu):
    valeurs = Formule(texte).calculer({"A": A, "B": B, "P [bar]": A})
    np.testing.assert_allclose(valeurs, attendu)


@pytest.mark.parametrize(
    "texte",
    ["", "3 + 2", "[A] +", "[A", "([A]", "[A])", "[A] [B]", "A + 1", "max([A])", "racine [A]",
     "min([A], [B])", "__import__('os')", "[A].shape", "[A] if 1", "(" * 5000 + "[A]" + ")" * 5000,
     "+".join(["[A]"] * 5000)],
)  # fmt: skip
def test_formules_refusees(texte):
    with pytest.raises(ValueError):
        Formule(texte)


def test_valeurs_cles():
    c = valeurs_cles(np.array([1, 2, np.nan, 3, 6.0]))
    assert (c.points, c.moyenne, c.mini, c.maxi, c.etendue) == (4, 3, 1, 6, 5)
    assert c.ecart == pytest.approx(np.std([1, 2, 3, 6], ddof=1))
    assert valeurs_cles(np.array([np.nan])) is None
    assert np.isnan(valeurs_cles(np.array([5.0])).ecart)


def test_groupe_chaque_essai_compte_autant():
    long, court = valeurs_cles(np.full(1000, 1.0)), valeurs_cles(np.array([2.0, 4.0]))
    g = rassembler([long, court])
    assert (g.moyenne, g.mini, g.maxi, g.essais, g.points) == (2, 1, 4, 2, 1002)
    assert g.dispersion == pytest.approx(np.std([1, 3], ddof=1))
    assert g.ecart == pytest.approx(court.ecart / 2)


def test_lissage():
    t = np.arange(0, 10, 0.1)
    droite = 2 * t + 5
    np.testing.assert_allclose(lisser(t, droite, 1.0)[5:-5], droite[5:-5])  # pas de décalage
    pic = np.zeros(100)
    pic[50] = 1
    lisse = lisser(t, pic, 0.4)
    np.testing.assert_allclose(lisse[47:54], [0, 0.2, 0.2, 0.2, 0.2, 0.2, 0], atol=1e-12)
    # Trous conservés, temps dans le désordre accepté, original intact.
    troue = droite.copy()
    troue[20:25] = np.nan
    assert np.isnan(lisser(t, troue, 1.0)).nonzero()[0].tolist() == [20, 21, 22, 23, 24]
    ordre = np.random.default_rng(0).permutation(100)
    np.testing.assert_allclose(lisser(t[ordre], pic[ordre], 0.4), lisse[ordre], atol=1e-12)
    np.testing.assert_allclose(lisser(t, pic, 0.1), pic, atol=1e-12)
    assert np.all(lisser(t, np.full(100, 300.1), 1.0) == 300.1)
    assert pic.sum() == 1


def test_capteurs_calcules(tmp_path):
    (tmp_path / "a.csv").write_text("t,E,S\n0,1,3\n1,2,5\n")
    (tmp_path / "b.csv").write_text("t,E\n0,1\n1,2\n")
    (tmp_path / "c.csv").write_text("t,E,S,Ecart\n0,1,3,100\n")
    calcules = CapteursCalcules(tmp_path)
    calcules.enregistrer("Double", Formule("2 * [Ecart]"))  # avant celui dont il dépend
    calcules.enregistrer("Ecart", Formule("[S] - [E]"))
    calcules.enregistrer("Boucle", Formule("[Boucle] + [E]"))
    assert calcules.utilisateurs("Ecart") == {"Double"}
    d = DossierCsv(tmp_path)
    assert d.charger("a.csv").keys() == {TEMPS, "E", "S"}
    d.definir_calcules(CapteursCalcules(tmp_path).formules)
    assert d.capteurs_par_fichier["a.csv"] == ["E", "S", "Ecart", "Double"]
    assert d.capteurs_par_fichier["b.csv"] == ["E"]
    assert d.capteurs == ["E", "S", "Ecart", "Double"]
    assert d.charger("a.csv")["Double"].tolist() == [4, 6]
    assert d.charger("c.csv")["Double"].tolist() == [200]  # la vraie mesure est prioritaire
    assert "Ecart" not in d.charger("b.csv")
    (tmp_path / "a.csv").write_text("t,E,S\n0,1,30\n1,2,50\n")
    d.actualiser()
    assert d.charger("a.csv")["Ecart"].tolist() == [29, 48]
    d.definir_calcules({})
    assert d.charger("a.csv").keys() == {TEMPS, "E", "S"}
