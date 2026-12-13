"""Bind corner facts to the same boxes styled by the renderer and read their saved crops."""
from contextlib import ExitStack
from PIL import Image
from ..artifacts.corner_styles import construction, has_outline, paint_blocker
from ..language.resolver import Resolver, property_pointer
from .corner_pixels import measure_corner
from .evaluate import breakpoint_at


def check_corners(evaluation, page, width, snapshot, screenshot, *, site=False):
    resolver = Resolver(evaluation.document, evaluation.vocabulary)
    bp = breakpoint_at(evaluation.document, width)
    results = []
    with ExitStack() as files:
        image = None
        for node in snapshot['nodes']:
            scope = node.get('slot') or node.get('part') or node.get('construct')
            if not scope or (scope == node.get('construct') and scope not in evaluation.vocabulary['constructs']):
                continue
            if node.get('slot') and node.get('heading'):
                scope += '.h' + str(node['heading'])
            if node['state'] not in evaluation.vocabulary['constructs'][resolver.scope(scope).construct]['states']:
                continue
            fact = resolver.resolve(scope, node['state'], bp)['properties'].get('corners')
            if not fact:
                continue
            pointer = property_pointer(evaluation.document, evaluation.vocabulary, 'corners', fact)
            controls = node.get('controlStyles')
            for box in ([node] if controls is None else controls or [{}]):
                if box.get('index') is not None:
                    snapshot['nodes'][box['index']]['cornerTreatment'] = True
                reason = box.get('cornerBlocker') or paint_blocker(box.get('css', {}))
                if not node['visible'] or not box.get('box'):
                    reason = 'no visible target box'
                if not reason:
                    kind, hint = construction(box['css'], box['box'])
                    if kind == 'unsupported':
                        reason = hint
                    elif image is None:
                        image = files.enter_context(Image.open(screenshot))
                for corner, spec in fact['value'].items():
                    if reason:
                        evidence = {'status': 'unverified', 'reason': reason}
                    else:
                        size = spec.get('size', '0px')
                        size_px = float(size[:-3])*snapshot['rootSize'] if size.endswith('rem') else float(size[:-2])
                        evidence = measure_corner(image, box['box'], corner, spec['shape'], size_px,
                                                  spec['tolerance_px'], snapshot['deviceScale'])
                    evidence.update(corner=corner, element=box.get('path',node['path']), box=box.get('box'),
                                    expected=spec, screenshot=screenshot.name, pointer=pointer+'/'+corner,
                                    page=page, width=width, device_scale=snapshot['deviceScale'], target=scope)
                    results.append(evidence)
                    if evidence['status'] != 'verified':
                        message = evidence.get('reason', 'interior/exterior witnesses disagree with the declaration')
                        evaluation.add('off-language-shape', page, width, scope,
                                       type='missing' if evidence['status']=='unverified' else 'violation',
                                       measured=evidence, threshold=spec, pointer=evidence['pointer'],
                                       expected='rendered '+spec['shape'], message=f'{corner} {evidence["status"]}: {message}',
                                       context={'corner':corner, 'pointer':pointer})
    if site:
        # A clip or mask has no numeric radius for closed-set membership to judge.
        for node in snapshot['nodes']:
            if node['visible'] and not node.get('cornerTreatment') and has_outline(node['css']):
                evaluation.add('off-language-shape', page, width, node['target'], type='coverage',
                               measured={'status':'unverified', 'element':node['path']},
                               expected='a declared corner treatment for this outline',
                               message='Rendered outline has no declared corner facts', context={'element':node['path']})
    return results
