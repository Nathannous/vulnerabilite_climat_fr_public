# RUNBOOK — exécution du pipeline

Commandes et prompts opérationnels. Plan détaillé : **`docs/PHASE0-PLAN.md`**.
Orchestration économe : skill **`autonomous-orchestration`** + `orchestrate.sh` (dans `onyxia_claude`).

---

## Démarrer la Phase 0 dans une session à contexte réduit (recommandé — coût)

Après un **`/clear`** (ou dans une nouvelle session Claude Code, dans `/home/onyxia/work`),
colle ce **kickoff** :

> Lis `docs/PHASE0-PLAN.md` et la skill `autonomous-orchestration`. Exécute **PR1** :
> implémente `src/grid/build.py` + les connecteurs `src/ingestion/filosofi.py` et
> `src/ingestion/admin_express.py`, et prouve le bout-en-bout sur le **département 09** avec
> l'aléa **synthétique** (`hazard --synthetic`). Développe la logique testable sur une
> micro-fixture d'abord, puis branche les vraies données (Filosofi + Admin Express). Ouvre une
> **PR**, **ne merge pas**. Lectures ciblées, une couche = une PR, modèle fort pour écrire.

Pour les PR suivantes, remplace « PR1 … » par la ligne correspondante ci-dessous.

## Séquence de PR (une couche = une PR ; l'agent ouvre, l'humain merge — porte 1)

1. **PR1** — `grid.build` + connecteurs `filosofi.py`/`admin_express.py` (prouver sur dép 09, aléa synthétique)
2. **PR2** — `zonal.build` : indicateurs Filosofi (`part_75plus` = sensibilité, `population` = exposition)
3. **PR3** — `hazard --synthetic` + `index.build` (quantiles DuckDB member-aware) + `export` (2 couches PMTiles) → **carte synthétique bout-en-bout**
4. **PR4** — `drias.py` (validate_drop + lecture NetCDF) → **swap de l'aléa synthétique → réel** (après dépôt DRIAS)

## Vérification bout-en-bout (1 département, aléa synthétique)

```sh
make grid   DEP=09
make indics DEP=09
make hazard DEP=09 SYNTHETIC=1
make index  DEP=09
make export
# → data/processed/…SYNTHETIC… (PMTiles niveau + robustesse) ; visualiser en local :
#   mc cp s3/... ou pmtiles serve, ou QGIS sur le GeoParquet interim
```

## Dépôt DRIAS (quand la commande DRIAS est prête)

- Déposer le(s) NetCDF dans **`data/raw/drias/`** (non gité, règle 8/10).
- Membre Phase 0 : **`ALADIN63_CNRM-CM5`** · indicateur : **`NORTX35D_yr`** (jours Tx ≥ 35 °C) · **+2,7 °C**.
- Renseigner ces valeurs dans `config/sources.yaml`, puis faire **PR4** (piste B) et re-run **sans** `SYNTHETIC` → vraie carte Phase 0.
- Les 16 autres membres : à commander progressivement **avant la Phase 1/2** (passage à l'ensemble).

## Fan-out national (après validation sur 1 département)

```sh
UNITS="$(depts…)" \
CMD='make all DEP="$UNIT" HORIZON=2.7' \
CHECKPOINT='git add -A && git commit -m "run: dép $UNIT"' \
FAIL_FAST=1 TIMEOUT=1800 \
NOTIFY=/home/onyxia/work/.claude-config/notify.sh \
sh .claude-config/skills/autonomous-orchestration/orchestrate.sh
```
→ boucle bornée, un checkpoint par département, reprise idempotente, notif Discord ; **LLM hors de la boucle**.

## Rappels

- **Coût** : lancer l'implémentation en session à contexte réduit ; `/clear` avant un gros chantier.
- **Gouvernance** : l'agent ouvre des PR, **ne merge pas** ; DRIAS = dépôt manuel (règle 8) ; `data/` jamais gité (règle 10).
- **Crons de session** (digest / conso / alerte seuil) : session-only → dire « remets les crons » après un `/clear` si besoin.
