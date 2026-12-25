"""Calculs sur les mesures : valeurs clés, lissage et formules (aucune dépendance graphique)."""

import re
from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np

# ------------------------------------------------------------------ valeurs clés

VALEURS = {
    "moyenne": "Moyenne",
    "ecart": "Écart-type",
    "mini": "Minimum",
    "maxi": "Maximum",
    "etendue": "Étendue (max - min)",
}


@dataclass(frozen=True)
class Cles:
    """Valeurs clés d'un capteur, pour un essai ou pour un groupe d'essais."""

    points: int
    moyenne: float
    ecart: float
    mini: float
    maxi: float
    essais: int = 1
    dispersion: float = np.nan  # écart-type entre les moyennes des essais d'un groupe

    @property
    def etendue(self) -> float:
        return self.maxi - self.mini


def _ecart_type(valeurs: np.ndarray) -> float:
    """Comme ECARTYPE.STANDARD d'Excel : non défini pour une seule valeur."""
    return float(valeurs.std(ddof=1)) if len(valeurs) > 1 else np.nan


def valeurs_cles(mesures: np.ndarray) -> Cles | None:
    """None s'il n'y a aucune mesure valide."""
    v = mesures[np.isfinite(mesures)]
    if not len(v):
        return None
    return Cles(len(v), float(v.mean()), _ecart_type(v), float(v.min()), float(v.max()))


def rassembler(essais: Iterable[Cles]) -> Cles | None:
    """Valeurs d'un groupe. Chaque essai compte autant, quels que soient sa durée et sa cadence.

    Moyenne et écart-type : moyenne de ceux des essais. Minimum et maximum : extrêmes du groupe.
    """
    essais = list(essais)
    if not essais:
        return None
    moyennes = np.array([e.moyenne for e in essais])
    ecarts = np.array([e.ecart for e in essais])
    ecarts = ecarts[np.isfinite(ecarts)]
    return Cles(
        sum(e.points for e in essais),
        float(moyennes.mean()),
        float(ecarts.mean()) if len(ecarts) else np.nan,
        min(e.mini for e in essais),
        max(e.maxi for e in essais),
        len(essais),
        _ecart_type(moyennes),
    )


# ---------------------------------------------------------------------- lissage


def lisser(temps: np.ndarray, mesures: np.ndarray, duree: float) -> np.ndarray:
    """Moyenne glissante centrée, sur une durée en secondes : les pics ne sont pas décalés.

    Les cases vides le restent. Au début et à la fin du fichier, la moyenne porte sur les
    mesures disponibles.
    """
    if duree <= 0 or not len(temps):
        return mesures
    ordre = np.argsort(temps, kind="stable")
    t, v = temps[ordre], mesures[ordre]
    valides = np.isfinite(v)
    if not valides.any():
        return mesures
    centre = v[valides][0]  # retiré du cumul : précision gardée, et une mesure constante le reste
    cumul = np.concatenate([[0.0], np.cumsum(np.where(valides, v - centre, 0.0))])
    nombre = np.concatenate([[0], np.cumsum(valides)])
    demi = duree / 2 * (1 + 1e-6)  # arrondis : même nombre de mesures de chaque côté
    debut = np.searchsorted(t, t - demi, side="left")
    fin = np.searchsorted(t, t + demi, side="right")
    lisse = np.full(len(v), np.nan)
    n = nombre[fin] - nombre[debut]
    lisse[valides] = centre + (cumul[fin] - cumul[debut])[valides] / n[valides]
    resultat = np.empty_like(lisse)
    resultat[ordre] = lisse
    return resultat


# ----------------------------------------------------------- bande de référence

ESSAIS_MIN = 3  # en dessous, un écart-type entre essais ne veut rien dire
INSTANTS_MAX = 10_000  # par bande


@dataclass(frozen=True)
class Bande:
    """Moyenne et écart-type entre essais à chaque instant, NaN là où trop peu d'essais ont une mesure."""

    temps: np.ndarray
    moyenne: np.ndarray
    ecart: np.ndarray
    nombre: np.ndarray  # essais qui ont une mesure à cet instant
    essais: int


def bande(essais: Iterable[tuple[np.ndarray, np.ndarray]]) -> Bande | None:
    """Résume des essais (temps, mesures), de cadences et de durées quelconques.

    Chaque essai est interpolé entre ses mesures, jamais prolongé avant la première ni après la
    dernière. Un instant compte s'il reste au moins 3 essais et la moitié du groupe.
    """
    propres = []
    for t, v in essais:
        ordre = np.argsort(t, kind="stable")
        t, v = t[ordre], v[ordre]
        if np.isfinite(v).any() and len(t) > 1 and t[-1] > t[0]:
            propres.append((t, v))
    if len(propres) < ESSAIS_MIN:
        return None
    debut, fin = min(t[0] for t, _ in propres), max(t[-1] for t, _ in propres)
    cadences = [np.median(d[d > 0]) for d in (np.diff(t) for t, _ in propres)]
    pas = max(float(np.median(cadences)), (fin - debut) / INSTANTS_MAX)
    marge = pas * 1e-6  # arrondis du recalage : ne pas perdre la première ou la dernière mesure
    temps = np.arange(np.ceil((debut - marge) / pas), np.floor((fin + marge) / pas) + 1) * pas
    valeurs = np.full((len(propres), len(temps)), np.nan)
    for ligne, (t, v) in zip(valeurs, propres, strict=True):
        dedans = (temps >= t[0] - marge) & (temps <= t[-1] + marge)
        ligne[dedans] = np.interp(temps[dedans], t, v)
    presents = np.isfinite(valeurs)
    nombre = presents.sum(axis=0)
    assez = nombre >= max(ESSAIS_MIN, len(propres) / 2)
    if not assez.any():
        return None
    garder = slice(int(assez.argmax()), len(assez) - int(assez[::-1].argmax()))
    temps, valeurs, presents = temps[garder], valeurs[:, garder], presents[:, garder]
    nombre, assez = nombre[garder], assez[garder]
    n = np.where(assez, nombre, ESSAIS_MIN)
    moyenne = np.where(presents, valeurs, 0).sum(axis=0) / n
    carres = np.where(presents, valeurs - moyenne, 0) ** 2
    ecart = np.sqrt(carres.sum(axis=0) / (n - 1))
    return Bande(
        temps, np.where(assez, moyenne, np.nan), np.where(assez, ecart, np.nan), nombre, len(propres)
    )


# --------------------------------------------------------------------- formules

FONCTIONS = {
    "racine": (np.sqrt, 1),
    "abs": (np.abs, 1),
    "exp": (np.exp, 1),
    "ln": (np.log, 1),
    "log10": (np.log10, 1),
    "sin": (np.sin, 1),
    "cos": (np.cos, 1),
    "tan": (np.tan, 1),
    "min": (np.minimum, 2),
    "max": (np.maximum, 2),
}
CONSTANTES = {"pi": np.pi}
OPERATIONS = {
    "+": np.add,
    "-": np.subtract,
    "*": np.multiply,
    "/": np.divide,
    "^": np.power,
}
_NOMBRE = re.compile(r"\d+(?:[.,]\d+)?(?:[eE][+-]?\d+)?")
_MOT = re.compile(r"[^\W\d]\w*")
_FIN = ("fin", "")


def _decouper(texte: str) -> list[tuple[str, object]]:
    """Morceaux de la formule : ("nombre", 1.5), ("capteur", nom), ("mot", nom) ou ("signe", s)."""
    morceaux, i = [], 0
    while i < len(texte):
        c = texte[i]
        if c.isspace():
            i += 1
        elif c == "[":  # un nom de capteur peut lui-même contenir des crochets
            niveau, fin = 1, i + 1
            while fin < len(texte) and niveau:
                niveau += {"[": 1, "]": -1}.get(texte[fin], 0)
                fin += 1
            if niveau:
                raise ValueError("il manque un crochet fermant « ] »")
            morceaux.append(("capteur", texte[i + 1 : fin - 1].strip()))
            i = fin
        elif trouve := _NOMBRE.match(texte, i):
            morceaux.append(("nombre", float(trouve[0].replace(",", "."))))
            i = trouve.end()
        elif trouve := _MOT.match(texte, i):
            morceaux.append(("mot", trouve[0]))
            i = trouve.end()
        elif texte.startswith("**", i):
            morceaux.append(("signe", "^"))
            i += 2
        elif c in "+-*/^();":
            morceaux.append(("signe", c))
            i += 1
        else:
            raise ValueError(f"caractère « {c} » non reconnu")
    return morceaux


class Formule:
    """Formule entre capteurs, écrits entre crochets : « [Sortie (bar)] - [Entrée (bar)] ».

    Le texte est analysé ici et n'est jamais exécuté comme du code Python.
    """

    def __init__(self, texte: str):
        self.texte = texte.strip()
        self._morceaux, self._place = _decouper(self.texte), 0
        self.capteurs = list(dict.fromkeys(v for genre, v in self._morceaux if genre == "capteur"))
        if not self._morceaux:
            raise ValueError("la formule est vide")
        try:
            self._arbre = self._somme()
            self._verifier_profondeur()
        except RecursionError:
            raise ValueError("la formule est trop compliquée") from None
        if self._suivant() != _FIN:
            raise ValueError(f"« {self._suivant()[1]} » n'est pas attendu ici")
        if not self.capteurs:
            raise ValueError("la formule n'utilise aucun capteur : les écrire entre crochets [ ]")

    def calculer(self, colonnes: dict[str, np.ndarray]) -> np.ndarray:
        """Valeurs calculées ligne par ligne ; vides là où le calcul est impossible."""
        with np.errstate(all="ignore"):
            valeurs = self._valeur(self._arbre, colonnes)
        return np.where(np.isfinite(valeurs), valeurs, np.nan)

    def _valeur(self, noeud, colonnes):
        genre, *contenu = noeud
        if genre == "nombre":
            return np.float64(contenu[0])
        if genre == "capteur":
            return colonnes[contenu[0]]
        fonction, arguments = contenu
        return fonction(*(self._valeur(a, colonnes) for a in arguments))

    def _verifier_profondeur(self) -> None:
        """Une formule acceptée doit pouvoir être calculée."""
        niveau, profondeur = [self._arbre], 0
        while niveau:
            niveau = [a for n in niveau if n[0] == "calcul" for a in n[2]]
            profondeur += 1
        if profondeur > 200:
            raise RecursionError

    # Analyse, de l'opération la moins prioritaire à la plus prioritaire.

    def _suivant(self) -> tuple[str, object]:
        return self._morceaux[self._place] if self._place < len(self._morceaux) else _FIN

    def _prendre(self, *signes: str) -> str:
        """Avance si le morceau suivant est un de ces signes, et le renvoie."""
        genre, valeur = self._suivant()
        if genre == "signe" and valeur in signes:
            self._place += 1
            return valeur
        return ""

    def _somme(self):
        gauche = self._produit()
        while signe := self._prendre("+", "-"):
            gauche = ("calcul", OPERATIONS[signe], (gauche, self._produit()))
        return gauche

    def _produit(self):
        gauche = self._oppose()
        while signe := self._prendre("*", "/"):
            gauche = ("calcul", OPERATIONS[signe], (gauche, self._oppose()))
        return gauche

    def _oppose(self):
        if self._prendre("-"):
            return ("calcul", np.negative, (self._oppose(),))
        if self._prendre("+"):
            return self._oppose()
        return self._puissance()

    def _puissance(self):
        base = self._element()
        if self._prendre("^"):
            return ("calcul", np.power, (base, self._oppose()))
        return base

    def _element(self):
        genre, valeur = self._suivant()
        self._place += 1
        if genre in ("nombre", "capteur"):
            return (genre, valeur)
        if genre == "mot":
            if valeur.lower() in CONSTANTES:
                return ("nombre", CONSTANTES[valeur.lower()])
            if valeur.lower() not in FONCTIONS:
                raise ValueError(f"« {valeur} » est inconnu : écrire les capteurs entre crochets [ ]")
            return self._appel(valeur.lower())
        if valeur == "(":
            contenu = self._somme()
            if not self._prendre(")"):
                raise ValueError("il manque une parenthèse fermante « ) »")
            return contenu
        if genre == "fin":
            raise ValueError("la formule n'est pas terminée")
        raise ValueError(f"« {valeur} » n'est pas attendu ici")

    def _appel(self, nom: str):
        fonction, nb = FONCTIONS[nom]
        if not self._prendre("("):
            raise ValueError(f"« {nom} » doit être suivi d'une parenthèse")
        arguments = [self._somme()]
        while self._prendre(";"):
            arguments.append(self._somme())
        if not self._prendre(")"):
            raise ValueError("il manque une parenthèse fermante « ) »")
        if len(arguments) != nb:
            attendu = "une seule valeur" if nb == 1 else "deux valeurs séparées par « ; »"
            raise ValueError(f"« {nom} » attend {attendu}")
        return ("calcul", fonction, tuple(arguments))
