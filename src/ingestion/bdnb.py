"""Connecteur BDNB (CSTB) — Base de Données Nationale des Bâtiments, sous-ensemble **open**.

Alimente le bloc **sensibilité** : part de **logements passoires (DPE F/G)** par carreau — un parc
énergivore aggrave l'inconfort d'été (surchauffe) autant que l'hiver. Rester sur l'**open** (pas
d'« ayant-droit » / fichiers fonciers, cf. règle 9).

Accès : téléchargement **par département** (zip → GPKG), millésime figé. La table
`batiment_groupe_compile` porte, par bâtiment-groupe, les **comptes de logements par classe DPE**
(`dpe_mix_arrete_nb_classe_bilan_dpe_a…g`, méthode « bilan » DPE-2021) + la géométrie `geom_groupe`.
On agrège au carreau : `part_dpe_fg = Σ(nb_F+nb_G) / Σ(nb_A..G)`. Fichier lourd (~300 Mo zip) →
S3 = base de vérité (règle 11) : lire S3 d'abord, télécharger en dernier recours.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import geopandas as gpd
import pandas as pd

from ingestion import storage

MILLESIME = "2026-02-a"
BASE_URL = "https://open-data.s3.fr-par.scw.cloud"
LAYER = "batiment_groupe_compile"
# Configurable (run parallèle → /tmp) comme OCS GE : le GPKG BDNB fait ~1 Go extrait.
RAW_DIR = Path(os.environ.get("VULNCLIM_BDNB_RAW", "data/raw/bdnb"))
GPKG_NAME = "bdnb.gpkg"

# Comptes de logements par classe DPE (méthode « bilan », arrêté DPE-2021).
NB_DPE = [f"dpe_mix_arrete_nb_classe_bilan_dpe_{c}" for c in "abcdefg"]
NB_DPE_FG = [f"dpe_mix_arrete_nb_classe_bilan_dpe_{c}" for c in "fg"]


def download_url(dep: str, millesime: str = MILLESIME) -> str:
    """URL de l'extraction départementale open GPKG (zip) pour le millésime donné.

    La Corse est en minuscules côté BDNB (`dep2a`/`dep2b`), les autres sont numériques.
    """
    d = f"dep{dep.lower()}"
    return (
        f"{BASE_URL}/bdnb_millesime_{millesime}/millesime_{millesime}_{d}/"
        f"open_data_millesime_{millesime}_{d}_gpkg.zip"
    )


def ensure_raw(dep: str, raw_dir: Path = RAW_DIR) -> Path:
    """Garantit le GPKG BDNB du département en local. Idempotent. Retourne son chemin.

    Ordre (S3 = vérité) : local → S3 (`raw/bdnb/<dep>/`) → téléchargement open officiel puis repush.
    """
    dep_dir = Path(raw_dir) / dep
    dep_dir.mkdir(parents=True, exist_ok=True)
    local = dep_dir / GPKG_NAME
    if local.exists():
        return local
    if storage.pull(f"raw/bdnb/{dep}/{GPKG_NAME}", local):
        return local

    zip_path = dep_dir / "bdnb.zip"
    if not zip_path.exists():
        subprocess.run(
            ["curl", "-sSL", "--max-time", "1800", "-o", str(zip_path), download_url(dep)],
            check=True,
        )
    subprocess.run(["unzip", "-o", str(zip_path), "-d", str(dep_dir)], check=True)
    # Le zip BDNB contient plusieurs gpkg (un petit d'annexe + le gros `gpkg/bdnb.gpkg`, ~1 Go) :
    # on garde le **plus volumineux** (la base bâtiments), sinon on ouvre la mauvaise couche.
    found = max(dep_dir.rglob("*.gpkg"), key=lambda p: p.stat().st_size, default=None)
    if found is None:
        raise FileNotFoundError(f"Aucun .gpkg dans l'extraction BDNB dép {dep}")
    if found != local:
        found.replace(local)
    storage.push(local, f"raw/bdnb/{dep}/{GPKG_NAME}")  # base de vérité S3 (best-effort)
    return local


def read_dpe(dep: str, gpkg_path: Path | None = None) -> gpd.GeoDataFrame:
    """Bâtiments-groupes ayant un logement au DPE connu → `[nb_dpe_total, nb_dpe_fg, geometry]`.

    Géométrie ramenée à un point représentatif (rattachement au carreau par point-dans-polygone).
    Ne conserve que les groupes ayant au moins un logement au DPE connu.
    """
    path = Path(gpkg_path) if gpkg_path is not None else ensure_raw(dep)
    gdf = gpd.read_file(path, layer=LAYER, columns=NB_DPE)
    for c in NB_DPE:
        gdf[c] = pd.to_numeric(gdf[c], errors="coerce").fillna(0)
    total = gdf[NB_DPE].sum(axis=1)
    fg = gdf[NB_DPE_FG].sum(axis=1)
    out = gpd.GeoDataFrame(
        {"nb_dpe_total": total.to_numpy(), "nb_dpe_fg": fg.to_numpy()},
        geometry=gdf.geometry.representative_point(),
        crs=gdf.crs,
    )
    return out[out["nb_dpe_total"] > 0].reset_index(drop=True)


def dpe_fraction(carreaux: gpd.GeoDataFrame, batiments: gpd.GeoDataFrame) -> pd.DataFrame:
    """Part de logements DPE F/G par carreau (fonction pure : jointure spatiale + agrégation).

    Rattache chaque bâtiment-groupe au carreau qui le contient, somme les logements F/G et le total
    au DPE connu, et renvoie `[carreau_id, part_dpe_fg]` (0 si aucun logement au DPE connu).
    """
    joint = gpd.sjoin(
        batiments[["nb_dpe_total", "nb_dpe_fg", "geometry"]],
        carreaux[["carreau_id", "geometry"]],
        how="inner",
        predicate="within",
    )
    agg = joint.groupby("carreau_id")[["nb_dpe_total", "nb_dpe_fg"]].sum()
    part = (agg["nb_dpe_fg"] / agg["nb_dpe_total"].where(agg["nb_dpe_total"] > 0)).fillna(0.0)
    return pd.DataFrame({"carreau_id": agg.index.to_numpy(), "part_dpe_fg": part.to_numpy()})
