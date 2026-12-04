"""Connecteur Filosofi carroyé 200 m (INSEE) — source scriptable, open (Etalab).

Régime : **scriptable direct** (cf. `.claude/rules/ingestion.md`). Le connecteur télécharge
le jeu national figé (millésime 2019, EPSG:2154), le lit par emprise (bbox départementale, via
le filtre spatial GDAL/pyogrio → jamais tout le national en mémoire) et le **normalise** vers un
schéma minuscule stable. L'assignation `dep` (jointure spatiale) et l'effondrement en référentiel
`grille_carreau` vivent dans `grid.build` (une couche à la fois).

Sortie : lecture normalisée consommée par `grid.build` / `zonal.build`. Le millésime consommé est
journalisé dans `data/interim/filosofi/millesime.json` (règle 6 : documenter le millésime).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import geopandas as gpd

from ingestion import storage

# Millésime figé (cf. config/sources.yaml). Données carroyées Filosofi 2019, carreau 200 m.
MILLESIME = "2019"
SOURCE_URL = (
    "https://www.insee.fr/fr/statistiques/fichier/7655475/Filosofi2019_carreaux_200m_gpkg.zip"
)
RAW_DIR = Path("data/raw/filosofi")
# France métropolitaine + Corse = périmètre v1. Le 7z contient aussi mart/reun (DROM, hors scope).
GPKG_GLOB = "*met*.gpkg"
GPKG_NAME = "carreaux_200m_met.gpkg"
# Emplacement sur la base de vérité S3 (cf. ingestion/storage.py).
S3_GPKG = f"raw/filosofi/{GPKG_NAME}"
INTERIM_DIR = Path("data/interim/filosofi")

# Le CRS natif du carroyé 2019 est EPSG:2154 (Lambert-93) — mêmes coordonnées que la WFS
# Admin Express, donc aucune reprojection pour la jointure départementale.
CRS_NATIF = 2154

# Schéma source (Filosofi 2019) → schéma normalisé minuscule. Seules les colonnes utiles au
# pilote chaleur Phase 0/1 sont retenues ; les tranches d'âge servent la sensibilité (zonal).
# NB : le carroyé 2019 ne fournit PAS de coupure « 75+ » native (bornes 65_79 / 80p) — on
# conserve les deux tranches brutes, la composition de l'indicateur d'âge se fait dans zonal.
# `lcog_geo` (code commune INSEE porté par le carreau) donne le département natif (dep = [:2],
# Corse « 2A »/« 2B ») : plus fiable et moins coûteux qu'une jointure spatiale sur 2,3 M carreaux.
COLUMN_MAP = {
    "idcar_200m": "carreau_id",
    "lcog_geo": "lcog_geo",  # code commune INSEE → département natif
    "ind": "ind",  # nombre d'individus (population)
    "men": "men",  # nombre de ménages (→ flag_impute si < 11)
    "ind_65_79": "ind_65_79",
    "ind_80p": "ind_80p",
    "ind_0_3": "ind_0_3",
    "ind_4_5": "ind_4_5",
    # Sensibilité sociale/logement (natif Filosofi, pertinent chaleur) :
    "men_pauv": "men_pauv",  # ménages sous le seuil de pauvreté → taux de pauvreté
    "men_1ind": "men_1ind",  # ménages d'une personne → isolement (surmortalité canicule)
    "log_av45": "log_av45",  # logements construits avant 1945 → bâti ancien mal isolé (surchauffe)
    "log_45_70": "log_45_70",
    "log_70_90": "log_70_90",
    "log_ap90": "log_ap90",
    # Densif vague A (natif Filosofi) : structure du ménage et du parc de logements.
    "men_coll": "men_coll",  # ménages en habitat collectif → surchauffe urbaine (étages, inertie)
    "men_5ind": "men_5ind",  # grands ménages (5+) → surpeuplement, pas de pièce refuge fraîche
    "men_fmp": "men_fmp",  # familles monoparentales → cumul précarité + enfants + adulte seul
    "men_prop": "men_prop",  # propriétaires → peuvent investir dans l'adaptation (capacité)
    "log_soc": "log_soc",  # logements sociaux → parc précaire + bâti 45-70 mal isolé
    # Couches d'exploration (visualisation/filtre, hors indice) : grand âge, niveau de vie, confort.
    "ind_snv": "ind_snv",  # somme des niveaux de vie → niveau de vie moyen (€) = ind_snv/ind
    "men_surf": "men_surf",  # surface cumulée des logements → surface par personne (m²)
    "men_mais": "men_mais",  # maisons individuelles (vs habitat collectif)
}
REQUIRED = ("carreau_id", "ind", "men")


def ensure_raw(url: str = SOURCE_URL, raw_dir: Path = RAW_DIR) -> Path:
    """Garantit la présence du gpkg métropole. Idempotent. Retourne son chemin.

    Ordre de résolution (S3 = base de vérité, local = jetable) :
    1. présent en local → l'utiliser ;
    2. présent sur S3 (`vulnclim/raw/filosofi/`) → le rapatrier (copie interne rapide) ;
    3. sinon, télécharger la source officielle INSEE (`.zip` → `.7z` → gpkg met + DROM), puis
       repousser le gpkg métropole sur S3 pour les environnements suivants.
    """
    raw_dir.mkdir(parents=True, exist_ok=True)
    existing = sorted(raw_dir.glob(GPKG_GLOB))
    if existing:
        return existing[0]

    if storage.pull(S3_GPKG, raw_dir / GPKG_NAME):
        return raw_dir / GPKG_NAME

    zip_path = raw_dir / "filosofi_gpkg.zip"
    if not zip_path.exists():
        subprocess.run(
            ["curl", "-sSL", "--max-time", "1800", "-o", str(zip_path), url],
            check=True,
        )
    subprocess.run(["unzip", "-o", str(zip_path), "-d", str(raw_dir)], check=True)
    for seven in raw_dir.glob("*.7z"):
        import py7zr  # dépendance ne servant qu'à l'extraction du dépôt INSEE

        with py7zr.SevenZipFile(seven, "r") as archive:
            archive.extractall(str(raw_dir))
    found = sorted(raw_dir.glob(GPKG_GLOB))
    if not found:
        raise FileNotFoundError(f"Aucun gpkg métropole ({GPKG_GLOB}) extrait dans {raw_dir}")
    storage.push(found[0], S3_GPKG)  # alimente la base de vérité S3 (best-effort)
    return found[0]


def _normalize(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Ramène les colonnes source (casse variable) au schéma normalisé minuscule.

    Fonction pure (testable sans réseau) : renomme, ne garde que l'utile, vérifie les colonnes
    requises. Les colonnes d'âge absentes d'un millésime sont tolérées (remplies à 0).
    """
    lower = {c: c.lower() for c in gdf.columns if c != gdf.geometry.name}
    gdf = gdf.rename(columns=lower)
    keep_geom = gdf.geometry.name
    renamed = gdf.rename(columns=COLUMN_MAP)
    cols = [c for c in COLUMN_MAP.values() if c in renamed.columns]
    for req in REQUIRED:
        if req not in renamed.columns:
            raise KeyError(f"Colonne requise absente du source Filosofi : {req}")
    out = renamed[[keep_geom, *cols]].copy()
    out = out.set_geometry(keep_geom)
    for age in ("ind_65_79", "ind_80p", "ind_0_3", "ind_4_5"):
        if age not in out.columns:
            out[age] = 0.0
    return out


def read_carreaux(
    bbox: tuple[float, float, float, float] | None = None,
    gpkg_path: Path | None = None,
) -> gpd.GeoDataFrame:
    """Lit les carreaux normalisés, optionnellement restreints à une emprise (filtre spatial GDAL).

    `bbox` est exprimée dans le CRS du fichier (EPSG:2154). Passer la bbox d'un département borne
    la lecture à ce département — jamais 2,3 M carreaux en mémoire.
    """
    path = Path(gpkg_path) if gpkg_path is not None else ensure_raw()
    gdf = gpd.read_file(path, bbox=bbox)
    return _normalize(gdf)


def journal_millesime(interim_dir: Path = INTERIM_DIR, millesime: str = MILLESIME) -> Path:
    """Journalise le millésime consommé (règle 6). Retourne le chemin du sidecar JSON."""
    interim_dir.mkdir(parents=True, exist_ok=True)
    out = interim_dir / "millesime.json"
    out.write_text(json.dumps({"source": "filosofi_200m", "millesime": millesime}, indent=2))
    return out
