"""Mode sombre : couleurs lisibles, choix retenu et images toujours sur fond blanc."""

import numpy as np
import pytest
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication

from pilotage import cadre, cocher, histogramme, molette
from post_csv import couleurs, theme
from post_csv.capteurs import ReglageLissage
from post_csv.edition import EditionCourbes


def lire(teinte):
    return couleurs._oklab(couleurs._lire([teinte]))[0]


def contraste(teinte, fond):
    """Rapport de luminance entre deux couleurs : 1 si elles sont identiques, 21 au plus."""

    def luminance(c):
        v = couleurs._lire([c])[0]
        v = np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)
        return float(v @ [0.2126, 0.7152, 0.0722]) + 0.05

    a, b = luminance(teinte), luminance(fond)
    return max(a, b) / min(a, b)


@pytest.fixture
def sombre(fenetre):
    """La fenêtre en mode sombre, puis l'application remise en clair."""
    app = QApplication.instance()
    fenetre.changer_theme(True)
    yield fenetre
    theme.appliquer_theme(app, sombre=False)
    app.setStyleSheet("")
    app.setPalette(QPalette())


def test_couleurs_lisibles_sur_fond_sombre():
    fond = theme.NEUTRES["fond"][1]
    utiles = [couleurs.couleur(i) for i in range(40)]
    utiles += [couleurs.nuance(g, 3, i) for g in range(3) for i in range(12)]
    utiles += [couleurs.gris(i) for i in range(12)]
    for teinte in {*utiles, couleurs.ENCRE, couleurs.ROUGE, couleurs.GRIS_BANDE}:
        ecran = theme.COURBES_SOMBRES.get(teinte) or couleurs.eclaircir(teinte)
        assert contraste(ecran, fond) > 2.7, teinte
    # Les premières couleurs restent bien distinctes entre elles et du rouge.
    vues = [lire(couleurs.eclaircir(c)) for c in utiles[:20]]
    vues.append(lire(theme.COURBES_SOMBRES[couleurs.ROUGE]))
    ecarts = [np.linalg.norm(a - b) for i, a in enumerate(vues) for b in vues[:i]]
    assert min(ecarts) > 0.08


def test_gris_sans_repetition():
    gris = [couleurs.gris(i) for i in range(40)]
    assert len(set(gris)) == 40 and gris[:6] == couleurs.GRIS
    assert not set(gris) & {couleurs.nuance(g, 6, i) for g in range(6) for i in range(40)}


def test_changer_de_theme_garde_l_affichage(sombre):
    f = sombre
    assert f.reglages.value("theme") == "sombre"
    cocher(f.liste_fichiers, "a.csv", "b.csv")
    cocher(f.liste_y, "P")
    courbe = next(iter(f.graphes._courbes.values()))[0]
    attendue = couleurs.eclaircir(courbe.couleur)
    assert courbe.element.opts["pen"].color().name() == attendue != courbe.couleur
    f.graphes.resize(800, 500)
    molette(f, cadre(f).vb.mapViewToScene(cadre(f).vb.viewRect().center()))
    vue, element = cadre(f).vb.viewRange(), courbe.element

    f.bouton_theme.click()
    assert f.reglages.value("theme") == "clair" and not theme.est_sombre()
    assert courbe.element is element and cadre(f).vb.viewRange() == vue  # rien n'est retracé
    assert element.opts["pen"].color().name() == courbe.couleur
    assert f.graphes.backgroundBrush().color().name() == "#ffffff"
    f.bouton_theme.click()
    assert f.graphes.backgroundBrush().color().name() == theme.NEUTRES["fond"][1]


def test_images_identiques_dans_les_deux_themes(sombre):
    f = sombre
    cocher(f.liste_fichiers, "a.csv", "b.csv")
    cocher(f.liste_y, "P", "Q")
    f.mettre_en_rouge("fichier", "b.csv")
    en_sombre = f.graphes.image()
    ecran = f.graphes.grab().toImage()
    assert ecran.pixelColor(2, 2).name() == theme.NEUTRES["fond"][1]  # l'écran, lui, reste sombre
    f.changer_theme(False)
    assert en_sombre == f.graphes.image() and en_sombre.pixelColor(2, 2).name() == "#ffffff"

    f.changer_theme(True)
    histogramme(f, "P")
    en_sombre = f.histogrammes.image(600, 400)
    f.changer_theme(False)
    assert en_sombre == f.histogrammes.image(600, 400)


def test_dialogues_en_sombre(sombre):
    f = sombre
    cocher(f.liste_fichiers, "a.csv")
    cocher(f.liste_y, "P")
    d = EditionCourbes(f, f._styles, lambda: f.graphes.legende.entrees, f._tracer)
    d.pastilles[couleurs.ENCRE].click()  # noir sur le papier, presque blanc à l'écran
    courbe = next(iter(f.graphes._courbes.values()))[0]
    assert courbe.couleur == couleurs.ENCRE
    assert contraste(courbe.element.opts["pen"].color().name(), theme.NEUTRES["fond"][1]) > 7
    d.close()
    ReglageLissage(f, {}, f.dossier.capteurs, set(), 1.0, lambda _: None).close()
