"""Connecteur DRIAS — **dépôt manuel** (cf. .claude/rules/ingestion.md, CLAUDE.md règle 8).

NE TÉLÉCHARGE PAS depuis Météo-France : accès par compte + commande, pas d'API REST publique.
Le pipeline lit un **jeu figé** (millésime **TRACC-2023**, ensemble multi-membres) déposé à la
main sous `data/raw/drias/` — et, base de vérité oblige (règle 11), sur `s3://…/vulnclim/raw/drias/`.
Ce connecteur **valide** le dépôt (présence + millésime), **rapatrie** depuis S3 si besoin, et
**lit** un indicateur de forte chaleur (export texte DRIAS, points SAFRAN ~8 km, WGS84).

Format d'export DRIAS observé (« Données par point ») : en-tête en lignes `#` (Experience,
Modele, Indices, format des colonnes), puis lignes `;`-séparées
`Point;Latitude;Longitude;Niveau;<indices…>;`. Un fichier = un **membre** (modèle) ; le
**niveau de réchauffement** (`GWL20` = Monde +2 °C = **France +2,7 °C**) sélectionne l'horizon.

La **descente d'échelle** vers le carreau (valeur de la maille recouvrante, « brute », sans
dasymétrique ni LST — Phase 3) vit dans `hazard.build`. Ici : validation + lecture normalisée.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from ingestion import storage

DRIAS_DIR = Path("data/raw/drias")
S3_DRIAS = "raw/drias"
EXPECTED_MILLESIME = "TRACC2023"  # comparé sans tiret ni casse ("TRACC-2023" accepté)
EXPECTED_MEMBRES = 17  # cible Phase 2 ; la Phase 0 tourne avec 1 membre (non bloquant)
# Niveau de réchauffement DRIAS → horizon TRACC France. GWL20 (Monde +2 °C) = France +2,7 °C.
HORIZON_TO_NIVEAU = {2.7: "GWL20"}
INDICATEUR_DEFAUT = "NORTX35D_yr"  # nombre de jours Tx ≥ 35 °C (forte chaleur, Phase 0)


def _norm(s: str) -> str:
    return s.replace("-", "").strip().upper()


def parse_header(path: Path) -> dict:
    """Extrait les métadonnées d'en-tête d'un export DRIAS (fonction pure, lit le fichier).

    Retourne `experience` (millésime), `modele` (membre) et `columns` (noms des colonnes).
    """
    experience = modele = None
    columns: list[str] = []
    with open(path, encoding="latin-1") as f:
        for line in f:
            if not line.startswith("#"):
                break
            body = line.lstrip("#").strip()
            if body.startswith("Experience"):
                experience = body.split(":", 1)[1].strip()
            elif body.startswith("Modele"):
                modele = body.split(":", 1)[1].strip()
            elif body.startswith("Point;"):
                columns = [c for c in body.split(";") if c != ""]
    if not columns:
        raise ValueError(f"En-tête DRIAS illisible (colonnes absentes) : {path}")
    return {"experience": experience, "modele": modele, "columns": columns}


def read_points(
    path: Path, indicateur: str = INDICATEUR_DEFAUT, niveau: str = "GWL20"
) -> pd.DataFrame:
    """Lit les points SAFRAN d'un export DRIAS pour un indicateur + niveau de réchauffement.

    Retourne `[point, lat, lon, valeur]` (valeur = l'indicateur demandé), filtré sur `niveau`.
    """
    header = parse_header(path)
    cols = header["columns"]
    if indicateur not in cols:
        raise KeyError(f"Indicateur {indicateur} absent de {path} (dispo : {cols})")
    # Lignes de données `;`-séparées, `;` final → colonne vide à ignorer.
    df = pd.read_csv(
        path, sep=";", comment="#", header=None, names=[*cols, "_trailing"], encoding="latin-1"
    )
    df = df[df["Niveau"] == niveau]
    out = pd.DataFrame(
        {
            "point": df["Point"].to_numpy(),
            "lat": df["Latitude"].astype(float).to_numpy(),
            "lon": df["Longitude"].astype(float).to_numpy(),
            "valeur": df[indicateur].astype(float).to_numpy(),
        }
    )
    if out.empty:
        raise ValueError(f"Aucun point au niveau {niveau} dans {path}")
    return out.reset_index(drop=True)


def ensure_drop(drias_dir: Path = DRIAS_DIR) -> Path:
    """Garantit la présence du dépôt DRIAS en local (rapatrie de S3 si absent). NE télécharge PAS.

    Rapatrie depuis la base de vérité S3 (`vulnclim/raw/drias/`) si le local est vide (règle 11) ;
    n'attaque jamais Météo-France (règle 8). Retourne le dossier du dépôt.
    """
    drias_dir = Path(drias_dir)
    drias_dir.mkdir(parents=True, exist_ok=True)
    if not any(drias_dir.glob("*.txt")):
        storage.mirror_down(S3_DRIAS, drias_dir)
    return drias_dir


def validate_drop(drias_dir: Path = DRIAS_DIR) -> dict:
    """Valide le dépôt manuel DRIAS : présence + millésime attendu. Retourne un récapitulatif.

    Vérifie chaque fichier (millésime `TRACC-2023`) et recense les membres. N'exige PAS les 17
    membres en Phase 0 (1 membre suffit à prouver la piste réelle) mais le signale.
    """
    drias_dir = ensure_drop(drias_dir)
    membres = []
    fichiers = []
    for f in sorted(drias_dir.glob("*.txt")):
        try:
            h = parse_header(f)  # un export DRIAS a toujours l'en-tête des colonnes `Point;…`
        except ValueError:
            continue  # fichier `.txt` non-DRIAS (note, doc) → ignoré
        if _norm(h["experience"] or "") != _norm(EXPECTED_MILLESIME):
            raise ValueError(
                f"Millésime DRIAS inattendu dans {f.name} : {h['experience']!r} "
                f"(attendu {EXPECTED_MILLESIME})"
            )
        membres.append(h["modele"])
        fichiers.append(f)
    if not fichiers:
        raise FileNotFoundError(
            f"Dépôt DRIAS vide ({drias_dir}) — déposer le jeu TRACC-2023 (règle 8), "
            f"local ou sur S3 {storage.S3_BASE}/{S3_DRIAS}/"
        )
    complet = len(membres) >= EXPECTED_MEMBRES
    return {
        "millesime": EXPECTED_MILLESIME,
        "membres": membres,
        "n_membres": len(membres),
        "complet_17": complet,
        "fichiers": [str(f) for f in fichiers],
    }
