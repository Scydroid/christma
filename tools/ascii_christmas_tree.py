"""
A LIVING ASCII CHRISTMAS TREE  (v2)
-----------------------------------
Every visible piece of the scene is a text character: tree, star, moon, lights,
garlands, baubles, presents, snowfall, drifts and greetings.

Install (inside your active virtual environment):
    python -m pip install pygame-ce

Run:
    python ascii_christmas_tree.py

Controls:
    SPACE  pause / resume
    R      restart the animation
    ESC    quit
"""

import math
import sys

import pygame

# ------------------------------ SETUP ------------------------------

COLS, ROWS = 140, 60
CELL_W, CELL_H = 8, 14
WIDTH, HEIGHT = COLS * CELL_W, ROWS * CELL_H
FPS = 30
CX = COLS // 2

# Palette: evergreen, cranberry, candle-gold and winter-sky blue.
RED = (255, 70, 88)
DARK_RED = (170, 30, 52)
GREEN = (40, 215, 105)
YELLOW = (255, 224, 110)
GOLD = (255, 178, 60)
ICE = (125, 210, 255)
PALE_BLUE = (195, 233, 255)
WHITE = (240, 248, 255)
PINK = (255, 130, 195)
BARK = (150, 96, 56)

TREE_SHADES = [
    (6, 58, 32), (9, 84, 42), (12, 112, 50),
    (17, 144, 60), (27, 176, 74), (60, 212, 100),
]
SKY_TOP, SKY_BOTTOM = (3, 6, 20), (14, 22, 52)
LIGHT_COLORS = [RED, YELLOW, GREEN, ICE, PINK, GOLD]

WISHES = [
    "MAY YOUR DAYS BE MERRY AND BRIGHT",
    "WARM HEARTS  *  FULL TABLES  *  QUIET SNOW",
    "PEACE ON EARTH, GOOD WILL TO ALL",
    "HOME IS WHEREVER THE LIGHTS ARE ON",
]

pygame.init()
screen = pygame.display.set_mode((WIDTH, HEIGHT))
pygame.display.set_caption("A Living ASCII Christmas")
clock = pygame.time.Clock()
font = pygame.font.SysFont("consolas,dejavusansmono,couriernew,monospace", 13, bold=True)

# Pre-painted night-sky backdrop (a plain gradient, not part of the illustration).
background = pygame.Surface((WIDTH, HEIGHT))
for _y in range(HEIGHT):
    _k = _y / HEIGHT
    pygame.draw.line(background, tuple(int(a + (b - a) * _k) for a, b in zip(SKY_TOP, SKY_BOTTOM)),
                     (0, _y), (WIDTH, _y))

_glyph_cache = {}


def glyph(ch, color):
    """Cached rendered character. Colours are quantised so the cache stays small."""
    key = (ch, tuple(min(255, (c // 6) * 6) for c in color))
    surf = _glyph_cache.get(key)
    if surf is None:
        surf = font.render(ch, True, key[1])
        _glyph_cache[key] = surf
    return surf


def blank_grid():
    return [[None] * COLS for _ in range(ROWS)]


grid = blank_grid()


def put(x, y, ch, color):
    ix, iy = int(x), int(y)
    if 0 <= ix < COLS and 0 <= iy < ROWS and ch != " ":
        grid[iy][ix] = (ch, color)


def text(x, y, value, color):
    for i, ch in enumerate(value):
        put(x + i, y, ch, color)


def centered(y, value, color):
    text((COLS - len(value)) // 2, y, value, color)


def mix(a, b, k):
    return tuple(int(x + (y - x) * k) for x, y in zip(a, b))


def scale(color, k):
    return tuple(max(0, min(255, int(c * k))) for c in color)


def noise(x, y, seed=0):
    """Stable pseudo-random number, so the scene never flickers between frames."""
    return ((x * 73856093) ^ (y * 19349663) ^ (seed * 83492791)) & 0xFFFF


def glow(x, y, core, t, phase=0.0):
    """A lit bulb: bright core with a faint four-point halo."""
    pulse = 0.75 + 0.25 * math.sin(t * 3.0 + phase)
    halo = scale(core, 0.28 * pulse)
    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        put(x + dx, y + dy, ".", halo)
    put(x, y, "*", scale(core, 0.9 + 0.1 * pulse))


# ------------------------------ THE TREE ------------------------------
# Five overlapping tiers: (first row, last row, half-width at top, half-width at bottom).
TIERS = [(7, 17, 1, 10), (14, 26, 4, 15), (23, 35, 7, 20), (32, 41, 10, 25), (38, 46, 13, 28)]
TREE_TOP, TREE_BOTTOM = 7, 46
TRUNK_ROWS = range(47, 51)

ROW_INFO = {}  # row -> (tier, half-width, rows left to the tier's bottom edge)
for _i, (_r0, _r1, _w0, _w1) in enumerate(TIERS):
    for _r in range(_r0, _r1 + 1):
        ROW_INFO.setdefault(_r, (_i, _w0 + (_w1 - _w0) * (_r - _r0) / (_r1 - _r0), _r1 - _r))


def build_foliage():
    cells = []
    for row, (tier, hw, depth) in ROW_INFO.items():
        edge_x = int(round(hw))
        for x in range(-edge_x, edge_x + 1):
            n = noise(x, row)
            rel = x / max(hw, 1)
            if abs(x) == edge_x:
                ch = "/" if x < 0 else "\\"
                lum = 0.9 - 0.25 * rel
            else:
                ch = ",.:;~^*+x#"[n % 10]
                lum = 0.74 - 0.30 * rel + (n % 17) / 100
            if depth <= 1:
                lum -= 0.28  # shadow under the overhanging tier above
            if (x + row * 2) % 7 == 0:
                lum += 0.12  # faint frond lines
            shade = TREE_SHADES[max(0, min(5, int(lum * 6)))]
            cells.append((row, x, ch, shade))
            # A dusting of snow on the outer boughs.
            if abs(x) >= edge_x - 1 and depth % 3 == 0 and n % 3 == 0:
                cells.append((row, x, "*", WHITE))
    return cells


FOLIAGE = build_foliage()


def build_lights():
    lights = []
    for i in range(80):
        row = TREE_TOP + 3 + noise(i, 5) % (TREE_BOTTOM - TREE_TOP - 3)
        _, hw, _ = ROW_INFO[row]
        span = max(1, int(hw) - 2)
        x = noise(i, 9) % (2 * span + 1) - span
        lights.append((row, x, LIGHT_COLORS[i % len(LIGHT_COLORS)], i * 0.83))
    return lights


LIGHTS = build_lights()


def build_baubles():
    baubles = []
    colors = [RED, YELLOW, ICE, PINK, GOLD, RED, ICE]
    for tier, (r0, r1, _, _) in enumerate(TIERS):
        for k in range(3):
            row = r0 + 3 + (k * 4 + tier) % max(1, r1 - r0 - 3)
            owner, hw, _ = ROW_INFO[row]
            span = max(1, int(hw) - 3)
            x = (k * 9 + tier * 5) % (2 * span + 1) - span
            baubles.append((row, x, colors[(tier + k) % len(colors)]))
    return baubles


BAUBLES = build_baubles()


def draw_tree(t):
    # Growth: the foliage unfolds from the top down.
    reveal = TREE_TOP + (t - 0.4) * 24
    for row, x, ch, shade in FOLIAGE:
        if row <= reveal:
            put(CX + x, row, ch, shade)

    # Gold garlands that draw themselves outward and carry a travelling glint.
    if t > 2.2:
        for tier in range(1, len(TIERS)):
            r0, r1, _, _ = TIERS[tier]
            base = r0 + (r1 - r0) * 0.55
            for x in range(-34, 35):
                if abs(x) > (t - 2.2) * 16:
                    continue
                y = int(round(base + 2.2 * math.sin(x * 0.28 + tier)))
                info = ROW_INFO.get(y)
                if not info or abs(x) >= info[1] - 1:
                    continue
                glint = (x - int(t * 14)) % 31 == 0
                put(CX + x, y, "*" if glint else "~", WHITE if glint else GOLD)

    # Fairy lights switch on in a wave from the top.
    for row, x, color, phase in LIGHTS:
        if t < 3.0 + (row - TREE_TOP) * 0.05:
            continue
        if math.sin(t * 3.6 + phase) > -0.25:
            glow(CX + x, row, color, t, phase)
        else:
            put(CX + x, row, ".", scale(color, 0.7))

    # Glass baubles with a bright highlight.
    for order, (row, x, color) in enumerate(BAUBLES):
        if t < 3.8 + order * 0.1:
            continue
        put(CX + x, row, "O", color)
        put(CX + x - 1, row - 1, "'", scale(WHITE, 0.85))

    # Star.
    if t > 1.0:
        star = ["      .      ",
                "     /X\\     ",
                " .--<***>--. ",
                "     \\X/     ",
                "      '      "]
        star_color = YELLOW if int(t * 3) % 2 == 0 else WHITE
        for r, line in enumerate(star):
            text(CX - len(line) // 2, 2 + r, line, star_color)
        if t > 2.0:
            glow(CX, 4, GOLD, t)
            for i in range(6):
                angle = t * 0.9 + i * math.tau / 6
                put(CX + math.cos(angle) * 9, 4 + math.sin(angle) * 3.5,
                    ".+*"[(i + int(t * 4)) % 3], scale(YELLOW, 0.7))

    # Trunk.
    if t > 1.8:
        for r in TRUNK_ROWS:
            text(CX - 3, r, "|#|#|" if r % 2 else "|:|:|", BARK)


# ------------------------------ PRESENTS ------------------------------

def draw_present(cx, top, width, height, body, ribbon, phase, t):
    left = cx - width // 2
    # Summoning sparkles around the box while it materialises.
    for i in range(18):
        angle = i * math.tau / 18 + t * 0.7
        put(cx + math.cos(angle) * width * (0.62 + 0.25 * (1 - phase)),
            top + height / 2 + math.sin(angle) * (height + 1) * 0.8,
            ".*+"[(i + int(t * 8)) % 3], ribbon)
    rows = int(height * phase)
    if rows <= 0:
        return
    for row in range(rows):
        if row in (0, height - 1):
            line = "+" + "-" * (width - 2) + "+"
        else:
            pattern = ".o." if row % 2 else ":*:"
            line = "|" + (pattern * (width // 3 + 1))[:width - 2] + "|"
        text(left, top + row, line, body)
    if phase > 0.45:
        for row in range(1, rows - 1):
            put(cx, top + row, "|", ribbon)
        text(cx - 4, top + height // 2, "===+===", ribbon)
    if phase > 0.25:
        text(cx - 5, top - 2, " .--. .--. ", ribbon)
        text(cx - 5, top - 1, "(   \\ /   )", ribbon)


def draw_gifts(t):
    specs = [(CX - 38, 51, 15, 4, RED, YELLOW, 6.0), (CX - 20, 52, 11, 3, ICE, WHITE, 6.7),
             (CX + 20, 51, 13, 4, GREEN, YELLOW, 7.4), (CX + 38, 52, 15, 3, DARK_RED, ICE, 8.1)]
    for cx, top, width, height, body, ribbon, start in specs:
        phase = min(1.0, max(0.0, (t - start) / 1.5))
        if phase > 0:
            draw_present(cx, top, width, height, body, ribbon, 1 - (1 - phase) ** 3, t)


# ------------------------------ SKY AND GROUND ------------------------------

def draw_sky(t):
    for i in range(70):
        x = (i * 47 + 13) % COLS
        y = (i * 29 + 3) % 34
        pulse = 0.45 + 0.55 * math.sin(t * (0.6 + (i % 4) * 0.16) + i)
        b = int(80 + 150 * pulse)
        put(x, y, "." if i % 3 else "+", (int(b * 0.62), int(b * 0.78), min(255, b)))

    moon = ["  .-'''-.  ",
            " /  .   . \\ ",
            "|  .  o    |",
            " \\   .  . / ",
            "  '-...-'  "]
    for r, line in enumerate(moon):
        text(8, 4 + r, line, PALE_BLUE if r % 2 == 0 else scale(PALE_BLUE, 0.85))

    # An occasional shooting star.
    if t > 8:
        k, phase = int(t // 11), (t % 11) / 1.3
        if phase < 1:
            hx, hy = 100 + (k * 13) % 25 - phase * 34, 3 + phase * 9
            for i in range(9):
                put(hx + i * 1.4, hy - i * 0.35, "-" if i else "*", scale(WHITE, 1 - i / 9))


def draw_snow(t, near):
    """Three parallax layers: far (dim), middle, and near (large, fast, bright)."""
    for i in range(135):
        layer = i % 3
        if (layer == 2) != near:
            continue
        speed = (1.6, 3.4, 6.0)[layer]
        drift = (0.8, 1.6, 2.6)[layer]
        x = (i * 37 + t * drift + 3 * math.sin(t * 0.7 + i)) % COLS
        y = (i * 13 + t * speed) % 55
        ch, color = ((".", (60, 96, 140)), (".:"[i % 2], (135, 195, 235)), ("*", WHITE))[layer]
        put(x, y, ch, color)


def ground_height(x):
    return 55 + int(round(1.4 * math.sin(x * 0.11) + 0.9 * math.sin(x * 0.29 + 1)))


def draw_ground(t):
    for x in range(COLS):
        top = ground_height(x)
        for y in range(top, ROWS):
            depth = y - top
            if depth == 0:
                put(x, y, ",", WHITE)
            elif noise(x, y) % 6 == 0:
                put(x, y, ".", mix(PALE_BLUE, (70, 110, 150), min(1, depth / 4)))
            elif noise(x, y, 3) % 23 == 0 and math.sin(t * 2 + x) > 0.3:
                put(x, y, "*", ICE)


def draw_text(t):
    colors = [YELLOW, GOLD, PINK, ICE, WHITE]
    title = "A  L I V I N G  A S C I I  C H R I S T M A S"
    start = (COLS - len(title)) // 2
    for i, ch in enumerate(title):
        put(start + i, 0, ch, mix(colors[int(t * 1.5 + i * 0.25) % 5], YELLOW, 0.4))

    if t < 6:
        line = "THE TREE IS AWAKENING . . ."
    elif t < 10:
        line = "A LITTLE CHRISTMAS MAGIC IS ARRIVING . . ."
    else:
        line = WISHES[int((t - 10) // 6) % len(WISHES)]
        line = line[:int(((t - 10) % 6) * 22)]  # typed out letter by letter
    centered(57, line, scale(GREEN, 1.1) if t >= 10 else ICE)

    merry = "M E R R Y   C H R I S T M A S"
    start = (COLS - len(merry)) // 2
    for i, ch in enumerate(merry):
        put(start + i, 58, ch, mix(WHITE, colors[int(t * 2 + i * 0.4) % 5], 0.35))


def render(t):
    global grid
    grid = blank_grid()
    draw_sky(t)
    draw_snow(t, near=False)
    draw_ground(t)
    draw_tree(t)
    draw_gifts(t)
    draw_snow(t, near=True)
    draw_text(t)


def paint():
    screen.blit(background, (0, 0))
    for y, row in enumerate(grid):
        for x, cell in enumerate(row):
            if cell:
                surf = glyph(*cell)
                screen.blit(surf, (x * CELL_W + (CELL_W - surf.get_width()) // 2, y * CELL_H))


def main():
    paused, elapsed = False, 0.0
    running = True
    while running:
        dt = clock.tick(FPS) / 1000
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                elif event.key == pygame.K_SPACE:
                    paused = not paused
                elif event.key == pygame.K_r:
                    elapsed = 0.0
        if not paused:
            elapsed += dt
        render(elapsed)
        if paused:
            centered(30, "[ PAUSED  -  SPACE TO RESUME ]", YELLOW)
        paint()
        pygame.display.flip()
    pygame.quit()
    sys.exit()


if __name__ == "__main__":
    main()
