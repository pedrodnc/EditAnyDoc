"""Verify the download independently of Chrome and compare it with its working preview."""

import io
import sys

import pymupdf
from PIL import Image, ImageChops

from tests.fixtures_phase9c import CROP, scan_pdf


def screenshot(page):
    scale = min(1200 / page.rect.width, 1600 / page.rect.height)
    return page.get_pixmap(matrix=pymupdf.Matrix(scale, scale))


def image_resources(page):
    return {
        pymupdf.Pixmap(page.parent, resource[0]).digest for resource in page.get_images(full=True)
    }


def verify_preview(page, snapshot):
    expected = Image.open(io.BytesIO(snapshot)).convert("RGB")
    assert ImageChops.difference(expected, screenshot(page).pil_image()).getbbox() is None


def verify_erasure(before, after):
    # Read the former word's pixels in the underlying image, independent of the hidden text.
    # This fixture has a clear white background in the centre of "central".
    [original] = before.get_images(full=True)
    [replacement] = after.get_images(full=True)
    assert replacement[-1]  # Image inside a Form XObject.
    old_image = pymupdf.Pixmap(before.parent, original[0]).pil_image().convert("L")
    new_image = pymupdf.Pixmap(after.parent, replacement[0]).pil_image().convert("L")
    word = (136, 73, 185, 87)
    original_box = tuple(round(edge * 3) for edge in word)
    composition_box = tuple(
        round((edge - offset) * 3) for edge, offset in zip(word, CROP[:2] * 2, strict=True)
    )
    assert old_image.crop(original_box).getextrema()[0] < 80
    assert new_image.crop(composition_box).getextrema()[0] > 170


def verify(data, snapshots):
    with pymupdf.open(stream=scan_pdf()) as original, pymupdf.open(stream=data) as copy:
        assert len(copy) == len(original) == 3
        for before, after in zip(original, copy, strict=True):
            assert (after.rect, after.cropbox, after.rotation) == (
                before.rect,
                before.cropbox,
                before.rotation,
            )
        before, after = original[0], copy[0]
        assert " ".join(after.get_text().split()).count("Inicio zona azul final") == 1
        assert not after.search_for("tramo central")
        previous = image_resources(before)
        images = image_resources(after)
        assert len(images) == 1 and images.isdisjoint(previous)
        verify_preview(after, snapshots[0])
        assert screenshot(before).samples != screenshot(after).samples
        assert before.get_links()[0]["uri"] == after.get_links()[0]["uri"]
        assert len(list(after.annots())) == len(list(after.widgets())) == 1
        assert image_resources(copy[1]) == image_resources(original[1]) == previous
        assert copy[1].get_text() == original[1].get_text()
        control = (1, 2) if len(snapshots) == 1 else (1,)
        for index in control:
            assert screenshot(original[index]).samples == screenshot(copy[index]).samples
        if len(snapshots) == 2:
            assert " ".join(after.get_text().split()).count("Muestra de estilazo") == 1
            assert len(after.search_for("estilazo")) == 1
            assert not after.search_for("Muestra de estilo")
            turned = copy[2]
            assert len(turned.search_for("Inicio")) == len(turned.search_for("final")) == 1
            assert not turned.search_for("tramo") and not turned.search_for("central")
            [note] = turned.search_for("Nota nueva del revisor")
            assert abs(note.x0 / turned.cropbox.width - 0.12) < 0.01
            assert abs(note.y0 / turned.cropbox.height - 0.76) < 0.01
            assert image_resources(turned).isdisjoint(previous)
            verify_erasure(original[2], turned)
            verify_preview(turned, snapshots[1])


if __name__ == "__main__":
    _, mode, copy_length, *snapshot_lengths = sys.argv
    assert len(snapshot_lengths) == {"checkpoint": 1, "full": 2}[mode]
    copy = sys.stdin.buffer.read(int(copy_length))
    snapshots = [sys.stdin.buffer.read(int(length)) for length in snapshot_lengths]
    verify(copy, snapshots)
