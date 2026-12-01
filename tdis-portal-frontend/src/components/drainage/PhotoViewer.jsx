/**
 * @fileoverview One drone photo, large, with every AI defect outline on it and the photo's metadata.
 * The photo zooms down to the original pixels (ZoomablePhoto). Clicking an outline selects that defect; picking it
 * in the list also zooms to it; "Show on map" jumps to it in the map view.
 * Arrow keys page through the photos of the current gallery filter; Esc closes.
 */

import React, { useEffect, useMemo, useState } from 'react';
import PropTypes from 'prop-types';
import { ArrowLeft, Camera, ChevronLeft, ChevronRight, MapPin, MapPinned } from 'lucide-react';
import {
  DRAINAGE_GROUPS,
  drainageClassIconUrl,
  getDrainageClass,
  groupIdFor,
} from '../../config/drainageConfig';
import DefectShapes from './DefectShapes';
import ZoomablePhoto from './ZoomablePhoto';
import {
  coordLabel,
  formatArea,
  frameLabel,
  headingLabel,
  positioningLabel,
} from './drainageFormat';

const Meta = ({ label, children }) => (
  <>
    <dt className="text-[#324755]/55">{label}</dt>
    <dd className="text-right font-medium tabular-nums">{children}</dd>
  </>
);
Meta.propTypes = { label: PropTypes.string.isRequired, children: PropTypes.node };

const PhotoViewer = ({
  manifest,
  photos,
  index,
  onIndex,
  initialDefectId = null,
  defectInfo,
  onClose,
  onShowDefect,
  onShowPhoto,
}) => {
  const photo = photos[index];
  const [selected, setSelected] = useState(initialDefectId);
  const [hover, setHover] = useState(null);
  const [showOutlines, setShowOutlines] = useState(true);
  const [focusBox, setFocusBox] = useState(null); // zoom target, set when a defect is picked in the list

  const boxOf = (id) => {
    const d = photo?.defects.find((x) => x.id === id);
    if (!d) return null;
    const pts = d.p.flat();
    const xs = pts.map((q) => q[0]);
    const ys = pts.map((q) => q[1]);
    return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
  };

  useEffect(() => {
    setSelected((s) => (photo?.defects.some((d) => d.id === s) ? s : null));
  }, [photo]);

  // Opened for a specific defect (from the map): zoom to it once the photo is laid out.
  useEffect(() => {
    if (initialDefectId != null) setFocusBox(boxOf(initialDefectId));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- on open only
  }, []);

  const pickDefect = (id) => {
    setSelected(id);
    setFocusBox(boxOf(id));
  };

  useEffect(() => {
    const onKey = (e) => {
      if (e.key === 'Escape') onClose();
      if (e.key === 'ArrowRight' && index < photos.length - 1) onIndex(index + 1);
      if (e.key === 'ArrowLeft' && index > 0) onIndex(index - 1);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [index, photos.length, onClose, onIndex]);

  // Defects in this photo, grouped by class in legend order.
  const byClass = useMemo(() => {
    const groups = new Map(DRAINAGE_GROUPS.map((g) => [g.id, []]));
    (photo?.defects ?? []).forEach((d) => groups.get(groupIdFor(d.c)).push(d));
    return [...groups.entries()].filter(([, list]) => list.length);
  }, [photo]);

  if (!photo) return null;
  const focus = hover ?? selected;
  const focusInfo = focus != null ? defectInfo.get(focus) : null;
  const focusClass =
    focus != null ? getDrainageClass(photo.defects.find((d) => d.id === focus)?.c) : null;

  return (
    <div
      className="dm-fade-in absolute inset-x-0 top-0 bottom-11 z-10 flex flex-col bg-slate-900 text-white lg:flex-row"
      role="dialog"
      aria-label={`Photo ${photo.name}`}
    >
      {/* Photo */}
      <div className="relative flex min-h-0 flex-1 flex-col p-3 lg:p-4">
        {/* Left margin: the Map/Photos switch floats over this corner. */}
        <div className="mb-2 flex items-center gap-2 pl-56 text-sm">
          <button
            type="button"
            className="flex items-center gap-1 rounded-md px-2 py-1 text-white/80 hover:bg-white/10 hover:text-white"
            onClick={onClose}
          >
            <ArrowLeft className="h-4 w-4" aria-hidden /> All photos
          </button>
          <span className="truncate font-semibold">
            {photo.flight} · {frameLabel(photo.name)}
          </span>
          <span className="ml-auto text-xs tabular-nums text-white/60">
            {index + 1} / {photos.length}
          </span>
        </div>

        <div className="relative min-h-0 flex-1">
          <ZoomablePhoto
            key={photo.slug}
            manifest={manifest}
            photo={photo}
            focusBox={focusBox}
            overlay={
              showOutlines && (
                <DefectShapes
                  shapes={photo.defects}
                  highlightId={selected}
                  hoverId={hover}
                  dimOthers
                  onSelect={(id) => setSelected((s) => (s === id ? null : id))}
                  onHover={setHover}
                />
              )
            }
          />
          {focusInfo && focusClass && (
            <div className="pointer-events-none absolute left-3 top-3 z-10 flex items-center gap-2 rounded-md bg-black/70 px-2.5 py-1.5 text-xs backdrop-blur">
              <img src={drainageClassIconUrl(focusClass)} alt="" className="h-5 w-4" />
              <span className="font-semibold">{focusClass.label}</span>
              <span className="text-white/70">
                #{focus} · {formatArea(focusInfo.area)}
              </span>
            </div>
          )}
          <button
            type="button"
            aria-label="Previous photo"
            disabled={index === 0}
            className="absolute left-1 top-1/2 z-10 -translate-y-1/2 rounded-full bg-black/40 p-2 transition hover:bg-black/60 disabled:opacity-0"
            onClick={() => onIndex(index - 1)}
          >
            <ChevronLeft className="h-5 w-5" />
          </button>
          <button
            type="button"
            aria-label="Next photo"
            disabled={index === photos.length - 1}
            className="absolute right-1 top-1/2 z-10 -translate-y-1/2 rounded-full bg-black/40 p-2 transition hover:bg-black/60 disabled:opacity-0"
            onClick={() => onIndex(index + 1)}
          >
            <ChevronRight className="h-5 w-5" />
          </button>
        </div>

        <div className="mt-2 flex flex-wrap items-center gap-3 text-xs text-white/80">
          <label className="flex cursor-pointer items-center gap-2">
            <input
              type="checkbox"
              className="accent-sky-400"
              checked={showOutlines}
              onChange={(e) => setShowOutlines(e.target.checked)}
            />
            AI outlines
          </label>
          <span className="text-white/50">
            Scroll or double-click to zoom, drag to move. Click an outline to select it.
          </span>
          {selected != null && (
            <button
              type="button"
              className="ml-auto flex items-center gap-1.5 rounded-md bg-sky-600 px-3 py-1.5 font-semibold text-white shadow hover:bg-sky-500"
              onClick={() => onShowDefect(selected)}
            >
              <MapPin className="h-4 w-4" aria-hidden /> Show defect #{selected} on map
            </button>
          )}
        </div>
      </div>

      {/* Metadata + defects */}
      <aside className="flex max-h-[45%] w-full shrink-0 flex-col overflow-hidden bg-white text-[#324755] lg:max-h-none lg:w-80">
        <div className="border-b border-slate-100 p-4">
          <div className="mb-3 flex items-center gap-2">
            <Camera className="h-4 w-4 text-[#324755]/60" aria-hidden />
            <h4 className="truncate text-sm font-bold" title={photo.name}>
              {photo.name}
            </h4>
          </div>
          <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs">
            <Meta label="Flight">{photo.flight}</Meta>
            <Meta label="Position">{coordLabel(photo.lat, photo.lon)}</Meta>
            <Meta label="Height above ground">{photo.agl != null ? `${photo.agl} m` : '—'}</Meta>
            <Meta label="Heading">{headingLabel(photo.yaw)}</Meta>
            <Meta label="Camera tilt">
              {photo.pitch != null ? `${Math.abs(photo.pitch).toFixed(1)}°` : '—'}
            </Meta>
            <Meta label="Position accuracy">{photo.h_acc != null ? `±${photo.h_acc} m` : '—'}</Meta>
            <Meta label="Positioning">{positioningLabel(photo.source)}</Meta>
          </dl>
          <button
            type="button"
            className="mt-3 flex w-full items-center justify-center gap-2 rounded-md bg-[#324755] px-3 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#25363f]"
            onClick={() => onShowPhoto(photo)}
          >
            <MapPinned className="h-4 w-4" aria-hidden /> Show photo area on map
          </button>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto p-4">
          <h5 className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-[#324755]/60">
            Defects in this photo ({photo.defects.length})
          </h5>
          {byClass.length === 0 && (
            <p className="text-xs text-[#324755]/60">No defects detected.</p>
          )}
          <div className="space-y-3" aria-label="Defects in this photo">
            {byClass.map(([groupId, list]) => {
              const cls = getDrainageClass(list[0].c);
              return (
                <div key={groupId}>
                  <div className="mb-1 flex items-center gap-2 text-xs font-semibold">
                    <img src={drainageClassIconUrl(cls)} alt="" className="h-5 w-4" />
                    {cls.label}
                    <span
                      className="ml-auto rounded-full px-1.5 text-[10px] text-white"
                      style={{ background: cls.color }}
                    >
                      {list.length}
                    </span>
                  </div>
                  <ul className="space-y-0.5">
                    {list.map((d) => (
                      <li
                        key={d.id}
                        className={`group flex items-center gap-2 rounded px-2 py-1 text-xs transition-colors ${
                          d.id === selected ? 'bg-sky-50 ring-1 ring-sky-200' : 'hover:bg-slate-50'
                        }`}
                        onMouseEnter={() => setHover(d.id)}
                        onMouseLeave={() => setHover(null)}
                      >
                        <button
                          type="button"
                          className="flex-1 text-left"
                          title="Select and zoom to this defect"
                          onClick={() => (d.id === selected ? setSelected(null) : pickDefect(d.id))}
                        >
                          #{d.id} · {formatArea(defectInfo.get(d.id)?.area)}
                        </button>
                        <button
                          type="button"
                          className="flex items-center gap-1 text-sky-700 opacity-70 hover:underline group-hover:opacity-100"
                          aria-label={`Show defect ${d.id} on map`}
                          onClick={() => onShowDefect(d.id)}
                        >
                          <MapPin className="h-3.5 w-3.5" aria-hidden /> Map
                        </button>
                      </li>
                    ))}
                  </ul>
                </div>
              );
            })}
          </div>
        </div>
      </aside>
    </div>
  );
};

PhotoViewer.propTypes = {
  manifest: PropTypes.object.isRequired,
  photos: PropTypes.array.isRequired,
  index: PropTypes.number.isRequired,
  onIndex: PropTypes.func.isRequired,
  initialDefectId: PropTypes.oneOfType([PropTypes.number, PropTypes.string]),
  defectInfo: PropTypes.instanceOf(Map).isRequired,
  onClose: PropTypes.func.isRequired,
  onShowDefect: PropTypes.func.isRequired,
  onShowPhoto: PropTypes.func.isRequired,
};

export default PhotoViewer;
