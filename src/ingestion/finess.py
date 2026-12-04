"""Connecteur FINESS (ANS / data.gouv, extraction etalab) — établissements sanitaires & sociaux.

Alimente le bloc **exposition** : densité d'**établissements hébergeant des populations fragiles**
(EHPAD, USLD, résidences autonomie, hôpitaux) par carreau. La surmortalité canicule se concentre
en institution — un carreau qui héberge un EHPAD porte une exposition « captive » qu'aucune donnée
Filosofi de population résidente ne voit.

Régime : **scriptable direct** (cf. `.claude/rules/ingestion.md`). Un seul CSV national, figé sur
S3 (règle 11) : lire local → S3 → data.gouv en dernier recours, puis repousser le brut sur S3.

Fichier « à plat » à 2 types d'enregistrement (col. 0) : `structureet` (identité + catégorie + dept)
et `geolocalisation` (coordonnées + CRS), joints par `nofinesset`. Coordonnées métropole/Corse en
EPSG:2154 (Lambert-93) — le CRS est porté ligne par ligne ; les DROM (autres CRS) sont hors scope.
"""

from __future__ import annotations

import subprocess
from functools import lru_cache
from pathlib import Path

import geopandas as gpd
import pandas as pd

from ingestion import storage

# Résource stable data.gouv (indépendante du nom de fichier daté). Millésime = date en 1re ligne.
RESOURCE_ID = "98f3161f-79ff-4f16-8f6a-6d571a80fea2"
DOWNLOAD_URL = f"https://www.data.gouv.fr/api/1/datasets/r/{RESOURCE_ID}"
MILLESIME = "2026-05"  # date de la 1re ligne du dépôt consommé (à journaliser, MàJ ~bimestrielle)
RAW_DIR = Path("data/raw/finess")
CSV_NAME = "finess_etalab.csv"

# Catégories d'établissements hébergeant des personnes vulnérables à la chaleur (codes categetab).
# Noyau médico-social « personnes âgées » — 1er facteur de surmortalité canicule en institution.
CATEG_AGEES = {"500", "362", "202"}  # EHPAD, USLD, Résidences autonomie
# Établissements de santé (patients fragiles hospitalisés). Inclusion = choix explicite.
CATEG_SANTE = {"101", "355", "106", "292"}  # CHR/CHU, CH, ex-hôpital local, CHS psychiatrie
CATEG_FRAGILE = CATEG_AGEES | CATEG_SANTE

# Positions (0-indexées) des champs utiles dans chaque type d'enregistrement.
_ST_NOFINESS, _ST_COMMUNE, _ST_DEP, _ST_CATEG, _ST_LIBCATEG = 1, 12, 13, 18, 19
_GEO_NOFINESS, _GEO_X, _GEO_Y, _GEO_SRC = 1, 2, 3, 4
_NCOLS = 40  # sur-provisionne (structureet = 32 champs) : évite un tokenizing error si champ ';'


def fetch(raw_dir: Path = RAW_DIR) -> Path:
    """Garantit le CSV FINESS national en local. Idempotent. Retourne son chemin.

    Ordre (S3 = base de vérité, règle 11) : local présent → S3 (`raw/finess/`) →
    téléchargement data.gouv, puis repush S3 (best-effort).
    """
    raw_dir = Path(raw_dir)
    raw_dir.mkdir(parents=True, exist_ok=True)
    local = raw_dir / CSV_NAME
    if local.exists():
        return local
    if storage.pull(f"raw/finess/{CSV_NAME}", local):
        return local
    subprocess.run(
        ["curl", "-sSL", "--max-time", "600", "-o", str(local), DOWNLOAD_URL],
        check=True,
    )
    storage.push(local, f"raw/finess/{CSV_NAME}")  # base de vérité S3 (best-effort)
    return local


def _read_raw(path: Path) -> pd.DataFrame:
    """Lit le CSV à plat en table brute de chaînes (colonnes positionnelles `c0..c39`)."""
    return pd.read_csv(
        path,
        sep=";",
        header=None,
        dtype=str,
        na_filter=False,  # garde les champs vides en "" (rapide, pas de NaN parasite)
        names=[f"c{i}" for i in range(_NCOLS)],
        engine="c",
    )


@lru_cache(maxsize=1)
def read_national(path: str | None = None) -> gpd.GeoDataFrame:
    """Parse le fichier national → établissements **fragiles géolocalisés** (points EPSG:2154).

    Jointure `structureet` × `geolocalisation` sur `nofinesset`. Ne conserve que les catégories
    fragiles (`CATEG_FRAGILE`), les coordonnées en EPSG:2154 (métropole+Corse ; DROM écartés) et
    valides. Colonnes : `[nofinesset, dep, insee_com, categetab, geometry]`. Caché (1 seul parse).
    """
    csv_path = Path(path) if path is not None else fetch()
    raw = _read_raw(csv_path)

    st = raw[raw["c0"] == "structureet"]
    st = pd.DataFrame(
        {
            "nofinesset": st[f"c{_ST_NOFINESS}"].to_numpy(),
            "dep": st[f"c{_ST_DEP}"].to_numpy(),
            "insee_com": (st[f"c{_ST_DEP}"] + st[f"c{_ST_COMMUNE}"].str.zfill(3)).to_numpy(),
            "categetab": st[f"c{_ST_CATEG}"].to_numpy(),
        }
    )
    st = st[st["categetab"].isin(CATEG_FRAGILE)]

    geo = raw[raw["c0"] == "geolocalisation"]
    geo = geo[geo[f"c{_GEO_SRC}"].str.contains("EPSG:2154")]  # métropole+Corse seulement
    geo = pd.DataFrame(
        {
            "nofinesset": geo[f"c{_GEO_NOFINESS}"].to_numpy(),
            "x": pd.to_numeric(geo[f"c{_GEO_X}"], errors="coerce").to_numpy(),
            "y": pd.to_numeric(geo[f"c{_GEO_Y}"], errors="coerce").to_numpy(),
        }
    ).dropna(subset=["x", "y"])
    geo = geo[(geo["x"] != 0) & (geo["y"] != 0)]  # écarte les coords nulles (géocodage échoué)

    merged = st.merge(geo, on="nofinesset", how="inner")  # inner : exige une géoloc valide
    return gpd.GeoDataFrame(
        merged[["nofinesset", "dep", "insee_com", "categetab"]],
        geometry=gpd.points_from_xy(merged["x"], merged["y"]),
        crs="EPSG:2154",
    ).reset_index(drop=True)


def load(dep: str, path: str | None = None) -> gpd.GeoDataFrame:
    """Établissements fragiles géolocalisés d'un département (points EPSG:2154).

    Filtre sur le champ `departement` natif de FINESS (le **pivot**, Corse `2A`/`2B`) — plus fiable
    et moins coûteux qu'un filtre spatial par bbox : chaque établissement porte son code dép. La
    jointure point-dans-carreau en aval confine de toute façon aux carreaux du département.
    """
    gdf = read_national(path)
    return gdf[gdf["dep"] == dep].reset_index(drop=True)


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dep", default=None, help="filtre département (défaut : national)")
    args = parser.parse_args()
    gdf = read_national() if args.dep is None else load(args.dep)
    print(f"FINESS fragiles ({MILLESIME}) : {len(gdf)} établissements")
    print(gdf["categetab"].value_counts().to_dict())


if __name__ == "__main__":
    main()
