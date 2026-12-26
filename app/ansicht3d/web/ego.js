// Knet-O-MatI 3D-Ansicht: Ego-Kamera (Augenhöhe 1,7 m), um Modelle wie im Ego-Modus eines Spiels zu begehen.
// WASD/Pfeiltasten laufen (1,5 m/s, mit Umschalt schneller), Maus ziehen (links oder rechts) sieht sich um,
// Esc führt zurück zur Orbit-Kamera – genau wie vor dem Begehen (EG4: ohne Dreh-Schwung; passt sie nicht mehr, wird eingepasst),
// danach erklärt ein kurzer Hinweis die Maus. KW1: Start dort, wohin die Orbit-Kamera schaut (Blickstrahl-Treffer bzw. Ziel),
// abgesetzt auf der obersten begehbaren Fläche darunter; ist dort nichts, vor dem Modell auf der −Z-Seite mit Blick darauf (+Z).
// Kollision (Taste C schaltet auf freies Fliegen um): Der Spieler ist ein Zylinder (Radius 0,3 m, Höhe 1,8 m), gleitet an
// Wänden entlang, fällt auf den Boden und steigt Stufen bis 0,35 m. Hat das Modell Kollisionskörper (Godot-Suffixe
// -colonly/-convcolonly …), prallt man genau an diesen ab – so lassen sich die Boxen prüfen; sonst an der sichtbaren Form.
// Taste K blendet die Kollisionskörper als magentafarbenes Gitter ein. Mit Kollisionskörpern zählt ein kleines Feld
// mögliche Lücken: durch eine sichtbare Wand gelaufen bzw. an etwas Unsichtbarem hängen geblieben.
// EG2: Vorrang haben die Prüfkörper aus den Beilagen der Version (egoPruefkoerper, aus core/dienste/pruefkoerper.py):
// Boxen aus zustaende.json bzw. Wandboxen aus grundriss.json; Boxen mit Knotenbezug und Türflügel folgen ihrem Knoten
// (Clip/Gelenk), begehbare Flächen aus grundriss.json sind Boden. Danach Kollisionsknoten im GLB, zuletzt die sichtbare Form.
// EG3: Treppen aus grundriss.json (ladders mit art „treppe“) sind begehbare Rampen – man folgt ihrer Höhe auch über die
// Stufengrenze hinaus; Leitern: davor W bzw. E drücken = hinaufklettern, oben Q = hinunter, A/D = absteigen; die Stops
// sind die Ausstiege. Leertaste springt (etwa 0,5 m); KW1: in der Luft nochmal Leertaste = Jetpack (steigt, solange gehalten). Marker-Knoten im GLB (Ladder_*_Bottom/_Top) haben Vorrang.
// Taste F öffnet bzw. schließt die nächste Tür mit Scharnier (extras.knetomati.beweglich); beim Verlassen wieder zu.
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
const SPRUNG = 0.5;                  // Sprunghöhe in m
const SPRUNG_V = Math.sqrt(2 * SCHWERE * SPRUNG);
const JETPACK_V = 3.0;               // m/s Steigen mit dem Jetpack (mit Umschalt schneller), ohne Grenze nach oben
const KLETTERN = 1.0;                // m/s auf der Leiter (mit Umschalt doppelt)
const LEITER_NAH = 0.8;              // so nah (waagrecht) an den Sprossen beginnt das Klettern
const LANDUNG = 0.35;
const FUSS_RING = 0.2;               // m: Abtastring für den Boden unter den Füßen (kleiner als der Radius)                // flaches Stück oben an einer Rampe (Austritt)
const DREH = 0.0045;                 // rad je Pixel
const PITCH_MAX = THREE.MathUtils.degToRad(85);
const TASTEN = {
  KeyW: 'vor', ArrowUp: 'vor', KeyS: 'zurueck', ArrowDown: 'zurueck',
  KeyA: 'links', ArrowLeft: 'links', KeyD: 'rechts', ArrowRight: 'rechts',
  ShiftLeft: 'schnell', ShiftRight: 'schnell',
  KeyE: 'hoch', PageUp: 'hoch', KeyQ: 'runter', PageDown: 'runter',      // Fliegen hoch/runter, Leiter
  Space: 'sprung',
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
  istGlas = () => false, kollisionZeigen, kollisionSichtbar, szene = null, beruhigen = () => {}, einpassen = null,
  rechtsVerschiebt = () => false }) {
  let aktiv = false;
  let yaw = 0, pitch = 0, fuss = 0, boden = 0, vy = 0, amBoden = true;   // vy: senkrechte Geschwindigkeit (+ = hoch)
  let jetpack = false;               // KW1: in der Luft nochmal Sprungtaste → steigen, solange gehalten
  let sprungNeu = false;             // Sprungtaste frisch gedrückt (seit dem letzten Schritt)
  let startArt = 'blick';            // KW1: 'blick' = wohin die Orbit-Kamera schaut, 'vorne' = vor dem Modell (alt)
  let startQuelle = 'vorne';         // wie das letzte Begehen tatsächlich begann
  let klettert = null;               // {id, achse: [x, z], halte: [Vector3 …]} auf einer Leiter
  let leiterNah = null;              // Hinweis: 'hoch' | 'runter' | null
  let aufstieg = { treppen: [], leitern: [] };   // aus grundriss.json (unabhängig von der Prüfkörper-Quelle)
  let rampenCache = null;            // {schluessel, netz, rampen}
  const offen = new Map();           // Tür-Knoten -> {q0, p0} (Ruhestellung), solange im Ego-Modus geöffnet
  let tuerNah = null;                // Hinweis: 'auf' | 'zu' | null
  let kollision = true;              // false = freies Fliegen (durch Wände, ohne Schwerkraft)
  const auge = new THREE.Vector3();
  const gedrueckt = new Set();
  let orbit = null;                  // gemerkte Orbit-Kamera {pos, ziel, up, near, far, zoom}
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
    [...(pk.boeden || []), ...(pk.schwellen || [])].forEach(b => {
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
      // Boxen, durch die eine Treppe läuft (Datenbefund), gelten nicht, solange man auf dieser Treppe steht
      const konf = rampenKonflikte(m, mz.fest), weg = new Set(konf.flatMap(k => k.boxen));
      pkStatisch = { schluessel: schl, netz: netzBauen(quaderDreiecke(mz.fest.filter((_, i) => !weg.has(i)))), boden: pkBoeden(m),
        konflikte: konf.filter(k => k.boxen.length).map(k => ({ ...k, netz: netzBauen(quaderDreiecke(k.boxen.map(i => mz.fest[i]))) })) };
    }
    const w = [pkStatisch.netz];
    pkStatisch.konflikte.forEach(k => { if (!aufRampe(k.rampe, auge.x, auge.z)) w.push(k.netz); });
    if (mz.beweglich.length || mz.fluegel.length) w.push(netzBauen(quaderDreiecke([...mz.beweglich, ...mz.fluegel])));
    w.boden = [...w, pkStatisch.boden];
    pkStand = { boxen: (pk.boxen || []).length, beweglich: mz.beweglich.length, fluegel: mz.fluegel.length,
      boeden: (pk.boeden || []).length, treppeDurchBox: pkStatisch.konflikte.map(k => ({ treppe: k.rampe.id, boxen: k.boxen.length })) };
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
    const hat = pk || aufstieg.treppen.length || aufstieg.leitern.length;
    const an = !!(hat && m && szene && kollisionSichtbar && kollisionSichtbar());
    if (!an) { if (anzeige) anzeige.visible = false; return; }
    m.updateMatrixWorld(true);
    const mz = pk ? pkMatrizen(m) : { fest: [], beweglich: [], fluegel: [] }, alle = [...mz.fest, ...mz.beweglich, ...mz.fluegel];
    if (!anzeige || anzeige.userData.modell !== m) {
      anzeigeWeg();
      anzeige = new THREE.Group(); anzeige.name = 'ego_pruefkoerper'; anzeige.userData.istKollision = true; anzeige.userData.modell = m;
      anzeige.userData.quader = new THREE.Group(); anzeige.add(anzeige.userData.quader);
      ((pk && pk.boeden) || []).forEach(b => {
        const pts = b.polygon.map(p => new THREE.Vector3(p[0], (+b.boden_y || 0) + 0.01, p[1]).applyMatrix4(m.matrixWorld));
        const l = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(pts), bodenMat); l.renderOrder = 15; anzeige.add(l);
      });
      // Treppen als Rampen-Umriss, Leitern als senkrechte Linie mit Querstrich je Halt
      if (aufstieg.treppen.length) rampen(m).rampen.forEach(r => {
        const l = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(r.ecken.map(e => e.clone().setY(e.y + 0.01))), bodenMat);
        l.renderOrder = 15; l.userData.aufstieg = 'treppe'; anzeige.add(l);
      });
      leitern(m).forEach(L => {
        const y0 = L.halte[0].y, y1 = L.halte[L.halte.length - 1].y + 1.0, pts = [];
        pts.push(new THREE.Vector3(L.achse[0], y0, L.achse[1]), new THREE.Vector3(L.achse[0], y1, L.achse[1]));
        L.halte.forEach(h => pts.push(new THREE.Vector3(L.achse[0], h.y + 0.01, L.achse[1]), h.clone().setY(h.y + 0.01)));
        const l = new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(pts), bodenMat);
        l.renderOrder = 15; l.userData.aufstieg = 'leiter'; anzeige.add(l);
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

  // ---------- Treppen und Leitern (grundriss.json) ----------
  // Punkt in Weltkoordinaten: Marker-Knoten im GLB, sonst die Datenlage (Modell-Meter) × Modellmatrix
  function aufPunkt(m, lokal, marker) {
    const k = marker ? findeKnoten(m, marker) : null;
    if (k) return new THREE.Vector3().setFromMatrixPosition(k.matrixWorld);
    return new THREE.Vector3(...lokal).applyMatrix4(m.matrixWorld);
  }
  // Rampe je Treppe: Viereck von „von“ nach „nach“ in Treppenbreite, oben ein kurzes flaches Austrittsstück
  function rampen(m) {
    const schl = m.matrixWorld.elements.join(',');
    if (rampenCache && rampenCache.schluessel === schl && rampenCache.modell === m) return rampenCache;
    const t = [], liste = [];
    aufstieg.treppen.forEach(tr => {
      const mk = tr.marker || {};
      const a = aufPunkt(m, tr.von, mk.unten), b = aufPunkt(m, tr.nach, mk.oben);
      const d = new THREE.Vector3(b.x - a.x, 0, b.z - a.z);
      if (d.lengthSq() < 1e-6) return;
      d.normalize();
      const q = new THREE.Vector3(-d.z, 0, d.x).multiplyScalar((+tr.breite || 0.9) / 2);
      const c = b.clone().addScaledVector(d, LANDUNG);
      const ecken = [a.clone().sub(q), b.clone().sub(q), b.clone().add(q), a.clone().add(q)];
      const lande = [b.clone().sub(q), c.clone().sub(q), c.clone().add(q), b.clone().add(q)];
      [ecken, lande].forEach(e => [[0, 1, 2], [0, 2, 3]].forEach(ix => ix.forEach(i => t.push(e[i].x, e[i].y, e[i].z))));
      liste.push({ id: tr.id, von: a.toArray(), nach: b.toArray(), ecken: [...ecken.slice(0, 1), ...lande.slice(1, 3), ecken[3]],
        a, d, laenge: Math.hypot(b.x - a.x, b.z - a.z) + LANDUNG, breite: +tr.breite || 0.9 });
    });
    rampenCache = { schluessel: schl, modell: m, netz: t.length ? netzBauen(new Float32Array(t)) : null, rampen: liste };
    return rampenCache;
  }
  // Steht (x, z) auf der Rampe (Grundriss um den Spielerradius erweitert)?
  function aufRampe(ra, x, z) {
    const vx = x - ra.a.x, vz = z - ra.a.z, s = vx * ra.d.x + vz * ra.d.z, q = -vx * ra.d.z + vz * ra.d.x;
    return s >= -RADIUS && s <= ra.laenge + RADIUS && Math.abs(q) <= ra.breite / 2 + RADIUS;
  }
  // Feste Prüfkörper-Boxen, durch die der Raum über einer Treppe (0,4 … 1,6 m über der Lauflinie) geht und deren
  // Oberkante die Treppe überwindet (Wand bzw. Brüstung, über die sie aufs Dach führt). Höhere Boxen (Wand eines
  // Obergeschosses ohne Tür) bleiben – dort endet die Treppe wirklich an der Wand.
  function rampenKonflikte(m, fest) {
    if (!aufstieg.treppen.length) return [];
    const inv = fest.map(M => M.clone().invert()), p = new THREE.Vector3();
    const oben = fest.map(M => Math.max(...EINHEIT.map(e => p.fromArray(e).applyMatrix4(M).y)));
    return rampen(m).rampen.map(ra => {
      const boxen = new Set(), a = new THREE.Vector3(...ra.von), b = new THREE.Vector3(...ra.nach);
      const grenze = Math.max(a.y, b.y) + STUFE;
      for (let t = 0; t <= 1.0001; t += 0.025) for (const h of [0.4, 1.0, 1.6]) {
        inv.forEach((I, i) => {
          if (oben[i] > grenze) return;
          p.copy(a).lerp(b, t); p.y += h; p.applyMatrix4(I);
          if (Math.abs(p.x) <= 0.5 && Math.abs(p.y) <= 0.5 && Math.abs(p.z) <= 0.5) boxen.add(i);
        });
      }
      return { rampe: ra, boxen: [...boxen] };
    });
  }
  // Leitern in Weltkoordinaten: Sprossen-Achse (x, z) und Haltepunkte (Stops) von unten nach oben
  function leitern(m) {
    return aufstieg.leitern.map(L => {
      const mk = L.marker || {};
      const halte = (L.halte && L.halte.length ? L.halte : [L.unten, L.oben]).map(h => aufPunkt(m, h, null));
      if (mk.unten) halte[0] = aufPunkt(m, L.unten, mk.unten);
      if (mk.oben) halte[halte.length - 1] = aufPunkt(m, L.oben, mk.oben);
      const ac = new THREE.Vector3(L.achse[0], 0, L.achse[1]).applyMatrix4(m.matrixWorld);
      return { id: L.id, achse: [ac.x, ac.z], halte };
    });
  }

  function welt() {
    const m = holeModell();
    if (m !== teile.modell) { cache.clear(); teileSammeln(); pkStatisch = null; }
    if (m) m.updateMatrixWorld(true);
    let w;
    if (pk && m) w = pkWelt(m);
    else { w = netze(hatKoerper()); w.boden = netze(hatKoerper(), true); }
    const r = m && aufstieg.treppen.length ? rampen(m).netz : null;
    if (r) w.boden = [...(w.boden || w), r];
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

  // Boden unter dem Spieler: höchste Fläche bis Stufenhöhe über den Füßen, abgetastet in der Mitte und auf einem Ring
  // (FUSS_RING) – so steigt man schon auf die erste Stufe, bevor der Zylinder an die übernächste stößt (steile Treppen).
  function bodenBei(x, z, fussAlt, w) {
    const n = w.boden || w;
    let h = bodenHoehe(n, x, z, fussAlt + STUFE);
    for (let i = 0; i < 8; i++) {
      const a = i * Math.PI / 4, g = bodenHoehe(n, x + Math.cos(a) * FUSS_RING, z + Math.sin(a) * FUSS_RING, fussAlt + STUFE);
      if (g !== null && (h === null || g > h)) h = g;
    }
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
      vy = 0; klettert = null; jetpack = false;
      anwenden();
      return;
    }
    if (klettert || leiterBeginnen()) { jetpack = false; sprungNeu = false; klettern(dt); anwenden(); return; }
    const w = welt();
    const x0 = auge.x, z0 = auge.z;
    let blockiert = false;
    if (dx || dz) {
      const b = bewegen(w, auge.x, auge.z, dx, dz, fuss + STUFE, fuss + HOEHE, RADIUS);
      auge.x = b.x; auge.z = b.z; blockiert = b.blockiert;
    }
    // Schwerkraft: höchste Fläche bis Stufenhöhe über den Füßen; keine = Grundebene. Am Boden folgt man der Fläche
    // auch abwärts (Treppe hinunter), Leertaste springt.
    const unten = bodenBei(auge.x, auge.z, fuss, w);
    const frisch = sprungNeu; sprungNeu = false;
    if (amBoden && gedrueckt.has('sprung')) { vy = SPRUNG_V; amBoden = false; jetpack = false; }
    else if (!amBoden && frisch) jetpack = true;                         // KW1: in der Luft nochmal → Jetpack
    if (jetpack && !gedrueckt.has('sprung')) { jetpack = false; vy = Math.min(vy, 0); }   // losgelassen: normal fallen
    if (jetpack) {
      fuss += JETPACK_V * (gedrueckt.has('schnell') ? SCHNELL : 1) * dt; vy = 0; amBoden = false;
    } else if (vy <= 0 && (unten >= fuss - 1e-6 || (amBoden && fuss - unten <= STUFE))) { fuss = unten; vy = 0; amBoden = true; }
    else {
      fuss += vy * dt - 0.5 * SCHWERE * dt * dt; vy -= SCHWERE * dt;
      if (fuss <= unten) { fuss = unten; vy = 0; amBoden = true; } else amBoden = false;
    }
    if (amBoden) jetpack = false;
    lueckenPruefen(x0, z0, auge.x, auge.z, Math.hypot(dx, dz), blockiert, dt);
    leiterHinweis(); tuerHinweis();
    anwenden();
  }

  // ---------- Türen (Taste F) ----------
  function scharnier(o) { const b = o.userData && o.userData.knetomati && o.userData.knetomati.beweglich; return b && b.art === 'scharnier' ? b : null; }
  function tuerSuchen() {
    const m = holeModell(); if (!m) return null;
    let best = null; const box = new THREE.Box3(), c = new THREE.Vector3();
    m.traverse(o => {
      if (!scharnier(o) || !sichtbarKette(o, m)) return;
      box.setFromObject(o); if (box.isEmpty()) return;
      box.getCenter(c);
      const d = Math.hypot(c.x - auge.x, c.z - auge.z);
      if (d <= 1.6 && box.max.y > fuss + 0.3 && box.min.y < fuss + HOEHE && (!best || d < best.d)) best = { o, d };
    });
    return best && best.o;
  }
  function tuerUmschalten() {
    const o = tuerSuchen(); if (!o) return null;
    if (offen.has(o)) { const r = offen.get(o); o.quaternion.copy(r.q0); o.position.copy(r.p0); offen.delete(o); }
    else {
      const b = scharnier(o), r = { q0: o.quaternion.clone(), p0: o.position.clone() };
      const achse = new THREE.Vector3(...(b.achse || [0, 1, 0])).normalize();
      const punkt = b.punkt ? new THREE.Vector3(...b.punkt) : o.position.clone();
      const [lo, hi] = b.grenzen || [-90, 90];
      // Winkel: die Grenze (höchstens 95°), bei der das Blatt weiter vom Spieler weg schwenkt
      const kand = [hi, lo].map(w => THREE.MathUtils.degToRad(THREE.MathUtils.clamp(+w || 0, -95, 95))).filter(w => Math.abs(w) > 0.2);
      if (!kand.length) return null;
      let best = null;
      kand.forEach(w => {
        const qa = new THREE.Quaternion().setFromAxisAngle(achse, w);
        o.quaternion.copy(qa.clone().multiply(r.q0)); o.position.copy(r.p0.clone().sub(punkt).applyQuaternion(qa).add(punkt));
        o.updateMatrixWorld(true);
        const c = new THREE.Box3().setFromObject(o).getCenter(new THREE.Vector3());
        const d = Math.hypot(c.x - auge.x, c.z - auge.z);
        if (!best || d > best.d) best = { d, q: o.quaternion.clone(), p: o.position.clone() };
      });
      o.quaternion.copy(best.q); o.position.copy(best.p);
      offen.set(o, r);
    }
    o.updateMatrixWorld(true); cache.clear();
    tuerNah = null; uiZeigen(); melden();
    return { name: o.name, offen: offen.has(o) };
  }
  function tuerenZu() { offen.forEach((r, o) => { o.quaternion.copy(r.q0); o.position.copy(r.p0); o.updateMatrixWorld(true); }); offen.clear(); }
  function tuerHinweis() {
    const o = tuerSuchen(), n = o ? (offen.has(o) ? 'zu' : 'auf') : null;
    if (n !== tuerNah) { tuerNah = n; uiZeigen(); }
  }

  // ---------- Leitern ----------
  // Welche Leiter (und Richtung) passt zur Lage des Spielers? hoch: unten davor stehen; runter: oben am Ausstieg.
  function leiterSuchen() {
    const m = holeModell(); if (!m || !aufstieg.leitern.length) return null;
    m.updateMatrixWorld(true);
    let best = null;
    leitern(m).forEach(L => {
      const d = Math.hypot(auge.x - L.achse[0], auge.z - L.achse[1]);
      const ys = L.halte.map(h => h.y), lo = Math.min(...ys), hi = Math.max(...ys);
      const hoch = d <= LEITER_NAH && fuss < hi - 0.3 && fuss >= lo - 0.5;
      const amHalt = L.halte.some(h => h.y < fuss + 0.3 && h.y > fuss - 0.3 && Math.hypot(auge.x - h.x, auge.z - h.z) <= LEITER_NAH);
      const runter = fuss > lo + 0.3 && fuss <= hi + 0.3 && (d <= LEITER_NAH + 0.4 || amHalt);
      if ((hoch || runter) && (!best || d < best.d)) best = { L, d, hoch, runter };
    });
    return best;
  }
  function leiterBeginnen() {
    const vor = gedrueckt.has('vor'), hoch = gedrueckt.has('hoch'), runter = gedrueckt.has('runter');
    if (!vor && !hoch && !runter) return false;
    const b = leiterSuchen(); if (!b) return false;
    let ok = false;
    if (b.hoch && hoch) ok = true;
    if (b.hoch && vor) {             // mit W nur, wenn man zur Leiter hinsieht (sonst läuft man nur vorbei)
      const zx = b.L.achse[0] - auge.x, zz = b.L.achse[1] - auge.z, n = Math.hypot(zx, zz);
      ok = n < 0.35 || (Math.sin(yaw) * zx + Math.cos(yaw) * zz) / n > 0.3;
    }
    if (b.runter && runter) ok = true;
    if (!ok) return false;
    klettert = { id: b.L.id, achse: b.L.achse, halte: b.L.halte };
    vy = 0; amBoden = false; leiterNah = null; uiZeigen(); melden();
    return true;
  }
  function aussteigen(h) {
    if (h) { auge.x = h.x; auge.z = h.z; fuss = h.y; amBoden = true; }
    else amBoden = false;           // loslassen: fällt
    vy = 0; klettert = null; uiZeigen(); melden();
  }
  function klettern(dt) {
    const L = klettert, ys = L.halte.map(h => h.y), lo = Math.min(...ys), hi = Math.max(...ys);
    if (gedrueckt.has('links') || gedrueckt.has('rechts')) {           // absteigen: nächster Halt, sonst loslassen
      const h = L.halte.reduce((a, h) => (!a || Math.abs(h.y - fuss) < Math.abs(a.y - fuss) ? h : a), null);
      aussteigen(h && Math.abs(h.y - fuss) <= 0.5 ? h : null); return;
    }
    const dir = ((gedrueckt.has('vor') || gedrueckt.has('hoch')) ? 1 : 0) - ((gedrueckt.has('zurueck') || gedrueckt.has('runter')) ? 1 : 0);
    const k = Math.min(1, dt * 6);   // zur Leiter hinziehen
    auge.x += (L.achse[0] - auge.x) * k; auge.z += (L.achse[1] - auge.z) * k;
    fuss += dir * KLETTERN * (gedrueckt.has('schnell') ? 2 : 1) * dt;
    if (dir > 0 && fuss >= hi) aussteigen(L.halte.find(h => h.y === hi));
    else if (dir < 0 && fuss <= lo) aussteigen(L.halte.find(h => h.y === lo));
  }
  function leiterHinweis() {
    const b = aufstieg.leitern.length ? leiterSuchen() : null;
    const n = b ? (b.hoch ? 'hoch' : 'runter') : null;
    if (n !== leiterNah) { leiterNah = n; uiZeigen(); }
  }

  function umsehen(dx, dy) {
    yaw -= dx * DREH;
    pitch = THREE.MathUtils.clamp(pitch - dy * DREH, -PITCH_MAX, PITCH_MAX);
    anwenden();
  }

  function quelle() { return !kollision ? 'frei' : pk ? pk.quelle : (teile.koerper.length ? 'koerper' : 'sichtbar'); }
  function info() {
    return { aktiv, pos: kamera.position.toArray(), ziel: steuerung.target.toArray(), fuss, boden, vy, amBoden,
      klettert: klettert ? klettert.id : null, leiterNah, tuerNah, tuerenOffen: [...offen.keys()].map(o => o.name),
      aufstieg: { treppen: aufstieg.treppen.length, leitern: aufstieg.leitern.length },
      sprung: SPRUNG, jetpack, start: startQuelle,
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
        : klettert ? '<b>🪜 Auf der Leiter</b> – <b>W</b>/<b>E</b> hinauf · <b>S</b>/<b>Q</b> hinunter · <b>A</b>/<b>D</b> absteigen'
        : pk ? '<b>🧱 ' + esc(pk.text) + '</b>' + (teile.koerper.length ? ' – Kollisionsknoten im GLB nicht benutzt' : '')
          + ((pkStand.treppeDurchBox || []).length ? '<br><small>Treppe führt über Prüfkörper (gelten auf der Treppe nicht): '
            + pkStand.treppeDurchBox.map(k => esc(k.treppe) + ' – ' + k.boxen + (k.boxen === 1 ? ' Box' : ' Boxen')).join(', ') + '</small>' : '')
        : q === 'koerper'
          ? '<b>🧱 Kollision an</b> – du prallst an den Kollisionskörpern des Modells ab (' + teile.koerper.length + ')'
          : '<b>⚠ Keine Kollisionskörper im Modell – geprüft wird an der sichtbaren Form</b>')
        + (leiterNah && !klettert && q !== 'frei' ? '<br><b>🪜 Leiter: ' + (leiterNah === 'hoch' ? '<b>W</b>/<b>E</b> hinaufklettern'
          : '<b>Q</b> hinunterklettern') + '</b>' : '')
        + (tuerNah && !klettert && q !== 'frei' ? '<br><b>🚪 <b>F</b>: Tür ' + (tuerNah === 'auf' ? 'öffnen' : 'schließen') + '</b>' : '')
        + '<br><small><b>C</b>: ' + (kollision ? 'freies Fliegen (E/Q hoch/runter)' : 'Kollision an') + ' · <b>Leertaste</b>: springen, in der Luft nochmal + halten = Jetpack'
        + ' · <b>K</b>: Kollisionskörper ' + (zeigen ? 'ausblenden' : 'zeigen') + '</small>';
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
    kollision = !!an; vy = 0; klettert = null; amBoden = false;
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
    dachSetzen(false); tuerenZu();
    aktiv = false; gedrueckt.clear(); zieht = null;
    // EG4: Orbit-Kamera genau wie vor dem Begehen – ohne Dreh-Schwung (Damping) von vorher, ohne hängende Zeiger.
    // Fehlt die gemerkte Kamera oder passt sie nicht mehr zum Modell (anderes Modell geladen), Modell einpassen.
    beruhigen();
    if (orbitGueltig()) {
      kamera.position.copy(orbit.pos); steuerung.target.copy(orbit.ziel); kamera.up.copy(orbit.up);
      kamera.near = orbit.near; kamera.far = orbit.far; kamera.zoom = orbit.zoom; kamera.updateProjectionMatrix();
    } else if (einpassen) einpassen();
    steuerung.enabled = true;
    steuerung.update();
    beruhigen();
    orbit = null;
    element.style.cursor = 'grab';
    uiZeigen();
    tippZeigen('zurueck');
    if (sagen) melden();
    return info();
  }

  // Passt die gemerkte Orbit-Kamera noch? Endliche Werte, Abstand > 0, Ziel nahe am Modell, nicht absurd weit weg.
  function orbitGueltig() {
    if (!orbit) return false;
    const ok = v => v && [v.x, v.y, v.z].every(Number.isFinite);
    if (!ok(orbit.pos) || !ok(orbit.ziel) || !ok(orbit.up) || !(orbit.near > 0) || !(orbit.far > orbit.near)) return false;
    const d = orbit.pos.distanceTo(orbit.ziel);
    if (!(d > 1e-4)) return false;
    const m = holeModell(); if (!m) return true;
    const box = new THREE.Box3().setFromObject(m); if (box.isEmpty()) return true;
    const r = Math.max(...box.getSize(new THREE.Vector3()).toArray(), 0.01);
    return box.clone().expandByScalar(r).containsPoint(orbit.ziel) && d < r * 150;
  }

  // ---------- kurzer Hinweis nach dem Begehen (bzw. bei W A S D ohne Begehen): wie man die Ansicht bewegt ----------
  let tippUhr = null;
  function tippText() {
    const schieben = rechtsVerschiebt() ? 'rechte Taste oder Mausrad gedrückt ziehen' : 'Mausrad gedrückt ziehen';
    return '<b>Zurück in der normalen Ansicht.</b><br>'
      + 'Maus ziehen = <b>drehen</b> · Mausrad = <b>zoomen</b> · ' + schieben + ' = <b>verschieben</b>'
      + ' · <b>W A S D</b> = Ansicht schieben';            // KW1: W A S D schieben auch in der normalen Ansicht
  }
  function tippZeigen(art) {
    const el = document.getElementById('ego_tipp'); if (!el) return;
    el.innerHTML = tippText(art); el.dataset.art = art; el.style.display = 'block';
    clearTimeout(tippUhr); tippUhr = setTimeout(tippWeg, 7000);
  }
  function tippWeg() { const el = document.getElementById('ego_tipp'); if (el) el.style.display = 'none'; clearTimeout(tippUhr); }

  window.addEventListener('keydown', e => {
    if (!aktiv) return;              // KW1: ohne Begehen schieben W A S D die Ansicht (viewer.js)
    if (e.code === 'Escape') { e.preventDefault(); stopp(); return; }
    if (e.code === 'KeyC' && !e.ctrlKey && !e.altKey && !e.metaKey) {
      e.preventDefault(); if (!e.repeat) { kollisionSetzen(!kollision); melden(); } return;
    }
    if (e.code === 'KeyF' && !e.ctrlKey && !e.altKey && !e.metaKey) {
      e.preventDefault(); if (!e.repeat) tuerUmschalten(); return;
    }
    if (e.code === 'KeyK' && !e.ctrlKey && !e.altKey && !e.metaKey) {
      e.preventDefault();
      if (!e.repeat && kollisionZeigen) { kollisionZeigen(!kollisionSichtbar()); uiZeigen(); melden(); }
      return;
    }
    const t = TASTEN[e.code];
    if (t) { if (t === 'sprung' && !e.repeat && !gedrueckt.has(t)) sprungNeu = true; gedrueckt.add(t); e.preventDefault(); }
  });
  window.addEventListener('keyup', e => { const t = TASTEN[e.code]; if (t) gedrueckt.delete(t); });
  window.addEventListener('blur', () => { gedrueckt.clear(); jetpack = false; });
  element.addEventListener('wheel', () => { if (!aktiv) tippWeg(); }, { passive: true });
  element.addEventListener('pointerdown', e => {
    if (!aktiv) { tippWeg(); return; }
    if (e.button !== 0 && e.button !== 2) return;
    zieht = [e.clientX, e.clientY];
    element.focus && element.focus();
  });
  window.addEventListener('pointermove', e => {
    if (!aktiv || !zieht) return;
    umsehen(e.clientX - zieht[0], e.clientY - zieht[1]);
    zieht = [e.clientX, e.clientY];
  });
  window.addEventListener('pointerup', () => { zieht = null; });

  // KW1: Startpunkt beim Einstieg. Blickstrahl der Orbit-Kamera (Mitte des Bildes = Richtung Ziel) gegen die sichtbare
  // Form; ohne Treffer das Orbit-Ziel. Darunter die oberste begehbare Fläche (höchstens Stufenhöhe über dem Punkt).
  // Trifft der Strahl eine Wand, tritt man um den Spielerradius zurück; steckt man dann noch in etwas, wird herausgeschoben.
  // Liegt unter dem Punkt keine Fläche, aber neben/am Modell: Grundebene (boden). Weit weg vom Modell: null (dann der
  // alte Start vor dem Modell).
  function startAmBlick(o, w, box) {
    const richtung = o.ziel.clone().sub(o.pos);
    if (!(richtung.lengthSq() > 1e-12)) return null;
    richtung.normalize();
    const ziele = teile.sicht.filter(m => zaehlt(m, false) && !istGlas(m));
    const rc = new THREE.Raycaster(o.pos.clone(), richtung, 0, Infinity);
    const t = ziele.length ? rc.intersectObjects(ziele, false)[0] : null;
    const p = t ? t.point.clone() : o.ziel.clone();
    const flach = new THREE.Vector3(richtung.x, 0, richtung.z);
    if (t && t.face) {
      const n = t.face.normal.clone().transformDirection(t.object.matrixWorld);
      if (Math.abs(n.y) < 0.6 && flach.lengthSq() > 1e-8) p.addScaledVector(flach.clone().normalize(), -(RADIUS + 0.05));
    }
    const n = w.boden || w;
    let h = bodenHoehe(n, p.x, p.z, p.y + STUFE);
    if (h === null || !Number.isFinite(h)) {
      const r = Math.max(box.max.x - box.min.x, box.max.z - box.min.z, 1) * 0.25 + 1;
      const nah = p.x >= box.min.x - r && p.x <= box.max.x + r && p.z >= box.min.z - r && p.z <= box.max.z + r;
      if (!nah || p.y < boden - 1 || p.y > box.max.y + 1) return null;
      h = boden;
    }
    let x = p.x, z = p.z;
    const raus = eindringen(w, x, z, h + STUFE, h + HOEHE, RADIUS, true);
    if (raus.tiefe > 0 || raus.x !== x || raus.z !== z) {
      x = raus.x; z = raus.z;
      const h2 = bodenHoehe(n, x, z, h + STUFE); if (h2 !== null) h = h2;
    }
    const yaw0 = flach.lengthSq() > 1e-8 ? Math.atan2(flach.x, flach.z) : 0;
    return { x, z, fuss: h, yaw: yaw0, punkt: p.toArray() };
  }

  const api = {
    // Ego-Kamera an: Start am Blickpunkt der Orbit-Kamera (KW1), sonst vor dem Modell (−Z-Seite), Blick auf seine Mitte
    egoStart() {
      if (!aktiv) {                  // EG4: erst Schwung und laufenden Kameraflug beenden, dann die Orbit-Kamera merken
        beruhigen(); tippWeg();
        orbit = { pos: kamera.position.clone(), ziel: steuerung.target.clone(), up: kamera.up.clone(), near: kamera.near,
          far: kamera.far, zoom: kamera.zoom };
      }
      cache.clear(); teileSammeln();
      luecken.durch = 0; luecken.haengen = 0; luecken.orte = []; haengtSeit = 0; letzteDurch = null;
      const box = huelle();
      const leer = box.isEmpty();
      const mitte = leer ? new THREE.Vector3() : box.getCenter(new THREE.Vector3());
      boden = leer ? 0 : Math.min(Math.max(0, box.min.y), box.max.y);      // Grundebene: y = 0 (oder die Unterkante)
      // Abstand: so weit vor der Vorderseite, dass man die Breite des Modells überblickt (2 … 40 m)
      const tiefe = leer ? 2 : THREE.MathUtils.clamp((box.max.x - box.min.x) * 0.8, 2, 40);
      auge.set(mitte.x, 0, (leer ? 0 : box.min.z) - tiefe);
      yaw = 0; pitch = 0; vy = 0; amBoden = true; klettert = null; leiterNah = null; tuerNah = null;
      jetpack = false; sprungNeu = false;
      kollision = true;                                                     // jedes Begehen startet mit Kollision
      aktiv = true;
      steuerung.enabled = false;
      kamera.near = 0.03; kamera.updateProjectionMatrix();
      const w = welt();
      const blick = startArt === 'blick' && orbit && !leer ? startAmBlick(orbit, w, box) : null;
      if (blick) {                   // KW1: dort, wohin die Orbit-Kamera schaut – auf der Fläche darunter, gleiche Blickrichtung
        auge.set(blick.x, 0, blick.z); fuss = blick.fuss; yaw = blick.yaw; startQuelle = 'blick';
      } else {
        fuss = bodenBei(auge.x, auge.z, boden, w); startQuelle = 'vorne';
        // leicht auf die Modellmitte neigen (nicht zu steil)
        if (!leer) pitch = THREE.MathUtils.clamp(Math.atan2(mitte.y - (fuss + AUGENHOEHE), mitte.z - auge.z), -0.35, 0.35);
      }
      anwenden();
      element.style.cursor = 'move';
      if (element.focus) { element.tabIndex = element.tabIndex >= 0 ? element.tabIndex : 0; element.focus(); }
      uiZeigen();
      return info();
    },
    egoStopp() { return stopp(false); },
    egoTipp() { const el = document.getElementById('ego_tipp');
      return { sichtbar: !!(el && el.style.display === 'block'), art: el ? el.dataset.art || '' : '', text: el ? el.textContent : '' }; },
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
      aufstieg = { treppen: (daten && daten.treppen) || [], leitern: (daten && daten.leitern) || [] }; rampenCache = null;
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
      fuss = pos[1] - AUGENHOEHE; vy = 0; klettert = null;
      if (kollision && fuss - bodenBei(auge.x, auge.z, fuss, welt()) > STUFE) { kollisionSetzen(false); melden(); }
      anwenden();
      return info();
    },
    // für Tests und Fernsteuerung: Taste halten/lösen, Zeit vorrücken, umsehen (Pixel)
    egoTaste(name, an) { const t = TASTEN[name] || name; if (an && t === 'sprung' && !gedrueckt.has(t)) sprungNeu = true;
      if (an) gedrueckt.add(t); else gedrueckt.delete(t); return [...gedrueckt]; },
    // Start beim Begehen: 'blick' (wohin die Orbit-Kamera schaut, Standard) oder 'vorne' (vor dem Modell, wie früher)
    egoStartArt(art) { if (art === 'blick' || art === 'vorne') startArt = art; return startArt; },
    egoSchritt(sek) { const n = Math.max(1, Math.ceil(sek / 0.05)); for (let i = 0; i < n; i++) schritt(sek / n); return info(); },
    egoUmsehen(dx, dy) { umsehen(dx, dy); return info(); },
    egoTuer() { return tuerUmschalten(); },
    // Treppen-Rampen und Leitern in Weltkoordinaten (Tests, Anzeige)
    egoAufstiege() {
      const m = holeModell(); if (!m) return { treppen: [], leitern: [] };
      m.updateMatrixWorld(true);
      return { treppen: aufstieg.treppen.length ? rampen(m).rampen.map(r => ({ id: r.id, von: r.von, nach: r.nach })) : [],
        leitern: leitern(m).map(L => ({ id: L.id, achse: L.achse, halte: L.halte.map(h => h.toArray()) })) };
    },
  };
  // Ruhestellung merken (vor dem ersten Zustand): Boxen mit Knotenbezug gelten für sie
  function geladen(m) {
    if (!m) return;
    m.updateMatrixWorld(true);
    const inv = m.matrixWorld.clone().invert();
    m.traverse(o => { o.userData.ruheLokal = inv.clone().multiply(o.matrixWorld); });
    pkStatisch = null; rampenCache = null; offen.clear(); anzeigeWeg();
  }
  return { api, schritt, aktiv: () => aktiv, stopp, uiZeigen, geladen, anzeigeAktualisieren };
}
