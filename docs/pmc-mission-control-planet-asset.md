# PMC Mission Control — planet background asset and licence record

Date: 2026-12-12 · Scope: PMC Super Admin "AVENQO Mission Control" cosmic background.

## Decision

The Mission Control background no longer uses a NASA image. It paints a **procedurally generated planet**
(`web/src/components/admin/mission-control/procedural-planet.ts`, rendered by `cosmic-backdrop.tsx`).
The map is built at runtime from a fixed seed with seeded 3D value-noise (fBm); no third-party pixels, no network
request, deterministic output (unit test `tests/mission-control-metrics.test.tsx`). The code is original to this
repository, so no external licence or credit applies to it.

## Why the NASA asset was replaced

The previous background used `web/public/earth/nasa-black-marble.jpg`.

| Check | Result |
|---|---|
| Primary source for the usage rules | NASA Images and Media Usage Guidelines, <https://www.nasa.gov/nasa-brand-center/images-and-media/> |
| What the guidelines say | NASA content is generally not copyrighted, but use must not imply NASA endorsement, the NASA insignia/logo may not be used, and some assets carry third-party rights. Commercial use is not blanket-cleared: the guidelines treat it case by case, and the item's own credit line controls. |
| Original asset URL | Not recorded in the repository (single commit, `5bc5e1c8`, with no provenance, credit line or source URL). A fetch of the NASA Earth Observatory / Visible Earth pages from the build environment timed out (restricted egress), so the exact asset, its credit line and its terms could not be confirmed from the primary source. |
| Conclusion | Licence **not verified** for a commercial SaaS product. Per the brief, the asset is replaced by one whose rights are fully known. |

## Not changed (needs an owner decision)

The **Global Atlas** view (`web/src/components/global-intelligence/earth-globe.tsx`) still loads
`/earth/nasa-blue-marble.png` and `/earth/nasa-black-marble.jpg`. That surface is outside the PMC Mission Control
scope and was left untouched. Before keeping these files, record for each the exact Visible Earth / Black Marble
asset page, its credit line (for example "NASA Earth Observatory") and confirm commercial use is acceptable; or
replace them with a CC0 / procedural texture as done here. Until then they remain unverified.

## Adding a replacement later

If a photographic texture is wanted, use only a CC0 / public-domain asset and add here: asset name, source URL,
licence text URL, date checked, credit line (if any).
