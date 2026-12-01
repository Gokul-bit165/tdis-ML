/**
 * @fileoverview Evidence panel: opens when a defect pin or outline is clicked on the Drainage Monitoring map.
 * Shows the drone photo crop of the defect with the AI outline (switchable), its class, area and viewing angle,
 * other photos that show it, and a larger view. Several defects at the same spot are paged with arrows.
 */

import React, { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import PropTypes from 'prop-types';
import {
  Camera,
  ChevronLeft,
  ChevronRight,
  ImageOff,
  Images,
  Maximize2,
  TriangleAlert,
  X,
} from 'lucide-react';
import { drainageClassIconUrl, getDrainageClass } from '../../config/drainageConfig';
import {
  drainageEvidenceUrl,
  drainagePhotoUrl,
  getDrainageEvidenceIndex,
} from '../../services/drainageService';
import DefectShapes from './DefectShapes';
import { OBLIQUE_DEG, formatArea } from './drainageFormat';

/** Crop image with the outline on top; keeps the box at the image's own aspect ratio. */
const EvidenceImage = ({ src, shape, showOutline, alt, onClick, large = false }) => {
  const [aspect, setAspect] = useState(4 / 3);
  const [state, setState] = useState('loading');
  useEffect(() => setState('loading'), [src]);
  return (
    <div
      className={`relative w-full overflow-hidden ${large ? 'rounded-lg' : 'rounded-md'} bg-slate-200`}
      style={{ aspectRatio: aspect }}
    >
      {state === 'loading' && <div className="absolute inset-0 animate-pulse bg-slate-200" />}
      {state === 'error' ? (
        <div className="absolute inset-0 flex flex-col items-center justify-center gap-1 text-xs text-slate-500">
          <ImageOff className="h-5 w-5" aria-hidden />
          Photo could not be loaded
        </div>
      ) : (
        <img
          src={src}
          alt={alt}
          className={`absolute inset-0 h-full w-full object-fill transition-opacity duration-300 ${
            state === 'ready' ? 'opacity-100' : 'opacity-0'
          } ${onClick ? 'cursor-zoom-in' : ''}`}
          onLoad={(e) => {
            const { naturalWidth: w, naturalHeight: h } = e.currentTarget;
            if (w && h) setAspect(w / h);
            setState('ready');
          }}
          onError={() => setState('error')}
          onClick={onClick}
        />
      )}
      {state === 'ready' && showOutline && shape && <DefectShapes shapes={[shape]} />}
    </div>
  );
};

EvidenceImage.propTypes = {
  src: PropTypes.string.isRequired,
  shape: PropTypes.object,
  showOutline: PropTypes.bool,
  alt: PropTypes.string,
  onClick: PropTypes.func,
  large: PropTypes.bool,
};

const EvidencePanel = ({ manifest, items, index, top = 120, onIndex, onClose, onOpenPhoto }) => {
  const [evidence, setEvidence] = useState(null); // whole index, loaded on first use
  const [loadError, setLoadError] = useState(null);
  const [showOutline, setShowOutline] = useState(true);
  const [enlarged, setEnlarged] = useState(false);
  const defect = items[index];

  useEffect(() => {
    let cancelled = false;
    getDrainageEvidenceIndex(manifest)
      .then((ev) => !cancelled && setEvidence(ev))
      .catch((e) => !cancelled && setLoadError(e.message));
    return () => {
      cancelled = true;
    };
  }, [manifest]);

  useEffect(() => {
    const onKey = (e) => {
      if (e.key === 'Escape') enlarged ? setEnlarged(false) : onClose();
      if (!enlarged && items.length > 1 && e.key === 'ArrowRight')
        onIndex((index + 1) % items.length);
      if (!enlarged && items.length > 1 && e.key === 'ArrowLeft')
        onIndex((index - 1 + items.length) % items.length);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [enlarged, index, items.length, onClose, onIndex]);

  if (!defect) return null;
  const cls = getDrainageClass(defect.category);
  const entry = evidence ? evidence[String(defect.id)] : undefined;
  const shape = entry ? { id: defect.id, c: defect.category, p: entry.p } : null;
  const src = entry?.crop ? drainageEvidenceUrl(manifest, defect.id) : null;

  return (
    <section
      className="dm-slide-in absolute left-4 z-[16] flex w-[22rem] max-w-[calc(100%-2rem)] flex-col overflow-hidden rounded-xl bg-white/95 text-[#324755] shadow-xl ring-1 ring-black/5 backdrop-blur"
      style={{ top, maxHeight: `calc(100% - ${top + 56}px)` }}
      role="dialog"
      aria-label="Defect evidence"
    >
      <header className="flex items-center gap-2 border-b border-slate-100 px-4 py-3">
        <img src={drainageClassIconUrl(cls)} alt="" className="h-8 w-7 shrink-0" />
        <div className="min-w-0 flex-1">
          <h4 className="truncate text-sm font-bold">{cls.label}</h4>
          <p className="text-[11px] text-[#324755]/60">
            Defect #{defect.id} · {formatArea(defect.area)}
          </p>
        </div>
        {items.length > 1 && (
          <div className="flex items-center gap-0.5 text-[11px] tabular-nums text-[#324755]/70">
            <button
              type="button"
              aria-label="Previous defect"
              className="rounded p-1 hover:bg-slate-100"
              onClick={() => onIndex((index - 1 + items.length) % items.length)}
            >
              <ChevronLeft className="h-4 w-4" />
            </button>
            {index + 1}/{items.length}
            <button
              type="button"
              aria-label="Next defect"
              className="rounded p-1 hover:bg-slate-100"
              onClick={() => onIndex((index + 1) % items.length)}
            >
              <ChevronRight className="h-4 w-4" />
            </button>
          </div>
        )}
        <button
          type="button"
          aria-label="Close evidence"
          className="rounded p-1 text-[#324755]/60 hover:bg-slate-100 hover:text-[#324755]"
          onClick={onClose}
        >
          <X className="h-4 w-4" />
        </button>
      </header>

      <div className="overflow-y-auto px-4 py-3">
        {loadError && <p className="text-xs text-red-600">{loadError}</p>}
        {!evidence && !loadError && (
          <div className="aspect-[4/3] w-full animate-pulse rounded-md bg-slate-200" />
        )}

        {evidence && !entry && (
          <div className="flex flex-col items-center gap-1 rounded-md bg-slate-50 px-3 py-6 text-center text-xs text-[#324755]/70">
            <ImageOff className="h-5 w-5" aria-hidden />
            No drone photo shows this defect clearly enough.
          </div>
        )}

        {entry && src && (
          <>
            <EvidenceImage
              src={src}
              shape={shape}
              showOutline={showOutline}
              alt={`Drone photo of ${cls.label.toLowerCase()} #${defect.id}`}
              onClick={() => setEnlarged(true)}
            />
            <div className="mt-2 flex items-center justify-between text-xs">
              <label className="flex cursor-pointer items-center gap-2">
                <input
                  type="checkbox"
                  className="h-3.5 w-3.5 accent-sky-700"
                  checked={showOutline}
                  onChange={(e) => setShowOutline(e.target.checked)}
                />
                AI outline
              </label>
              <button
                type="button"
                className="flex items-center gap-1 text-sky-700 hover:underline"
                onClick={() => setEnlarged(true)}
              >
                <Maximize2 className="h-3.5 w-3.5" aria-hidden /> View larger
              </button>
            </div>
          </>
        )}

        {entry && !src && (
          <div className="flex flex-col items-center gap-1 rounded-md bg-slate-50 px-3 py-6 text-center text-xs text-[#324755]/70">
            <Camera className="h-5 w-5" aria-hidden />
            The drone photo of this defect has not been published yet.
          </div>
        )}

        {entry && entry.on > OBLIQUE_DEG && (
          <p className="mt-2 flex items-start gap-1.5 rounded-md bg-amber-50 px-2 py-1.5 text-[11px] text-amber-800">
            <TriangleAlert className="mt-px h-3.5 w-3.5 shrink-0" aria-hidden />
            Photographed at an angle ({Math.round(entry.on)}° from vertical): the outline may sit
            slightly off the visible defect.
          </p>
        )}

        {entry && (
          <div className="mt-3 space-y-2">
            <button
              type="button"
              className="flex w-full items-center justify-center gap-2 rounded-md bg-[#324755] px-3 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#25363f]"
              onClick={() => onOpenPhoto(entry.img, defect.id)}
            >
              <Images className="h-4 w-4" aria-hidden /> Open full photo
            </button>
            {entry.alt?.length > 0 && (
              <div>
                <p className="mb-1 text-[11px] text-[#324755]/60">Also seen in</p>
                <div className="flex gap-2">
                  {entry.alt.map((slug) => (
                    <button
                      key={slug}
                      type="button"
                      title="Open this photo"
                      aria-label={`Open photo ${slug}`}
                      className="relative h-12 w-[4.5rem] overflow-hidden rounded bg-slate-200 ring-1 ring-black/5 transition hover:ring-2 hover:ring-sky-600"
                      onClick={() => onOpenPhoto(slug, defect.id)}
                    >
                      {/* Placeholder underneath; covered by the thumbnail once it loads. */}
                      <Camera
                        className="absolute inset-0 m-auto h-4 w-4 text-slate-400"
                        aria-hidden
                      />
                      <img
                        src={drainagePhotoUrl(manifest, slug, 'thumb')}
                        alt=""
                        loading="lazy"
                        className="relative h-full w-full object-cover"
                        onError={(e) => (e.currentTarget.style.visibility = 'hidden')}
                      />
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      {enlarged &&
        src &&
        // Rendered at page level: the panel's backdrop blur would otherwise trap a fixed overlay inside it.
        createPortal(
          <div
            className="dm-fade-in fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-6"
            role="dialog"
            aria-label="Enlarged evidence"
            onClick={() => setEnlarged(false)}
          >
            <div className="w-full max-w-4xl" onClick={(e) => e.stopPropagation()}>
              <div className="mb-2 flex items-center justify-between text-sm text-white">
                <span className="font-semibold">
                  {cls.label} #{defect.id} · {formatArea(defect.area)}
                </span>
                <span className="flex items-center gap-4">
                  <label className="flex cursor-pointer items-center gap-2 text-xs">
                    <input
                      type="checkbox"
                      className="accent-sky-400"
                      checked={showOutline}
                      onChange={(e) => setShowOutline(e.target.checked)}
                    />
                    AI outline
                  </label>
                  <button type="button" aria-label="Close" onClick={() => setEnlarged(false)}>
                    <X className="h-5 w-5" />
                  </button>
                </span>
              </div>
              <EvidenceImage src={src} shape={shape} showOutline={showOutline} alt="" large />
            </div>
          </div>,
          document.body
        )}
    </section>
  );
};

EvidencePanel.propTypes = {
  manifest: PropTypes.object.isRequired,
  items: PropTypes.arrayOf(
    PropTypes.shape({
      id: PropTypes.oneOfType([PropTypes.number, PropTypes.string]).isRequired,
      category: PropTypes.string,
      area: PropTypes.number,
    })
  ).isRequired,
  index: PropTypes.number.isRequired,
  top: PropTypes.number,
  onIndex: PropTypes.func.isRequired,
  onClose: PropTypes.func.isRequired,
  onOpenPhoto: PropTypes.func.isRequired,
};

export default EvidencePanel;
