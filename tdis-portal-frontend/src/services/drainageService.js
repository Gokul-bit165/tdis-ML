/**
 * Reads the Drainage Monitoring files (drone-survey defects) straight from Blob Storage — no API or database.
 * The files are made by tdis-drainage/prepare_drainage.py and uploaded in the Azure portal.
 * Base URL: VITE_DRAINAGE_DATA_URL, the folder holding manifest.json (local default: tdis-drainage/serve_local.mjs).
 */

const BASE_URL = (import.meta.env.VITE_DRAINAGE_DATA_URL || 'http://localhost:8003').replace(
  /\/+$/,
  ''
);

async function getJson(url, signal, init = {}) {
  let res;
  try {
    res = await fetch(url, { ...init, signal });
  } catch (e) {
    if (e.name === 'AbortError') throw e;
    // Network down, or the storage account's CORS rule does not list this site.
    throw new Error('Drainage data could not be loaded (network or CORS). Please try again later.');
  }
  if (!res.ok) {
    throw new Error(`Drainage data ${res.status}: ${await res.text().catch(() => res.statusText)}`);
  }
  return res.json();
}

/** File URL tagged with the survey version, so a browser never mixes files from two uploads. */
const fileUrl = (manifest, name) => `${BASE_URL}/${name}?v=${encodeURIComponent(manifest.version)}`;

/**
 * Current survey: name, publish time, data source, bbox, defect count per class and the outline tiles.
 * Never cached, so a new upload shows up on the next page load.
 */
export const getDrainageSummary = (signal) =>
  getJson(`${BASE_URL}/manifest.json`, signal, { cache: 'no-store' });

/** Every defect as a GeoJSON point (properties: category, area). */
export const getDrainagePoints = (manifest, signal) =>
  getJson(fileUrl(manifest, 'points.geojson'), signal);

/** Outline tiles ([x, y] indexes) of the survey that overlap bbox = [west, south, east, north]. */
export function tilesInView(manifest, bbox) {
  const size = manifest.cell_deg;
  const [w, s, e, n] = bbox;
  return (manifest.cells ?? []).filter(
    ([x, y]) =>
      x >= Math.floor(w / size) &&
      x <= Math.floor(e / size) &&
      y >= Math.floor(s / size) &&
      y <= Math.floor(n / size)
  );
}

// Files already downloaded (or downloading), by URL: outline tiles and the photo/evidence indexes.
const tileCache = new Map();

/** Download a file once per survey version; a failed download is retried on the next call. */
function getCached(url) {
  if (!tileCache.has(url)) {
    // Not tied to one view's AbortSignal: the file is reused by later views, so let it finish.
    const pending = getJson(url).catch((e) => {
      tileCache.delete(url);
      throw e;
    });
    tileCache.set(url, pending);
  }
  return tileCache.get(url);
}

const getTile = (manifest, [x, y]) => getCached(fileUrl(manifest, `polygons_${x}_${y}.geojson`));

/** True when the survey was published with drone photos (prepare_drainage.py --evidence). */
export const hasDrainagePhotos = (manifest) => Boolean(manifest?.evidence);

/**
 * Every drone photo of the survey: flight, position, heading, footprint corners, has_photo, and the outline
 * of each map defect it shows (`defects: [{ id, c: category, p: rings of [x, y] in 0..1 photo coords }]`).
 */
export const getDrainagePhotoIndex = (manifest) =>
  getCached(fileUrl(manifest, 'photos.json')).then((d) => d.photos ?? []);

/**
 * Evidence per map defect id: `{ img: photo slug, on: off-nadir deg, box, p: outline in 0..1 crop coords,
 * crop: image published, alt: [other photo slugs] }`.
 */
export const getDrainageEvidenceIndex = (manifest) => getCached(fileUrl(manifest, 'evidence.json'));

/** Photo image: 'thumb' (480 px, gallery) or 'full' (1600 px, viewer). */
export const drainagePhotoUrl = (manifest, slug, size = 'full') =>
  fileUrl(manifest, `photos/${encodeURIComponent(slug)}${size === 'thumb' ? '_t' : ''}.jpg`);

/** One 512 px zoom tile of a photo (level 0 = full resolution). */
export const drainageTileUrl = (manifest, slug, level, x, y) =>
  fileUrl(manifest, `photos/${encodeURIComponent(slug)}/${level}/${x}_${y}.jpg`);

/** Cropped evidence image of one map defect. */
export const drainageEvidenceUrl = (manifest, id) =>
  fileUrl(manifest, `evidence/${encodeURIComponent(id)}.jpg`);

/** Defect outlines in bbox = [west, south, east, north], from the overlapping tiles. */
export async function getDrainagePolygons(manifest, bbox, signal) {
  const tiles = await Promise.all(tilesInView(manifest, bbox).map((t) => getTile(manifest, t)));
  if (signal?.aborted) throw new DOMException('Aborted', 'AbortError');
  return { type: 'FeatureCollection', features: tiles.flatMap((fc) => fc.features ?? []) };
}

/** For tests: forget downloaded tiles. */
export const clearDrainageTileCache = () => tileCache.clear();
