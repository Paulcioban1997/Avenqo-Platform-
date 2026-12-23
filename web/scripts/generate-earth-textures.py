#!/usr/bin/env python3
"""Regenerate the Global Atlas Earth textures from public-domain Natural Earth data.

Usage: python3 web/scripts/generate-earth-textures.py [--cache DIR]
Requires: numpy, scipy, Pillow, pyshp.

Inputs are downloaded from naciscdn.org and verified against pinned SHA-256
checksums before use. See docs/globe-earth-textures.md for the licence record.
"""
import argparse
import hashlib
import io
import urllib.request
import zipfile
from pathlib import Path

import numpy as np
import shapefile
from PIL import Image
from scipy.ndimage import gaussian_filter

Image.MAX_IMAGE_PIXELS = None

SOURCES = {
    "NE1_50M_SR_W.zip": (
        "https://naciscdn.org/naturalearth/50m/raster/NE1_50M_SR_W.zip",
        "9e85417223414bbed425aea5dca0f0b4c5661fc94d4f14494140a21a08dfa450",
    ),
    "ne_10m_populated_places_simple.zip": (
        "https://naciscdn.org/naturalearth/10m/cultural/ne_10m_populated_places_simple.zip",
        "2963ee08f7743f13f37d5243acd77a2f7a510e26a36c7e04b920f1b381f2b251",
    ),
}
WIDTH, HEIGHT = 4096, 2048
OUT = Path(__file__).resolve().parents[1] / "public" / "earth"


def fetch(name: str, cache: Path) -> bytes:
    url, expected = SOURCES[name]
    path = cache / name
    if not path.exists():
        cache.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(url, timeout=300) as response:
            path.write_bytes(response.read())
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != expected:
        raise SystemExit(f"{name}: checksum mismatch ({digest})")
    return data


def day_texture(archive: bytes) -> Image.Image:
    with zipfile.ZipFile(io.BytesIO(archive)) as zf:
        member = next(n for n in zf.namelist() if n.endswith("NE1_50M_SR_W.tif"))
        with zf.open(member) as handle:
            image = Image.open(io.BytesIO(handle.read())).convert("RGB")
    return image.resize((WIDTH, HEIGHT), Image.LANCZOS)


def night_texture(archive: bytes) -> Image.Image:
    with zipfile.ZipFile(io.BytesIO(archive)) as zf:
        reader = shapefile.Reader(
            shp=io.BytesIO(zf.read("ne_10m_populated_places_simple.shp")),
            shx=io.BytesIO(zf.read("ne_10m_populated_places_simple.shx")),
            dbf=io.BytesIO(zf.read("ne_10m_populated_places_simple.dbf")),
        )
        core = np.zeros((HEIGHT, WIDTH), dtype=np.float32)
        halo = np.zeros((HEIGHT, WIDTH), dtype=np.float32)
        for shape, record in zip(reader.shapes(), reader.records()):
            population = float(record["pop_max"] or 0)
            if population <= 0:
                continue
            lon, lat = shape.points[0]
            x = int((lon + 180.0) / 360.0 * WIDTH) % WIDTH
            y = min(HEIGHT - 1, max(0, int((90.0 - lat) / 180.0 * HEIGHT)))
            weight = np.log10(population + 1.0)
            core[y, x] += weight
            halo[y, x] += weight * (population / 1_000_000.0) ** 0.5
    core = gaussian_filter(core, sigma=1.4, mode=("nearest", "wrap"))
    halo = gaussian_filter(halo, sigma=7.0, mode=("nearest", "wrap"))
    core = np.clip(core / core.max() * 14.0, 0.0, 1.0)
    halo = np.clip(halo / halo.max() * 6.0, 0.0, 1.0)
    intensity = np.clip(core + halo * 0.55, 0.0, 1.0)
    base = np.array([4, 6, 12], dtype=np.float32)
    warm = np.array([255, 196, 112], dtype=np.float32)
    pixels = base + (warm - base) * intensity[..., None]
    return Image.fromarray(pixels.astype(np.uint8), "RGB")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", default="/tmp/avenqo-earth-sources")
    args = parser.parse_args()
    cache = Path(args.cache)
    OUT.mkdir(parents=True, exist_ok=True)
    day_texture(fetch("NE1_50M_SR_W.zip", cache)).save(
        OUT / "natural-earth-day.jpg", quality=84, optimize=True, progressive=True
    )
    night_texture(fetch("ne_10m_populated_places_simple.zip", cache)).save(
        OUT / "natural-earth-night-lights.jpg", quality=88, optimize=True, progressive=True
    )


if __name__ == "__main__":
    main()
