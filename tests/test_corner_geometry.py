"""Independent analytic specimens and public CLI tests for issue 9."""
from math import hypot
from pathlib import Path

import pytest
from PIL import Image

from tests.m2_support import captured_artifact, dereference, draft, read_json

TL, TR, BR, BL = 'top-left', 'top-right', 'bottom-right', 'bottom-left'
BEVEL = {'shape':'bevel', 'size':'{chamfer.base}', 'tolerance_px':1}
FACTS = {TL:BEVEL, TR:{'shape':'square'}, BR:BEVEL, BL:{'shape':'square'}}
POLYGON = 'polygon(10px 0, 100% 0, 100% calc(100% - 10px), calc(100% - 10px) 100%, 0 100%, 0 10px)'


@pytest.mark.parametrize('scale', [1, 1.5, 2, 3])
def test_pixel_answer_key(scale):
    from kinbase_design.checks.corner_pixels import measure_corner

    # Supersample a fractional-origin box analytically, without a browser, CSS
    # parser, renderer or production probe offsets. Paint only the top-left cut.
    box = (6.25, 7.75, 53, 49)
    for drawn, expected in [('bevel', 'verified'), ('round', 'mismatch'), ('square', 'mismatch')]:
        image = Image.new('RGB', (int(70*scale), int(70*scale)), 'white')
        for py in range(image.height):
            for px in range(image.width):
                ink = 0
                for dx,dy in ((.25,.25),(.75,.25),(.25,.75),(.75,.75)):
                    x = (px+dx)/scale-box[0]
                    y = (py+dy)/scale-box[1]
                    if 0 <= x < box[2] and 0 <= y < box[3]:
                        ink += (x+y >= 10 if drawn == 'bevel' else
                                (max(x,y) >= 10 or hypot(10-x,10-y) <= 10) if drawn == 'round' else True)
                image.putpixel((px,py), (255-round(255*ink/4),)*3)
        result = measure_corner(image, box, TL, 'bevel', 10, 1, scale)
        assert result['status'] == expected, result
        for probe in result['probes']:
            x,y = probe['pixel']
            inside = (x+.5)/scale-box[0] + (y+.5)/scale-box[1] >= 10
            assert probe['expected'] == ('A' if inside else 'B')
        assert {p['expected'] for p in result['probes']} == {'A','B'}


def test_loose_size_band_cannot_verify_a_larger_round():
    from PIL import ImageDraw
    from kinbase_design.checks.corner_pixels import measure_corner

    # This 13px round hits the inside/outside size probes of a 10px bevel
    # at +/-2px. Its edge intercepts and midpoint cannot belong to one line.
    image = Image.new('RGB', (640, 640), 'white')
    ImageDraw.Draw(image).rounded_rectangle((80, 80, 559, 559), radius=104, fill='black')
    image = image.resize((80, 80), Image.Resampling.BOX)
    result = measure_corner(image, [10, 10, 60, 60], TL, 'bevel', 10, 2)
    assert result['status'] in {'mismatch', 'unverified'}


def declare(library, language):
    language['style']['chamfer'] = {'base':{'$type':'dimension', '$value':'10px'}}
    language['components']['card']['properties']['corners'] = FACTS
    library.write(language)


def test_schema_and_resolution(library, language):
    declare(library, language)
    library.validate('tidal', accepted=True)
    resolved = library.json('resolve','tidal','card')['properties']['corners']['value']
    assert resolved[BR] == {'shape':'bevel','size':'10px','tolerance_px':1}
    language['components']['card']['states'] = {'hover': {'border-radius':'{size.body}'}}
    library.write(language)
    hover = library.json('resolve','tidal','card','--state','hover')['properties']
    assert 'corners' not in hover and hover['border-radius']['value'] == '16px'
    props = language['components']['card']['properties']
    for invalid in ({TL:{'shape':'circle'}}, {TL:{'shape':'square','size':'{size.body}'}},
                    {BR:{**BEVEL,'size':'10px'}}, {BR:{**BEVEL,'size':'{color.ink}'}},
                    {BR:{**BEVEL,'tolerance_px':True}}, {'left':BEVEL}, {}, 'polygon(...)'):
        props['corners'] = invalid
        library.write(language)
        failed = library.json('validate','tidal',code=1)
        assert any(f['pointer'].startswith('/components/card/properties/corners') for f in failed['findings'])


def article(style='', text=''):
    return (f'<article data-kd-construct="card" style="{style}">'
            f'<h2 data-kd-slot="card.title">{text}</h2></article>')


@pytest.mark.browser
@pytest.mark.browser_timeout(180)
def test_cli_judges_each_rendered_corner(library, language, tmp_path):
    declare(library, language)
    preview = tmp_path/'preview'
    library.cli('build-preview', 'tidal', '--out', preview)
    # Include the generated stylesheet; the other cases override its outline
    # completely, with independently authored native and polygon declarations.
    head = ('<!doctype html><title>Shapes</title><link rel="stylesheet" href="preview/language.css">'
            '<style>body{background:white} article{margin:32px;width:120px;height:80px;background:#123456}</style>')
    cases = {
        'generated': ('', []),
        'polygon': (f'clip-path:{POLYGON}', []),
        'native': ('clip-path:none;border-radius:10px 0;corner-shape:bevel', []),
        'within-tolerance': ('clip-path:'+POLYGON.replace('10px','11px'), []),
        'missing': ('clip-path:none', [TL, BR]),
        'opposite': ('clip-path:none;border-radius:0 10px;corner-shape:bevel', [TL,TR,BR,BL]),
        'round': ('clip-path:none;border-radius:10px 0', [TL,BR]),
        'undersized': ('clip-path:'+POLYGON.replace('10px','5px'), [TL,BR]),
        'oversized': ('clip-path:'+POLYGON.replace('10px','16px'), [TL,BR]),
        'low-contrast': ('background:white', [TL,TR,BR,BL]),
        'pseudo-mask': ('clip-path:none;background:transparent', [TL,TR,BR,BL]),
        'masked': ('mask-image:linear-gradient(black,black)', [TL,TR,BR,BL]),
        # Every local corner matches, but this polygon also bites into a long edge.
        'notched-edge': ('clip-path:'+POLYGON.replace('10px 0,', '10px 0, 45% 0, 50% 20px, 55% 0,'), [TL,TR,BR,BL]),
        'unknown-clip': ('clip-path:inset(0 round 10px)', [TL,TR,BR,BL]),
    }
    for success in (True,False):
        arguments = []
        for name,(style, failures) in cases.items():
            if (not failures) != success:
                continue
            page = tmp_path/(name+'.html')
            extra = ''
            if name == 'pseudo-mask':
                # The generated layer draws a visually correct silhouette over a square box.
                extra = ('<style>article::before{content:"";position:absolute;inset:0;background:#123456;'
                         'mask-image:linear-gradient(135deg,transparent 7.071px,black 7.071px),'
                         'linear-gradient(-45deg,transparent 7.071px,black 7.071px);mask-composite:intersect}</style>')
            page.write_text(head+extra+article(style))
            arguments.extend(('--page',page))
        # Bound the number of pages per verify invocation.
        for start in range(0,len(arguments),6):
            report = library.json('verify','tidal',*arguments[start:start+6],'--widths','320',
                                  '--no-javascript','--out',tmp_path/f'proof-{success}-{start}',code=0 if success else 1)
            assert report['accepted'] == success
            for item in report['checked']['pages']:
                name = item['id']
                observations = [o for o in report['summary']['corner_observations'] if o['page']==name]
                assert {o['corner'] for o in observations} == set(FACTS)
                assert {o['corner'] for o in observations if o['status']!='verified'} == set(cases[name][1])
                for o in observations:
                    want = ('unverified' if name in ('low-contrast','masked','pseudo-mask','unknown-clip','notched-edge') else
                            'mismatch' if o['corner'] in cases[name][1] else 'verified')
                    assert o['status'] == want, o
                    assert (Path(report['out'])/o['screenshot']).is_file()
                assert {f['measured']['corner'] for f in report['findings']
                        if f['rule']=='off-language-shape' and any(o['page']==name for o in f['occurrences'])} == set(cases[name][1])


@pytest.mark.browser
def test_capture_and_offline_draft(library, fixture_site):
    page = fixture_site.root/'shapes.html'
    page.write_text('<style>body{margin:20px;background:white} article{background:#123456;color:white;'
                    'margin:16px;width:160px;height:80px} h2{padding:22px}</style><main><section>'
                    + article('border-radius:10px 0;corner-shape:bevel', 'First')
                    + ''.join(article('clip-path:'+POLYGON, name) for name in ('Second','Third'))
                    + '</section></main><aside style="width:60px;height:50px;border-radius:10px;mask-image:linear-gradient(black,black)">Aside</aside>')
    url = fixture_site.url+'/shapes.html'
    result = library.json('capture','--url',url,'--widths','375')
    artifact, root, captured = captured_artifact(library,[url],result)
    assert not captured['problems']
    styles = read_json(root/captured['pages'][0]['widths']['375']['styles'])
    cards = [n for n in styles['nodes'] if n['tag']=='article']
    assert len(cards) == 3
    for n in cards:
        ev = n['corner_evidence']
        assert ev['status'] == 'verified' and ev['corners'][BR]['size_px'] == 10
        assert ev['corners'][TL]['probes'] and ev['corners'][BL]['shape'] == 'square'
    masked = next(n for n in styles['nodes'] if n['tag']=='aside')
    assert masked['corner_evidence']['status'] == 'unverified'
    assert any('unverified' in n['message'] for n in captured['notes'])
    fixture_site.available = False
    draft_root, document, summary = draft(library,[artifact],'clipped')
    provenance = read_json(draft_root/'provenance.json')['/components/card/properties/corners']
    witness = provenance['inputs'][0]
    assert witness['artifact'] == artifact and 'corner_evidence' in witness['location']
    props = document['components']['card']['properties']
    assert 'border-radius' not in props
    for corner, fact in FACTS.items():
        assert props['corners'][corner]['shape'] == fact['shape']
        if fact['shape'] == 'bevel':
            assert dereference(document['style'],props['corners'][corner]['size']) == '10px'
    assert any('unverified' in n['message'] for n in summary['findings'])


@pytest.mark.browser
def test_corner_evidence_does_not_mix_animation_frames(library, language, tmp_path):
    declare(library, language)
    head = ('<!doctype html><title>Moving card</title><style>'
            'body{background:white}article{margin:32px;width:120px;height:80px;background:#123456}'
            'article{animation:motion 60s linear both}@keyframes motion{'
            'from{clip-path:polygon(0 0,100% 0,100% 100%,100% 100%,0 100%,0 0)}'
            f'to{{clip-path:{POLYGON}}}}}</style>')
    html = tmp_path/'moving.html'
    html.write_text(head+article())
    report = library.json('verify','tidal','--page',html,'--widths','375',code=1)
    assert not report['accepted']
    corners = report['summary']['corner_observations']
    assert {o['corner'] for o in corners} == set(FACTS)
    assert all(o['status']=='unverified' and 'animation' in o['reason'] for o in corners)


@pytest.mark.browser
def test_non_contract_decoration_keeps_legacy_acceptance(library, language, tmp_path):
    html = tmp_path/'legacy.html'
    html.write_text('<!doctype html><title>Legacy</title>'
                    '<div aria-hidden="true" style="width:32px;height:32px;clip-path:circle(40%)"></div>')
    report = library.json('verify','tidal','--page',html,'--widths','375','--no-javascript',code=0)
    assert report['accepted']
    assert any(f['rule']=='off-language-shape' and f['type']=='coverage'
               and f['measured']['status']=='unverified' for f in report['findings'])


@pytest.mark.browser
def test_beveled_native_control_preserves_visible_keyboard_focus():
    from io import BytesIO
    from PIL import ImageChops
    from playwright.sync_api import sync_playwright
    from kinbase_design.checks.corner_pixels import measure_corner
    from kinbase_design.render.styles import treatments

    facts = {TL: {'shape':'bevel', 'size':'10px'}, BR: {'shape':'bevel', 'size':'10px'}}
    _, control_css, _ = treatments({'corners':{'value':facts}}, control=True)
    base = (Path(__file__).resolve().parents[1]/'kinbase_design/render/base.css').read_text()
    with sync_playwright() as playwright, playwright.chromium.launch() as browser:
        page = browser.new_page(viewport={'width':240, 'height':120})
        for style, bevel in ((control_css, True), ('', False)):
            page.set_content('<style>'+base+
                'body{background:white;--kd-focus-color:#ffac33}'
                'button{margin:24px;border:0;width:120px;height:60px;background:#123456;color:white}'
                '</style><button style="'+style+'">Book now</button>')
            box = page.get_by_role('button').bounding_box()
            before = Image.open(BytesIO(page.screenshot())).convert('RGB')
            page.keyboard.press('Tab')
            assert page.get_by_role('button').evaluate('b => b.matches(":focus-visible")')
            after = Image.open(BytesIO(page.screenshot())).convert('RGB')
            assert ImageChops.difference(before, after).getbbox() is not None
            if bevel:
                x,y,w,h = (box[k] for k in ('x','y','width','height'))
                # The ring is inside the shape; it must not fill the cut tip.
                for sample in ((x+1,y+1),(x+w-2,y+h-2)):
                    assert before.getpixel(sample) == after.getpixel(sample) == (255,255,255)
                for corner in (TL,BR):
                    assert measure_corner(before,(x,y,w,h),corner,'bevel',10,1)['status']=='verified'
