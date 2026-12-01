/**
 * @fileoverview Drone photo that zooms down to the original pixels. The 1600 px image shows first; when zoomed in,
 * 512 px tiles of the right resolution are loaded for the part on screen only and drawn over it.
 * Scroll to zoom at the cursor, drag to pan, double-click to zoom in (Shift: out), +/- / 0 keys, buttons.
 * `overlay` (the AI outlines) is drawn in photo coordinates, so it stays aligned and crisp at any zoom.
 */

import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import PropTypes from 'prop-types';
import { ImageOff, Maximize, Minus, Plus } from 'lucide-react';
import { drainagePhotoUrl, drainageTileUrl } from '../../services/drainageService';
import {
  clampView,
  fitView,
  maxWidth,
  pickLevel,
  viewForBox,
  visibleTiles,
  zoomAt,
} from './zoomMath';

const WHEEL_SPEED = 0.0015;
const DRAG_THRESHOLD_PX = 4;
const ANIMATE_MS = 320;

/** The 1600 px photo, a skeleton while it loads, or a placeholder when it is not published. */
const BasePhoto = ({ src, alt, state, onState }) => {
  if (!src || state === 'error') {
    return (
      <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-[repeating-linear-gradient(45deg,#1e293b_0,#1e293b_12px,#243244_12px,#243244_24px)] text-xs text-white/60">
        <ImageOff className="h-6 w-6" aria-hidden />
        Photo not published yet: outlines show where the defects are in the frame.
      </div>
    );
  }
  return (
    <>
      <img
        src={src}
        alt={alt}
        draggable={false}
        className={`absolute inset-0 h-full w-full object-fill transition-opacity duration-300 ${
          state === 'ready' ? 'opacity-100' : 'opacity-0'
        }`}
        onLoad={() => onState('ready')}
        onError={() => onState('error')}
      />
      {state === 'loading' && <div className="absolute inset-0 animate-pulse bg-slate-700" />}
    </>
  );
};

BasePhoto.propTypes = {
  src: PropTypes.string,
  alt: PropTypes.string,
  state: PropTypes.oneOf(['loading', 'ready', 'error']).isRequired,
  onState: PropTypes.func.isRequired,
};

/** Where the photo is drawn and which tiles to load, for the current view. */
function layoutFor(view, fit, tiles, stage, aspect, dpr) {
  if (!view) {
    return {
      level: -1,
      tiles: [],
      zoomed: false,
      zoom: 1,
      world: { left: 0, top: 0, width: '100%', aspectRatio: aspect },
    };
  }
  const level = pickLevel(tiles, view.w, dpr);
  return {
    level,
    tiles: tiles ? visibleTiles(tiles, level, view, stage, aspect) : [],
    zoomed: Boolean(fit) && view.w > fit.w * 1.01,
    zoom: fit ? view.w / fit.w : 1,
    world: { left: view.x, top: view.y, width: view.w, height: view.w / aspect },
  };
}

/** Zoom out / level / zoom in / fit buttons. */
const ZoomControls = ({ zoom, canZoomOut, canZoomIn, onZoomOut, onZoomIn, onFit }) => (
  <div className="absolute bottom-2 right-2 z-10 flex items-center gap-1 rounded-lg bg-black/60 p-1 text-white backdrop-blur">
    <button
      type="button"
      aria-label="Zoom out"
      className="rounded p-1.5 hover:bg-white/15 disabled:opacity-40"
      disabled={!canZoomOut}
      onClick={onZoomOut}
    >
      <Minus className="h-4 w-4" />
    </button>
    <span className="min-w-[3.5rem] text-center text-[11px] tabular-nums" aria-label="Zoom level">
      {`${zoom.toFixed(1)}×`}
    </span>
    <button
      type="button"
      aria-label="Zoom in"
      className="rounded p-1.5 hover:bg-white/15 disabled:opacity-40"
      disabled={!canZoomIn}
      onClick={onZoomIn}
    >
      <Plus className="h-4 w-4" />
    </button>
    <button
      type="button"
      aria-label="Fit photo"
      className="rounded p-1.5 hover:bg-white/15 disabled:opacity-40"
      disabled={!canZoomOut}
      onClick={onFit}
    >
      <Maximize className="h-4 w-4" />
    </button>
  </div>
);

ZoomControls.propTypes = {
  zoom: PropTypes.number.isRequired,
  canZoomOut: PropTypes.bool.isRequired,
  canZoomIn: PropTypes.bool.isRequired,
  onZoomOut: PropTypes.func.isRequired,
  onZoomIn: PropTypes.func.isRequired,
  onFit: PropTypes.func.isRequired,
};

const ZoomablePhoto = ({ manifest, photo, overlay, focusBox = null }) => {
  const stageRef = useRef(null);
  const dragRef = useRef(null); // { x, y, view, moved }
  const draggedRef = useRef(false);
  const [stage, setStage] = useState({ w: 0, h: 0 });
  const [view, setView] = useState(null);
  const [animating, setAnimating] = useState(false);
  const [baseState, setBaseState] = useState('loading');
  const dpr = typeof window !== 'undefined' ? window.devicePixelRatio || 1 : 1;
  const aspect = photo.aspect;
  const tiles = photo.has_photo ? photo.tiles : null;

  useLayoutEffect(() => {
    const el = stageRef.current;
    if (!el) return undefined;
    const measure = () => setStage({ w: el.clientWidth, h: el.clientHeight });
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const fit = useMemo(() => (stage.w && stage.h ? fitView(stage, aspect) : null), [stage, aspect]);
  const maxW = fit ? maxWidth(tiles, fit.w, dpr) : 0;

  // Start fitted; keep the view valid when the stage is resized.
  useEffect(() => {
    if (!fit) return;
    setView((v) => (v && v.w > fit.w ? clampView(v, stage, aspect) : fit));
  }, [fit, stage, aspect]);

  const animateTo = useCallback((next) => {
    setAnimating(true);
    setView(next);
    window.setTimeout(() => setAnimating(false), ANIMATE_MS);
  }, []);

  const zoomBy = useCallback(
    (factor, px, py, animate = true) => {
      if (!view || !fit) return;
      const next = zoomAt(
        view,
        factor,
        px ?? stage.w / 2,
        py ?? stage.h / 2,
        stage,
        aspect,
        fit.w,
        maxW
      );
      if (animate) animateTo(next);
      else setView(next);
    },
    [view, fit, stage, aspect, maxW, animateTo]
  );

  // Zoom to a selected defect, once the stage has a size (a box requested on open waits for layout).
  const appliedFocusRef = useRef(null);
  useEffect(() => {
    if (!focusBox || !fit || appliedFocusRef.current === focusBox) return;
    appliedFocusRef.current = focusBox;
    animateTo(viewForBox(focusBox, stage, aspect, fit.w, maxW));
  }, [focusBox, fit, stage, aspect, maxW, animateTo]);

  // Wheel zoom needs a non-passive listener to stop the page from scrolling.
  useEffect(() => {
    const el = stageRef.current;
    if (!el) return undefined;
    const onWheel = (e) => {
      e.preventDefault();
      const r = el.getBoundingClientRect();
      zoomBy(Math.exp(-e.deltaY * WHEEL_SPEED), e.clientX - r.left, e.clientY - r.top, false);
    };
    el.addEventListener('wheel', onWheel, { passive: false });
    return () => el.removeEventListener('wheel', onWheel);
  }, [zoomBy]);

  useEffect(() => {
    const onKey = (e) => {
      if (e.target instanceof HTMLInputElement) return;
      if (e.key === '+' || e.key === '=') zoomBy(1.6);
      if (e.key === '-' || e.key === '_') zoomBy(1 / 1.6);
      if (e.key === '0' && fit) animateTo(fit);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [zoomBy, fit, animateTo]);

  const onPointerDown = (e) => {
    if (e.button !== 0 || !view) return;
    dragRef.current = { x: e.clientX, y: e.clientY, view, moved: false };
    draggedRef.current = false;
  };
  const onPointerMove = (e) => {
    const d = dragRef.current;
    if (!d) return;
    const dx = e.clientX - d.x;
    const dy = e.clientY - d.y;
    if (!d.moved && Math.hypot(dx, dy) < DRAG_THRESHOLD_PX) return;
    if (!d.moved) {
      d.moved = true;
      e.currentTarget.setPointerCapture?.(e.pointerId);
    }
    setView(clampView({ w: d.view.w, x: d.view.x + dx, y: d.view.y + dy }, stage, aspect));
  };
  const onPointerUp = () => {
    draggedRef.current = Boolean(dragRef.current?.moved);
    dragRef.current = null;
  };

  const {
    level,
    tiles: shownTiles,
    zoomed,
    zoom,
    world,
  } = layoutFor(view, fit, tiles, stage, aspect, dpr);

  return (
    <div
      ref={stageRef}
      className={`relative h-full w-full touch-none select-none overflow-hidden ${
        zoomed ? 'cursor-grab active:cursor-grabbing' : ''
      }`}
      data-testid="zoom-stage"
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerUp}
      onDoubleClick={(e) => {
        const r = e.currentTarget.getBoundingClientRect();
        zoomBy(e.shiftKey ? 0.5 : 2, e.clientX - r.left, e.clientY - r.top);
      }}
      // A drag must not also select the outline under the pointer.
      onClickCapture={(e) => {
        if (draggedRef.current) {
          e.stopPropagation();
          draggedRef.current = false;
        }
      }}
    >
      <div
        className={`absolute overflow-hidden rounded-lg bg-slate-800 shadow-2xl ${
          animating ? 'transition-all duration-300 ease-out' : ''
        }`}
        style={world}
        data-testid="zoom-world"
      >
        <BasePhoto
          src={photo.has_photo ? drainagePhotoUrl(manifest, photo.slug, 'full') : null}
          alt={`Drone photo ${photo.name}`}
          state={baseState}
          onState={setBaseState}
        />
        {/* Sharper tiles for the visible part; the base image shows through until each one loads. */}
        {baseState === 'ready' &&
          shownTiles.map((t) => (
            <img
              key={t.key}
              src={drainageTileUrl(manifest, photo.slug, level, t.tx, t.ty)}
              alt=""
              draggable={false}
              data-testid="zoom-tile"
              className="absolute opacity-0 transition-opacity duration-200"
              // +0.06% overlap hides hairline seams between tiles.
              style={{
                left: `${t.left}%`,
                top: `${t.top}%`,
                width: `${t.width + 0.06}%`,
                height: `${t.height + 0.06}%`,
              }}
              onLoad={(e) => (e.currentTarget.style.opacity = '1')}
              onError={(e) => (e.currentTarget.style.display = 'none')}
            />
          ))}
        {overlay}
      </div>

      <ZoomControls
        zoom={zoom}
        canZoomOut={zoomed}
        canZoomIn={Boolean(view) && view.w < maxW - 0.5}
        onZoomOut={() => zoomBy(1 / 1.6)}
        onZoomIn={() => zoomBy(1.6)}
        onFit={() => fit && animateTo(fit)}
      />
      {level >= 0 && (
        <span className="pointer-events-none absolute bottom-2 left-2 z-10 rounded bg-black/60 px-2 py-1 text-[10px] text-white/80">
          {level === 0 ? 'Full resolution' : `1/${2 ** level} resolution`}
        </span>
      )}
    </div>
  );
};

ZoomablePhoto.propTypes = {
  manifest: PropTypes.object.isRequired,
  photo: PropTypes.shape({
    slug: PropTypes.string.isRequired,
    name: PropTypes.string,
    aspect: PropTypes.number.isRequired,
    has_photo: PropTypes.bool,
    tiles: PropTypes.shape({ size: PropTypes.number, levels: PropTypes.array }),
  }).isRequired,
  overlay: PropTypes.node,
  focusBox: PropTypes.arrayOf(PropTypes.number),
};

export default ZoomablePhoto;
