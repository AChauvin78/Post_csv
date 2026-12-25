"""Gestes et lectures communs aux tests qui pilotent la vraie fenêtre."""

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from post_csv.courbes import NuagePoints
from post_csv.fenetre.commun import HISTOGRAMME
from post_csv.legende import MARGE, hauteur_ligne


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


def choisir_origine(f, repere):
    f.origine.setCurrentIndex(f.origine.findData(repere))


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


def ajouter_essais(f, nb):
    noms = [f"e{i:02d}.csv" for i in range(nb)]
    for i, nom in enumerate(noms):
        (f.dossier.dossier / nom).write_text(f"t,P,Q\n0,{i},{i}\n1,{i},{i + 1}\n2,{i},{i}\n")
    f.actualiser()
    cocher(f.liste_fichiers, *noms)
    return noms


def histogramme(f, *capteurs):
    f.mode.setCurrentIndex(HISTOGRAMME)
    f.onglets.setCurrentIndex(1)  # « Composer »
    cocher(f.liste_capteurs, *capteurs)


def barres(f):
    return f.histogrammes.zones[0]


def moyennes(f, capteur):
    return {e.nom: e.cles[capteur].moyenne for e in barres(f).lignes if capteur in e.cles}


def noms_graphes(f):
    return [f.liste_graphes.item(i).text() for i in range(f.liste_graphes.count())]


def titres(f):
    return [z.capteurs for z in f.histogrammes.zones]


def choisir_bande(f, valeur):
    f.choix_bande.setCurrentIndex(f.choix_bande.findData(valeur))
