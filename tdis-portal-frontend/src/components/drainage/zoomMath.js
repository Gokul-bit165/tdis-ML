/**
 * Pan/zoom maths for the zoomable drone photo. A view is { w, x, y }: the photo is drawn w CSS px wide
 * (height w / aspect) with its top-left corner at (x, y) inside the stage. Tiles come from export_evidence.py:
 * `tiles = { size, levels: [[width, height], ...] }`, level 0 = full resolution, each next one half the size.
 */

/** Width at which the whole photo fits the stage, centred. */
export function fitView(stage, aspect) {
  const w = Math.min(stage.w, stage.h * aspect);
  return { w, x: (stage.w - w) / 2, y: (stage.h - w / aspect) / 2 };
}

/** Keep the photo on screen: centred along an axis where it is smaller than the stage, edge-to-edge otherwise. */
export function clampView(view, stage, aspect) {
  const h = view.w / aspect;
  const x =
    view.w <= stage.w ? (stage.w - view.w) / 2 : Math.min(0, Math.max(stage.w - view.w, view.x));
  const y = h <= stage.h ? (stage.h - h) / 2 : Math.min(0, Math.max(stage.h - h, view.y));
  return { w: view.w, x, y };
}

/** Largest useful width: two screen pixels per original pixel (or 4x the fit when there are no tiles). */
export function maxWidth(tiles, fitW, dpr = 1) {
  const full = tiles?.levels?.[0]?.[0];
  return Math.max(fitW, full ? (full * 2) / dpr : fitW * 4);
}

/** Zoom by `factor` keeping the photo point under (px, py) in place. */
export function zoomAt(view, factor, px, py, stage, aspect, minW, maxW) {
  const w = Math.min(maxW, Math.max(minW, view.w * factor));
  const k = w / view.w;
  return clampView({ w, x: px - (px - view.x) * k, y: py - (py - view.y) * k }, stage, aspect);
}

/** View that frames a 0..1 box [x0, y0, x1, y1] with some margin around it. */
export function viewForBox(box, stage, aspect, minW, maxW, margin = 1.8) {
  const bw = Math.max(box[2] - box[0], 0.002);
  const bh = Math.max(box[3] - box[1], 0.002);
  const w = Math.min(
    maxW,
    Math.max(minW, Math.min(stage.w / (bw * margin), (stage.h * aspect) / (bh * margin)))
  );
  const cx = (box[0] + box[2]) / 2;
  const cy = (box[1] + box[3]) / 2;
  return clampView(
    { w, x: stage.w / 2 - cx * w, y: stage.h / 2 - (cy * w) / aspect },
    stage,
    aspect
  );
}

/**
 * Tile level to draw for a photo shown w CSS px wide: the smallest level that is at least as sharp as the
 * screen, or -1 when the 1600 px base image is sharp enough already.
 */
export function pickLevel(tiles, w, dpr = 1, baseWidth = 1600) {
  const levels = tiles?.levels;
  if (!levels?.length) return -1;
  const needed = w * dpr;
  if (needed <= baseWidth * 1.15) return -1;
  for (let k = levels.length - 1; k >= 0; k -= 1) if (levels[k][0] >= needed) return k;
  return 0;
}

/**
 * Tiles of `level` that overlap the stage, with their position in % of the photo (so they scale with it).
 * Returns [{ key, tx, ty, left, top, width, height }].
 */
export function visibleTiles(tiles, level, view, stage, aspect) {
  if (level < 0 || !tiles?.levels?.[level]) return [];
  const [lw, lh] = tiles.levels[level];
  const size = tiles.size;
  const h = view.w / aspect;
  // Visible part of the photo in 0..1 coordinates.
  const u0 = Math.max(0, -view.x / view.w);
  const u1 = Math.min(1, (stage.w - view.x) / view.w);
  const v0 = Math.max(0, -view.y / h);
  const v1 = Math.min(1, (stage.h - view.y) / h);
  if (u1 <= u0 || v1 <= v0) return [];
  const out = [];
  const cols = Math.ceil(lw / size);
  const rows = Math.ceil(lh / size);
  for (
    let ty = Math.floor((v0 * lh) / size);
    ty <= Math.min(rows - 1, Math.floor((v1 * lh) / size));
    ty += 1
  ) {
    for (
      let tx = Math.floor((u0 * lw) / size);
      tx <= Math.min(cols - 1, Math.floor((u1 * lw) / size));
      tx += 1
    ) {
      const pw = Math.min(size, lw - tx * size);
      const ph = Math.min(size, lh - ty * size);
      out.push({
        key: `${level}/${tx}_${ty}`,
        tx,
        ty,
        left: ((tx * size) / lw) * 100,
        top: ((ty * size) / lh) * 100,
        width: (pw / lw) * 100,
        height: (ph / lh) * 100,
      });
    }
  }
  return out;
}
