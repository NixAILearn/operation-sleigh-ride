// The live agent network: every elf sits around Elf Radio (the message bus).
// Each message travels from its sender into the bus and out to whoever it is for.

import { avatarSVG } from './elves.js?v=5';

const SIZE = 300, C = SIZE / 2, RING = 112, BUS = 38, NODE = 46;
const NS = 'http://www.w3.org/2000/svg';

export class AgentNetwork {
  constructor(container, mission, onSelect) {
    this.mission = mission;
    this.onSelect = onSelect;
    this.pos = {};
    this.pulses = [];
    this.reduceMotion = matchMedia('(prefers-reduced-motion: reduce)').matches;

    const team = mission.team;
    const n = team.length;
    team.forEach((m, i) => {
      const a = -Math.PI / 2 + (i / n) * Math.PI * 2;
      this.pos[m.id] = { x: C + RING * Math.cos(a), y: C + RING * Math.sin(a), a };
    });

    const spokes = team.map(m => {
      const p = this.pos[m.id];
      const ex = C + BUS * Math.cos(p.a), ey = C + BUS * Math.sin(p.a);
      return `<line class="spoke" data-id="${m.id}" x1="${p.x}" y1="${p.y}" x2="${ex}" y2="${ey}"/>`;
    }).join('');

    const nodes = team.map(m => {
      const p = this.pos[m.id];
      const below = p.y >= C - 4;
      const ly = below ? p.y + NODE / 2 + 13 : p.y - NODE / 2 - 6;
      return `<g class="node" data-id="${m.id}" tabindex="0" role="button" aria-label="Show how the ${m.name} works">
        <circle class="halo" cx="${p.x}" cy="${p.y}" r="${NODE / 2 + 5}" style="--c:${m.color}"/>
        <g transform="translate(${p.x - NODE / 2} ${p.y - NODE / 2})">${avatarSVG(m, NODE)}</g>
        <text x="${p.x}" y="${ly}" text-anchor="middle">${m.short}</text>
      </g>`;
    }).join('');

    container.innerHTML = `
      <svg class="net" viewBox="0 0 ${SIZE} ${SIZE}" role="group" aria-label="The agent network">
        <defs><filter id="net-glow" x="-1" y="-1" width="3" height="3"><feGaussianBlur stdDeviation="2.2"/></filter></defs>
        <g class="spokes">${spokes}</g>
        <circle class="bus" cx="${C}" cy="${C}" r="${BUS}"/>
        <text class="bus-label" x="${C}" y="${C - 2}" text-anchor="middle">Elf</text>
        <text class="bus-label" x="${C}" y="${C + 13}" text-anchor="middle">Radio</text>
        <g class="pulses"></g>
        <g class="nodes">${nodes}</g>
      </svg>`;
    this.svg = container.querySelector('svg');
    this.pulseLayer = this.svg.querySelector('.pulses');
    this.bus = this.svg.querySelector('.bus');

    for (const g of this.svg.querySelectorAll('.node')) {
      const open = () => this.onSelect(g.dataset.id);
      g.addEventListener('click', open);
      g.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(); } });
    }
    requestAnimationFrame(t => this.tick(t));
  }

  // Animate one Elf Radio message
  pulse(event) {
    const from = this.pos[event.from];
    if (!from || this.reduceMotion) return;
    const color = this.mission.teamById[event.from]?.color || '#fff';
    const targets = event.to === 'all'
      ? this.mission.team.map(m => m.id).filter(id => id !== event.from)
      : [event.to].filter(id => this.pos[id]);
    if (this.pulses.length > 60) this.pulses.splice(0, this.pulses.length - 60);
    const dot = this.makeDot(color, 4.2, from);
    this.pulses.push({ dot, from, to: { x: C, y: C }, start: performance.now(), dur: 420, then: out => {
      this.bus.classList.remove('flash'); void this.bus.getBBox(); this.bus.classList.add('flash');
      for (const id of targets) {
        const d = this.makeDot(color, event.to === 'all' ? 2.6 : 4.2, { x: C, y: C });
        out.push({ dot: d, from: { x: C, y: C }, to: this.pos[id], start: performance.now(), dur: 480, faint: event.to === 'all' });
      }
    } });
  }

  makeDot(color, r, at) {
    const g = document.createElementNS(NS, 'g');
    g.setAttribute('transform', `translate(${at.x} ${at.y})`);
    g.innerHTML = `<circle r="${r * 2.2}" fill="${color}" opacity=".45" filter="url(#net-glow)"/><circle r="${r}" fill="${color}"/>`;
    this.pulseLayer.appendChild(g);
    return g;
  }

  tick(now) {
    const next = [];
    for (const p of this.pulses) {
      const f = Math.min(1, Math.max(0, (now - p.start) / p.dur));
      const e = f < .5 ? 2 * f * f : 1 - Math.pow(-2 * f + 2, 2) / 2;
      const x = p.from.x + (p.to.x - p.from.x) * e, y = p.from.y + (p.to.y - p.from.y) * e;
      p.dot.setAttribute('transform', `translate(${x} ${y})`);
      p.dot.style.opacity = p.faint ? .75 * (1 - f * .6) : 1;
      if (f >= 1) { p.dot.remove(); if (p.then) p.then(next); } else next.push(p);
    }
    this.pulses = next;
    requestAnimationFrame(t => this.tick(t));
  }

  setSpeaking(ids) {
    for (const g of this.svg.querySelectorAll('.node')) g.classList.toggle('speaking', ids.has(g.dataset.id));
    for (const l of this.svg.querySelectorAll('.spoke')) l.classList.toggle('live', ids.has(l.dataset.id));
  }

  setSelected(id) {
    for (const g of this.svg.querySelectorAll('.node')) g.classList.toggle('selected', g.dataset.id === id);
  }
}
