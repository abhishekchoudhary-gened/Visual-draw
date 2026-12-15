// Visual-draw UI entry point: two tabs over the JSON API. Plain ES modules, no build step.
import { $, api } from './dom.js';
import { setUpRuns } from './runs.js';
import { showShowcase } from './showcase.js';
import { drawTheme } from './theme.js';
import { setUpViewer } from './viewer.js';

function showTab(id) {
  for (const tab of document.querySelectorAll('[role="tab"]')) {
    const on = tab.id === id;
    tab.setAttribute('aria-selected', String(on));
    document.getElementById(tab.getAttribute('aria-controls')).hidden = !on;
  }
  if (id === 'tab-showcase') showShowcase();
}

for (const tab of document.querySelectorAll('[role="tab"]')) tab.addEventListener('click', () => showTab(tab.id));
setUpViewer();

try {
  const [health, stages, runs, theme] = await Promise.all([
    api('/api/health'), api('/api/stages'), api('/api/runs'), api('/api/theme'),
  ]);
  $('#health').textContent = `API ${health.status}`;
  drawTheme(theme);
  setUpRuns(stages, runs);
} catch (err) {
  $('#health').textContent = `API unreachable: ${err.message}`;
}
