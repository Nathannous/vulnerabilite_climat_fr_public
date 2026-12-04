"""Tests hazard synthétique + export (micro-fixtures, aucun réseau)."""

from __future__ import annotations

import geopandas as gpd
from shapely.geometry import Point, Polygon

from export import tiles as export_tiles
from hazard import build as hazard_build


def _carre(x: float, y: float, taille: float = 200.0) -> Polygon:
    return Polygon([(x, y), (x + taille, y), (x + taille, y + taille), (x, y + taille)])


def test_synthetic_alea_gradient_et_membres():
    grille = gpd.GeoDataFrame(
        {"carreau_id": ["sud", "nord"], "geometry": [_carre(0, 0), _carre(0, 100_000)]},
        crs="EPSG:2154",
    )
    alea = hazard_build.synthetic_alea(grille, members=3)
    # 2 carreaux × 3 membres = 6 lignes, 3 membres distincts.
    assert len(alea) == 6 and alea["membre"].nunique() == 3
    # Gradient : à membre égal, le carreau sud est plus chaud que le nord.
    m1 = alea[alea["membre"] == "SYNTH01"].set_index("carreau_id")["valeur_alea"]
    assert m1["sud"] > m1["nord"]
    # Déterminisme : même entrée → même sortie.
    again = hazard_build.synthetic_alea(grille, members=3)
    assert alea["valeur_alea"].tolist() == again["valeur_alea"].tolist()


def test_export_couche_carreaux_et_etiquette_synthetic(tmp_path):
    # Fixture minimale de vulnerabilite_resultat, partition aléa synthétique.
    part = tmp_path / "vuln" / "dep=09" / "alea=chaleur_SYNTH" / "horizon=2.7"
    part.mkdir(parents=True)
    served = gpd.GeoDataFrame(
        {
            "carreau_id": ["a", "b"],
            "indice_median": [0.2, 0.8],
            "indice_p10": [0.2, 0.8],
            "indice_p90": [0.2, 0.8],
            "accord_inter_membres": [1.0, 1.0],
            "sous_indice_alea": [0.1, 0.9],
            "sous_indice_exposition": [0.0, 1.0],
            "sous_indice_sensibilite": [0.3, 0.7],
            "flag_impute": [True, False],
            "geometry": [Point(1, 45), Point(2, 46)],
        },
        crs="EPSG:2154",
    )
    served.to_parquet(part / "vulnerabilite_resultat.parquet")

    out = export_tiles.build(horizon=2.7, tiles_dir=tmp_path / "tiles", vuln_dir=tmp_path / "vuln")
    noms = sorted(p.name for p in out)
    # Une couche unique `carreaux` (niveau/robustesse/exploration servis depuis la même source),
    # étiquetée SYNTHETIC tant que l'aléa l'est.
    assert noms == ["vulnerabilite_carreaux_SYNTHETIC_2.7.geojson"]
    assert all(p.exists() for p in out)
