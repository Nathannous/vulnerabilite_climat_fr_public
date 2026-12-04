# syntax=docker/dockerfile:1
#
# Image reproductible du pipeline de vulnérabilité climatique.
# Multi-stage : (1) compilation de tippecanoe (export PMTiles, non pip-installable),
#               (2) runtime Python + uv installant les deps depuis uv.lock (--frozen).
# La reproductibilité tient au lockfile figé + aux versions épinglées ci-dessous.

########## Stage 1 — build de tippecanoe ##########
FROM debian:bookworm-slim AS tippecanoe-builder

ARG TIPPECANOE_REF=2.79.0
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential git ca-certificates libsqlite3-dev zlib1g-dev \
    && rm -rf /var/lib/apt/lists/*
RUN git clone --depth 1 --branch "${TIPPECANOE_REF}" \
        https://github.com/felt/tippecanoe.git /src \
    && make -C /src -j"$(nproc)" \
    && make -C /src install PREFIX=/usr/local

########## Stage 2 — runtime Python + uv ##########
FROM python:3.12-slim-bookworm AS runtime

# uv épinglé (même série que l'hôte de développement)
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /uvx /bin/

ENV UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PYTHON_DOWNLOADS=never \
    VIRTUAL_ENV=/app/.venv \
    PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1

# make (Makefile) + libs runtime : sqlite3 (tippecanoe), expat (wheels géo/NetCDF),
# postgresql-client (psql : `make load` applique le DDL/fonction MVT dans PostGIS).
RUN apt-get update && apt-get install -y --no-install-recommends \
        make libsqlite3-0 libexpat1 postgresql-client \
    && rm -rf /var/lib/apt/lists/*

# binaires tippecanoe depuis le stage de build
COPY --from=tippecanoe-builder /usr/local/bin/tippecanoe /usr/local/bin/tile-join /usr/local/bin/

WORKDIR /app

# 1) dépendances seules — couche cachée tant que pyproject.toml / uv.lock ne bougent pas
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --extra dev --no-install-project

# 2) code + config, puis build du paquet projet
COPY src ./src
COPY config ./config
COPY Makefile ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --extra dev

# data/ est git-ignoré et rempli à la main (DRIAS) → monté en volume, pas copié
VOLUME ["/app/data"]

# Profil PSS "restricted" du namespace Onyxia : le conteneur tourne en NON-ROOT (uid 1000, cf.
# le securityContext du CronJob GitOps). On crée l'utilisateur et on lui donne /app ; le volume
# data/ (emptyDir + fsGroup 1000) est inscriptible. HOME dédié pour les libs qui l'exigent.
RUN useradd --uid 1000 --create-home --home-dir /home/app app \
    && chown -R 1000:1000 /app
ENV HOME=/home/app
USER 1000

# Le conteneur EST le pipeline : on l'invoque comme `make <cible> DEP=.. HORIZON=..`.
# En K8s, le CronJob passe `args: ["all", "DEP=09"]` ; en local `docker run img all DEP=09`.
# Sans argument → `make help` (usage), jamais une exécution surprise.
ENTRYPOINT ["make"]
CMD ["help"]
