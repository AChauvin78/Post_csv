"""Génère des essais fictifs d'une pompe centrifuge dans donnees_exemple/.

Usage : python outils/generer_exemples.py
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
from post_csv.configurations import PAR_CAPTEUR, SUPERPOSE, Configuration, Configurations  # noqa: E402

SORTIE = RACINE / "donnees_exemple"


def essai(graine: int, regime_max: float, usure: float, duree: float, frequence: float):
    """Montée en régime, puis fermeture progressive de la vanne à régime constant."""
    alea = np.random.default_rng(graine)
    t = np.arange(0, duree, 1 / frequence)

    def bruit(ecart):
        return alea.normal(0, ecart, t.size)

    regime = regime_max * (1 - np.exp(-t / 3)) + 8 * np.sin(2 * np.pi * t / 7)
    r = regime / 3000
    vanne = np.interp(t, [0, 0.25 * duree, 0.9 * duree, duree], [100, 100, 10, 10])
    debit = 50 * r * vanne / 100 * (1 - 0.3 * usure)
    delta_p = (6 * (1 - 0.4 * usure) * r**2 - 0.0011 * (1 + usure) * debit**2).clip(0)
    p_entree = 1.5 - 0.0001 * debit**2
    puissance = debit * delta_p / 36 / 0.65 + 0.8 * r**3 * (1 + usure)
    temperature = 20 + np.cumsum(puissance) / frequence * 0.02 * (1 + usure)
    vibrations = 0.8 * r + 2.5 * usure * r**2 + 1.2 * np.exp(-(((regime - 1800) / 150) ** 2))
    return pd.DataFrame(
        {
            "Temps": t.round(4),
            "Régime (tr/min)": (regime + bruit(4)).round(1),
            "Ouverture vanne (%)": vanne.round(2),
            "Débit (m3/h)": (debit + bruit(0.25)).round(3),
            "Pression entrée (bar)": (p_entree + bruit(0.008)).round(4),
            "Pression sortie (bar)": (p_entree + delta_p + bruit(0.02)).round(4),
            "Puissance (kW)": (puissance + bruit(0.04)).round(3),
            "Température palier (°C)": (temperature + bruit(0.05)).round(2),
            "Vibrations (mm/s)": (vibrations + np.abs(bruit(0.12))).round(3),
        }
    )


def main() -> None:
    SORTIE.mkdir(exist_ok=True)
    essais = {
        "pompe_neuve_2000rpm": essai(1, 2000, 0.0, 60, 20),
        "pompe_neuve_2500rpm": essai(2, 2500, 0.0, 60, 20),
        "pompe_neuve_3000rpm": essai(3, 3000, 0.0, 60, 20),
        "pompe_usee_2000rpm": essai(4, 2000, 0.5, 60, 20),
        "pompe_usee_2500rpm": essai(5, 2500, 0.5, 45, 10),  # durée et cadence différentes
        "pompe_usee_3000rpm": essai(6, 3000, 0.5, 60, 20),
    }
    # Capteur absent d'un des essais, et coupure de mesure dans un autre.
    del essais["pompe_usee_2000rpm"]["Vibrations (mm/s)"]
    essais["pompe_usee_3000rpm"].loc[500:620, "Température palier (°C)"] = np.nan

    for nom, table in essais.items():
        table.to_csv(SORTIE / f"{nom}.csv", index=False, encoding="utf-8")
    # Même essai au format Excel français : point-virgule, virgule décimale, encodage Windows.
    essais["pompe_neuve_3000rpm"].to_csv(
        SORTIE / "pompe_neuve_3000rpm_format_excel_fr.csv",
        index=False, sep=";", decimal=",", encoding="cp1252",
    )  # fmt: skip

    configs = Configurations(SORTIE)
    neuves = [f"pompe_neuve_{n}rpm.csv" for n in (2000, 2500, 3000)]
    configs.enregistrer(
        "Pompe neuve, temporel",
        Configuration(neuves, y=["Débit (m3/h)", "Pression sortie (bar)"], disposition=PAR_CAPTEUR),
    )
    configs.enregistrer(
        "Neuve contre usée, courbe caractéristique",
        Configuration(
            ["pompe_neuve_3000rpm.csv", "pompe_usee_3000rpm.csv"],
            x="Débit (m3/h)", y=["Pression sortie (bar)"], disposition=SUPERPOSE, points=True,
        ),
    )  # fmt: skip


if __name__ == "__main__":
    main()
