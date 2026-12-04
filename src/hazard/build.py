"""Construit `alea_membre` : aléa chaleur par membre → **table longue** (Parquet partitionné).

Propage l'ensemble climatique **membre par membre** (jamais moyenné avant l'indice, règle 3).
Grain : `carreau_id × alea × horizon × membre`, partition `dep/alea/horizon` (docs/PROJECT.md §12).

Deux modes, un même schéma de sortie (swap de couche sans toucher au reste du tuyau, règle 2) :

- **`--synthetic`** (`alea="chaleur_SYNTH"`) : placeholder **clairement étiqueté**, fixture de
  plomberie **jamais livrée**, déterministe (gradient sud→nord). Découple le squelette du dépôt
  manuel DRIAS (règle 8) pour prouver le bout-en-bout sans dépendre de la donnée réelle.
- **DRIAS réel** (`alea="chaleur"`, défaut) : descente **brute** de l'indicateur de forte chaleur
  depuis le dépôt manuel (plus proche point SAFRAN ~8 km, sans dasymétrique ni LST — Phase 3).

Le code est **member-aware** : un fichier DRIAS = un membre ; en synthétique `--members N`. Défaut
1 membre en Phase 0 (robustesse dégénérée) ; le passage à 17 (Phase 2) = données, pas code.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import geopandas as gpd
import pandas as pd

from grid.build import INTERIM_DIR as GRILLE_DIR
from ingestion import drias

INTERIM_DIR = Path("data/interim/alea")
ALEA_SYNTH = "chaleur_SYNTH"
ALEA_REEL = "chaleur"
# Plage plausible d'un indicateur « jours de forte chaleur » (jours/an), placeholder lisible.
SYNTH_MIN_JOURS = 5.0
SYNTH_MAX_JOURS = 25.0


def synthetic_alea(grille: gpd.GeoDataFrame, members: int = 1) -> pd.DataFrame:
    """Génère l'aléa synthétique par carreau et par membre (fonction pure, déterministe).

    Gradient spatial : normalise la latitude (northing) du carreau sur [0,1] et l'inverse (sud
    plus chaud) → `valeur_alea` dans [SYNTH_MIN_JOURS, SYNTH_MAX_JOURS]. Chaque membre applique un
    décalage déterministe croissant (dispersion factice) pour exercer les quantiles inter-membres.
    """
    cent = grille.geometry.representative_point()
    y = cent.y.to_numpy()
    span = y.max() - y.min()
    nord = (y - y.min()) / span if span > 0 else y * 0.0  # 0 (sud) → 1 (nord)
    base = SYNTH_MIN_JOURS + (1.0 - nord) * (SYNTH_MAX_JOURS - SYNTH_MIN_JOURS)

    frames = []
    for m in range(1, members + 1):
        # Décalage déterministe centré : membre médian ≈ base ; +/- selon l'indice du membre.
        offset = (m - (members + 1) / 2) * 1.5
        frames.append(
            pd.DataFrame(
                {
                    "carreau_id": grille["carreau_id"].to_numpy(),
                    "membre": f"SYNTH{m:02d}",
                    "valeur_alea": base + offset,
                }
            )
        )
    return pd.concat(frames, ignore_index=True)


def drias_alea(
    grille: gpd.GeoDataFrame,
    horizon: float,
    drias_dir: Path = drias.DRIAS_DIR,
    indicateur: str = drias.INDICATEUR_DEFAUT,
) -> pd.DataFrame:
    """Descente **brute** de l'aléa DRIAS au carreau : valeur du point SAFRAN le plus proche.

    Un fichier DRIAS = un **membre** ; pour chacun, on rattache à chaque carreau la valeur de la
    maille ~8 km recouvrante (plus proche point, **sans** dasymétrique ni LST — Phase 3). Propage
    l'ensemble membre par membre (règle 3). Retourne `[carreau_id, membre, valeur_alea]`.
    """
    niveau = drias.HORIZON_TO_NIVEAU.get(horizon)
    if niveau is None:
        raise ValueError(f"Horizon {horizon} sans niveau DRIAS mappé ({drias.HORIZON_TO_NIVEAU})")

    meta = drias.validate_drop(drias_dir)
    centro = grille[["carreau_id"]].copy()
    centro = gpd.GeoDataFrame(
        centro, geometry=grille.geometry.representative_point(), crs=grille.crs
    )

    frames = []
    for fichier in meta["fichiers"]:
        pts = drias.read_points(Path(fichier), indicateur=indicateur, niveau=niveau)
        gpts = gpd.GeoDataFrame(
            pts[["valeur"]],
            geometry=gpd.points_from_xy(pts["lon"], pts["lat"]),
            crs="EPSG:4326",
        ).to_crs(grille.crs)
        joined = gpd.sjoin_nearest(centro, gpts, how="left")
        header = drias.parse_header(Path(fichier))
        frames.append(
            pd.DataFrame(
                {
                    "carreau_id": joined["carreau_id"].to_numpy(),
                    "membre": header["modele"],
                    "valeur_alea": joined["valeur"].to_numpy(),
                }
            )
        )
    return pd.concat(frames, ignore_index=True)


def build(
    dep: str = "all",
    horizon: float = 2.7,
    synthetic: bool = False,
    members: int = 1,
    interim_dir: Path = INTERIM_DIR,
) -> Path | None:
    """Peuple `alea_membre` pour un département. Retourne le chemin écrit.

    `synthetic=True` → placeholder Phase 0 (`chaleur_SYNTH`) ; sinon aléa **DRIAS réel**
    (`chaleur`) par descente brute depuis le dépôt manuel (règle 8).
    """
    if dep == "all":
        raise NotImplementedError("hazard.build : dérouler par département (--dep XX).")

    grille_path = GRILLE_DIR / f"dep={dep}" / "grille_carreau.parquet"
    if not grille_path.exists():
        raise FileNotFoundError(
            f"grille_carreau absente pour dep={dep} — lancer `make grid` d'abord"
        )
    grille = gpd.read_parquet(grille_path)

    if synthetic:
        alea_nom = ALEA_SYNTH
        alea = synthetic_alea(grille, members=members)
        detail = f"{members} membre(s) synthétique(s)"
    else:
        alea_nom = ALEA_REEL
        alea = drias_alea(grille, horizon)
        detail = f"{alea['membre'].nunique()} membre(s) DRIAS"

    out_dir = interim_dir / f"dep={dep}" / f"alea={alea_nom}" / f"horizon={horizon}"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "alea_membre.parquet"
    alea.to_parquet(out_path, index=False)
    print(
        f"alea_membre dep={dep} alea={alea_nom} horizon={horizon}: "
        f"{len(alea)} lignes ({detail}) → {out_path}"
    )
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dep", default="all")
    parser.add_argument("--horizon", type=float, default=2.7, help="niveau TRACC (°C)")
    parser.add_argument(
        "--synthetic", action="store_true", help="aléa placeholder étiqueté (Phase 0)"
    )
    parser.add_argument("--members", type=int, default=1, help="nb de membres synthétiques")
    args = parser.parse_args()
    build(dep=args.dep, horizon=args.horizon, synthetic=args.synthetic, members=args.members)


if __name__ == "__main__":
    main()
