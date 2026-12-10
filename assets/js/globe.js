// The 3D globe: land dots, day/night, the midnight line, delivered cities,
// Santa's sparkle trail and the sleigh itself. Built directly on three.js.

import {
  WebGLRenderer, Scene, PerspectiveCamera, SphereGeometry, BufferGeometry,
  BufferAttribute, Float32BufferAttribute, ShaderMaterial, Points, Mesh,
  Vector3, Color, AdditiveBlending, BackSide, Sprite, SpriteMaterial,
  CanvasTexture, Group, OrbitControls,
} from '../vendor/three.js';

const R = 100;
const DEG = Math.PI / 180;

export function llToVec(lat, lon, r = R, out = new Vector3()) {
  const p = lat * DEG, l = lon * DEG;
  return out.set(r * Math.cos(p) * Math.sin(l), r * Math.sin(p), r * Math.cos(p) * Math.cos(l));
}

const SUN_DECLINATION = -23.4; // late December

export class SleighGlobe {
  constructor(container, { mission, land, interactive = true, distance = 380, capture = false }) {
    this.mission = mission;
    this.container = container;
    this.baseDistance = distance;
    this.fixedZoom = null;
    this.followRate = 1.6;
    this.mode = 'idle';           // 'idle' spins slowly, 'follow' chases the sleigh
    this.now = mission.start;
    this.lastUser = -1e9;
    this.clock = 0;

    const renderer = new WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: capture });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    container.appendChild(renderer.domElement);
    this.renderer = renderer;

    this.scene = new Scene();
    this.camera = new PerspectiveCamera(34, 1, 1, 5000);
    this.camera.position.copy(llToVec(16, 60, distance));
    this.offset = 0;          // horizontal shift of the globe (fraction of width)
    this.offsetTarget = 0;
    this.offsetY = 0;         // vertical shift (fraction of height), used by the teaser
    this.camera.lookAt(0, 0, 0);

    this.uniforms = {
      uSun: { value: new Vector3(1, 0, 0) },
      uNow: { value: mission.start },
      uPx: { value: 1 },
      uMidLon: { value: 0 },
    };

    this.root = new Group();
    this.scene.add(this.root);
    this.buildStars();
    this.buildGlobe();
    this.buildLand(land);
    this.buildCities();
    this.buildTrail();
    this.buildSleigh();

    if (interactive) {
      const c = new OrbitControls(this.camera, renderer.domElement);
      c.enableDamping = true;
      c.dampingFactor = 0.08;
      c.enablePan = false;
      c.minDistance = 180;
      c.maxDistance = 700;
      c.rotateSpeed = 0.5;
      c.addEventListener('start', () => { this.userActive = true; });
      c.addEventListener('end', () => { this.userActive = false; this.lastUser = this.clock; });
      this.controls = c;
    }
    this.resize();
  }

  // ---------------------------------------------------------------- build
  buildStars() {
    const n = 2600, pos = new Float32Array(n * 3), size = new Float32Array(n);
    const v = new Vector3();
    for (let i = 0; i < n; i++) {
      v.set(Math.random() * 2 - 1, Math.random() * 2 - 1, Math.random() * 2 - 1).normalize().multiplyScalar(1600 + Math.random() * 600);
      pos.set([v.x, v.y, v.z], i * 3);
      size[i] = Math.random() ** 3 * 2.6 + 0.6;
    }
    const g = new BufferGeometry();
    g.setAttribute('position', new BufferAttribute(pos, 3));
    g.setAttribute('aSize', new BufferAttribute(size, 1));
    const m = new ShaderMaterial({
      uniforms: { uPx: this.uniforms.uPx },
      transparent: true, depthWrite: false,
      vertexShader: `attribute float aSize; uniform float uPx;
        void main(){ vec4 mv = modelViewMatrix*vec4(position,1.); gl_Position = projectionMatrix*mv; gl_PointSize = aSize*uPx; }`,
      fragmentShader: `void main(){ float r = length(gl_PointCoord-.5)*2.; float a = smoothstep(1.,0.,r);
        gl_FragColor = vec4(vec3(.85,.9,1.), a*.75); }`,
    });
    this.scene.add(new Points(g, m));
  }

  buildGlobe() {
    const g = new SphereGeometry(R, 96, 64);
    const m = new ShaderMaterial({
      uniforms: this.uniforms,
      vertexShader: `varying vec3 vN; varying vec3 vP; varying vec3 vView;
        void main(){ vN = normalize(position); vP = position;
          vec4 wp = modelMatrix*vec4(position,1.); vView = normalize(cameraPosition - wp.xyz);
          gl_Position = projectionMatrix*viewMatrix*wp; }`,
      fragmentShader: `uniform vec3 uSun; uniform float uMidLon; varying vec3 vN; varying vec3 vP; varying vec3 vView;
        void main(){
          float d = dot(vN, uSun);
          float day = smoothstep(-.10, .22, d);
          vec3 night = vec3(.036,.066,.150);
          vec3 dayc  = vec3(.085,.165,.330);
          vec3 col = mix(night, dayc, day);
          // midnight meridian: a soft aurora band
          float lon = atan(vP.x, vP.z);
          float dl = abs(mod(lon - uMidLon + 3.14159265, 6.2831853) - 3.14159265);
          float band = exp(-dl*dl/(2.*.018*.018)) * smoothstep(1.,.2,abs(vN.y));
          col += vec3(.37,.89,.75) * band * .38;
          float rim = pow(1. - max(dot(vN, vView), 0.), 2.6);
          col += vec3(.25,.42,.85) * rim * .55;
          gl_FragColor = vec4(col, 1.);
        }`,
    });
    this.root.add(new Mesh(g, m));

    // atmosphere glow
    const ag = new SphereGeometry(R * 1.16, 64, 48);
    const am = new ShaderMaterial({
      side: BackSide, transparent: true, blending: AdditiveBlending, depthWrite: false,
      vertexShader: `varying vec3 vN; varying vec3 vV;
        void main(){ vN = normalize(normalMatrix*normal); vec4 mv = modelViewMatrix*vec4(position,1.); vV = normalize(-mv.xyz); gl_Position = projectionMatrix*mv; }`,
      fragmentShader: `varying vec3 vN; varying vec3 vV;
        void main(){ float i = pow(max(0., .72 - dot(vN, vec3(0.,0.,1.))), 3.);
          gl_FragColor = vec4(vec3(.32,.52,1.), 1.) * i * .9; }`,
    });
    this.root.add(new Mesh(ag, am));
  }

  buildLand(land) {
    const n = land.length / 2, pos = new Float32Array(n * 3), v = new Vector3();
    for (let i = 0; i < n; i++) {
      llToVec(land[i * 2] / 10, land[i * 2 + 1] / 10, R * 1.002, v);
      pos.set([v.x, v.y, v.z], i * 3);
    }
    const g = new BufferGeometry();
    g.setAttribute('position', new BufferAttribute(pos, 3));
    const m = new ShaderMaterial({
      uniforms: this.uniforms, transparent: true, depthWrite: false,
      vertexShader: `uniform float uPx; uniform vec3 uSun; varying float vDay;
        void main(){ vec4 mv = modelViewMatrix*vec4(position,1.); gl_Position = projectionMatrix*mv;
          vDay = smoothstep(-.12,.25, dot(normalize(position), uSun));
          gl_PointSize = 1.9*uPx*(300./-mv.z); }`,
      fragmentShader: `varying float vDay;
        void main(){ float r = length(gl_PointCoord-.5)*2.; if(r>1.) discard;
          vec3 c = mix(vec3(.33,.44,.64), vec3(.64,.76,.94), vDay);
          gl_FragColor = vec4(c, smoothstep(1.,.5,r)*mix(.75,.95,vDay)); }`,
    });
    this.root.add(new Points(g, m));
  }

  buildCities() {
    const s = this.mission.stops, n = s.length;
    const pos = new Float32Array(n * 3), t = new Float32Array(n), k = new Float32Array(n);
    const maxK = Math.log10(Math.max(...s.map(x => x.k)));
    const v = new Vector3();
    s.forEach((c, i) => {
      llToVec(c.la, c.lo, R * 1.006, v); pos.set([v.x, v.y, v.z], i * 3);
      t[i] = c.t; k[i] = Math.max(0, (Math.log10(Math.max(c.k, 1)) - 4) / (maxK - 4));
    });
    const g = new BufferGeometry();
    g.setAttribute('position', new BufferAttribute(pos, 3));
    g.setAttribute('aT', new BufferAttribute(t, 1));
    g.setAttribute('aK', new BufferAttribute(k, 1));
    const m = new ShaderMaterial({
      uniforms: this.uniforms, transparent: true, depthWrite: false, blending: AdditiveBlending,
      vertexShader: `uniform float uPx; uniform float uNow; attribute float aT; attribute float aK;
        varying float vAge; varying float vK;
        void main(){ vec4 mv = modelViewMatrix*vec4(position,1.); gl_Position = projectionMatrix*mv;
          vAge = uNow - aT; vK = aK;
          float base = 2.2 + 5.5*aK;
          float pulse = (vAge > 0. && vAge < 2400.) ? 4. : 1.;
          gl_PointSize = base*pulse*uPx*(300./-mv.z); }`,
      fragmentShader: `varying float vAge; varying float vK;
        void main(){ float r = length(gl_PointCoord-.5)*2.; if(r>1.) discard;
          if (vAge < 0.) { gl_FragColor = vec4(vec3(.95,.86,.70), smoothstep(1.,.2,r)*.28); return; }
          bool pulsing = vAge < 2400.;
          float rr = pulsing ? r*4. : r;
          float core = smoothstep(1.,.0,rr);
          vec3 gold = vec3(1.,.78,.41);
          vec3 col = gold*core*1.3 + vec3(1.,.95,.85)*smoothstep(.35,0.,rr)*.8;
          float a = core;
          if (pulsing) { float p = vAge/2400.; float ring = smoothstep(.07,0.,abs(r-(.25+.75*p)))*(1.-p);
            col += gold*ring; a = max(a, ring); }
          gl_FragColor = vec4(col, a); }`,
    });
    this.root.add(new Points(g, m));
  }

  pathPoint(a, b, f, out) {
    // great-circle slerp between path nodes a and b, lifted into an arc
    const va = llToVec(a.la, a.lo, 1, new Vector3());
    const vb = llToVec(b.la, b.lo, 1, new Vector3());
    const ang = Math.acos(Math.min(1, Math.max(-1, va.dot(vb))));
    let v;
    if (ang < 1e-5) v = va;
    else {
      const s = Math.sin(ang);
      v = va.multiplyScalar(Math.sin((1 - f) * ang) / s).add(vb.multiplyScalar(Math.sin(f * ang) / s));
    }
    const lift = Math.min(22, ang * 26) * Math.sin(Math.PI * f);
    return out.copy(v).normalize().multiplyScalar(R * 1.022 + lift);
  }

  buildTrail() {
    const P = this.mission.path, pos = [], ts = [];
    const v = new Vector3();
    for (let i = 0; i + 1 < P.length; i++) {
      const a = P[i], b = P[i + 1];
      const va = llToVec(a.la, a.lo, 1), vb = llToVec(b.la, b.lo, 1);
      const ang = Math.acos(Math.min(1, Math.max(-1, va.dot(vb)))) / DEG;
      const steps = Math.max(2, Math.ceil(ang / 0.3));
      for (let j = 0; j < steps; j++) {
        const f = j / steps;
        this.pathPoint(a, b, f, v);
        pos.push(v.x, v.y, v.z); ts.push(a.t + (b.t - a.t) * f);
      }
    }
    const g = new BufferGeometry();
    g.setAttribute('position', new Float32BufferAttribute(pos, 3));
    g.setAttribute('aT', new Float32BufferAttribute(ts, 1));
    const m = new ShaderMaterial({
      uniforms: this.uniforms, transparent: true, depthWrite: false, blending: AdditiveBlending,
      vertexShader: `uniform float uPx; uniform float uNow; attribute float aT; varying float vAge;
        void main(){ vec4 mv = modelViewMatrix*vec4(position,1.); gl_Position = projectionMatrix*mv;
          vAge = uNow - aT;
          float s = vAge < 0. ? 0. : (1.1 + 2.6*exp(-vAge/2400.));
          gl_PointSize = s*uPx*(300./-mv.z); }`,
      fragmentShader: `varying float vAge;
        void main(){ if (vAge < 0.) discard; float r = length(gl_PointCoord-.5)*2.; if(r>1.) discard;
          float fresh = exp(-vAge/3600.);
          vec3 c = mix(vec3(1.,.70,.36), vec3(1.,.93,.78), fresh);
          gl_FragColor = vec4(c, smoothstep(1.,0.,r)*(.16 + .84*fresh)); }`,
    });
    this.trail = new Points(g, m);
    this.root.add(this.trail);
  }

  buildSleigh() {
    const glow = document.createElement('canvas'); glow.width = glow.height = 128;
    const g = glow.getContext('2d');
    const grd = g.createRadialGradient(64, 64, 0, 64, 64, 64);
    grd.addColorStop(0, 'rgba(255,250,235,1)');
    grd.addColorStop(0.12, 'rgba(255,214,140,.95)');
    grd.addColorStop(0.35, 'rgba(226,72,79,.35)');
    grd.addColorStop(1, 'rgba(226,72,79,0)');
    g.fillStyle = grd; g.fillRect(0, 0, 128, 128);
    const sm = new SpriteMaterial({ map: new CanvasTexture(glow), blending: AdditiveBlending, depthWrite: false, transparent: true });
    this.sleigh = new Sprite(sm);
    this.sleigh.scale.set(16, 16, 1);
    this.root.add(this.sleigh);
    this.sleighPos = new Vector3();
  }

  // A pin for "find my city"
  setMarker(lat, lon) {
    if (!this.marker) {
      const c = document.createElement('canvas'); c.width = c.height = 128;
      const g = c.getContext('2d');
      const grd = g.createRadialGradient(64, 64, 0, 64, 64, 64);
      grd.addColorStop(0, 'rgba(95,227,192,.9)'); grd.addColorStop(.18, 'rgba(95,227,192,.55)'); grd.addColorStop(1, 'rgba(95,227,192,0)');
      g.fillStyle = grd; g.fillRect(0, 0, 128, 128);
      g.strokeStyle = 'rgba(210,255,243,.95)'; g.lineWidth = 6; g.beginPath(); g.arc(64, 64, 30, 0, Math.PI * 2); g.stroke();
      g.fillStyle = '#ffffff'; g.beginPath(); g.arc(64, 64, 9, 0, Math.PI * 2); g.fill();
      this.marker = new Sprite(new SpriteMaterial({ map: new CanvasTexture(c), depthWrite: false, transparent: true }));
      this.marker.scale.set(9, 9, 1);
      this.root.add(this.marker);
    }
    if (lat === null) { this.marker.visible = false; this.markerLL = null; return; }
    this.marker.visible = true;
    this.markerLL = { la: lat, lo: lon };
    this.marker.position.copy(llToVec(lat, lon, R * 1.012));
  }

  focusOn(lat, lon) {
    this.focusLL = { la: lat, lo: lon };
    this.mode = 'focus';
    this.lastUser = -1e9;
  }

  // ---------------------------------------------------------------- update
  sleighAt(t) {
    const P = this.mission.path;
    if (t <= P[0].t) return { la: P[0].la, lo: P[0].lo, v: this.pathPoint(P[0], P[0], 0, new Vector3()) };
    let i = 0;
    let lo = 0, hi = P.length - 1;
    while (lo <= hi) { const m = (lo + hi) >> 1; if (P[m].t <= t) { i = m; lo = m + 1; } else hi = m - 1; }
    if (i >= P.length - 1) { const p = P[P.length - 1]; return { la: p.la, lo: p.lo, v: this.pathPoint(p, p, 0, new Vector3()) }; }
    const a = P[i], b = P[i + 1];
    const f = (t - a.t) / Math.max(1, b.t - a.t);
    const v = this.pathPoint(a, b, f, new Vector3());
    const la = Math.asin(v.y / v.length()) / DEG;
    const lon = Math.atan2(v.x, v.z) / DEG;
    return { la, lo: lon, v };
  }

  setTime(t) {
    this.now = t;
    const m = this.mission;
    const d = m.utcAt(t);
    const hours = d.getUTCHours() + d.getUTCMinutes() / 60 + d.getUTCSeconds() / 3600;
    const sunLon = (12 - hours) * 15;
    llToVec(SUN_DECLINATION, sunLon, 1, this.uniforms.uSun.value);
    let mid = (sunLon + 180) * DEG;
    mid = Math.atan2(Math.sin(mid), Math.cos(mid));
    this.uniforms.uMidLon.value = mid;
    this.midnightLon = mid / DEG;
    this.uniforms.uNow.value = t;
    const s = this.sleighAt(t);
    this.sleighLL = s;
    this.sleighPos.copy(s.v);
    this.sleigh.position.copy(s.v);
  }

  frame(dt) {
    this.clock += dt;
    const cam = this.camera;
    const dist = this.baseDistance * this.zoom;
    const userRecently = this.userActive || this.clock - this.lastUser < 5;
    if (!userRecently) {
      let target;
      if (this.mode === 'focus' && this.focusLL) {
        target = llToVec(Math.max(-40, Math.min(55, this.focusLL.la * 0.85)), this.focusLL.lo, dist * 0.92);
      } else if (this.mode === 'follow' && this.sleighLL) {
        const la = Math.max(-28, Math.min(52, this.sleighLL.la * 0.7 + 10));
        target = llToVec(la, this.sleighLL.lo - 14, dist);
      } else {
        const cur = cam.position.clone().normalize();
        const lon = Math.atan2(cur.x, cur.z) / DEG + dt * 3;
        target = llToVec(18, lon, dist);
      }
      const k = 1 - Math.exp(-dt * (this.mode === 'follow' ? this.followRate : this.mode === 'focus' ? 2.2 : 3));
      const p = cam.position.clone().normalize().lerp(target.clone().normalize(), k).normalize();
      const len = cam.position.length() + (dist - cam.position.length()) * k;
      cam.position.copy(p.multiplyScalar(len));
      cam.lookAt(0, 0, 0);
    }
    if (this.controls) this.controls.update();
    const ko = 1 - Math.exp(-dt * 2.2);
    this.offset += (this.offsetTarget - this.offset) * (dt === 0 ? 1 : ko);
    const w = this.container.clientWidth, h = this.container.clientHeight;
    if (Math.abs(this.offset) > 1e-4 || this.offsetY) cam.setViewOffset(w, h, -this.offset * w, this.offsetY * h, w, h);
    else cam.clearViewOffset();
    const pulse = 1 + 0.12 * Math.sin(this.clock * 5);
    this.sleigh.scale.set(16 * pulse, 16 * pulse, 1);
    this.renderer.render(this.scene, this.camera);
  }

  resize() {
    const w = this.container.clientWidth, h = this.container.clientHeight;
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    // keep the globe a sensible size on narrow screens
    this.zoom = this.fixedZoom || (w / h < 0.9 ? 1.22 : w / h < 1.25 ? 1.1 : 1);
    this.camera.updateProjectionMatrix();
    this.uniforms.uPx.value = this.renderer.getPixelRatio() * (h / 900);
  }

  // Screen position of a lat/lon (for HTML labels). Returns null when hidden.
  project(lat, lon, r = R * 1.03) {
    const v = llToVec(lat, lon, r);
    const camDir = this.camera.position.clone().normalize();
    const facing = v.clone().normalize().dot(camDir);
    if (facing < 0.15) return null;
    v.project(this.camera);
    const rect = this.renderer.domElement.getBoundingClientRect();
    return { x: (v.x + 1) / 2 * rect.width, y: (1 - v.y) / 2 * rect.height, facing };
  }

  projectVec(vec) {
    const camDir = this.camera.position.clone().normalize();
    if (vec.clone().normalize().dot(camDir) < 0.1) return null;
    const v = vec.clone().project(this.camera);
    const rect = this.renderer.domElement.getBoundingClientRect();
    return { x: (v.x + 1) / 2 * rect.width, y: (1 - v.y) / 2 * rect.height };
  }
}
