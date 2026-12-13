element => {
  const masked = s => ['mask-image','mask-border-source','-webkit-mask-box-image-source']
    .some(k => { const value = s.getPropertyValue(k); return value && value !== 'none'; });
  for (const pseudo of ['::before', '::after']) {
    const s = getComputedStyle(element, pseudo);
    if (!['none', 'normal'].includes(s.content) && (masked(s) || s.clipPath !== 'none'))
      return 'clipped or masked generated paint';
  }
  if (element.getClientRects().length !== 1) return 'fragmented or absent border box';
  for (let e = element; e; e = e.parentElement) {
    if (e.getAnimations().some(a => a.pending || a.playState === "running"))
      return 'animation can change the corner between measurement and capture';
    const s = getComputedStyle(e);
    if (masked(s) || (e !== element && s.clipPath && s.clipPath !== 'none'))
      return 'masked or ancestor-clipped corner';
    if ([s.transform,s.rotate,s.scale,s.perspective].some(v => v && v !== 'none') ||
        (s.zoom && s.zoom !== 'normal' && Number(s.zoom) !== 1))
      return 'transformed corner coordinates';
  }
  return null;
}
