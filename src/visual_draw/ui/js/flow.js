// The pipeline as a horizontal flow: once for the whole run, and small for each figure.
import { $, el } from './dom.js';

const PROGRESS_WORDS = {
  render: 'rendering page', read_pages: 'reading page', select: 'section', spec: 'spec for figure', draw: 'drawing figure',
};

// Stages before the run's current one are done; the current one is active (with its progress), failed, or done when
// the run finished there. Stages a person did by hand are marked so.
export function drawFlow(stages, run = null) {
  const at = run ? stages.findIndex((s) => s.id === run.stage) : -1;
  $('#flow').replaceChildren(
    ...stages.map((s, i) => {
      let state = at < 0 ? '' : i < at ? 'done' : i === at ? (run.error ? 'failed' : run.finished ? 'done' : 'active') : '';
      if (state === 'done' && run.by_hand.includes(s.id)) state = 'by-hand';
      const p = state === 'active' && run.progress;
      return el('li', { class: `${s.by} ${state}`.trim(), title: `${s.summary} (by ${s.by})` },
        el('span', { class: 'scope' }, s.scope === 'run' ? 'per chapter' : 'per figure'),
        el('span', { class: 'label' }, s.label),
        p ? el('span', { class: 'progress' }, `${PROGRESS_WORDS[p.stage] ?? p.stage} ${p.done} of ${p.total}`)
          : el('span', { class: 'summary' }, state === 'by-hand' ? 'done by hand in this run' : s.summary));
    }),
  );
}

// One figure's path: selected → spec (redrawn or kept) → layout → checks on each screen.
export function figureFlow(f) {
  const step = (label, state, title = '') => el('li', { class: state, title }, label);
  if (f.selected === false) return el('ol', { class: 'mini-flow' }, step('Select', 'skipped', 'decorative: not redrawn'));
  const steps = [step('Select', f.role ? 'done' : 'by-hand', f.reason ?? 'chosen by hand')];
  if (!f.decision && !f.kind) {
    steps.push(step('Spec', f.decision_why ? 'failed' : 'waiting', f.decision_why ?? 'not written yet'));
    return el('ol', { class: 'mini-flow' }, ...steps);
  }
  steps.push(step(`Model: ${f.decision ?? 'by hand'}`, 'done', f.decision_why ?? ''));
  if (f.route && f.route !== f.decision) steps.push(step(`${f.reviewer_route ? 'Reviewer' : 'Fell back'}: ${f.route}`, 'done', (f.attempts ?? []).map((a) => `${a.route}: ${a.why}`).join('\n')));
  for (const screen of ['web', 'device']) {
    const r = f.results[screen];
    if (!r) { steps.push(step(screen, 'waiting')); continue; }
    const failed = r.checks.filter((c) => !c.ok).map((c) => c.name);
    steps.push(step(`${screen}: ${r.engine.split(',')[0]}`, r.problems.some((p) => p.startsWith('layout')) ? 'failed' : 'done', r.engine));
    steps.push(step(failed.length ? `✗ ${failed.join(', ')}` : '✓ checks', failed.length ? 'failed' : 'done'));
  }
  return el('ol', { class: 'mini-flow' }, ...steps);
}
