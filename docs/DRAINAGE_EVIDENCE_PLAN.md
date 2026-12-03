# Drainage Monitoring — drone photo evidence and photo explorer

Built 2026-12-01. Clicking a defect pin or outline on the Drainage Monitoring map opens the drone photo it was
detected in (cropped, with the AI outline switchable). A new **Photos** section lists every drone photo with its AI
outlines and metadata; any photo or defect there links back to the map. Still "files only": no server or database.

## 1. How it works

```
 INFERENCE MACHINE (has the photos)                         AZURE BLOB drainage-data/current      PORTAL TAB
 full_stack/backend/export_evidence.py ──▶ photos.json, evidence.json,           ──▶ Map: pin/outline click
   (map defect → pixels: inverse of camera_model)  photos/<slug>.jpg (+ _t thumb)          → evidence panel
 tdis-drainage/prepare_drainage.py --evidence ──▶ + manifest/points/outline tiles  ──▶ Photos: gallery → viewer
                                                                                         → "show on map"
```

- **Map → photo geometry.** `camera_model.CameraPose.wgs_to_upright` is the exact inverse of the projection that
  placed the AI masks on the map (round trip < 0.0001 px on 152/153 photos; the other is a banked-turn frame beyond
  the model's 70° clamp). Checked visually on photo 00016: the projected outlines trace the AI's mask pixel for pixel.
- **Best view per defect.** Among the photos the AI detected the defect in, the most top-down one whose frame
  contains the defect (views over 65° from vertical are skipped). Up to 2 other photos are listed as "Also seen in".
- **Files** (`export_evidence.py` output, copied by `prepare_drainage.py --evidence`):

| File | Content | Size (full survey, estimated) |
| --- | --- | --- |
| `photos.json` | 153 photos: flight, position, height, heading, tilt, accuracy, footprint, and each map defect's outline in 0..1 photo coordinates | 3.3 MB (fetched when Photos opens) |
| `evidence.json` | per defect: best photo, crop box, outline in crop coordinates, viewing angle, other photos | 1.7 MB (fetched on first pin click) |
| `photos/<slug>.jpg`, `<slug>_t.jpg` | photo at 1600 px (viewer opens with it) and 480 px (gallery card) | ≈ 50 MB |
| `photos/<slug>/<level>/<x>_<y>.jpg` | zoom tiles, 512 px, JPEG 85: level 0 = full 6000×4000 (96 tiles), level 1 = half (24) | ≈ 18,000 files, ≈ 1.2 GB |
| `evidence/<id>.jpg` | defect crop with context, up to 800 px at original resolution, JPEG 90 | ≈ 3,500 × 100 KB ≈ 350 MB |

Photos and crops are saved clean; outlines are drawn by the portal (SVG) so they can be switched off.
Cost: ≈ 1.6 GB stored ≈ $0.04/month; images and tiles are downloaded only when someone opens or zooms them.

**Image quality.** Photos are 3.9 cm/pixel (120 m, 12 mm lens). Crops keep the original pixels for anything up to
~31 m across. The viewer starts from the 1600 px image (~15 cm/px) and, when zoomed, loads only the tiles on screen
from the half- or full-resolution level, down to the original pixels (up to 2 screen px per photo px, ~13×).

## 2. Portal UI

- **Map / Photos switch** (top left), shown when the survey has photos.
- **Evidence panel** (map, left): class pin, defect id, area; crop with the outline (skeleton while loading;
  "photo not published yet" when only metadata exists); *AI outline* switch; *View larger* (full-screen, Esc closes);
  warning when photographed more than 35° from vertical; *Open full photo*; "Also seen in" thumbnails.
  A numbered pin that cannot split pages through its defects (largest first, ← →). A ring marks the selected pin.
- **Photos section**: cards with thumbnail + outlines (striped placeholder with outlines when the photo isn't
  published), defect count and per-class pins; search, flight filter, class chips, "With image only".
- **Photo viewer**: zoomable to the original pixels (scroll at the cursor, drag to pan, double-click / Shift+double-click,
  + / − / 0 keys, buttons; picking a defect in the list or arriving from a map pin zooms to it), with all outlines (hover highlights, click selects), metadata
  (flight, position, height above ground, heading, camera tilt, position accuracy, PPK/autopilot), defects grouped by
  class with "Map" links, *Show defect on map* (flies there, opens its evidence) and *Show photo area on map*
  (dashed footprint + chip with "Open photo"). ← → page photos, Esc returns to the gallery.

Code: `src/components/drainage/` (`EvidencePanel`, `PhotoExplorer`, `PhotoViewer`, `ZoomablePhoto` + `zoomMath`,
`DefectShapes`, `drainageFormat`), `DrainageMonitoringTab.jsx`, `services/drainageService.js`; tests in
`tests/features/components/drainage/`, `DrainageMonitoringTab.test.jsx`, `services/drainageService.test.js`.

## 3. Runbook (each survey)

On the inference machine (it has the photos):
```bash
cd full_stack/backend
python export_evidence.py --photos /home/ameen/texas_drone/golden_training/model_1_unet_landcover/parent_images \
                          --out ./evidence_out
python <tids>/tdis-drainage/prepare_drainage.py --data data --evidence ./evidence_out \
                          --out ./drainage_upload --name clear-creek-2026-12
```
Then upload `drainage_upload` (≈ 22,000 files, ≈ 1.6 GB): **Azure Storage Explorer** (drag the folder's contents into
`datatexas > drainage-data > current`, upload `manifest.json` last) or
`deploy/azure/setup_drainage_storage.ps1 -Upload ./drainage_upload` (does the ordering itself), and check with
`node tdis-drainage/verify_drainage.mjs https://datatexas.blob.core.windows.net/drainage-data/current`.
The frontend needs a redeploy once (`deploy/azure/deploy_frontend.ps1`) to get the new UI; later surveys don't.

Requirements: Python with numpy, pyproj, shapely, Pillow (already in `full_stack/backend/requirements.txt`).
Runtime: ~4 s without photos; a few minutes with all 153 full-size photos.

## 4. Status (2026-12-01)

- **Live.** Frontend deployed; survey `clear-creek-2026-11` published with **50 of 153 photos** at first (all 153 since 2 December, see below) (from
  `C:\Users\Admin\Downloads\drainage_img`): 816 defect crops and zoom tiles, 6,938 files, 492 MB in
  `datatexas/drainage-data/current`. JSON/GeoJSON are stored gzip-compressed (photo index 3.3 MB → 0.98 MB;
  the gallery loads in ~4 s instead of ~36 s on a slow link).
- Build folders: `C:\Users\Admin\Downloads\drainage_build\evidence_out` and `...\drainage_upload`.
- **All 153 photos published 2 December 2026** (22,202 files, 1.6 GB; 3,514 defect crops; upload took about 4 hours). 21 downloaded "Mary's Creek" files had `_` instead of the apostrophe and were renamed in a linked copy (`drainage_build/photos_named`) before export.
- Privacy decision (2026-12-01): option (a), publish full photos, zoom tiles and crops.

## 5. Privacy

The container is public-read (anyone with an image's URL can open it; listing stays private). Full photos show
houses, gardens and pools next to the channels. Options: (a) publish as is; (b) publish only the defect crops and
not the full photos (Photos section then shows outlines on the striped placeholder); (c) blur outside a buffer
around the channels before export; (d) keep photos private behind short-lived links (small function, a few $/month).
