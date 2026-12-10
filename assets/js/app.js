// Wires the simulated mission to the globe and the mission control panels.

import { loadData, Timeline, fmtBig, fmtInt, fmtTime, fmtDay, MIN } from './mission.js';
import { SleighGlobe } from './globe.js';
import { avatarSVG } from './elves.js';

const $ = id => document.getElementById(id);
const LIGHT_KMS = 299792;
const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)').matches;

const { mission, land } = await loadData('.');
const timeline = new Timeline(mission, 170);
const globe = new SleighGlobe($('globe'), { mission, land });
const team = mission.teamById;
const stage = $('stage');

// ---------------------------------------------------------------- static content
const m = mission.meta;
$('intro-numbers').innerHTML =
  `<b>${fmtBig(m.total_kids)}</b> kids, <b>${fmtBig(m.total_homes)}</b> rooftops and <b>${Math.round(m.end_t / 3600)} hours</b> of midnight sweeping west around the planet. ` +
  `That's about <b>${fmtInt(m.presents_per_second)}</b> presents every second.`;
$('intro-lede').textContent =
  'Every child on Earth gets a present in one night. What if Santa ran it with a team of AI agents? Eight elves plan the route, read the letters, dodge the storms and keep the reindeer fresh. Santa makes the big calls.';

$('roster').innerHTML = mission.team.map(t => `
  <li class="member" data-id="${t.id}">
    ${avatarSVG(t, 40)}
    <div><div class="member-name">${t.name}</div><div class="member-role" title="${t.role}">${t.role}</div></div>
  </li>`).join('');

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
const speaking = new Map(); // elf id -> real time it last spoke

function startMission() {
  launched = true;
  playing = true;
  stage.classList.remove('intro-on');
  $('intro').classList.add('hidden');
  $('complete').classList.add('hidden');
  globe.mode = 'follow';
  globe.offsetTarget = 0;
  updatePlayButton();
}

$('btn-launch').addEventListener('click', startMission);
$('btn-replay').addEventListener('click', () => { seek(0); startMission(); });
$('btn-play').addEventListener('click', () => {
  if (!launched) return startMission();
  if (real >= timeline.duration) seek(0);
  playing = !playing; updatePlayButton();
});
for (const b of document.querySelectorAll('.speed button')) {
  b.addEventListener('click', () => {
    speed = +b.dataset.speed;
    document.querySelectorAll('.speed button').forEach(x => x.classList.toggle('on', x === b));
  });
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
  rebuildFeed(timeline.simAt(real));
  if (launched && real < timeline.duration) {
    $('complete').classList.add('hidden');
    stage.classList.remove('intro-on');
    globe.mode = 'follow'; globe.offsetTarget = 0;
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
    <div class="msg-text">${e.text}</div></div></li>`;
}

function rebuildFeed(t) {
  const ev = mission.events;
  let n = 0;
  while (n < ev.length && ev[n].t <= t + 1) n++;
  shownEvents = n;
  $('feed').innerHTML = ev.slice(Math.max(0, n - 12), n).reverse().map(e => msgHTML(e, false)).join('');
}

function pushEvents(t) {
  const ev = mission.events;
  const feed = $('feed');
  while (shownEvents < ev.length && ev[shownEvents].t <= t + 1) {
    const e = ev[shownEvents++];
    feed.insertAdjacentHTML('afterbegin', msgHTML(e, true));
    speaking.set(e.from, real);
    while (feed.children.length > 12) feed.lastElementChild.remove();
  }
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
  const sp = playing || launched ? s.speed : 0;
  $('s-speed').textContent = `${fmtInt(sp)} km/s`;
  $('s-light').textContent = sp > 0 ? `${(sp / LIGHT_KMS * 100).toFixed(2)}% of light speed` : 'parked';
  $('m-stamina').style.width = `${s.stamina}%`;
  $('s-stamina').textContent = `${Math.round(s.stamina)}%`;
  $('m-sack').style.width = `${s.sack * 100}%`;
  $('s-sack').textContent = s.sack > 0.97 ? 'full' : `${Math.round(s.sack * 100)}% left`;

  $('scrub').value = Math.round(real / timeline.duration * 1000);
  $('progress-label').textContent = t < 0 ? 'Pre-flight' : s.phase === 'complete' ? 'Christmas morning' : `${(s.kids / mission.totalKids * 100).toFixed(0)}% delivered`;

  for (const el of document.querySelectorAll('.member')) {
    const when = speaking.get(el.dataset.id);
    el.classList.toggle('speaking', when !== undefined && real - when < 3.5 && real >= when);
  }
}

function updateLabels() {
  const tag = $('tag-santa');
  const p = launched ? globe.projectVec(globe.sleighPos) : null;
  if (p) { tag.style.transform = `translate(${p.x}px, ${p.y}px) translate(-50%, -50%)`; tag.style.opacity = 1; }
  else tag.style.opacity = 0;

  const mid = $('tag-midnight');
  const q = launched ? globe.project(globe.sleighLL ? Math.max(-40, Math.min(60, globe.sleighLL.la + 22)) : 40, globe.midnightLon, 104) : null;
  if (q) { mid.style.transform = `translate(${q.x}px, ${q.y}px) translate(-50%, -50%)`; mid.style.opacity = .95; }
  else mid.style.opacity = 0;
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
  const swaps = m.reindeer_swaps, refills = m.reloads;
  $('complete-numbers').innerHTML =
    `<b>${fmtBig(m.total_kids)}</b> presents reached <b>${fmtBig(m.total_homes)}</b> homes in ${m.countries} countries and territories, ` +
    `in <b>${Math.round(m.end_t / 3600)} hours</b>. Along the way: ${refills} sack refills, ${swaps} reindeer swaps, ${m.surprises} doorstep surprises ` +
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

// Expose a tiny hook for automated screenshots.
window.__sleigh = { globe, mission, timeline, seek: r => { if (!launched) startMission(); seek(r); }, pause: () => { playing = false; updatePlayButton(); } };
