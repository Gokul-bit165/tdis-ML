/**
 * @fileoverview "Photos" section of the Drainage Monitoring tab: every drone photo of the survey as a card
 * with its AI outlines and defect counts, filterable by flight, class and search. A card opens PhotoViewer;
 * from there a photo or a defect can be shown on the map.
 */

import React, { useEffect, useMemo, useState } from 'react';
import PropTypes from 'prop-types';
import { ImageOff, Images, Search } from 'lucide-react';
import {
  DRAINAGE_GROUPS,
  OTHER_CLASS,
  drainageClassIconUrl,
  groupIdFor,
} from '../../config/drainageConfig';
import { drainagePhotoUrl, getDrainagePhotoIndex } from '../../services/drainageService';
import DefectShapes from './DefectShapes';
import PhotoViewer from './PhotoViewer';
import { frameLabel } from './drainageFormat';

const countsByClass = (defects) => {
  const c = {};
  defects.forEach((d) => {
    const g = groupIdFor(d.c);
    c[g] = (c[g] ?? 0) + 1;
  });
  return c;
};

const PhotoCard = ({ manifest, photo, classes, onOpen }) => {
  const [loaded, setLoaded] = useState(false);
  const [failed, setFailed] = useState(false);
  const counts = useMemo(() => countsByClass(photo.defects), [photo]);
  const shapes = useMemo(
    () => photo.defects.filter((d) => classes.includes(groupIdFor(d.c))),
    [photo, classes]
  );
  const showImage = photo.has_photo && !failed;
  return (
    <button
      type="button"
      onClick={onOpen}
      aria-label={`Open photo ${photo.name}`}
      className="group flex flex-col overflow-hidden rounded-xl bg-white text-left shadow-sm ring-1 ring-black/5 transition duration-200 hover:-translate-y-0.5 hover:shadow-lg focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-600"
    >
      <div
        className="relative w-full overflow-hidden bg-slate-200"
        style={{ aspectRatio: photo.aspect }}
      >
        {showImage ? (
          <>
            {!loaded && <div className="absolute inset-0 animate-pulse bg-slate-200" />}
            <img
              src={drainagePhotoUrl(manifest, photo.slug, 'thumb')}
              alt=""
              loading="lazy"
              className={`absolute inset-0 h-full w-full object-fill transition duration-300 group-hover:scale-[1.02] ${
                loaded ? 'opacity-100' : 'opacity-0'
              }`}
              onLoad={() => setLoaded(true)}
              onError={() => setFailed(true)}
            />
          </>
        ) : (
          <div className="absolute inset-0 bg-[repeating-linear-gradient(45deg,#e2e8f0_0,#e2e8f0_10px,#eef2f7_10px,#eef2f7_20px)]">
            <span className="absolute bottom-2 left-2 flex items-center gap-1 rounded bg-white/85 px-1.5 py-0.5 text-[10px] text-slate-600">
              <ImageOff className="h-3 w-3" aria-hidden /> Photo not published
            </span>
          </div>
        )}
        {(loaded || !showImage) && <DefectShapes shapes={shapes} />}
        <span className="absolute right-2 top-2 rounded-full bg-black/60 px-2 py-0.5 text-[10px] font-semibold text-white backdrop-blur">
          {photo.defects.length} defect{photo.defects.length === 1 ? '' : 's'}
        </span>
      </div>
      <div className="flex flex-1 flex-col gap-1.5 p-3">
        <div className="flex items-baseline justify-between gap-2">
          <span className="truncate text-xs font-semibold text-[#324755]" title={photo.flight}>
            {photo.flight}
          </span>
          <span className="shrink-0 text-[11px] text-[#324755]/60">{frameLabel(photo.name)}</span>
        </div>
        <div className="flex flex-wrap gap-1">
          {DRAINAGE_GROUPS.filter((g) => counts[g.id]).map((g) => (
            <span
              key={g.id}
              title={g.label}
              className="flex items-center gap-0.5 rounded-full bg-slate-100 py-0.5 pl-0.5 pr-1.5 text-[10px] font-semibold tabular-nums text-[#324755]"
            >
              <img src={drainageClassIconUrl(g)} alt="" className="h-4 w-3.5" />
              {counts[g.id]}
            </span>
          ))}
        </div>
      </div>
    </button>
  );
};

PhotoCard.propTypes = {
  manifest: PropTypes.object.isRequired,
  photo: PropTypes.object.isRequired,
  classes: PropTypes.arrayOf(PropTypes.string).isRequired,
  onOpen: PropTypes.func.isRequired,
};

const ALL_IDS = DRAINAGE_GROUPS.map((g) => g.id);

const PhotoExplorer = ({
  manifest,
  defectInfo,
  top = 64,
  target,
  onTargetUsed,
  onShowDefect,
  onShowPhoto,
}) => {
  const [photos, setPhotos] = useState(null);
  const [error, setError] = useState(null);
  const [query, setQuery] = useState('');
  const [flight, setFlight] = useState('');
  const [classes, setClasses] = useState(ALL_IDS);
  const [publishedOnly, setPublishedOnly] = useState(false);
  const [open, setOpen] = useState(null); // { slug, defectId }

  useEffect(() => {
    let cancelled = false;
    getDrainagePhotoIndex(manifest)
      .then((list) => !cancelled && setPhotos(list))
      .catch((e) => !cancelled && setError(e.message));
    return () => {
      cancelled = true;
    };
  }, [manifest]);

  // Opened from the map ("Open full photo"): show that photo straight away.
  useEffect(() => {
    if (!target || !photos) return;
    setOpen({ slug: target.slug, defectId: target.defectId ?? null });
    onTargetUsed();
  }, [target, photos, onTargetUsed]);

  const flights = useMemo(() => [...new Set((photos ?? []).map((p) => p.flight))].sort(), [photos]);
  const hasOther = useMemo(
    () => (photos ?? []).some((p) => p.defects.some((d) => groupIdFor(d.c) === OTHER_CLASS.id)),
    [photos]
  );
  const chips = DRAINAGE_GROUPS.filter((g) => g.id !== OTHER_CLASS.id || hasOther);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    const allClasses = chips.every((g) => classes.includes(g.id));
    return (photos ?? []).filter(
      (p) =>
        (!flight || p.flight === flight) &&
        (!publishedOnly || p.has_photo) &&
        (!q || p.name.toLowerCase().includes(q) || p.flight.toLowerCase().includes(q)) &&
        (allClasses || p.defects.some((d) => classes.includes(groupIdFor(d.c))))
    );
  }, [photos, query, flight, publishedOnly, classes, chips]);

  // The viewer pages through the current filter; a photo opened from the map may be outside it.
  const viewerList = useMemo(() => {
    if (!open) return filtered;
    return filtered.some((p) => p.slug === open.slug)
      ? filtered
      : (photos ?? []).filter((p) => p.slug === open.slug);
  }, [open, filtered, photos]);
  const viewerIndex = open ? viewerList.findIndex((p) => p.slug === open.slug) : -1;

  const published = (photos ?? []).filter((p) => p.has_photo).length;
  const allClassesOn = chips.every((g) => classes.includes(g.id));
  const toggleClass = (id) =>
    setClasses((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));

  return (
    <section
      // Below the tab bar (z-20) and the disclaimer footer (z-15), above the map and its controls.
      className="dm-fade-in absolute inset-x-0 bottom-0 z-[14] flex flex-col bg-slate-50 pb-12"
      style={{ top }}
      aria-label="Drone photos"
    >
      {/* Left padding leaves room for the Map/Photos switch, which floats over this header. */}
      <div className="border-b border-slate-200 bg-white py-3 pl-60 pr-4 shadow-sm">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <div className="flex items-center gap-2">
            <Images className="h-5 w-5 text-[#324755]" aria-hidden />
            <h3 className="text-base font-bold text-[#324755]">Drone photos</h3>
            {photos && (
              <span className="text-xs text-[#324755]/60">
                {filtered.length} of {photos.length} · {published} with image
              </span>
            )}
          </div>
          <label className="relative ml-auto">
            <Search className="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search photo or flight"
              aria-label="Search photos"
              className="w-52 rounded-md border border-slate-300 py-1.5 pl-7 pr-2 text-xs focus:border-sky-500 focus:outline-none focus:ring-1 focus:ring-sky-500"
            />
          </label>
          <select
            value={flight}
            onChange={(e) => setFlight(e.target.value)}
            aria-label="Flight"
            className="rounded-md border border-slate-300 bg-white py-1.5 pl-2 pr-6 text-xs focus:border-sky-500 focus:outline-none"
          >
            <option value="">All flights ({flights.length})</option>
            {flights.map((f) => (
              <option key={f} value={f}>
                {f}
              </option>
            ))}
          </select>
          <label className="flex cursor-pointer items-center gap-1.5 text-xs text-[#324755]">
            <input
              type="checkbox"
              className="accent-sky-700"
              checked={publishedOnly}
              onChange={(e) => setPublishedOnly(e.target.checked)}
            />
            With image only
          </label>
        </div>
        <div
          className="mt-2 flex flex-wrap items-center gap-1.5"
          aria-label="Filter by defect class"
        >
          {chips.map((g) => {
            const on = classes.includes(g.id);
            return (
              <button
                key={g.id}
                type="button"
                aria-pressed={on}
                onClick={() => toggleClass(g.id)}
                className={`flex items-center gap-1 rounded-full border py-0.5 pl-1 pr-2.5 text-[11px] font-medium transition-all duration-200 ${
                  on
                    ? 'border-transparent text-white shadow-sm'
                    : 'border-slate-300 bg-white text-[#324755]/50'
                }`}
                style={on ? { background: g.color } : undefined}
              >
                <img
                  src={drainageClassIconUrl(g)}
                  alt=""
                  className={`h-4 w-3.5 rounded-full bg-white/90 transition ${on ? '' : 'grayscale opacity-60'}`}
                />
                {g.label}
              </button>
            );
          })}
          <button
            type="button"
            className="ml-1 text-[11px] text-sky-700 hover:underline"
            onClick={() => setClasses(allClassesOn ? [] : ALL_IDS)}
          >
            {allClassesOn ? 'Clear' : 'All'}
          </button>
        </div>
      </div>

      <div className="relative min-h-0 flex-1 overflow-y-auto p-4">
        {error && <p className="text-sm text-red-600">{error}</p>}
        {!photos && !error && (
          <div className="grid grid-cols-[repeat(auto-fill,minmax(220px,1fr))] gap-4">
            {Array.from({ length: 8 }, (_, i) => (
              <div key={i} className="aspect-[3/2] animate-pulse rounded-xl bg-slate-200" />
            ))}
          </div>
        )}
        {photos && filtered.length === 0 && (
          <p className="py-16 text-center text-sm text-[#324755]/60">
            No photos match these filters.
          </p>
        )}
        {photos && filtered.length > 0 && (
          <div
            className="grid grid-cols-[repeat(auto-fill,minmax(220px,1fr))] gap-4"
            aria-label="Photo gallery"
          >
            {filtered.map((p) => (
              <PhotoCard
                key={p.slug}
                manifest={manifest}
                photo={p}
                classes={classes}
                onOpen={() => setOpen({ slug: p.slug, defectId: null })}
              />
            ))}
          </div>
        )}
      </div>

      {open && viewerIndex >= 0 && (
        <PhotoViewer
          key={open.slug + (open.defectId ?? '')}
          manifest={manifest}
          photos={viewerList}
          index={viewerIndex}
          onIndex={(i) => setOpen({ slug: viewerList[i].slug, defectId: null })}
          initialDefectId={open.defectId}
          defectInfo={defectInfo}
          onClose={() => setOpen(null)}
          onShowDefect={onShowDefect}
          onShowPhoto={onShowPhoto}
        />
      )}
    </section>
  );
};

PhotoExplorer.propTypes = {
  manifest: PropTypes.object.isRequired,
  defectInfo: PropTypes.instanceOf(Map).isRequired,
  top: PropTypes.number,
  target: PropTypes.shape({ slug: PropTypes.string, defectId: PropTypes.any }),
  onTargetUsed: PropTypes.func.isRequired,
  onShowDefect: PropTypes.func.isRequired,
  onShowPhoto: PropTypes.func.isRequired,
};

export default PhotoExplorer;
