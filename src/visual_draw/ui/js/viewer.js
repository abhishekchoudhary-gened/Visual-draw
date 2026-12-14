// A full-size viewer for any picture of a figure: arrows step through the figure's pictures, Escape closes. A device
// picture can be shown at its real size or enlarged 2× (its pixels kept sharp), to judge it as a child would see it.
import { $, el, file } from './dom.js';

let items = [];
let at = 0;
let zoom = 1;

function show() {
  const item = items[at];
  const img = el('img', { src: file(item.path), alt: item.label, class: item.real ? 'device' : '' });
  if (item.real) img.style.width = `${320 * zoom}px`;
  $('#viewer-body').replaceChildren(img);
  $('#viewer-label').textContent = `${item.label} (${at + 1} of ${items.length})`;
  $('#viewer-zoom').hidden = !item.real;
  $('#viewer-zoom').textContent = zoom === 1 ? 'Enlarge 2×' : 'Real size';
}

export function openViewer(group, index) {
  items = group;
  at = Math.max(0, index);
  zoom = 1;
  $('#viewer').hidden = false;
  show();
  $('#viewer-close').focus();
}

function close() {
  $('#viewer').hidden = true;
}

function step(by) {
  at = (at + by + items.length) % items.length;
  show();
}

export function setUpViewer() {
  $('#viewer-close').addEventListener('click', close);
  $('#viewer-prev').addEventListener('click', () => step(-1));
  $('#viewer-next').addEventListener('click', () => step(1));
  $('#viewer-zoom').addEventListener('click', () => { zoom = zoom === 1 ? 2 : 1; show(); });
  $('#viewer').addEventListener('click', (e) => { if (e.target.id === 'viewer') close(); });
  document.addEventListener('keydown', (e) => {
    if ($('#viewer').hidden) return;
    if (e.key === 'Escape') close();
    if (e.key === 'ArrowLeft') step(-1);
    if (e.key === 'ArrowRight') step(1);
  });
}
