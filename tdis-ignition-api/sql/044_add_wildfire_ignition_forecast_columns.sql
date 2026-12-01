-- Wildfire ignition: HRRR forecast runs from the Rev3 BIT model (24-hour and 48-hour products, H3 resolution 5).
-- The scoring job (tdis-ignition-api/forecast_job.py) builds the weather inputs itself from NOAA HRRR, scores every
-- Texas res-5 hexagon and writes them to wildfire_ignition_hexes (res 5 = the hexagon, res 4 = its parents); such
-- runs have no wildfire_ignition_cells rows. Older uploaded-feature runs (res 8) are left as they are.
-- Adds columns only; nothing existing is altered or dropped. See docs/WILDFIRE_IGNITION_SCHEMA.md.

ALTER TABLE wildfire_ignition_runs
    ADD COLUMN IF NOT EXISTS product     TEXT CHECK (product IN ('24h', '48h')), -- Forecast product; NULL for uploaded-feature runs
    ADD COLUMN IF NOT EXISTS hrrr_cycle  TIMESTAMPTZ,                     -- HRRR run that supplied the fire-day weather (12Z for 24h, 00Z for 48h)
    ADD COLUMN IF NOT EXISTS resolution  SMALLINT NOT NULL DEFAULT 8,     -- Finest H3 resolution stored for the run (5 for forecast runs, 8 for uploads)
    ADD COLUMN IF NOT EXISTS thresholds  JSONB,                           -- Raw-score risk-band thresholds used for this run (chosen on validation)
    ADD COLUMN IF NOT EXISTS degraded    TEXT;                            -- Why the run used fallback inputs (e.g. stale drought map); NULL when complete

ALTER TABLE wildfire_ignition_hexes
    ADD COLUMN IF NOT EXISTS raw_probability REAL,                        -- Mean raw model score (risk bands apply to this)
    ADD COLUMN IF NOT EXISTS n_east_central  INTEGER;                     -- Res-5 hexagons in East/central Texas, where the model ranks fires less well

-- The map picks, per prediction date, the freshest product (24h before 48h)
CREATE INDEX IF NOT EXISTS idx_wildfire_ignition_runs_date_product
    ON wildfire_ignition_runs (for_date, product, generated_at DESC) WHERE status = 'ok';

UPDATE data_sources
SET data_source_description = 'TDIS Ignition Rev3 BIT XGBoost model: daily 24-hour and 48-hour wildfire ignition probability '
                              'for Texas H3 resolution-5 hexagons from NOAA HRRR forecasts'
WHERE data_source = 'Wildfire Ignition Model';
