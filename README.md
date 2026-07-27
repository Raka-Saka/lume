# Lume

A self-owned, no-subscription photographer pipeline for Canon and Nikon RAW. Built to replace Lightroom for one photographer's workflow, with social-media output as a first-class concern. Photoshop/Illustrator/After Effects are explicitly **not** in scope — use Krita / Inkscape / DaVinci Resolve for those.

CLI: `lume ui` (or the legacy alias `nikonb ui`). Python package is still `nikonb`
under the hood (avoids a disruptive package rename).

## Status (last updated 2026-05-11)

Local adjustments — the biggest remaining gap against Lightroom — are in, along
with the workflow polish that came out of the last round of real use.

**Library / culling**
- [x] SQLite catalog (`<root>/.nikonb/catalog.db`), content-hash IDs (survive renames/moves)
- [x] RAW walker (.CR2, .CR3, .NEF, .NRW), EXIF extraction, embedded-JPEG preview cache
- [x] Thumbnail grid, ratings, pick/reject, **5-color labels** (red/yellow/green/blue/purple)
- [x] **Auto-advance** after rating
- [x] **Live histogram** (R/G/B + luminance) above the right tabs
- [x] **Zoomable / pannable loupe** (Fit, 100% toggle, scroll-wheel zoom, drag-pan)
- [x] Filter dropdown: All / Picks only / Hide rejects / 4+ stars

**Develop**
- [x] White balance: As shot / Auto / Daylight / Cloudy / Shade / Tungsten / Fluorescent / Flash / **Custom Kelvin** (1500–50000K) + temp/tint fine-tune
- [x] Tone: exposure, contrast, highlights, shadows, whites, blacks
- [x] Presence: clarity, dehaze, texture
- [x] Color: saturation, vibrance, **8-color HSL** (hue/sat/lum each)
- [x] Tone curve (luminance, JSON-stored)
- [x] **Detail**: sharpening (amount + radius), noise reduction (luminance + color)
- [x] **Effects**: vignette (amount + feather), grain (amount + size)
- [x] **Crop tool** with rectangle overlay, drag handles, aspect lock, rule-of-thirds guides
- [x] **Straighten** (rotate ±45°)
- [x] **Auto WB** + **Auto tone** (one click)
- [x] **Develop presets** (save / apply / delete; stored in `~/.nikonb/develop_presets/`)
- [x] **Copy / paste develop settings** between photos
- [x] **Sync settings** to multi-selection
- [x] **Before / after toggle** (\\ key)
- [x] XMP sidecars (`<raw>.xmp`) — survive catalog rebuild, sync trivially
- [x] Threaded preview rendering (latest-wins, no UI freeze on slider drag)

**Output**
- [x] Social-media presets (IG square 1:1, IG portrait 4:5, IG story 9:16, TikTok 9:16, X 16:9, X portrait, Pinterest 2:3, Web 2048)
- [x] **Watermark** (text, position, opacity)
- [x] **Output sharpening** for screen
- [x] **Color-space tag** (sRGB / Display P3 / Adobe RGB)
- [x] Caption / alt-text / hashtag fields → optional sibling `.caption.txt`

**Look & feel**
- [x] Dark Fusion theme (no more Windows-Explorer chrome)
- [x] Three-pane layout: grid · viewer · histogram + Info/Develop tabs

**Local adjustments**
- [x] Radial mask with drag-handles, rotation, feather, invert
- [x] Graduated (linear) mask with drag endpoints
- [x] 13 local edit sliders per mask (exposure, contrast, tone region, WB, saturation, clarity, dehaze, sharpen, NR)
- [x] Multiple masks per photo, persist in catalog + XMP sidecar

**Quality of life**
- [x] Auto-open last catalog on launch (`~/.nikonb/config.json`)
- [x] Sort by: date / filename / rating / orientation (landscape or portrait first)
- [x] Tags / categories column with toolbar tag filter
- [x] Clipping overlay (J key — red on blown highlights, blue on crushed shadows)
- [x] Per-photo edit history with Ctrl+Z / Ctrl+Shift+Z (or Ctrl+Y) for undo / redo
- [x] PCHIP-smooth tone curves (monotonic cubic, like Lightroom)
- [x] Vignette / grain effects moved to display space and strengthened so they're actually visible

**Still gaps (deferred / known)**
- [ ] **Brush masks** (per-pixel painted local adjustments)
- [ ] Compare 2-up / survey N-up views
- [ ] Spot removal / heal
- [ ] Lens corrections (CA, auto-vignette by lens model)
- [ ] Folder tree, collections, smart collections, keywords-vs-tags distinction
- [ ] Tethered shooting, panorama / HDR merge, map / geotag view
- [ ] Phone companion + sync (still blocked on Android / iOS / both decision)
- [ ] **Automated tests** — the render pipeline is currently verified by eye against
      Lightroom output on a reference set, not by an automated suite

### UI keyboard shortcuts

| Key | Action |
|-----|--------|
| G | Switch to Library module |
| D | Switch to Develop module |
| 0–5 | Set rating |
| 6–9 | Toggle color label (red / yellow / green / blue) |
| P / X / U | Pick / reject / unflag |
| F | Fit image to window |
| Z | Toggle 100% zoom |
| + / − | Zoom in / out |
| C | Toggle crop tool |
| J | Toggle clipping overlay (highlights red / shadows blue) |
| \\ | Before / after toggle |
| Ctrl+Z | Undo |
| Ctrl+Shift+Z or Ctrl+Y | Redo |
| Enter | Apply current crop |
| Esc | Cancel current crop |
| Ctrl+Shift+C | Copy develop settings |
| Ctrl+Shift+V | Paste develop settings |
| Ctrl+Alt+S | Sync settings to multi-selection |
| ←/→/↑/↓ | Navigate grid |
| Double-click slider | Reset slider to default |

Rating / pick / color shortcuts are scoped to the grid pane so they don't fire while
you're typing in caption / alt-text / hashtag fields.

### Architecture

```
nikonb/
  catalog.py        SQLite schema + open_catalog() context manager + migrations
  ingest.py         RAW walker, hash, EXIF, preview extraction; reads XMP sidecars
  develop/
    edits.py        Edits dataclass — 30+ fields, JSON serialisation
    render.py       rawpy demosaic → linear RGB → all the math → sRGB uint8 + histogram
    xmp.py          read/write `<raw>.xmp` with our nikonb: namespace
    auto.py         Auto-WB (gray world) + Auto-tone (percentile clipping)
    presets.py      Develop preset store + WB mode multipliers + Kelvin LUT
  export/
    presets.py      Per-platform crop+resize presets
    writer.py       Full-res render → crop → resize → output sharpen → watermark → JPEG
  ui/
    main_window.py    Three-pane window, dark theme, all shortcuts and actions
    viewer.py         QGraphicsView-based zoom/pan/100% with crop overlay
    histogram.py      Live R/G/B/luminance histogram widget
    develop_panel.py  Scrollable sliders panel + auto buttons + preset list
    info_panel        (in main_window) metadata + caption/alt/hashtag editor
    export_dialog.py  Multi-preset export modal with watermark / sharpen / color-space
    render_worker.py  Latest-wins worker thread for live preview
  cli.py              click commands: ingest, list, ui
```

## Install

Requires Python 3.11+. A virtualenv is recommended.

```bash
git clone https://github.com/Raka-Saka/lume.git
cd lume
python -m venv .venv

# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -e .
```

`rawpy` ships prebuilt wheels for the common platforms, so no LibRaw toolchain
is normally needed.

## Use

Point it at a folder of RAW files:

```bash
lume ingest  "/path/to/2026-05-shoot"
lume list    --catalog "/path/to/2026-05-shoot" --limit 20
lume ui      "/path/to/2026-05-shoot"
```

The catalog lives in `<source>/.nikonb/` by default — keeps the catalog next to the photos so external sync (Syncthing, OneDrive, etc.) carries everything.

## Why content-hash IDs

Files get renamed, moved, copied. A path-based catalog forgets your ratings the moment you reorganize. nikonB hashes the file once and uses that as the primary key — re-ingesting after a reorg just updates the path; ratings, labels, and captions stay attached to the photo.

## Why XMP sidecars

Edits are written as `<raw>.xmp` files next to the RAW (industry standard, what Lightroom and darktable do). Survives catalog corruption, syncs trivially across devices, and means leaving Lume later doesn't strand your work.

## License

MIT — see [LICENSE](LICENSE).
