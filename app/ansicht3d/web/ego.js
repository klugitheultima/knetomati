// Knet-O-MatI 3D-Ansicht: Ego-Kamera (Augenhöhe 1,7 m), um Modelle wie im Ego-Modus eines Spiels zu begehen.
// WASD/Pfeiltasten laufen (1,5 m/s, mit Umschalt schneller), Maus ziehen (links oder rechts) sieht sich um,
// Esc führt zurück zur Orbit-Kamera. Start vor dem Modell auf der −Z-Seite mit Blick darauf (+Z).
// Kollision (Taste C schaltet auf freies Fliegen um): Der Spieler ist ein Zylinder (Radius 0,3 m, Höhe 1,8 m), gleitet an
// Wänden entlang, fällt auf den Boden und steigt Stufen bis 0,35 m. Hat das Modell Kollisionskörper (Godot-Suffixe
// -colonly/-convcolonly …), prallt man genau an diesen ab – so lassen sich die Boxen prüfen; sonst an der sichtbaren Form.
// Taste K blendet die Kollisionskörper als magentafarbenes Gitter ein. Mit Kollisionskörpern zählt ein kleines Feld
// mögliche Lücken: durch eine sichtbare Wand gelaufen bzw. an etwas Unsichtbarem hängen geblieben.
import * as THREE from 'three';
import { netzBauen, bewegen, bodenHoehe, eindringen, streckeTrifft } from './kollision.js';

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

export function erstelleEgo({ kamera, steuerung, element, holeModell, sende, istKollision, istAusgeblendet,
  istGlas = () => false, kollisionZeigen, kollisionSichtbar }) {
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
  const hatKoerper = () => teile.koerper.length > 0;
  function welt() {
    const m = holeModell();
    if (m !== teile.modell) { cache.clear(); teileSammeln(); }
    if (m) m.updateMatrixWorld(true);
    const w = netze(hatKoerper());
    w.boden = netze(hatKoerper(), true);
    return w;
  }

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

  function quelle() { return !kollision ? 'frei' : (hatKoerper() ? 'koerper' : 'sichtbar'); }
  function info() {
    return { aktiv, pos: kamera.position.toArray(), ziel: steuerung.target.toArray(), fuss, boden,
      yaw: THREE.MathUtils.radToDeg(yaw), pitch: THREE.MathUtils.radToDeg(pitch), augenhoehe: AUGENHOEHE, tempo: TEMPO,
      kollision, quelle: quelle(), koerper: teile.koerper.length, radius: RADIUS, hoehe: HOEHE, stufe: STUFE,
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
      ui.status.innerHTML = (q === 'frei'
        ? '<b>🕊 Freies Fliegen</b> – durch Wände, ohne Schwerkraft · <b>E</b>/<b>Q</b> hoch/runter'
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
  return { api, schritt, aktiv: () => aktiv, stopp, uiZeigen };
}
