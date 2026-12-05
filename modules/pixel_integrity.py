"""Pixel-integrity comparison for before/after cleaning (2.0.1).

Metadata removal must not change image content.  This module compares two
files at the pixel level and reports a small, explicit status instead of a
vague "looks the same" claim.

Statuses
--------
EXACT
    Every frame was compared and decodes to the same pixel array, with the same
    frame count, dimensions and Pillow mode.  The pixel content is exactly
    preserved.
LOSSLESS
    Every frame was compared and decodes to the same pixel array after
    conversion to a common 8-bit RGBA representation, but the stored
    mode/encoding differs (for example a palette re-write).  No pixel value
    changed.
LOSSY
    At least one compared frame differs, the frame count/dimensions changed, or
    a rendering property changed.  This is unexpected for metadata-only
    cleaning and must be surfaced to the user.
TRUNCATED
    The first ``MAX_FRAMES`` frames matched, but the container contains more
    frames than the comparison bound.  The remaining frames were not compared,
    so pixel integrity is not certified.  This is a deliberately explicit
    "not fully verified" result, never a false EXACT.
UNAVAILABLE
    One or both files could not be decoded, or the format does not expose
    comparable frames.  The comparison is inconclusive, so the caller must not
    claim pixel integrity.

The comparison is read-only and bounded: it never writes either file, and it
stops after ``MAX_FRAMES`` frames to avoid unbounded work on crafted inputs.
When the bound is reached the result is ``TRUNCATED`` unless a difference was
already found.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import List, Optional

from PIL import Image, ImageChops, ImageSequence

from modules.image_validator import decode_limits

MAX_FRAMES = 64


class PixelIntegrity(str, Enum):
    """Outcome of a before/after pixel comparison."""

    EXACT = "EXACT"
    LOSSLESS = "LOSSLESS"
    LOSSY = "LOSSY"
    TRUNCATED = "TRUNCATED"
    UNAVAILABLE = "UNAVAILABLE"


@dataclass
class PixelComparison:
    """Result of comparing the pixels of two images."""

    status: PixelIntegrity = PixelIntegrity.UNAVAILABLE
    reason: str = ""
    original_frames: int = 0
    cleaned_frames: int = 0
    # How many frames were actually decoded and compared.  A value smaller
    # than original_frames means the comparison was truncated.
    frames_compared: int = 0
    complete: bool = False
    dimensions: Optional[tuple[int, int]] = None
    frame_results: List[str] = field(default_factory=list)
    # None means "not comparable / not present in a way that can be judged".
    icc_profile_preserved: Optional[bool] = None
    orientation_preserved: Optional[bool] = None
    frame_timings_preserved: Optional[bool] = None

    @property
    def pixels_preserved(self) -> bool:
        return self.status in (PixelIntegrity.EXACT, PixelIntegrity.LOSSLESS)

    @property
    def is_conclusive(self) -> bool:
        return self.status not in (
            PixelIntegrity.UNAVAILABLE,
            PixelIntegrity.TRUNCATED,
        )

    def to_dict(self) -> dict:
        return {
            "status": self.status.value,
            "reason": self.reason,
            "original_frames": self.original_frames,
            "cleaned_frames": self.cleaned_frames,
            "frames_compared": self.frames_compared,
            "complete": self.complete,
            "dimensions": list(self.dimensions) if self.dimensions else None,
            "frame_results": list(self.frame_results),
            "pixels_preserved": self.pixels_preserved,
            "icc_profile_preserved": self.icc_profile_preserved,
            "orientation_preserved": self.orientation_preserved,
            "frame_timings_preserved": self.frame_timings_preserved,
        }


def _rgba(image: Image.Image) -> Image.Image:
    """Converts an image to a comparable 8-bit RGBA buffer."""
    if image.mode != "RGBA":
        return image.convert("RGBA")
    return image.copy()


def _read_frames(image: Image.Image) -> tuple[List[Image.Image], int, bool]:
    """Returns ``(frames, declared_count, truncated)``.

    Every frame is decoded until ``MAX_FRAMES``; if the container has more
    frames than the bound, ``truncated`` is True and the caller must not claim
    a complete comparison.  ``declared_count`` prefers Pillow's ``n_frames`` but
    falls back to the number of frames actually seen.
    """
    try:
        declared = int(getattr(image, "n_frames", 1) or 1)
    except Exception:
        declared = 1
    frames: List[Image.Image] = []
    truncated = False
    for index, frame in enumerate(ImageSequence.Iterator(image)):
        if index >= MAX_FRAMES:
            truncated = True
            break
        frames.append(frame.copy())
    if not frames:
        frames.append(image.copy())
    if declared < len(frames):
        declared = len(frames)
    if declared > MAX_FRAMES:
        truncated = True
    return frames, declared, truncated


def _icc_digest(image: Image.Image) -> Optional[str]:
    profile = image.info.get("icc_profile")
    if not profile:
        return None
    if isinstance(profile, str):
        profile = profile.encode("latin-1", "ignore")
    return hashlib.sha256(bytes(profile)).hexdigest()


def _orientation(image: Image.Image) -> Optional[int]:
    try:
        value = image.getexif().get(274)
    except Exception:
        return None
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _durations(frames: List[Image.Image]) -> List[int]:
    return [int(frame.info.get("duration", 0) or 0) for frame in frames]


def compare_pixels(
    original_path: str | Path, cleaned_path: str | Path
) -> PixelComparison:
    """Compares the decoded pixels of two images without modifying either.

    The function never raises for unreadable input; it returns ``UNAVAILABLE``
    with a reason instead.
    """
    original = Path(original_path)
    cleaned = Path(cleaned_path)
    result = PixelComparison()

    try:
        with decode_limits(), Image.open(original) as original_image, Image.open(cleaned) as cleaned_image:
            original_frames, original_declared, original_truncated = _read_frames(original_image)
            cleaned_frames, cleaned_declared, cleaned_truncated = _read_frames(cleaned_image)

            result.original_frames = original_declared
            result.cleaned_frames = cleaned_declared
            result.frames_compared = min(len(original_frames), len(cleaned_frames))
            result.complete = (
                not original_truncated
                and not cleaned_truncated
                and original_declared == len(original_frames)
                and cleaned_declared == len(cleaned_frames)
            )
            result.dimensions = original_image.size

            # Compare declared frame counts first: a 70-frame original reduced
            # to 68 frames must never be reported as identical just because the
            # first bounded window matched.
            if original_declared != cleaned_declared:
                result.status = PixelIntegrity.LOSSY
                result.reason = (
                    f"Frame count changed from {original_declared} to "
                    f"{cleaned_declared}."
                )
                return result

            if original_image.size != cleaned_image.size:
                result.status = PixelIntegrity.LOSSY
                result.reason = (
                    f"Dimensions changed from {original_image.size[0]}x"
                    f"{original_image.size[1]} to {cleaned_image.size[0]}x"
                    f"{cleaned_image.size[1]}."
                )
                return result

            same_mode = original_image.mode == cleaned_image.mode
            any_difference = False
            for index, (before, after) in enumerate(zip(original_frames, cleaned_frames)):
                before_rgba = _rgba(before)
                after_rgba = _rgba(after)
                if before_rgba.size != after_rgba.size:
                    any_difference = True
                    result.frame_results.append(
                        f"frame {index}: size changed {before_rgba.size} -> {after_rgba.size}"
                    )
                    continue
                difference = ImageChops.difference(before_rgba, after_rgba)
                # ``getbbox`` defaults to alpha-only for RGBA in modern Pillow,
                # which would hide RGB-only changes.  Check colour *and* alpha.
                bbox = difference.convert("RGB").getbbox()
                alpha_bbox = difference.getchannel("A").getbbox()
                if alpha_bbox is not None and bbox is None:
                    bbox = alpha_bbox
                if bbox is not None:
                    any_difference = True
                    result.frame_results.append(
                        f"frame {index}: pixels differ inside {bbox}"
                    )

            if any_difference:
                result.status = PixelIntegrity.LOSSY
                result.reason = (
                    "Decoded pixel values differ between the original and the cleaned copy; "
                    "metadata-only cleaning must not alter image content."
                )
                return result

            # Colour interpretation and display orientation are part of the
            # rendered image even when the pixel buffer is identical.
            icc_before, icc_after = _icc_digest(original_image), _icc_digest(cleaned_image)
            if icc_before is None and icc_after is None:
                result.icc_profile_preserved = None
            else:
                result.icc_profile_preserved = icc_before == icc_after

            orient_before = _orientation(original_image)
            orient_after = _orientation(cleaned_image)
            if orient_before is None and orient_after is None:
                result.orientation_preserved = None
            else:
                result.orientation_preserved = orient_before == orient_after

            durations_before = _durations(original_frames)
            durations_after = _durations(cleaned_frames)
            if len(original_frames) > 1:
                result.frame_timings_preserved = durations_before == durations_after
            else:
                result.frame_timings_preserved = None

            changed_properties = []
            if result.icc_profile_preserved is False:
                changed_properties.append("ICC colour profile")
            if result.orientation_preserved is False:
                changed_properties.append("orientation")
            if result.frame_timings_preserved is False:
                changed_properties.append("animation frame timing")
            if changed_properties:
                result.status = PixelIntegrity.LOSSY
                result.reason = (
                    "Decoded pixels match, but these rendering properties changed: "
                    + ", ".join(changed_properties) + "."
                )
                return result

            if not result.complete:
                result.status = PixelIntegrity.TRUNCATED
                result.reason = (
                    f"Compared the first {result.frames_compared} of "
                    f"{max(original_declared, cleaned_declared)} frame(s); the "
                    f"comparison bound (MAX_FRAMES={MAX_FRAMES}) was reached, so "
                    "the remaining frames were not verified."
                )
                return result

            if same_mode:
                result.status = PixelIntegrity.EXACT
                result.reason = (
                    "All frames were compared and decode to the same pixel values "
                    "with the same mode."
                )
            else:
                result.status = PixelIntegrity.LOSSLESS
                result.reason = (
                    "All frames were compared and decode to the same RGBA pixel "
                    "values; the stored mode differs but no pixel value changed."
                )
            return result
    except (OSError, ValueError, SyntaxError) as exc:
        result.status = PixelIntegrity.UNAVAILABLE
        result.reason = f"Pixel comparison could not be performed: {exc}"
        return result
    except Exception as exc:  # defensive: Pillow plugins can raise unexpected errors
        result.status = PixelIntegrity.UNAVAILABLE
        result.reason = f"Pixel comparison failed unexpectedly: {exc}"
        return result
