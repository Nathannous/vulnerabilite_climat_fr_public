"""Connecteur Admin Express (IGN) — polygones départementaux via la Géoplateforme WFS.

Régime : **scriptable direct** (cf. `.claude/rules/ingestion.md`). Sert de référentiel de
découpage : on récupère les polygones départements pour (a) borner la lecture Filosofi par
emprise (bbox) et (b) rattacher un carreau à son département en repli d'une jointure spatiale.

On interroge le flux WFS de `data.geopf.fr` (léger, filtrable, ~96 polygones) plutôt que de
télécharger l'archive nationale Admin Express (7z lourd). CRS demandé : EPSG:2154 (Lambert-93),
identique au carroyé Filosofi → aucune reprojection en aval.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.geometry import shape

WFS_URL = "https://data.geopf.fr/wfs/ows"
LAYER = "ADMINEXPRESS-COG.LATEST:departement"
LAYER_COMMUNE = "ADMINEXPRESS-COG.LATEST:commune"
LAYER_IRIS = "STATISTICALUNITS.IRISGE:iris_ge"  # contours IRIS INSEE grande échelle (~49 k)
CRS_NATIF = 2154
INTERIM_DIR = Path("data/interim/admin_express")
PARQUET_PATH = INTERIM_DIR / "departements.parquet"
COMMUNES_PATH = INTERIM_DIR / "communes.parquet"
IRIS_PATH = INTERIM_DIR / "iris.parquet"


def _wfs_url(dep: str | None) -> str:
    """Construit l'URL WFS GetFeature (GeoJSON, EPSG:2154), filtrée sur un dép si fourni."""
    params = [
        "SERVICE=WFS",
        "VERSION=2.0.0",
        "REQUEST=GetFeature",
        f"typeNames={LAYER}",
        "outputFormat=application/json",
        f"srsName=EPSG:{CRS_NATIF}",
    ]
    if dep and dep != "all":
        params.append(f"CQL_FILTER=code_insee='{dep}'")
    return f"{WFS_URL}?{'&'.join(params)}"


def fetch_departements(dep: str | None = None) -> dict:
    """Récupère le GeoJSON des départements (réseau isolé ici pour rester testable)."""
    url = _wfs_url(dep)
    out = subprocess.run(
        ["curl", "-sS", "--max-time", "120", url],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(out.stdout)


def _to_gdf(geojson: dict) -> gpd.GeoDataFrame:
    """Transforme le GeoJSON WFS en GeoDataFrame normalisé (fonction pure, testable)."""
    rows = []
    for feat in geojson.get("features", []):
        props = feat["properties"]
        rows.append(
            {
                "dep": props["code_insee"],
                "nom": props.get("nom_officiel"),
                "geometry": shape(feat["geometry"]),
            }
        )
    if not rows:
        raise ValueError("WFS Admin Express : aucun département retourné")
    return gpd.GeoDataFrame(rows, geometry="geometry", crs=f"EPSG:{CRS_NATIF}")


def build(dep: str = "all", parquet_path: Path = PARQUET_PATH) -> Path:
    """Ingère les polygones départementaux → Parquet interim. Idempotent (réécrit).

    `dep` restreint la requête à un département (économie réseau) ; `all` récupère les 96.
    """
    gdf = _to_gdf(fetch_departements(dep))
    parquet_path.parent.mkdir(parents=True, exist_ok=True)
    gdf.to_parquet(parquet_path)
    return parquet_path


def load_departement(dep: str, parquet_path: Path = PARQUET_PATH) -> gpd.GeoDataFrame:
    """Charge le polygone d'un département depuis l'interim (le construit si absent)."""
    if not Path(parquet_path).exists():
        build(dep, parquet_path)
    gdf = gpd.read_parquet(parquet_path)
    sub = gdf[gdf["dep"] == dep]
    if sub.empty:
        # L'interim ne couvre pas ce dép (construit pour un autre) → requête ciblée.
        sub = _to_gdf(fetch_departements(dep))
    return sub.reset_index(drop=True)


def _communes_wfs_url(bbox: tuple[float, float, float, float]) -> str:
    """URL WFS GetFeature des communes intersectant une emprise (GeoJSON, EPSG:2154)."""
    minx, miny, maxx, maxy = bbox
    params = [
        "SERVICE=WFS",
        "VERSION=2.0.0",
        "REQUEST=GetFeature",
        f"typeNames={LAYER_COMMUNE}",
        "outputFormat=application/json",
        f"srsName=EPSG:{CRS_NATIF}",
        f"BBOX={minx},{miny},{maxx},{maxy},EPSG:{CRS_NATIF}",
    ]
    return f"{WFS_URL}?{'&'.join(params)}"


def _communes_to_gdf(geojson: dict, dep: str) -> gpd.GeoDataFrame:
    """GeoJSON WFS communes → GeoDataFrame `[insee_com, nom, dep, geometry]`, filtré sur le dép.

    Filtre par **préfixe du code INSEE commune** (`insee[:2]` = dép, Corse `2A`/`2B`) : robuste sans
    dépendre du nom d'attribut départemental côté WFS. L'emprise (BBOX) déborde sur les voisins.
    """
    rows = []
    for feat in geojson.get("features", []):
        props = feat["properties"]
        insee = props.get("code_insee") or props.get("insee_com")
        if not insee or insee[:2] != dep:
            continue
        rows.append(
            {
                "insee_com": insee,
                "nom": props.get("nom_officiel") or props.get("nom"),
                "dep": dep,
                "geometry": shape(feat["geometry"]),
            }
        )
    return gpd.GeoDataFrame(rows, geometry="geometry", crs=f"EPSG:{CRS_NATIF}")


def fetch_communes(dep: str) -> gpd.GeoDataFrame:
    """Communes d'un département (emprise du polygone départemental + filtre préfixe INSEE)."""
    bbox = tuple(load_departement(dep).total_bounds)
    out = subprocess.run(
        ["curl", "-sS", "--max-time", "180", _communes_wfs_url(bbox)],
        check=True,
        capture_output=True,
        text=True,
    )
    return _communes_to_gdf(json.loads(out.stdout), dep)


def build_communes(deps: list[str], communes_path: Path = COMMUNES_PATH) -> Path:
    """Ingère les communes des départements donnés → `communes.parquet` (idempotent, réécrit)."""
    gdfs = [fetch_communes(d) for d in deps]
    gdf = gpd.GeoDataFrame(
        pd.concat(gdfs, ignore_index=True), geometry="geometry", crs=f"EPSG:{CRS_NATIF}"
    )
    communes_path.parent.mkdir(parents=True, exist_ok=True)
    gdf.to_parquet(communes_path)
    return communes_path


def _iris_wfs_url(bbox: tuple[float, float, float, float]) -> str:
    """URL WFS GetFeature des IRIS intersectant une emprise (GeoJSON, EPSG:2154)."""
    minx, miny, maxx, maxy = bbox
    params = [
        "SERVICE=WFS",
        "VERSION=2.0.0",
        "REQUEST=GetFeature",
        f"typeNames={LAYER_IRIS}",
        "outputFormat=application/json",
        f"srsName=EPSG:{CRS_NATIF}",
        f"BBOX={minx},{miny},{maxx},{maxy},EPSG:{CRS_NATIF}",
    ]
    return f"{WFS_URL}?{'&'.join(params)}"


def _iris_to_gdf(geojson: dict, dep: str) -> gpd.GeoDataFrame:
    """GeoJSON WFS IRIS → GeoDataFrame `[code_iris, nom, dep, geometry]`, filtré sur le dép.

    Filtre par préfixe de `code_iris` (`[:2]` = dép, Corse `2A`/`2B`) : l'emprise BBOX déborde.
    """
    rows = []
    for feat in geojson.get("features", []):
        props = feat["properties"]
        code = props.get("code_iris")
        if not code or code[:2] != dep:
            continue
        rows.append(
            {
                "code_iris": code,
                "nom": props.get("nom_iris"),
                "dep": dep,
                "geometry": shape(feat["geometry"]),
            }
        )
    return gpd.GeoDataFrame(rows, geometry="geometry", crs=f"EPSG:{CRS_NATIF}")


def fetch_iris(dep: str) -> gpd.GeoDataFrame:
    """IRIS d'un département (emprise du polygone départemental + filtre préfixe code_iris).

    `--http1.1` + `--retry` : les grosses réponses IRIS déclenchent des resets de flux HTTP/2
    (curl 92) sur le WFS IGN.
    """
    bbox = tuple(load_departement(dep).total_bounds)
    out = subprocess.run(
        [
            "curl",
            "-sS",
            "--http1.1",
            "--retry",
            "2",
            "--retry-all-errors",
            "--max-time",
            "150",
            _iris_wfs_url(bbox),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return _iris_to_gdf(json.loads(out.stdout), dep)


def build_iris(deps: list[str], iris_path: Path = IRIS_PATH) -> list[str]:
    """Ingère les IRIS des départements donnés → `iris.parquet`. **Résilient et repriseable**.

    Un dép qui échoue (WFS flaky sur grosses réponses) n'interrompt pas les autres ; les succès sont
    fusionnés avec l'`iris.parquet` existant (les dép déjà présents non refetchés sont conservés).
    Retourne la liste des départements **échoués** (à relancer).
    """
    fetched, failed = [], []
    for d in deps:
        try:
            fetched.append(fetch_iris(d))
        except Exception as exc:  # WFS tronqué / reset → on continue, à réessayer
            failed.append(d)
            print(f"⚠️  IRIS {d}: {str(exc)[:70]}")
    refreshed = {g["dep"].iloc[0] for g in fetched if len(g)}
    parts = []
    if iris_path.exists():
        prev = gpd.read_parquet(iris_path)
        parts.append(prev[~prev["dep"].isin(refreshed)])
    parts.extend(g for g in fetched if len(g))
    if parts:
        gdf = gpd.GeoDataFrame(
            pd.concat(parts, ignore_index=True), geometry="geometry", crs=f"EPSG:{CRS_NATIF}"
        )
        iris_path.parent.mkdir(parents=True, exist_ok=True)
        gdf.to_parquet(iris_path)
    if failed:
        print(f"IRIS échoués ({len(failed)}): {failed}")
    return failed


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dep", default="all")
    args = parser.parse_args()
    path = build(dep=args.dep)
    print(f"Admin Express → {path}")


if __name__ == "__main__":
    main()
