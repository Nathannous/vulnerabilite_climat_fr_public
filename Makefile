# Pipeline de vulnérabilité climatique — cibles par étape.
# Le national se calcule par département (DEP), puis se recolle.
# Chaque étape est idempotente et rejouable. Voir docs/PROJECT.md §11 & §13.

PYTHON := uv run python
DEP ?= all          # département cible (ex. DEP=31) ou "all"
HORIZON ?= 2.7      # niveau TRACC (+2,7 °C par défaut)
SYNTHETIC ?=        # SYNTHETIC=1 → aléa placeholder Phase 0 (au lieu de DRIAS réel)
MEMBERS ?= 1        # nb de membres (1 en Phase 0, 17 à partir de la Phase 2)

# Passe --synthetic à hazard quand SYNTHETIC=1 (découplage du dépôt manuel DRIAS).
HAZARD_FLAGS := --members $(MEMBERS)
ifeq ($(SYNTHETIC),1)
HAZARD_FLAGS += --synthetic
endif

.DEFAULT_GOAL := help

.PHONY: help setup lint test grid hazard indics index export all clean \
        docker-build docker-shell docker-test

help:  ## Affiche cette aide
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

setup:  ## Installe l'environnement (uv)
	uv sync --extra dev

lint:  ## Lint + format (ruff)
	uv run ruff check .
	uv run ruff format --check .

test:  ## Lance les tests (pytest)
	uv run pytest

grid:  ## Grille 200 m nationale, partitionnée par département
	$(PYTHON) -m grid.build --dep $(DEP)

hazard:  ## Aléa chaleur par membre → table longue (SYNTHETIC=1 pour le placeholder Phase 0)
	$(PYTHON) -m hazard.build --dep $(DEP) --horizon $(HORIZON) $(HAZARD_FLAGS)

indics:  ## Indicateurs statiques (exposition / sensibilité / capacité)
	$(PYTHON) -m zonal.build --dep $(DEP)

index:  ## Composition de l'indice + quantiles inter-membres + robustesse
	$(PYTHON) -m index.build --dep $(DEP) --horizon $(HORIZON)

export:  ## Tuiles PMTiles (fallback offline ; couche unique carreaux)
	$(PYTHON) -m export.tiles --horizon $(HORIZON)

communes:  ## Géométries communes (Admin Express WFS) → communes.parquet (make communes DEP="09 31")
	$(PYTHON) -c "from ingestion import admin_express as a; a.build_communes('$(DEP)'.split())"

iris:  ## Géométries IRIS (IGN WFS) → iris.parquet (make iris DEP="09 31")
	$(PYTHON) -c "from ingestion import admin_express as a; a.build_iris('$(DEP)'.split())"

aggregate:  ## Agrégats LOD région/dép/commune (moyennes pondérées pop) depuis le national servi
	$(PYTHON) -m aggregate.build

load:  ## Charge les carreaux d'un dép dans PostGIS pour Martin/MVT (make load DEP=XX ; applique le DDL)
	$(PYTHON) -m serve.postgis --dep $(DEP) --ddl

load-aggregates:  ## Charge les niveaux agrégés LOD (région/dép/commune) dans PostGIS
	$(PYTHON) -m serve.postgis --aggregates --ddl

serve:  ## Lève la stack de service PostGIS + Martin (docker compose)
	docker compose -f compose.serve.yaml up

all: grid hazard indics index export  ## Chaîne bout-en-bout (batch ; `make load` pour le service)

clean:  ## Supprime les sorties intermédiaires (garde data/raw)
	rm -rf data/interim/* data/processed/*

docker-build:  ## Construit l'image reproductible (uv.lock figé + tippecanoe)
	docker build -t vulnclim:latest .

docker-shell:  ## Ouvre un shell dans le conteneur (data/ montée)
	docker run --rm -it --entrypoint bash -v "$(PWD)/data:/app/data" vulnclim:latest

docker-test:  ## Lance les tests dans le conteneur
	docker run --rm -v "$(PWD)/data:/app/data" vulnclim:latest test
