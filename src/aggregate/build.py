"""Agrégation LOD : carreau → commune / département / région (moyennes pondérées population).

En vue large le carreau 200 m est illisible (sous-pixel, jeté par le tuilage). On **pré-agrège** les
indicateurs vers les niveaux administratifs, servis par bandes de zoom (front LOD). Le **200 m reste
le grain fin**. L'agrégation est un **`groupby`** — le carreau porte `lcog_geo` (code commune
Filosofi), donc **aucune jointure spatiale** sur 2,3 M carreaux ; la **région = dissolve** des
départements (mapping statique `config/regions.yaml`).

Caveat (règle 3) : on ne moyenne pas des seuils. Les indicateurs **bruts** sont agrégés en moyenne
**pondérée population** (`Σ(val·pop)/Σpop`) ; l'**indice** est **recomposé** par niveau via
`index.build.compute_member_index` (index-of-mean, min-max par niveau) → valeur **indicative** de
navigation, distincte de l'indice carreau.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pyogrio
import yaml

from grid.build import INTERIM_DIR as GRILLE_DIR
from index.build import PROCESSED_DIR as VULN_DIR
from index.build import compute_member_index, load_weights
from ingestion import admin_express, filosofi

OUT_DIR = Path("data/processed/aggregats")
REGIONS_PATH = Path("config/regions.yaml")
# Indicateurs bruts agrégés (pondérés pop) — mêmes clés que la couche carreau / le front.
RAW = [
    "jours_chaleur",
    "part_65plus",
    "part_moins6",
    "taux_pauvrete",
    "part_menages_isoles",
    "part_log_avant45",
    "part_log_collectif",
    "part_grands_menages",
    "part_fam_mono",
    "part_proprietaires",
    "part_log_social",
    "part_log_45_70",
    "part_dpe_fg",
    "part_vegetal",
    "part_impermeable",
    "part_arboree",
    "part_eau",
    "dens_etab_fragile",
    "part_80plus",
    "niveau_vie_moyen",
    "surf_par_personne",
    "part_maisons",
    "recharge_estivale",
]
# Renommage vers les colonnes attendues par compute_member_index (cf. index.build.IND_COLUMN).
TO_INDEX = {"jours_chaleur": "valeur_alea", "pop": "population"}


def load_regions(path: Path = REGIONS_PATH) -> tuple[dict[str, str], dict[str, str]]:
    """Depuis config/regions.yaml : (dep→code_région, code_région→nom)."""
    data = yaml.safe_load(Path(path).read_text())["regions"]
    dep2code, code2nom = {}, {}
    for code, info in data.items():
        code2nom[str(code)] = info["nom"]
        for d in info["deps"]:
            dep2code[str(d)] = str(code)
    return dep2code, code2nom


def weighted_aggregate(
    df: pd.DataFrame, by: str, value_cols: list[str] = RAW, weight: str = "pop"
) -> pd.DataFrame:
    """Moyenne pondérée par `weight` de chaque `value_cols` par groupe `by` (fonction pure).

    `pop` = somme des poids du groupe ; un groupe de poids nul (Σpop==0) → indicateurs NaN.
    Retourne `[by, pop, *value_cols]`.
    """
    wsum = df.groupby(by)[weight].sum()
    out = pd.DataFrame({"pop": wsum})
    for c in value_cols:
        num = (df[c] * df[weight]).groupby(df[by]).sum()
        out[c] = num / wsum.where(wsum > 0)
    return out.reset_index()


def recompose_index(agg: pd.DataFrame, weights: dict) -> pd.DataFrame:
    """Ajoute `indice_median` + `sous_indice_*` à un agrégat (index-of-mean, min-max par niveau)."""
    frame = agg.rename(columns=TO_INDEX).copy()
    member_index, blocs = compute_member_index(frame, weights)
    agg = agg.copy()
    agg["indice_median"] = member_index["indice"].to_numpy()
    for b in blocs:
        agg[f"sous_indice_{b}"] = member_index[f"sous_{b}"].to_numpy()
    return agg


def carreau_commune_map() -> pd.DataFrame:
    """`carreau_id → lcog_geo` (code commune) depuis Filosofi, sans géométrie (national, rapide)."""
    path = filosofi.ensure_raw()
    df = pyogrio.read_dataframe(path, columns=["idcar_200m", "lcog_geo"], read_geometry=False)
    return df.rename(columns={"idcar_200m": "carreau_id"})


def carreau_iris_map(iris_path: Path = admin_express.IRIS_PATH) -> pd.DataFrame | None:
    """`carreau_id → code_iris` par **jointure spatiale** (Filosofi ne porte pas l'IRIS).

    Le point représentatif de chaque carreau est rattaché à l'IRIS qui le contient, département par
    département (grille locale × IRIS locaux → sjoin borné). Retourne None si les IRIS sont absents.
    """
    if not Path(iris_path).exists():
        return None
    iris = gpd.read_parquet(iris_path)
    maps = []
    for dep, iris_dep in iris.groupby("dep"):
        g = gpd.read_parquet(GRILLE_DIR / f"dep={dep}" / "grille_carreau.parquet")
        pts = g[["carreau_id", "geometry"]].copy()
        pts["geometry"] = g.geometry.representative_point()
        j = gpd.sjoin(pts, iris_dep[["code_iris", "geometry"]], how="left", predicate="within")
        maps.append(j[["carreau_id", "code_iris"]].dropna(subset=["code_iris"]))
    return pd.concat(maps, ignore_index=True)


def _read_served(vuln_dir: Path = VULN_DIR) -> pd.DataFrame:
    """Concatène les valeurs servies (sans géométrie), réel privilégié au placeholder SYNTH."""
    cols = ["carreau_id", "pop", *RAW]
    parts = sorted(Path(vuln_dir).glob("dep=*/alea=*/horizon=*/vulnerabilite_resultat.parquet"))
    by_dep: dict[str, list[Path]] = {}
    for p in parts:
        dep = p.parent.parent.parent.name.split("=", 1)[1]
        by_dep.setdefault(dep, []).append(p)
    chosen = []
    for paths in by_dep.values():
        reels = [p for p in paths if "SYNTH" not in p.parent.parent.name]
        chosen.extend(reels or paths)
    if not chosen:
        raise FileNotFoundError("Aucune partition vulnerabilite_resultat — lancer `make index`")
    # Robuste aux schémas hétérogènes : un dép dont une couche a échoué (OCS GE/BDNB) n'a pas toutes
    # les colonnes → on lit les présentes et on réindexe (manquante → NaN, l'indice compose sans).
    import pyarrow.parquet as pq

    frames = []
    for p in chosen:
        avail = set(pq.ParquetFile(p).schema.names)
        df = pd.read_parquet(p, columns=[c for c in cols if c in avail])
        frames.append(df.reindex(columns=cols))
    return pd.concat(frames, ignore_index=True)


def _region_geometries(deps_geom: gpd.GeoDataFrame, dep2code, code2nom) -> gpd.GeoDataFrame:
    """Géométries région = dissolve des départements par code région."""
    g = deps_geom.copy()
    g["code"] = g["dep"].map(dep2code)
    diss = g.dissolve(by="code").reset_index()[["code", "geometry"]]
    diss["nom"] = diss["code"].map(code2nom)
    return diss


def build(out_dir: Path = OUT_DIR, vuln_dir: Path = VULN_DIR) -> dict[str, int]:
    """Produit les 3 GeoParquet agrégés (commune / département / région). Retourne les comptes."""
    weights = load_weights()
    served = _read_served(vuln_dir)
    df = served.merge(carreau_commune_map(), on="carreau_id", how="inner")
    df["dep"] = df["lcog_geo"].str[:2]
    dep2code, code2nom = load_regions()
    df["region"] = df["dep"].map(dep2code)

    out_dir.mkdir(parents=True, exist_ok=True)
    deps_geom = gpd.read_parquet(admin_express.PARQUET_PATH)
    written: dict[str, int] = {}

    # Commune (géométries optionnelles : si absentes, on saute ce niveau en le signalant).
    if admin_express.COMMUNES_PATH.exists():
        comm = recompose_index(weighted_aggregate(df, "lcog_geo"), weights).rename(
            columns={"lcog_geo": "code"}
        )
        geom = gpd.read_parquet(admin_express.COMMUNES_PATH)
        comm = geom.merge(comm, left_on="insee_com", right_on="code", how="inner").drop(
            columns=["insee_com"]
        )
        written["commune"] = _write(comm, out_dir / "commune.parquet", SIMPLIFY_M["commune"])
    else:
        print(f"⚠️  {admin_express.COMMUNES_PATH} absent → niveau commune sauté (make communes)")

    # IRIS (infra-communal, jointure spatiale carreau→IRIS ; optionnel).
    imap = carreau_iris_map()
    if imap is not None:
        df_iris = df.merge(imap, on="carreau_id", how="inner")
        iris = recompose_index(weighted_aggregate(df_iris, "code_iris"), weights).rename(
            columns={"code_iris": "code"}
        )
        geom = gpd.read_parquet(admin_express.IRIS_PATH).rename(columns={"code_iris": "code"})
        iris = geom.merge(iris, on="code", how="inner")
        written["iris"] = _write(iris, out_dir / "iris.parquet", SIMPLIFY_M["iris"])
    else:
        print(f"⚠️  {admin_express.IRIS_PATH} absent → niveau IRIS sauté (make iris)")

    # Département.
    depa = recompose_index(weighted_aggregate(df, "dep"), weights).rename(columns={"dep": "code"})
    depa = deps_geom.rename(columns={"dep": "code"}).merge(depa, on="code", how="inner")
    written["departement"] = _write(
        depa, out_dir / "departement.parquet", SIMPLIFY_M["departement"]
    )

    # Région (dissolve).
    reg = recompose_index(weighted_aggregate(df, "region"), weights).rename(
        columns={"region": "code"}
    )
    reg = _region_geometries(deps_geom, dep2code, code2nom).merge(reg, on="code", how="inner")
    written["region"] = _write(reg, out_dir / "region.parquet", SIMPLIFY_M["region"])

    print(f"aggregats → {out_dir} : {written}")
    return written


# Tolérance de simplification par niveau (mètres, CRS 2154). Les polygones agrégés (surtout les
# régions dissoutes) sont très détaillés → requêtes MVT lentes et gourmandes en RAM. On les
# pré-simplifie à la construction (détail inutile à ces échelles de zoom) ; le carreau reste intact.
SIMPLIFY_M = {"region": 500.0, "departement": 200.0, "commune": 50.0, "iris": 20.0}


def _write(gdf: gpd.GeoDataFrame, path: Path, simplify_m: float = 0.0) -> int:
    gdf = gpd.GeoDataFrame(gdf, geometry="geometry", crs=f"EPSG:{admin_express.CRS_NATIF}")
    if simplify_m > 0:
        gdf["geometry"] = gdf.geometry.simplify(simplify_m, preserve_topology=True)
    gdf.to_parquet(path)
    return len(gdf)


def main() -> None:
    argparse.ArgumentParser(description=__doc__).parse_args()
    build()


if __name__ == "__main__":
    main()
