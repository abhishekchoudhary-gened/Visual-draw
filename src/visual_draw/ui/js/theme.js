// The theme panel: colour roles and each screen's sizes.
import { $, el } from './dom.js';

export function drawTheme(theme) {
  $('#theme-version').textContent = `${theme.version} · ${theme.font.family} · seed ${theme.seed}`;
  $('#swatches').replaceChildren(...Object.entries(theme.colours).map(([role, hex]) =>
    el('div', { class: 'swatch', title: hex }, el('i', { style: `background:${hex}` }), role)));
  $('#targets tbody').replaceChildren(...Object.entries(theme.targets).map(([name, t]) => el('tr', {},
    el('td', {}, name), el('td', {}, `${t.width}×${t.height}`), el('td', {}, `${t.text_px.label} px`),
    el('td', {}, `${t.min_font_px} px`), el('td', {}, `${t.min_shape_px} / ${t.min_unit_px} px`), el('td', {}, t.formats.join(', ')))));
}
