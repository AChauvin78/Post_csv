"""Graphes : couleurs, styles, légende, axes, zoom, survol et disposition."""

import json

import pytest
from PySide6.QtCore import QPointF
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from pilotage import (
    ajouter_essais,
    aspects,
    cadre,
    choisir_graphes,
    choisir_x,
    cliquer_legende,
    cocher,
    composer,
    courbes,
    legende,
    molette,
)
from post_csv.configurations import PAR_FICHIER, SUPERPOSE, Graphe
from post_csv.courbes import NuagePoints
from post_csv.donnees import TEMPS
from post_csv.edition import EditionCourbes
from post_csv.couleurs import ENCRE, ROUGE, SYMBOLES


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
