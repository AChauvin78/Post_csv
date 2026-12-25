"""Lecture des fichiers CSV d'un dossier de travail (aucune dépendance graphique)."""

from pathlib import Path

import numpy as np
import pandas as pd

from .calculs import Formule
from .donnees_format import detecter_format
from .reperes import est_un_repere, lire_repere

# Nom commun donné à la première colonne, quel que soit son titre dans le fichier.
TEMPS = "Temps (s)"


def _lire(chemin: Path, nb_lignes: int | None = None) -> pd.DataFrame:
    fmt = detecter_format(chemin)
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
        self.capteurs_par_fichier: dict[str, list[str]] = {}  # mesurés, puis calculés
        self._titres: dict[str, list[str]] = {}  # capteurs mesurés seulement
        self.calcules: dict[str, Formule] = {}
        self.erreurs: dict[str, str] = {}
        self.reperes: dict[str, dict[str, float]] = {}  # {"H0": {fichier: temps}}
        self.erreurs_reperes: dict[str, str] = {}
        self._signatures: dict[str, tuple] = {}
        self._cache: dict[str, tuple[tuple, dict[str, np.ndarray]]] = {}
        self._completes: dict[str, dict[str, np.ndarray]] = {}  # avec les grandeurs calculées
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
            if est_un_repere(nom):
                continue
            connu = self._signatures.get(nom) == signature and nom not in self.erreurs
            if connu:
                capteurs[nom] = self._titres[nom]
                continue
            try:
                capteurs[nom] = list(_lire(self.dossier / nom, nb_lignes=0).columns[1:])
            except (OSError, ValueError) as e:
                # Fichier verrouillé ou en cours d'écriture : on garde les anciens titres.
                capteurs[nom] = self._titres.get(nom, [])
                erreurs[nom] = str(e)
        self._signatures, self._titres, self.erreurs = nouvelles, capteurs, erreurs
        self.definir_calcules(self.calcules)
        self._cache = {n: v for n, v in self._cache.items() if n in nouvelles}
        self._lire_reperes([nom for nom in nouvelles if est_un_repere(nom)])

    def definir_calcules(self, formules: dict[str, Formule]) -> None:
        """Ajoute ces grandeurs aux fichiers qui ont tout ce qu'il faut pour les calculer."""
        self.calcules, self._completes = dict(formules), {}
        self.capteurs_par_fichier = {
            f: [*titres, *(c for c in self._ordre(titres) if c not in titres)]
            for f, titres in self._titres.items()
        }

    def _ordre(self, titres: list[str]) -> list[str]:
        """Capteurs calculables avec ces colonnes, chacun après ceux dont il a besoin.

        Une vraie mesure du même nom est prioritaire. Une boucle entre formules est ignorée.
        """
        connus, ordre, restants = {TEMPS, *titres}, [], dict(self.calcules)
        while prets := [n for n, f in restants.items() if connus.issuperset(f.capteurs)]:
            for nom in prets:
                del restants[nom]
            ordre += prets
            connus.update(prets)
        return ordre

    def _lire_reperes(self, noms: list[str]) -> None:
        self.reperes, self.erreurs_reperes = {}, {}
        for nom in sorted(noms, key=lambda n: int(n[1:-4])):
            try:
                self.reperes[nom[:-4].upper()] = lire_repere(self.dossier / nom, self.fichiers)
            except (OSError, ValueError) as e:
                self.erreurs_reperes[nom] = str(e)

    @property
    def fichiers(self) -> list[str]:
        return list(self.capteurs_par_fichier)

    @property
    def capteurs(self) -> list[str]:
        """Tous les capteurs du dossier, dans l'ordre des colonnes, les grandeurs calculées à la fin."""
        mesures = dict.fromkeys(c for titres in self._titres.values() for c in titres)
        tous = {c for cs in self.capteurs_par_fichier.values() for c in cs}
        return [*mesures, *(c for c in self.calcules if c in tous and c not in mesures)]

    def charger(self, nom: str) -> dict[str, np.ndarray]:
        """Données d'un fichier, grandeurs calculées comprises."""
        mesures = self._charger_mesures(nom)
        if not self.calcules or not mesures:
            return mesures
        completes = self._completes.get(nom)
        if completes is None or completes[TEMPS] is not mesures[TEMPS]:  # fichier relu
            completes = dict(mesures)
            for capteur in self._ordre(list(mesures)):
                if capteur not in completes:
                    completes[capteur] = self.calcules[capteur].calculer(completes)
            self._completes[nom] = completes
        return completes

    def _charger_mesures(self, nom: str) -> dict[str, np.ndarray]:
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
