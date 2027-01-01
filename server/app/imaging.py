"""Macht aus Foto, Ausschnitt und Textebene das fertige Druck-JPEG. Nur im Arbeitsspeicher."""
import io
import threading
import warnings
from functools import lru_cache

from PIL import Image, ImageFilter, ImageOps

from . import config

PORTRAIT, LANDSCAPE = (640, 1024), (1024, 640)
MIN_LEN = 33_792
MAX_LEN = 250_000  # etwa 25 s BLE-Übertragung (200 Byte alle 20 ms)

Image.MAX_IMAGE_PIXELS = config.MAX_PIXELS
warnings.simplefilter("error", Image.DecompressionBombWarning)

_slot = threading.Semaphore(1)  # ein Bild nach dem anderen, der Pi hat wenig RAM


class BadImage(ValueError):
    pass


def _open(data: bytes, formats) -> Image.Image:
    try:
        im = Image.open(io.BytesIO(data), formats=formats)
        im.load()
        return im
    except Exception as e:
        raise BadImage("Das Bild lässt sich nicht lesen.") from e


@lru_cache(maxsize=1)
def _load_cube(path: str, mtime: float):
    size, rows = None, []
    with open(path) as f:
        for line in f:
            parts = line.split()
            if not parts or parts[0].startswith("#"):
                continue
            if parts[0] == "LUT_3D_SIZE":
                size = int(parts[1])
            elif parts[0][0] in "0123456789-.":
                rows.append(tuple(map(float, parts)))
    if not size or len(rows) != size ** 3:
        raise ValueError(f"{path} ist keine gültige 3D-LUT")
    return ImageFilter.Color3DLUT(size, rows)


def color_correct(im: Image.Image) -> Image.Image:
    path = config.DATA_DIR / "color.cube"
    if not path.exists():
        return im
    return im.filter(_load_cube(str(path), path.stat().st_mtime))


def render(photo: bytes, overlay: bytes | None, orient: str, rotate: int, crop: tuple) -> bytes:
    """`crop` ist links, oben, rechts, unten als Anteil (0..1) des gedrehten Fotos.
    `rotate` zählt Vierteldrehungen im Uhrzeigersinn."""
    size = LANDSCAPE if orient == "landscape" else PORTRAIT
    with _slot:
        im = ImageOps.exif_transpose(_open(photo, ("JPEG", "PNG", "WEBP"))).convert("RGB")
        if rotate % 4:
            im = im.rotate(-90 * (rotate % 4), expand=True)
        l, t, r, b = crop
        box = (l * im.width, t * im.height, r * im.width, b * im.height)
        if box[2] - box[0] < 1 or box[3] - box[1] < 1:
            raise BadImage("Der Bildausschnitt ist leer.")
        im = im.resize(size, Image.Resampling.LANCZOS, box=box)
        if overlay:
            text = _open(overlay, ("PNG",))
            if text.size != size:
                raise BadImage("Die Textebene hat die falsche Größe.")
            im = Image.alpha_composite(im.convert("RGBA"), text.convert("RGBA")).convert("RGB")
        im = color_correct(im)
        if size == LANDSCAPE:
            im = im.transpose(Image.Transpose.ROTATE_90)
        for quality in (90, 80, 70, 55, 40, 25):
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=quality)
            if buf.tell() <= MAX_LEN:
                break
    data = buf.getvalue()
    return data + bytes(max(0, MIN_LEN - len(data)))
