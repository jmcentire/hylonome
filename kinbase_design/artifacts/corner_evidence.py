"""Keep capture candidates and their pixel witnesses with the immutable source view."""
from contextlib import ExitStack
from io import BytesIO
from PIL import Image
from .corner_styles import construction, paint_blocker
from ..checks.corner_pixels import measure_corner


def record_corners(data, png):
    with ExitStack() as files:
        image = None
        for node in data['nodes']:
            kind, candidate = construction(node['styles'], node['box'])
            reason = node.get('cornerBlocker')
            if kind == 'uniform-radius' and not reason:
                continue  # Existing scalar radius treatment.
            if kind != 'cuts':
                reason = reason or candidate
            else:
                reason = reason or paint_blocker(node['styles'])
            if reason:
                evidence = {'status':'unverified', 'reason':reason}
            else:
                if image is None:
                    image = files.enter_context(Image.open(BytesIO(png)))
                observations = {}
                for corner, size in candidate.items():
                    shape = 'bevel' if size else 'square'
                    observed = measure_corner(image, node['box'], corner, shape, size, 1, data['deviceScale'])
                    observations[corner] = {**observed, 'shape':shape, 'size_px':size}
                verified = all(v['status']=='verified' for v in observations.values())
                evidence = {'status':'verified' if verified else 'unverified', 'corners':observations}
            node['corner_evidence'] = evidence
            if evidence['status'] == 'unverified':
                data['notes'].append(f'{node["selector"]}: corner geometry unverified ({reason or "see screenshot probes"})')
