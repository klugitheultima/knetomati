// Knet-O-MatI 3D-Ansicht, Modus „Bewegung“: Gelenke stellen, Drehpunkte/Achsen/Grenzbereiche zeigen,
// Animations-Clips abspielen, Skelett einblenden, berührende Teile rot markieren.
// Die Gelenkliste kommt aus Python (core/dienste/gelenke.py); hier wird nur angezeigt und bewegt.
import * as THREE from 'three';

const FARBE = { x: 0xff4d4d, y: 0x4dff88, z: 0x4d8dff, frei: 0x00f0ff, faecher: 0x00f0ff, grenze: 0xff2bd6,
  zeiger: 0xff8a2a, punkt: 0xf6f2ff, rot: 0xff3b3b };
const sauber = n => THREE.PropertyBinding.sanitizeNodeName(n || '');
const grad = THREE.MathUtils.degToRad;

function hilfsMat(farbe, deckkraft = 1, linie = false) {
  const p = { color: farbe, transparent: true, opacity: deckkraft, depthTest: false, depthWrite: false, fog: false };
  return linie ? new THREE.LineBasicMaterial(p) : new THREE.MeshBasicMaterial({ ...p, side: THREE.DoubleSide });
}
function achsFarbe(a) {
  const v = new THREE.Vector3(...a).normalize();
  if (Math.abs(Math.abs(v.x) - 1) < 1e-3) return FARBE.x;
  if (Math.abs(Math.abs(v.y) - 1) < 1e-3) return FARBE.y;
  if (Math.abs(Math.abs(v.z) - 1) < 1e-3) return FARBE.z;
  return FARBE.frei;
}
// Knoten im geladenen Modell finden: Name (wie in der Datei oder von three.js bereinigt) oder Pfad „A/B/C“ – bei
// doppelten Namen hängt der GLTFLoader „_1“, „_2“ … an, darum zählt im Pfad auch „Name_<Zahl>“.
export function findeKnoten(modell, name) {
  if (!modell || !name) return null;
  if (String(name).includes('/')) {
    let stufe = [modell];
    for (const teil of String(name).split('/').filter(Boolean)) {
      const s = sauber(teil), muster = new RegExp('^' + s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '_\\d+$');
      const naechste = [];
      const suche = o => o.children.forEach(c => {
        if (c.name === s || c.name === teil || muster.test(c.name)) naechste.push(c);
        else if (!c.name && c.children.length) suche(c);           // namenlose Hüllgruppen überspringen
      });
      stufe.forEach(suche);
      if (!naechste.length) return null;
      stufe = naechste;
    }
    return stufe[0] || null;
  }
  const s = sauber(name); let tr = null;
  modell.traverse(o => { if (!tr && (o.name === s || o.name === name)) tr = o; });
  return tr;
}
// Treffer auf die Stellung, die man gerade sieht (CL1): three.js prüft geskinnte Netze erst gegen ihre Hüllbox/-kugel –
// und die stammen aus der Ruhe-/Bindepose (beim Laden bzw. ersten Strahl einmal berechnet). In einer anderen Pose
// (liegen, Arm gehoben, Laufschritt) fiel der Strahl dadurch an allem vorbei, was außerhalb der Ruhe-Hülle liegt.
// Hier: Knochen und Hüllen für den Strahl auf die aktuelle Pose bringen, danach die alten Hüllen zurück (Einpassen
// der Kamera bleibt wie gehabt).
export function posierteTreffer(strahl, modell) {
  if (!modell) return [];
  const gemerkt = [];
  modell.updateWorldMatrix(true, true);
  modell.traverse(o => {
    if (!o.isSkinnedMesh) return;
    if (o.skeleton) o.skeleton.update();
    gemerkt.push([o, o.boundingBox, o.boundingSphere]);
    o.boundingBox = null; o.boundingSphere = null;
    o.computeBoundingBox(); o.computeBoundingSphere();
  });
  try { return strahl.intersectObject(modell, true); }
  finally { gemerkt.forEach(([o, box, kugel]) => { o.boundingBox = box; o.boundingSphere = kugel; }); }
}
function linie(punkte, mat) {
  const l = new THREE.Line(new THREE.BufferGeometry().setFromPoints(punkte), mat); l.renderOrder = 11; return l;
}

export function erstelleBewegung({ szene, holeModell, sende }) {
  const helfer = new THREE.Group(); helfer.name = 'bewegung_helfer'; szene.add(helfer);
  const marken = new THREE.Group(); szene.add(marken);
  const rotMat = new THREE.MeshStandardMaterial({ color: FARBE.rot, emissive: 0x7a0000, roughness: 0.6, transparent: true, opacity: 0.72 });
  let gelenke = new Map();            // name -> Eintrag
  let ruhe = new Map();               // Object3D -> {p, q, s} (Stellung wie in der Datei)
  let clips = [], mixer = null, aktion = null, tempo = 1, letzterStand = 0;
  let schleife = true;                // Clip in Schleife (Prüfstand, Clip-Leiste: dieselbe Einstellung) oder einmal mit Halt am Ende
  let gewaehlt = null, helferAn = true, skelett = null, fahrt = null;
  const rot = new Set();
  let an = false;

  function ruheMerken(modell) {
    ruhe = new Map();
    if (!modell) return;
    modell.traverse(o => ruhe.set(o, { p: o.position.clone(), q: o.quaternion.clone(), s: o.scale.clone() }));
  }
  function ruheHerstellen() {
    ruhe.forEach((r, o) => { o.position.copy(r.p); o.quaternion.copy(r.q); o.scale.copy(r.s); });
  }
  const finde = findeKnoten;

  // ---------- Gelenke anlegen ----------
  function groesse(obj) {
    const b = new THREE.Box3();
    obj.traverse(o => { if (o.isMesh && !o.userData.istKollision) b.expandByObject(o); });
    return b;
  }
  function anlegen(liste) {
    entfernen();
    const modell = holeModell(); if (!modell) return { angelegt: 0, fehlt: (liste || []).map(g => g.name) };
    modell.updateWorldMatrix(true, true);
    const gesamt = groesse(modell), gs = gesamt.isEmpty() ? 1 : gesamt.getSize(new THREE.Vector3()).length();
    const fehlt = [];
    (liste || []).forEach(g => {
      const obj = finde(modell, g.knoten);
      if (!obj) { fehlt.push(g.name); return; }
      const eltern = obj.parent || modell;
      const inv = eltern.matrixWorld.clone().invert();
      const knochen = g.art === 'knochen';
      const achseW = new THREE.Vector3(...(g.achse || [1, 0, 0])).normalize();
      const punktW = g.punkt ? new THREE.Vector3(...g.punkt) : obj.getWorldPosition(new THREE.Vector3());
      const e = { g, obj, eltern, knochen, wert: 0, grenzen: g.grenzen ? [...g.grenzen] : null,
        L0: obj.matrix.clone(), q0: obj.quaternion.clone(),
        achseP: achseW.clone().transformDirection(inv), punktP: punktW.clone().applyMatrix4(inv), helfer: null };
      // Bezugsrichtung des Fächers: vom Drehpunkt zur Mitte des bewegten Teils (in der Ebene senkrecht zur Achse)
      const b = groesse(obj);
      const mitteW = b.isEmpty() ? punktW.clone().add(new THREE.Vector3(0, 0, -1)) : b.getCenter(new THREE.Vector3());
      const teilGr = b.isEmpty() ? gs * 0.1 : b.getSize(new THREE.Vector3()).length();
      e.radius = Math.min(Math.max(teilGr * 0.4, gs * 0.06), gs * 0.22);
      let u = mitteW.applyMatrix4(inv).sub(e.punktP);
      u.addScaledVector(e.achseP, -u.dot(e.achseP));
      if (u.lengthSq() < 1e-8) { u = new THREE.Vector3(1, 0, 0).cross(e.achseP); if (u.lengthSq() < 1e-8) u = new THREE.Vector3(0, 0, 1).cross(e.achseP); }
      e.u = u.normalize(); e.v = e.achseP.clone().cross(e.u).normalize();
      gelenke.set(g.name, e);
      if (!knochen) helferBauen(e);
    });
    an = true;
    sichtAnwenden();
    return { angelegt: gelenke.size, fehlt };
  }

  function richtung(e, w) {              // Zeigerrichtung bei Winkel w (Grad), Elternkoordinaten
    const a = grad(w);
    return e.u.clone().multiplyScalar(Math.cos(a)).addScaledVector(e.v, Math.sin(a));
  }
  function helferBauen(e) {
    if (e.helfer) { helfer.remove(e.helfer); e.helfer.traverse(o => o.geometry && o.geometry.dispose()); }
    const h = new THREE.Group(); h.matrixAutoUpdate = false; h.userData.gelenk = e.g.name;
    const r = e.radius, p = e.punktP, a = e.achseP;
    const kugel = new THREE.Mesh(new THREE.SphereGeometry(r * 0.055, 16, 12), hilfsMat(FARBE.punkt, 0.95));
    kugel.position.copy(p); kugel.renderOrder = 12; h.add(kugel);
    const af = achsFarbe(e.g.achse || [0, 1, 0]);
    const achse = linie([p.clone().addScaledVector(a, -r * 0.8), p.clone().addScaledVector(a, r * 0.8)], hilfsMat(af, 0.95, true));
    h.add(achse);
    const spitze = new THREE.Mesh(new THREE.ConeGeometry(r * 0.05, r * 0.16, 12), hilfsMat(af, 0.95));
    spitze.position.copy(p).addScaledVector(a, r * 0.8); spitze.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), a); spitze.renderOrder = 12;
    h.add(spitze);
    if (e.g.art === 'schiene') {
      const [lo, hi] = e.grenzen || [0, 1];
      h.add(linie([p.clone().addScaledVector(a, lo), p.clone().addScaledVector(a, hi)], hilfsMat(FARBE.faecher, 0.9, true)));
      [lo, hi].forEach(x => { const k = new THREE.Mesh(new THREE.SphereGeometry(r * 0.04, 10, 8), hilfsMat(FARBE.grenze, 0.95)); k.position.copy(p).addScaledVector(a, x); k.renderOrder = 12; h.add(k); });
      e.zeiger = new THREE.Mesh(new THREE.SphereGeometry(r * 0.06, 12, 10), hilfsMat(FARBE.zeiger, 1)); e.zeiger.renderOrder = 13; h.add(e.zeiger);
    } else {
      const [lo, hi] = e.grenzen || [-180, 180];
      const n = Math.max(8, Math.ceil(Math.abs(hi - lo) / 3));
      const pos = [p.x, p.y, p.z], idx = [];
      for (let i = 0; i <= n; i++) { const d = richtung(e, lo + (hi - lo) * i / n); pos.push(p.x + d.x * r, p.y + d.y * r, p.z + d.z * r); if (i) idx.push(0, i, i + 1); }
      const geo = new THREE.BufferGeometry(); geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)); geo.setIndex(idx);
      const faecher = new THREE.Mesh(geo, hilfsMat(FARBE.faecher, 0.16)); faecher.renderOrder = 10; h.add(faecher); e.faecher = faecher;
      const bogen = []; for (let i = 0; i <= n; i++) bogen.push(p.clone().addScaledVector(richtung(e, lo + (hi - lo) * i / n), r));
      e.bogen = linie(bogen, hilfsMat(FARBE.faecher, 0.85, true)); h.add(e.bogen);
      if (e.grenzen) [lo, hi].forEach(w => h.add(linie([p, p.clone().addScaledVector(richtung(e, w), r * 1.08)], hilfsMat(FARBE.grenze, 0.95, true))));
      e.zeiger = linie([p, p.clone().addScaledVector(richtung(e, 0), r * 1.15)], hilfsMat(FARBE.zeiger, 1, true)); e.zeiger.renderOrder = 13; h.add(e.zeiger);
    }
    e.helfer = h; helfer.add(h); zeigerStellen(e);
  }
  function zeigerStellen(e) {
    if (!e.zeiger) return;
    if (e.g.art === 'schiene') { e.zeiger.position.copy(e.punktP).addScaledVector(e.achseP, e.wert); return; }
    const d = richtung(e, e.wert), p = e.punktP;
    e.zeiger.geometry.setFromPoints([p, p.clone().addScaledVector(d, e.radius * 1.15)]);
  }
  function sichtAnwenden() {
    gelenke.forEach(e => {
      if (!e.helfer) return;
      e.helfer.visible = an && helferAn;
      [e.faecher, e.bogen].forEach(o => { if (o) o.visible = !aktion; });   // im Clip nur Drehpunkte und Achsen (sonst zu voll)
      const hell = !gewaehlt || gewaehlt === e.g.name;
      e.helfer.traverse(o => { if (o.material) { o.material.userData.basis ??= o.material.opacity; o.material.opacity = hell ? o.material.userData.basis * (gewaehlt ? 1.6 : 1) : o.material.userData.basis * 0.2; } });
    });
  }

  // ---------- Stellen ----------
  function stellen(name, wert) {
    const e = gelenke.get(name); if (!e) return false;
    e.wert = +wert || 0;
    if (e.knochen) {                    // Knochen: um die eigene X-Achse beugen
      e.obj.quaternion.copy(e.q0).multiply(new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(1, 0, 0), grad(e.wert)));
    } else {
      const M = new THREE.Matrix4();
      if (e.g.art === 'schiene') M.makeTranslation(e.achseP.x * e.wert, e.achseP.y * e.wert, e.achseP.z * e.wert);
      else {
        const T = new THREE.Matrix4().makeTranslation(e.punktP.x, e.punktP.y, e.punktP.z);
        const R = new THREE.Matrix4().makeRotationAxis(e.achseP, grad(e.wert));
        const Ti = new THREE.Matrix4().makeTranslation(-e.punktP.x, -e.punktP.y, -e.punktP.z);
        M.multiplyMatrices(T, R).multiply(Ti);
      }
      M.multiply(e.L0);
      M.decompose(e.obj.position, e.obj.quaternion, e.obj.scale);
    }
    zeigerStellen(e);
    return true;
  }
  function alleZurueck() { gelenke.forEach((e, n) => { e.wert = 0; stellen(n, 0); }); }

  function entfernen() {
    fahrt = null;
    gelenke.forEach(e => { if (e.helfer) helfer.remove(e.helfer); });
    if (gelenke.size) ruheHerstellen();
    gelenke = new Map(); gewaehlt = null; an = false;
  }

  // ---------- Bereich abfahren ----------
  function fahrtWert(e, k) {           // 0 → min → max → 0
    const [lo, hi] = e.grenzen || (e.g.art === 'schiene' ? [0, 1] : e.knochen ? [-60, 60] : [-180, 180]);
    if (k < 0.25) return lo * (k / 0.25);
    if (k < 0.75) return lo + (hi - lo) * ((k - 0.25) / 0.5);
    return hi * (1 - (k - 0.75) / 0.25);
  }

  // ---------- Rot markieren ----------
  function rotAnwenden(originale) {
    const modell = holeModell(); if (!modell) return;
    modell.traverse(o => {
      if (!o.isMesh || o.userData.istKollision) return;
      // nur das eigene Teil färben, nicht angehängte Kinderteile: hoch bis zum ersten Knoten, der ein Teil ist
      let k = o, treffer = false;
      while (k && k !== modell.parent) {
        if (rot.has(k.name)) { treffer = true; break; }
        const kn = k.userData && k.userData.knetomati;
        if (kn && (kn.teil || kn.gelenk_fuer)) break;
        k = k.parent;
      }
      if (!originale.has(o)) originale.set(o, o.material);
      o.userData.rot = treffer;
      if (treffer) o.material = rotMat;
    });
  }

  function schritt(dt) {
    if (mixer && aktion) {
      mixer.update(dt);
      const jetzt = performance.now();
      if (jetzt - letzterStand > 120) { letzterStand = jetzt; sende('clipStand', JSON.stringify(clipStand())); }
    }
    if (fahrt) {
      const k = Math.min((performance.now() - fahrt.t0) / fahrt.dauer, 1);
      const name = fahrt.liste[fahrt.i], e = gelenke.get(name);
      if (e) { const w = fahrtWert(e, k); stellen(name, w); if (performance.now() - (fahrt.gesendet || 0) > 60 || k >= 1) { fahrt.gesendet = performance.now(); sende('gelenkWert', name, w); } }
      if (k >= 1) {
        fahrt.i += 1; fahrt.t0 = performance.now();
        if (fahrt.i >= fahrt.liste.length) { fahrt = null; sende('abfahrenFertig'); }
      }
    }
    helfer.children.forEach(h => { const e = gelenke.get(h.userData.gelenk); if (e) { e.eltern.updateWorldMatrix(true, false); h.matrix.copy(e.eltern.matrixWorld); } });
    if (skelett) skelett.visible = true;
  }

  function clipStand(ende = false) {
    if (!aktion) return { name: '', zeit: 0, dauer: 0, laeuft: false, tempo, schleife };
    const c = aktion.getClip();
    const st = { name: c.name, zeit: aktion.time, dauer: c.duration, laeuft: !aktion.paused && aktion.isRunning(), tempo, schleife };
    if (ende) { st.ende = true; st.laeuft = false; st.zeit = c.duration; }
    return st;
  }
  function schleifeAnwenden() {
    if (!aktion) return;
    aktion.setLoop(schleife ? THREE.LoopRepeat : THREE.LoopOnce, schleife ? Infinity : 1);
    aktion.clampWhenFinished = !schleife;
  }
  function neuerMixer(modell) {
    const m = new THREE.AnimationMixer(modell);
    // einmal abgespielt (ohne Schleife): sofort melden – die Clip-Leiste stellt dann den Zustand ein, in dem der Clip endet
    m.addEventListener('finished', e => { if (e.action === aktion) sende('clipStand', JSON.stringify(clipStand(true))); });
    return m;
  }

  const api = {
    bewegungAn(liste) { return anlegen(liste); },
    bewegungAus() { api.clipStopp(); entfernen(); api.skelettZeigen(false); api.teileMarkieren([], []); },
    gelenkSetzen(name, wert) { if (aktion) api.clipStopp(); fahrt = null; return stellen(name, wert); },
    gelenkGrenzen(name, grenzen) { const e = gelenke.get(name); if (!e) return; e.grenzen = grenzen ? [...grenzen] : null; if (!e.knochen) helferBauen(e); sichtAnwenden(); },
    gelenkWaehlen(name) { gewaehlt = name || null; sichtAnwenden(); },
    gelenkeZurueck() { fahrt = null; if (aktion) api.clipStopp(); alleZurueck(); },
    helferZeigen(j) { helferAn = !!j; sichtAnwenden(); },
    abfahren(name, sek = 3) {
      if (aktion) api.clipStopp();
      const liste = name ? [name] : [...gelenke.keys()].filter(n => !gelenke.get(n).knochen);
      fahrt = liste.length ? { liste, i: 0, t0: performance.now(), dauer: Math.max(0.3, +sek || 3) * 1000 } : null;
      return liste.length;
    },
    abfahrenStopp() { fahrt = null; },
    skelettZeigen(j) {
      if (skelett) { szene.remove(skelett); skelett.dispose && skelett.dispose(); skelett = null; }
      const modell = holeModell();
      if (!j || !modell) return false;
      let hat = false; modell.traverse(o => { if (o.isSkinnedMesh) hat = true; });
      if (!hat) return false;
      skelett = new THREE.SkeletonHelper(modell);
      skelett.material.depthTest = false; skelett.material.transparent = true; skelett.material.linewidth = 2; skelett.renderOrder = 14;
      szene.add(skelett); return true;
    },
    clips() { return clips.map(c => ({ name: c.name, dauer: c.duration })); },
    clipSpielen(name) {
      const c = clips.find(x => x.name === name); const modell = holeModell();
      if (!c || !modell) return false;
      fahrt = null;
      if (!mixer) mixer = neuerMixer(modell);
      if (aktion && aktion.getClip() !== c) { mixer.stopAllAction(); ruheHerstellen(); }
      gelenke.forEach(e => { e.wert = 0; zeigerStellen(e); });
      const gleich = aktion && aktion.getClip() === c;
      aktion = mixer.clipAction(c); schleifeAnwenden();
      const amEnde = aktion.time >= c.duration - 1e-4 || !mixer._isActiveAction(aktion);
      if (!gleich || amEnde) aktion.reset().play();      // nach Pause: weiter an derselben Stelle (nicht von vorn)
      aktion.paused = false; mixer.timeScale = tempo; sichtAnwenden();
      sende('clipStand', JSON.stringify(clipStand())); return true;
    },
    clipSchleife(an) { schleife = !!an; schleifeAnwenden(); return schleife; },
    clipPause(p) { if (aktion) aktion.paused = !!p; sende('clipStand', JSON.stringify(clipStand())); },
    clipZeit(t, name) {
      if (name && (!aktion || aktion.getClip().name !== name)) { if (!api.clipSpielen(name)) return; }
      if (!aktion || !mixer) return;
      if (!mixer._isActiveAction(aktion)) aktion.play();
      aktion.time = Math.max(0, Math.min(+t || 0, aktion.getClip().duration)); aktion.paused = true; mixer.update(0); sende('clipStand', JSON.stringify(clipStand())); },
    clipTempo(f) { tempo = Math.max(0.05, Math.min(+f || 1, 8)); if (mixer) mixer.timeScale = tempo; },
    clipStopp() { if (mixer) mixer.stopAllAction(); aktion = null; ruheHerstellen(); sichtAnwenden(); gelenke.forEach((e, n) => stellen(n, e.wert)); sende('clipStand', JSON.stringify(clipStand())); },
    clipInfo() { return clipStand(); },
    // namen: Teile/Knoten rot einfärben; punkte: [[x,y,z], …] Berührstellen
    teileMarkieren(namen, punkte) {
      rot.clear(); (namen || []).forEach(n => { rot.add(sauber(n)); rot.add(n); });
      while (marken.children.length) marken.remove(marken.children[0]);
      const modell = holeModell();
      const gs = modell ? groesse(modell).getSize(new THREE.Vector3()).length() || 1 : 1;
      (punkte || []).forEach(p => {
        const k = new THREE.Mesh(new THREE.SphereGeometry(gs * 0.012, 16, 12), hilfsMat(FARBE.rot, 0.95)); k.position.set(...p); k.renderOrder = 15; marken.add(k);
        const ring = new THREE.Mesh(new THREE.RingGeometry(gs * 0.018, gs * 0.022, 32), hilfsMat(0xffffff, 0.9)); ring.position.set(...p); ring.renderOrder = 15; ring.userData.blick = true; marken.add(ring);
      });
      api._rotNeu && api._rotNeu();
    },
    bewegungInfo() {
      const werte = {}; gelenke.forEach((e, n) => { werte[n] = e.wert; });
      return { an, gelenke: gelenke.size, werte, gewaehlt, clips: api.clips(), clip: clipStand(), skelett: !!skelett,
        rot: [...rot], punkte: marken.children.length / 2, fahrt: !!fahrt };
    },
  };

  return {
    api,
    schritt,
    rotAnwenden,
    ausrichten(kamera) { marken.children.forEach(m => { if (m.userData.blick) m.quaternion.copy(kamera.quaternion); }); },
    geladen(gltf, modell) {
      entfernen();
      if (mixer) mixer.stopAllAction();
      mixer = null; aktion = null; clips = (gltf && gltf.animations) || [];
      rot.clear(); while (marken.children.length) marken.remove(marken.children[0]);
      if (skelett) { szene.remove(skelett); skelett = null; }
      ruheMerken(modell);
      // geskinnte Netze: Hüllkugel stammt aus der Bindepose – beim Abspielen sonst fälschlich weggeschnitten
      if (modell) modell.traverse(o => { if (o.isSkinnedMesh) o.frustumCulled = false; });
    },
  };
}
