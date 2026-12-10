// Loads the simulated mission and answers "what is happening at time t?".
// Simulation time t is in seconds, with 0 = launch.

export const MIN = 60;
// Bump this whenever the data files change, so browsers don't reuse old copies.
export const DATA_VERSION = '8';

export async function loadData(base = '.') {
  const [mission, land] = await Promise.all([
    fetch(`${base}/data/mission.json?v=${DATA_VERSION}`).then(r => r.json()),
    fetch(`${base}/data/land-dots.json?v=${DATA_VERSION}`).then(r => r.json()),
  ]);
  return { mission: new Mission(mission), land };
}

export class Mission {
  constructor(raw) {
    this.raw = raw;
    this.meta = raw.meta;
    this.team = raw.team;
    this.teamById = Object.fromEntries(raw.team.map(m => [m.id, m]));
    this.stops = raw.stops;
    this.events = raw.events;
    this.launch = new Date(raw.meta.launch_utc).getTime();
    this.start = raw.meta.preflight_t;
    this.end = raw.meta.end_t;

    // Cumulative totals so counters can be read at any moment
    this.cumKids = [];
    this.cumHomes = [];
    let k = 0, h = 0;
    for (const s of this.stops) {
      this.cumKids.push(k); this.cumHomes.push(h);
      k += s.k; h += s.h;
    }
    this.totalKids = k;
    this.totalHomes = h;

    // Flight path: North Pole, every hub, and home again
    const first = this.stops[0], last = this.stops[this.stops.length - 1];
    this.path = [
      { la: 90, lo: first.lo, t: -14 * MIN },
      ...this.stops.map(s => ({ la: s.la, lo: s.lo, t: s.t })),
      { la: 90, lo: last.lo, t: this.end - 2 * MIN },
    ];
    // Delivery of each hub runs from its arrival to the next arrival
    this.workEnd = this.stops.map((s, i) =>
      i + 1 < this.stops.length ? Math.min(this.stops[i + 1].t, s.t + 40 * MIN) : s.t + 20 * MIN);
  }

  stopIndexAt(t) {
    // last stop with arrival <= t (binary search), -1 if none yet
    let lo = 0, hi = this.stops.length - 1, ans = -1;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (this.stops[mid].t <= t) { ans = mid; lo = mid + 1; } else hi = mid - 1;
    }
    return ans;
  }

  stateAt(t) {
    const i = this.stopIndexAt(t);
    if (i < 0) {
      return { i, stop: null, kids: 0, homes: 0, cookies: 0, speed: 0, stamina: 100, sack: 1, phase: t < -14 * MIN ? 'preflight' : 'takeoff' };
    }
    const s = this.stops[i];
    const span = Math.max(this.workEnd[i] - s.t, 1);
    const f = Math.min(1, (t - s.t) / span);
    const kids = this.cumKids[i] + s.k * f;
    const homes = this.cumHomes[i] + s.h * f;
    const next = this.stops[i + 1];
    const done = t >= this.workEnd[this.stops.length - 1];
    return {
      i, stop: s, kids, homes,
      cookies: homes * this.meta.cookie_share,
      speed: done ? 0 : (f < 1 ? s.sp : (next ? next.sp : 0)),
      stamina: s.st, sack: s.sk,
      phase: t >= this.end ? 'complete' : done ? 'homeward' : 'delivering',
    };
  }

  utcAt(t) { return new Date(this.launch + t * 1000); }
}

// Playback clock: maps real seconds of playback to simulation time.
// Busy stretches (lots of kids, lots of radio chatter) play slower,
// quiet ocean crossings play faster.
export class Timeline {
  constructor(mission, seconds = 170) {
    const bin = 2 * MIN;
    const t0 = mission.start, t1 = mission.end;
    const n = Math.ceil((t1 - t0) / bin);
    const kids = new Float64Array(n), chat = new Float64Array(n);
    mission.stops.forEach(s => { kids[Math.floor((s.t - t0) / bin)] += s.k; });
    mission.events.forEach(e => {
      const b = Math.min(n - 1, Math.max(0, Math.floor((e.t - t0) / bin)));
      chat[b] += 1;
    });
    // smooth kids over a few bins
    const sm = new Float64Array(n);
    for (let i = 0; i < n; i++) for (let j = -3; j <= 3; j++) {
      const k = i + j; if (k >= 0 && k < n) sm[i] += kids[k] / 7;
    }
    const maxK = Math.max(...sm);
    const w = new Float64Array(n);
    for (let i = 0; i < n; i++) {
      const t = t0 + i * bin;
      w[i] = t < 0 ? 1.7 : 0.55 + 2.2 * Math.sqrt(sm[i] / maxK);
      w[i] += 1.3 * chat[i];
    }
    const total = w.reduce((a, b) => a + b, 0);
    this.cum = new Float64Array(n + 1);
    for (let i = 0; i < n; i++) this.cum[i + 1] = this.cum[i] + w[i] / total * seconds;
    this.bin = bin; this.t0 = t0; this.t1 = t1; this.n = n;
    this.duration = seconds;
  }

  simAt(real) {
    real = Math.max(0, Math.min(this.duration, real));
    let lo = 0, hi = this.n;
    while (hi - lo > 1) { const m = (lo + hi) >> 1; if (this.cum[m] <= real) lo = m; else hi = m; }
    const span = this.cum[lo + 1] - this.cum[lo] || 1;
    return Math.min(this.t1, this.t0 + (lo + (real - this.cum[lo]) / span) * this.bin);
  }

  realAt(t) {
    const x = (Math.max(this.t0, Math.min(this.t1, t)) - this.t0) / this.bin;
    const i = Math.min(this.n - 1, Math.floor(x));
    return this.cum[i] + (this.cum[i + 1] - this.cum[i]) * (x - i);
  }
}

// ---- formatting helpers -------------------------------------------------
export function fmtBig(n) {
  if (n >= 1e9) return (n / 1e9).toFixed(2) + ' billion';
  if (n >= 1e6) return (n / 1e6).toFixed(n >= 1e8 ? 0 : 1) + ' million';
  return Math.round(n).toLocaleString('en-US');
}
export function fmtInt(n) { return Math.round(n).toLocaleString('en-US'); }
export function fmtTime(d, offsetMin = 0) {
  const x = new Date(d.getTime() + offsetMin * 60000);
  return `${String(x.getUTCHours()).padStart(2, '0')}:${String(x.getUTCMinutes()).padStart(2, '0')}`;
}
export function fmtDay(d) {
  return d.toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC' });
}
