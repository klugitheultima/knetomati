// Knet-O-MatI 3D-Ansicht: three.js lokal, Anbindung an Python per QWebChannel.
import * as THREE from 'three';
import { GLTFLoader } from './vendor/addons/loaders/GLTFLoader.js';
import { OrbitControls } from './vendor/addons/controls/OrbitControls.js';

let py = null;                       // Python-Brücke (QWebChannel)
const meldung = t => { const m = document.getElementById('meldung'); m.textContent = t || ''; m.style.display = t ? 'flex' : 'none'; };
const sende = (fn, ...a) => { try { if (py && py[fn]) py[fn](...a); } catch (e) { console.log(e); } };

// ---------- WebGL prüfen ----------
let renderer;
try {
  renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
} catch (e) { renderer = null; }
const vorbereitet = () => new Promise(res => {
  if (window.qt && window.qt.webChannelTransport && window.QWebChannel) {
    new QWebChannel(qt.webChannelTransport, ch => { py = ch.objects.bruecke; res(); });
  } else res();
});

const szene = new THREE.Scene();
const kamera = new THREE.PerspectiveCamera(40, 1, 0.01, 2000);
kamera.position.set(1.6, 1.2, 2.2);
let steuerung = null, modell = null, raster = null, mass = null, ring = null, ring2 = null;
let modus = 'textur', markModus = false, waehlModus = false, marken = [], zielMarke = null;
const strahl = new THREE.Raycaster();
const originale = new Map();         // mesh -> Original-Material
const lehm = new THREE.MeshStandardMaterial({ color: 0xb8b2a8, roughness: 0.9, metalness: 0 });

if (renderer) {
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  document.body.insertBefore(renderer.domElement, document.body.firstChild);
  steuerung = new OrbitControls(kamera, renderer.domElement);
  steuerung.enableDamping = true;
  szene.add(new THREE.HemisphereLight(0xffffff, 0x3a2f66, 1.5));
  const sonne = new THREE.DirectionalLight(0xffffff, 2.1); sonne.position.set(3, 5, 4); szene.add(sonne);
  const fuell = new THREE.DirectionalLight(0x00f0ff, 0.9); fuell.position.set(-4, 2, -3); szene.add(fuell);       // Cyan-Kante
  const hinten = new THREE.DirectionalLight(0xff2bd6, 0.7); hinten.position.set(3, 1, -5); szene.add(hinten);     // Magenta-Kante
  // Bodenraster in Cyan, das mit Nebel ins Dunkle verläuft
  szene.fog = new THREE.Fog(0x0d0b1e, 20, 60);
  raster = new THREE.GridHelper(60, 120, 0x00f0ff, 0x1b5a8a);
  raster.material.transparent = true; raster.material.opacity = 0.55; szene.add(raster);
  const ringMat = (c, o) => new THREE.MeshBasicMaterial({ color: c, transparent: true, opacity: o, side: THREE.DoubleSide, fog: true });
  ring = new THREE.Mesh(new THREE.RingGeometry(0.98, 1.0, 96), ringMat(0xff8a2a, 0.85)); ring.rotation.x = -Math.PI / 2; szene.add(ring);
  ring2 = new THREE.Mesh(new THREE.RingGeometry(1.25, 1.265, 96), ringMat(0xff2bd6, 0.5)); ring2.rotation.x = -Math.PI / 2; szene.add(ring2);
}

function groesse() {
  if (!renderer) return;
  const w = window.innerWidth, h = window.innerHeight;
  renderer.setSize(w, h, false); kamera.aspect = w / Math.max(h, 1); kamera.updateProjectionMatrix();
}
window.addEventListener('resize', groesse);

function modusAnwenden() {
  if (!modell) return;
  modell.traverse(o => {
    if (!o.isMesh) return;
    if (!originale.has(o)) originale.set(o, o.material);
    const orig = originale.get(o);
    const setz = (mat) => { o.material = mat; };
    if (modus === 'ohne_farbe') { setz(lehm); lehm.wireframe = false; }
    else if (modus === 'draht') { setz(lehm); lehm.wireframe = true; }
    else { setz(orig); }
  });
}

function einpassen() {
  const box = new THREE.Box3().setFromObject(modell);
  const mitte = box.getCenter(new THREE.Vector3()), gr = box.getSize(new THREE.Vector3());
  const r = Math.max(gr.x, gr.y, gr.z) || 1;
  steuerung.target.copy(mitte);
  kamera.position.set(mitte.x + r * 1.3, mitte.y + r * 0.7, mitte.z + r * 1.8);
  kamera.near = r / 200; kamera.far = r * 200; kamera.updateProjectionMatrix();
  steuerung.update();
  const sk = Math.max(r / 5, 0.05);
  raster.position.y = box.min.y; raster.scale.setScalar(sk);
  szene.fog.near = r * 3.6; szene.fog.far = r * 6.2;
  [ring, ring2].forEach(m => { m.position.set(mitte.x, box.min.y + r * 0.002, mitte.z); m.scale.setScalar(r * 0.75); });
}

const api = {
  laden(url) {
    if (!renderer) return;
    meldung('Lade …');
    new GLTFLoader().load(url, gltf => {
      if (modell) { szene.remove(modell); originale.clear(); }
      modell = gltf.scene; szene.add(modell);
      if (mass) { szene.remove(mass); mass = null; }
      modusAnwenden(); einpassen(); meldung('');
      let tri = 0; modell.traverse(o => { if (o.isMesh) { const g = o.geometry; tri += (g.index ? g.index.count : g.attributes.position.count) / 3; } });
      sende('geladen', Math.round(tri));
    }, undefined, err => { meldung('Modell konnte nicht geladen werden.'); sende('fehler', String(err && err.message || err)); });
  },
  leeren() { if (modell) { szene.remove(modell); modell = null; originale.clear(); } meldung(''); },
  modus(m) { modus = m; modusAnwenden(); },
  markieren(an) { markModus = !!an; if (an) waehlModus = false; if (renderer) renderer.domElement.style.cursor = (markModus || waehlModus) ? 'crosshair' : 'grab'; },
  // „Diese Fläche = …“: Klick meldet nur den Treffpunkt (Weltkoordinaten) an Python, setzt keine Markierung
  waehlen(an) { waehlModus = !!an; if (an) markModus = false; if (renderer) renderer.domElement.style.cursor = (markModus || waehlModus) ? 'crosshair' : 'grab'; },
  zielpunkt(p) { if (zielMarke) { zielMarke.el.remove(); zielMarke = null; }
    if (!p) return;
    const el = document.createElement('div'); el.className = 'm3d ziel'; el.innerHTML = '<b>◎</b>';
    document.getElementById('marken').appendChild(el); zielMarke = { el, punkt: new THREE.Vector3(...p) }; },
  setzeMarkierungen(liste) { marken.forEach(m => m.el.remove()); marken = [];
    const host = document.getElementById('marken');
    (liste || []).forEach(m => {
      const el = document.createElement('div'); el.className = 'm3d' + (m.erledigt ? ' erledigt' : '');
      el.innerHTML = '<b>' + m.nr + '</b><span></span>'; el.querySelector('span').textContent = m.nr + ' · ' + (m.text || '');
      el.onclick = () => sende('markierungGewaehlt', m.nr);
      host.appendChild(el); marken.push({ el, punkt: new THREE.Vector3(...m.punkt) });
    }); },
  kamera(pos, ziel) { if (!renderer) return; kamera.position.set(...pos); steuerung.target.set(...ziel); steuerung.update(); },
  rts() { if (!modell) return; const t = steuerung.target.clone(); const d = kamera.position.distanceTo(t);
    kamera.position.set(t.x + d * 0.5, t.y + d * 0.75, t.z + d * 0.65); steuerung.update(); },
  masstab(an) { if (!renderer) return;
    if (mass) { szene.remove(mass); mass = null; }
    if (!an) return;
    const g = new THREE.Group(); const mat = new THREE.MeshStandardMaterial({ color: 0x00f0ff, transparent: true, opacity: 0.45 });
    const k = new THREE.Mesh(new THREE.CapsuleGeometry(0.22, 1.2, 4, 12), mat); k.position.y = 0.9; g.add(k);
    const kopf = new THREE.Mesh(new THREE.SphereGeometry(0.13, 16, 12), mat); kopf.position.y = 1.67; g.add(kopf);
    if (modell) { const b = new THREE.Box3().setFromObject(modell); g.position.set(b.max.x + 0.6, b.min.y, (b.min.z + b.max.z) / 2); }
    mass = g; szene.add(g); },
  bild() { if (!renderer) return ''; renderer.render(szene, kamera); return renderer.domElement.toDataURL('image/png'); },
  webgl() { return !!renderer; },
};
window.viewer = api;

// ---------- Klick = Markierung (nur wenn nicht gezogen) ----------
let runter = null;
if (renderer) {
  renderer.domElement.addEventListener('pointerdown', e => { runter = [e.clientX, e.clientY]; });
  renderer.domElement.addEventListener('pointerup', e => {
    if (!runter || !(markModus || waehlModus) || !modell || e.button !== 0) return;
    if (Math.hypot(e.clientX - runter[0], e.clientY - runter[1]) > 4) return;
    const r = renderer.domElement.getBoundingClientRect();
    const nd = new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    strahl.setFromCamera(nd, kamera);
    const t = strahl.intersectObject(modell, true);
    if (!t.length) return;
    if (waehlModus) { sende('flaecheGewaehlt', JSON.stringify({ punkt: t[0].point.toArray() })); return; }
    sende('markiert', JSON.stringify({ punkt: t[0].point.toArray(),
      kamera: { pos: kamera.position.toArray(), ziel: steuerung.target.toArray() } }));
  });
}

function schleife() {
  requestAnimationFrame(schleife);
  if (!renderer) return;
  steuerung.update(); renderer.render(szene, kamera);
  const w = window.innerWidth, h = window.innerHeight;
  [...marken, ...(zielMarke ? [zielMarke] : [])].forEach(m => { const p = m.punkt.clone().project(kamera);
    const sichtbar = p.z < 1; m.el.style.display = sichtbar ? 'flex' : 'none';
    m.el.style.left = ((p.x + 1) / 2 * w) + 'px'; m.el.style.top = ((1 - p.y) / 2 * h) + 'px'; });
}

vorbereitet().then(() => {
  if (!renderer) { meldung('WebGL ist nicht verfügbar.'); sende('kein_webgl'); return; }
  groesse(); schleife(); sende('bereit');
});
