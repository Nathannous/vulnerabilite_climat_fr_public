"""Exporte **une couche `carreaux`** depuis `vulnerabilite_resultat` → PMTiles (règle 4).

Chaque carreau porte TOUTES les propriétés : indice (`indice_median`) et sous-indices normalisés,
robustesse (`accord_inter_membres`, `indice_p10/p90`), et **valeurs brutes** (`jours_chaleur`,
`pop`, parts) — le front bascule couleur/filtre côté client (niveau, robustesse **et** exploration
multicritère depuis une seule source), garde `flag_impute` pour restituer l'incertitude (règle 6).

Chaîne : `tippecanoe` → **PMTiles** (servi en statique depuis S3, front MapLibre). Le national
(2,3 M carreaux) est calculé **par département** (§11) puis recollé pour le rendu.

**Recollage frugal (streaming).** Pour tenir sur un petit disque de travail : on ne matérialise
**jamais** un GeoJSON national. On lit les partitions **département par département** (mémoire
bornée) et on **injecte les features dans `tippecanoe` via stdin** (GeoJSON-Seq). Le seul artefact
local est le **PMTiles** de sortie (petit), aussitôt poussé sur `VULNCLIM_S3_PREFIX/tiles/`.

Repli sans `tippecanoe` (dev/CI, petit volume) : concat en mémoire + écriture GeoJSON — ne passe
pas à l'échelle nationale, réservé aux runs locaux. Sorties étiquetées `SYNTHETIC` tant que l'aléa
l'est (fixture de plomberie jamais livrée).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path

import geopandas as gpd
import pandas as pd

from index.build import PROCESSED_DIR as VULN_DIR
from ingestion import storage

TILES_DIR = Path("data/processed/tiles")
WGS84 = 4326
# Préfixe S3 de sortie par environnement (posé par l'overlay Kustomize : .../re7/ ou .../prod/).
S3_OUTPUT_PREFIX = os.environ.get("VULNCLIM_S3_PREFIX")

# Une **couche unique** `carreaux` portant TOUTES les propriétés (la géométrie s'ajoute
# automatiquement). Le front charge une seule source et bascule couleur/filtre côté client :
# indice + sous-indices normalisés, robustesse, et **valeurs brutes** (jours, parts) pour
# l'exploration multicritère façon Pappers.
COUCHES = {
    "carreaux": [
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
        "part_dpe_fg",
        "part_vegetal",
        "part_impermeable",
        "flag_impute",
    ],
}


def list_partitions(horizon: float, vuln_dir: Path = VULN_DIR) -> tuple[str, bool, list[Path]]:
    """Liste les partitions `vulnerabilite_resultat` d'**un** aléa + horizon (sans les charger).

    Une carte = un aléa : si plusieurs coexistent (réel `chaleur` + placeholder `chaleur_SYNTH`),
    on privilégie le **réel**. Retourne (nom d'aléa, `synthetic`, chemins triés).
    """
    parts = sorted(
        Path(vuln_dir).glob(f"dep=*/alea=*/horizon={horizon}/vulnerabilite_resultat.parquet")
    )
    if not parts:
        raise FileNotFoundError(
            f"Aucune partition vulnerabilite_resultat pour horizon={horizon} — lancer `make index`"
        )
    by_alea: dict[str, list[Path]] = {}
    for p in parts:
        alea = p.parent.parent.name.split("=", 1)[1]
        by_alea.setdefault(alea, []).append(p)
    reels = sorted(a for a in by_alea if "SYNTH" not in a)
    alea = reels[0] if reels else sorted(by_alea)[0]
    return alea, ("SYNTH" in alea), by_alea[alea]


def _layer_gdf(path: Path, cols: list[str]) -> gpd.GeoDataFrame:
    """Lit une partition, restreint aux colonnes d'une couche, reprojette en WGS84."""
    gdf = gpd.read_parquet(path)
    keep = [c for c in cols if c in gdf.columns]
    return gdf[[*keep, gdf.geometry.name]].to_crs(WGS84)


def _tippecanoe_stream(paths: list[Path], cols: list[str], pmtiles: Path, couche: str) -> int:
    """Recolle en **streaming** : chaque département est injecté dans `tippecanoe` via stdin.

    Mémoire bornée à un département ; aucun GeoJSON national sur disque. Retourne le nb de features.
    """
    # Zoom max **z13** : la maille 200 m est trop fine pour un zoom deviné (`-zg` ≈ z8, qui sature
    # les tuiles en zone dense → drop → trous). À z13 chaque tuile couvre ~24 km² → aucun drop en
    # zoom rapproché, carreaux contigus. `--drop-densest-as-needed` ne joue plus qu'aux zooms bas
    # (vue d'ensemble) ; `--extend-zooms-if-still-dropping` garantit qu'aucune feature n'est perdue.
    cmd = [
        "tippecanoe",
        "-o",
        str(pmtiles),
        "-l",
        couche,
        "--maximum-zoom=13",
        "--drop-densest-as-needed",
        "--extend-zooms-if-still-dropping",
        "--force",
        "-P",
        "/dev/stdin",
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    n = 0
    try:
        for path in paths:
            fc = json.loads(_layer_gdf(path, cols).to_json())
            for feat in fc["features"]:
                proc.stdin.write((json.dumps(feat) + "\n").encode())
                n += 1
    finally:
        proc.stdin.close()
        rc = proc.wait()
    if rc != 0:
        raise subprocess.CalledProcessError(rc, cmd)
    return n


def build(
    horizon: float = 2.7, tiles_dir: Path = TILES_DIR, vuln_dir: Path = VULN_DIR
) -> list[Path]:
    """Génère les sorties niveau + robustesse pour l'horizon donné. Retourne les chemins écrits."""
    alea, synthetic, paths = list_partitions(horizon, vuln_dir=vuln_dir)
    tiles_dir = Path(tiles_dir)
    tiles_dir.mkdir(parents=True, exist_ok=True)
    suffix = "_SYNTHETIC" if synthetic else ""
    has_tippecanoe = shutil.which("tippecanoe") is not None
    tip = "oui" if has_tippecanoe else "non"
    print(f"export : aléa={alea} · {len(paths)} départements · tippecanoe={tip}")

    written: list[Path] = []
    for couche, cols in COUCHES.items():
        stem = f"vulnerabilite_{couche}{suffix}_{horizon}"
        if has_tippecanoe:
            pmtiles = tiles_dir / f"{stem}.pmtiles"
            n = _tippecanoe_stream(paths, cols, pmtiles, couche)
            written.append(pmtiles)
            print(f"couche {couche}: {n} carreaux (streaming) → {pmtiles}")
        else:
            # Repli petit volume (dev/CI) : concat en mémoire, ne passe pas à l'échelle nationale.
            gdf = pd.concat([_layer_gdf(p, cols) for p in paths], ignore_index=True)
            gdf = gpd.GeoDataFrame(gdf, geometry="geometry", crs=f"EPSG:{WGS84}")
            geojson = tiles_dir / f"{stem}.geojson"
            gdf.to_file(geojson, driver="GeoJSON")
            written.append(geojson)
            print(f"couche {couche}: {len(gdf)} carreaux → {geojson} (tippecanoe absent)")
    if synthetic:
        print("⚠️  Sorties étiquetées SYNTHETIC : aléa placeholder, ne pas livrer.")

    # Pousse les tuiles sur le préfixe S3 de l'environnement (là où le front `tiles-web` les lit).
    if S3_OUTPUT_PREFIX:
        base = S3_OUTPUT_PREFIX.rstrip("/")
        for f in written:
            if storage.push_to(f, f"{base}/tiles/{f.name}"):
                print(f"→ S3 {base}/tiles/{f.name}")
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--horizon", type=float, default=2.7)
    args = parser.parse_args()
    build(horizon=args.horizon)


if __name__ == "__main__":
    main()
