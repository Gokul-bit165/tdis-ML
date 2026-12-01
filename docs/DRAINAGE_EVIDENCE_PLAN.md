# Drainage Monitoring — evidence image on click (plan)

Goal: when someone clicks a defect pin or its outline in the Drainage Monitoring tab, show the actual drone photo of
that spot (cropped from the original image) as visual evidence, with the AI outline that can be toggled on and off.
Keep the current "files only" design: no server, no database, cost stays at cents per month.

## 1. What exists today (checked 2026-12-01)

| Item | Where | Notes |
| --- | --- | --- |
| 153 parent drone photos (6000×4000 JPEG, ~10 MB each) | inference machine `/home/ameen/texas_drone/golden_training/model_1_unet_landcover/parent_images` | not on this PC |
| AI masks in pixel coordinates (COCO segmentation) | `.../combined_inference_full_dataset/annotations_inferred_master_6class_coco.json` | upright (EXIF-rotated) frame |
| Pixel → ground projection | `full_stack/backend/generate_gis_predictions.py` (`_features_from`, `project_segment`) + `camera_model.py` | the pixel outline is known here, then **dropped** |
| Unioned defects (what the map shows) | `unioned_points.geojson` / `unioned_polygons.geojson` | keep `image` + `all_images`, but **no pixel location** |
| Portal data | `datatexas/drainage-data/current` (manifest, points, outline tiles) | public read, CORS for the portal |

So the only missing link is: *for each map defect, which photo and which pixel box shows it.* That is cheapest to
record at generation time, on the inference machine, where the photos and masks already are.

## 2. Approach

```
 INFERENCE MACHINE (has the photos)                              AZURE BLOB                 PORTAL TAB
 generate_gis_predictions.py  ── keeps pixel box + outline ──▶ unioned_points.geojson
           │                                                     (+ evidence fields)
 export_evidence.py  ── crops each defect from its best photo ─▶ evidence/<id>.jpg  ──▶ drainage-data/current/evidence/
           │                                                     evidence.json                    │
 prepare_drainage.py ── adds id + evidence flag to points ─────▶ points.geojson, manifest ──▶ click pin/outline
                                                                                                  → evidence panel
```

### 2.1 Record the pixel location (change to `generate_gis_predictions.py`)
- In `_features_from`, add to each raw prediction: `px_bbox` (x0, y0, x1, y1 in the upright frame) and the pixel
  outline `px_poly` (already in `seg`), next to the existing `max_off_nadir_deg` and `low_geometry_confidence`.
- In `generate_unioned_layers`, for each unioned defect pick the **best view** among the contributing predictions:
  the smallest `max_off_nadir_deg` (most top-down, least distorted), tie-break by largest pixel area. Store
  `evidence: {image, px_bbox, px_poly, off_nadir}` on the unioned point/polygon, plus up to 2 extra views for
  merged defects (`detection_count > 1`) so a gallery is possible.
- Fallback if re-running the generator is not possible: invert the camera model (ground → pixel, a pinhole
  projection with the same pose) to find the box from the polygon. Slightly less exact (~0.3–1 m), no COCO needed.

### 2.2 Cut the crops (new `full_stack/backend/export_evidence.py`, runs on the inference machine)
- Open each parent photo once (`ImageOps.exif_transpose`, same frame as the masks), crop every defect it is the best
  view for: box padded 60% on each side, at least 320×320 px so small defects keep context, clamped to the image.
- Save `evidence/<defect id>.jpg`, longest side 800 px, JPEG quality ~78 (≈ 60–90 KB). Save the outline in crop
  pixel coordinates in `evidence.json` (`{id: {w, h, poly, off_nadir, extra: [...]}}`), so the portal draws it as
  an SVG on top and can toggle it — the photo itself stays clean, real evidence.
- Pillow + NumPy only (already in `backend/requirements.txt`). ~3,700 crops from 153 photos: a few minutes.

### 2.3 Package (change to `tdis-drainage/prepare_drainage.py`)
- Add `id` to every point and outline feature, plus `ev: 1` when a crop exists.
- Copy `evidence/` and `evidence.json` into the upload folder; manifest gets `evidence: {count, has_outline: true}`.
- Image URLs carry the survey `?v=` version like the other files, so a new survey never shows old photos.

### 2.4 Upload
- 3,700 files is too many for the portal's upload dialog. Use **Azure Storage Explorer** (free desktop app; drag the
  `evidence` folder into `drainage-data/current`) or one command: `setup_drainage_storage.ps1 -Upload <folder>`
  (extended to upload the `evidence/` subfolder with `upload-batch`). Manifest stays last.

### 2.5 Portal tab
- **Click a pin or an outline** → an evidence panel (left side, same style as the legend card):
  - the cropped photo (lazy-loaded, skeleton while loading), class pin + name, area;
  - toggle **"AI outline"** (SVG outline in the class colour over the photo, on by default);
  - **"View larger"** opens a lightbox with the same image; Esc / click outside closes;
  - small note when the view was oblique (`off_nadir > 35°`): "Taken at an angle; position is approximate";
  - merged defects: thumbnails of the other views to switch between;
  - if the image is missing: "No photo available for this defect" (never a broken image).
- **Click a numbered pin that cannot split** (same spot) → the summary popup gets a strip of up to 6 thumbnails;
  clicking one opens its evidence panel. Groups that can split keep zooming in, as today.
- Only `drainageService.evidenceUrl(manifest, id)` and `getEvidenceIndex(manifest)` are new in the service;
  `evidence.json` (~0.5 MB, outlines in crop pixels) is fetched once, on the first click.

## 3. Cost and size

| | Estimate |
| --- | --- |
| Crops | ~3,700 × ~75 KB ≈ **280 MB** per survey |
| Storage (Blob hot, LRS) | ≈ $0.006 / month per survey |
| Downloads | only clicked images (~75 KB each); first 100 GB/month egress is free |
| Total added | **under $0.05 / month** — no server, database or job |

## 4. Decisions needed

1. **Privacy.** Some defects sit next to private homes (pools and back gardens are visible in the drone photos).
   The container is public: anyone with an image URL can open it. Options:
   a. accept, with tight crops (default plan; crops show ~10–30 m around the defect, not whole properties);
   b. blur everything outside the channel/bank buffer before saving (more work, needs a channel mask);
   c. keep evidence private and serve it through short-lived links (needs a small function, a few $/month).
2. **Where the export runs.** On the inference machine (recommended: the photos and masks are there), or copy the 153
   photos (~1.5 GB) + the COCO file to this PC and run it here.
3. **Merged defects.** One best view only, or best + up to 2 more (adds ~30% storage)?
4. **AI outline on by default** in the panel, or photo first and outline on demand?

## 5. Steps and effort

| # | Step | Where | Effort |
| --- | --- | --- | --- |
| 1 | Keep pixel box/outline + best view in `generate_gis_predictions.py`; re-run it | inference machine | 0.5 day |
| 2 | `export_evidence.py` (crops + `evidence.json`), check 20 random crops by eye against the map | inference machine | 0.5 day |
| 3 | `prepare_drainage.py`: ids, evidence flag, copy evidence; extend upload script | repo | 2 h |
| 4 | Evidence panel, outline toggle, lightbox, thumbnails in group popup; service + tests | portal | 1 day |
| 5 | Upload a survey with evidence, verify CORS/sizes, screenshots, deploy with `deploy_frontend.ps1` | Azure | 2 h |

Acceptance: clicking 20 random pins of each class shows a photo where the AI outline sits on the visible defect;
a missing photo shows the fallback text; the tab's first load does not get slower (images load only on click).
