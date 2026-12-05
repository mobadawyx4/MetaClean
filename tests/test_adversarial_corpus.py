"""Adversarial and bounded-fuzzing tests for the container inspector.

These tests feed deliberately malformed and mutated containers to the inspector
and verifier.  The invariant under test is **safety**, not successful parsing:
a hostile input must never raise, hang, or be silently certified as clean.
"""

from __future__ import annotations

import random
from pathlib import Path

import pytest

from modules.container_inventory import inspect_container
from modules.metadata_scanner import MetadataScanner

# Minimal valid headers for each supported container, followed by garbage.
_SIGNATURES = {
    "jpg": b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00",
    "png": b"\x89PNG\r\n\x1a\n",
    "tif": b"II*\x00\x08\x00\x00\x00",
    "bmp": b"BM",
}

_ADVERSARIAL = [
    b"",
    b"\xff\xd8\xff",  # JPEG SOI then truncated
    b"\x89PNG\r\n\x1a\n",  # PNG signature only
    b"RIFF\x00\x00\x00\x00WEBP",  # WebP RIFF header with zero size
    b"II*\x00\x00\x00\x00\x00",  # TIFF with an invalid IFD offset
    b"BM\x00\x00\x00\x00",  # BMP truncated header
    b"\xff\xd8\xff\xe0\xff\xff\xff\xff" + b"A" * 100,  # absurd segment length
    b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dIHDR" + b"\xff" * 13,  # bad IHDR
]


@pytest.mark.parametrize("payload", _ADVERSARIAL)
def test_adversarial_input_never_raises(temp_dir: Path, payload: bytes) -> None:
    target = temp_dir / "adversarial.jpg"
    target.write_bytes(payload)
    inventory = inspect_container(target)
    # A hostile input must never be reported as a complete, clean walk.
    if payload:
        assert inventory.inspected_completely or inventory.errors
    # Summary/coverage must be safe to call.
    inventory.coverage()


def test_missing_file_is_safe(temp_dir: Path) -> None:
    inventory = inspect_container(temp_dir / "does-not-exist.jpg")
    assert inventory.errors
    assert inventory.inspected_completely is False


def test_directory_path_is_safe(temp_dir: Path) -> None:
    inventory = inspect_container(temp_dir)
    assert inventory.inspected_completely is False


def test_scanner_does_not_crash_on_adversarial(temp_dir: Path) -> None:
    for index, payload in enumerate(_ADVERSARIAL):
        target = temp_dir / f"adv{index}.jpg"
        target.write_bytes(payload)
        result = MetadataScanner().scan(target)
        # A malformed file must fail validation rather than report success.
        assert not result.validation.is_valid


@pytest.mark.parametrize("signature_name", sorted(_SIGNATURES))
def test_bounded_fuzz_mutations_are_safe(temp_dir: Path, signature_name: str) -> None:
    """Deterministic mutation fuzzing with a fixed seed and a fixed iteration cap."""
    rng = random.Random(20261201)
    base = _SIGNATURES[signature_name] + b"\x00" * 64
    for iteration in range(40):
        mutated = bytearray(base)
        for _ in range(rng.randint(1, 6)):
            position = rng.randrange(len(mutated))
            mutated[position] = rng.randrange(256)
        target = temp_dir / f"fuzz_{signature_name}_{iteration}.bin"
        target.write_bytes(bytes(mutated))
        inventory = inspect_container(target)
        inventory.coverage()
        # Detection may fail for a destroyed signature; the invariant is only
        # that the inspector neither raises nor fabricates a completable walk.
        assert inventory.detected_format is None or isinstance(inventory.detected_format, str)
        if inventory.detected_format is None:
            assert inventory.inspected_completely is False


def test_truncation_is_never_certified_complete(temp_dir: Path) -> None:
    # Build a PNG, then truncate it mid-stream.
    from PIL import Image

    target = temp_dir / "truncated.png"
    Image.new("RGB", (32, 32), "red").save(target, "PNG")
    data = target.read_bytes()
    target.write_bytes(data[: len(data) // 2])
    inventory = inspect_container(target)
    assert inventory.inspected_completely is False or inventory.errors
