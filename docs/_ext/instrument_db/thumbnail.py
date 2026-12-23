"""Make a gallery thumbnail: cut the background out of a product photo and save it as a trimmed WebP.

A tool for whoever adds a picture, not part of the docs build. Needs two packages the docs group does not carry::

    uv run --with 'rembg[cpu]' --with pillow --with pyyaml python -m instrument_db.thumbnail photo.jpg --out docs/instruments/images/instro

The result is ``<out>/<name>.webp``, named for the photo unless ``--name`` is given: name it ``<id>.webp``, the
instrument's URL slug, and the gallery and the instrument's page pick it up. A photo that already has a
transparent background is trimmed and resized only. If the model eats into the device (a pale device on a white
background, say), try ``--method flood``, which clears a plain background from the border inward. Run from ``docs/_ext`` so the package is importable.
"""

from __future__ import annotations

import argparse
from pathlib import Path

LONG_EDGE = 480  # px; cards show the picture at most ~240 px wide, so this is sharp on 2x screens
PADDING = 0.04  # of the long edge, kept clear around the device
MODEL = "isnet-general-use"  # rembg model: better than u2net on boxy hardware with straight edges


def has_transparency(im) -> bool:
    """Whether a good share of the photo is already see-through (so it needs no cut-out)."""
    if im.mode != "RGBA":
        return False
    alpha = im.getchannel("A").resize((64, 64))
    return sum(1 for a in alpha.get_flattened_data() if a < 16) / 4096 > 0.005


def flood_cut(im, tolerance: int = 28):
    """Remove a plain background by flooding in from the photo's border, for devices shot on white or grey.

    Unlike the model, this never eats into the device: it only clears pixels that connect to the border
    through background-coloured pixels. It does nothing useful on a busy background.
    """
    from PIL import Image, ImageDraw, ImageFilter

    rgb = im.convert("RGB")
    w, h = rgb.size
    marker = (255, 0, 255)
    work = rgb.copy()
    seeds = [(x, 0) for x in range(0, w, max(1, w // 12))] + [(x, h - 1) for x in range(0, w, max(1, w // 12))]
    seeds += [(0, y) for y in range(0, h, max(1, h // 12))] + [(w - 1, y) for y in range(0, h, max(1, h // 12))]
    for seed in seeds:
        if work.getpixel(seed) != marker:
            ImageDraw.floodfill(work, seed, marker, thresh=tolerance)
    mask = Image.new("L", (w, h), 255)
    mask.putdata([0 if px == marker else 255 for px in work.getdata()])
    mask = mask.filter(ImageFilter.GaussianBlur(0.8))
    out = rgb.convert("RGBA")
    out.putalpha(mask)
    return out


def cut_out(im, session=None, method: str = "model"):
    """The device on a transparent background, trimmed to the device. ``method``: ``model`` or ``flood``."""
    from PIL import Image, ImageFilter

    if method == "flood":
        # onto white first: a PNG can carry a white box on a transparent page
        base = Image.new("RGBA", im.size, (255, 255, 255, 255))
        base.alpha_composite(im.convert("RGBA"))
        im = flood_cut(base)
    elif not has_transparency(im):
        from rembg import new_session, remove

        im = remove(im.convert("RGB"), session=session or new_session(MODEL), post_process_mask=True)
    alpha = im.getchannel("A")
    alpha = alpha.point(lambda a: 0 if a < 24 else a)  # specks the model left behind
    alpha = alpha.filter(ImageFilter.MinFilter(3))  # one pixel in: no light fringe on a dark page
    im.putalpha(alpha)
    box = alpha.point(lambda a: 255 if a > 16 else 0).getbbox()
    return im.crop(box) if box else im


def fit(im, long_edge: int = LONG_EDGE, padding: float = PADDING):
    """Scale to ``long_edge`` on the longer side, with some clear margin around the device."""
    from PIL import Image

    scale = long_edge * (1 - 2 * padding) / max(im.size)
    size = (max(1, round(im.width * scale)), max(1, round(im.height * scale)))
    im = im.resize(size, Image.LANCZOS)
    pad = round(long_edge * padding)
    canvas = Image.new("RGBA", (im.width + 2 * pad, im.height + 2 * pad), (0, 0, 0, 0))
    canvas.paste(im, (pad, pad), im)
    return canvas


def coverage(im) -> float:
    """Share of the cut-out's box that the device fills: low means the cut-out is probably ragged or wrong."""
    alpha = im.getchannel("A").resize((64, 64))
    return sum(1 for a in alpha.get_flattened_data() if a > 128) / 4096


def make(src: Path, out: Path, session=None, method: str = "model") -> float:
    from PIL import Image

    with Image.open(src) as raw:
        raw.load()
        thumb = fit(cut_out(raw.convert("RGBA"), session, method))
    out.parent.mkdir(parents=True, exist_ok=True)
    thumb.save(out, "WEBP", quality=88, method=6)
    return coverage(thumb)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("photos", nargs="+", type=Path)
    parser.add_argument("--out", type=Path, required=True, help="folder to write the WebP files in")
    parser.add_argument("--name", help="file name without extension, for a single photo (default: the photo's)")
    parser.add_argument(
        "--method",
        choices=("model", "flood"),
        default="model",
        help="model: a segmentation model (any background); flood: clear a plain background from the border",
    )
    args = parser.parse_args()
    if args.name and len(args.photos) > 1:
        parser.error("--name takes a single photo")
    session = None
    if args.method == "model":
        from rembg import new_session

        session = new_session(MODEL)
    for photo in args.photos:
        out = args.out / f"{args.name or photo.stem}.webp"
        print(f"{out}  coverage {make(photo, out, session, args.method):.0%}")


if __name__ == "__main__":
    main()
