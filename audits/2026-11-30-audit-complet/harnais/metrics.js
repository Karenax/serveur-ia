module.exports = `(() => {
  const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const name = el => (el.getAttribute('aria-label') || (el.getAttribute('aria-labelledby') && (el.getAttribute('aria-labelledby').split(/\\s+/).map(id => document.getElementById(id)?.textContent || '').join(' '))) || (el.labels && el.labels.length ? [...el.labels].map(l => l.textContent).join(' ') : '') || (el.closest('label')?.textContent || '') || el.textContent || el.getAttribute('title') || el.getAttribute('placeholder') || '').trim().replace(/\\s+/g, ' ');
  const out = { overflowX: document.documentElement.scrollWidth > innerWidth, h1: [...document.querySelectorAll('h1')].map(h => h.textContent.trim()), buttons: [], inputs: [], links: [], imgs: [], contrast: [], title: document.title };
  for (const b of document.querySelectorAll('button')) { if (!vis(b)) continue; const n = name(b); const r = b.getBoundingClientRect(); if (!n) out.buttons.push({ t: 'sans-nom', html: b.outerHTML.slice(0, 120) }); else if (r.width < 24 || r.height < 24) out.buttons.push({ t: 'petit', n, w: Math.round(r.width), h: Math.round(r.height) }); }
  for (const i of document.querySelectorAll('input,select,textarea')) { if (!vis(i) || i.type === 'hidden') continue; if (!name(i)) out.inputs.push({ t: i.tagName + ':' + (i.type || ''), ph: i.placeholder || '' }); }
  for (const a of document.querySelectorAll('a')) { if (!vis(a)) continue; if (!name(a)) out.links.push(a.outerHTML.slice(0, 120)); }
  for (const im of document.querySelectorAll('img')) { if (!vis(im)) continue; if (!im.getAttribute('alt')) out.imgs.push(im.src.slice(-60)); }
  const parse = c => { const m = c.match(/rgba?\\(([^)]+)\\)/); if (!m) return null; const p = m[1].split(',').map(Number); return p.length === 3 ? p : (p[3] < 1 ? null : p.slice(0, 3)); };
  const lum = ([r, g, b]) => { const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
  const bgOf = el => { let e = el; while (e) { const c = parse(getComputedStyle(e).backgroundColor); if (c) return c; e = e.parentElement; } return [255, 255, 255]; };
  const seen = new Set();
  for (const el of document.querySelectorAll('h1,h2,h3,p,span,button,a,td,th,li,label,summary,strong,small')) {
    if (!vis(el)) continue;
    const txt = (el.childElementCount === 0 ? el.textContent : '').trim();
    if (!txt || txt.length > 80) continue;
    const key = txt.slice(0, 40) + getComputedStyle(el).color;
    if (seen.has(key)) continue; seen.add(key);
    const fg = parse(getComputedStyle(el).color); if (!fg) continue;
    const bg = bgOf(el);
    const l1 = lum(fg), l2 = lum(bg);
    const ratio = (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
    const size = parseFloat(getComputedStyle(el).fontSize); const bold = +getComputedStyle(el).fontWeight >= 700;
    const large = size >= 24 || (size >= 18.66 && bold);
    const need = large ? 3 : 4.5;
    if (ratio < need && out.contrast.length < 40) out.contrast.push({ txt: txt.slice(0, 50), ratio: +ratio.toFixed(2), need, fg: getComputedStyle(el).color, bg: 'rgb(' + bg.join(',') + ')' });
  }
  return out;
})()`;
