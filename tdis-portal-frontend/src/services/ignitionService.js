/**
 * Client for the TDIS Ignition BIT model API (tdis-ignition-api).
 * Base URL comes from VITE_IGNITION_API_URL (defaults to the local dev server).
 */

const BASE_URL = (import.meta.env.VITE_IGNITION_API_URL || 'http://localhost:8001').replace(/\/$/, '');
const PREFIX = `${BASE_URL}/api/v1/ignition`;

async function getJson(url, signal) {
  const res = await fetch(url, { signal });
  if (!res.ok) {
    throw new Error(`Ignition API ${res.status}: ${await res.text().catch(() => res.statusText)}`);
  }
  return res.json();
}

/**
 * Prediction dates from today on (Texas time), earliest first: { today, stale, dates: [{ for_date, product,
 * hrrr_cycle, max_resolution, degraded, base_rate, ... }] }. `stale` = the job has nothing current.
 */
export const getIgnitionDates = (signal) => getJson(`${PREFIX}/dates`, signal);

/**
 * Hexagons at H3 resolution `res` (4-8; the API caps it at the run's finest, 5 for forecasts).
 * `window` = [west, south, east, north] limits the result to that area; the API requires it from resolution 7 up.
 */
export const getIgnitionCoverage = (date, res = 5, window = null, signal) =>
  getJson(
    `${PREFIX}/coverage?res=${res}` +
      (date ? `&date=${encodeURIComponent(date)}` : '') +
      (window ? `&bbox=${window.map((v) => v.toFixed(4)).join(',')}` : ''),
    signal
  );

export const getIgnitionModelInfo = (signal) => getJson(`${PREFIX}/model-info`, signal);
