"""Valeurs clés en chiffres : tableau à l'écran et classeur Excel."""

from datetime import datetime
from math import isfinite

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTableWidget, QTableWidgetItem

from .calculs import VALEURS
from .histogramme import Ligne


def tableau(lignes: list[Ligne], capteurs: list[str], par_groupe: bool) -> tuple[list[str], list[list]]:
    """Titres et lignes du tableau : une ligne par essai (ou groupe) et par capteur."""
    lignes = [e for e in lignes if not e.titre]
    avec_groupe = any(e.groupe for e in lignes)
    if par_groupe:
        titres = ["Groupe", "Capteur", "Essais", "Mesures", "Moyenne", "Écart-type entre essais"]
        titres += ["Écart-type moyen des essais", "Minimum", "Maximum", VALEURS["etendue"]]
    else:
        titres = ["Groupe"] if avec_groupe else []
        titres += ["Essai", "Capteur", "Mesures", *VALEURS.values()]
    contenu = []
    for e in lignes:
        for capteur in capteurs:
            c = e.cles.get(capteur)
            debut = [e.nom] if par_groupe or not avec_groupe else [e.groupe, e.nom]
            if c is None:
                valeurs = [0] * (2 if par_groupe else 1) + [None] * (6 if par_groupe else 5)
            elif par_groupe:
                valeurs = [c.essais, c.points, c.moyenne, c.dispersion, c.ecart]
                valeurs += [c.mini, c.maxi, c.etendue]
            else:
                valeurs = [c.points, *(getattr(c, v) for v in VALEURS)]
            valeurs = [v if v is None or isfinite(v) else None for v in valeurs]
            contenu.append([*debut, capteur, *valeurs])
    return titres, contenu


class Tableau(QTableWidget):
    """Valeurs clés en chiffres. Un clic sur un titre trie."""

    def __init__(self):
        super().__init__()
        self.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.setFrameShape(QTableWidget.Shape.NoFrame)
        self.setAlternatingRowColors(True)
        self.setWordWrap(False)
        self.verticalHeader().hide()

    def remplir(self, titres: list[str], contenu: list[list]) -> None:
        self.setSortingEnabled(False)  # sinon les lignes bougent pendant le remplissage
        self.clear()
        self.setRowCount(len(contenu))
        self.setColumnCount(len(titres))
        self.setHorizontalHeaderLabels(titres)
        for i, valeurs in enumerate(contenu):
            for j, v in enumerate(valeurs):
                element = QTableWidgetItem()
                if v is not None:
                    element.setData(Qt.ItemDataRole.DisplayRole, v)
                if not isinstance(v, str):
                    element.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                self.setItem(i, j, element)
        self.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        self.setSortingEnabled(True)
        self.resizeColumnsToContents()

    def texte(self) -> str:
        """Lignes choisies, ou toutes, à coller dans Excel avec la virgule ou le point du PC."""
        point = self.locale().decimalPoint()
        choisies = sorted({i.row() for i in self.selectedIndexes()}) or range(self.rowCount())
        colonnes = range(self.columnCount())

        def ecrire(i: int, j: int) -> str:
            v = self.item(i, j).data(Qt.ItemDataRole.DisplayRole)
            if isinstance(v, float):
                return f"{v:.10g}".replace(".", point)
            return "" if v is None else str(v)

        lignes = [[self.horizontalHeaderItem(j).text() for j in colonnes]]
        lignes += [[ecrire(i, j) for j in colonnes] for i in choisies]
        return "\n".join("\t".join(ligne) for ligne in lignes)


def ecrire_excel(
    chemin: str,
    lignes: list[Ligne],
    capteurs: list[str],
    par_groupe: bool,
    informations: list[tuple[str, str]],
) -> None:
    """Un classeur : toutes les valeurs, une feuille par valeur clé, et comment c'est calculé."""
    from openpyxl import Workbook  # chargé seulement ici : l'outil marche sans
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Alignment, Font
    from openpyxl.utils import get_column_letter

    classeur = Workbook()
    classeur.remove(classeur.active)

    def feuille(nom: str, titres: list[str], contenu: list[list], fixes: int) -> None:
        f = classeur.create_sheet(nom)
        for i, valeurs in enumerate([titres, *contenu], start=1):
            for j, v in enumerate(valeurs, start=1):
                if v is None:
                    continue
                texte = isinstance(v, str)
                case = f.cell(i, j, ILLEGAL_CHARACTERS_RE.sub("", v) if texte else v)
                if texte:
                    case.data_type = "s"  # un nom qui commence par « = » n'est pas une formule
        for j, titre in enumerate(titres, start=1):
            f.cell(1, j).font = Font(bold=True)
            f.cell(1, j).alignment = Alignment(wrap_text=True, vertical="top")
            textes = [str(v[j - 1]) for v in contenu if isinstance(v[j - 1], str)]
            large = max(map(len, textes), default=0) + 2
            f.column_dimensions[get_column_letter(j)].width = min(60, max(14, large))
        f.freeze_panes = f.cell(2, fixes + 1)
        if contenu:
            f.auto_filter.ref = f.dimensions

    titres, contenu = tableau(lignes, capteurs, par_groupe)
    feuille("Toutes les valeurs", titres, contenu, titres.index("Capteur") + 1)
    essais = [e for e in lignes if not e.titre]
    avec_groupe = not par_groupe and any(e.groupe for e in essais)
    for valeur, titre in VALEURS.items():
        croise = [
            [
                *([e.groupe] if avec_groupe else []),
                e.nom,
                *(
                    v if c in e.cles and isfinite(v := getattr(e.cles[c], valeur)) else None
                    for c in capteurs
                ),
            ]
            for e in essais
        ]
        entete = ["Groupe"] * (avec_groupe or par_groupe) + ["Essai"] * (not par_groupe)
        feuille(titre.split(" (")[0], [*entete, *capteurs], croise, len(entete))
    informations = [("Créé le", datetime.now().strftime("%d/%m/%Y %H:%M")), *informations]
    feuille("Informations", ["Élément", "Valeur"], [list(i) for i in informations], 0)
    classeur.save(chemin)
