"""Small vector-like glyphs drawn with Pillow in a 64-unit square."""
from math import atan2, cos, hypot, sin, tau

from PIL import Image, ImageDraw

INK, PAPER = 0, 255


def icon(kind, size, mono=False):
    scale = 5
    tile = Image.new("L", (64 * scale, 64 * scale), PAPER)
    draw = ImageDraw.Draw(tile)
    shade = PAPER if mono else 170

    def scaled(points):
        return [(round(x * scale), round(y * scale)) for x, y in points]

    def line(*points, width=4):
        path = scaled(points)
        draw.line(path, fill=INK, width=round(width * scale), joint="curve")
        for x, y in (points[0], points[-1]):
            disk(x, y, width / 2, INK)

    def disk(x, y, r, color):
        draw.ellipse(scaled([(x-r, y-r), (x+r, y+r)]), fill=color)

    def cloud(x, y, r, color):
        # The three overlapping lobes share a flat base. Inset them for an outline.
        for inset, fill in ((0, INK), (3.8, color)):
            for dx, dy, radius in ((-14, -11, 11), (0, -18, 17), (14, -12, 12)):
                disk(x + dx*r, y + dy*r, radius*r - inset, fill)
            draw.rectangle(scaled([(x - 14*r, y - 12*r), (x + 14*r, y-inset)]), fill)

    def sun(x, y, radius, rays=range(8), ray_length=7):
        disk(x, y, radius, INK)
        disk(x, y, radius - 4, PAPER)
        for i in rays:
            dx, dy = cos(i*tau/8), sin(i*tau/8)
            start = radius + 6
            line((x+start*dx, y+start*dy),
                 (x+(start+ray_length)*dx, y+(start+ray_length)*dy))

    if kind == "home":
        line((5, 28), (32, 6), (59, 28), width=5)
        line((12, 24), (12, 56), (26, 56), (26, 37),
             (38, 37), (38, 56), (52, 56), (52, 24), width=5)
    elif kind == "trees":
        line((25, 5), (10, 26), (16, 26), (4, 45),
             (46, 45), (34, 26), (40, 26), (25, 5), width=4.5)
        line((25, 45), (25, 57), width=5)
        line((44, 21), (48, 15), (61, 43), (51, 43), width=4.5)
        line((49, 45), (49, 56), width=4.5)
    elif kind == "drop":
        for inset, color in ((0, INK), (5, PAPER)):
            disk(32, 39, 21-inset, color)
            draw.polygon(scaled([(32, 2+inset*1.8), (14+inset, 29),
                                 (50-inset, 29)]), fill=color)
        line((23, 40), (25, 45), (29, 48), width=4)
    elif kind == "sunny":
        sun(32, 32, 16)
    elif kind == "clear-night":
        # Both arcs meet at the two tips of a single closed crescent.
        def arc(cx, cy):
            dx, dy = 25-cx, 8-cy
            radius = hypot(dx, dy)
            start = atan2(dy, dx)
            end = atan2(39-cy, 56-cx) - tau
            angles = (start + (end-start)*i/64 for i in range(65))
            return [(cx + radius*cos(a), cy + radius*sin(a)) for a in angles]

        rim = arc(32, 32) + arc(46, 18)[::-1]
        draw.polygon(scaled(rim), fill=shade)
        line(*rim)
        draw.polygon(scaled([(44, 8), (47, 15), (53, 18), (47, 21),
                             (44, 28), (41, 21), (35, 18), (41, 15)]), fill=INK)
    elif kind == "partlycloudy":
        sun(40, 23, 10, (0, 1, 5, 6, 7))
        cloud(26, 56, 0.94, PAPER)
    elif kind == "partlycloudy-rainy":
        sun(42, 21, 9, (0, 1, 5, 6, 7), ray_length=4)
        cloud(24, 43, 0.80, shade)
        for x, y in ((12, 54), (24, 57), (36, 54)):
            line((x+2, y-5), (x-2, y+4))
    elif kind == "cloudy":
        cloud(38, 41, 0.88, shade)
        cloud(26, 54, 0.98, PAPER)
    elif kind == "fog":
        cloud(32, 37, 0.92, shade)
        line((9, 46), (45, 46))
        line((20, 55), (55, 55))
    elif kind in ("windy", "windy-variant"):
        for x, y in [(33, 18), (49, 34), (28, 53)]:
            line((6, y), (x, y))
            draw.arc(scaled([(x-9, y-16), (x+9, y+2)]), 180, 450, INK, scale*4)
    elif kind in ("lightning", "lightning-rainy"):
        cloud(32, 39, 1, shade)
        draw.polygon(scaled([(32, 28), (21, 48), (31, 48), (27, 63),
                             (46, 40), (36, 40), (43, 28)]), fill=INK)
        if kind == "lightning-rainy":
            line((15, 47), (12, 54))
            line((53, 47), (50, 54))
    elif kind in ("snowy", "snowy-rainy", "rainy", "pouring", "hail"):
        cloud(32, 39, 1, shade)
        for i, x in enumerate((16, 32, 48)):
            y = 55 if i == 1 else 51
            if kind == "snowy" or (kind == "snowy-rainy" and i == 1):
                for a in range(3):
                    dx, dy = 6*sin(a*tau/6), 6*cos(a*tau/6)
                    line((x-dx, y-dy), (x+dx, y+dy), width=3)
            elif kind == "hail":
                disk(x, y, 4, INK)
            else:
                line((x+2, y-6), (x-2, y+5), width=6 if kind == "pouring" else 4)
    elif kind == "exceptional":
        line((32, 6), (4, 56), (60, 56), (32, 6))
        line((32, 24), (32, 37), width=5)
        disk(32, 46, 3, INK)
    elif kind:
        line((20, 32), (44, 32))
    return tile.resize((size, size), Image.Resampling.LANCZOS)
