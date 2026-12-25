"""Crée un gros jeu d'essais fictifs : 2 machines, 2 campagnes, 40 fichiers, 50 capteurs.

Le dossier créé (environ 70 Mo) n'est pas envoyé sur GitHub.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

from post_csv.configurations import (  # noqa: E402
    SUPERPOSE,
    Configuration,
    Configurations,
    Graphe,
    Groupes,
)
from post_csv.donnees import TEMPS  # noqa: E402
from post_csv.reperes import Limite  # noqa: E402

SORTIE = RACINE / "donnees_exemple_40_essais"
NB_LIGNES = 5000
PAS = 0.02  # secondes
VITESSE = "Vitesse de rotation (tr/min)"


def essai(rng, machine: int, regime: float, h0: float, h1: float, h2: float) -> pd.DataFrame:
    """Démarrage à H0, fermeture d'une vanne de H1 à H2. La machine 2 est usée."""
    t = np.arange(NB_LIGNES) * PAS
    usure = 0.0 if machine == 1 else 1.0
    montee = np.where(t > h0, 1 - np.exp(-np.clip(t - h0, 0, None) / 4), 0)
    vanne = 100 - 85 * np.clip((t - h1) / (h2 - h1), 0, 1)
    n = regime * montee
    r = n / 3000
    debit = 50 * r * (vanne / 100) ** 0.7 * (1 - 0.12 * usure)
    pression = 1.5 + (6.5 - 0.7 * usure) * r**2 - 0.0012 * debit**2
    puissance = 0.5 * r + (debit * (pression - 1.5)) / 36 / (0.72 - 0.08 * usure) + 2 * r**3
    # Échauffement : suit la puissance avec un retard.
    chaleur = np.cumsum(puissance) * PAS / 60

    def bruit(amplitude):
        return rng.normal(0, amplitude, NB_LIGNES)

    c = {
        TEMPS: t,
        VITESSE: n + bruit(4),
        "Ouverture vanne (%)": vanne + bruit(0.1),
        "Débit (m3/h)": debit + bruit(0.25),
        "Pression entrée (bar)": 1.5 - 0.004 * debit + bruit(0.004),
        "Pression sortie (bar)": pression + bruit(0.02),
        "Puissance (kW)": puissance + bruit(0.05),
        "Couple (N.m)": 9550 * puissance / np.maximum(n, 100) + bruit(0.15),
        "Intensité moteur (A)": 1.9 * puissance + 3 * montee + bruit(0.1),
        "Tension moteur (V)": 400 - 0.4 * puissance + bruit(0.4),
    }
    for i in range(1, 9):
        c[f"Température palier {i} (°C)"] = 20 + (1.2 + 0.15 * i + usure) * chaleur + bruit(0.08)
    for i in range(1, 7):
        c[f"Température bobinage {i} (°C)"] = 22 + (2.5 + 0.1 * i) * chaleur + bruit(0.15)
    for i in range(1, 7):
        for axe, gain in (("X", 1.0), ("Y", 0.8)):
            resonance = np.exp(-(((n - 1700 - 60 * i) / 120) ** 2))
            niveau = (0.4 + 1.6 * r**2 + 1.5 * resonance) * gain * (1 + 0.6 * usure)
            c[f"Vibration palier {i} {axe} (mm/s)"] = np.abs(niveau + bruit(0.08))
    for i in range(1, 9):
        c[f"Pression étage {i} (bar)"] = 1.5 + (pression - 1.5) * i / 8 + bruit(0.02)
    for i in range(1, 7):
        c[f"Jauge {i} (µm/m)"] = 35 * i * r**2 * (1 + 0.1 * usure) + bruit(1.5)
    c["Niveau réservoir (%)"] = 80 - np.cumsum(debit) * PAS / 60 + bruit(0.1)
    return pd.DataFrame(c)


def main() -> None:
    if SORTIE.exists():
        sys.exit(f"{SORTIE} existe déjà : rien n'a été changé. Le renommer pour en créer un autre.")
    SORTIE.mkdir()
    rng = np.random.default_rng(7)
    reperes, groupes = [], {}
    for machine in (1, 2):
        for campagne in ("A", "B"):
            for k in range(10):
                nom = f"machine{machine}_campagne{campagne}_essai{k + 1:02d}.csv"
                h0 = round(rng.uniform(3, 15), 2)
                h1 = round(h0 + rng.uniform(20, 26), 2)
                h2 = round(h1 + rng.uniform(28, 34), 2)
                regime = 1500 + 150 * k + (50 if campagne == "B" else 0)
                table = essai(rng, machine, regime, h0, h1, h2)
                # Quelques capteurs absents, comme sur de vrais essais.
                if campagne == "A" and k < 3:
                    table = table.drop(columns=[f"Jauge {i} (µm/m)" for i in range(1, 7)])
                if machine == 2 and k == 5:
                    table = table.drop(columns=[VITESSE])
                table.round(3).to_csv(SORTIE / nom, index=False, encoding="utf-8")
                reperes.append((nom, h0, h1, h2))
                for groupe in (f"Machine {machine}", f"Machine {machine}, campagne {campagne}"):
                    groupes.setdefault(groupe, []).append(nom)

    for i, h in enumerate(("H0", "H1", "H2"), start=1):
        lignes = [(r[0], r[i]) for r in reperes]
        pd.DataFrame(lignes, columns=["Fichier", "Temps (s)"]).to_csv(
            SORTIE / f"{h}.csv", index=False, encoding="utf-8"
        )
    enregistres = Groupes(SORTIE)
    for nom, fichiers in groupes.items():
        enregistres.enregistrer(nom, fichiers)

    suivis = ["Débit (m3/h)", "Pression sortie (bar)", "Puissance (kW)", "Couple (N.m)",
              "Température palier 1 (°C)", "Vibration palier 1 X (mm/s)"]  # fmt: skip
    configs = Configurations(SORTIE)
    configs.enregistrer(
        "Principaux selon le temps, recalés sur H0",
        Configuration([Graphe(c, y=[c]) for c in [VITESSE, *suivis]], origine="H0"),
    )
    configs.enregistrer(
        "Principaux selon la vitesse",
        Configuration([Graphe(f"{c} / vitesse", x=VITESSE, y=[c], points=True) for c in suivis]),
    )
    configs.enregistrer(
        "Fermeture de vanne (H1 à H2)",
        Configuration(
            [
                Graphe("Caractéristique", "Débit (m3/h)", ["Pression sortie (bar)"], SUPERPOSE, True),
                Graphe("Débit et pression", y=["Débit (m3/h)", "Pression sortie (bar)"]),
            ],
            debut=Limite("H1"),
            fin=Limite("H2"),
            origine="H1",
        ),
    )
    print(f"{len(reperes)} essais créés dans {SORTIE}")


if __name__ == "__main__":
    main()
