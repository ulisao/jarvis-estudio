(() => {
'use strict';
document.documentElement.lang = 'es-AR';

/* Configuración en js/config.js; lógica pura (clasificar, payload, validación) en js/logica.js. */
const CONFIG = window.ULISAO_CONFIG;
const { NEC, primero, clasificar, cuando, resumenTexto, armarPayload, contactoValido, limpiarNombre, mensajeError, normalizarInstagram } = window.UlisaoLogica;

const $ =(s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const REDUCED = matchMedia('(prefers-reduced-motion: reduce)').matches;
const FINE = matchMedia('(pointer: fine)').matches;
const DESK = matchMedia('(min-width: 921px)');
const TAU = Math.PI * 2;
const sleep = ms => new Promise(r => setTimeout(r, ms));
const VIVO = CONFIG.modo === 'vivo';
// Voz en pausa: sin publicKey de Vapi se oculta el micrófono y todo copy que la prometa.
const VOZ = VIVO && !!CONFIG.vapi.publicKey;

/* ================= Estado compartido de Ulisao ================= */
const Ulisao = {
  state: 'idle', level: 0, until: 0, live: false, _t: -1,
  set(s) { this.state = s; this.until = 0; },
  speak(ms) { this.state = 'speaking'; this.until = performance.now() + ms; },
  tick(now) {
    if (now === this._t) return; this._t = now;
    if (this.live) return; // con Vapi, el nivel llega por 'volume-level'
    if (this.state === 'speaking') {
      if (now > this.until) { this.state = 'idle'; this.level = 0; return; }
      const t = now / 1000;
      this.level = Math.abs(Math.sin(t * 11.7) * Math.sin(t * 3.3 + 1.3)) * .85 + Math.random() * .08;
    } else this.level *= .9;
  }
};

/* ================= Orbe de partículas ================= */
const SPEC = (() => {
  const st = [[127,230,255],[110,150,255],[157,130,255],[255,140,198],[255,189,127]], out = [], N = 96;
  for (let i = 0; i < N; i++) {
    const x = i / N * st.length, k = Math.floor(x), f = x - k, a = st[k % st.length], b = st[(k + 1) % st.length];
    out.push(`rgb(${Math.round(a[0] + (b[0] - a[0]) * f)},${Math.round(a[1] + (b[1] - a[1]) * f)},${Math.round(a[2] + (b[2] - a[2]) * f)})`);
  }
  return out;
})();
const BONE = 'rgb(238,235,229)';

class Orb {
  constructor(canvas, o = {}) {
    this.c = canvas; this.ctx = canvas.getContext('2d');
    this.n = o.points || 1400; this.k = o.radius || .34; this.dot = o.dot || 1;
    this.intro = !REDUCED && o.intro !== false;
    this.p = { amp: .035, spin: .14, glow: .75, ripple: 0 };
    this.ptr = { x: 0, y: 0, tx: 0, ty: 0, over: false };
    this.rot = Math.random() * TAU; this.t0 = performance.now(); this.last = this.t0;
    this.inView = true; this.running = false;
    const n = this.n, P = this.pts = new Float32Array(n * 7), ga = Math.PI * (3 - Math.sqrt(5));
    for (let i = 0; i < n; i++) {
      const y = 1 - (i / (n - 1)) * 2, r = Math.sqrt(Math.max(0, 1 - y * y)), ph = i * ga, j = i * 7;
      P[j] = Math.cos(ph) * r; P[j + 1] = y; P[j + 2] = Math.sin(ph) * r; P[j + 3] = Math.random() * TAU;
      const a = Math.random() * TAU, b = Math.acos(2 * Math.random() - 1), d = 1.5 + Math.random() * 1.6;
      P[j + 4] = Math.sin(b) * Math.cos(a) * d; P[j + 5] = Math.cos(b) * d; P[j + 6] = Math.sin(b) * Math.sin(a) * d;
    }
    this.fit();
    if ('ResizeObserver' in window) new ResizeObserver(() => { this.fit(); if (!this.running) this.draw(performance.now()); }).observe(canvas);
    if ('IntersectionObserver' in window) {
      new IntersectionObserver(es => es.forEach(e => { this.inView = e.isIntersecting; this.inView ? this.play() : this.pause(); }), { rootMargin: '120px' }).observe(canvas);
    } else this.play();
    document.addEventListener('visibilitychange', () => document.hidden ? this.pause() : this.play());
  }
  fit() {
    const r = this.c.getBoundingClientRect(), dpr = Math.min(2, window.devicePixelRatio || 1);
    this.dpr = dpr; this.css = Math.min(r.width, r.height) || 1;
    const w = Math.max(1, Math.round(r.width * dpr)), h = Math.max(1, Math.round(r.height * dpr));
    if (this.c.width !== w || this.c.height !== h) { this.c.width = w; this.c.height = h; }
  }
  play() {
    if (this.running || !this.inView || document.hidden) return;
    if (REDUCED) { this.draw(performance.now()); return; }
    this.running = true; this.last = performance.now();
    const loop = now => { if (!this.running) return; this.draw(now); this.raf = requestAnimationFrame(loop); };
    this.raf = requestAnimationFrame(loop);
  }
  pause() { this.running = false; cancelAnimationFrame(this.raf); }
  track(area) {
    area.addEventListener('pointermove', ev => {
      const r = this.c.getBoundingClientRect(), cx = r.left + r.width / 2, cy = r.top + r.height / 2;
      this.ptr.tx = Math.max(-1, Math.min(1, (ev.clientX - cx) / (r.width * .9)));
      this.ptr.ty = Math.max(-1, Math.min(1, (ev.clientY - cy) / (r.height * .9)));
      this.ptr.over = Math.hypot(ev.clientX - cx, ev.clientY - cy) < r.width * this.k * 1.15;
    }, { passive: true });
    area.addEventListener('pointerleave', () => { this.ptr.tx = 0; this.ptr.ty = 0; this.ptr.over = false; });
  }
  draw(now) {
    Ulisao.tick(now);
    const dt = Math.min(.05, Math.max(0, (now - this.last) / 1000)); this.last = now;
    const t = REDUCED ? 2.4 : (now - this.t0) / 1000, s = Ulisao.state, L = Ulisao.level, P = this.p;
    let A = .035, S = .14, G = .75, Rp = 0;
    if (this.ptr.over) { A = .06; S = .2; G = .95; }
    if (s === 'listening') { A = .075; S = .22; G = 1.05; }
    else if (s === 'thinking') { A = .022; S = 1.1; G = .95; }
    else if (s === 'speaking') { A = .045 + L * .09; S = .24; G = .95 + L * .5; Rp = L; }
    const k = REDUCED ? 1 : 1 - Math.exp(-dt * 5);
    P.amp += (A - P.amp) * k; P.spin += (S - P.spin) * k; P.glow += (G - P.glow) * k; P.ripple += (Rp - P.ripple) * k;
    this.rot += dt * P.spin;
    const pt = this.ptr; pt.x += (pt.tx - pt.x) * k * .6; pt.y += (pt.ty - pt.y) * k * .6;
    const ay = this.rot + pt.x * .5, ax = -.34 + pt.y * .32;
    const cY = Math.cos(ay), sY = Math.sin(ay), cX = Math.cos(ax), sX = Math.sin(ax);
    const ctx = this.ctx, W = this.c.width, H = this.c.height, R = Math.min(W, H) * this.k, CX = W / 2, CY = H / 2;
    ctx.globalCompositeOperation = 'source-over'; ctx.globalAlpha = 1;
    ctx.clearRect(0, 0, W, H);
    const g = ctx.createRadialGradient(CX, CY, R * .15, CX, CY, R * 1.55);
    g.addColorStop(0, `rgba(157,130,255,${(.12 * P.glow).toFixed(3)})`);
    g.addColorStop(.55, `rgba(127,230,255,${(.035 * P.glow).toFixed(3)})`);
    g.addColorStop(1, 'rgba(9,9,12,0)');
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    ctx.globalCompositeOperation = 'lighter';
    const e = this.intro ? 1 - Math.pow(1 - Math.min(1, t / 1.8), 3) : 1, fade = .3 + .7 * e;
    const ds = this.dpr * this.dot * Math.max(.55, Math.min(1.25, this.css / 480));
    const hs = t * .04, NS = SPEC.length, pts = this.pts, amp = P.amp * 1.6, rip = P.ripple * .05, glow = P.glow;
    for (let j = 0, n = this.n * 7; j < n; j += 7) {
      const bx = pts[j], by = pts[j + 1], bz = pts[j + 2], sd = pts[j + 3];
      const w = Math.sin(bx * 3.2 + t * 1.1 + sd * .25) * Math.sin(by * 2.6 - t * .8) * Math.cos(bz * 2.2 + t * .55);
      const rr = 1 + amp * w + (rip ? Math.sin(by * 9 - t * 10 + sd) * rip : 0);
      let x = bx * rr, y = by * rr, z = bz * rr;
      if (e < 1) { x = pts[j + 4] + (x - pts[j + 4]) * e; y = pts[j + 5] + (y - pts[j + 5]) * e; z = pts[j + 6] + (z - pts[j + 6]) * e; }
      const x1 = x * cY + z * sY, z1 = z * cY - x * sY, y1 = y * cX - z1 * sX, z2 = y * sX + z1 * cX;
      const ps = 3 / (3 - z2), px = CX + x1 * R * ps, py = CY + y1 * R * ps;
      let f = z2 / rr; f = f > 1 ? 1 : f < -1 ? -1 : f;
      const rim = Math.pow(1 - (f < 0 ? -f : f), 1.8), front = (f + 1) * .5;
      let a = (.07 + .3 * front + .8 * rim * glow) * fade; if (a > 1) a = 1;
      const sz = (.85 + 1.45 * front + 1.15 * rim) * ds;
      ctx.globalAlpha = a;
      if (rim > .3) { let h = Math.atan2(y1, x1) / TAU + .5 + hs; h -= Math.floor(h); ctx.fillStyle = SPEC[(h * NS) | 0]; }
      else ctx.fillStyle = BONE;
      ctx.fillRect(px - sz * .5, py - sz * .5, sz, sz);
    }
    ctx.globalAlpha = 1; ctx.globalCompositeOperation = 'source-over';
  }
}

const small = innerWidth < 640;
const heroOrb = new Orb($('#orb-hero'), { points: small ? 950 : 1500, radius: .34 });
heroOrb.track($('#inicio'));
new Orb($('#orb-console'), { points: 420, radius: .36, dot: 1.2, intro: false });

/* ================= Navegación ================= */
const hdr = $('.hdr');
const onScroll = () => hdr.classList.toggle('scrolled', scrollY > 8);
addEventListener('scroll', onScroll, { passive: true }); onScroll();

const menuBtn = $('#menu-btn'), menu = $('#menu');
const closeMenu = () => { menu.hidden = true; menuBtn.setAttribute('aria-expanded', 'false'); };
menuBtn.addEventListener('click', () => {
  const open = menuBtn.getAttribute('aria-expanded') !== 'true';
  menuBtn.setAttribute('aria-expanded', String(open)); menu.hidden = !open;
});
DESK.addEventListener('change', closeMenu);

function irA(el, block = 'start') { el.scrollIntoView({ behavior: REDUCED ? 'auto' : 'smooth', block }); }
function abrirUlisao(need) {
  irA(DESK.matches ? $('#ulisao') : $('#console'));
  if (need) chat.prefill(need);
  if (FINE) setTimeout(() => chat.input.focus({ preventScroll: true }), REDUCED ? 0 : 700);
}
document.addEventListener('click', e => {
  const a = e.target.closest('a[href^="#"]');
  if (!a) return;
  closeMenu();
  if (a.hasAttribute('data-ulisao')) { e.preventDefault(); abrirUlisao(a.dataset.ulisao || null); return; }
  const target = document.getElementById(a.getAttribute('href').slice(1));
  if (!target) return;
  e.preventDefault(); irA(target);
  if (target.id === 'main') { target.setAttribute('tabindex', '-1'); target.focus({ preventScroll: true }); }
});
$('#orb-hero-btn').addEventListener('click', () => abrirUlisao());
$('#orb-hero-btn').addEventListener('focus', () => { heroOrb.ptr.over = true; });
$('#orb-hero-btn').addEventListener('blur', () => { heroOrb.ptr.over = false; });
$('#fab').addEventListener('click', () => abrirUlisao());

// El botón flotante aparece cuando no se ve ni el hero ni la consola de Ulisao.
if ('IntersectionObserver' in window) {
  const fab = $('#fab'), seen = new Map();
  const io = new IntersectionObserver(es => {
    es.forEach(en => seen.set(en.target, en.isIntersecting));
    fab.classList.toggle('show', ![...seen.values()].some(Boolean));
  });
  [$('#inicio'), $('#console')].forEach(el => { seen.set(el, true); io.observe(el); });
}

/* ================= Servicios ================= */
const svcBtns = $$('.svc-btn');
function openSvc(btn, toggle) {
  const isOpen = btn.getAttribute('aria-expanded') === 'true';
  if (isOpen && (!toggle || DESK.matches)) return;
  svcBtns.forEach(b => {
    const on = b === btn && !isOpen;
    b.setAttribute('aria-expanded', String(on));
    $('#' + b.getAttribute('aria-controls')).hidden = !on;
  });
}
svcBtns.forEach(b => {
  b.addEventListener('click', () => openSvc(b, true));
  b.addEventListener('pointerenter', e => { if (e.pointerType === 'mouse' && DESK.matches) openSvc(b, false); });
});
DESK.addEventListener('change', () => { if (DESK.matches && !svcBtns.some(b => b.getAttribute('aria-expanded') === 'true')) openSvc(svcBtns[0], false); });

/* ================= Copiar ================= */
async function copiar(text, btn, selEl) {
  const prev = btn.textContent;
  try { await navigator.clipboard.writeText(text); btn.textContent = 'Copiado'; }
  catch {
    if (selEl) { const r = document.createRange(); r.selectNodeContents(selEl); const s = getSelection(); s.removeAllRanges(); s.addRange(r); btn.textContent = 'Seleccionado'; }
    else btn.textContent = 'No se pudo copiar';
  }
  setTimeout(() => { btn.textContent = prev; }, 1800);
}
$$('[data-copy]').forEach(b => b.addEventListener('click', () => copiar(b.dataset.copy, b, b.dataset.sel ? $(b.dataset.sel) : null)));

/* ================= Conversación con Ulisao ================= */
const STEPS = {
  nombre:    { ph: () => 'Tu nombre' },
  necesidad: { ph: () => 'O escribilo con tus palabras', chips: () => Object.values(NEC).map(n => n.label) },
  detalle:   { ph: d => NEC[d.nec].ph || 'Escribí tu respuesta', chips: d => NEC[d.nec].chips || [] },
  negocio:   { ph: () => 'Ej.: Panadería La Espiga' },
  instagram: { ph: () => 'Ej.: @panaderialaespiga', chips: () => ['No tiene'] },
  contacto:  { ph: () => 'WhatsApp o email' },
  horario:   { ph: () => 'O escribí un horario', chips: () => ['A la mañana', 'A la tarde', 'Cuando sea'] },
};
async function enviarConsulta(d) {
  if (!VIVO) return { demo: true };
  const res = await fetch(CONFIG.endpoint, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(armarPayload(d, location.href, new Date().toISOString()))
  });
  if (!res.ok) throw Object.assign(new Error('HTTP ' + res.status), { status: res.status });
  return {};
}

const chat = {
  log: $('#c-log'), chipsEl: $('#c-chips'), form: $('#c-form'), input: $('#c-input'), mic: $('#c-mic'), send: $('#c-send'),
  d: {}, step: 'nombre', busy: false, done: false, touched: false, pre: null, seq: 0,
  start() {
    this.seq++; this.log.textContent = ''; this.d = {}; this.done = false; this.busy = false; this.step = 'nombre';
    this.setInput(true, 'Tu nombre'); this.chips([]);
    const plan = this.pre ? ` Vi que te interesa ${NEC[this.pre].plan}.` : '';
    this.say(`Hola, soy Ulisao, el asistente automático del estudio.${plan} Te hago unas preguntas cortas y le paso tu consulta a Ulises, que es quien te va a responder. ¿Cómo te llamás?`, { instant: !this.touched });
  },
  reset() { this.pre = null; this.start(); },
  prefill(key) {
    if (!NEC[key]) return;
    if (this.step === 'nombre' && !this.d.nombre) { this.pre = key; this.start(); }
    else if (this.step === 'necesidad' && !this.busy) this.handle(NEC[key].label, true);
  },
  scroll() { this.log.scrollTop = this.log.scrollHeight; },
  add(kind, text) {
    const el = document.createElement('div');
    if (kind === 'typing') { el.className = 'msg msg-j typing'; el.innerHTML = '<i></i><i></i><i></i>'; }
    else {
      el.className = 'msg ' + (kind === 'j' ? 'msg-j' : 'msg-u');
      const who = document.createElement('span'); who.className = 'sr'; who.textContent = kind === 'j' ? 'Ulisao: ' : 'Vos: ';
      const p = document.createElement('p'); p.textContent = text;
      el.append(who, p);
    }
    this.log.append(el); this.scroll(); return el;
  },
  async say(text, { instant = false } = {}) {
    const my = this.seq; this.busy = true;
    if (!instant) {
      Ulisao.set('thinking');
      const tip = this.add('typing');
      await sleep(REDUCED ? 150 : 420 + Math.min(1100, text.length * 11));
      tip.remove();
      if (my !== this.seq) return false;
    }
    this.add('j', text);
    if (!instant) Ulisao.speak(Math.max(900, Math.min(3600, text.length * 30)));
    this.busy = false; return true;
  },
  chips(list) {
    this.chipsEl.textContent = '';
    list.forEach(label => {
      const b = document.createElement('button'); b.type = 'button'; b.className = 'chip-btn'; b.textContent = label;
      b.addEventListener('click', () => label === 'Empezar de nuevo' ? this.reset() : this.handle(label, true));
      this.chipsEl.append(b);
    });
    this.scroll(); // los chips achican el registro: mantener a la vista lo último
  },
  setInput(on, ph) { this.input.disabled = !on; this.send.disabled = !on; this.input.placeholder = ph || 'Escribí acá'; },
  async go(step, q) {
    this.step = step; const S = STEPS[step];
    this.setInput(true, S.ph(this.d));
    if (await this.say(q)) this.chips(S.chips ? S.chips(this.d) : []);
  },
  handle(raw, fromChip = false) {
    if (this.busy || this.done) return;
    const text = String(raw || '').trim().slice(0, 280);
    if (!text) return;
    this.touched = true;
    this.add('u', text); this.chips([]); this.input.value = '';
    const d = this.d;
    switch (this.step) {
      case 'nombre': {
        d.nombre = limpiarNombre(text);
        if (this.pre) { d.nec = this.pre; this.pre = null; return this.go('detalle', `Un gusto, ${primero(d.nombre)}. Anoté ${NEC[d.nec].corto.toLowerCase()}. ${NEC[d.nec].q}`); }
        return this.go('necesidad', `Un gusto, ${primero(d.nombre)}. ¿Qué necesitás?`);
      }
      case 'necesidad': {
        const hit = Object.keys(NEC).find(k => NEC[k].label === text);
        d.nec = hit || clasificar(text);
        if (!hit && d.nec === 'otra') { d.detalle = text; return this.go('negocio', 'Anotado. ¿Cómo se llama tu negocio y de qué rubro es?'); }
        return this.go('detalle', NEC[d.nec].q);
      }
      case 'detalle': d.detalle = text; return this.go('negocio', '¿Cómo se llama tu negocio y de qué rubro es?');
      case 'negocio': d.negocio = text; return this.go('instagram', '¿Tu negocio tiene Instagram? Pasame el usuario y miro su estética.');
      case 'instagram': {
        const ig = normalizarInstagram(text);
        if (ig === null && !d.igReintento) { d.igReintento = true; return this.go('instagram', 'No pude leer ese usuario. Pasame solo el @usuario o el link del perfil, o tocá "No tiene".'); }
        d.instagram = ig || '';
        return this.go('contacto', 'Perfecto. ¿A qué WhatsApp o email te escribe Ulises?');
      }
      case 'contacto': {
        if (!contactoValido(text)) return this.go('contacto', 'Me parece que falta algo. Pasame un WhatsApp con código de área o un email.');
        d.contacto = text; return this.go('horario', '¿En qué horario te queda mejor que te escriba?');
      }
      case 'horario': d.horario = text; return this.finish();
    }
  },
  async finish() {
    const d = this.d, my = this.seq;
    this.step = 'fin'; this.done = true; this.setInput(false, 'Consulta lista');
    d.id = 'J-' + Date.now().toString(36).slice(-5).toUpperCase();
    if (!await this.say(`Listo, ${primero(d.nombre)}. Esto es lo que le paso a Ulises:`)) return;
    this.summary(d);
    let ok = false, demo = false, err = null;
    try { const r = await enviarConsulta(d); demo = !!(r && r.demo); ok = true; } catch (e) { ok = false; err = e; }
    if (my !== this.seq) return;
    if (demo) { if (!await this.say('Ojo: esta página es una vista previa y todavía no estoy conectado, así que no se envió nada. Si querés, copiá el resumen y mandáselo a Ulises por WhatsApp.')) return; this.actions(d); }
    else if (ok) { if (!await this.say(`Ya le llegó. Ulises te escribe ${cuando(d.horario)}. ¡Gracias, ${primero(d.nombre)}!`)) return; }
    else { if (!await this.say(mensajeError(err, CONFIG.whatsappVisible))) return; this.actions(d); }
    this.chips(['Empezar de nuevo']);
  },
  summary(d) {
    const el = document.createElement('div'); el.className = 'sum';
    const h = document.createElement('div'); h.className = 'sum-h';
    const h1 = document.createElement('span'); h1.textContent = 'Consulta para Ulises';
    const h2 = document.createElement('span'); h2.textContent = d.id;
    h.append(h1, h2);
    const dl = document.createElement('dl');
    [['Nombre', d.nombre], ['Negocio', d.negocio], ['Necesita', NEC[d.nec].corto], ['Detalle', d.detalle], ['Instagram', d.instagram && '@' + d.instagram], ['Contacto', d.contacto], ['Horario', d.horario]]
      .filter(r => r[1]).forEach(([k, v]) => {
        const row = document.createElement('div'), dt = document.createElement('dt'), dd = document.createElement('dd');
        dt.textContent = k; dd.textContent = v; row.append(dt, dd); dl.append(row);
      });
    el.append(h, dl); this.log.append(el); this.scroll(); this.sumEl = el;
  },
  actions(d) {
    const txt = resumenTexto(d), wrap = document.createElement('div'); wrap.className = 'acts';
    const c = document.createElement('button'); c.type = 'button'; c.className = 'chip-btn'; c.textContent = 'Copiar resumen';
    c.addEventListener('click', () => copiar(txt, c, this.sumEl));
    const w = document.createElement('a'); w.className = 'chip-btn'; w.target = '_blank'; w.rel = 'noopener';
    w.href = `https://wa.me/${CONFIG.whatsapp}?text=${encodeURIComponent(txt)}`; w.textContent = `WhatsApp ${CONFIG.whatsappVisible} ↗`;
    wrap.append(c, w); this.log.append(wrap); this.scroll();
  },
};

/* ================= Voz (Vapi) ================= */
const Voz = {
  vapi: null, on: false,
  lista() { return VIVO && CONFIG.vapi.publicKey && CONFIG.vapi.assistantId && typeof window.Vapi === 'function'; },
  async toggle() {
    try {
      if (!this.vapi) this.wire(new window.Vapi(CONFIG.vapi.publicKey));
      if (this.on) { this.vapi.stop(); return; }
      chat.mic.setAttribute('aria-pressed', 'true'); Ulisao.live = true; Ulisao.set('thinking');
      await this.vapi.start(CONFIG.vapi.assistantId);
    } catch { this.fin(); chat.say('No pude activar la voz. Escribime y tomo tu consulta igual.'); }
  },
  wire(v) {
    this.vapi = v;
    v.on('call-start', () => { this.on = true; Ulisao.set('listening'); });
    v.on('call-end', () => this.fin());
    v.on('speech-start', () => Ulisao.set('speaking'));
    v.on('speech-end', () => Ulisao.set('listening'));
    v.on('volume-level', lv => { Ulisao.level = Math.min(1, lv * 1.4); });
    v.on('message', m => { if (m && m.type === 'transcript' && m.transcriptType === 'final') chat.add(m.role === 'assistant' ? 'j' : 'u', m.transcript); });
    v.on('error', () => this.fin());
  },
  fin() { this.on = false; Ulisao.live = false; Ulisao.set('idle'); Ulisao.level = 0; chat.mic.setAttribute('aria-pressed', 'false'); },
};

chat.form.addEventListener('submit', e => { e.preventDefault(); chat.handle(chat.input.value); });
$('#c-reset').addEventListener('click', () => chat.reset());
chat.mic.addEventListener('click', () => {
  if (Voz.lista()) { Voz.toggle(); return; }
  chat.touched = true;
  if (chat.busy) return;
  chat.say(VIVO ? 'La voz no está disponible ahora. Escribime y tomo tu consulta igual.' : 'La voz todavía no está activa en esta vista previa. Escribime y tomo tu consulta igual.');
});

/* ================= Estado visible ================= */
$$('[data-status]').forEach(el => { el.classList.toggle('is-live', VIVO); el.querySelector('span').textContent = VIVO ? 'En línea' : 'Vista previa'; });
$('#c-foot').hidden = VIVO;
// Voz: el HTML sale sin micrófono ni promesas de voz; se muestran solo si hay publicKey de Vapi.
chat.mic.hidden = !VOZ;
$$('[data-voz="on"]').forEach(el => { el.hidden = !VOZ; });
$$('[data-voz="off"]').forEach(el => { el.hidden = VOZ; });
$$('[data-wa]').forEach(a => { a.href = `https://wa.me/${CONFIG.whatsapp}`; });

chat.start();
})();
