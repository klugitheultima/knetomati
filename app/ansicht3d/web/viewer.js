// Knet-O-MatI 3D-Ansicht: three.js lokal, Anbindung an Python per QWebChannel.
import * as THREE from 'three';
import { GLTFLoader } from './vendor/addons/loaders/GLTFLoader.js';
import { OrbitControls } from './vendor/addons/controls/OrbitControls.js';
import { erstelleBewegung, findeKnoten, posierteTreffer } from './bewegung.js';
import { erstelleZustaende } from './zustaende.js';
import { erstellePruefstand } from './pruefstand.js';
import { erstelleEgo } from './ego.js';
import * as kollision from './kollision.js';

// Hüllkasten nur über sichtbare Netze (Kollisionskörper zählen nicht mit)
function sichtBox(obj) {
  const b = new THREE.Box3();
  obj.updateWorldMatrix(true, true);
  obj.traverse(o => { if (o.isMesh && !o.userData.istKollision) b.expandByObject(o); });
  return b.isEmpty() ? new THREE.Box3().setFromObject(obj) : b;
}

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
// Glas bleibt in „ohne Farbe“ und „Draht“ durchsichtig (sonst wären die Scheiben deckende Platten)
const lehmGlas = new THREE.MeshStandardMaterial({ color: 0xcfe6ee, roughness: 0.2, metalness: 0, transparent: true,
  opacity: 0.35, depthWrite: false, side: THREE.DoubleSide });
// Kollisionskörper: normal unsichtbar; „Kollision zeigen“ blendet sie als magentafarbenes Drahtgitter ein
const kollMat = new THREE.MeshBasicMaterial({ color: 0xff2bd6, wireframe: true, transparent: true, opacity: 0.7, depthTest: true });
let kollisionSichtbar = false;
// Vergleichsmodus: zweite Version in derselben Szene, gleiche Kamera (= synchron), zwei Ausschnitte im selben Canvas
let vmodell = null;
const vergleich = { art: 'aus', teil: 0.5, namen: ['', ''] };   // art: aus | nebeneinander | wischen

// Kollisionskörper (Godot-Suffixe -col/-colonly/-convcolonly, „…_Kollision“, extras.kollision_fuer)
// sind für die Engine da, nicht zum Anschauen: ausblenden, sonst wirkt das Modell wie ein grober Klotz.
const istKollision = o => /[-_](conv)?colonly$|-(conv)?col$/i.test(o.name || '') || /_Kollision/i.test(o.name || '')
  || !!(o.userData && o.userData.knetomati && o.userData.knetomati.kollision_fuer);
// Knoten mit KHR_node_visibility.visible = false (z. B. getrennt schaltbare Zerstört-Fassung) bleiben verborgen und
// zählen wie Kollisionskörper nicht zu Hüllkasten, Dreiecken und Treffern; die Kollisions-Taste blendet sie nicht ein.
const istAusgeblendet = o => {
  const e = o.userData && o.userData.gltfExtensions && o.userData.gltfExtensions.KHR_node_visibility;
  return !!(e && e.visible === false);
};
function ausgeblendeteMarkieren(obj) {
  const liste = [];
  obj.traverse(o => { if (istAusgeblendet(o)) liste.push(o); });
  liste.forEach(k => { k.visible = false; k.traverse(o => { o.userData.istKollision = true; o.userData.ausgeblendet = true; }); });
  return liste.length;
}
function kollisionMarkieren(obj) {
  ausgeblendeteMarkieren(obj);
  const kollision = [];
  obj.traverse(o => { if (istKollision(o)) kollision.push(o); });
  kollision.forEach(k => k.traverse(o => {                    // auch Kinder eines Kollisionsknotens zählen dazu
    o.userData.istKollision = true;
    if (o.isMesh) o.material = kollMat;
  }));
  kollision.forEach(o => { o.visible = kollisionSichtbar; });
  return kollision.length;
}
function kollisionAnwenden() {
  [modell, vmodell].forEach(m => m && m.traverse(o => {
    if (o.userData.istKollision && istKollision(o)) o.visible = kollisionSichtbar;
  }));
}
// Glas (durchsichtige Scheiben): Material transparent bzw. Deckkraft < 1 oder Material-/Knotenname „Glass…“/„Glas…“.
// Klicks (Markierung, Fläche wählen) und der Boden-Strahl der Ego-Kamera gehen hindurch; als Wand zählt es (siehe ego.js).
const GLAS_NAME = /^glas/i;
function istGlas(o) {
  if (!o || !o.isMesh) return false;
  const mats = [].concat(originale.get(o) || o.material || []);
  if (mats.some(m => m && (m.transparent || m.opacity < 1 || GLAS_NAME.test(m.name || '')))) return true;
  for (let k = o; k; k = k.parent) { if (GLAS_NAME.test(k.name || '')) return true; if (k === modell || k === vmodell) break; }
  return false;
}
function vergessen(obj) { if (obj) obj.traverse(o => originale.delete(o)); }
// Laubkarten (glTF alphaMode MASK + doubleSided + COLOR_0 mit Alpha, z. B. Blatt-/Nadelbüschel aus bausteine_baum):
// Die Karten tragen „Kronen-Normalen“ (aus der Krone heraus). three.js dreht die Normale auf der Rückseite um –
// dann wirken halbe Kronen dunkel bzw. in der Farbe des Bodenlichts. Für solche Karten bleibt die Normale stehen.
const LAUB_NORMALE = THREE.ShaderChunk.normal_fragment_begin.replace('normal *= faceDirection;', '');
function laubkartenAnpassen(obj) {
  obj.traverse(o => {
    if (!o.isMesh || o.userData.istKollision) return;
    const m = o.material, c = o.geometry && o.geometry.attributes.color;
    if (!m || !(m.alphaTest > 0) || m.side !== THREE.DoubleSide || !c || c.itemSize !== 4 || m.userData.laubkarte) return;
    m.userData.laubkarte = true;
    m.onBeforeCompile = sh => { sh.fragmentShader = sh.fragmentShader.replace('#include <normal_fragment_begin>', LAUB_NORMALE); };
    m.customProgramCacheKey = () => 'laubkarte';
    m.needsUpdate = true;
  });
}

if (renderer) {
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  document.body.insertBefore(renderer.domElement, document.body.firstChild);
  steuerung = new OrbitControls(kamera, renderer.domElement);
  steuerung.enableDamping = true;
  // Maus: links ziehen = drehen, Mitte ziehen = verschieben, Rad = zoomen, rechts = drehen (oder verschieben, einstellbar)
  steuerung.mouseButtons = { LEFT: THREE.MOUSE.ROTATE, MIDDLE: THREE.MOUSE.PAN, RIGHT: THREE.MOUSE.ROTATE };
  renderer.domElement.addEventListener('contextmenu', e => e.preventDefault());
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
  renderer.setSize(w, h, false); kamera.aspect = bereichA(w).breite / Math.max(h, 1); kamera.updateProjectionMatrix();
}
window.addEventListener('resize', groesse);

function modusAnwenden() {
  [modell, vmodell].forEach(m => m && m.traverse(o => {
    if (!o.isMesh || o.userData.istKollision) return;
    if (!originale.has(o)) originale.set(o, o.material);
    const orig = originale.get(o);
    const setz = (mat) => { o.material = mat; };
    const glas = istGlas(o);
    if (modus === 'ohne_farbe') { setz(glas ? lehmGlas : lehm); lehm.wireframe = false; lehmGlas.wireframe = false; }
    else if (modus === 'draht') { setz(glas ? lehmGlas : lehm); lehm.wireframe = true; lehmGlas.wireframe = true; }
    else { setz(orig); }
  }));
  if (bew) bew.rotAnwenden(originale);      // Bewegung: berührende Teile rot
  if (pst) pst.farbenAnwenden(originale);   // Prüfstand: Bruchstücke farbig
}

// Kamera auf das Modell richten. richtung: Blickrichtung (vom Modell zur Kamera) oder null = Standardblick.
// behalten=true: die Blickrichtung der Kamera bleibt, nur Ziel und Abstand passen sich dem Modell an.
function einpassen(richtung = null, behalten = false) {
  const box = gesamtBox(modell);
  const mitte = box.getCenter(new THREE.Vector3()), gr = box.getSize(new THREE.Vector3());
  const r = Math.max(gr.x, gr.y, gr.z) || 1;
  const kugel = gr.length() / 2 || r;
  const abstand = kugel / Math.sin(THREE.MathUtils.degToRad(kamera.fov / 2)) * 1.05;
  if (behalten && !richtung) {
    // Versionen vergleichen: Kamera bleibt EXAKT, wo sie war (Blickpunkt, Abstand, Zoom) –
    // so sieht man dieselbe Stelle in der anderen Version, ohne neu hinzudrehen.
    kamera.near = Math.min(kamera.near, r / 200); kamera.far = Math.max(kamera.far, r * 200);
    kamera.updateProjectionMatrix(); steuerung.update();
    return;
  }
  let dir;
  if (richtung) dir = new THREE.Vector3(...richtung).normalize();
  else dir = new THREE.Vector3(1.3, 0.7, -1.8).normalize();       // Standardblick: schräg von vorne (vorne = −Z)
  steuerung.target.copy(mitte);
  kamera.position.copy(mitte).addScaledVector(dir, abstand);
  kamera.near = r / 200; kamera.far = r * 200; kamera.updateProjectionMatrix();
  steuerung.update();
  const sk = Math.max(r / 5, 0.05);
  raster.position.y = box.min.y; raster.scale.setScalar(sk);
  szene.fog.near = r * 3.6; szene.fog.far = r * 6.2;
  [ring, ring2].forEach(m => { m.position.set(mitte.x, box.min.y + r * 0.002, mitte.z); m.scale.setScalar(r * 0.75); });
}

const api = {
  // behalten: Blickrichtung der Kamera beibehalten (Versionen vergleichen: Drehungen bleiben sichtbar)
  // ruhe: Knotenpfade, die in Ruhe aus sein müssen (Zustandskennzeichen nach dem Regelsatz des Projekts, aus Python)
  laden(url, behalten = false, ruhe = null) {
    if (!renderer) return;
    meldung('Lade …');
    new GLTFLoader().load(url, gltf => {
      const hatteModell = !!modell;
      if (modell) { szene.remove(modell); vergessen(modell); }
      modell = gltf.scene; szene.add(modell);
      kollisionMarkieren(modell); laubkartenAnpassen(modell);
      if (ego) ego.geladen(modell);                              // Ruhestellung für Prüfkörper mit Knotenbezug
      if (pst) pst.geladen(modell, ruhe);
      if (bew) bew.geladen(gltf, modell);
      if (zust) zust.geladen('a', modell, gltf.animations);     // gewählter Zustand gilt auch für die neue Version
      if (mass) { szene.remove(mass); mass = null; }
      modusAnwenden(); einpassen(null, behalten && hatteModell); meldung('');
      let tri = 0; modell.traverse(o => { if (o.isMesh && !o.userData.istKollision) { const g = o.geometry; tri += (g.index ? g.index.count : g.attributes.position.count) / 3; } });
      sende('geladen', Math.round(tri));
    }, undefined, err => { meldung('Modell konnte nicht geladen werden.'); sende('fehler', String(err && err.message || err)); });
  },
  leeren() { if (modell) { szene.remove(modell); vergessen(modell); modell = null; } if (zust) zust.weg('a'); api.vergleichEntfernen(); meldung(''); },
  // ---------- Versionen vergleichen ----------
  // Lädt die Vergleichsversion. Die Kamera bleibt, wo sie ist – beide Seiten nutzen dieselbe Kamera und drehen sich darum immer gemeinsam.
  vergleichLaden(url, nameA, nameB) {
    if (!renderer) return;
    vergleich.namen = [nameA || '', nameB || ''];
    new GLTFLoader().load(url, gltf => {
      if (vmodell) { szene.remove(vmodell); vergessen(vmodell); }
      vmodell = gltf.scene; szene.add(vmodell);
      if (zust) zust.geladen('b', vmodell, gltf.animations);   // Vergleich: gleicher Zustand auf beiden Seiten
      kollisionMarkieren(vmodell); laubkartenAnpassen(vmodell); modusAnwenden(); vergleichAnzeigen();
      if (!modell) einpassenVergleich();
      let tri = 0; vmodell.traverse(o => { if (o.isMesh && !o.userData.istKollision) { const g = o.geometry; tri += (g.index ? g.index.count : g.attributes.position.count) / 3; } });
      sende('vergleichGeladen', Math.round(tri));
    }, undefined, err => { sende('fehler', 'Vergleich: ' + String(err && err.message || err)); });
  },
  vergleichArt(art) { vergleich.art = ['nebeneinander', 'wischen'].includes(art) ? art : 'aus'; vergleichAnzeigen(); groesse(); },
  vergleichTeilung(t) { vergleich.teil = Math.min(Math.max(+t || 0.5, 0.02), 0.98); vergleichAnzeigen(); },
  vergleichEntfernen() { if (vmodell) { szene.remove(vmodell); vergessen(vmodell); vmodell = null; } if (zust) zust.weg('b'); vergleich.art = 'aus'; vergleichAnzeigen(); groesse(); },
  vergleichInfo() { return { art: vergleich.art, teil: vergleich.teil, geladen: !!vmodell, namen: vergleich.namen }; },
  kollisionZeigen(an) { kollisionSichtbar = !!an; kollisionAnwenden(); if (ego) ego.uiZeigen(); },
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
      if (!m.punkt) return;                        // allgemeiner Wunsch ohne Stelle: kein Marker am Modell
      const el = document.createElement('div'); el.className = 'm3d' + (m.erledigt ? ' erledigt' : '') + (m.andere ? ' anderePose' : '');
      el.innerHTML = '<b>' + m.nr + '</b><span></span>';
      el.querySelector('span').textContent = m.nr + ' · ' + (m.text || '') + (m.pose_name ? (m.pose_name.indexOf(' @ ') >= 0 ? '  (in: ' : '  (Zustand: ') + m.pose_name + ')' : '');  // PL1: Clip-Pose „in: Gehen @ 0,8 s“
      el.onclick = () => sende('markierungGewaehlt', m.nr);
      host.appendChild(el); marken.push({ el, punkt: new THREE.Vector3(...m.punkt) });
    }); },
  kamera(pos, ziel) { if (!renderer) return; if (ego && ego.aktiv()) ego.stopp(); kamera.position.set(...pos); steuerung.target.set(...ziel); steuerung.update(); },
  kameraInfo() { return { pos: kamera.position.toArray(), ziel: steuerung.target.toArray(), ...(ego && ego.aktiv() ? { ego: true } : {}) }; },
  rts() { if (!modell) return; const t = steuerung.target.clone(); const d = kamera.position.distanceTo(t);
    kamera.position.set(t.x + d * 0.5, t.y + d * 0.75, t.z - d * 0.65); steuerung.update(); },
  masstab(an) { if (!renderer) return;
    if (mass) { szene.remove(mass); mass = null; }
    if (!an) return;
    const g = new THREE.Group(); const mat = new THREE.MeshStandardMaterial({ color: 0x00f0ff, transparent: true, opacity: 0.45 });
    const k = new THREE.Mesh(new THREE.CapsuleGeometry(0.22, 1.2, 4, 12), mat); k.position.y = 0.9; g.add(k);
    const kopf = new THREE.Mesh(new THREE.SphereGeometry(0.13, 16, 12), mat); kopf.position.y = 1.67; g.add(kopf);
    if (modell) { const b = sichtBox(modell); g.position.set(b.max.x + 0.6, b.min.y, (b.min.z + b.max.z) / 2); }
    mass = g; szene.add(g); },
  bild() { if (!renderer) return ''; zeichnen(); return renderer.domElement.toDataURL('image/png'); },
  // Quadratisches Vorschaubild der gezeigten Version in einem Zustand – unsichtbar für den Nutzer (die nächste Bildschleife
  // zeichnet sofort wieder die normale Ansicht), Kamera und gewählter Zustand bleiben unverändert.
  zustandBild(spec, px = 512) {
    if (!renderer || !modell || !zust) return '';
    const stand = zust.vorher('a', spec);
    const vm = vmodell ? vmodell.visible : null; if (vmodell) vmodell.visible = false;
    const hv = bewHelfer.map(o => o.visible); bewHelfer.forEach(o => { o.visible = false; });
    try {
      const box = sichtBox(modell), mitte = box.getCenter(new THREE.Vector3()), gr = box.getSize(new THREE.Vector3());
      const r = Math.max(gr.x, gr.y, gr.z) || 1;
      const cam = new THREE.PerspectiveCamera(32, 1, r / 200, r * 200);
      const abstand = (gr.length() / 2 || r) / Math.sin(THREE.MathUtils.degToRad(16)) * 1.02;
      cam.position.copy(mitte).addScaledVector(new THREE.Vector3(1.3, 0.7, -1.8).normalize(), abstand); cam.lookAt(mitte);
      const pr = renderer.getPixelRatio(), cssS = Math.floor(Math.min(window.innerWidth, window.innerHeight)), S = Math.floor(cssS * pr);
      renderer.setScissorTest(true); renderer.setViewport(0, 0, cssS, cssS); renderer.setScissor(0, 0, cssS, cssS);
      renderer.autoClear = true; renderer.render(szene, cam);
      renderer.setScissorTest(false); renderer.setViewport(0, 0, window.innerWidth, window.innerHeight);
      const c = document.createElement('canvas'); c.width = c.height = px; const g = c.getContext('2d');
      const v = g.createRadialGradient(px / 2, px * 0.38, px * 0.05, px / 2, px / 2, px * 0.75);
      v.addColorStop(0, '#2a1d5c'); v.addColorStop(0.5, '#15112e'); v.addColorStop(1, '#07070f'); g.fillStyle = v; g.fillRect(0, 0, px, px);
      g.drawImage(renderer.domElement, 0, renderer.domElement.height - S, S, S, 0, 0, px, px);
      return c.toDataURL('image/png');
    } finally {
      zust.nachher('a', stand);
      if (vmodell) vmodell.visible = vm;
      bewHelfer.forEach((o, i) => { o.visible = hv[i]; });
    }
  },
  webgl() { return !!renderer; },
  // Ansichtswürfel / Ansichtsknöpfe: vorne | hinten | links | rechts | oben | unten | iso
  ansicht(name) { if (!renderer || !modell) return; zuAnsicht(name); },
  einpassen() { if (!renderer || !modell) return; einpassenAnimiert(); },
  rechteTaste(m) { if (!renderer) return; steuerung.mouseButtons.RIGHT = m === 'verschieben' ? THREE.MOUSE.PAN : THREE.MOUSE.ROTATE; },
  // für Tests: Material bzw. Sichtbarkeit (samt Vorfahren) von Knoten nach Name/Pfad
  materialProbe(namen) { const r = {}; (namen || []).forEach(n => { const o = modell && findeKnoten(modell, n);
    const m = o && [].concat(o.material)[0]; r[n] = m ? { name: m.name, transparent: m.transparent, opacity: m.opacity,
      depthWrite: m.depthWrite, wireframe: !!m.wireframe } : null; }); return r; },
  sichtProbe(pfade) { return (pfade || []).map(p => { const o = modell && findeKnoten(modell, p); if (!o) return null;
    for (let k = o; k; k = k.parent) { if (!k.visible) return false; if (k === modell) break; } return true; }); },
  kameraRichtung() { return renderer ? kamera.position.clone().sub(steuerung.target).normalize().toArray() : null; },
  // für Tests (EG4): voller Kamera- und Steuerungszustand – nach dem Begehen muss alles wieder wie vorher sein
  orbitInfo() {
    if (!renderer) return null;
    const s = steuerung, d = s._sphericalDelta, p = s._panOffset;
    return { pos: kamera.position.toArray(), ziel: s.target.toArray(), up: kamera.up.toArray(), near: kamera.near,
      far: kamera.far, zoom: kamera.zoom, enabled: s.enabled, state: s.state, zeiger: (s._pointers || []).length,
      rest: d ? Math.abs(d.theta) + Math.abs(d.phi) + (p ? p.length() : 0) + Math.abs((s._scale || 1) - 1) : 0,
      flug: !!flug, rechts: s.mouseButtons.RIGHT, ego: !!(ego && ego.aktiv()), tasten: [...orbitGedrueckt] };
  },
  // für Tests (KW1): W A S D in der normalen Ansicht – Taste halten/lösen, Zeit vorrücken
  orbitTaste(code, an) { const t = ORBIT_TASTEN[code] || code; if (an) orbitGedrueckt.add(t); else orbitGedrueckt.delete(t); return [...orbitGedrueckt]; },
  orbitSchritt(sek) { const n = Math.max(1, Math.ceil(sek / 0.05)); for (let i = 0; i < n; i++) orbitFahren(sek / n); steuerung.update(); return api.orbitInfo(); },
  orbitTempo() { return orbitGroesse() * ORBIT_TEMPO; },
};
// Modus „Bewegung“ (Gelenke, Clips, Skelett, Durchdringung) – eigene Datei bewegung.js
const bew = renderer ? erstelleBewegung({ szene, holeModell: () => modell, sende }) : null;
if (bew) { bew.api._rotNeu = () => modusAnwenden(); Object.assign(api, bew.api); }
const bewHelfer = szene.children.filter(o => o.name === 'bewegung_helfer');
// Zustände (Ruhe, ausgefahren …) – eigene Datei zustaende.js
const zust = renderer ? erstelleZustaende({ sende }) : null;
if (zust) Object.assign(api, zust.api);
// Prüfstand (Schadenszustände, Kollisionsboxen, Bruchstücke) – eigene Datei pruefstand.js
const pst = renderer ? erstellePruefstand({ holeModell: () => modell, istKollision, neuFaerben: () => modusAnwenden() }) : null;
if (pst) Object.assign(api, pst.api);
// Ego-Kamera (Augenhöhe 1,7 m, WASD + Maus, Esc = zurück) – eigene Datei ego.js
const ego = renderer ? erstelleEgo({ kamera, steuerung, element: renderer.domElement, holeModell: () => modell, sende,
  istKollision, istAusgeblendet, istGlas, kollisionZeigen: an => { kollisionSichtbar = !!an; kollisionAnwenden(); },
  kollisionSichtbar: () => kollisionSichtbar, szene, beruhigen: orbitBeruhigen, einpassen: () => { if (modell) einpassen(); },
  rechtsVerschiebt: () => steuerung.mouseButtons.RIGHT === THREE.MOUSE.PAN }) : null;
if (ego) Object.assign(api, ego.api);
window.viewer = api;
window.viewerKollision = kollision;            // für Tests: die reine Kollisionsrechnung (kollision.js)

// ---------- Ansichtswürfel (wie in CAD-Programmen): Klick auf eine Seite = Ansicht von dort ----------
// Projektkonvention (wie Godot): vorne = −Z, oben = +Y, rechts = +X (die rechte Seite des Modells, wenn es nach vorne schaut).
// RICHTUNG = Blickrichtung vom Modell zur Kamera: „vorne“ heißt, die Kamera steht vor dem Modell (bei −Z).
const RICHTUNG = { vorne: [0, 0, -1], hinten: [0, 0, 1], rechts: [1, 0, 0], links: [-1, 0, 0],
  oben: [0, 1, -0.001], unten: [0, -1, -0.001], iso: [1, 0.8, -1] };   // oben/unten: vorne liegt im Bild unten
const FLAECHEN = [['Rechts', 'rechts'], ['Links', 'links'], ['Oben', 'oben'], ['Unten', 'unten'], ['Hinten', 'hinten'], ['Vorne', 'vorne']];  // Reihenfolge der Box-Seiten +x −x +y −y +z −z
window.viewerKonvention = { RICHTUNG, FLAECHEN };     // für Tests: Würfelbeschriftung und Ansichten müssen zusammenpassen
const wuerfelSzene = new THREE.Scene();
const wuerfelKamera = new THREE.PerspectiveCamera(32, 1, 0.1, 20);
let wuerfelFlaechen = [], wuerfelHover = -1;
const WUERFEL_PX = 112;
function beschriftung(text, hell) {
  const c = document.createElement('canvas'); c.width = c.height = 128; const g = c.getContext('2d');
  g.fillStyle = hell ? '#ff8a2a' : '#1d1740'; g.fillRect(0, 0, 128, 128);
  g.strokeStyle = '#00f0ff'; g.lineWidth = 6; g.strokeRect(3, 3, 122, 122);
  g.fillStyle = hell ? '#140a02' : '#e9e6ff'; g.font = 'bold 27px sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(text, 64, 66);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t;
}
function achsenBeschriftung(t, farbe) {
  const c = document.createElement('canvas'); c.width = c.height = 64; const g = c.getContext('2d');
  g.fillStyle = farbe; g.font = 'bold 44px sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(t, 32, 34);
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), depthTest: false })); sp.scale.setScalar(0.42); return sp;
}
function wuerfelBauen() {
  const mats = FLAECHEN.map(([t]) => new THREE.MeshBasicMaterial({ map: beschriftung(t, false) }));
  const box = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), mats); wuerfelSzene.add(box);
  wuerfelFlaechen = FLAECHEN.map(([t], i) => ({ name: FLAECHEN[i][1], mat: mats[i], normal: beschriftung(t, false), hell: beschriftung(t, true) }));
  // Achsen X rot, Y grün, Z blau – ab der Ecke hinten-links-unten
  const ecke = new THREE.Vector3(-0.5, -0.5, -0.5);
  [[[1, 0, 0], 0xff4d4d, 'X'], [[0, 1, 0], 0x4dff88, 'Y'], [[0, 0, 1], 0x4d8dff, 'Z']].forEach(([d, farbe, name]) => {
    const ende = ecke.clone().add(new THREE.Vector3(...d).multiplyScalar(1.45));
    const l = new THREE.Line(new THREE.BufferGeometry().setFromPoints([ecke, ende]), new THREE.LineBasicMaterial({ color: farbe, depthTest: false }));
    l.renderOrder = 2; wuerfelSzene.add(l);
    const sp = achsenBeschriftung(name, '#' + farbe.toString(16).padStart(6, '0')); sp.position.copy(ende.clone().add(new THREE.Vector3(...d).multiplyScalar(0.18))); wuerfelSzene.add(sp);
  });
}
const wuerfelDiv = document.getElementById('wuerfel');
function wuerfelTreffer(e) {
  const r = wuerfelDiv.getBoundingClientRect();
  const nd = new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
  const st = new THREE.Raycaster(); st.setFromCamera(nd, wuerfelKamera);
  const t = st.intersectObjects(wuerfelSzene.children.filter(o => o.isMesh), false);
  return t.length ? Math.floor(t[0].faceIndex / 2) : -1;
}
function wuerfelHoverSetzen(i) {
  if (i === wuerfelHover) return;
  if (wuerfelHover >= 0) wuerfelFlaechen[wuerfelHover].mat.map = wuerfelFlaechen[wuerfelHover].normal;
  if (i >= 0) wuerfelFlaechen[i].mat.map = wuerfelFlaechen[i].hell;
  wuerfelHover = i; wuerfelFlaechen.forEach(f => f.mat.needsUpdate = true);
  wuerfelDiv.style.cursor = i >= 0 ? 'pointer' : 'grab';
}
// sanfter Kamerawechsel (kurz, damit man sieht, was sich ändert)
let flug = null;
// Hülle für Kamera und Boden: bei Modellen mit Zuständen über alle Zustände (ausgefahren passt dann auch ins Bild)
function gesamtBox(obj) { return zust ? zust.huelle('a', obj, sichtBox) : sichtBox(obj); }
function zuAnsicht(name) {
  const rd = RICHTUNG[name]; if (!rd) return;
  const box = gesamtBox(modell);
  const mitte = box.getCenter(new THREE.Vector3()), gr = box.getSize(new THREE.Vector3());
  const abstand = (gr.length() / 2 || 1) / Math.sin(THREE.MathUtils.degToRad(kamera.fov / 2)) * 1.05;
  const dir = new THREE.Vector3(...rd).normalize();
  fliegeZu(mitte, mitte.clone().addScaledVector(dir, abstand));
  sende('ansichtGewaehlt', name);
}
function einpassenAnimiert() {
  const box = sichtBox(modell);
  const mitte = box.getCenter(new THREE.Vector3()), gr = box.getSize(new THREE.Vector3());
  const abstand = (gr.length() / 2 || 1) / Math.sin(THREE.MathUtils.degToRad(kamera.fov / 2)) * 1.05;
  const dir = kamera.position.clone().sub(steuerung.target).normalize();
  fliegeZu(mitte, mitte.clone().addScaledVector(dir, abstand));
  sende('ansichtGewaehlt', 'einpassen');
}
// EG4: Orbit-Steuerung zur Ruhe bringen – laufenden Kameraflug abschließen, Dreh-/Zoom-/Schiebe-Schwung (Damping) verwerfen,
// hängende Zeiger lösen. Sonst friert der Schwung während des Begehens ein und dreht die Kamera nach dem Ausstieg weiter
// (bei Schwung nach oben bis in die Draufsicht, wo waagerechtes Ziehen das Bild nur noch um sich selbst dreht).
function orbitBeruhigen() {
  if (!steuerung) return;
  if (flug) { flug.t0 = -1e9; flugSchritt(); }
  const s = steuerung;
  if (s._sphericalDelta) s._sphericalDelta.set(0, 0, 0);
  if (s._panOffset) s._panOffset.set(0, 0, 0);
  if (typeof s._scale === 'number') s._scale = 1;
  if (s._pointers && s._pointers.length) {
    const doc = s.domElement.ownerDocument;
    s._pointers.forEach(id => { try { s.domElement.releasePointerCapture(id); } catch (e) { /* schon frei */ } });
    s._pointers.length = 0;
    doc.removeEventListener('pointermove', s._onPointerMove); doc.removeEventListener('pointerup', s._onPointerUp);
  }
  s.state = -1;                                   // _STATE.NONE
}
// ---------- KW1: W A S D in der normalen Ansicht – Kamera samt Ziel waagerecht schieben ----------
// Vor/zurück/links/rechts relativ zur Blickrichtung, Tempo nach Modellgröße (Umschalt = 3× schneller). Nur, wenn die
// 3D-Ansicht den Tastaturfokus hat (die Tasten kommen dann hier an) und nicht in einem Eingabefeld; beim Begehen läuft ego.js.
const ORBIT_TASTEN = { KeyW: 'vor', KeyS: 'zurueck', KeyA: 'links', KeyD: 'rechts', ShiftLeft: 'schnell', ShiftRight: 'schnell' };
const orbitGedrueckt = new Set();
const ORBIT_TEMPO = 0.6;              // Modellgrößen je Sekunde
function orbitGroesse() {
  if (!modell) return 1;
  const g = gesamtBox(modell).getSize(new THREE.Vector3());
  return Math.max(g.x, g.y, g.z, 0.2);
}
function istEingabe(el) {
  return !!(el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName || '')));
}
// Waagerechte Blickrichtung (von oben gesehen: „nach oben im Bild“), Rechts-Richtung dazu
function orbitAchsen() {
  const v = steuerung.target.clone().sub(kamera.position); v.y = 0;
  if (v.lengthSq() < 1e-10) {          // genau senkrecht (Draufsicht): Bild-oben der Kamera
    v.set(0, 1, 0).applyQuaternion(kamera.quaternion); v.y = 0;
    if (v.lengthSq() < 1e-10) v.set(0, 0, 1);
  }
  v.normalize();
  return { vor: v, rechts: new THREE.Vector3(-v.z, 0, v.x) };
}
function orbitFahren(dt) {
  if (!steuerung || !dt || !orbitGedrueckt.size || (ego && ego.aktiv())) return false;
  let v = 0, r = 0;
  if (orbitGedrueckt.has('vor')) v += 1;
  if (orbitGedrueckt.has('zurueck')) v -= 1;
  if (orbitGedrueckt.has('rechts')) r += 1;
  if (orbitGedrueckt.has('links')) r -= 1;
  if (!v && !r) return false;
  const a = orbitAchsen();
  const weg = a.vor.multiplyScalar(v).add(a.rechts.multiplyScalar(r)).normalize()
    .multiplyScalar(orbitGroesse() * ORBIT_TEMPO * (orbitGedrueckt.has('schnell') ? 3 : 1) * dt);
  flug = null;
  kamera.position.add(weg); steuerung.target.add(weg);
  return true;
}
window.addEventListener('keydown', e => {
  if (!renderer || (ego && ego.aktiv()) || e.ctrlKey || e.altKey || e.metaKey || istEingabe(e.target)) return;
  const t = ORBIT_TASTEN[e.code]; if (!t) return;
  orbitGedrueckt.add(t);
  if (t !== 'schnell') e.preventDefault();
});
window.addEventListener('keyup', e => { const t = ORBIT_TASTEN[e.code]; if (t) orbitGedrueckt.delete(t); });
window.addEventListener('blur', () => orbitGedrueckt.clear());

function fliegeZu(ziel, pos) {
  if (ego && ego.aktiv()) ego.stopp();            // Ansichtswürfel/Einpassen führen zurück zur Orbit-Kamera
  const von = { pos: kamera.position.clone(), ziel: steuerung.target.clone() };
  flug = { von, nach: { pos, ziel }, t0: performance.now(), dauer: 320 };
}
function flugSchritt() {
  if (!flug) return;
  const k = Math.min((performance.now() - flug.t0) / flug.dauer, 1), e = 1 - Math.pow(1 - k, 3);
  // Richtung über Kugelbahn mischen, damit die Kamera nicht durchs Modell fährt
  const vd = flug.von.pos.clone().sub(flug.von.ziel), nd = flug.nach.pos.clone().sub(flug.nach.ziel);
  const dir = vd.clone().normalize().lerp(nd.clone().normalize(), e).normalize();
  const dist = vd.length() + (nd.length() - vd.length()) * e;
  steuerung.target.lerpVectors(flug.von.ziel, flug.nach.ziel, e);
  kamera.position.copy(steuerung.target).addScaledVector(dir, dist);
  if (k >= 1) flug = null;
}
if (renderer) {
  wuerfelBauen();
  let zieht = null;
  wuerfelDiv.addEventListener('pointermove', e => {
    if (zieht) {          // am Würfel ziehen dreht das Modell
      const dx = e.clientX - zieht.x, dy = e.clientY - zieht.y; zieht.x = e.clientX; zieht.y = e.clientY; zieht.bewegt += Math.abs(dx) + Math.abs(dy);
      const off = kamera.position.clone().sub(steuerung.target), sph = new THREE.Spherical().setFromVector3(off);
      sph.theta -= dx * 0.012; sph.phi = Math.min(Math.max(sph.phi - dy * 0.012, 0.02), Math.PI - 0.02);
      kamera.position.copy(steuerung.target).add(off.setFromSpherical(sph)); flug = null; return;
    }
    wuerfelHoverSetzen(wuerfelTreffer(e));
  });
  wuerfelDiv.addEventListener('pointerleave', () => { if (!zieht) wuerfelHoverSetzen(-1); });
  wuerfelDiv.addEventListener('pointerdown', e => { zieht = { x: e.clientX, y: e.clientY, bewegt: 0 }; wuerfelDiv.setPointerCapture && e.pointerId !== undefined && wuerfelDiv.setPointerCapture(e.pointerId); e.stopPropagation(); });
  wuerfelDiv.addEventListener('pointerup', e => {
    const z = zieht; zieht = null;
    if (!z || z.bewegt > 6 || !modell) return;
    const i = wuerfelTreffer(e); if (i >= 0) zuAnsicht(wuerfelFlaechen[i].name);
  });
  wuerfelDiv.addEventListener('contextmenu', e => e.preventDefault());
  wuerfelDiv.addEventListener('wheel', e => e.stopPropagation());
  document.querySelectorAll('#ansichtsknoepfe button').forEach(b => b.addEventListener('click', () => {
    if (!modell) return; b.dataset.a === 'einpassen' ? einpassenAnimiert() : zuAnsicht(b.dataset.a);
  }));
}
document.addEventListener('contextmenu', e => e.preventDefault());

// ---------- Klick = Markierung (nur wenn nicht gezogen) ----------
let runter = null;
if (renderer) {
  renderer.domElement.addEventListener('pointerdown', e => { runter = [e.clientX, e.clientY]; });
  renderer.domElement.addEventListener('pointerup', e => {
    if (!runter || !(markModus || waehlModus) || !modell || e.button !== 0) return;
    if (Math.hypot(e.clientX - runter[0], e.clientY - runter[1]) > 4) return;
    const r = renderer.domElement.getBoundingClientRect();
    const b = bereichA(r.width);                 // im Vergleich: nur die linke Seite (gezeigte Version) ist markierbar
    const x = e.clientX - r.left;
    if (x > b.breite) return;
    const nd = new THREE.Vector2((x / b.breite) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    strahl.setFromCamera(nd, kamera);
    const t = posierteTreffer(strahl, modell).filter(h => !h.object.userData.istKollision && !istGlas(h.object));  // CL1: in jeder Pose
    if (!t.length) return;
    if (waehlModus) { sende('flaecheGewaehlt', JSON.stringify({ punkt: t[0].point.toArray() })); return; }
    sende('markiert', JSON.stringify({ punkt: t[0].point.toArray(),
      kamera: { pos: kamera.position.toArray(), ziel: steuerung.target.toArray(), ...(ego && ego.aktiv() ? { ego: true } : {}) } }));
  });
}

// Vergleich: Breite des linken Ausschnitts (Kamera-Seitenverhältnis gilt für beide Hälften)
function bereichA(w) { return { breite: vergleichAktiv() && vergleich.art === 'nebeneinander' ? w / 2 : w }; }
function vergleichAktiv() { return vergleich.art !== 'aus' && !!vmodell && !!modell; }
function vergleichAnzeigen() {
  const a = document.getElementById('vgl_a'), b = document.getElementById('vgl_b'), l = document.getElementById('wisch');
  const an = vergleichAktiv();
  [a, b].forEach((el, i) => { el.style.display = an ? 'block' : 'none'; el.textContent = vergleich.namen[i]; });
  l.style.display = an ? 'block' : 'none';
  if (!an) return;
  const x = vergleich.art === 'nebeneinander' ? 50 : vergleich.teil * 100;
  l.style.left = x + '%'; l.className = vergleich.art;
  b.style.left = 'calc(' + x + '% + 14px)';
}
function einpassenVergleich() { if (vmodell && !modell) { modell = vmodell; einpassen(); modell = null; } }
function seitenverhaeltnis(w, h) {
  const a = bereichA(w).breite / Math.max(h, 1);
  if (Math.abs(kamera.aspect - a) > 1e-4) { kamera.aspect = a; kamera.updateProjectionMatrix(); }
}
// Ein Bild zeichnen: normal das ganze Feld, im Vergleich zwei Ausschnitte mit derselben Kamera
function zeichnen() {
  const w = window.innerWidth, h = window.innerHeight;
  seitenverhaeltnis(w, h);
  renderer.setScissorTest(false); renderer.setViewport(0, 0, w, h); renderer.autoClear = true;
  if (!vergleichAktiv()) {
    if (vmodell) vmodell.visible = false;
    renderer.render(szene, kamera);
    return;
  }
  const neben = vergleich.art === 'nebeneinander';
  const trenn = Math.round(neben ? w / 2 : w * vergleich.teil);
  renderer.setScissorTest(true);
  // links: die gezeigte Version
  modell.visible = true; vmodell.visible = false;
  if (neben) renderer.setViewport(0, 0, trenn, h);
  renderer.setScissor(0, 0, trenn, h); renderer.render(szene, kamera);
  // rechts: die Vergleichsversion (gleiche Kamera)
  modell.visible = false; vmodell.visible = true;
  if (neben) renderer.setViewport(trenn, 0, w - trenn, h);
  renderer.setScissor(trenn, 0, w - trenn, h); renderer.render(szene, kamera);
  modell.visible = true; vmodell.visible = false;
  renderer.setScissorTest(false); renderer.setViewport(0, 0, w, h);
}

let uhrZuletzt = performance.now();
const uhrDelta = () => { const j = performance.now(), d = Math.min((j - uhrZuletzt) / 1000, 0.1); uhrZuletzt = j; return d; };
function schleife() {
  requestAnimationFrame(schleife);
  if (!renderer) return;
  const dt = uhrDelta();
  if (ego && ego.aktiv()) ego.schritt(dt);
  else { orbitFahren(dt); flugSchritt(); steuerung.update(); }
  if (bew) { bew.schritt(dt); bew.ausrichten(kamera); }
  if (zust) zust.schritt(dt);
  if (ego) ego.anzeigeAktualisieren();                           // Prüfkörper (Taste K) folgen Türen/Clips
  const w = window.innerWidth, h = window.innerHeight;
  zeichnen();
  // kleiner Ansichtswürfel oben rechts: dreht sich mit der Hauptkamera
  const r = wuerfelDiv.getBoundingClientRect();
  if (r.width > 0) {
    wuerfelKamera.position.copy(kamera.position).sub(steuerung.target).normalize().multiplyScalar(3.6);
    wuerfelKamera.up.copy(kamera.up); wuerfelKamera.lookAt(0, 0, 0);
    renderer.setScissorTest(true); renderer.setViewport(r.left, h - r.bottom, r.width, r.height); renderer.setScissor(r.left, h - r.bottom, r.width, r.height);
    renderer.autoClear = false; renderer.clearDepth(); renderer.render(wuerfelSzene, wuerfelKamera);
    renderer.setScissorTest(false); renderer.setViewport(0, 0, w, h); renderer.autoClear = true;
  }
  const bw = bereichA(w).breite, grenze = vergleichAktiv() ? (vergleich.art === 'nebeneinander' ? bw : w * vergleich.teil) : w;
  [...marken, ...(zielMarke ? [zielMarke] : [])].forEach(m => { const p = m.punkt.clone().project(kamera);
    const x = (p.x + 1) / 2 * bw;
    const sichtbar = p.z < 1 && x <= grenze; m.el.style.display = sichtbar ? 'flex' : 'none';   // Markierungen gehören zur linken (gezeigten) Version
    m.el.style.left = x + 'px'; m.el.style.top = ((1 - p.y) / 2 * h) + 'px'; });
}

vorbereitet().then(() => {
  if (!renderer) { meldung('WebGL ist nicht verfügbar.'); sende('kein_webgl'); return; }
  groesse(); schleife(); sende('bereit');
});
