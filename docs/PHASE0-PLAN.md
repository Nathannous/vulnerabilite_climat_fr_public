# Plan Phase 0 — socle & squelette national (optimisé)

> Plan d'exécution validé pour la Phase 0 du pipeline. Source de vérité du cadrage :
> `docs/PROJECT.md` §13. À exécuter de préférence dans une **session fraîche** (contexte réduit,
> coût minimal) qui lit ce plan + la skill `autonomous-orchestration`.

## Context

Objectif Phase 0 (docs/PROJECT.md §13) : **valider la plomberie, pas la pertinence** — monter le
tuyau complet grille → aléa → sensibilité → indice → carte. État de départ : squelette pur, tous les
`src/*/build.py` sont des stubs `NotImplementedError`, `data/` vide.

Ce plan optimise l'exécution pour : **coût minimal** (LLM hors de la boucle du fan-out), **reproductibilité**,
et surtout **ne pas être bloqué par le dépôt DRIAS** (règle 8 : téléchargement manuel, `data/raw/drias/`
est vide et DRIAS **pas encore téléchargé**).

Décisions actées :
- **1 département d'abord** (prouver le bout-en-bout), **puis fan-out** sur les 96 via `orchestrate.sh`.
- **Deux sorties** dès la Phase 0 (niveau + robustesse *dégénérée*), pour valider la plomberie d'export.
- DRIAS indisponible → **découplage par aléa synthétique** (fixture de plomberie étiquetée), le vrai
  DRIAS remplace ensuite l'aléa comme une simple « couche » (règle 2).

## Approche — deux pistes

### Piste A — tout ce qui ne dépend PAS de DRIAS (débloqué)

Prouver le tuyau bout-en-bout sur **1 petit département** (défaut `09`), avec un aléa synthétique.

1. **Connecteurs d'ingestion scriptables** (`src/ingestion/`, cf. `.claude/rules/ingestion.md`) :
   - `filosofi.py` — télécharge Filosofi carroyé 200 m (INSEE/data.gouv, open), extrait par carreau :
     `pop`, `part_75plus`, `flag_impute` (< 11 ménages). Sortie `data/interim/` Parquet partitionné
     par département. **Journaliser le millésime.**
   - `admin_express.py` — télécharge Admin Express (IGN, `data.geopf.fr`), polygones départements,
     pour assigner `dep` aux carreaux (partition).
2. **`src/grid/build.py`** → `grille_carreau` : géométrie des carreaux (Filosofi carroyé, carreaux
   **peuplés**), `carreau_id`, `dep` (jointure spatiale **DuckDB-spatial** avec Admin Express),
   `pop`, `flag_impute`. Sortie **GeoParquet partitionné par `dep`** (out-of-core, pas geopandas en
   mémoire sur 2,3 M carreaux).
3. **`src/zonal/build.py`** → `carreau_indics` : indicateurs natifs Filosofi (`part_75plus` =
   sensibilité, `population` = exposition). Sans dimension membre.
4. **`src/hazard/build.py`** — mode `--synthetic` : peuple `alea_membre` (**table longue, dimension
   `membre` présente, 1 valeur**) avec un aléa placeholder **clairement étiqueté** (ex.
   `alea="chaleur_SYNTH"`). Partition Parquet `dep/alea/horizon`. Fixture de plomberie, jamais livrée.
5. **`src/index/build.py`** → `vulnerabilite_resultat` : normalisation min-max [0,1] par indicateur,
   composition par bloc via `config/weights.yaml` (capacité négative via `sens`), **quantiles DuckDB
   « par membre »** (dégénéré à 1 : médiane=P10=P90), `accord_inter_membres` (=100 % en Phase 0).
   Sous-indices par bloc séparés (règle 5). **Member-aware dès maintenant** → Phase 2 = données, pas code.
6. **`src/export/tiles.py`** → **deux couches PMTiles** (niveau + robustesse) via `tippecanoe` (Docker)
   + rendu carte. Sorties `data/processed/`, étiquetées `SYNTHETIC` tant que l'aléa l'est.

**Livrable Piste A** : carte 1-département bout-en-bout (étiquetée synthétique) → plomberie prouvée.

### Piste B — vrai aléa DRIAS (quand le dépôt est là)

7. **`src/ingestion/drias.py`** — `validate_drop` (présence + millésime `TRACC-2023`, 17 membres),
   puis lecture NetCDF (xarray) de l'indicateur forte chaleur à **+2,7 °C, 1 membre** ; **descente
   « brute »** (valeur de la maille ~8 km recouvrante, **sans** dasymétrique ni LST). Remplace l'aléa
   synthétique dans `alea_membre`.
8. Re-run 1 département → **vraie carte Phase 0** (swap de couche, reste du tuyau inchangé).

### Fan-out national

9. Après validation 1 département (synthétique puis réel) : **`orchestrate.sh`** déroule les 96 —
   `UNITS="<depts>" CMD='make all DEP="$UNIT" HORIZON=2.7' CHECKPOINT='…' FAIL_FAST=1 NOTIFY=…/notify.sh`.
   LLM **hors de la boucle** → coût ~nul. Recollage national + tuiles nationales.

## Fichiers à modifier / créer

- `src/{grid,zonal,hazard,index}/build.py`, `src/export/tiles.py` (stubs → implémentés).
- `src/ingestion/filosofi.py`, `src/ingestion/admin_express.py` (nouveaux), `src/ingestion/drias.py`
  (validateur + lecture NetCDF, piste B).
- `Makefile` : passer `--synthetic` à `hazard` quand `SYNTHETIC=1`.
- `tests/` : au-delà du smoke, tests par étape sur **micro-fixture** (quelques carreaux).
- `config/sources.yaml` : compléter millésimes Filosofi/Admin Express une fois connus.

## Réutilisation

- **`orchestrate.sh`** (skill `autonomous-orchestration`, dans `onyxia_claude`) pour le fan-out.
- **`notify.sh`** pour pinguer début/fin/échec.
- **DuckDB** (deps) pour partition spatiale + quantiles ; **GeoParquet** intermédiaire.
- `weights.yaml`/`sources.yaml`, cibles Makefile câblées, tippecanoe (Docker).

## Orchestration & coût (run autonome)

- Le LLM **écrit + prouve sur 1 département** (partie chère) ; le **fan-out 96 est du Make
  déterministe** (near-zero LLM). Modèle fort pour l'écriture, mécanique pour le déroulé.
- **Gouvernance** : une couche = **une PR** (règle 2, porte 1) → l'agent ouvre les PR, l'humain merge.
  Séquence : (1) connecteurs+grille, (2) indicateurs Filosofi, (3) index+export plomberie (aléa
  synthétique → carte), (4) ingestion DRIAS réelle. Chaque PR testée avant la suivante.
- Idempotence/checkpoints via `orchestrate.sh`.

## Vérification (bout-en-bout)

1. **1 département, synthétique** : `make grid DEP=09 && make indics DEP=09 && make hazard DEP=09 SYNTHETIC=1 && make index DEP=09 && make export` → `data/processed/…SYNTHETIC…` (PMTiles niveau + robustesse) + carte visualisable (QGIS / pmtiles local).
2. **Tests** verts (smoke + tests par étape sur micro-fixture).
3. **1 département, DRIAS réel** (après dépôt) : même chaîne sans `SYNTHETIC` → vraie carte Phase 0.
4. **Fan-out** : `orchestrate.sh` sur les 96, un commit/checkpoint par département, notif Discord.
5. **Millésimes** journalisés (règle 6 / §15).

## Hors périmètre Phase 0

17 membres (Phase 1/2), dasymétrique + LST (Phase 1/3), autres indicateurs/blocs, back-test
(Phase 4), DROM/autres aléas (Phase 5). Dimension `membre` + quantiles **codés member-aware** dès
maintenant pour éviter toute refonte.
