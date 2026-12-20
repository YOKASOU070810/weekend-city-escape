"""Verify both shipped illustrations against their PNG originals with Pillow."""
from pathlib import Path

from PIL import Image

root = Path(__file__).resolve().parents[1]
for name in ('scroll', 'mountains'):
    original = root / 'src' / 'art' / (name + '.png')
    source = original.with_suffix('.webp')
    [built] = (root / 'dist' / 'assets').glob(name + '-*.webp')
    if built.read_bytes() != source.read_bytes():
        raise AssertionError(f'{name}: rebuild dist before testing')
    with Image.open(original) as png, Image.open(built) as webp:
        if png.size != webp.size or png.convert('RGBA').tobytes() != webp.convert('RGBA').tobytes():
            raise AssertionError(f'{name}: dimensions or pixels changed')
        print(name, png.size, 'all RGBA pixels identical')
