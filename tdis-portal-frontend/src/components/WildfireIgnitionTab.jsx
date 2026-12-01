/**
 * @fileoverview Wildfire Ignition tab — H3 hexagon map of wildfire ignition risk across Texas from the TDIS Ignition
 * Rev3 model (served by tdis-ignition-api). The model scores 2,556 resolution-5 hexagons (~250 km² each) twice a day
 * from NOAA HRRR forecasts: a 24-hour product (tomorrow) and a 48-hour product (the day after).
 *
 * Speed: a whole day is small (2,556 hexagons + 401 resolution-4 parents, ~40 KB gzipped), so every forecast day is
 * downloaded once, in parallel, and turned into GeoJSON once. Both resolutions stay on the map as separate layers that
 * crossfade with zoom, so zooming never fetches or rebuilds anything, and switching days only swaps prebuilt data.
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import mapboxgl from 'mapbox-gl';
import 'mapbox-gl/dist/mapbox-gl.css';
import { MapboxStyleSwitcherControl } from 'mapbox-gl-style-switcher';
import 'mapbox-gl-style-switcher/styles.css';
import { cellToBoundary } from 'h3-js';
import { mapStyles } from '../config/mapStyles';
import { useMapResize } from '../hooks/useMapResize';
import {
  getIgnitionCoverage,
  getIgnitionDates,
  getIgnitionModelInfo,
} from '../services/ignitionService';

mapboxgl.accessToken = import.meta.env.VITE_MAPBOX_TOKEN;

const TEXAS_BOUNDS = [
  [-106.7, 25.8],
  [-93.5, 36.6],
];

// Resolution-4 hexagons (~1,770 km²) zoomed out, the model's resolution-5 hexagons (~250 km²) zoomed in, with a short
// crossfade around SWITCH_ZOOM so the size change is smooth instead of a jump.
const RESOLUTIONS = [4, 5];
const SWITCH_ZOOM = 5.6;
const FADE = 0.35; // zoom levels on each side of SWITCH_ZOOM over which the two layers crossfade
const FILL_OPACITY = 0.7;
const HEX_AREA_KM2 = { 4: 1770, 5: 253 };
const sourceId = (res) => `ignition-r${res}`;
const fillId = (res) => `ignition-r${res}-fill`;
const lineId = (res) => `ignition-r${res}-line`;
const resForZoom = (zoom) => (zoom < SWITCH_ZOOM ? 4 : 5);

// Bands come from the API: forecast runs use raw-score thresholds chosen on validation, so the bands mean
// "how much of Texas is this flagged with" rather than fixed probabilities (the model's average is about 3%).
const RISK_LEVELS = [
  { level: 'low', label: 'Low', color: '#22a559' },
  { level: 'moderate', label: 'Moderate', color: '#facc15' },
  { level: 'high', label: 'High', color: '#f97316' },
  { level: 'very_high', label: 'Very high', color: '#dc2626' },
];
const RISK_LABEL = Object.fromEntries(RISK_LEVELS.map((r) => [r.level, r.label]));
const colorExpression = [
  'match',
  ['get', 'risk_level'],
  ...RISK_LEVELS.flatMap((r) => [r.level, r.color]),
  '#9ca3af',
];

/** Opacity that is `full` on this resolution's side of SWITCH_ZOOM and fades to 0 across it. */
const fadeOpacity = (res, full) =>
  res === 4
    ? ['interpolate', ['linear'], ['zoom'], SWITCH_ZOOM - FADE, full, SWITCH_ZOOM + FADE, 0]
    : ['interpolate', ['linear'], ['zoom'], SWITCH_ZOOM - FADE, 0, SWITCH_ZOOM + FADE, full];

const EMPTY = { type: 'FeatureCollection', features: [] };

/** API cells -> GeoJSON polygons. cellToBoundary(..., true) already returns a closed [lng, lat] ring. */
const toGeoJson = (cells) => ({
  type: 'FeatureCollection',
  features: cells.map((c) => ({
    type: 'Feature',
    geometry: { type: 'Polygon', coordinates: [cellToBoundary(c.hex_id, true)] },
    properties: {
      probability: c.probability,
      max_probability: c.max_probability,
      n_cells: c.n_cells,
      n_east_central: c.n_east_central ?? 0,
      risk_level: c.risk_level,
    },
  })),
});

const PRODUCT_LABEL = { '24h': '24-hour forecast', '48h': '48-hour forecast' };

const DAY_MS = 86400000;
/** "Wed 7 Oct 2026" for a YYYY-MM-DD string, without timezone drift. */
const longDate = (iso) =>
  new Date(`${iso}T12:00:00Z`).toLocaleDateString('en-GB', {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    timeZone: 'UTC',
  });
const shortDate = (iso) =>
  new Date(`${iso}T12:00:00Z`).toLocaleDateString('en-GB', {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    timeZone: 'UTC',
  });
/** "tomorrow", "today", "yesterday" or "in 3 days" for a date, relative to `today` (YYYY-MM-DD, Texas time). */
const relativeDay = (iso, today) => {
  const now = new Date();
  const base = today
    ? new Date(`${today}T00:00:00Z`).getTime()
    : Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  const diff = Math.round((new Date(`${iso}T00:00:00Z`).getTime() - base) / DAY_MS);
  if (diff === 0) return 'today';
  if (diff === 1) return 'tomorrow';
  if (diff === -1) return 'yesterday';
  return diff > 0 ? `in ${diff} days` : `${-diff} days ago`;
};
const utcStamp = (iso) => (iso ? `${iso.slice(0, 16).replace('T', ' ')} UTC` : 'unknown');
/** "HRRR 12Z run of 17 Nov" */
const cycleLabel = (iso) => {
  if (!iso) return '';
  const d = new Date(iso);
  return `HRRR ${String(d.getUTCHours()).padStart(2, '0')}Z run of ${d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' })}`;
};

const pct = (v, digits = 1) => `${(Number(v) * 100).toFixed(digits)}%`;
const formatArea = (km2) => `~${Math.round(km2).toLocaleString()} km²`;

const popupHtml = (p, run, today) => {
  const lines = [];
  if (run?.product) {
    const ratio = run.base_rate ? Number(p.probability) / Number(run.base_rate) : null;
    lines.push(
      `<strong>Chance of a detected fire: ${pct(p.probability)}</strong>` +
        (ratio ? ` (${ratio.toFixed(1)}× the Texas average)` : '')
    );
    lines.push(`Risk: <strong>${RISK_LABEL[p.risk_level] ?? p.risk_level}</strong>`);
    if (Number(p.n_cells) > 1)
      lines.push(`Highest of its ${p.n_cells} hexagons: ${pct(p.max_probability)}`);
    lines.push(
      `${PRODUCT_LABEL[run.product] ?? run.product} for ${longDate(run.for_date)} (${relativeDay(run.for_date, today)})`
    );
    if (Number(p.n_east_central) > 0) {
      lines.push(
        '<span style="color:#92400e">East/central Texas: the model ranks fires less well here than in the West.</span>'
      );
    }
  } else {
    lines.push(`<strong>Mean ignition probability: ${pct(p.probability)}</strong>`);
    lines.push(`Risk: ${RISK_LABEL[p.risk_level] ?? p.risk_level}`);
    lines.push(`Highest cell in hexagon: ${pct(p.max_probability)}`);
    if (run) lines.push(`<strong>Prediction for: ${longDate(run.for_date)}</strong>`);
  }
  return `<div style="font-size:13px;line-height:1.5;max-width:260px">${lines.join('<br/>')}</div>`;
};

/** Both resolutions of one prediction date, fetched in parallel and converted to GeoJSON once. */
const loadDay = async (date, signal) => {
  const [r4, r5] = await Promise.all(
    RESOLUTIONS.map((res) => getIgnitionCoverage(date, res, null, signal))
  );
  return { run: r5, cells5: r5.cells, geo: { 4: toGeoJson(r4.cells), 5: toGeoJson(r5.cells) } };
};

const WildfireIgnitionTab = () => {
  const containerRef = useRef(null);
  const mapRef = useRef(null);

  // Resize the map when its container changes size (e.g. the TDIS side panel is collapsed).
  useMapResize(mapRef, containerRef);
  const daysRef = useRef(new Map()); // for_date -> Promise of loadDay()
  const shownRef = useRef({ 4: EMPTY, 5: EMPTY }); // GeoJSON on the map, re-applied after a base-map change
  const runRef = useRef(null); // run of the day on the map (for popups)
  const todayRef = useRef(null);
  const [mapReady, setMapReady] = useState(false);
  const [dates, setDates] = useState(null); // { today, stale, dates: [...] }
  const [selected, setSelected] = useState(null); // for_date
  const [day, setDay] = useState(null); // loadDay() result being shown
  const [modelInfo, setModelInfo] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [zoom, setZoom] = useState(null);

  // Map init
  useEffect(() => {
    const map = new mapboxgl.Map({
      container: containerRef.current,
      style: 'mapbox://styles/mapbox/streets-v12',
      bounds: TEXAS_BOUNDS,
      fitBoundsOptions: { padding: 40 },
      // Same as the other tabs: scroll zooms the map only with Ctrl/Cmd held, so the page can still scroll.
      cooperativeGestures: true,
    });
    // Same base-map switcher (Streets, Light, Dark, Satellite...) as the other tabs.
    map.addControl(new MapboxStyleSwitcherControl(mapStyles, 'Streets'), 'top-right');
    map.addControl(new mapboxgl.NavigationControl(), 'top-right');

    // Switching base map replaces the whole style and drops custom sources/layers, so (re)add them on every style load.
    map.on('style.load', () => {
      for (const res of RESOLUTIONS) {
        if (map.getSource(sourceId(res))) continue;
        // Hexagons are large: tiling them only up to zoom 9 (and overzooming beyond) keeps zooming in cheap.
        map.addSource(sourceId(res), {
          type: 'geojson',
          data: shownRef.current[res],
          maxzoom: 9,
          tolerance: 0.5,
          buffer: 64,
        });
        // Each layer is only drawn in the zoom range where it can be visible.
        const range = res === 4 ? { maxzoom: SWITCH_ZOOM + FADE } : { minzoom: SWITCH_ZOOM - FADE };
        map.addLayer({
          id: fillId(res),
          type: 'fill',
          source: sourceId(res),
          ...range,
          paint: {
            'fill-color': colorExpression,
            'fill-opacity': fadeOpacity(res, FILL_OPACITY),
          },
        });
        map.addLayer({
          id: lineId(res),
          type: 'line',
          source: sourceId(res),
          ...range,
          paint: {
            'line-color': '#ffffff',
            'line-width': res === 4 ? 0.6 : 0.4,
            'line-opacity': fadeOpacity(res, 0.6),
          },
        });
      }
    });

    map.on('load', () => {
      // One click handler for both layers: during the crossfade both are under the cursor, so pick by zoom.
      map.on('click', (e) => {
        const layer = fillId(resForZoom(map.getZoom()));
        if (!map.getLayer(layer)) return;
        const p = map.queryRenderedFeatures(e.point, { layers: [layer] })[0]?.properties;
        if (!p) return;
        new mapboxgl.Popup()
          .setLngLat(e.lngLat)
          .setHTML(popupHtml(p, runRef.current, todayRef.current))
          .addTo(map);
      });
      for (const res of RESOLUTIONS) {
        map.on('mouseenter', fillId(res), () => (map.getCanvas().style.cursor = 'pointer'));
        map.on('mouseleave', fillId(res), () => (map.getCanvas().style.cursor = ''));
      }
      // Update the panel once a zoom gesture ends, not on every animation frame.
      map.on('zoomend', () => setZoom(map.getZoom()));
      setZoom(map.getZoom());
      setMapReady(true);
    });
    mapRef.current = map;
    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, []);

  // Data: the default day starts downloading together with the date list (one round trip saved), every other
  // day is preloaded in the background, so picking a day is instant.
  useEffect(() => {
    const controller = new AbortController();
    const fail = (e) => e.name !== 'AbortError' && setError(e.message);
    const first = loadDay(undefined, controller.signal);
    first.catch(fail);
    getIgnitionModelInfo(controller.signal).then(setModelInfo).catch(fail);
    getIgnitionDates(controller.signal)
      .then(async (d) => {
        todayRef.current = d.today;
        setDates(d);
        const firstDay = await first;
        const days = daysRef.current;
        days.set(firstDay.run.for_date, first);
        for (const entry of d.dates) {
          if (!days.has(entry.for_date)) {
            const p = loadDay(entry.for_date, controller.signal);
            p.catch(fail);
            days.set(entry.for_date, p);
          }
        }
        setSelected((cur) => cur ?? firstDay.run.for_date);
      })
      .catch(fail);
    return () => controller.abort();
  }, []);

  // Show the selected day (already loaded or loading)
  useEffect(() => {
    if (!selected) return;
    const pending = daysRef.current.get(selected);
    if (!pending) return;
    let cancelled = false;
    setLoading(true);
    pending
      .then((d) => {
        if (cancelled) return;
        setDay(d);
        setError(null);
      })
      .catch((e) => !cancelled && e.name !== 'AbortError' && setError(e.message))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [selected]);

  // Push the prebuilt GeoJSON to the map
  useEffect(() => {
    const map = mapRef.current;
    if (!mapReady || !day || !map) return;
    shownRef.current = day.geo;
    runRef.current = day.run;
    for (const res of RESOLUTIONS) map.getSource(sourceId(res))?.setData(day.geo[res]);
  }, [mapReady, day]);

  const selectDay = useCallback((forDate) => setSelected(forDate), []);

  const data = day?.run;
  const isForecast = Boolean(data?.product);
  const counts = useMemo(() => {
    const n = {};
    for (const c of day?.cells5 ?? []) n[c.risk_level] = (n[c.risk_level] ?? 0) + 1;
    const bandInfo = Object.fromEntries((modelInfo?.risk_bands ?? []).map((b) => [b.level, b]));
    return RISK_LEVELS.map((r) => ({
      ...r,
      description: isForecast ? bandInfo[r.level]?.description : null,
      n: n[r.level] ?? 0,
    })).reverse();
  }, [day, modelInfo, isForecast]);
  const shownRes = zoom == null ? 5 : resForZoom(zoom);
  const productMetrics = isForecast ? modelInfo?.products?.[data.product]?.test : null;
  const today = dates?.today;

  return (
    <div className="absolute inset-0 w-full h-full" style={{ pointerEvents: 'auto' }}>
      {/* Keep Mapbox's zoom/compass buttons below the tab bar that overlays the top of the map */}
      <style>{`
        .mapboxgl-ctrl-top-right { top: 64px !important; }
        @media (max-width: 640px) { .mapboxgl-ctrl-top-right { top: 56px !important; } }
      `}</style>
      <div ref={containerRef} className="w-full h-full" />

      <div className="absolute bottom-6 right-4 z-10 w-80 max-w-[calc(100vw-2rem)] rounded-lg bg-white/95 p-4 shadow-lg text-[#324755]">
        <h3 className="text-base font-bold mb-1">Wildfire Ignition</h3>
        <p className="text-xs text-[#324755]/70 mb-3">
          Chance of a satellite-detected fire in each ~250 km² hexagon, from NOAA HRRR weather
          forecasts.
        </p>

        {dates && dates.dates.length > 1 && (
          <div className="mb-2 flex gap-1" role="group" aria-label="Prediction date">
            {dates.dates.map((d) => {
              const active = selected === d.for_date;
              return (
                <button
                  key={d.for_date}
                  type="button"
                  onClick={() => selectDay(d.for_date)}
                  aria-pressed={active}
                  className={`flex-1 rounded px-2 py-1 text-xs font-semibold transition-colors ${
                    active ? 'bg-sky-600 text-white' : 'bg-sky-50 text-sky-800 hover:bg-sky-100'
                  }`}
                >
                  <span className="block capitalize">{relativeDay(d.for_date, today)}</span>
                  <span className="block text-[10px] font-normal opacity-80">
                    {shortDate(d.for_date)}
                    {d.product ? ` · ${d.product}` : ''}
                  </span>
                </button>
              );
            })}
          </div>
        )}

        {data && (
          <div className="mb-3 rounded bg-sky-50 px-2 py-1.5 text-xs">
            <div className="font-semibold">
              {isForecast ? PRODUCT_LABEL[data.product] : 'Prediction'} for{' '}
              {longDate(data.for_date)}
              <span className="ml-1 rounded bg-sky-600 px-1.5 py-0.5 text-[10px] font-bold uppercase text-white">
                {relativeDay(data.for_date, today)}
              </span>
            </div>
            <div className="text-[#324755]/70">
              {isForecast
                ? `Weather: ${cycleLabel(data.hrrr_cycle)} · scored ${utcStamp(data.generated_at)}`
                : `Data uploaded ${utcStamp(data.uploaded_at)}`}
            </div>
          </div>
        )}

        <ul className="space-y-1 text-xs">
          {counts.map((r) => (
            <li key={r.level} className="flex items-start gap-2">
              <span
                className="mt-0.5 inline-block h-3 w-3 shrink-0 rounded-sm"
                style={{ background: r.color }}
              />
              <span className="flex-1">
                {r.label}
                {r.description && (
                  <span className="block text-[10px] text-[#324755]/60">{r.description}</span>
                )}
              </span>
              <span className="tabular-nums">{r.n}</span>
            </li>
          ))}
        </ul>

        <p className="mt-3 text-[11px] text-[#324755]/60">
          {data
            ? `Zoom ${zoom == null ? '' : zoom.toFixed(1)} · showing hexagons of ${formatArea(HEX_AREA_KM2[shownRes])}${loading ? ' · loading…' : ''}. Counts are for the ${data.count.toLocaleString()} ~250 km² hexagons. `
            : loading
              ? 'Loading…'
              : ''}
          {isForecast
            ? 'Bands are relative: Texas averages about 3% a day. Fires include small and prescribed burns; the model is less reliable in East and central Texas.'
            : 'Colours show relative risk.'}
          {productMetrics &&
            ` Test AUROC ${productMetrics.auc_roc.toFixed(3)}, ${productMetrics.lift.toFixed(1)}× better than chance at finding fires.`}
        </p>
        {data?.degraded && (
          <p className="mt-2 rounded bg-amber-100 px-2 py-1 text-[11px] font-semibold text-amber-800">
            Reduced accuracy: {data.degraded}.
          </p>
        )}
        {dates?.stale && (
          <p className="mt-2 rounded bg-amber-100 px-2 py-1 text-[11px] font-semibold text-amber-800">
            No current forecast: showing the latest available run.
          </p>
        )}
        {data && data.data_source !== 'real' && (
          <p className="mt-2 rounded bg-amber-100 px-2 py-1 text-[11px] font-semibold text-amber-800">
            Test data ({data.data_source}): these features are not real-time weather.
          </p>
        )}
        {error && <p className="mt-2 text-xs text-red-600">{error}</p>}
      </div>
    </div>
  );
};

export default WildfireIgnitionTab;
