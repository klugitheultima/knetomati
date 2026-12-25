// Knet-O-MatI 3D-Ansicht: Ego-Kamera (Augenhöhe 1,7 m), um Modelle wie im Ego-Modus eines Spiels zu begehen.
// WASD/Pfeiltasten laufen (1,5 m/s, mit Umschalt schneller), Maus ziehen (links oder rechts) sieht sich um,
// Esc führt zurück zur Orbit-Kamera. Einfaches Kollidieren mit dem Boden (höchste Fläche unter den Füßen, Stufen bis
// 0,5 m); durch Wände gehen ist erlaubt. Start vor dem Modell auf der −Z-Seite mit Blick darauf (+Z).
import * as THREE from 'three';

export const AUGENHOEHE = 1.7;
export const TEMPO = 1.5;            // m/s
export const SCHNELL = 3;            // Faktor mit Umschalt
const STUFE = 0.5;                   // so hoch darf eine Fläche über den Füßen liegen, um darauf zu treten
const DREH = 0.0045;                 // rad je Pixel
const PITCH_MAX = THREE.MathUtils.degToRad(85);
const TASTEN = {
  KeyW: 'vor', ArrowUp: 'vor', KeyS: 'zurueck', ArrowDown: 'zurueck',
  KeyA: 'links', ArrowLeft: 'links', KeyD: 'rechts', ArrowRight: 'rechts',
  ShiftLeft: 'schnell', ShiftRight: 'schnell',
};

export function erstelleEgo({ kamera, steuerung, element, holeModell, sende }) {
  let aktiv = false;
  let yaw = 0, pitch = 0, fuss = 0, boden = 0;
  const auge = new THREE.Vector3();
  const gedrueckt = new Set();
  let orbit = null;                  // gemerkte Orbit-Kamera {pos, ziel, near}
  let zieht = null;
  const strahl = new THREE.Raycaster();
  const unten = new THREE.Vector3(0, -1, 0);

  function vorne() { return new THREE.Vector3(Math.sin(yaw) * Math.cos(pitch), Math.sin(pitch), Math.cos(yaw) * Math.cos(pitch)); }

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

  // Boden unter (x, z): höchste sichtbare Fläche bis STUFE über den Füßen, sonst die Grundebene
  function bodenBei(x, z, fussAlt) {
    const m = holeModell();
    if (!m) return boden;
    strahl.set(new THREE.Vector3(x, fussAlt + STUFE, z), unten);
    strahl.far = 1e5;
    const t = strahl.intersectObject(m, true).filter(h => {
      if (h.object.userData.istKollision) return false;
      for (let k = h.object; k; k = k.parent) { if (k.visible === false) return false; if (k === m) break; }
      return true;
    });
    return t.length ? Math.max(t[0].point.y, boden - 50) : boden;
  }

  function anwenden() {
    auge.y = fuss + AUGENHOEHE;
    kamera.position.copy(auge);
    const ziel = auge.clone().add(vorne());
    kamera.up.set(0, 1, 0);
    kamera.lookAt(ziel);
    steuerung.target.copy(ziel);     // Ansichtswürfel und Markierungen rechnen mit dem Ziel
  }

  function schritt(dt) {
    if (!aktiv || !dt) return;
    let v = 0, s = 0;
    if (gedrueckt.has('vor')) v += 1;
    if (gedrueckt.has('zurueck')) v -= 1;
    if (gedrueckt.has('rechts')) s += 1;
    if (gedrueckt.has('links')) s -= 1;
    if (v || s) {
      const f = new THREE.Vector3(Math.sin(yaw), 0, Math.cos(yaw));
      const r = new THREE.Vector3(-f.z, 0, f.x);
      const weg = f.multiplyScalar(v).add(r.multiplyScalar(s));
      weg.normalize().multiplyScalar(TEMPO * (gedrueckt.has('schnell') ? SCHNELL : 1) * dt);
      auge.x += weg.x; auge.z += weg.z;
    }
    fuss = bodenBei(auge.x, auge.z, fuss);
    anwenden();
  }

  function umsehen(dx, dy) {
    yaw -= dx * DREH;
    pitch = THREE.MathUtils.clamp(pitch - dy * DREH, -PITCH_MAX, PITCH_MAX);
    anwenden();
  }

  function info() {
    return { aktiv, pos: kamera.position.toArray(), ziel: steuerung.target.toArray(), fuss, boden,
      yaw: THREE.MathUtils.radToDeg(yaw), pitch: THREE.MathUtils.radToDeg(pitch), augenhoehe: AUGENHOEHE, tempo: TEMPO };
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

  function stopp(melden = true) {
    if (!aktiv) return info();
    dachSetzen(false);
    aktiv = false; gedrueckt.clear(); zieht = null;
    steuerung.enabled = true;
    if (orbit) {
      kamera.position.copy(orbit.pos); steuerung.target.copy(orbit.ziel);
      kamera.near = orbit.near; kamera.updateProjectionMatrix(); steuerung.update();
    }
    element.style.cursor = 'grab';
    if (melden) sende('egoStand', JSON.stringify(info()));
    return info();
  }

  window.addEventListener('keydown', e => {
    if (!aktiv) return;
    if (e.code === 'Escape') { e.preventDefault(); stopp(); return; }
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
      const box = huelle();
      const leer = box.isEmpty();
      const mitte = leer ? new THREE.Vector3() : box.getCenter(new THREE.Vector3());
      boden = leer ? 0 : Math.min(Math.max(0, box.min.y), box.max.y);      // Grundebene: y = 0 (oder die Unterkante)
      // Abstand: so weit vor der Vorderseite, dass man die Breite des Modells überblickt (2 … 40 m)
      const tiefe = leer ? 2 : THREE.MathUtils.clamp((box.max.x - box.min.x) * 0.8, 2, 40);
      auge.set(mitte.x, 0, (leer ? 0 : box.min.z) - tiefe);
      yaw = 0; pitch = 0;
      aktiv = true;
      steuerung.enabled = false;
      kamera.near = 0.03; kamera.updateProjectionMatrix();
      fuss = bodenBei(auge.x, auge.z, boden);
      // leicht auf die Modellmitte neigen (nicht zu steil)
      if (!leer) pitch = THREE.MathUtils.clamp(Math.atan2(mitte.y - (fuss + AUGENHOEHE), mitte.z - auge.z), -0.35, 0.35);
      anwenden();
      element.style.cursor = 'move';
      if (element.focus) { element.tabIndex = element.tabIndex >= 0 ? element.tabIndex : 0; element.focus(); }
      return info();
    },
    egoStopp() { return stopp(false); },
    dachAusblenden(an) { return dachSetzen(!!an && aktiv); },
    dachInfo() { return { aus: dachWeg.length, namen: dachWeg.map(o => o.name) }; },
    egoInfo: info,
    // Kamera einer Markierung wiederherstellen: Augenposition und Blickziel
    egoSetzen(pos, ziel) {
      if (!aktiv) api.egoStart();
      auge.set(...pos);
      const d = new THREE.Vector3(...ziel).sub(auge);
      if (d.lengthSq() > 1e-9) {
        d.normalize(); yaw = Math.atan2(d.x, d.z); pitch = THREE.MathUtils.clamp(Math.asin(d.y), -PITCH_MAX, PITCH_MAX);
      }
      fuss = pos[1] - AUGENHOEHE;
      anwenden();
      return info();
    },
    // für Tests und Fernsteuerung: Taste halten/lösen, Zeit vorrücken, umsehen (Pixel)
    egoTaste(name, an) { const t = TASTEN[name] || name; if (an) gedrueckt.add(t); else gedrueckt.delete(t); return [...gedrueckt]; },
    egoSchritt(sek) { const n = Math.max(1, Math.ceil(sek / 0.05)); for (let i = 0; i < n; i++) schritt(sek / n); return info(); },
    egoUmsehen(dx, dy) { umsehen(dx, dy); return info(); },
  };
  return { api, schritt, aktiv: () => aktiv, stopp };
}
