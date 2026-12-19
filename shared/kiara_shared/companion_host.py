"""Minimal host page for the project companion, embedded in the Bureau.

The page only loads the companion script and its styles. The Bureau displays
it inside a small same-origin iframe and bounds that frame to the measured
launcher, panel or compact icon. No native window, OS notification or bridge
is involved.
"""

import json


HELPER = r"""
(() => {
  if (window.parent === window) return;
  // The portal only answers under its authenticated proxy prefix (/kiara or
  // /agent). The shared script keeps using root paths, as it does on Windows.
  const prefix = typeof config.web_prefix === 'string' ? config.web_prefix : '';
  if (prefix) {
    const nativeFetch = window.fetch.bind(window);
    window.fetch = (input, init) => {
      if (typeof input === 'string' && input.startsWith('/') && !input.startsWith('//')
          && input !== prefix && !input.startsWith(prefix + '/')) {
        input = prefix + input;
      }
      return nativeFetch(input, init);
    };
  }
  const visible = node => Boolean(node) && !node.hidden
    && node.getClientRects().length > 0 && getComputedStyle(node).display !== 'none';
  const limit = panel => panel.classList.contains('is-expanded') ? 720 : 590;
  const watched = {subtree: true, childList: true, characterData: true,
    attributes: true, attributeFilter: ['hidden', 'class', 'style']};
  let observer = null;
  // A collapsed host is only a few dozen pixels tall. Measure the wanted
  // panel independently from that current viewport, then let the parent bound
  // it to its real window. The observer pauses during the temporary style so
  // this measurement cannot reschedule itself.
  // The width is intrinsic: the panel keeps its 320 px design width even in a
  // 48 px iframe, so it must never be read back from the current viewport.
  const parentWidth = () => {
    try {
      const width = window.parent.innerWidth;
      if (Number(width) > 0) return width;
    } catch { /* Cross-origin parent: fall back to this viewport. */ }
    return window.innerWidth;
  };
  const wantedPanelWidth = panel => {
    observer?.disconnect();
    const previous = {width: panel.style.width, maxWidth: panel.style.maxWidth,
                      boxSizing: panel.style.boxSizing};
    panel.style.boxSizing = 'border-box';
    panel.style.maxWidth = 'none';
    panel.style.width = '320px';
    const intrinsic = Math.ceil(panel.getBoundingClientRect().width);
    // 18 px right margin, border-box: the panel then fits the parent window.
    const width = Math.max(48, Math.min(intrinsic, 320, Math.floor(parentWidth()) - 18));
    panel.style.boxSizing = previous.boxSizing;
    panel.style.maxWidth = width + 'px';
    panel.style.width = width + 'px';
    observer?.observe(document.body, watched);
    return width;
  };
  const wantedPanelHeight = panel => {
    observer?.disconnect();
    const previousMax = panel.style.maxHeight;
    const previousHeight = panel.style.height;
    panel.style.maxHeight = 'none';
    panel.style.height = 'auto';
    const natural = Math.ceil(panel.getBoundingClientRect().height);
    panel.style.maxHeight = previousMax;
    panel.style.height = previousHeight;
    observer?.observe(document.body, watched);
    return Math.min(natural, limit(panel));
  };
  let sent = '';
  const publish = () => {
    const panel = document.querySelector('.pc-panel');
    const open = visible(panel);
    let size;
    if (open) {
      const width = wantedPanelWidth(panel);
      size = {width: width + 18, height: wantedPanelHeight(panel) + 18};
    } else {
      const rects = [...document.querySelectorAll('.pc-launcher,.pc-toast,.pc-mini-icon')]
        .filter(visible).map(node => node.getBoundingClientRect());
      if (!rects.length) return;
      // Right- and bottom-anchored nodes: the remaining viewport distance is
      // exactly the wanted size, whatever the current iframe measures.
      size = {width: Math.ceil(window.innerWidth - Math.min(...rects.map(rect => rect.left))),
              height: Math.ceil(window.innerHeight - Math.min(...rects.map(rect => rect.top)))};
    }
    const signature = (open ? 'open' : 'collapsed') + ':' + size.width + 'x' + size.height;
    if (signature === sent) return;
    sent = signature;
    window.parent.postMessage({type: 'kiara:companion-bounds',
      state: open ? 'open' : 'collapsed', open, ...size}, location.origin);
  };
  let queued = false;
  const schedule = () => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; publish(); });
  };
  // State changes come from hidden/class/content updates. No size polling.
  observer = new MutationObserver(schedule);
  observer.observe(document.body, watched);
  window.addEventListener('resize', schedule);
  schedule();
})();
"""


def render(read, nonce, *, platform, storage, prefix=''):
    """Return the embedded companion host page as text."""
    config = json.dumps({'storage': storage, 'key': '', 'platform': platform,
                         'web_prefix': prefix},
                        ensure_ascii=False).replace('<', '\\u003c')
    script = read('project-companion.js').replace('</script', r'<\/script')
    style = read('project-reply.css')
    return f'''<!doctype html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Suivi des projets �� Kiara</title>
<style nonce="{nonce}">
html,body{{margin:0;height:100%;background:transparent;color-scheme:light dark}}
body{{font:15px/1.5 "Segoe UI",system-ui,sans-serif}}
/* The host iframe is anchored right/bottom and sized to this panel. Fixed
   widths keep the wanted size independent from the current iframe viewport. */
body[data-kiara-companion-host] .pc-panel{{right:18px;bottom:18px;
  box-sizing:border-box;width:320px;max-width:320px;
  max-height:min(590px,calc(100vh - 18px))}}
body[data-kiara-companion-host] .pc-panel.is-expanded{{max-height:min(720px,
  calc(100vh - 18px))}}
body[data-kiara-companion-host] .pc-toast{{right:18px;bottom:62px}}
</style>
<style nonce="{nonce}">{style}</style></head>
<body data-kiara-companion-host="true">
<script nonce="{nonce}">const config={config};
const platformCapabilities=Object.freeze({{platform:{json.dumps(platform)}}});</script>
<script nonce="{nonce}">{HELPER}</script>
<script nonce="{nonce}">{script}</script>
</body></html>'''
