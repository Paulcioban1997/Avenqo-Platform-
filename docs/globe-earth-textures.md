# Earth globe textures — source, licence and checksums

Date checked: 2026-12-12 · Scope: `web/src/components/global-intelligence/earth-globe.tsx` (Global Atlas, company
workspace globe with the day/night terminator).

## Decision

The two NASA image files previously shipped (`web/public/earth/nasa-blue-marble.png`,
`web/public/earth/nasa-black-marble.jpg`) were **removed**. Their rights could not be recorded to the standard
required for a commercial SaaS product:

| Check | Result |
|---|---|
| Primary source of the rules | NASA Images and Media Usage Guidelines, <https://www.nasa.gov/nasa-brand-center/images-and-media/> (read 2026-12-12). |
| What it says about commercial use | "NASA imagery can be generally used editorially within published works that are not promotional in nature"; commercial use must not imply NASA endorsement; clearances may be needed for NASA logos and employees. It is not a CC0 or blanket commercial grant, and a product UI is not clearly "editorial". |
| Black Marble file | The 2016 colour 0.1° map is published at `https://assets.science.nasa.gov/content/dam/science/esd/eo/images/imagerecords/144000/144898/BlackMarble_2016_01deg.jpg` (page: <https://science.nasa.gov/earth/earth-observatory/earth-at-night/maps/>, SHA-256 `d87de751…7ec1`). The repository file (SHA-256 `1785ebc5…575a`) is **not** byte-identical (same 3600×1800 size, mean pixel difference about 2/255, max 222): it is an unrecorded derivative. |
| Blue Marble file | 2048×1024 PNG with no recorded source URL or credit. Not verifiable. |
| Conclusion | Rights not verified to the owner's standard, so the files are not shipped. |

## Replacement assets (public domain, source recorded)

Licence: Natural Earth terms of use, <https://www.naturalearthdata.com/about/terms-of-use/>, checked 2026-12-12:
"All versions of Natural Earth raster + vector map data found on this website are in the public domain. You may use
the maps in any manner, including modifying the content and design, electronic dissemination, and offset printing.
The primary authors, Tom Patterson and Nathaniel Vaughn Kelso, and all other contributors renounce all financial claim
to the maps and invites you to use them for personal, educational, and commercial purposes. No permission is needed
to use Natural Earth. Crediting the authors is unnecessary." Optional credit used in the UI: "Made with Natural Earth".

| Shipped file | Built from (original URL) | Source SHA-256 | Shipped SHA-256 |
|---|---|---|---|
| `web/public/earth/natural-earth-day.jpg` (4096×2048) | Natural Earth I with Shaded Relief, Water and Drainages, 1:50m, `https://naciscdn.org/naturalearth/50m/raster/NE1_50M_SR_W.zip` (Natural Earth 5.x raster, WGS84 geographic) | `9e85417223414bbed425aea5dca0f0b4c5661fc94d4f14494140a21a08dfa450` | `0304ef5e4250b908a16948a8a6c78c12317acf1ff3938247e33a271174b34aee` |
| `web/public/earth/natural-earth-night-lights.jpg` (4096×2048) | Generated from Natural Earth Populated Places (simple, 1:10m, v5.1.2), `https://naciscdn.org/naturalearth/10m/cultural/ne_10m_populated_places_simple.zip` | `2963ee08f7743f13f37d5243acd77a2f7a510e26a36c7e04b920f1b381f2b251` | `978791d161e739329dc083d53653347e29b96e0fcd8df7314b6281828b8b9166` |

The night texture is **not satellite imagery**: it is a stylised city-lights map drawn from the populated-place points
weighted by population (`pop_max`). It must not be described as real night-light observations.

Reproduce with `python3 web/scripts/generate-earth-textures.py` (needs numpy, scipy, Pillow, pyshp). The script
downloads the sources and aborts if their SHA-256 differs from the values above. Shipped checksums can differ by
JPEG encoder version; the source checksums are the authoritative record.

## Land mask for the dot-matrix sales map

`web/src/components/premium/land-mask.ts` (180x72 bitmask, used by `world-dot-map.tsx`) was generated from the removed
NASA Blue Marble file. It is now regenerated from `natural-earth-day.jpg` with
`BASE_URL=<dev server> node web/scripts/visual/generate-land-mask.mjs` (172 of 12 960 cells differ from the previous mask).

## Behaviour unchanged

The shader, day/night terminator, markers, rotation, zoom, full screen and no-WebGL fallback are unchanged; only the
two texture URLs and the credit line changed. Tests `earth-globe-fallback`, `business-global-intelligence` and
`data-mode-navigation` do not reference the texture files.
