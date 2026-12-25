"""Configurations (graphes et limites de temps) et groupes de fichiers enregistrés.

Les deux sont indépendants : tout groupe peut être tracé avec toute configuration.
Les configurations d'histogrammes et les formules des grandeurs calculées ont leur propre fichier.

Tout est stocké en JSON dans le dossier de travail, et suit donc les données
si le dossier est copié ou partagé.
"""

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .calculs import VALEURS, Formule
from .donnees import TEMPS
from .reperes import Limite

NOM_FICHIER = "post_csv_configurations.json"
NOM_FICHIER_HISTOGRAMMES = "post_csv_histogrammes.json"
NOM_FICHIER_GROUPES = "post_csv_groupes.json"
NOM_FICHIER_CALCULES = "post_csv_capteurs_calcules.json"

PAR_CAPTEUR = "par_capteur"
PAR_FICHIER = "par_fichier"
SUPERPOSE = "superpose"
PAR_ESSAI, PAR_GROUPE = "fichier", "groupe"  # une barre par…


@dataclass
class Graphe:
    nom: str = ""
    x: str = TEMPS
    y: list[str] = field(default_factory=list)
    disposition: str = PAR_CAPTEUR
    points: bool = False
    droite: list[str] = field(default_factory=list)  # capteurs de y lus sur l'axe de droite

    @property
    def nom_par_defaut(self) -> str:
        nom = ", ".join(self.y)
        return nom if self.x == TEMPS or not nom else f"{nom} / {self.x}"

    @property
    def description(self) -> str:
        droite = f"\naxe de droite : {', '.join(self.droite)}" if self.droite else ""
        return f"{', '.join(self.y)}\nen fonction de {self.x}{droite}"


@dataclass
class Histogramme:
    """Barres d'une valeur clé, pour un ou plusieurs capteurs. S'enregistre comme un graphe."""

    nom: str = ""
    y: list[str] = field(default_factory=list)  # capteurs comparés
    valeur: str = "moyenne"
    barre: str = PAR_ESSAI
    ecart: bool = True  # trait de ± 1 écart-type sur les moyennes
    zero: bool = True  # échelle depuis zéro

    x = TEMPS  # comme un graphe temporel : il suffit d'un capteur de y pour avoir des données

    def __post_init__(self):
        if self.valeur not in VALEURS or self.barre not in (PAR_ESSAI, PAR_GROUPE):
            raise ValueError(f"histogramme « {self.nom} » non reconnu")

    @property
    def libelle(self) -> str:
        """Ce que montrent les barres : « Moyenne par essai »."""
        par = "groupe" if self.barre == PAR_GROUPE else "essai"
        return f"{VALEURS[self.valeur].split(' (')[0]} par {par}"

    @property
    def nom_par_defaut(self) -> str:
        return f"{', '.join(self.y)} - {self.libelle}" if self.y else ""

    @property
    def description(self) -> str:
        return f"{', '.join(self.y)}\n{self.libelle}"


@dataclass
class Configuration:
    graphes: list[Graphe] | list[Histogramme] = field(default_factory=list)
    debut: Limite = field(default_factory=Limite)
    fin: Limite = field(default_factory=Limite)
    origine: str | None = None  # repère pris comme temps 0, « » : aucun, None : non précisé


def _ecrire_json(chemin: Path, contenu: dict) -> None:
    # Écriture puis remplacement : une coupure ne peut pas abîmer le fichier existant.
    temporaire = chemin.with_suffix(".tmp")
    temporaire.write_text(json.dumps(contenu, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporaire, chemin)


def _depuis_json(nom: str, contenu: dict, genre: type) -> Configuration:
    if "graphes" not in contenu:
        # Première version de l'outil : une configuration était un seul graphe.
        return Configuration([Graphe(nom, **{c: v for c, v in contenu.items() if c != "fichiers"})])
    return Configuration(
        graphes=[genre(**g) for g in contenu["graphes"]],
        debut=Limite(**contenu["debut"]),
        fin=Limite(**contenu["fin"]),
        origine=contenu.get("origine"),
    )


class Configurations:
    """Configurations nommées d'un dossier : des graphes, ou des histogrammes."""

    def __init__(self, dossier: Path, genre: type = Graphe):
        self.chemin = Path(dossier) / (NOM_FICHIER if genre is Graphe else NOM_FICHIER_HISTOGRAMMES)
        self._toutes: dict[str, Configuration] = {}
        # Anciennes versions : {configuration: (fichiers, groupe suivi)}. Voir separer_fichiers.
        self._anciens: dict[str, tuple[list[str], str]] = {}
        if self.chemin.exists():
            try:
                contenu = json.loads(self.chemin.read_text(encoding="utf-8"))
                self._toutes = {nom: _depuis_json(nom, c, genre) for nom, c in contenu.items()}
                self._anciens = {
                    nom: ([str(f) for f in c["fichiers"]], c.get("groupe", ""))
                    for nom, c in contenu.items()
                    if c.get("fichiers")
                }
            except (AttributeError, KeyError, TypeError, ValueError) as e:
                raise ValueError(f"{self.chemin.name} est illisible : {e}") from e

    @property
    def noms(self) -> list[str]:
        return sorted(self._toutes, key=str.lower)

    def __getitem__(self, nom: str) -> Configuration:
        return self._toutes[nom]

    def __contains__(self, nom: str) -> bool:
        return nom in self._toutes

    def enregistrer(self, nom: str, configuration: Configuration) -> None:
        self._ecrire({**self._toutes, nom: configuration})

    def supprimer(self, nom: str) -> None:
        self._ecrire({n: c for n, c in self._toutes.items() if n != nom})

    def _ecrire(self, toutes: dict[str, Configuration]) -> None:
        contenu = {nom: asdict(c) for nom, c in toutes.items()}
        for config in contenu.values():
            for graphe in config["graphes"]:
                if not graphe.get("droite", True):
                    del graphe["droite"]  # reste lisible par une version sans second axe
        for nom, (fichiers, groupe) in self._anciens.items():
            if nom in contenu:
                contenu[nom] |= {"fichiers": fichiers, "groupe": groupe}
        _ecrire_json(self.chemin, contenu)
        self._toutes = toutes

    def separer_fichiers(self, groupes: "Groupes") -> list[str]:
        """Transforme les listes de fichiers des anciennes configurations en groupes.

        Renvoie les noms des groupes créés. Rien n'est perdu si une écriture échoue.
        """
        crees = []
        for nom, (fichiers, groupe) in self._anciens.items():
            deja = any(set(groupes[g]) == set(fichiers) for g in groupes.noms)
            if groupe in groupes or deja:
                continue
            libre, n = nom, 2
            while libre in groupes:
                libre, n = f"{nom} ({n})", n + 1
            groupes.enregistrer(libre, fichiers)
            crees.append(libre)
        if self._anciens:
            anciens, self._anciens = self._anciens, {}
            try:
                self._ecrire(self._toutes)
            except OSError:
                self._anciens = anciens
                raise
        return crees


class Groupes:
    """Groupes de fichiers nommés, par exemple tous les essais d'une machine."""

    def __init__(self, dossier: Path):
        self.chemin = Path(dossier) / NOM_FICHIER_GROUPES
        self._tous: dict[str, list[str]] = {}
        if self.chemin.exists():
            try:
                contenu = json.loads(self.chemin.read_text(encoding="utf-8"))
                self._tous = {nom: [str(f) for f in fichiers] for nom, fichiers in contenu.items()}
            except (AttributeError, TypeError, ValueError) as e:
                raise ValueError(f"{self.chemin.name} est illisible : {e}") from e

    @property
    def noms(self) -> list[str]:
        return sorted(self._tous, key=str.lower)

    def __getitem__(self, nom: str) -> list[str]:
        return self._tous[nom]

    def __contains__(self, nom: str) -> bool:
        return nom in self._tous

    def enregistrer(self, nom: str, fichiers: list[str]) -> None:
        self._ecrire({**self._tous, nom: fichiers})

    def supprimer(self, nom: str) -> None:
        self._ecrire({n: f for n, f in self._tous.items() if n != nom})

    def _ecrire(self, tous: dict[str, list[str]]) -> None:
        _ecrire_json(self.chemin, tous)
        self._tous = tous


class CapteursCalcules:
    """Formules des grandeurs calculées : {nom: formule}. Elles s'utilisent comme des capteurs."""

    def __init__(self, dossier: Path):
        self.chemin = Path(dossier) / NOM_FICHIER_CALCULES
        self.formules: dict[str, Formule] = {}
        if self.chemin.exists():
            try:
                contenu = json.loads(self.chemin.read_text(encoding="utf-8"))
                self.formules = {nom: Formule(texte) for nom, texte in contenu.items()}
            except (AttributeError, TypeError, ValueError) as e:
                raise ValueError(f"{self.chemin.name} est illisible : {e}") from e

    def enregistrer(self, nom: str, formule: Formule) -> None:
        self._ecrire({**self.formules, nom: formule})

    def supprimer(self, nom: str) -> None:
        self._ecrire({n: f for n, f in self.formules.items() if n != nom})

    def utilisateurs(self, nom: str) -> set[str]:
        """Grandeurs calculées qui dépendent de celui-ci, directement ou non."""
        trouves: set[str] = set()
        a_voir = [nom]
        while a_voir:
            cible = a_voir.pop()
            for n, f in self.formules.items():
                if cible in f.capteurs and n not in trouves:
                    trouves.add(n)
                    a_voir.append(n)
        return trouves

    def _ecrire(self, formules: dict[str, Formule]) -> None:
        _ecrire_json(self.chemin, {n: f.texte for n, f in formules.items()})
        self.formules = formules
