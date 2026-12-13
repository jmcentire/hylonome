"""Shape facts in physical border-box corners. Sizes resolve through the language."""
from .tokens import DIMENSION, is_number

CORNERS = ('top-left', 'top-right', 'bottom-right', 'bottom-left')


class CornerError(ValueError):
    def __init__(self, message, *parts):
        self.parts = parts
        super().__init__(message)


def resolve_corners(tokens, value):
    if not isinstance(value, dict) or not value:
        raise CornerError('Declare one or more physical corners')
    resolved = {}
    for corner, fact in value.items():
        if corner not in CORNERS or not isinstance(fact, dict):
            raise CornerError('Expected a named physical corner and shape object', corner)
        shape = fact.get('shape')
        if shape not in ('bevel', 'square'):
            raise CornerError('Expected bevel or square', corner, 'shape')
        allowed = {'shape', 'tolerance_px'} | ({'size'} if shape == 'bevel' else set())
        for extra in fact.keys() - allowed:
            raise CornerError('Unknown corner member', corner, extra)
        tolerance = fact.get('tolerance_px', 1)
        if not is_number(tolerance) or not 0 <= tolerance <= 2:
            raise CornerError('Expected a tolerance of 0 to 2 CSS pixels', corner, 'tolerance_px')
        resolved[corner] = {**fact, 'tolerance_px': tolerance}
        if shape == 'bevel':
            try:
                kind, size = tokens.reference(fact.get('size'))
                dimension = DIMENSION.fullmatch(size) if kind == 'dimension' else None
                if not dimension or float(dimension[1]) <= 0:
                    raise ValueError()
            except (KeyError, ValueError):
                raise CornerError('Expected a positive dimension token for the 45-degree cut', corner, 'size') from None
            resolved[corner]['size'] = size
    return resolved
