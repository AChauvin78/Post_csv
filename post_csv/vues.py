"""Vue d'un graphe : zoom et déplacement, avec une ou deux échelles Y."""

import pyqtgraph as pg


class Vue(pg.ViewBox):
    """Vue principale d'un cadre, avec si besoin une seconde échelle Y à droite.

    La souris agit sur les deux échelles dans le graphe, et sur une seule au-dessus de son axe.
    """

    droite: "VueDroite | None" = None

    def __init__(self):
        super().__init__()
        self.liees: list[pg.ViewBox] = []  # vues qui suivent l'axe X de celle-ci
        self.a_la_souris = False

    def wheelEvent(self, evenement, axis=None) -> None:
        self._suivre(lambda: super(Vue, self).wheelEvent(evenement, axis), axis)

    def mouseDragEvent(self, evenement, axis=None) -> None:
        self._suivre(lambda: super(Vue, self).mouseDragEvent(evenement, axis), axis)

    def _suivre(self, action, axis) -> None:
        """Applique aussi le zoom ou le déplacement vertical à l'échelle de droite."""
        a, b = self.viewRange()[1]
        self.a_la_souris = True
        try:
            action()
        finally:
            self.a_la_souris = False
        a2, b2 = self.viewRange()[1]
        if self.droite and axis is None and (a, b) != (a2, b2):
            c, d = self.droite.viewRange()[1]
            k = (d - c) / (b - a)
            self.droite.setYRange(c + (a2 - a) * k, c + (b2 - a) * k, padding=0)

    def linkedViewChanged(self, vue, axe) -> None:
        """Une vue qui suit celle-ci ne change son étendue que si on la zoome à la souris."""
        if vue not in self.liees or getattr(vue, "a_la_souris", False):
            super().linkedViewChanged(vue, axe)

    def childrenBounds(self, *args, **options):
        """L'étendue en X tient compte de toutes les courbes de même axe X."""
        x, y = super().childrenBounds(*args, **options)
        for vue in self.liees:
            autre = vue.childrenBounds(*args, **options)[0]
            if x and autre:
                x = [min(x[0], autre[0]), max(x[1], autre[1])]
            x = x or autre
        return [x, y]


class VueDroite(pg.ViewBox):
    """Seconde échelle Y, superposée à la vue principale qui reçoit la souris à sa place."""

    def __init__(self, cadre: pg.PlotItem):
        super().__init__(enableMenu=False)
        self.setParentItem(cadre)  # après l'initialisation, sinon l'échelle ne s'ajuste pas seule
        self._principale = cadre.vb
        self.placer(False)
        cadre.vb.droite = self
        cadre.vb.liees.append(self)
        self.setXLink(cadre.vb)
        cadre.vb.sigResized.connect(self._caler)
        self._caler()

    def placer(self, devant: bool) -> None:
        self.setZValue(self._principale.zValue() + (1 if devant else -1))

    def _caler(self) -> None:
        self.setGeometry(self._principale.geometry())
        self.linkedViewChanged(self._principale, self.XAxis)

    def wheelEvent(self, evenement, axis=None) -> None:
        if axis is None:
            evenement.ignore()
        else:
            super().wheelEvent(evenement, axis)

    def mouseDragEvent(self, evenement, axis=None) -> None:
        if axis is None:
            evenement.ignore()
        else:
            super().mouseDragEvent(evenement, axis)
