"""Burning the measurement layer into exported frames (DICOM / MP4 export).

The viewer draws the calipers, the contour traces and the results overlay *over*
the image; the exported file used to contain the bare pixels, so a measurement
the physician had just taken disappeared from the file they sent to a colleague.
This module renders that layer with numpy + Pillow, off the GUI thread, so the
DICOM and MP4 workers can composite it without a widget.

What is drawn, and where it comes from:

* **caliper lines** — ``LinearMeasurement.start``/``end`` are image-pixel
  coordinates in the same row-major order as the viewer's ``pg.ImageItem`` (the
  viewer never scales that item), so they place directly on the decoded frame;
* **contour outlines** — ``Contour.points`` in the same pixel space: joined and
  closed for a cavity or area trace, left open for an arc;
* **text** — the clinical label of every caliper plus the very rows of the
  results overlay the physician sees on screen, so the exported file and the
  monitor cannot disagree about a number.

The text is rendered with the bundled Inter font: the overlay is Cyrillic
(«Толщина ЛД печени»), and a system font is not guaranteed to carry the glyphs.

Colours are constants rather than the active theme values: an export is a
document, and the same study has to look the same when it is exported again
under another theme.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from echo_personal_tool.domain.models.contour import Contour
from echo_personal_tool.domain.models.linear_measurement import (
    LinearMeasurement,
    inline_caliper_text,
)

#: Caliper and outline colour: the viewer's Doppler-caliper cyan — readable on
#: both bright and dark frames.  Alpha keeps a glyph and a stroke under it both
#: legible where they overlap.
STROKE_COLOR = (77, 208, 225, 235)
#: Text colour of the overlay rows.
TEXT_COLOR = (232, 238, 244)
#: The plate behind the results overlay, so light frames stay readable.
TEXT_PLATE_COLOR = (16, 20, 24)
#: Gap between two overlay lines and the padding inside the plate, in pixels.
LINE_GAP = 4
PLATE_PADDING = 6
#: Default label size of a caliper: the viewer's overlay label size.
CALIPER_FONT_PIXELS = 13
#: Default results-overlay size: the viewer's results-overlay font.
OVERLAY_FONT_PIXELS = 14
#: Margin of the text block from the frame edges.
TEXT_MARGIN = 10
#: How many overlay lines are burned in at most; a long study is truncated with
#: a marker line instead of painting the whole frame over.
MAX_OVERLAY_LINES = 40
#: Radius of the caliper end marks.
END_MARK_RADIUS = 3


@dataclass(frozen=True)
class OverlayText:
    """One line of burned-in summary text and where it starts."""

    text: str
    anchor: tuple[float, float]


def numeric_view(frame: np.ndarray) -> np.ndarray:
    """The frame as a 2D value array, whatever dtype the decoder produced.

    DICOM decoding hands out the stored dtype (``uint16`` for most ultrasound
    files); Pillow cannot draw on it.  A colour frame is reduced for *this*
    purpose only — the calipers are placed by the viewer in full-frame pixel
    coordinates, and the summary text reads no pixel values at all.
    """
    array = np.asarray(frame)
    if array.ndim > 2:
        array = array[..., 0]
    return array


def frame_to_rgb(frame: np.ndarray) -> np.ndarray:
    """Normalise any decoded frame to the ``uint8`` image Pillow draws on.

    Kept byte-for-byte when the frame already is ``uint8``.  A wider dtype is
    min/max stretched per frame (the export has no window level of its own), so
    a 12-bit study prints as a visible picture instead of an almost black one.
    """
    array = np.asarray(frame)
    if array.dtype == np.uint8:
        return array
    view = numeric_view(array)
    if view.size == 0:
        return np.zeros((1, 1), dtype=np.uint8)
    finite = view[np.isfinite(view)]
    if finite.size == 0:
        return np.zeros(view.shape, dtype=np.uint8)
    low, high = float(finite.min()), float(finite.max())
    if high <= low:
        return np.zeros(view.shape, dtype=np.uint8)
    scaled = (view.astype(np.float32) - low) * (255.0 / (high - low))
    clipped: np.ndarray = np.asarray(np.clip(scaled, 0.0, 255.0), dtype=np.uint8)
    return clipped


@lru_cache(maxsize=8)
def _font(pixels: int, bold: bool) -> ImageFont.FreeTypeFont:
    """The bundled Inter face at ``pixels`` — never a system font.

    A missing font file raises here rather than silently falling back to a face
    without Cyrillic glyphs: the export must not print «Длина ЖП» as boxes.
    """
    from echo_personal_tool.resources import bundled_fonts

    name = "Inter-Bold.ttf" if bold else "Inter-Regular.ttf"
    path: Path = bundled_fonts.resource_font_path(name)
    return ImageFont.truetype(str(path), max(6, int(pixels)))


def _fit_text(text: str, width_px: float, font: ImageFont.FreeTypeFont) -> str:
    """Trim ``text`` with an ellipsis so it fits ``width_px``."""
    if width_px <= 0 or not text:
        return ""
    if font.getlength(text) <= width_px:
        return text
    ellipsis = "…"
    while text and font.getlength(text + ellipsis) > width_px:
        text = text[:-1]
    return (text + ellipsis) if text else ellipsis


def _line_texts(overlay_lines: Sequence[str], width: int, font: ImageFont.FreeTypeFont) -> list[OverlayText]:
    """The overlay rows of one frame, positioned down the left edge.

    The rows are the formatter's own text (its HTML twin is reduced to text
    first), so the burned-in summary lists exactly what the screen lists.  Past
    :data:`MAX_OVERLAY_LINES` the tail is replaced by a marker line: the frame
    belongs to the image, and a fifty-row study must not paint it over.
    """
    texts: list[OverlayText] = []
    visible = [line for line in (_plain(line) for line in overlay_lines) if line]
    width_px = width - 2 * TEXT_MARGIN
    for line in visible[:MAX_OVERLAY_LINES]:
        texts.append(OverlayText(_fit_text(line, width_px, font), (0.0, 0.0)))
    if len(visible) > MAX_OVERLAY_LINES:
        texts.append(OverlayText("…", (0.0, 0.0)))
    return texts


def _plain(line: str) -> str:
    """One overlay row as plain text (the HTML twin carries markup)."""
    return re.sub(r"<[^>]+>", "", line).strip()


def draw_calipers(draw: ImageDraw.ImageDraw, measurements: Iterable[LinearMeasurement]) -> int:
    """Draw one line per measured caliper; returns how many were drawn.

    The clinical label of the caliper sits above the middle of its line on a
    small plate — a value written *on* the line is unreadable exactly where the
    measurement is (the owner's «цифры поверх линии» complaint applies to the
    screen as much as to the file).
    """
    drawn = 0
    font = _font(CALIPER_FONT_PIXELS, False)
    for measurement in measurements:
        if measurement.start is None or measurement.end is None:
            continue
        (x0, y0), (x1, y1) = measurement.start, measurement.end
        draw.line((x0, y0, x1, y1), fill=STROKE_COLOR, width=2)
        for x, y in ((x0, y0), (x1, y1)):
            draw.ellipse(
                (x - END_MARK_RADIUS, y - END_MARK_RADIUS, x + END_MARK_RADIUS, y + END_MARK_RADIUS),
                outline=STROKE_COLOR,
                width=1,
            )
        label = inline_caliper_text(measurement)
        width = int(font.getlength(label))
        left = (x0 + x1) / 2.0 - width / 2.0
        top = min(y0, y1) - CALIPER_FONT_PIXELS - 6
        draw.rectangle(
            (left - 3, top - 2, left + width + 3, top + CALIPER_FONT_PIXELS + 2),
            fill=(*TEXT_PLATE_COLOR, 170),
        )
        draw.text((left, top), label, font=font, fill=STROKE_COLOR)
        drawn += 1
    return drawn


def draw_contours(draw: ImageDraw.ImageDraw, contours: Iterable[Contour]) -> int:
    """Draw the traced outlines (closed) and arcs (open) of the exported frames."""
    drawn = 0
    for contour in contours:
        points = [(float(x), float(y)) for x, y in contour.points]
        if len(points) < 2:
            continue
        path = points if contour.is_open_arc else [*points, points[0]]
        draw.line(path, fill=STROKE_COLOR, width=2)
        drawn += 1
    return drawn


def burn_in(
    frame: np.ndarray,
    *,
    measurements: Iterable[LinearMeasurement] = (),
    contours: Iterable[Contour] = (),
    overlay_lines: Sequence[str] = (),
    overlay_font_pixels: int = OVERLAY_FONT_PIXELS,
    color: bool = False,
) -> np.ndarray:
    """Composite the measurement layer onto one decoded frame.

    Without a caliper, a contour or an overlay row the frame comes back
    untouched (the very same object), so a clip with no measurements exports
    exactly as before.  Otherwise the drawing goes through an ``uint8`` view of
    the frame and the caller receives that view: the encoders take ``uint8``
    anyway, and pretending to burn text into ``uint16`` would only add a
    pointless round trip.

    ``color`` forces an RGB result even for a monochrome source.  The MP4
    destination can carry the cyan layer a monitor shows; a MONOCHROME2 DICOM
    cannot, and there the frame keeps its single channel (see the note at the
    end of this function).
    """
    measurements = list(measurements)
    contours = list(contours)
    lines = [line for line in overlay_lines if line and line.strip()]
    if not measurements and not contours and not lines:
        return frame

    rgb = frame_to_rgb(frame)
    # Always draw on an RGB canvas: Pillow's ``L`` mode would collapse the
    # colour strokes to a single grey channel, so a caliper and its plate would
    # come out grey — exactly the layer this function exists to make visible.
    image = Image.fromarray(rgb).convert("RGB")
    draw = ImageDraw.Draw(image, "RGBA")
    draw_contours(draw, contours)
    draw_calipers(draw, measurements)

    height, width = int(rgb.shape[0]), int(rgb.shape[1])
    texts = _line_texts(lines, width, _font(overlay_font_pixels, False))
    if texts:
        _draw_overlay(draw, texts, height, width, overlay_font_pixels)
    if rgb.ndim == 3 or color:
        return np.asarray(image)
    # A monochrome source stays monochrome: the DICOM writer reuses the stored
    # shape and dtype of the clip, and a coloured layer in a MONOCHROME2 file
    # would either be refused or silently flattened by the reader anyway.  The
    # palette is luminance-separated for exactly this (`STROKE_COLOR` reads
    # ~180 grey on a mid-grey frame, the plate ~19, the text ~237), so the
    # layer survives the conversion with its contrast intact.
    return np.asarray(image.convert("L"))


def _draw_overlay(
    draw: ImageDraw.ImageDraw,
    texts: Sequence[OverlayText],
    height: int,
    width: int,
    font_pixels: int,
) -> None:
    """The results block: a plate in the lower-left corner and its rows.

    Bottom-left, because the scanner's own burned-in header occupies the top of
    the frame and the de-identification band masks it — a plate there would be
    painted over on a variant-B export.
    """
    font = _font(font_pixels, False)
    step = font_pixels + LINE_GAP
    block_height = step * len(texts) + PLATE_PADDING
    block_width = max(int(font.getlength(text.text)) for text in texts) + 2 * PLATE_PADDING
    block_width = min(block_width, width)
    top = max(TEXT_MARGIN, height - TEXT_MARGIN - block_height)
    draw.rectangle(
        (TEXT_MARGIN - PLATE_PADDING, top, TEXT_MARGIN + block_width, top + block_height),
        fill=(*TEXT_PLATE_COLOR, 190),
    )
    y = top + PLATE_PADDING / 2
    for text in texts:
        draw.text((TEXT_MARGIN, y), text.text, font=font, fill=TEXT_COLOR)
        y += step


# ── The export-side source of the layer ─────────────────────────────


@dataclass(frozen=True)
class BurnInSource:
    """What the export knows about the measurement layer of one clip.

    Built on the GUI thread (the measurement store and the overlay formatter are
    cheap and pure), consumed by a pool thread that only has the decoded frame.

    ``measurements_by_frame`` and ``contours_by_frame`` are keyed by *absolute*
    frame index, exactly like the measurements themselves; the worker looks a
    frame up and gets the calipers the viewer would draw on it.  ``overlay_lines``
    are the rows of the results overlay — study-wide, so the same block appears
    on every frame of the export, like it does on the monitor.
    """

    measurements_by_frame: dict[int, tuple[LinearMeasurement, ...]] = field(default_factory=dict)
    contours_by_frame: dict[int, tuple[Contour, ...]] = field(default_factory=dict)
    overlay_lines: tuple[str, ...] = ()
    overlay_font_pixels: int = OVERLAY_FONT_PIXELS
    color: bool = False

    @property
    def empty(self) -> bool:
        """Nothing to burn: the export stays a plain pixel copy."""
        return not self.measurements_by_frame and not self.contours_by_frame and not self.overlay_lines

    def has_frame(self, frame_index: int) -> bool:
        return bool(self.measurements_by_frame.get(frame_index) or self.contours_by_frame.get(frame_index))

    def burn(self, frame: np.ndarray, frame_index: int) -> np.ndarray:
        """Composite the layer of ``frame_index`` onto ``frame``.

        A frame with no layer and no overlay rows comes back unchanged — during
        playback the physician measures on two frames of a hundred, and the
        other ninety-eight must not be re-encoded for nothing.
        """
        measurements = self.measurements_by_frame.get(frame_index, ())
        contours = self.contours_by_frame.get(frame_index, ())
        if not measurements and not contours and not self.overlay_lines:
            return frame
        return burn_in(
            frame,
            measurements=measurements,
            contours=contours,
            overlay_lines=self.overlay_lines,
            overlay_font_pixels=self.overlay_font_pixels,
            color=self.color,
        )


def group_by_frame(measurements: Iterable[LinearMeasurement]) -> dict[int, tuple[LinearMeasurement, ...]]:
    """Caliper groups of the clip, keyed by frame index (``None`` stays on frame 0).

    A caliper is stored with the frame it was drawn on; an untagged one belongs
    to the frame that was shown when it was taken, which the session stores as
    the current index — so the only ``None`` left is a legacy document, and it
    is printed on the first frame rather than dropped.
    """
    grouped: dict[int, list[LinearMeasurement]] = {}
    for measurement in measurements:
        key = 0 if measurement.frame_index is None else int(measurement.frame_index)
        grouped.setdefault(key, []).append(measurement)
    return {key: tuple(items) for key, items in grouped.items()}


def group_contours_by_frame(contours: Iterable[Contour]) -> dict[int, tuple[Contour, ...]]:
    """Contour groups of the clip, keyed by frame index (same rule as calipers)."""
    grouped: dict[int, list[Contour]] = {}
    for contour in contours:
        key = 0 if contour.frame_index is None else int(contour.frame_index)
        grouped.setdefault(key, []).append(contour)
    return {key: tuple(items) for key, items in grouped.items()}


def source_for(
    *,
    measurements: Iterable[LinearMeasurement],
    contours: Iterable[Contour] = (),
    overlay_lines: Iterable[str] = (),
    overlay_font_pixels: int = OVERLAY_FONT_PIXELS,
    color: bool = False,
) -> BurnInSource:
    """Assemble a :class:`BurnInSource` from the study measurements of one clip."""
    return BurnInSource(
        measurements_by_frame=group_by_frame(measurements),
        contours_by_frame=group_contours_by_frame(contours),
        overlay_lines=tuple(line for line in overlay_lines if line and line.strip()),
        overlay_font_pixels=overlay_font_pixels,
        color=color,
    )


def recolor(source: BurnInSource) -> BurnInSource:
    """The same layer, rendered in RGB (for a destination that can carry colour)."""
    if source.color:
        return source
    return replace(source, color=True)
