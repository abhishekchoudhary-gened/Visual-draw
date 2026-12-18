// A figure's route: what the model chose, what it took after falling back (each route tried, and why it passed or
// failed), and a reviewer's choice, which redraws the figure at once from the model's saved answer (no model call).
import { api, el } from './dom.js';

const ROUTE_WORDS = { draw: 'drawn from a spec', cutout: 'cut out and repainted', crop: 'textbook picture' };

export function routePanel(f, runId, onChanged) {
  if (f.selected === false || !f.decision) return '';
  const status = el('span', { class: 'route-status', role: 'status' });
  const select = el('select', { 'aria-label': `Route for ${f.title}` },
    el('option', { value: '' }, `Model's choice (${f.decision})`),
    ...['draw', 'cutout', 'crop'].map((r) => el('option', { value: r }, `${r}: ${ROUTE_WORDS[r]}`)));
  select.value = f.reviewer_route ?? '';
  select.addEventListener('change', async () => {
    select.disabled = true;
    status.className = 'route-status';
    status.textContent = 'drawing…';
    try {
      const figure = await api(`/api/runs/${encodeURIComponent(runId)}/figures/${f.id}/route`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ route: select.value || null }),
      });
      onChanged(figure);
    } catch (err) {
      select.value = f.reviewer_route ?? '';
      select.disabled = false;
      status.className = 'route-status bad';
      status.textContent = err.message;
    }
  });
  const fellBack = f.route && f.route !== (f.reviewer_route ?? f.decision);
  return el('div', { class: 'route' },
    el('div', { class: 'route-line' },
      el('span', {}, 'Model chose ', el('b', {}, f.decision)),
      f.route ? el('span', {}, ' → used ', el('b', {}, f.route)) : '',
      f.device_route && f.device_route !== f.route ? el('span', {}, ' · device used ', el('b', {}, f.device_route)) : '',
      f.reviewer_route ? el('span', { class: 'chip on', title: 'A reviewer chose this route' }, 'reviewer') : '',
      fellBack ? el('span', { class: 'chip', title: 'The chosen route failed a check' }, 'fell back') : '',
      el('label', { class: 'route-pick' }, 'Route: ', select), status),
    f.attempts?.length
      ? el('ol', { class: 'attempts' }, ...f.attempts.map((a) => el('li', { class: a.ok ? 'pass' : 'fail' },
        el('b', {}, a.route), `: ${a.why}`, a.seconds ? el('span', { class: 'secs' }, ` (${a.seconds.toFixed(2)} s)`) : '')))
      : '');
}
