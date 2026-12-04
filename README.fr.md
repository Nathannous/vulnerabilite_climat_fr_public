# Cartographie fine de la vulnérabilité climatique — France

Pipeline de production d'une carte **infra-communale (carreau 200 m)** de la vulnérabilité
au changement climatique sur la **France métropolitaine + Corse**, à partir de données
publiques, en traitant le climat futur comme une **distribution** (ensemble de 17 membres).

- Cadrage complet, catalogue de sources et modalités d'accès : **[`docs/PROJECT.md`](docs/PROJECT.md)**
- Règles de travail : **[`CLAUDE.md`](CLAUDE.md)**

## Dépôt de travail et version publique

Le projet est développé dans un dépôt de travail privé ; la version publique en est un
instantané, sans historique ni CI. Dans le dépôt de travail, chaque changement passe par une PR
avec une CI bloquante (`ruff`, `pytest` + couverture, scan de secrets `gitleaks`, scan de
vulnérabilités `trivy`), puis un déploiement GitOps en recette (image `ghcr.io`, ArgoCD). Le
fonctionnement de la CI est décrit dans [`docs/DEPLOY-CONTRACT.md`](docs/DEPLOY-CONTRACT.md) §6.

## Démarrage

```bash
uv sync --extra dev        # installe l'environnement
make help                  # liste les cibles du pipeline
```

## Pipeline

Le national se calcule **par département** puis se recolle. Chaque étape est idempotente
et rejouable. Voir `docs/PROJECT.md` §11 (architecture) et §13 (plan par phases).

```
make grid       # grille 200 m nationale, partitionnée par département
make hazard     # aléa chaleur DRIAS par membre → table longue
make indics     # indicateurs statiques (exposition / sensibilité / capacité)
make index      # composition de l'indice + quantiles inter-membres
make export     # PMTiles (niveau + robustesse)
```

## Docker (exécution reproductible)

Le pipeline est dockerisé pour garantir la reproductibilité : dépendances Python figées
via `uv.lock` (`--frozen`) et `tippecanoe` compilé à une version épinglée.

```bash
docker compose build                                   # construit l'image
docker compose run --rm pipeline make test             # tests dans le conteneur
docker compose run --rm pipeline make grid DEP=31      # une étape du pipeline
```

`data/` (git-ignoré, où l'on dépose DRIAS et où sont écrites les sorties) est monté depuis
l'hôte ; le code et les configs sont figés dans l'image. Équivalents `make` : `docker-build`,
`docker-shell`, `docker-test`.

## Structure

Voir `CLAUDE.md` § « Structure du dépôt ».

- `config/` — `sources.yaml` (catalogue) + `weights.yaml` (pondérations explicites)
- `data/` — git-ignoré ; DRIAS déposé à la main dans `data/raw/drias/`
- `src/` — un sous-module par étape (grid, ingestion, hazard, zonal, index, export)
