"""Pure perceptual colour and scale measurements over captured values."""
from collections import Counter
import math
import re
from fractions import Fraction
from ..artifacts.corner_styles import construction
from ..checks.math import color
from ..config import (INGEST_COLOR_DELTA_E, INGEST_TYPE_TOLERANCE_PX,
                      INGEST_SPACE_TOLERANCE_PX, INGEST_SPACE_CANDIDATE_LIMIT, INGEST_DEFAULT_SPACE, INGEST_FULL_RADIUS_PX, IngestConfig)


def hex_color(value):
    rgba=color(value)
    if rgba is None and isinstance(value,str):
        match=re.fullmatch(r'(oklch|oklab|color)\((.*?)\)',value)
        if match:
            try:
                kind,body=match.groups();parts=re.split(r'\s*/\s*',body)
                alpha=float(parts[1].rstrip('%'))/(100 if parts[1].endswith('%') else 1) if len(parts)>1 else 1
                channels=parts[0].split()
                if kind=='color' and channels.pop(0)!='srgb':return None
                values=[float(v.rstrip('%'))/(100 if v.endswith('%') else 1) for v in channels]
                if len(values)!=3:return None
                if kind!='color':
                    light,a,b=values
                    if kind=='oklch':a,b=a*math.cos(math.radians(b)),a*math.sin(math.radians(b))
                    l=(light+.3963377774*a+.2158037573*b)**3
                    m=(light-.1055613458*a-.0638541728*b)**3
                    s=(light-.0894841775*a-1.291485548*b)**3
                    linear=(4.0767416621*l-3.3077115913*m+.2309699292*s,
                            -1.2684380046*l+2.6097574011*m-.3413193965*s,
                            -.0041960863*l-.7034186147*m+1.707614701*s)
                    values=[12.92*v if v<=.0031308 else 1.055*v**(1/2.4)-.055 for v in linear]
                rgba=tuple(max(0,min(1,v)) for v in [*values,alpha])
            except (ValueError,IndexError):return None
    if rgba is None:return None
    return '#' + ''.join(f'{round(v*255):02x}' for v in (rgba if rgba[3]<1 else rgba[:3]))


def lab(value):
    rgb=color(value)
    if rgb is None:raise ValueError('Expected an sRGB colour')
    channels=[v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in rgb[:3]]
    x,y,z=[sum(a*b for a,b in zip(row,channels))/white for row,white in
           [((.4124564,.3575761,.1804375),.95047),((.2126729,.7151522,.0721750),1),((.0193339,.1191920,.9503041),1.08883)]]
    f=lambda t:t**(1/3) if t>(6/29)**3 else t/(3*(6/29)**2)+4/29
    return 116*f(y)-16,500*(f(x)-f(y)),200*(f(y)-f(z))


def delta_e(left,right):
    """CIEDE2000 with unit parametric factors, D65 sRGB inputs or Lab triples."""
    l1,a1,b1=lab(left) if isinstance(left,str) else left
    l2,a2,b2=lab(right) if isinstance(right,str) else right
    c1,c2=math.hypot(a1,b1),math.hypot(a2,b2); c=(c1+c2)/2
    g=.5*(1-math.sqrt(c**7/(c**7+25**7)))
    ap1,ap2=(1+g)*a1,(1+g)*a2
    cp1,cp2=math.hypot(ap1,b1),math.hypot(ap2,b2)
    hp1,hp2=math.degrees(math.atan2(b1,ap1))%360,math.degrees(math.atan2(b2,ap2))%360
    dl,dc=l2-l1,cp2-cp1; dh=hp2-hp1
    if cp1*cp2==0:dh=0
    elif dh>180:dh-=360
    elif dh< -180:dh+=360
    dh=2*math.sqrt(cp1*cp2)*math.sin(math.radians(dh/2))
    lp,cp=(l1+l2)/2,(cp1+cp2)/2
    hp=hp1+hp2 if cp1*cp2==0 else (hp1+hp2)/2 if abs(hp1-hp2)<=180 else (hp1+hp2+360)/2 if hp1+hp2<360 else (hp1+hp2-360)/2
    cos=lambda d:math.cos(math.radians(d))
    t=1-.17*cos(hp-30)+.24*cos(2*hp)+.32*cos(3*hp+6)-.20*cos(4*hp-63)
    sl=1+.015*(lp-50)**2/math.sqrt(20+(lp-50)**2);sc=1+.045*cp;sh=1+.015*cp*t
    rt=-2*math.sqrt(cp**7/(cp**7+25**7))*math.sin(math.radians(60*math.exp(-((hp-275)/25)**2)))
    return math.sqrt((dl/sl)**2+(dc/sc)**2+(dh/sh)**2+rt*(dc/sc)*(dh/sh))


def palette(values,tolerance=INGEST_COLOR_DELTA_E):
    counts=Counter(v for raw in values if (v:=hex_color(raw)) is not None and (len(v)!=9 or v[-2:]!='00'))
    groups=[]
    for value,count in counts.most_common():
        group=next((g for g in groups if len(g['value'])==len(value) and (len(value)!=9 or value[-2:]==g['value'][-2:]) and delta_e(value,g['value'])<=tolerance),None)
        if group is None:group={'value':value,'count':0,'members':[]};groups.append(group)
        group['count']+=count;group['members'].append({'value':value,'delta_e':round(delta_e(value,group['value']),4)})
    return groups


def color_distance_key(source,candidate):
    """Preserve opacity when choosing among equally close sRGB colours."""
    left,right=color(source),color(candidate)
    return (abs(left[3]-right[3]),delta_e(source,candidate))


def px(value):
    if isinstance(value,(float,int)):return float(value)
    try:return float(value[:-2]) if value.endswith('px') else None
    except (AttributeError,ValueError):return None


def scale(values,tolerance=INGEST_TYPE_TOLERANCE_PX):
    result=[]
    for value in sorted(v for v in values if v is not None):
        if not result or abs(value-result[-1])>tolerance:result.append(value)
    return result


def spacing_base(values,tolerance=INGEST_SPACE_TOLERANCE_PX):
    values=sorted({v for v in values if v is not None and v>0})
    if not values:return INGEST_DEFAULT_SPACE
    unit=Fraction(str(values[0]))
    for value in values[1:]:
        step=Fraction(str(value))
        unit=Fraction(math.gcd(unit.numerator*step.denominator,step.numerator*unit.denominator),
                      unit.denominator*step.denominator)
    exact=float(unit)
    meaningful=[v for v in values if v>tolerance]
    if not meaningful:return exact
    smallest=min(meaningful)
    candidates={exact,*[v for v in values if v<=smallest+tolerance]}
    candidates.update(range(1,min(math.floor(smallest),INGEST_SPACE_CANDIDATE_LIMIT)+1))
    # A base must explain every observed step, independent of its frequency.
    # Tiny offsets within tolerance need not force the entire scale down to 1px.
    return max(base for base in candidates if all(abs(v-round(v/base)*base)<=tolerance+1e-8 for v in values))


def full_radius(value,box=()):
    size=min(box[2:4]) if box and len(box)>=4 else 0
    return value is not None and value>0 and (value>=INGEST_FULL_RADIUS_PX or size>0 and value>=size/2)


def measurements(views,extra_colors=(),settings=None):
    settings=settings or IngestConfig()
    nodes=[n for view in views for n in view.get('nodes',[])]
    styles=[{**n.get('styles',{}),**n.get('normalized_colors',{})} for n in nodes]
    sizes=scale([px(s.get('font-size')) for s in styles],settings.type_size_px)
    spaces=[n for s in styles for p in ('padding-top','padding-right','padding-bottom','padding-left','margin-top','margin-bottom','row-gap','column-gap') if (n:=px(s.get(p))) is not None and n>=0]
    radii = [(value, n.get('box', ())) for n in nodes
             for kind, value in [construction(n.get('styles', {}), n.get('box'))] if kind == 'uniform-radius' and not n.get('corner_evidence')]
    return {'palette':palette([s.get(p) for s in styles for p in ('color','background-color','border-top-color')]+list(extra_colors),settings.color_delta_e),
            'type_scale':sizes,'type_scale_ratios':[round(b/a,4) for a,b in zip(sizes,sizes[1:]) if a],
            'font_families':list(dict.fromkeys(s['font-family'] for s in styles if s.get('font-family'))),
            'spacing':scale(spaces,settings.spacing_px),'spacing_base':spacing_base(spaces,settings.spacing_px),
            'radii':scale([r for r,box in radii if not full_radius(r,box)],settings.radius_px)+(['full'] if any(full_radius(r,box) for r,box in radii) else []),
            'breakpoints':sorted({w for view in views for w in view.get('breakpoints',[])})}
