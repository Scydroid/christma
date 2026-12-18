"""Render the living ASCII Christmas tree to assets/christmas_tree.gif (the finale reward).

Run once from the project folder:   python tools/make_tree_gif.py
Needs Pillow and a monospace TrueType font. pygame is NOT needed: the tree module is loaded with a stand-in.
The GIF stays under Discord's 8 MB upload limit (the script checks and shrinks it if necessary).
"""
import glob
import sys
from pathlib import Path
from unittest.mock import MagicMock

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'assets' / 'christmas_tree.gif'
LIMIT = 7_500_000  # bytes; Discord allows 8 MB for ordinary bots

sys.modules['pygame'] = MagicMock()
sys.path.insert(0, str(ROOT / 'tools'))
import ascii_christmas_tree as tree  # noqa: E402


def find_font():
    names = ['DejaVuSansMono-Bold.ttf', 'consolab.ttf', 'LiberationMono-Bold.ttf', 'Menlo.ttc', 'cour.ttf']
    for pattern in ('/usr/share/fonts/**/', 'C:/Windows/Fonts/', '/System/Library/Fonts/', '/Library/Fonts/'):
        for name in names:
            hits = glob.glob(pattern + name, recursive=True)
            if hits:
                return ImageFont.truetype(hits[0], 13)
    raise SystemExit('No monospace TrueType font found. Install DejaVu Sans Mono and run again.')


def frame(t, font):
    tree.render(t)
    image = Image.new('RGB', (tree.WIDTH, tree.HEIGHT))
    draw = ImageDraw.Draw(image)
    for y in range(tree.HEIGHT):
        k = y / tree.HEIGHT
        draw.line([(0, y), (tree.WIDTH, y)], fill=tuple(int(a + (b - a) * k) for a, b in zip(tree.SKY_TOP, tree.SKY_BOTTOM)))
    for y, row in enumerate(tree.grid):
        for x, cell in enumerate(row):
            if cell:
                draw.text((x * tree.CELL_W, y * tree.CELL_H), cell[0], fill=cell[1], font=font)
    return image


def build(fps, seconds, width):
    font = find_font()
    frames = []
    for n in range(int(fps * seconds)):
        image = frame(n / fps, font)
        image = image.resize((width, round(width * tree.HEIGHT / tree.WIDTH)), Image.LANCZOS)
        frames.append(image.quantize(colors=64, method=Image.MEDIANCUT, dither=Image.Dither.NONE))
    OUT.parent.mkdir(exist_ok=True)
    frames[0].save(OUT, save_all=True, append_images=frames[1:], duration=round(1000 / fps), loop=0, optimize=True, disposal=1)
    return OUT.stat().st_size


if __name__ == '__main__':
    for fps, seconds, width in ((12, 16, 840), (10, 16, 760), (10, 14, 680), (8, 14, 640)):
        size = build(fps, seconds, width)
        print(f'{fps} fps, {seconds}s, {width}px -> {size / 1e6:.1f} MB')
        if size <= LIMIT:
            break
    else:
        raise SystemExit('Could not get the GIF under the upload limit.')
    print('Wrote', OUT)
