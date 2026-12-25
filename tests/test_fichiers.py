"""Groupes de fichiers, comparaison, mise en rouge et bande de référence."""

import pytest
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QApplication

from pilotage import (
    ajouter_essais,
    aspects,
    cadre,
    choisir_bande,
    choisir_x,
    cliquer_legende,
    cocher,
    composer,
    courbes,
    legende,
)
from post_csv.configurations import PAR_FICHIER, SUPERPOSE, Graphe
from post_csv.donnees import TEMPS
from post_csv.fenetre import FenetrePrincipale
from post_csv.fenetre.commun import CONFIG_AUTO, COURBES, HISTOGRAMME
from post_csv.couleurs import GRIS, ROUGE, nuance


def test_groupes_de_fichiers(fenetre, monkeypatch):
    f = fenetre
    monkeypatch.setattr(f, "_confirmer", lambda _: True)

    def choisir_groupe(nom):
        f.choix_groupe.setCurrentText(nom)
        f.choix_groupe.activated.emit(f.choix_groupe.currentIndex())

    def saisir(nom):
        monkeypatch.setattr("PySide6.QtWidgets.QInputDialog.getItem", lambda *_: (nom, True))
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
    monkeypatch.setattr("PySide6.QtWidgets.QMessageBox.warning", lambda *_: None)
    f.ouvrir_dossier(f.dossier.dossier)
    cocher(f.liste_fichiers, "a.csv")
    assert not f.action_groupe.isEnabled()
    assert chemin.read_text() == "{abime"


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

    monkeypatch.setattr("post_csv.fenetre.dialogues.ChoixComparaison.exec", accepter)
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

        monkeypatch.setattr("post_csv.fenetre.dialogues.ChoixComparaison.exec", accepter)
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
