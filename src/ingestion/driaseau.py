"""Connecteur DRIAS-Eau / Explore2 (hydro) — via l'API ouverte du Dataverse Recherche Data Gouv.

**Première source climat AUTOMATIQUE du pipeline.** Contrairement à DRIAS atmosphérique (chaleur,
dépôt manuel, règle 8 — pas d'API), l'hydrologie Explore2 est déposée sur
`entrepot.recherche.data.gouv.fr` avec une **API REST ouverte** (Etalab, sans compte) → connecteur
scriptable et idempotent.

**Indicateur** : anomalie relative de la **recharge des nappes** par masse d'eau souterraine (MESO),
jeu DOI `10.57745/F9QE5D`. La recharge est hivernale → l'anomalie **annuelle** masque le déficit
(médiane +10 %). On prend donc la saison **ESTIVALE (JJA)**, vrai signal de manque d'eau : médiane
**-19 %**, **93 % des MESO en baisse**.

**Horizon** : le jeu est indexé par **RCP** (pas par niveau de réchauffement). On retient **RCP8.5
2041-2070 ≈ +2,7 °C France** comme proxy TRACC — choix documenté, à afficher.

**Ensemble 17 membres** déjà résumé dans le fichier : `ANMed17Re` (médiane), `ANQ517Re`/`ANQ9517Re`
(Q5/Q95) → on sert **niveau + robustesse (dispersion)** sans repasser membre par membre.
"""

from __future__ import annotations

import json
import subprocess
import urllib.request
from pathlib import Path

import geopandas as gpd

from ingestion import storage

DATAVERSE = "https://entrepot.recherche.data.gouv.fr/api"
DOI = "doi:10.57745/F9QE5D"  # Recharge potentielle des aquifères par MESO (Explore2)
SEASON, SCENARIO, PERIOD = "JJA", "RCP85", "2041_2070"  # été · RCP8.5 mi-siècle ≈ +2,7 °C France
MILLESIME = "Explore2 2024 (RCP8.5, 2041-2070, été)"
RAW_DIR = Path("data/raw/driaseau")
SHP_PARTS = (".shp", ".dbf", ".shx", ".prj", ".cpg")
# Champs de l'ensemble (17 membres) : médiane + quantiles de l'anomalie relative de recharge.
MED_FIELD, Q05_FIELD, Q95_FIELD = "ANMed17Re", "ANQ517Re", "ANQ9517Re"


def _basename(season: str = SEASON, scenario: str = SCENARIO, period: str = PERIOD) -> str:
    return f"ANO_REL_RECHPOT_MESO_{season}_{scenario}_{period}"


def fetch(
    season: str = SEASON, scenario: str = SCENARIO, period: str = PERIOD, raw_dir: Path = RAW_DIR
) -> Path:
    """Garantit le shapefile recharge en local (S3-first → API Dataverse). Retourne le `.shp`.

    Un shapefile = plusieurs pièces (shp/dbf/shx/prj/cpg) : on les télécharge toutes. Idempotent.
    """
    raw_dir = Path(raw_dir)
    raw_dir.mkdir(parents=True, exist_ok=True)
    base = _basename(season, scenario, period)
    shp = raw_dir / f"{base}.shp"
    if shp.exists():
        return shp
    if all(
        storage.pull(f"raw/driaseau/{base}{ext}", raw_dir / f"{base}{ext}") for ext in SHP_PARTS
    ):
        return shp
    url = f"{DATAVERSE}/datasets/:persistentId/?persistentId={DOI}"
    with urllib.request.urlopen(url, timeout=120) as r:  # noqa: S310 (URL de confiance, Etalab)
        meta = json.load(r)
    ids = {
        f["dataFile"]["filename"]: f["dataFile"]["id"]
        for f in meta["data"]["latestVersion"]["files"]
    }
    for ext in SHP_PARTS:
        name = f"{base}{ext}"
        if name in ids:
            dst = raw_dir / name
            subprocess.run(
                [
                    "curl",
                    "-sSL",
                    "--max-time",
                    "600",
                    "-o",
                    str(dst),
                    f"{DATAVERSE}/access/datafile/{ids[name]}",
                ],
                check=True,
            )
            storage.push(dst, f"raw/driaseau/{name}")
    return shp


def load(season: str = SEASON, scenario: str = SCENARIO, period: str = PERIOD) -> gpd.GeoDataFrame:
    """Masses d'eau souterraines (MESO) + anomalie de recharge estivale (médiane + Q5/Q95).

    EPSG:2154. Colonnes : `code_meso`, `recharge_med` (anomalie médiane, négatif = recul = manque
    d'eau), `recharge_q05`/`recharge_q95` (dispersion inter-membres → robustesse), `geometry`.
    """
    g = gpd.read_file(fetch(season, scenario, period))
    g = g[["CdEuMasseD", MED_FIELD, Q05_FIELD, Q95_FIELD, "geometry"]].rename(
        columns={
            "CdEuMasseD": "code_meso",
            MED_FIELD: "recharge_med",
            Q05_FIELD: "recharge_q05",
            Q95_FIELD: "recharge_q95",
        }
    )
    return g.to_crs(2154)


def main() -> None:
    g = load()
    print(f"DRIAS-Eau recharge ({MILLESIME}) : {len(g)} MESO")
    print(
        f"  anomalie médiane estivale : {g['recharge_med'].median() * 100:.0f}% "
        f"({(g['recharge_med'] < 0).mean() * 100:.0f}% des MESO en baisse)"
    )


if __name__ == "__main__":
    main()
