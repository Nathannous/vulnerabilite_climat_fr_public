"""Chargement de la table servie dans **PostGIS** (miroir servi pour Martin / MVT live).

PostGIS = **miroir servi, pas moteur de calcul** : le crunch reste DuckDB/Parquet (docs/PROJECT.md
§11). `make load DEP=XX` pousse `vulnerabilite_resultat` (reprojeté WGS84) dans `vulnclim.carreaux`,
**idempotent par département** (DELETE dep + append). Martin lit ensuite la fonction MVT
`vulnclim.lod_tiles(z,x,y,params)` (voir `sql/tiles.sql`).

Connexion via variables **libpq** standard (`PGHOST/PGPORT/PGUSER/PGPASSWORD/PGDATABASE`) — jamais
de secret en dur, jamais committé (règle 10/11). Le DDL (`sql/ddl.sql`) et la fonction MVT
(`sql/tiles.sql`) sont appliqués via **`psql`** (gère les corps de fonction `$$`) ; le chargement
des données via geopandas `to_postgis`.
"""

from __future__ import annotations

import argparse
import os
import subprocess
from pathlib import Path

import geopandas as gpd
import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from index.build import PROCESSED_DIR as VULN_DIR

SCHEMA = "vulnclim"
TABLE = "carreaux"
SQL_DIR = Path("sql")
WGS84 = 4326

# Niveaux agrégés LOD : parquet `data/processed/aggregats/<niveau>.parquet` → table PostGIS.
AGG_DIR = Path("data/processed/aggregats")
AGG_TABLES = {
    "region": "regions",
    "departement": "departements",
    "commune": "communes",
    "iris": "iris",
}

# Colonnes servies portées dans PostGIS (doivent matcher `sql/ddl.sql`). La géométrie est ajoutée
# séparément (renommée `geom`). `dep` est posé par le loader (clé de partition / idempotence).
COLS = [
    "carreau_id",
    "indice_median",
    "indice_p10",
    "indice_p90",
    "accord_inter_membres",
    "sous_indice_alea",
    "sous_indice_exposition",
    "sous_indice_sensibilite",
    "sous_indice_capacite",
    "jours_chaleur",
    "pop",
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
    "flag_impute",
]


def get_engine() -> Engine:
    """Engine SQLAlchemy depuis les variables libpq (défauts = stack compose locale)."""
    u = os.environ.get("PGUSER", "vulnclim")
    pw = os.environ.get("PGPASSWORD", "vulnclim")
    h = os.environ.get("PGHOST", "localhost")
    port = os.environ.get("PGPORT", "5432")
    db = os.environ.get("PGDATABASE", "vulnclim")
    return create_engine(f"postgresql+psycopg://{u}:{pw}@{h}:{port}/{db}")


def apply_sql(*paths: Path) -> None:
    """Applique des .sql via `psql` (corps de fonction `$$` gérés). Utilise les env libpq."""
    for p in paths:
        subprocess.run(["psql", "-v", "ON_ERROR_STOP=1", "-f", str(p)], check=True)


def _served_paths(dep: str, vuln_dir: Path = VULN_DIR) -> list[Path]:
    """Partitions `vulnerabilite_resultat` du département, réel privilégié au placeholder SYNTH."""
    parts = sorted(
        Path(vuln_dir).glob(f"dep={dep}/alea=*/horizon=*/vulnerabilite_resultat.parquet")
    )
    reels = [p for p in parts if "SYNTH" not in p.parent.parent.name]
    return reels or parts


def prepare_frame(gdf: gpd.GeoDataFrame, dep: str) -> gpd.GeoDataFrame:
    """Restreint aux colonnes servies, ajoute `dep`, reprojette 4326, nomme la géométrie `geom`.

    Fonction **pure** (testable sans base) : c'est exactement ce qui part dans `to_postgis`.
    """
    keep = [c for c in COLS if c in gdf.columns]
    out = gdf[[*keep, gdf.geometry.name]].copy()
    out["dep"] = dep
    out = out.to_crs(WGS84)
    return out.rename_geometry("geom")


def load(dep: str, engine: Engine | None = None, vuln_dir: Path = VULN_DIR) -> int:
    """Charge (idempotent) la table servie d'un dép dans `vulnclim.carreaux`. Retourne le nb."""
    engine = engine or get_engine()
    paths = _served_paths(dep, vuln_dir)
    if not paths:
        raise FileNotFoundError(
            f"vulnerabilite_resultat absent pour dep={dep} — lancer `make index` d'abord"
        )
    gdfs = [gpd.read_parquet(p) for p in paths]
    gdf = gpd.GeoDataFrame(pd.concat(gdfs, ignore_index=True), geometry="geometry", crs=gdfs[0].crs)
    frame = prepare_frame(gdf, dep)
    with engine.begin() as con:
        con.execute(text(f"DELETE FROM {SCHEMA}.{TABLE} WHERE dep = :d"), {"d": dep})
    frame.to_postgis(TABLE, engine, schema=SCHEMA, if_exists="append", index=False)
    print(f"PostGIS {SCHEMA}.{TABLE} dep={dep}: {len(frame)} carreaux chargés")
    return len(frame)


def load_aggregates(engine: Engine | None = None, agg_dir: Path = AGG_DIR) -> dict[str, int]:
    """Charge les niveaux agrégés (région/dép/commune) dans PostGIS (TRUNCATE + append)."""
    engine = engine or get_engine()
    written: dict[str, int] = {}
    for level, table in AGG_TABLES.items():
        p = Path(agg_dir) / f"{level}.parquet"
        if not p.exists():
            print(f"⚠️  {p} absent → table {table} non chargée (make aggregate)")
            continue
        gdf = gpd.read_parquet(p).to_crs(WGS84).rename_geometry("geom")
        with engine.begin() as con:
            con.execute(text(f"TRUNCATE {SCHEMA}.{table}"))
        gdf.to_postgis(table, engine, schema=SCHEMA, if_exists="append", index=False)
        written[table] = len(gdf)
        print(f"PostGIS {SCHEMA}.{table}: {len(gdf)} entités")
    # ANALYZE : sans stats fraîches, PostgreSQL fait des seq-scans (lents + gourmands en RAM) sur
    # les tables juste chargées → requêtes MVT lentes et OOM. Indispensable après un (re)chargement.
    with engine.begin() as con:
        con.execute(text(f"ANALYZE {SCHEMA}.{TABLE}"))
        for table in AGG_TABLES.values():
            con.execute(text(f"ANALYZE {SCHEMA}.{table}"))
    return written


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dep", help="charge les carreaux 200 m d'un département")
    ap.add_argument("--aggregates", action="store_true", help="charge les niveaux agrégés (LOD)")
    ap.add_argument(
        "--ddl", action="store_true", help="applique sql/ddl.sql + sql/tiles.sql avant chargement"
    )
    args = ap.parse_args()
    if args.ddl:
        apply_sql(SQL_DIR / "ddl.sql", SQL_DIR / "tiles.sql")
    if args.dep:
        load(args.dep)
    if args.aggregates:
        load_aggregates()


if __name__ == "__main__":
    main()
