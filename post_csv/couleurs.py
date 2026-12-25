"""Couleurs et types de trait des courbes (aucune dépendance graphique).

Les couleurs d'ici sont celles du thème clair et des images. `theme.visible` les adapte au fond sombre.
"""

from functools import cache

import numpy as np

ENCRE = "#191919"  # presque noir : textes, et courbes sans couleur propre
ROUGE = "#e60000"  # réservé à l'essai ou au groupe mis en avant
GRIS_BANDE = "#3c3c3c"  # moyenne de référence, sur des essais de toutes les couleurs
# Fichiers hors des groupes comparés. Les suivants, calculés, sont à peine teintés.
GRIS = ["#9a9a9a", "#5c5c5c", "#c0c0c0", "#7a7a7a", "#404040", "#adadad"]

# Premières couleurs, choisies à la main. Les suivantes sont calculées par `couleur`.
COULEURS = ["#257de0", "#e09600", "#00b894", "#6a4ce2", "#ee7fac", "#008a17"]
# Groupes comparés : teinte centrale de chaque famille, en degrés (bleu, ocre, vert, violet…).
FAMILLES = [255, 75, 145, 310, 200, 345]
DEMI_FAMILLE = 24
# Le type de trait distingue seulement les capteurs : longueurs trait, vide, trait, vide…
TRAITS = [None, [5, 3], [1.5, 2], [5, 2, 1.5, 2], [12, 3], [12, 3, 1.5, 3]]
# Réglages à la main : traits proposés, et symboles avec leurs sommets autour du point.
TRAITS_NOMMES = {
    "Continu": None,
    "Tirets": [5, 3],
    "Pointillés": [1.5, 2],
    "Tirets et points": [5, 2, 1.5, 2],
    "Longs tirets": [12, 3],
}
SANS = "sans"  # pas de trait, ou pas de points
SYMBOLES = {
    "rond": ("Ronds", None),
    "carre": ("Carrés", [(-0.85, -0.85), (0.85, -0.85), (0.85, 0.85), (-0.85, 0.85)]),
    "triangle": ("Triangles", [(0, -1.1), (1.05, 0.75), (-1.05, 0.75)]),
    "losange": ("Losanges", [(0, -1.2), (1.2, 0), (0, 1.2), (-1.2, 0)]),
}


# Passage des intensités lumineuses rouge, vert, bleu à l'espace OKLab, en deux étapes.
_VERS_CONES = np.array([
    [0.4122214708, 0.2119034982, 0.0883024619],
    [0.5363325363, 0.6806995451, 0.2817188376],
    [0.0514459929, 0.1073969566, 0.6299787005],
])  # fmt: skip
_VERS_LAB = np.array([
    [0.2104542553, 1.9779984951, 0.0259040371],
    [0.7936177850, -2.4285922050, 0.7827717662],
    [-0.0040720468, 0.4505937099, -0.8086757660],
])  # fmt: skip


def _oklab(rvb: np.ndarray) -> np.ndarray:
    """Espace où la distance entre deux couleurs suit la différence perçue par l'œil."""
    lineaire = np.where(rvb <= 0.04045, rvb / 12.92, ((rvb + 0.055) / 1.055) ** 2.4)
    return np.cbrt(lineaire @ _VERS_CONES) @ _VERS_LAB


def _hexa(rvb) -> str:
    return "#%02x%02x%02x" % tuple(int(v) for v in rvb)


def _lire(couleurs: list[str]) -> np.ndarray:
    return np.array([[int(c[i : i + 2], 16) for i in (1, 3, 5)] for c in couleurs]) / 255


@cache
def _candidates(ternes: bool = False) -> tuple[np.ndarray, np.ndarray]:
    """Couleurs utilisables (RVB et OKLab), sans rouge ni teintes trop pâles sur du blanc.

    Assez vives pour ne pas être prises pour des gris, ou au contraire `ternes`.
    """
    niveaux = np.arange(0, 256, 15)
    rvb = np.stack(np.meshgrid(niveaux, niveaux, niveaux, indexing="ij"), -1).reshape(-1, 3)
    lab = _oklab(rvb / 255)
    clarte, saturation = lab[:, 0], np.hypot(lab[:, 1], lab[:, 2])
    loin_du_rouge = np.linalg.norm(lab - _oklab(_lire([ROUGE])), axis=1) > 0.2
    vivacite = saturation < 0.045 if ternes else saturation > 0.06
    garder = (clarte > 0.3) & (clarte < 0.82) & vivacite & loin_du_rouge
    return rvb[garder], lab[garder]


def _espacer(choisies: list[str], rvb: np.ndarray, lab: np.ndarray) -> list[str]:
    """Complète la liste, avec à chaque fois la couleur la plus éloignée des précédentes."""
    choisies = list(choisies)
    ecarts = np.linalg.norm(lab[:, None] - _oklab(_lire(choisies)), axis=2).min(axis=1)
    while ecarts.max() > 1e-6:
        i = int(ecarts.argmax())
        choisies.append(_hexa(rvb[i]))
        ecarts = np.minimum(ecarts, np.linalg.norm(lab - lab[i], axis=1))
    return choisies


@cache
def _palette() -> list[str]:
    return _espacer(COULEURS, *_candidates())


def couleur(numero: int) -> str:
    """Couleur propre à ce numéro (plus de mille avant la première répétition)."""
    palette = _palette()
    return palette[numero % len(palette)]


@cache
def _famille(groupe: int, nb_groupes: int) -> list[str]:
    """Nuances d'un groupe : des teintes voisines, que les autres groupes n'utilisent pas."""
    if nb_groupes <= len(FAMILLES):
        centres = np.array(FAMILLES[:nb_groupes], float)
    else:
        centres = np.linspace(60, 345, nb_groupes)
    ecart = np.diff(np.sort(centres)).min() if nb_groupes > 1 else 360
    rvb, lab = _candidates()
    teinte = np.degrees(np.arctan2(lab[:, 2], lab[:, 1]))
    distance = np.abs((teinte - centres[groupe] + 180) % 360 - 180)
    garder = (distance < min(DEMI_FAMILLE, ecart / 2)) & (np.hypot(lab[:, 1], lab[:, 2]) > 0.09)
    if not garder.any():  # des dizaines de groupes : au moins la teinte la plus proche
        garder = distance == distance.min()
    rvb, lab, distance = rvb[garder], lab[garder], distance[garder]
    # Première nuance : franche et ni claire ni foncée, elle représente aussi le groupe.
    saturation = np.hypot(lab[:, 1], lab[:, 2])
    base = int(np.argmin(np.abs(lab[:, 0] - 0.6) + distance / 100 - saturation))
    return _espacer([_hexa(rvb[base])], rvb, lab)


def nuance(groupe: int, nb_groupes: int, numero: int) -> str:
    """Couleur d'un fichier dans la famille de son groupe."""
    famille = _famille(groupe, nb_groupes)
    return famille[numero % len(famille)]


@cache
def _gris() -> list[str]:
    return _espacer(GRIS, *_candidates(ternes=True))


def gris(numero: int) -> str:
    """Nuances des fichiers hors des groupes comparés, sans répétition."""
    return _gris()[numero % len(_gris())]


@cache
def eclaircir(teinte: str) -> str:
    """Même teinte, assez claire pour un fond sombre. Une couleur claire change à peine."""
    clarte, *ab = _oklab(_lire([teinte]))[0]
    clarte = max(clarte, 0.32 + 0.65 * clarte)
    for vivacite in np.linspace(1, 0, 51):  # la moins affadie que l'écran sache montrer
        lab = np.array([clarte, *(vivacite * v for v in ab)])
        lineaire = (lab @ np.linalg.inv(_VERS_LAB)) ** 3 @ np.linalg.inv(_VERS_CONES)
        if (lineaire > -1e-4).all() and (lineaire < 1 + 1e-4).all():
            break
    lineaire = lineaire.clip(0, 1)
    rvb = np.where(lineaire <= 0.0031308, lineaire * 12.92, 1.055 * lineaire ** (1 / 2.4) - 0.055)
    return _hexa(np.round(rvb * 255))


class Attribution:
    """Donne un numéro stable à chaque élément tracé.

    Retirer un fichier ne change donc pas la couleur des autres.
    """

    def __init__(self):
        self._numeros: dict = {}

    def mettre_a_jour(self, elements) -> None:
        self._numeros = {e: n for e, n in self._numeros.items() if e in elements}
        for e in elements:
            if e not in self._numeros:
                pris = set(self._numeros.values())
                self._numeros[e] = next(n for n in range(len(pris) + 1) if n not in pris)

    def __getitem__(self, element) -> int:
        return self._numeros[element]
