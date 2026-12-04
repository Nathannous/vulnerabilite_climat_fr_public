"""Connecteur OCS GE (IGN) — occupation du sol grande échelle, source scriptable, open (Etalab).

Alimente le bloc **capacité d'adaptation** : part **végétalisée** (rafraîchit) et part
**imperméable** (aggrave l'îlot de chaleur) par carreau. Modèle v2-0 CNIG « 2 dimensions »
(couverture `code_cs` / usage `code_us`).

Accès : **pas de WFS national** → téléchargement **par département** via le flux Atom
Géoplateforme (`data.geopf.fr/telechargement/resource/OCSGE`). On prend la plus récente édition
**v2-0 GPKG** du département (millésime variable selon le dép). Fichier volumineux (7z ~100+ Mo) →
S3 = base de vérité (règle 11) : on lit S3 d'abord, on ne re-télécharge qu'en dernier recours.

Nomenclature couverture (CNIG) → 3 classes :
- **imperméable** : `CS1.1.*` (bâti + revêtements imperméables) ;
- **végétalisé** : `CS2.1.*` (végétation ligneuse) + `CS2.2.1` (formations herbacées) ;
- **autre** : minéral perméable (`CS1.2.*`), eau/roche, etc.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import geopandas as gpd

from ingestion import storage

FEED = "https://data.geopf.fr/telechargement/resource/OCSGE"
DOWNLOAD = "https://data.geopf.fr/telechargement/download/OCSGE"
FEED_PAGES = 45  # pagecount observé du flux Atom
# Dossier du brut OCS GE, configurable : en run parallèle on le pointe sur un disque large (/tmp)
# pour ne pas saturer le petit volume de travail (téléchargements ~0,3–1 Go par département).
RAW_DIR = Path(os.environ.get("VULNCLIM_OCSGE_RAW", "data/raw/ocsge"))
GPKG_NAME = "OCCUPATION_SOL.gpkg"
# Cache fichier de la liste des éditions v2-0 GPKG : le flux Atom (45 pages) n'est parcouru
# qu'une fois, partagé entre les processus (utile pour le déroulé national, un process par dép).
EDITIONS_CACHE = Path("data/interim/ocsge/editions.txt")
_EDITION_RE = re.compile(r"OCS-GE_2-0__GPKG_LAMB93_D[0-9A-Z]{3}_\d{4}-\d\d-\d\d")


def classe_couverture(code_cs: str) -> str:
    """Classe une couverture CNIG (`code_cs`) en classe fine (fonction pure).

    Partition (nomenclature CNIG OCS GE v2-0, couverture du sol `code_cs`) :
    - `impermeable` : `CS1.1.*` (bâti + surfaces anthropisées revêtues) — aggrave l'îlot ;
    - `arboree`     : `CS2.1.1.*` (peuplements feuillus/conifères/mixtes) — ombre + ET, rafraîchit ;
    - `vegetal_bas` : reste de la végétation (`CS2.1.2/3` ligneux bas, `CS2.2.1` herbacées) ;
    - `eau`         : `CS1.2.2` (surfaces d'eau) — fraîcheur locale ;
    - `autre`       : sols nus, névés, matériaux composites hors bâti, etc.
    `part_vegetal` (héritée) = `arboree` + `vegetal_bas` ; `part_arboree` ⊂ `part_vegetal`.
    """
    code = (code_cs or "").strip()
    if code.startswith("CS1.1"):
        return "impermeable"
    if code.startswith("CS2.1.1"):
        return "arboree"
    if code.startswith("CS2.1") or code == "CS2.2.1":
        return "vegetal_bas"
    if code == "CS1.2.2":
        return "eau"
    return "autre"


def _dep_token(dep: str) -> str:
    """Code département → jeton de nom de fichier OCS GE (`09`→`D009`, `2A`→`D02A`)."""
    return "D" + dep.zfill(3)


def _all_editions(cache: Path = EDITIONS_CACHE) -> list[str]:
    """Liste des éditions v2-0 GPKG du flux Atom (les 45 pages), mise en cache fichier."""
    if cache.exists():
        return cache.read_text().split()
    eds: list[str] = []
    for page in range(1, FEED_PAGES + 1):
        out = subprocess.run(
            ["curl", "-sS", "--max-time", "30", f"{FEED}?page={page}"],
            capture_output=True,
            text=True,
        )
        eds += _EDITION_RE.findall(out.stdout)
    eds = sorted(set(eds))
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text("\n".join(eds))
    return eds


def resolve_edition(dep: str) -> str:
    """Plus récente édition **v2-0 GPKG « pleine »** du département (exclut les couches DIFF)."""
    token = _dep_token(dep)
    pat = re.compile(rf"OCS-GE_2-0__GPKG_LAMB93_{token}_(\d{{4}})-\d\d-\d\d")
    best: tuple[int, str] | None = None
    for ed in _all_editions():
        m = pat.fullmatch(ed)
        if m and (best is None or int(m.group(1)) > best[0]):
            best = (int(m.group(1)), ed)
    if best is None:
        raise FileNotFoundError(f"Aucune édition OCS GE v2-0 GPKG pour le département {dep}")
    return best[1]


def ensure_raw(dep: str, raw_dir: Path = RAW_DIR) -> Path:
    """Garantit le GPKG OCCUPATION_SOL du département en local. Idempotent. Retourne son chemin.

    Ordre (S3 = vérité) : local → S3 (`raw/ocsge/<dep>/`) → téléchargement officiel (Atom) puis
    repush S3. L'archive 7z IGN est imbriquée ; on n'extrait/garde que le GPKG couverture.
    """
    dep_dir = Path(raw_dir) / dep
    dep_dir.mkdir(parents=True, exist_ok=True)
    local = dep_dir / GPKG_NAME
    if local.exists():
        return local
    if storage.pull(f"raw/ocsge/{dep}/{GPKG_NAME}", local):
        return local

    edition = resolve_edition(dep)
    archive = dep_dir / f"{edition}.7z"
    if not archive.exists():
        subprocess.run(
            [
                "curl",
                "-sSL",
                "--max-time",
                "1200",
                "-o",
                str(archive),
                f"{DOWNLOAD}/{edition}/{edition}.7z",
            ],
            check=True,
        )
    import py7zr

    with py7zr.SevenZipFile(archive, "r") as z:
        wanted = [n for n in z.getnames() if n.endswith(GPKG_NAME)]
        z.extract(path=str(dep_dir), targets=wanted)
    found = next(dep_dir.rglob(GPKG_NAME), None)
    if found is None:
        raise FileNotFoundError(f"{GPKG_NAME} introuvable dans l'archive OCS GE {edition}")
    if found != local:
        found.replace(local)
    storage.push(local, f"raw/ocsge/{dep}/{GPKG_NAME}")  # base de vérité S3 (best-effort)
    return local


def read_couverture(dep: str, gpkg_path: Path | None = None) -> gpd.GeoDataFrame:
    """Lit la couverture OCS GE du département et ajoute la colonne `classe`."""
    path = Path(gpkg_path) if gpkg_path is not None else ensure_raw(dep)
    gdf = gpd.read_file(path, layer="OCCUPATION_SOL")
    if gdf.geometry.name != "geometry":
        gdf = gdf.rename_geometry("geometry")
    gdf["classe"] = gdf["code_cs"].map(classe_couverture)
    return gdf[["classe", "geometry"]]
