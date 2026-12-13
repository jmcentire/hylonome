"""Screenshot witnesses for square tips and equal-leg, 45-degree cuts."""
from dataclasses import dataclass
from math import ceil, floor, hypot, sqrt

# Per-channel distances in 8-bit sRGB. Paints between the two classes are unknown.
PAINT_NOISE = 12
MIN_SEPARATION = 40


@dataclass(frozen=True)
class Frame:
    """Local device coordinates increase inwards from this physical corner."""
    x: float
    y: float
    sx: int
    sy: int

    def pixel(self, u, v):
        return floor(self.x + self.sx*u), floor(self.y + self.sy*v)

    def centre(self, i, j):
        return (i + .5 - self.x)*self.sx, (j + .5 - self.y)*self.sy


def answer_key(frame, shape, size, tolerance):
    """Construct A/B labels solely from the ideal shape, before reading any pixels."""
    if shape == 'square':
        offset = (tolerance+1)/2 + .5
        return {'A': [frame.pixel(offset, offset)], 'B': [frame.pixel(-1.5, 2), frame.pixel(2, -1.5)]}
    if shape != 'bevel':
        raise ValueError('unsupported declared shape')

    probes = {'A': [], 'B': []}
    distinguishes_round = False
    for label, direction in [('A', 1), ('B', -1)]:
        # A bevel fills u+v >= size. Choose whole pixels beyond the tolerance
        # band. A unit pixel spans +/-1 about its centre in u+v.
        limit = size + direction*(tolerance+1)
        for u in (.5, limit*.25, limit*.5, limit*.75, limit-.5):
            v = limit-u
            i, j = frame.pixel(u, v)
            candidates = []
            for px in range(i-2, i+3):
                for py in range(j-2, j+3):
                    a, b = frame.centre(px, py)
                    if min(a,b) >= .5 and direction*(a+b-limit) >= -1e-6:
                        candidates.append((hypot(a-u,b-v), abs(a+b-limit), px, py))
            if not candidates:
                raise ValueError('cut too small to resolve at this scale and tolerance')
            _, _, px, py = min(candidates)
            a, b = frame.centre(px, py)
            if label == 'B' and hypot(size-a, size-b) + sqrt(.5) <= size:
                distinguishes_round = True  # Entire exterior pixel inside the competing quarter-circle.
            if (px, py) not in probes[label]:
                probes[label].append((px, py))
    if not distinguishes_round:
        raise ValueError('no exterior witness distinguishes the cut from a round')
    return probes


def diagonal_witnesses(frame, size, tolerance):
    """Triples at constant u+v have equal ideal coverage, even for a shifted cut."""
    i, j = frame.pixel(size/2, size/2)
    for offset in sorted({-ceil(tolerance), 0, ceil(tolerance)}):
        mid = (i, j+frame.sy*offset)
        a, b = frame.centre(*mid)
        steps = (-floor(a-.5), 0, floor(b-.5))
        yield [(mid[0]+frame.sx*n, mid[1]-frame.sy*n) for n in steps]


def distance(a, b):
    return max(abs(x-y) for x, y in zip(a, b))


def measure_corner(image, box, corner, shape, size, tolerance, scale=1):
    """Judge saved pixels. Box, size and tolerance are CSS px; probe addresses are PNG pixels."""
    evidence = {'status': 'unverified', 'probes': []}

    def uncertain(reason):
        return {**evidence, 'reason': reason}

    x, y, w, h = box
    right, bottom = corner.endswith('right'), corner.startswith('bottom')
    frame = Frame((x+w if right else x)*scale, (y+h if bottom else y)*scale,
                  -1 if right else 1, -1 if bottom else 1)
    size, tolerance = size*scale, tolerance*scale
    reach = min(max(12*scale, size*2+4), min(w,h)*scale/2-1)
    if reach <= size+2 or scale <= 0:
        return uncertain('insufficient isolated corner area')
    try:
        probes = answer_key(frame, shape, size, tolerance)
    except ValueError as exc:
        return uncertain(str(exc))

    # Crop just the tip and two short stretches of adjacent edges.
    outside = -max(3, 2*scale+1)
    x0, y0 = frame.pixel(outside, outside)
    x1, y1 = frame.pixel(reach+2, reach+2)
    left, top = max(0, min(x0,x1)), max(0, min(y0,y1))
    bounds = left, top, min(image.width, max(x0,x1)+1), min(image.height, max(y0,y1)+1)
    evidence['crop'] = bounds
    if left >= bounds[2] or top >= bounds[3]:
        return uncertain('corner outside screenshot')
    crop = image.crop(bounds).convert('RGB')

    def read(point):
        i, j = point
        if left <= i < bounds[2] and top <= j < bounds[3]:
            return crop.getpixel((i-left, j-top))

    # Both adjacent edges must independently supply the same two paints.
    refs = {}
    for label, inset in [('A', 2*scale), ('B', -2*scale)]:
        points = [frame.pixel(inset, reach), frame.pixel(reach, inset)]
        paints = [read(p) for p in points]
        evidence.setdefault('references', {})[label] = list(zip(points, paints))
        if None in paints or distance(*paints) > PAINT_NOISE:
            return uncertain('unavailable or inconsistent reference paint')
        refs[label] = paints[0]
    contrast = distance(refs['A'], refs['B'])
    if contrast < MIN_SEPARATION:
        return uncertain('low contrast between interior and exterior')

    def classify(rgb):
        return next((key for key, paint in refs.items() if rgb and distance(rgb, paint) <= PAINT_NOISE), None)

    ambiguous = False
    for expected, points in probes.items():
        for point in points:
            rgb = read(point)
            actual = classify(rgb)
            evidence['probes'].append({'pixel':point, 'expected':expected, 'observed':actual, 'rgb':rgb})
            ambiguous |= actual is None
    if any(p['observed'] and p['observed'] != p['expected'] for p in evidence['probes']):
        return {**evidence, 'status':'mismatch'}
    if ambiguous:
        return uncertain('probe paint is ambiguous')
    if shape == 'bevel':
        # Curves of a different radius can hit both the loose size bounds.
        # Compare the two intercepts and midpoint along each diagonal. Allow
        # variation in antialiasing up to 20% of the measured paint separation.
        for points in diagonal_witnesses(frame, size, tolerance):
            paints = [read(p) for p in points]
            evidence.setdefault('diagonals', []).append(list(zip(points, paints)))
            if None in paints:
                return uncertain('incomplete diagonal witnesses')
            if {classify(p) for p in paints} >= {'A', 'B'}:
                return {**evidence, 'status':'mismatch'}
            if max(distance(p, paints[1]) for p in paints) > max(PAINT_NOISE, .20*contrast):
                return uncertain('ambiguous coverage along a straight cut')
    return {**evidence, 'status':'verified'}
