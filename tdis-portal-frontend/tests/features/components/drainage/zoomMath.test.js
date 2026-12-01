import { describe, expect, it } from 'vitest';
import {
  clampView,
  fitView,
  maxWidth,
  pickLevel,
  viewForBox,
  visibleTiles,
  zoomAt,
} from '@/components/drainage/zoomMath';

const stage = { w: 900, h: 600 };
const aspect = 1.5;
const tiles = {
  size: 512,
  levels: [
    [6000, 4000],
    [3000, 2000],
  ],
};

describe('zoomMath', () => {
  it('fits and centres the photo', () => {
    expect(fitView(stage, aspect)).toEqual({ w: 900, x: 0, y: 0 });
    expect(fitView({ w: 1000, h: 600 }, aspect)).toEqual({ w: 900, x: 50, y: 0 });
  });

  it('keeps a zoomed photo covering the stage', () => {
    expect(clampView({ w: 1800, x: 100, y: 50 }, stage, aspect)).toEqual({ w: 1800, x: 0, y: 0 });
    expect(clampView({ w: 1800, x: -5000, y: -5000 }, stage, aspect)).toEqual({
      w: 1800,
      x: -900,
      y: -600,
    });
  });

  it('zooms around the cursor and respects the limits', () => {
    const v = zoomAt({ w: 900, x: 0, y: 0 }, 2, 450, 300, stage, aspect, 900, 12000);
    expect(v).toEqual({ w: 1800, x: -450, y: -300 }); // the centre stays the centre
    expect(zoomAt(v, 0.1, 0, 0, stage, aspect, 900, 12000).w).toBe(900);
    expect(zoomAt(v, 100, 0, 0, stage, aspect, 900, 12000).w).toBe(12000);
  });

  it('allows zooming to two screen pixels per original pixel', () => {
    expect(maxWidth(tiles, 900, 1)).toBe(12000);
    expect(maxWidth(tiles, 900, 2)).toBe(6000);
    expect(maxWidth(null, 900, 1)).toBe(3600);
  });

  it('uses the base image until it is no longer sharp enough', () => {
    expect(pickLevel(tiles, 900, 1)).toBe(-1);
    expect(pickLevel(tiles, 2400, 1)).toBe(1); // half resolution is enough
    expect(pickLevel(tiles, 4000, 1)).toBe(0); // full resolution
    expect(pickLevel(tiles, 2400, 2)).toBe(0); // high-DPI screens need more pixels
    expect(pickLevel(null, 9000, 1)).toBe(-1);
  });

  it('frames a defect box', () => {
    const v = viewForBox([0.45, 0.45, 0.55, 0.55], stage, aspect, 900, 12000);
    expect(v.w).toBeCloseTo(5000);
    // Box centre ends up at the stage centre.
    expect(v.x + 0.5 * v.w).toBeCloseTo(450);
    expect(v.y + (0.5 * v.w) / aspect).toBeCloseTo(300);
  });

  it('lists only the tiles on screen, positioned in % of the photo', () => {
    // Fitted: all 12 x 8 full-resolution tiles are visible.
    expect(visibleTiles(tiles, 0, { w: 900, x: 0, y: 0 }, stage, aspect)).toHaveLength(96);
    // Zoomed 4x into the top-left corner: only the top-left quarter of the tiles.
    const some = visibleTiles(tiles, 0, { w: 3600, x: 0, y: 0 }, stage, aspect);
    expect(some.length).toBeLessThanOrEqual(4 * 3);
    expect(some[0]).toMatchObject({ key: '0/0_0', left: 0, top: 0 });
    // Last column is narrower (6000 is not a multiple of 512).
    const last = visibleTiles(tiles, 0, { w: 900, x: 0, y: 0 }, stage, aspect).find(
      (t) => t.tx === 11 && t.ty === 0
    );
    expect(last.left + last.width).toBeCloseTo(100);
    expect(visibleTiles(tiles, -1, { w: 900, x: 0, y: 0 }, stage, aspect)).toEqual([]);
  });
});
