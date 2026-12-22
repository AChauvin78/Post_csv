"""Détection de l'encodage et du séparateur d'un CSV."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Format:
    encodage: str
    separateur: str


def detecter_format(chemin: Path) -> Format:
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
