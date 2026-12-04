"""Construit la grille 200 m nationale, partitionnée par département → `grille_carreau`.

Référentiel du pipeline (docs/PROJECT.md §12) : `carreau_id`, `dep`, `geometry`, `pop`,
`flag_impute`. Le national se calcule **par département** (unité de partition, §11) : pour chaque
`dep`, on borne la lecture Filosofi par la bbox du polygone Admin Express (jamais 2,3 M carreaux
en mémoire), on rattache chaque carreau à son département (code commune natif `lcog_geo`, avec
repli sur une jointure spatiale) puis on écrit une partition GeoParquet `dep=XX/`.

Étape idempotente et rejouable par département (CLAUDE.md). `flag_impute` = carreau < 11 ménages
(secret statistique Filosofi, règle 6).
"""

from __future__ import annotations

import argparse
from pathlib import Path

import geopandas as gpd

from ingestion import admin_express, filosofi

INTERIM_DIR = Path("data/interim/grille")
GRILLE_COLS = ["carreau_id", "dep", "pop", "flag_impute", "geometry"]


def _dep_from_lcog(lcog: gpd.GeoSeries) -> gpd.GeoSeries:
    """Département natif = 2 premiers caractères du code commune INSEE (Corse : « 2A »/« 2B »)."""
    return lcog.fillna("").astype(str).str.strip().str[:2].str.upper()


def assign_grille(
    carreaux: gpd.GeoDataFrame, dep: str, dept_poly: gpd.GeoDataFrame | None = None
) -> gpd.GeoDataFrame:
    """Rattache les carreaux au département et projette vers le schéma référentiel (fonction pure).

    `carreaux` est un sur-ensemble (lecture par bbox). On assigne `dep` via `lcog_geo` ; les
    carreaux au code commune manquant sont rattachés par jointure spatiale au polygone `dept_poly`
    (repli). On ne conserve que le département cible.
    """
    carreaux = carreaux.copy()
    carreaux["dep"] = _dep_from_lcog(carreaux["lcog_geo"])

    manquants = carreaux["dep"] == ""
    if manquants.any() and dept_poly is not None and not dept_poly.empty:
        poly = dept_poly.geometry.union_all()
        idx = carreaux.index[manquants]
        inside = carreaux.loc[idx].geometry.representative_point().within(poly)
        carreaux.loc[idx[inside.to_numpy()], "dep"] = dep

    grille = carreaux[carreaux["dep"] == dep].copy()
    grille["pop"] = grille["ind"].astype(float)
    grille["flag_impute"] = grille["men"].astype(float) < 11
    return grille[GRILLE_COLS].reset_index(drop=True)


def build(dep: str = "all", interim_dir: Path = INTERIM_DIR) -> Path | None:
    """Génère `grille_carreau` pour le(s) département(s) demandé(s). Retourne le chemin écrit."""
    if dep == "all":
        raise NotImplementedError(
            "grid.build : le mode national se déroule par département via orchestrate.sh "
            "(un `dep` à la fois). Passer --dep XX."
        )

    dept_poly = admin_express.load_departement(dep)
    if dept_poly.empty:
        raise ValueError(f"Département introuvable dans Admin Express : {dep}")
    bbox = tuple(dept_poly.total_bounds)  # (minx, miny, maxx, maxy) en EPSG:2154

    carreaux = filosofi.read_carreaux(bbox=bbox)
    grille = assign_grille(carreaux, dep, dept_poly)
    filosofi.journal_millesime()

    out_dir = interim_dir / f"dep={dep}"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "grille_carreau.parquet"
    # `dep` est porté par le chemin de partition hive (`dep=XX/`) : on ne le duplique pas dans le
    # payload (sinon conflit de types colonne vs. clé de partition à la relecture dataset).
    grille.drop(columns=["dep"]).to_parquet(out_path)
    print(f"grille_carreau dep={dep}: {len(grille)} carreaux → {out_path}")
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dep", default="all", help='département cible (ex. "09") ou "all"')
    args = parser.parse_args()
    build(dep=args.dep)


if __name__ == "__main__":
    main()
