"""Compare Chrome paper screenshots in the same viewport, excluding the shadow frame."""

import io
import json
import sys

from PIL import Image, ImageChops, ImageFilter

rect = json.loads(sys.argv[1])
a = Image.open(io.BytesIO(sys.stdin.buffer.read(int(sys.argv[2])))).convert("RGB")
b = Image.open(io.BytesIO(sys.stdin.buffer.read(int(sys.argv[3])))).convert("RGB")
assert a.size == b.size
w, h = a.size
x, y, r, t = [round(n * d) for n, d in zip(rect, (w, h, w, h), strict=True)]
diff = ImageChops.difference(a, b)
assert diff.getbbox()
mask = Image.open(io.BytesIO(sys.stdin.buffer.read())).getchannel("A")
if int(sys.argv[4]) == 90:
    mask = mask.transpose(Image.Transpose.ROTATE_270)
mask = mask.resize(a.size, Image.Resampling.BOX).filter(ImageFilter.MaxFilter(5))
outside = diff.copy()
outside.paste((0, 0, 0), (0, 0, w, h), mask.point(lambda n: 255 if n else 0))
assert not outside.getbbox(), outside.getbbox()
if sys.argv[5] == "true":
    # The fixtures have a smooth background. Residual dark strokes are a regression.
    box = (x + 2, y + 2, r - 2, t - 2)
    assert b.crop(box).convert("L").getextrema()[0] > 140
diff.paste((0, 0, 0), (x - 2, y - 2, r + 2, t + 2))
assert not diff.getbbox(), (diff.getbbox(), rect)
