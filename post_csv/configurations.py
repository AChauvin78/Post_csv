"""Configurations enregistrées : un groupe de fichiers et les réglages du tracé.

Elles sont stockées en JSON dans le dossier de travail, et suivent donc les données
si le dossier est copié ou partagé.
"""

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .donnees import TEMPS

NOM_FICHIER = "post_csv_configurations.json"

PAR_CAPTEUR = "par_capteur"
PAR_FICHIER = "par_fichier"
SUPERPOSE = "superpose"


@dataclass
class Configuration:
    fichiers: list[str] = field(default_factory=list)
    x: str = TEMPS
    y: list[str] = field(default_factory=list)
    disposition: str = PAR_CAPTEUR
    points: bool = False


class Configurations:
    def __init__(self, dossier: Path):
        self.chemin = Path(dossier) / NOM_FICHIER
        self._toutes: dict[str, Configuration] = {}
        if self.chemin.exists():
            try:
                contenu = json.loads(self.chemin.read_text(encoding="utf-8"))
                self._toutes = {nom: Configuration(**c) for nom, c in contenu.items()}
            except (AttributeError, TypeError, ValueError) as e:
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
