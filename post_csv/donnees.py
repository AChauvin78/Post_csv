"""Lecture des fichiers CSV d'un dossier de travail (aucune dépendance graphique)."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

# Nom commun donné à la première colonne, quel que soit son titre dans le fichier.
TEMPS = "Temps (s)"


@dataclass(frozen=True)
class Format:
    encodage: str
    separateur: str


def _detecter_format(chemin: Path) -> Format:
    """Déduit l'encodage et le séparateur (virgule, point-virgule ou tabulation)."""
    encodage = "utf-8-sig"
    try:
        with open(chemin, encoding=encodage) as f:
            entete = f.readline()
            while f.read(1 << 20):  # un accent mal encodé peut être loin dans le fichier
                pass
    except UnicodeDecodeError:
        encodage = "cp1252"  # export Excel français classique
        with open(chemin, encoding=encodage, errors="replace") as f:
            entete = f.readline()
    if not entete.strip():
        raise ValueError("fichier vide ou sans ligne de titres")
    return Format(encodage, max(";\t,", key=entete.count))


def _lire(chemin: Path, nb_lignes: int | None = None) -> pd.DataFrame:
    fmt = _detecter_format(chemin)
    table = pd.read_csv(
        chemin,
        sep=fmt.separateur,
        encoding=fmt.encodage,
        encoding_errors="replace",
        index_col=False,
        skipinitialspace=True,
        nrows=nb_lignes,
        low_memory=False,
    )
    table.columns = [TEMPS, *(str(c).strip() for c in table.columns[1:])]
    # Un séparateur en fin de ligne crée une colonne sans titre : on l'ignore.
    return table.loc[:, [not c.startswith("Unnamed:") for c in table.columns]]


def _en_nombres(colonne: pd.Series) -> np.ndarray:
    """Convertit en flottants, en acceptant la virgule décimale. Texte illisible -> NaN."""
    if not pd.api.types.is_numeric_dtype(colonne):
        colonne = colonne.astype(str).str.strip().str.replace(",", ".", regex=False)
        colonne = pd.to_numeric(colonne, errors="coerce")
    return colonne.to_numpy(dtype=float, na_value=np.nan)


def charger_csv(chemin: Path) -> dict[str, np.ndarray]:
    """Renvoie {nom de colonne: valeurs}. Les lignes sans temps valide sont retirées."""
    table = _lire(chemin)
    colonnes = {nom: _en_nombres(table[nom]) for nom in table.columns}
    valides = np.isfinite(colonnes[TEMPS])
    return {nom: valeurs[valides] for nom, valeurs in colonnes.items()}


class DossierCsv:
    """Les CSV d'un dossier, chargés à la demande et gardés en mémoire."""

    def __init__(self, dossier: Path):
        self.dossier = Path(dossier)
        self.capteurs_par_fichier: dict[str, list[str]] = {}
        self.erreurs: dict[str, str] = {}
        self._signatures: dict[str, tuple] = {}
        self._cache: dict[str, tuple[tuple, dict[str, np.ndarray]]] = {}
        self.actualiser()

    def _lister(self) -> dict[str, tuple]:
        """{nom du fichier: (date de modification, taille)}"""
        fichiers = {}
        for p in sorted(self.dossier.iterdir(), key=lambda p: p.name.lower()):
            if p.suffix.lower() == ".csv" and p.is_file():
                infos = p.stat()
                fichiers[p.name] = (infos.st_mtime_ns, infos.st_size)
        return fichiers

    def a_change(self) -> bool:
        """Vrai si un CSV a été ajouté, supprimé ou modifié depuis la dernière lecture."""
        return self._lister() != self._signatures

    def actualiser(self) -> None:
        """Relit la liste des fichiers et les titres des fichiers nouveaux ou modifiés."""
        nouvelles = self._lister()
        capteurs, erreurs = {}, {}
        for nom, signature in nouvelles.items():
            connu = self._signatures.get(nom) == signature and nom not in self.erreurs
            if connu:
                capteurs[nom] = self.capteurs_par_fichier[nom]
                continue
            try:
                capteurs[nom] = list(_lire(self.dossier / nom, nb_lignes=0).columns[1:])
            except (OSError, ValueError) as e:
                # Fichier verrouillé ou en cours d'écriture : on garde les anciens titres.
                capteurs[nom] = self.capteurs_par_fichier.get(nom, [])
                erreurs[nom] = str(e)
        self._signatures, self.capteurs_par_fichier, self.erreurs = nouvelles, capteurs, erreurs
        self._cache = {n: v for n, v in self._cache.items() if n in nouvelles}

    @property
    def fichiers(self) -> list[str]:
        return list(self.capteurs_par_fichier)

    @property
    def capteurs(self) -> list[str]:
        """Tous les capteurs du dossier, sans doublon, dans l'ordre des colonnes."""
        return list(dict.fromkeys(c for cs in self.capteurs_par_fichier.values() for c in cs))

    def charger(self, nom: str) -> dict[str, np.ndarray]:
        """Données d'un fichier. Si la relecture échoue, garde la version précédente."""
        signature = self._signatures[nom]
        en_cache = self._cache.get(nom)
        if en_cache and en_cache[0] == signature:
            return en_cache[1]
        try:
            donnees = charger_csv(self.dossier / nom)
        except (OSError, ValueError) as e:
            self.erreurs[nom] = str(e)
            return en_cache[1] if en_cache else {}
        self.erreurs.pop(nom, None)
        self._cache[nom] = (signature, donnees)
        return donnees
