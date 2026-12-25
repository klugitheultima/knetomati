// Knet-O-MatI 3D-Ansicht: Ego-Kamera (Augenhöhe 1,7 m), um Modelle wie im Ego-Modus eines Spiels zu begehen.
// WASD/Pfeiltasten laufen (1,5 m/s, mit Umschalt schneller), Maus ziehen (links oder rechts) sieht sich um,
// Esc führt zurück zur Orbit-Kamera. Start vor dem Modell auf der −Z-Seite mit Blick darauf (+Z).
// Kollision (Taste C schaltet auf freies Fliegen um): Der Spieler ist ein Zylinder (Radius 0,3 m, Höhe 1,8 m), gleitet an
// Wänden entlang, fällt auf den Boden und steigt Stufen bis 0,35 m. Hat das Modell Kollisionskörper (Godot-Suffixe
// -colonly/-convcolonly …), prallt man genau an diesen ab – so lassen sich die Boxen prüfen; sonst an der sichtbaren Form.
// Taste K blendet die Kollisionskörper als magentafarbenes Gitter ein. Mit Kollisionskörpern zählt ein kleines Feld
// mögliche Lücken: durch eine sichtbare Wand gelaufen bzw. an etwas Unsichtbarem hängen geblieben.
// EG2: Vorrang haben die Prüfkörper aus den Beilagen der Version (egoPruefkoerper, aus core/dienste/pruefkoerper.py):
// Boxen aus zustaende.json bzw. Wandboxen aus grundriss.json; Boxen mit Knotenbezug und Türflügel folgen ihrem Knoten
// (Clip/Gelenk), begehbare Flächen aus grundriss.json sind Boden. Danach Kollisionsknoten im GLB, zuletzt die sichtbare Form.
import * as THREE from 'three';
import { netzBauen, bewegen, bodenHoehe, eindringen, streckeTrifft } from './kollision.js';
import { findeKnoten } from './bewegung.js';

export const AUGENHOEHE = 1.7;
export const TEMPO = 1.5;            // m/s
export const SCHNELL = 3;            // Faktor mit Umschalt
export const RADIUS = 0.3;           // Spieler-Zylinder
export const HOEHE = 1.8;
const STUFE = 0.35;                  // so hoch darf eine Fläche über den Füßen liegen, um darauf zu treten
const SCHWERE = 9.81;
const DREH = 0.0045;                 // rad je Pixel
const PITCH_MAX = THREE.MathUtils.degToRad(85);
const TASTEN = {
  KeyW: 'vor', ArrowUp: 'vor', KeyS: 'zurueck', ArrowDown: 'zurueck',
  KeyA: 'links', ArrowLeft: 'links', KeyD: 'rechts', ArrowRight: 'rechts',
  ShiftLeft: 'schnell', ShiftRight: 'schnell',
  KeyE: 'hoch', PageUp: 'hoch', KeyQ: 'runter', PageDown: 'runter',      // nur beim freien Fliegen
};

const PK_FARBE = 0xff2bd6;
const EINHEIT = [[-0.5, -0.5, -0.5], [0.5, -0.5, -0.5], [0.5, 0.5, -0.5], [-0.5, 0.5, -0.5],
  [-0.5, -0.5, 0.5], [0.5, -0.5, 0.5], [0.5, 0.5, 0.5], [-0.5, 0.5, 0.5]];
const EINHEIT_IDX = [0, 2, 1, 0, 3, 2, 4, 5, 6, 4, 6, 7, 0, 1, 5, 0, 5, 4, 3, 7, 6, 3, 6, 2, 1, 2, 6, 1, 6, 5, 0, 4, 7, 0, 7, 3];
// Dreiecke eines Quaders (Einheitswürfel × Matrix) in Weltkoordinaten
function quaderDreiecke(matrizen) {
  const t = new Float32Array(matrizen.length * 108), v = new THREE.Vector3();
  matrizen.forEach((m, q) => EINHEIT_IDX.forEach((e, i) => {
    v.fromArray(EINHEIT[e]).applyMatrix4(m); t.set([v.x, v.y, v.z], q * 108 + i * 3);
  }));
  return t;
}
function boxMatrix(b) {
  return new THREE.Matrix4().compose(new THREE.Vector3(...b.mitte),
    new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), +b.drehung_y || 0),
    new THREE.Vector3(...b.groesse.map(g => Math.max(+g || 0, 1e-3))));
}

export function erstelleEgo({ kamera, steuerung, element, holeModell, sende, istKollision, istAusgeblendet,
  istGlas = () => false, kollisionZeigen, kollisionSichtbar, szene = null }) {
  let aktiv = false;
  let yaw = 0, pitch = 0, fuss = 0, boden = 0, fall = 0;
  let kollision = true;              // false = freies Fliegen (durch Wände, ohne Schwerkraft)
  const auge = new THREE.Vector3();
  const gedrueckt = new Set();
  let orbit = null;                  // gemerkte Orbit-Kamera {pos, ziel, near}
  let zieht = null;
  // Kollisionsnetze je three.js-Netz (Weltkoordinaten), neu gebaut, wenn sich die Weltmatrix ändert (Tür geht auf …)
  const cache = new Map();           // mesh -> {elemente, netz}
  let teile = { koerper: [], sicht: [], modell: null };
  const luecken = { durch: 0, haengen: 0, orte: [] };
  let haengtSeit = 0, letzteDurch = null;
  const ui = { status: document.getElementById('ego_status'), luecke: document.getElementById('ego_luecke') };
  let pk = null;                     // Prüfkörper aus den Beilagen {quelle, text, boxen, fluegel, boeden} oder null
  let pkStatisch = null;             // {schluessel, netz, boden} – feste Boxen und Böden (Weltkoordinaten)
  let pkStand = { boxen: 0, beweglich: 0, fluegel: 0, boeden: 0 };
  let anzeige = null;                // THREE.Group mit den Prüfkörpern als magenta Kanten (Taste K)

  function vorne() { return new THREE.Vector3(Math.sin(yaw) * Math.cos(pitch), Math.sin(pitch), Math.cos(yaw) * Math.cos(pitch)); }

  // ---------- Was kollidiert? ----------
  // Kollisionskörper: Netze unter einem Kollisionsknoten (Name/extras). Zählen, wenn der aktuelle Zustand sie zeigt:
  // alle Vorfahren sichtbar – außer den Kollisionsknoten selbst, deren Sichtbarkeit nur die Gitter-Anzeige ist.
  function unterKollision(o, m) { for (let k = o; k && k !== m.parent; k = k.parent) if (istKollision(k)) return true; return false; }
  function teileSammeln() {
    const m = holeModell();
    teile = { koerper: [], sicht: [], modell: m };
    if (!m) return teile;
    m.traverse(o => {
      if (!o.isMesh || o.isInstancedMesh || !o.geometry || !o.geometry.attributes.position) return;
      if (unterKollision(o, m)) teile.koerper.push(o);
      else teile.sicht.push(o);
    });
    return teile;
  }
  function zaehlt(o, koerper) {
    const m = teile.modell;
    if (!koerper && o.userData.istKollision) return false;            // ausgeblendeter Zustand, Prüfstand-Hilfen
    for (let k = o; k; k = k.parent) {
      if (koerper && istKollision(k)) { if (istAusgeblendet(k)) return false; }
      else if (k.visible === false) return false;
      if (k === m) break;
    }
    return true;
  }
  function netzVon(o) {
    const e = o.matrixWorld.elements;
    let c = cache.get(o);
    if (c && c.elemente.every((v, i) => v === e[i])) return c.netz;
    const g = o.geometry, pos = g.attributes.position, idx = g.index;
    const n = Math.floor((idx ? idx.count : pos.count) / 3);
    const tris = new Float32Array(n * 9), v = new THREE.Vector3();
    for (let i = 0; i < n * 3; i++) {
      v.fromBufferAttribute(pos, idx ? idx.getX(i) : i).applyMatrix4(o.matrixWorld);
      tris[i * 3] = v.x; tris[i * 3 + 1] = v.y; tris[i * 3 + 2] = v.z;
    }
    c = { elemente: e.slice(), netz: netzBauen(tris) };
    cache.set(o, c);
    return c.netz;
  }
  // ohneGlas: für den Boden – auf einer sichtbaren Scheibe steht man nie (als Wand zählt Glas aber: Fenster sind zu).
  // Kollisionskörper sind nie Glas (ihr Gitter-Material ist nur halbtransparent).
  function netze(koerper, ohneGlas = false) {
    const liste = koerper ? teile.koerper : teile.sicht;
    return liste.filter(o => zaehlt(o, koerper) && !(ohneGlas && !koerper && istGlas(o))).map(netzVon);
  }
  const hatKoerper = () => !!pk || teile.koerper.length > 0;       // gibt es Prüfkörper (Beilage oder GLB)?
  function sichtbarKette(o, m) { for (let k = o; k; k = k.parent) { if (k.visible === false) return false; if (k === m) break; } return true; }

  // ---------- Prüfkörper aus den Beilagen ----------
  // Weltmatrizen aller Prüfkörper-Quader: feste Boxen, Boxen mit Knotenbezug (Ruhestellung → aktuelle Lage des Knotens)
  // und Türflügel (Hüllquader je Netz des Knotens, im Netz-System – dreht sich mit).
  function pkMatrizen(m) {
    const fest = [], beweglich = [], fluegel = [];
    const M = m.matrixWorld;
    (pk.boxen || []).forEach(b => {
      const B = boxMatrix(b);
      const k = b.knoten ? findeKnoten(m, b.knoten) : null;
      if (!k) { fest.push(M.clone().multiply(B)); return; }
      if (!sichtbarKette(k, m)) return;
      const R = k.userData.ruheLokal || new THREE.Matrix4();
      beweglich.push(k.matrixWorld.clone().multiply(R.clone().invert()).multiply(B));
    });
    (pk.fluegel || []).forEach(f => {
      const k = findeKnoten(m, f.knoten); if (!k) return;
      k.traverse(o => {
        if (!o.isMesh || o.userData.istKollision || !o.geometry || !sichtbarKette(o, m)) return;
        if (!o.geometry.boundingBox) o.geometry.computeBoundingBox();
        const bb = o.geometry.boundingBox; if (bb.isEmpty()) return;
        const g = bb.getSize(new THREE.Vector3()).max(new THREE.Vector3(0.02, 0.02, 0.02));
        fluegel.push(o.matrixWorld.clone().multiply(new THREE.Matrix4().compose(bb.getCenter(new THREE.Vector3()),
          new THREE.Quaternion(), g)));
      });
    });
    return { fest, beweglich, fluegel };
  }
  function pkBoeden(m) {
    const t = [];
    (pk.boeden || []).forEach(b => {
      const pts = b.polygon.map(p => new THREE.Vector2(p[0], p[1]));
      let drei = [];
      try { drei = THREE.ShapeUtils.triangulateShape(pts, []); } catch (e) { drei = []; }
      const v = new THREE.Vector3();
      drei.forEach(d => d.forEach(i => { v.set(pts[i].x, +b.boden_y || 0, pts[i].y).applyMatrix4(m.matrixWorld); t.push(v.x, v.y, v.z); }));
    });
    return netzBauen(new Float32Array(t));
  }
  function pkWelt(m) {
    const schl = m.matrixWorld.elements.join(',');
    const mz = pkMatrizen(m);
    if (!pkStatisch || pkStatisch.schluessel !== schl) {
      pkStatisch = { schluessel: schl, netz: netzBauen(quaderDreiecke(mz.fest)), boden: pkBoeden(m) };
    }
    const w = [pkStatisch.netz];
    if (mz.beweglich.length || mz.fluegel.length) w.push(netzBauen(quaderDreiecke([...mz.beweglich, ...mz.fluegel])));
    w.boden = [...w, pkStatisch.boden];
    pkStand = { boxen: (pk.boxen || []).length, beweglich: mz.beweglich.length, fluegel: mz.fluegel.length,
      boeden: (pk.boeden || []).length };
    return w;
  }
  // Anzeige (Taste K / „Kollision zeigen“): Quader als Kanten, Böden als Umrisse – jedes Bild nachgeführt
  const kantenGeo = new THREE.EdgesGeometry(new THREE.BoxGeometry(1, 1, 1));
  const kantenMat = new THREE.LineBasicMaterial({ color: PK_FARBE, transparent: true, opacity: 0.9, depthTest: true, fog: false });
  const bodenMat = new THREE.LineBasicMaterial({ color: 0x00f0ff, transparent: true, opacity: 0.8, fog: false });
  function anzeigeWeg() {
    if (!anzeige) return;
    anzeige.parent && anzeige.parent.remove(anzeige);
    anzeige.traverse(o => { if (o.isLine && o.geometry !== kantenGeo) o.geometry.dispose(); });
    anzeige = null;
  }
  function anzeigeAktualisieren() {
    const m = holeModell();
    const an = !!(pk && m && szene && kollisionSichtbar && kollisionSichtbar());
    if (!an) { if (anzeige) anzeige.visible = false; return; }
    m.updateMatrixWorld(true);
    const mz = pkMatrizen(m), alle = [...mz.fest, ...mz.beweglich, ...mz.fluegel];
    if (!anzeige || anzeige.userData.modell !== m) {
      anzeigeWeg();
      anzeige = new THREE.Group(); anzeige.name = 'ego_pruefkoerper'; anzeige.userData.istKollision = true; anzeige.userData.modell = m;
      anzeige.userData.quader = new THREE.Group(); anzeige.add(anzeige.userData.quader);
      (pk.boeden || []).forEach(b => {
        const pts = b.polygon.map(p => new THREE.Vector3(p[0], (+b.boden_y || 0) + 0.01, p[1]).applyMatrix4(m.matrixWorld));
        const l = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(pts), bodenMat); l.renderOrder = 15; anzeige.add(l);
      });
      szene.add(anzeige);
    }
    const q = anzeige.userData.quader;
    while (q.children.length < alle.length) {
      const l = new THREE.LineSegments(kantenGeo, kantenMat); l.matrixAutoUpdate = false; l.renderOrder = 15; q.add(l);
    }
    q.children.forEach((l, i) => { l.visible = i < alle.length; if (i < alle.length) { l.matrix.copy(alle[i]); l.matrixWorldNeedsUpdate = true; } });
    anzeige.visible = true;
  }

  function welt() {
    const m = holeModell();
    if (m !== teile.modell) { cache.clear(); teileSammeln(); pkStatisch = null; }
    if (m) m.updateMatrixWorld(true);
    if (pk && m) return pkWelt(m);
    const w = netze(hatKoerper());
    w.boden = netze(hatKoerper(), true);
    return w;
  }
  // Prüfkörper (für den Lücken-Zähler): Beilage bzw. Kollisionsknoten
  function pruefNetze() { const m = holeModell(); return pk && m ? pkWelt(m) : netze(true); }

  function huelle() {
    const m = holeModell(), box = new THREE.Box3();
    if (!m) return box;
    m.updateMatrixWorld(true);
    m.traverse(o => {
      if (!o.isMesh || o.userData.istKollision) return;
      for (let k = o; k; k = k.parent) { if (k.visible === false) return; if (k === m) break; }
      box.expandByObject(o);
    });
    return box;
  }

  function bodenBei(x, z, fussAlt, w) {
    const h = bodenHoehe(w.boden || w, x, z, fussAlt + STUFE);
    return h === null ? boden : Math.max(h, boden - 50);
  }

  function anwenden() {
    auge.y = fuss + AUGENHOEHE;
    kamera.position.copy(auge);
    const ziel = auge.clone().add(vorne());
    kamera.up.set(0, 1, 0);
    kamera.lookAt(ziel);
    steuerung.target.copy(ziel);     // Ansichtswürfel und Markierungen rechnen mit dem Ziel
  }

  // ---------- Befund-Hilfe: Lücke in der Kollision? (nur mit Kollisionskörpern) ----------
  function lueckenPruefen(x0, z0, x1, z1, versucht, blockiert, dt) {
    if (!hatKoerper()) return;
    const sicht = netze(false);
    const y = fuss + 1.0;
    // 1) Brust-Linie geht durch sichtbare Geometrie, ohne dass ein Kollisionskörper bremste
    if (Math.hypot(x1 - x0, z1 - z0) > 1e-4 && streckeTrifft(sicht, [x0, y, z0], [x1, y, z1])) {
      if (!letzteDurch || Math.hypot(x1 - letzteDurch[0], z1 - letzteDurch[2]) > 0.8) {
        luecken.durch++; luecken.orte.push({ art: 'durch', pos: [x1, fuss, z1] }); letzteDurch = [x1, fuss, z1]; uiZeigen();
      }
    }
    // 2) gebremst, aber weit und breit keine sichtbare Fläche
    const kaum = versucht > 1e-4 && Math.hypot(x1 - x0, z1 - z0) < versucht * 0.5;
    if (blockiert && kaum && eindringen(sicht, x1, z1, fuss + STUFE, fuss + HOEHE, RADIUS + 0.15).tiefe === 0) {
      if (haengtSeit >= 0) {
        haengtSeit += dt;
        if (haengtSeit > 0.15) { luecken.haengen++; luecken.orte.push({ art: 'haengen', pos: [x1, fuss, z1] }); haengtSeit = -1; uiZeigen(); }
      }
    } else if (!blockiert) haengtSeit = 0;
  }

  function schritt(dt) {
    if (!aktiv || !dt) return;
    let v = 0, s = 0;
    if (gedrueckt.has('vor')) v += 1;
    if (gedrueckt.has('zurueck')) v -= 1;
    if (gedrueckt.has('rechts')) s += 1;
    if (gedrueckt.has('links')) s -= 1;
    const tempo = TEMPO * (gedrueckt.has('schnell') ? SCHNELL : 1);
    let dx = 0, dz = 0;
    if (v || s) {
      const f = new THREE.Vector3(Math.sin(yaw), 0, Math.cos(yaw));
      const r = new THREE.Vector3(-f.z, 0, f.x);
      const weg = f.multiplyScalar(v).add(r.multiplyScalar(s));
      weg.normalize().multiplyScalar(tempo * dt);
      dx = weg.x; dz = weg.z;
    }
    if (!kollision) {                // freies Fliegen: durch Wände, E/Q bzw. Bild auf/ab = hoch/runter
      auge.x += dx; auge.z += dz;
      fuss += ((gedrueckt.has('hoch') ? 1 : 0) - (gedrueckt.has('runter') ? 1 : 0)) * tempo * dt;
      fall = 0;
      anwenden();
      return;
    }
    const w = welt();
    const x0 = auge.x, z0 = auge.z;
    let blockiert = false;
    if (dx || dz) {
      const b = bewegen(w, auge.x, auge.z, dx, dz, fuss + STUFE, fuss + HOEHE, RADIUS);
      auge.x = b.x; auge.z = b.z; blockiert = b.blockiert;
    }
    // Schwerkraft: höchste Fläche bis Stufenhöhe über den Füßen; keine = Grundebene
    const unten = bodenBei(auge.x, auge.z, fuss, w);
    if (unten >= fuss - 1e-6) { fuss = unten; fall = 0; }
    else { fall += SCHWERE * dt; fuss = Math.max(unten, fuss - fall * dt); }
    lueckenPruefen(x0, z0, auge.x, auge.z, Math.hypot(dx, dz), blockiert, dt);
    anwenden();
  }

  function umsehen(dx, dy) {
    yaw -= dx * DREH;
    pitch = THREE.MathUtils.clamp(pitch - dy * DREH, -PITCH_MAX, PITCH_MAX);
    anwenden();
  }

  function quelle() { return !kollision ? 'frei' : pk ? pk.quelle : (teile.koerper.length ? 'koerper' : 'sichtbar'); }
  function info() {
    return { aktiv, pos: kamera.position.toArray(), ziel: steuerung.target.toArray(), fuss, boden,
      yaw: THREE.MathUtils.radToDeg(yaw), pitch: THREE.MathUtils.radToDeg(pitch), augenhoehe: AUGENHOEHE, tempo: TEMPO,
      kollision, quelle: quelle(), koerper: teile.koerper.length,
      pruefkoerper: pk ? { quelle: pk.quelle, text: pk.text, zustand: pk.zustand || null, ...pkStand } : null, radius: RADIUS, hoehe: HOEHE, stufe: STUFE,
      kollisionZeigen: !!(kollisionSichtbar && kollisionSichtbar()),
      luecken: { durch: luecken.durch, haengen: luecken.haengen, orte: luecken.orte.slice(-20) } };
  }

  // ---------- Hinweis im Bild: Modus, Kurztasten, Lücken-Zähler ----------
  function uiZeigen() {
    if (ui.status) {
      ui.status.style.display = aktiv ? 'block' : 'none';
      const q = quelle();
      const zeigen = !!(kollisionSichtbar && kollisionSichtbar());
      ui.status.className = q === 'sichtbar' ? 'warnung' : q === 'frei' ? 'frei' : '';
      const esc = t => String(t || '').replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
      ui.status.innerHTML = (q === 'frei'
        ? '<b>🕊 Freies Fliegen</b> – durch Wände, ohne Schwerkraft · <b>E</b>/<b>Q</b> hoch/runter'
        : pk ? '<b>🧱 ' + esc(pk.text) + '</b>' + (teile.koerper.length ? ' – Kollisionsknoten im GLB nicht benutzt' : '')
        : q === 'koerper'
          ? '<b>🧱 Kollision an</b> – du prallst an den Kollisionskörpern des Modells ab (' + teile.koerper.length + ')'
          : '<b>⚠ Keine Kollisionskörper im Modell – geprüft wird an der sichtbaren Form</b>')
        + '<br><small><b>C</b>: ' + (kollision ? 'freies Fliegen' : 'Kollision an') + ' · <b>K</b>: Kollisionskörper '
        + (zeigen ? 'ausblenden' : 'zeigen') + '</small>';
    }
    if (ui.luecke) {
      const n = luecken.durch + luecken.haengen;
      ui.luecke.style.display = aktiv && n ? 'block' : 'none';
      const t = [];
      if (luecken.durch) t.push(luecken.durch + '× durch eine sichtbare Wand');
      if (luecken.haengen) t.push(luecken.haengen + '× an Unsichtbarem hängen geblieben');
      ui.luecke.innerHTML = '<b>Lücke in der Kollision?</b><br>' + t.join('<br>');
    }
  }
  const melden = () => sende('egoStand', JSON.stringify(info()));

  function kollisionSetzen(an) {
    kollision = !!an; fall = 0;
    uiZeigen();
    return info();
  }

  // „Dach ausblenden“ (nur in der Ego-Kamera): Knoten namens Roof, Roof_1, roof.001 … unsichtbar; beim Verlassen zurück
  const DACH = /^roof(?:[_.\-\s]?\d+|[_.\-].*)?$/i;
  let dachWeg = [];
  function dachSetzen(aus) {
    dachWeg.forEach(o => { o.visible = true; }); dachWeg = [];
    const m = holeModell(); if (!aus || !m) return 0;
    m.traverse(o => { if (o !== m && DACH.test(o.name || '') && o.visible) { o.visible = false; dachWeg.push(o); } });
    return dachWeg.length;
  }

  function stopp(sagen = true) {
    if (!aktiv) return info();
    dachSetzen(false);
    aktiv = false; gedrueckt.clear(); zieht = null;
    steuerung.enabled = true;
    if (orbit) {
      kamera.position.copy(orbit.pos); steuerung.target.copy(orbit.ziel);
      kamera.near = orbit.near; kamera.updateProjectionMatrix(); steuerung.update();
    }
    element.style.cursor = 'grab';
    uiZeigen();
    if (sagen) melden();
    return info();
  }

  window.addEventListener('keydown', e => {
    if (!aktiv) return;
    if (e.code === 'Escape') { e.preventDefault(); stopp(); return; }
    if (e.code === 'KeyC' && !e.ctrlKey && !e.altKey && !e.metaKey) {
      e.preventDefault(); if (!e.repeat) { kollisionSetzen(!kollision); melden(); } return;
    }
    if (e.code === 'KeyK' && !e.ctrlKey && !e.altKey && !e.metaKey) {
      e.preventDefault();
      if (!e.repeat && kollisionZeigen) { kollisionZeigen(!kollisionSichtbar()); uiZeigen(); melden(); }
      return;
    }
    const t = TASTEN[e.code];
    if (t) { gedrueckt.add(t); e.preventDefault(); }
  });
  window.addEventListener('keyup', e => { const t = TASTEN[e.code]; if (t) gedrueckt.delete(t); });
  window.addEventListener('blur', () => gedrueckt.clear());
  element.addEventListener('pointerdown', e => {
    if (!aktiv || (e.button !== 0 && e.button !== 2)) return;
    zieht = [e.clientX, e.clientY];
    element.focus && element.focus();
  });
  window.addEventListener('pointermove', e => {
    if (!aktiv || !zieht) return;
    umsehen(e.clientX - zieht[0], e.clientY - zieht[1]);
    zieht = [e.clientX, e.clientY];
  });
  window.addEventListener('pointerup', () => { zieht = null; });

  const api = {
    // Ego-Kamera an: Start vor dem Modell (−Z-Seite), Blick auf seine Mitte
    egoStart() {
      if (!aktiv) orbit = { pos: kamera.position.clone(), ziel: steuerung.target.clone(), near: kamera.near };
      cache.clear(); teileSammeln();
      luecken.durch = 0; luecken.haengen = 0; luecken.orte = []; haengtSeit = 0; letzteDurch = null;
      const box = huelle();
      const leer = box.isEmpty();
      const mitte = leer ? new THREE.Vector3() : box.getCenter(new THREE.Vector3());
      boden = leer ? 0 : Math.min(Math.max(0, box.min.y), box.max.y);      // Grundebene: y = 0 (oder die Unterkante)
      // Abstand: so weit vor der Vorderseite, dass man die Breite des Modells überblickt (2 … 40 m)
      const tiefe = leer ? 2 : THREE.MathUtils.clamp((box.max.x - box.min.x) * 0.8, 2, 40);
      auge.set(mitte.x, 0, (leer ? 0 : box.min.z) - tiefe);
      yaw = 0; pitch = 0; fall = 0;
      kollision = true;                                                     // jedes Begehen startet mit Kollision
      aktiv = true;
      steuerung.enabled = false;
      kamera.near = 0.03; kamera.updateProjectionMatrix();
      fuss = bodenBei(auge.x, auge.z, boden, welt());
      // leicht auf die Modellmitte neigen (nicht zu steil)
      if (!leer) pitch = THREE.MathUtils.clamp(Math.atan2(mitte.y - (fuss + AUGENHOEHE), mitte.z - auge.z), -0.35, 0.35);
      anwenden();
      element.style.cursor = 'move';
      if (element.focus) { element.tabIndex = element.tabIndex >= 0 ? element.tabIndex : 0; element.focus(); }
      uiZeigen();
      return info();
    },
    egoStopp() { return stopp(false); },
    dachAusblenden(an) { return dachSetzen(!!an && aktiv); },
    dachInfo() { return { aus: dachWeg.length, namen: dachWeg.map(o => o.name) }; },
    egoInfo: info,
    // Prüfkörper aus den Beilagen (core/dienste/pruefkoerper.lesen); null bzw. ohne quelle = keine
    egoAnzeigeInfo() {
      const q = anzeige && anzeige.userData.quader;
      return { sichtbar: !!(anzeige && anzeige.visible), quader: q ? q.children.filter(l => l.visible).length : 0,
        boeden: anzeige ? anzeige.children.filter(o => o.isLine).length : 0 };
    },
    egoPruefkoerper(daten) {
      pk = daten && daten.quelle ? daten : null; pkStatisch = null;
      anzeigeWeg(); anzeigeAktualisieren(); uiZeigen();
      return info();
    },
    // Kollision an (true) bzw. freies Fliegen (false); ohne Wert: umschalten
    egoKollision(an) { kollisionSetzen(an === undefined ? !kollision : !!an); return info(); },
    egoLueckenLeeren() { luecken.durch = 0; luecken.haengen = 0; luecken.orte = []; uiZeigen(); return info(); },
    // Kamera einer Markierung wiederherstellen: Augenposition und Blickziel. Schwebt das Auge (Markierung beim Fliegen
    // gesetzt), geht es im freien Flug weiter – sonst fiele man sofort herunter.
    egoSetzen(pos, ziel) {
      if (!aktiv) api.egoStart();
      auge.set(...pos);
      const d = new THREE.Vector3(...ziel).sub(auge);
      if (d.lengthSq() > 1e-9) {
        d.normalize(); yaw = Math.atan2(d.x, d.z); pitch = THREE.MathUtils.clamp(Math.asin(d.y), -PITCH_MAX, PITCH_MAX);
      }
      fuss = pos[1] - AUGENHOEHE;
      if (kollision && fuss - bodenBei(auge.x, auge.z, fuss, welt()) > STUFE) { kollisionSetzen(false); melden(); }
      anwenden();
      return info();
    },
    // für Tests und Fernsteuerung: Taste halten/lösen, Zeit vorrücken, umsehen (Pixel)
    egoTaste(name, an) { const t = TASTEN[name] || name; if (an) gedrueckt.add(t); else gedrueckt.delete(t); return [...gedrueckt]; },
    egoSchritt(sek) { const n = Math.max(1, Math.ceil(sek / 0.05)); for (let i = 0; i < n; i++) schritt(sek / n); return info(); },
    egoUmsehen(dx, dy) { umsehen(dx, dy); return info(); },
  };
  // Ruhestellung merken (vor dem ersten Zustand): Boxen mit Knotenbezug gelten für sie
  function geladen(m) {
    if (!m) return;
    m.updateMatrixWorld(true);
    const inv = m.matrixWorld.clone().invert();
    m.traverse(o => { o.userData.ruheLokal = inv.clone().multiply(o.matrixWorld); });
    pkStatisch = null; anzeigeWeg();
  }
  return { api, schritt, aktiv: () => aktiv, stopp, uiZeigen, geladen, anzeigeAktualisieren };
}
