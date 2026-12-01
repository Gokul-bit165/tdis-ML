/** Small display helpers shared by the Drainage Monitoring panels. */

export const formatArea = (m2) => {
  const v = Number(m2);
  if (!Number.isFinite(v)) return '—';
  return v >= 100 ? `${Math.round(v).toLocaleString()} m²` : `${v.toFixed(2)} m²`;
};

/** "Frame 16" from "1776_(EO)_Flight_01_00016.JPG". */
export const frameLabel = (name) => {
  const m = /_(\d{3,6})\.\w+$/.exec(name ?? '');
  return m ? `Frame ${Number(m[1])}` : name;
};

/** Heading in degrees -> "N 12°", "SW 214°". */
export const headingLabel = (deg) => {
  if (deg == null || !Number.isFinite(Number(deg))) return '—';
  const d = ((Number(deg) % 360) + 360) % 360;
  const dirs = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'];
  return `${dirs[Math.round(d / 45) % 8]} ${Math.round(d)}°`;
};

export const positioningLabel = (source) =>
  String(source ?? '').includes('ppk') ? 'PPK (survey-grade GNSS)' : 'Autopilot GNSS';

export const coordLabel = (lat, lon) =>
  lat == null || lon == null ? '—' : `${Number(lat).toFixed(6)}, ${Number(lon).toFixed(6)}`;

/** Views steeper than this are flagged: the outline may sit slightly off the visible defect. */
export const OBLIQUE_DEG = 35;
