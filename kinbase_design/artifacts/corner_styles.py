"""Recognize only border-box corner constructions whose whole outline is understood.

Computed hints can propose a capture treatment or disqualify an unsupported source.
They never supply the expected geometry or a passing pixel observation.
"""
import math
import re
from ..language.corners import CORNERS

RADII = tuple(f'border-{corner}-radius' for corner in CORNERS)
SHAPES = tuple(f'corner-{corner}-shape' for corner in CORNERS)
MASKS = ('mask-image', 'mask-border-source', '-webkit-mask-box-image-source')
CORNER_STYLES = {*RADII, *SHAPES, 'clip-path', *MASKS}
NATIVE = {'superellipse(0)': 'bevel', 'superellipse(1)': 'round', 'superellipse(infinity)': 'square'}
LENGTH = r'(?:\d+(?:\.\d+)?|\.\d+)'


def has_outline(style):
    if any(style.get(prop) not in (None, '', 'none') for prop in ('clip-path', *MASKS)):
        return True
    return any(style.get(radius) != '0px' and style.get(shape) not in (None, '', 'round', 'superellipse(1)')
               for radius, shape in zip(RADII, SHAPES))


def paint_blocker(style):
    if style.get('background-image', 'none') != 'none':
        return 'image or gradient paint in corner crop'
    if style.get('background-color') in ('transparent', 'rgba(0, 0, 0, 0)'):
        return 'transparent target has no independent interior paint'


def coordinate(text, extent):
    if text == '0':
        return 0
    match = re.fullmatch(r'(-?[\d.]+)(%|px)', text)
    if match:
        return float(match[1]) * (extent / 100 if match[2] == '%' else 1)
    match = re.fullmatch(r'calc\(([\d.]+)% ([+-]) ([\d.]+)px\)', text)
    if match:
        return extent * float(match[1]) / 100 + (1 if match[2] == '+' else -1) * float(match[3])
    raise ValueError('unsupported coordinate')


def polygon_cuts(clip, width, height):
    """Compare the complete cyclic vertex list with the border box minus equal-leg cuts."""
    if not clip.startswith('polygon(') or not clip.endswith(')'):
        return None
    vertices = []
    try:
        for vertex in clip[8:-1].split(','):
            x, y = re.findall(r'calc\([^()]*\)|[^\s]+', vertex.strip())
            point = coordinate(x, width), coordinate(y, height)
            if not vertices or point != vertices[-1]:
                vertices.append(point)
    except ValueError:
        return None
    if vertices and vertices[0] == vertices[-1]:
        vertices.pop()
    if not 4 <= len(vertices) <= 8 or width <= 0 or height <= 0:
        return None
    ideal, cuts = [], {}
    for name, x, y, dx, dy in zip(CORNERS, (0,width,width,0), (0,0,height,height),
                                  (1,-1,-1,1), (1,1,-1,-1)):
        on_horizontal = [dx*(vx-x) for vx,vy in vertices if vy == y]
        on_vertical = [dy*(vy-y) for vx,vy in vertices if vx == x]
        if not on_horizontal or not on_vertical:
            return None
        cut = min(on_horizontal)
        if not 0 <= cut <= min(width,height) or not math.isclose(cut, min(on_vertical), abs_tol=0.001):
            return None
        cuts[name] = cut
        pair = [(x, y+dy*cut), (x+dx*cut, y)]
        if name in ('top-right', 'bottom-left'):
            pair.reverse()
        ideal.extend(pair if cut else pair[:1])
    if len(ideal) == len(vertices):
        for cycle in (ideal, ideal[::-1]):
            for start in range(len(cycle)):
                if all(math.dist(a,b) <= 0.001 for a,b in zip(vertices, cycle[start:]+cycle[:start])):
                    return cuts
    return None


def construction(style, box):
    """Return (uniform-radius | cuts | unsupported, size(s) or reason)."""
    if any(style.get(prop) not in (None, '', 'none') for prop in MASKS):
        return 'unsupported', 'masked border box'
    clip = style.get('clip-path', 'none')
    radii = [style.get(p, '') for p in RADII]
    shapes = [NATIVE.get(style.get(p), style.get(p) or 'round') for p in SHAPES]
    if clip != 'none':
        cuts = polygon_cuts(clip, *box[2:]) if box else None
        if cuts is None or any(r != '0px' for r in radii):
            return 'unsupported', 'clip outside the supported border-box polygons or combined with a radius'
        return 'cuts', cuts
    if all(s == 'round' for s in shapes) and len(set(radii)) == 1 and re.fullmatch(LENGTH + 'px', radii[0]):
        return 'uniform-radius', float(radii[0][:-2])
    if any(s not in ('bevel', 'round', 'square') for s in shapes):
        return 'unsupported', 'unsupported native corner shape'
    if any(not re.fullmatch(LENGTH + 'px', r) for r in radii):
        return 'unsupported', 'incomplete, elliptical or relative corner radii'
    if any(s == 'round' and r != '0px' for s,r in zip(shapes,radii)):
        return 'mixed-round', 'asymmetric rounded corners'
    return 'cuts', {c: float(r[:-2]) if s == 'bevel' else 0 for c,r,s in zip(CORNERS,radii,shapes)}
