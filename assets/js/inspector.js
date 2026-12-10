// "How this elf works": a panel that opens when you click an agent.

import { avatarSVG } from './elves.js?v=8';
import { fmtTime } from './mission.js?v=8';
import { toolLine } from './aiview.js?v=8';

const REPO = 'https://github.com/NixAILearn/operation-sleigh-ride/blob/main/simulation/sleigh/agents.py';
const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

export class Inspector {
  constructor(el, mission, onClose) {
    this.el = el;
    this.mission = mission;
    this.onClose = onClose;
    this.id = null;
    this.shown = -1;
    el.addEventListener('click', e => { if (e.target.closest('[data-close]')) this.close(); });
    document.addEventListener('keydown', e => { if (e.key === 'Escape' && this.id) this.close(); });
  }

  open(id, t) {
    const m = this.mission.teamById[id];
    if (!m) return;
    this.id = id;
    this.shown = -1;
    const topics = this.mission.raw.topics || {};
    const talksTo = [...new Set(this.mission.events.filter(e => e.from === id && e.to !== 'all').map(e => e.to))]
      .map(x => this.mission.teamById[x]?.name).filter(Boolean);
    const listens = m.listens.length
      ? `<ul class="topics">${m.listens.map(tp => `<li><code>${esc(tp)}</code><span>${esc(topics[tp] || '')}</span></li>`).join('')}</ul>`
      : '<p class="muted">Nothing. Santa only acts when asked.</p>';
    const tools = m.tools.length ? `<ul class="plain">${m.tools.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : '<p class="muted">None. This agent works only with messages.</p>';

    this.el.innerHTML = `
      <div class="insp-head">
        ${avatarSVG(m, 64)}
        <div>
          <h2 id="insp-title">${esc(m.name)}</h2>
          <p class="insp-concept" style="--c:${m.color}">${esc(m.concept)}</p>
        </div>
        <button class="close" data-close aria-label="Close">
          <svg viewBox="0 0 24 24" width="18" height="18"><path d="M6 6l12 12M18 6 6 18" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>
        </button>
      </div>
      <div class="insp-body">
        <p class="insp-role">${esc(m.role)}</p>
        <p class="insp-why">${esc(m.why)}</p>
        <h3>Listens for</h3>
        ${listens}
        <h3>How it decides</h3>
        <ul class="plain">${m.rules.map(r => `<li>${esc(r)}</li>`).join('')}</ul>
        <h3>Tools</h3>
        ${tools}
        ${talksTo.length ? `<h3>Talks directly to</h3><p>${talksTo.map(esc).join(', ')}</p>` : ''}
        <h3 id="insp-count">Tonight so far</h3>
        <ol class="insp-log" id="insp-log"></ol>
        <a class="insp-code" href="${REPO}#L${m.code_line}" target="_blank" rel="noopener">Read the ${esc(m.code)} code on GitHub</a>
      </div>`;
    this.el.classList.add('open');
    this.el.setAttribute('aria-hidden', 'false');
    this.update(t);
    this.el.querySelector('.close').focus({ preventScroll: true });
  }

  update(t) {
    if (!this.id) return;
    const mine = this.mission.events.filter(e => e.from === this.id && e.t <= t + 1);
    if (mine.length === this.shown) return;
    this.shown = mine.length;
    const team = this.mission.teamById;
    this.el.querySelector('#insp-count').textContent = `Tonight so far: ${mine.length} message${mine.length === 1 ? '' : 's'}`;
    this.el.querySelector('#insp-log').innerHTML = mine.length
      ? mine.slice().reverse().map(e => `<li><span>${fmtTime(this.mission.utcAt(e.t))} UTC${e.to !== 'all' ? `, to ${esc(team[e.to]?.name || e.to)}` : ''}</span>` +
          `${e.thought ? `<em class="insp-thought">Thinking: ${esc(e.thought)}</em>` : ''}${esc(e.text)}${toolLine(e, true)}</li>`).join('')
      : '<li class="muted">Nothing yet. Play the mission to hear from this agent.</li>';
  }

  close() {
    this.id = null;
    this.el.classList.remove('open');
    this.el.setAttribute('aria-hidden', 'true');
    this.onClose?.();
  }
}
