"""Pictures on slides (Milestone 9b-2): which ones to describe, and safe image handling.

A picture is described only when it is shown large enough on the slide to carry content
(icons and logos are skipped), at most a fixed number per document, and identical images
(a logo repeated on every slide) are described once. Images are untrusted: they are
decoded with Pillow under a pixel limit, re-encoded as PNG and scaled down before the
model sees them; formats Pillow cannot read safely (EMF, WMF, SVG, ...) are skipped.
"""

import hashlib
import io
import logging
from dataclasses import dataclass

from PIL import Image

logger = logging.getLogger(__name__)

# Written in front of every description so the passage, the prompt and the citation all
# show that this text was produced by the model, not taken from the slide.
PICTURE_LABEL = "Picture (described by the model, not checked against the slide):"

# Longest side sent to the model; enough for slide text, keeps prompt tokens and time low.
MAX_SIDE_PIXELS = 1024
# Refuse images that would decode to more pixels than this (decompression bombs).
MAX_DECODED_PIXELS = 40_000_000
ALLOWED_FORMATS = {"PNG", "JPEG", "GIF", "BMP", "TIFF", "WEBP"}


@dataclass(frozen=True)
class SlidePicture:
    slide_number: int
    top: int
    left: int
    blob: bytes

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.blob).hexdigest()


def large_enough(width: int, height: int, slide_width: int, slide_height: int, share: float):
    """Shown at least `share` of the slide's width and of its height."""
    if not (width and height and slide_width and slide_height):
        return False
    return width >= share * slide_width and height >= share * slide_height


def prepare_image(blob: bytes) -> bytes | None:
    """PNG bytes, at most MAX_SIDE_PIXELS on the longest side; None if unreadable."""
    try:
        with Image.open(io.BytesIO(blob)) as image:
            if image.format not in ALLOWED_FORMATS:
                return None
            width, height = image.size
            if width * height > MAX_DECODED_PIXELS:
                return None
            image.seek(0)  # first frame of an animated GIF
            picture = image.convert("RGB")
    except Exception:  # truncated, corrupt or unsupported data
        logger.info("Skipped a picture Pillow could not read")
        return None
    picture.thumbnail((MAX_SIDE_PIXELS, MAX_SIDE_PIXELS))
    out = io.BytesIO()
    picture.save(out, format="PNG")
    return out.getvalue()


def choose(pictures: list[SlidePicture], limit: int) -> tuple[list[SlidePicture], int]:
    """Unique images in slide order, at most `limit`; also how many were left out."""
    seen: set[str] = set()
    unique = []
    for picture in pictures:
        if picture.sha256 not in seen:
            seen.add(picture.sha256)
            unique.append(picture)
    return unique[:limit], max(0, len(unique) - limit)
