import {useEffect, useState, type CSSProperties} from 'react';

const paletteKey = 'kiara-appearance-colors';
const roles = ['bg', 'sidebar', 'panel', 'raised', 'hover', 'text', 'muted', 'green',
  'green-tint', 'selection', 'line', 'danger', 'gold', 'scrollbar'];
const fonts: Record<string, string> = {
  system: 'Segoe UI, system-ui, sans-serif', humanist: 'Arial, Helvetica, sans-serif',
  serif: 'Georgia, Cambria, serif', mono: 'Consolas, Cascadia Code, monospace',
};
const sizes: Record<string, string> = {compact: '14px', standard: '15px', large: '17px', extra: '19px'};
const keys = [paletteKey, 'fred-theme', 'agent-ui-theme', 'fred-reading-font', 'fred-reading-size'];

type Palette = Record<string, unknown>;
function colorMap(value: unknown): Palette {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Palette : {};
}

function appearance() {
  const style: Record<string, string> = {};
  let palettes: Record<'light' | 'dark', Palette> = {light: {}, dark: {}};
  let choice = 'light';
  try {
    choice = localStorage.getItem('fred-theme') || localStorage.getItem('agent-ui-theme') || 'light';
    const font = localStorage.getItem('fred-reading-font');
    const size = localStorage.getItem('fred-reading-size');
    if (font && Object.prototype.hasOwnProperty.call(fonts, font)) style['--kiara-appearance-font'] = fonts[font];
    if (size && Object.prototype.hasOwnProperty.call(sizes, size)) style['--kiara-appearance-size'] = sizes[size];
    const saved = colorMap(JSON.parse(localStorage.getItem(paletteKey) || '{}'));
    if ('light' in saved || 'dark' in saved) {
      palettes = {light: colorMap(saved.light), dark: colorMap(saved.dark)};
    } else {
      const dark = choice === 'dark' || (choice === 'system' && window.matchMedia?.('(prefers-color-scheme: dark)').matches);
      palettes[dark ? 'dark' : 'light'] = saved;
    }
  } catch { /* A missing or malformed palette falls back to the theme. */ }
  return {style, choice, palettes};
}

export function useWorkspaceAppearance() {
  const [{style, choice, palettes}, setAppearance] = useState(appearance);
  const [systemDark, setSystemDark] = useState(() => window.matchMedia?.('(prefers-color-scheme: dark)').matches ?? false);
  useEffect(() => {
    const sync = (event: StorageEvent) => {
      if (event.key === null || keys.includes(event.key)) setAppearance(appearance());
    };
    const media = window.matchMedia?.('(prefers-color-scheme: dark)');
    const change = (event: MediaQueryListEvent) => setSystemDark(event.matches);
    window.addEventListener('storage', sync);
    media?.addEventListener('change', change);
    return () => {
      window.removeEventListener('storage', sync);
      media?.removeEventListener('change', change);
    };
  }, []);
  const theme = choice === 'dark' || (choice === 'system' && systemDark) ? 'dark' : 'light';
  const activeStyle = {...style};
  for (const role of roles) {
    const color = palettes[theme]['--' + role];
    if (typeof color === 'string' && /^#[0-9a-f]{6}$/i.test(color)) {
      activeStyle['--kiara-appearance-' + role] = color;
    }
  }
  return {style: activeStyle as CSSProperties, theme};
}
