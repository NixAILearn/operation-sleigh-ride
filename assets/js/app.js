// Wires the simulated mission to the globe and the mission control panels.

import { loadData, Timeline, fmtBig, fmtInt, fmtTime, fmtDay, MIN } from './mission.js?v=7';
import { SleighGlobe } from './globe.js?v=7';
import { avatarSVG } from './elves.js?v=7';
import { AgentNetwork } from './network.js?v=7';
import { Inspector } from './inspector.js?v=7';
import { loadCities, searchCities, cityCardHTML, statusText, localArrival } from './cityfinder.js?v=7';
import { toolLine, brainInfo } from './aiview.js?v=7';

const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const LIGHT_KMS = 299792;
const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)').matches;

const { mission, land } = await loadData('.');
const timeline = new Timeline(mission, 170);
const globe = new SleighGlobe($('globe'), { mission, land });
const team = mission.teamById;
const stage = $('stage');
const m = mission.meta;

// ---------------------------------------------------------------- static content
$('intro-numbers').innerHTML =
  `<b>${fmtBig(m.total_kids)}</b> kids, <b>${fmtBig(m.total_homes)}</b> rooftops and <b>${Math.round(m.end_t / 3600)} hours</b> of midnight sweeping west around the planet. ` +
  `That's about <b>${fmtInt(m.presents_per_second)}</b> presents every second.`;
$('intro-lede').textContent =
  'Every child on Earth gets a present in one night. What if Santa ran it with a team of AI agents? Eight elves plan the route, read the letters, dodge the storms and keep the reindeer fresh. Santa makes the big calls.';

// When the night was planned by a real model, say so (and by which one)
const ai = brainInfo(mission);
if (ai) {
  $('radio-sub').textContent = `Written live by ${ai.model}, running locally. Each line shows the tool the agent called.`;
  $('intro-numbers').insertAdjacentHTML('beforeend', ` Every elf decision tonight was made by <b>${esc(ai.model)}</b>, a language model running on a Mac` +
    (ai.santaLive && ai.santaDecisions > 1 ? `, and a real human signed off ${ai.santaDecisions} big calls as Santa.` : '.'));
  const over = ai.overrides === 0 ? 'it never had to overrule the AI'
    : `${ai.overrides} time${ai.overrides === 1 ? '' : 's'} tonight it overruled the AI`;
  const fall = ai.fallbacks === 0 ? 'every answer passed its checks'
    : `${ai.fallbacks} answer${ai.fallbacks === 1 ? '' : 's'} failed a check and ${ai.fallbacks === 1 ? 'was' : 'were'} replaced by the rule`;
  $('real-ai').innerHTML = `<b>Real:</b> the decisions. Every Elf Radio message was written by <b>${esc(ai.model)}</b>, a language model running locally in LM Studio, ` +
    `which chose one of its tools each time: ${ai.calls} decisions in about ${ai.minutes} minutes of thinking. Code still does the maths and enforces the safety rules. ` +
    `Tonight ${over}, and ${fall}. ` +
    (ai.santaLive && ai.santaDecisions ? `Santa was a real person: the AI proposed and a human decided ${ai.santaDecisions} times, ` +
      `going against the AI's recommendation ${ai.santaOverrules === 0 ? 'never' : ai.santaOverrules === 1 ? 'once' : ai.santaOverrules + ' times'}. ` : '') +
    'The weather, the surprises and the numbers are still fun approximations, and the recorded night replays in your browser for free.';
}

for (const el of document.querySelectorAll('.d-node[data-id]')) {
  const t = team[el.dataset.id];
  el.innerHTML = `${avatarSVG(t, 48)}<div><b>${t.name}</b><span>${t.role}</span></div>`;
}
$('d-grid').innerHTML = mission.team.filter(t => t.id !== 'santa' && t.id !== 'head').map(t => `
  <div class="d-node">${avatarSVG(t, 40)}<div><b>${t.name}</b><span>${t.role}</span><span class="d-concept">${t.concept}</span></div></div>`).join('');

// ---------------------------------------------------------------- playback state
let real = 0;               // seconds of playback elapsed
let speed = 1;
let playing = false;
let launched = false;
let shownEvents = 0;
let lastFrame = performance.now();
let city = null;            // the city picked in "find your city"
let cityDelivered = false;
const speaking = new Map(); // elf id -> real time it last spoke

const network = new AgentNetwork($('network'), mission, id => {
  inspector.open(id, launched ? timeline.simAt(real) : mission.start);
  network.setSelected(id);
});
const inspector = new Inspector($('inspector'), mission, () => network.setSelected(null));

function enterMission() {
  launched = true;
  stage.classList.remove('intro-on');
  $('intro').classList.add('hidden');
  $('complete').classList.add('hidden');
  globe.offsetTarget = 0;
}

function startMission() {
  enterMission();
  playing = true;
  globe.mode = 'follow';
  updatePlayButton();
}

$('btn-launch').addEventListener('click', () => {
  if (city && $('btn-launch').dataset.city) { enterMission(); $('city-card').hidden = false; stage.classList.add('city-on'); watchCity(); }
  else startMission();
});
$('btn-whole').addEventListener('click', () => { closeCity(); seek(0); startMission(); });
$('btn-replay').addEventListener('click', () => { seek(0); startMission(); });
$('btn-play').addEventListener('click', () => {
  if (!launched) return startMission();
  if (real >= timeline.duration) seek(0);
  playing = !playing;
  if (playing && globe.mode !== 'follow') globe.mode = 'follow';
  updatePlayButton();
});
for (const b of document.querySelectorAll('.speed button')) {
  b.addEventListener('click', () => setSpeed(+b.dataset.speed));
}
function setSpeed(v) {
  speed = v;
  document.querySelectorAll('.speed button').forEach(x => x.classList.toggle('on', +x.dataset.speed === v));
}
$('scrub').addEventListener('input', e => {
  if (!launched) startMission();
  seek(e.target.value / 1000 * timeline.duration);
});
document.addEventListener('keydown', e => {
  if (e.code === 'Space' && launched && e.target === document.body) { e.preventDefault(); $('btn-play').click(); }
});

function updatePlayButton() {
  const b = $('btn-play');
  b.classList.toggle('paused', !playing);
  b.setAttribute('aria-label', playing ? 'Pause' : 'Play');
}

function seek(r) {
  real = Math.max(0, Math.min(timeline.duration, r));
  const t = timeline.simAt(real);
  rebuildFeed(t);
  if (city) cityDelivered = t >= city.t;
  if (launched && real < timeline.duration) {
    $('complete').classList.add('hidden');
    stage.classList.remove('intro-on');
    if (globe.mode === 'idle') globe.mode = 'follow';
    globe.offsetTarget = 0;
  }
}

// ---------------------------------------------------------------- Elf Radio
function msgHTML(e, fresh) {
  const from = team[e.from] || { name: e.from, color: '#fff', id: e.from };
  const to = e.to === 'all' ? 'everyone' : (team[e.to]?.name || e.to);
  const time = fmtTime(mission.utcAt(e.t));
  return `<li class="msg ${fresh ? 'fresh' : ''} from-${from.id}">
    ${avatarSVG(from, 30)}
    <div><div class="msg-meta"><span><b>${from.name}</b> to ${to}</span><span>${time} UTC</span></div>
    <div class="msg-text">${esc(e.text)}</div>${toolLine(e)}</div></li>`;
}

function rebuildFeed(t) {
  const ev = mission.events;
  let n = 0;
  while (n < ev.length && ev[n].t <= t + 1) n++;
  shownEvents = n;
  $('feed').innerHTML = ev.slice(Math.max(0, n - 12), n).reverse().map(e => msgHTML(e, false)).join('');
  updateCount();
}

function pushEvents(t) {
  const ev = mission.events;
  const feed = $('feed');
  while (shownEvents < ev.length && ev[shownEvents].t <= t + 1) {
    const e = ev[shownEvents++];
    feed.insertAdjacentHTML('afterbegin', msgHTML(e, true));
    speaking.set(e.from, real);
    if (playing) network.pulse(e);
    while (feed.children.length > 12) feed.lastElementChild.remove();
    updateCount();
  }
}

function updateCount() {
  $('msg-count').textContent = shownEvents
    ? `${shownEvents} message${shownEvents === 1 ? '' : 's'} so far, out of ${mission.events.length} tonight`
    : 'No messages yet';
}

// ---------------------------------------------------------------- find your city
const finder = $('finder'), q = $('city-q'), results = $('city-results');
let cityList = null, hits = [], active = -1;

async function ensureCities() {
  if (!cityList) cityList = await loadCities('.');
  return cityList;
}

function toggleFinder(show = finder.hidden) {
  finder.hidden = !show;
  $('btn-find').setAttribute('aria-expanded', String(show));
  if (show) { ensureCities(); q.focus(); q.select(); }
}
$('btn-find').addEventListener('click', e => { e.stopPropagation(); toggleFinder(); });
document.addEventListener('click', e => {
  if (!finder.hidden && !finder.contains(e.target) && e.target !== $('btn-find')) toggleFinder(false);
});
q.addEventListener('input', async () => {
  const list = await ensureCities();
  hits = searchCities(list, q.value);
  active = hits.length ? 0 : -1;
  renderHits();
});
q.addEventListener('keydown', e => {
  if (e.key === 'ArrowDown') { active = Math.min(hits.length - 1, active + 1); renderHits(); e.preventDefault(); }
  else if (e.key === 'ArrowUp') { active = Math.max(0, active - 1); renderHits(); e.preventDefault(); }
  else if (e.key === 'Enter' && hits[active]) { pickCity(hits[active]); }
  else if (e.key === 'Escape') { toggleFinder(false); $('btn-find').focus(); }
});
function renderHits() {
  q.setAttribute('aria-expanded', String(hits.length > 0));
  if (!q.value.trim()) { results.innerHTML = ''; $('finder-hint').hidden = false; return; }
  $('finder-hint').hidden = hits.length > 0;
  if (!hits.length) { $('finder-hint').textContent = 'No match. Try the nearest bigger city.'; results.innerHTML = ''; return; }
  results.innerHTML = hits.map((c, i) => {
    const a = localArrival(mission, c);
    return `<li role="option" id="hit-${i}" aria-selected="${i === active}" data-i="${i}">
      <b>${esc(c.name)}</b><span>${esc(c.country)}</span><em>${a.time}</em></li>`;
  }).join('');
  q.setAttribute('aria-activedescendant', active >= 0 ? `hit-${active}` : '');
}
results.addEventListener('click', e => {
  const li = e.target.closest('li[data-i]');
  if (li) pickCity(hits[+li.dataset.i]);
});

function pickCity(c, { fly = true, updateUrl = true } = {}) {
  city = c;
  toggleFinder(false);
  if (!launched) enterMission();
  const t = timeline.simAt(real);
  cityDelivered = t >= c.t;
  globe.setMarker(c.lat, c.lon);
  $('tag-city').textContent = c.name;
  if (fly) globe.focusOn(c.lat, c.lon);
  const card = $('city-card');
  card.innerHTML = cityCardHTML(mission, c, launched ? t : null);
  card.hidden = false;
  stage.classList.add('city-on');
  if (updateUrl) history.replaceState(null, '', `?city=${c.slug}`);
}

function closeCity() {
  city = null;
  $('city-card').hidden = true;
  stage.classList.remove('city-on');
  globe.setMarker(null);
  if (globe.mode === 'focus') globe.mode = launched ? 'follow' : 'idle';
  history.replaceState(null, '', location.pathname);
}

function watchCity() {
  if (!city) return;
  const target = Math.max(timeline.realAt(city.t - 50 * MIN), timeline.realAt(0));
  seek(target);
  setSpeed(1);
  playing = true;
  globe.mode = 'follow';
  updatePlayButton();
}

$('city-card').addEventListener('click', async e => {
  if (e.target.closest('[data-close]')) return closeCity();
  if (e.target.closest('[data-watch]')) return watchCity();
  const share = e.target.closest('[data-share]');
  if (share && city) {
    const url = `${location.origin}${location.pathname}?city=${city.slug}`;
    try { await navigator.clipboard.writeText(url); share.textContent = 'Link copied'; }
    catch { window.prompt('Copy this link', url); }
    setTimeout(() => { share.textContent = 'Copy link'; }, 2200);
  }
});

// Opened with ?city=… : greet with that city
async function initFromUrl() {
  const slug = new URLSearchParams(location.search).get('city');
  if (!slug) return;
  const list = await ensureCities();
  const c = list.find(x => x.slug === slug.toLowerCase());
  if (!c) return;
  const a = localArrival(mission, c);
  city = c;
  globe.setMarker(c.lat, c.lon);
  $('tag-city').textContent = c.name;
  globe.focusOn(c.lat, c.lon);
  $('intro-kicker').textContent = 'A multi-agent AI simulation of Christmas Eve';
  $('intro-lede').innerHTML = `Santa reaches <b>${esc(c.name)}</b>, ${esc(c.country)} at <b>${a.time}</b> local time on ${a.day}. ` +
    'A team of eight AI elf agents plans every minute of the trip.';
  $('btn-launch').textContent = `Watch Santa reach ${c.name}`;
  $('btn-launch').dataset.city = c.slug;
  $('btn-whole').hidden = false;
  $('city-card').innerHTML = cityCardHTML(mission, c, null);
}

// ---------------------------------------------------------------- HUD
function updateHUD(t) {
  const s = mission.stateAt(t);
  const d = mission.utcAt(t);
  $('clock-time').textContent = `${fmtDay(d)}, ${fmtTime(d)} UTC`;
  let status;
  if (t < -14 * MIN) status = 'Pre-flight checks at the North Pole';
  else if (s.phase === 'takeoff') status = 'Take-off from the North Pole';
  else if (s.phase === 'complete') status = 'Back home at the North Pole';
  else if (s.phase === 'homeward') status = 'Heading home to the North Pole';
  else status = `Delivering in ${s.stop.n}, ${s.stop.c}. Local time ${fmtTime(d, s.stop.o)}`;
  $('clock-status').textContent = status;

  $('s-kids').textContent = fmtInt(s.kids);
  $('s-kids-pct').textContent = `${(s.kids / mission.totalKids * 100).toFixed(1)}% of the world's kids`;
  $('s-homes').textContent = fmtBig(s.homes);
  $('s-cookies').textContent = fmtBig(s.cookies);
  const sp = s.speed;
  $('s-speed').textContent = `${fmtInt(sp)} km/s`;
  $('s-light').textContent = sp > 0 ? `${(sp / LIGHT_KMS * 100).toFixed(2)}% of light speed` : 'parked';
  $('m-stamina').style.width = `${s.stamina}%`;
  $('s-stamina').textContent = `${Math.round(s.stamina)}%`;
  $('m-sack').style.width = `${s.sack * 100}%`;
  $('s-sack').textContent = s.sack > 0.97 ? 'full' : `${Math.round(s.sack * 100)}% left`;

  $('scrub').value = Math.round(real / timeline.duration * 1000);
  $('progress-label').textContent = t < 0 ? 'Pre-flight' : s.phase === 'complete' ? 'Christmas morning' : `${(s.kids / mission.totalKids * 100).toFixed(0)}% delivered`;

  const now = new Set();
  for (const [id, when] of speaking) if (real - when < 2.5 && real >= when) now.add(id);
  network.setSpeaking(now);
  inspector.update(t);

  if (city && !$('city-card').hidden) {
    const el = $('cc-status');
    if (el) {
      el.textContent = statusText(mission, city, t);
      const done = t >= city.t;
      if (done && !cityDelivered) $('city-card').classList.add('celebrate');
      if (!done) $('city-card').classList.remove('celebrate');
      cityDelivered = done;
      el.classList.toggle('done', done);
    }
  }
}

function place(el, p, show = true) {
  if (p && show) { el.style.transform = `translate(${p.x}px, ${p.y}px) translate(-50%, -50%)`; el.style.opacity = 1; }
  else el.style.opacity = 0;
}

function updateLabels() {
  place($('tag-santa'), launched ? globe.projectVec(globe.sleighPos) : null);
  place($('tag-midnight'), launched ? globe.project(globe.sleighLL ? Math.max(-40, Math.min(60, globe.sleighLL.la + 22)) : 40, globe.midnightLon, 104) : null);
  place($('tag-city'), city && globe.markerLL ? globe.project(globe.markerLL.la, globe.markerLL.lo, 101.5) : null);
}

// ---------------------------------------------------------------- loop
function loop(now) {
  const dt = Math.min(0.1, (now - lastFrame) / 1000);
  lastFrame = now;
  if (playing) {
    real += dt * speed;
    if (real >= timeline.duration) {
      real = timeline.duration; playing = false; updatePlayButton();
      showComplete();
    }
  }
  const t = launched ? timeline.simAt(real) : mission.start;
  globe.setTime(t);
  globe.frame(reduceMotion && !launched ? 0 : dt);
  if (launched) { pushEvents(t); updateHUD(t); }
  updateLabels();
  requestAnimationFrame(loop);
}

function showComplete() {
  $('complete-numbers').innerHTML =
    `<b>${fmtBig(m.total_kids)}</b> presents reached <b>${fmtBig(m.total_homes)}</b> homes in ${m.countries} countries and territories, ` +
    `in <b>${Math.round(m.end_t / 3600)} hours</b>. Along the way: ${m.reloads} sack refills, ${m.reindeer_swaps} reindeer swaps, ${m.surprises} doorstep surprises ` +
    `and roughly ${fmtBig(m.total_homes * m.cookie_share)} cookie bites.`;
  $('complete').classList.remove('hidden');
  stage.classList.add('intro-on');
  globe.mode = 'idle';
  globe.offsetTarget = wide() ? 0.2 : 0;
}

function wide() { return innerWidth > 860; }
window.addEventListener('resize', () => globe.resize());
stage.classList.add('intro-on');
globe.offsetTarget = globe.offset = wide() ? 0.2 : 0;
updatePlayButton();
requestAnimationFrame(loop);
initFromUrl();

// A tiny hook for automated screenshots and tests.
window.__sleigh = {
  globe, mission, timeline, network, inspector,
  seek: r => { if (!launched) startMission(); seek(r); },
  pause: () => { playing = false; updatePlayButton(); },
  pickCity: async slug => { const l = await ensureCities(); pickCity(l.find(c => c.slug === slug)); },
};
