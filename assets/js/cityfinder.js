// "When does Santa reach my city?": search, arrival card and shareable links.

import { fmtTime, fmtDay, DATA_VERSION } from './mission.js?v=3';

const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
export const norm = s => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
export const slugOf = c => `${norm(c.name).replace(/ /g, '-')}-${c.cc.toLowerCase()}`;

let cache = null;
export async function loadCities(base = '.') {
  if (!cache) {
    cache = fetch(`${base}/data/cities.json?v=${DATA_VERSION}`).then(r => r.json()).then(raw => {
      const list = raw.cities.map(([name, cc, lat, lon, t, offset, hub, population]) => ({
        name, cc, lat, lon, t, offset, hub, population,
        country: raw.countries[cc] || cc, key: norm(name),
      }));
      for (const c of list) { c.slug = slugOf(c); c.search = `${c.key} ${norm(c.country)}`; }
      return list;
    });
  }
  return cache;
}

export function searchCities(list, q, limit = 8) {
  const n = norm(q);
  if (!n) return [];
  const scored = [];
  for (const c of list) {
    let s;
    if (c.key === n) s = 0;
    else if (c.key.startsWith(n)) s = 1;
    else if (c.key.includes(' ' + n)) s = 2;
    else if (c.search.includes(n)) s = 3;
    else continue;
    scored.push([s, -c.population, c]);
  }
  scored.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  return scored.slice(0, limit).map(x => x[2]);
}

export function localArrival(mission, c) {
  const d = mission.utcAt(c.t);
  return { utc: d, time: fmtTime(d, c.offset), day: fmtDay(new Date(d.getTime() + c.offset * 60000)) };
}

// Pick the Elf Radio message that best tells the story of this city's moment
export function radioMoment(mission, c) {
  const hub = mission.stops[c.hub];
  const near = mission.events.filter(e => Math.abs(e.t - c.t) < 75 * 60 && e.t >= 0);
  const named = near.find(e => e.text.includes(c.name) || e.text.includes(hub.n));
  if (named) return named;
  near.sort((a, b) => Math.abs(a.t - c.t) - Math.abs(b.t - c.t));
  return near[0] || null;
}

export function cityCardHTML(mission, c, now) {
  const hub = mission.stops[c.hub];
  const a = localArrival(mission, c);
  const isHub = hub.n === c.name && hub.cc === c.cc;
  const minsAfter = Math.max(0, Math.round((a.utc.getUTCHours() * 60 + a.utc.getUTCMinutes() + c.offset + 1440) % 1440));
  const how = isHub
    ? `${esc(c.name)} is one of the ${mission.stops.length} delivery hubs. The sleigh lands here ${minsAfter} minute${minsAfter === 1 ? '' : 's'} after local midnight.`
    : `Served from the ${esc(hub.n)} hub, ${minsAfter} minute${minsAfter === 1 ? '' : 's'} after local midnight.`;
  const ev = radioMoment(mission, c);
  const who = ev ? mission.teamById[ev.from] : null;
  return `
    <button class="close" data-close aria-label="Close">
      <svg viewBox="0 0 24 24" width="16" height="16"><path d="M6 6l12 12M18 6 6 18" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>
    </button>
    <p class="cc-line">Santa reaches <b>${esc(c.name)}</b>, ${esc(c.country)}</p>
    <p class="cc-time"><span>${a.time}</span> local time, ${a.day}</p>
    <p class="cc-how">${how}</p>
    <p class="cc-status" id="cc-status">${statusText(mission, c, now)}</p>
    ${ev ? `<div class="cc-radio"><span>On Elf Radio around then, ${esc(who?.name || ev.from)}:</span>${esc(ev.text)}</div>` : ''}
    <div class="cc-actions">
      <button class="btn-small primary" data-watch>Watch Santa arrive</button>
      <button class="btn-small" data-share>Copy link</button>
    </div>`;
}

export function statusText(mission, c, now) {
  if (now === null || now < mission.start + 1) return 'Press "Watch Santa arrive" to fly there.';
  const d = c.t - now;
  if (d <= 0) return 'Presents delivered.';
  const h = Math.floor(d / 3600), m = Math.round((d % 3600) / 60);
  return `Santa is ${h ? `${h} h ` : ''}${m} min away.`;
}
