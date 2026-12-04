-- Fonction MVT servie par Martin. Couche MVT **constante `vulnclim`** → le front n'a qu'UNE source :
-- le **serveur route selon le zoom** (LOD) ET **filtre selon les query-params**.
--
-- Routage : z≤6 régions · z≤7 départements · z≤9 communes · z≤11 IRIS · sinon carreaux 200 m.
-- Aux niveaux agrégés on renvoie les **polygones** (déjà pré-simplifiés à la construction, cf.
-- src/aggregate). Au niveau carreau on renvoie les **centres (points)** : le front en fait une
-- surface **heatmap** lissée (au lieu d'une grille de carrés « mosaïque »).
-- **Filtrage serveur national** : chaque indicateur accepte `<col>_min`/`<col>_max` dans la query.
CREATE OR REPLACE FUNCTION vulnclim.lod_tiles(
  z integer, x integer, y integer, query_params json DEFAULT '{}'
)
RETURNS bytea
AS $$
DECLARE
  tbl       text;
  geom_expr text;
  filt      text := '';
  c         text;
  cols text[] := ARRAY['indice_median', 'jours_chaleur', 'pop',
                       'part_65plus', 'part_moins6', 'taux_pauvrete', 'part_menages_isoles',
                       'part_log_avant45', 'part_log_collectif', 'part_grands_menages',
                       'part_fam_mono', 'part_proprietaires', 'part_log_social', 'part_log_45_70',
                       'part_dpe_fg', 'part_vegetal', 'part_impermeable',
                       'part_arboree', 'part_eau', 'dens_etab_fragile',
                       'part_80plus', 'niveau_vie_moyen', 'surf_par_personne', 'part_maisons',
                       'recharge_estivale'];
  result bytea;
BEGIN
  IF    z <= 6  THEN tbl := 'regions';
  ELSIF z <= 7  THEN tbl := 'departements';
  ELSIF z <= 9  THEN tbl := 'communes';
  ELSIF z <= 11 THEN tbl := 'iris';
  ELSE               tbl := 'carreaux';
  END IF;

  -- Niveaux agrégés → polygone (pré-simplifié en base) ; carreau → centre (point) pour la heatmap.
  IF tbl = 'carreaux' THEN geom_expr := 'ST_Centroid(t.geom)'; ELSE geom_expr := 't.geom'; END IF;

  -- Filtres min/max issus des query-params (valeurs brutes). Ignorés si absents.
  FOREACH c IN ARRAY cols LOOP
    IF query_params ->> (c || '_min') IS NOT NULL THEN
      filt := filt || format(' AND t.%I >= %L', c, (query_params ->> (c || '_min'))::float8);
    END IF;
    IF query_params ->> (c || '_max') IS NOT NULL THEN
      filt := filt || format(' AND t.%I <= %L', c, (query_params ->> (c || '_max'))::float8);
    END IF;
  END LOOP;

  EXECUTE format($q$
    WITH bounds AS (
      SELECT ST_TileEnvelope($1, $2, $3) AS merc,
             ST_Transform(ST_TileEnvelope($1, $2, $3), 4326) AS wgs
    ),
    mvtgeom AS (
      SELECT ST_AsMVTGeom(ST_Transform(%s, 3857), b.merc, 4096, 64, true) AS geom,
             t.indice_median, t.jours_chaleur, t.pop,
             t.part_65plus, t.part_moins6, t.taux_pauvrete, t.part_menages_isoles,
             t.part_log_avant45, t.part_log_collectif, t.part_grands_menages, t.part_fam_mono,
             t.part_proprietaires, t.part_log_social, t.part_log_45_70,
             t.part_dpe_fg, t.part_vegetal, t.part_impermeable,
             t.part_arboree, t.part_eau, t.dens_etab_fragile,
             t.part_80plus, t.niveau_vie_moyen, t.surf_par_personne, t.part_maisons,
             t.recharge_estivale
      FROM vulnclim.%I t, bounds b
      WHERE t.geom && b.wgs %s
    )
    SELECT COALESCE(ST_AsMVT(mvtgeom, 'vulnclim'), ''::bytea) FROM mvtgeom
  $q$, geom_expr, tbl, filt)
  USING z, x, y
  INTO result;

  RETURN result;
END;
$$ LANGUAGE plpgsql STABLE PARALLEL SAFE;
