"""Configurations enregistrées : une liste de graphes, des fichiers et des limites de temps.

Elles sont stockées en JSON dans le dossier de travail, et suivent donc les données
si le dossier est copié ou partagé.
"""

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .donnees import TEMPS
from .reperes import Limite

NOM_FICHIER = "post_csv_configurations.json"

PAR_CAPTEUR = "par_capteur"
PAR_FICHIER = "par_fichier"
SUPERPOSE = "superpose"


@dataclass
class Graphe:
    nom: str = ""
    x: str = TEMPS
    y: list[str] = field(default_factory=list)
    disposition: str = PAR_CAPTEUR
    points: bool = False


@dataclass
class Configuration:
    graphes: list[Graphe] = field(default_factory=list)
    fichiers: list[str] = field(default_factory=list)
    debut: Limite = field(default_factory=Limite)
    fin: Limite = field(default_factory=Limite)


def _depuis_json(nom: str, contenu: dict) -> Configuration:
    if "graphes" not in contenu:
        # Première version de l'outil : une configuration était un seul graphe.
        fichiers = contenu.pop("fichiers")
        return Configuration([Graphe(nom, **contenu)], fichiers)
    return Configuration(
        graphes=[Graphe(**g) for g in contenu["graphes"]],
        fichiers=contenu["fichiers"],
        debut=Limite(**contenu["debut"]),
        fin=Limite(**contenu["fin"]),
    )


class Configurations:
    def __init__(self, dossier: Path):
        self.chemin = Path(dossier) / NOM_FICHIER
        self._toutes: dict[str, Configuration] = {}
        if self.chemin.exists():
            try:
                contenu = json.loads(self.chemin.read_text(encoding="utf-8"))
                self._toutes = {nom: _depuis_json(nom, c) for nom, c in contenu.items()}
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
        # Écriture puis remplacement : une coupure ne peut pas abîmer le fichier existant.
        temporaire = self.chemin.with_suffix(".tmp")
        contenu = {nom: asdict(c) for nom, c in toutes.items()}
        temporaire.write_text(
            json.dumps(contenu, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        os.replace(temporaire, self.chemin)
        self._toutes = toutes
