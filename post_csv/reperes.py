"""Temps d'intérêt (H0.csv, H1.csv, ...) et limites temporelles."""

import csv
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .donnees_format import detecter_format

MOTIF = re.compile(r"H\d+\.csv", re.IGNORECASE)

EXTREMITE = ""  # début ou fin du fichier : pas de limite
FIXE = "fixe"  # temps donné directement en secondes


def est_un_repere(nom_fichier: str) -> bool:
    return MOTIF.fullmatch(nom_fichier) is not None


def _nombre(texte: str) -> float | None:
    try:
        valeur = float(texte.strip().replace(",", "."))
    except ValueError:
        return None
    return valeur if np.isfinite(valeur) else None


def _cle(nom: str) -> str:
    """« Essai1.csv », « essai1 » et « C:\\mesures\\essai1.csv » désignent le même essai."""
    return re.split(r"[\\/]", nom.strip())[-1].lower().removesuffix(".csv")


def lire_repere(chemin: Path, essais: list[str]) -> dict[str, float]:
    """Renvoie {fichier d'essai: temps en secondes}.

    Formats acceptés, avec ou sans ligne de titres :
    - une ligne par essai : nom du fichier et temps ;
    - une colonne par essai : noms en titres, temps sur la ligne suivante ;
    - un seul temps, valable pour tous les essais.
    """
    fmt = detecter_format(chemin)
    texte = chemin.read_text(encoding=fmt.encodage, errors="replace")
    lignes_texte = [ligne for ligne in texte.splitlines() if ligne.strip()]
    lignes = list(csv.reader(lignes_texte, delimiter=fmt.separateur))
    par_cle = {_cle(e): e for e in essais}

    temps = {}
    for ligne in lignes:
        place = next((i for i, cellule in enumerate(ligne) if _cle(cellule) in par_cle), None)
        if place is None:
            continue
        autres = ligne[place + 1 :] + ligne[:place][::-1]
        valeurs = [v for v in map(_nombre, autres) if v is not None]
        if valeurs:
            temps[par_cle[_cle(ligne[place])]] = valeurs[0]
    if temps:
        return temps

    if len(lignes) == 2:
        for titre, cellule in zip(*lignes):
            if _cle(titre) in par_cle and (valeur := _nombre(cellule)) is not None:
                temps[par_cle[_cle(titre)]] = valeur
        if temps:
            return temps

    # Une ligne entière peut être un seul nombre à virgule décimale (« 12,5 »).
    uniques = [v for v in map(_nombre, lignes_texte) if v is not None]
    if not uniques:
        uniques = [v for v in (_nombre(ligne[0]) for ligne in lignes) if v is not None]
    if len(uniques) == 1:
        return dict.fromkeys(essais, uniques[0])
    raise ValueError("format non reconnu (attendu : nom du fichier d'essai, temps)")


@dataclass
class Limite:
    """Un instant : EXTREMITE, FIXE ou un repère (« H0 »), plus un décalage en secondes."""

    repere: str = EXTREMITE
    decalage: float = 0.0


def instant(
    limite: Limite, essai: str, reperes: dict[str, dict[str, float]], extremite: float
) -> float | None:
    """Temps de la limite pour cet essai, ou None si le repère n'y est pas défini."""
    if limite.repere == EXTREMITE:
        return extremite
    if limite.repere == FIXE:
        return limite.decalage
    temps = reperes.get(limite.repere, {}).get(essai)
    return None if temps is None else temps + limite.decalage
