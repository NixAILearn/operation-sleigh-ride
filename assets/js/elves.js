// Little SVG portraits for each member of the team. Original artwork, drawn in code.

const SKIN = {
  santa: '#f2c7a5', head: '#e9b48e', letters: '#f6d3b8', workshop: '#a8735a',
  route: '#d9a27e', loader: '#8d5a44', weather: '#f3c9a5', wellness: '#c98e6b',
  nightwatch: '#b67d5c',
};

// Role badges, drawn inside a 20x20 box centred on (0,0)
const GLYPHS = {
  head: '<path d="M0-6.5 1.9-2 6.6-1.6 3-1.5 4.1 5.6 0 3 -4.1 5.6 -3-1.5 -6.6-1.6 -1.9-2Z" fill="currentColor"/>',
  letters: '<rect x="-6" y="-4.2" width="12" height="8.4" rx="1.2" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M-5.6-3.4 0 1 5.6-3.4" fill="none" stroke="currentColor" stroke-width="1.6"/>',
  workshop: '<rect x="-5.5" y="-2" width="11" height="7.5" rx="1" fill="currentColor"/><rect x="-6.5" y="-4.8" width="13" height="3" rx="1" fill="currentColor"/><rect x="-0.9" y="-4.8" width="1.8" height="10.3" fill="#0b1633"/>',
  route: '<path d="M-5.5 5C-5.5 0 5.5 1 5.5-4" fill="none" stroke="currentColor" stroke-width="1.7" stroke-dasharray="2 1.6"/><circle cx="-5.5" cy="5" r="1.8" fill="currentColor"/><circle cx="5.5" cy="-4.2" r="1.8" fill="currentColor"/>',
  loader: '<path d="M-2.6-5.5h5.2l-1.2 2.3c3.6 1.2 5.2 4.4 4.2 7.2-.5 1.4-2 2-3.6 2h-4c-1.6 0-3.1-.6-3.6-2-1-2.8.6-6 4.2-7.2Z" fill="currentColor"/>',
  weather: '<path d="M-5 3.8h9.6a3 3 0 0 0 .2-6A4.3 4.3 0 0 0-3.6-3.4 3.6 3.6 0 0 0-5 3.8Z" fill="currentColor"/>',
  wellness: '<path d="M0 5.6-5.2.4A3.2 3.2 0 0 1 0-4a3.2 3.2 0 0 1 5.2 4.4Z" fill="currentColor"/>',
  nightwatch: '<path d="M2.2-5.6A6 6 0 1 0 5.4 3 4.8 4.8 0 0 1 2.2-5.6Z" fill="currentColor"/>',
};

export function avatarSVG(member, size = 44) {
  const c = member.color;
  const skin = SKIN[member.id] || '#e9b48e';
  const isSanta = member.id === 'santa';
  const hat = isSanta ? '#e2484f' : c;
  const glyph = GLYPHS[member.id];
  const uid = `${member.id}-${Math.random().toString(36).slice(2, 7)}`;
  return `
<svg class="avatar" width="${size}" height="${size}" viewBox="0 0 64 64" role="img" aria-label="${member.name}">
  <defs><clipPath id="clip-${uid}"><circle cx="32" cy="32" r="29"/></clipPath></defs>
  <circle cx="32" cy="32" r="30" fill="#13244a" stroke="${c}" stroke-width="2.5"/>
  <g clip-path="url(#clip-${uid})">
    <circle cx="32" cy="32" r="29" fill="${c}" opacity=".16"/>
    <path d="M14 64c1-11 8-16 18-16s17 5 18 16Z" fill="${hat}" opacity=".85"/>
  </g>
  ${isSanta ? '' : `<path d="M20 38 9 30l12.5 13Z" fill="${skin}"/><path d="M44 38 55 30 42.5 43Z" fill="${skin}"/>`}
  <circle cx="32" cy="39" r="12.5" fill="${skin}"/>
  ${isSanta ? `<path d="M19 40c0 11 6 17 13 17s13-6 13-17c-3 3-6 3-8 1-3 2-7 2-10 0-2 2-5 2-8-1Z" fill="#f2f5fb"/><path d="M26 46c2-2 4-2 6-1 2-1 4-1 6 1" fill="none" stroke="#dfe6f2" stroke-width="2"/>` : ''}
  <circle cx="27.4" cy="38.5" r="1.7" fill="#1b2340"/><circle cx="36.6" cy="38.5" r="1.7" fill="#1b2340"/>
  ${isSanta ? '' : `<circle cx="24" cy="43" r="2.2" fill="#ff8f9c" opacity=".55"/><circle cx="40" cy="43" r="2.2" fill="#ff8f9c" opacity=".55"/><path d="M28.5 44c2 2.2 5 2.2 7 0" fill="none" stroke="#1b2340" stroke-width="1.6" stroke-linecap="round"/>`}
  <path d="M17 31c2-12 9-19 18-20 6 0 10 1 15-5-1 8-4 12-6 14 3 3 4 7 4 11Z" fill="${hat}"/>
  <rect x="16" y="28" width="32" height="6.5" rx="3.2" fill="#f2f5fb"/>
  <circle cx="50.5" cy="6.5" r="4" fill="#f2f5fb"/>
  ${glyph ? `<g transform="translate(51 51)"><circle r="10" fill="#0b1633" stroke="${c}" stroke-width="2"/><g color="${c}">${glyph}</g></g>` : ''}
</svg>`;
}
