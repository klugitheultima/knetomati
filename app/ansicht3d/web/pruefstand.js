// Knet-O-MatI 3D-Ansicht, Prüfstand: Schadenszustände umschalten (KHR_node_visibility / extras.zustand),
// Kollisionsboxen aus beilagen/zustaende.json als Drahtgitter, Bruchstücke farbig absetzen.
// Welche Zustände es gibt und was geprüft wird, liest Python (core/dienste/pruefstand.py); hier wird nur angezeigt.
import * as THREE from 'three';
import { findeKnoten } from './bewegung.js';

const BRUCH_FARBEN = [0xff8a2a, 0x00f0ff, 0xff2bd6, 0x7dff6a, 0xffd400, 0x8a7dff, 0xff5c7a, 0x3ad1a0];
const BOX_FARBE = 0xffd400;

function zustandVon(o) {
  const u = o.userData || {};
  if (typeof u.zustand === 'string' && u.zustand) return u.zustand;
  if (u.zerstoert === true || /_zerstoert$/.test(o.name || '')) return 'zerstoert';
  return null;
}
function basisName(o, z) {
  const n = o.name || '';
  if (z === 'intakt') return n;
  for (const e of ['_' + z, '_zerstoert']) if (n.endsWith(e)) return n.slice(0, -e.length);
  return n;
}

// Zustände über extras/Knotennamen (ohne KHR_node_visibility): Wrack, Schaden-Zusatz, Gerüst und Betriebsteile sind im
// Grundzustand ausgeblendet – sonst lägen Wrack und intaktes Modell übereinander. Bauphasen bleiben sichtbar.
const SONDER_NAMEN = { zerstoert: 'zerstoert', destroyed: 'zerstoert', damage: 'damage', geruest: 'geruest', betrieb: 'betrieb' };
function sonderArt(o) {
  const u = o.userData || {};
  if (u.zustand) return null;
  if (u.damage_only) return 'zerstoert';
  if (u.build_only) return 'geruest';
  if (u.state_only) return 'betrieb';
  if (u.phase_id !== undefined) return 'phase';
  const n = String(o.name || '').toLowerCase().replace(/_\d+$/, '');
  return SONDER_NAMEN[n] || null;
}

export function erstellePruefstand({ holeModell, istKollision, neuFaerben }) {
  let gruppen = [];            // [{basis, eltern, knoten: Map(zustand -> Object3D)}]
  let aktuell = 'intakt';
  let bruchFarbig = false;
  let boxen = null;            // THREE.Group mit den Kollisionsboxen (Kind des Modells)
  let sonder = [];             // Knoten mit Zuständen über extras/Knotennamen
  let planSichtbar = [];
  let grundriss = null;        // THREE.Group mit den Linienzügen der Grundriss-Beilage (Kind des Modells)
  const bruchMats = BRUCH_FARBEN.map(c => new THREE.MeshStandardMaterial({ color: c, roughness: 0.55, metalness: 0.05,
    emissive: c, emissiveIntensity: 0.18 }));

  function sammeln(modell) {
    const karte = new Map();
    if (!modell) return [];
    modell.traverse(o => {
      const z = zustandVon(o); if (!z) return;
      const key = (o.parent ? o.parent.uuid : '') + '|' + basisName(o, z);
      if (!karte.has(key)) karte.set(key, { basis: basisName(o, z), eltern: o.parent, knoten: new Map() });
      const g = karte.get(key); if (!g.knoten.has(z)) g.knoten.set(z, o);
    });
    // Basisknoten ohne extras.zustand neben Zustands-Geschwistern: gilt als intakt
    karte.forEach(g => {
      if (g.knoten.has('intakt') || !g.eltern) return;
      const b = g.eltern.children.find(c => c.name === g.basis);
      if (b && ![...g.knoten.values()].includes(b)) g.knoten.set('intakt', b);
    });
    // Grundzustand: intakt – oder (eigene Zustandsnamen wie aus/aktiv) der Zustand, der beim Laden sichtbar ist
    karte.forEach(g => {
      if (g.knoten.has('intakt')) { g.grund = 'intakt'; return; }
      const s = [...g.knoten.entries()].find(([, o]) => o.visible && !o.userData.ausgeblendet);
      g.grund = s ? s[0] : [...g.knoten.keys()][0];
    });
    return [...karte.values()].filter(g => g.knoten.size >= 2 || ![...g.knoten.keys()].every(z => z === 'intakt'));
  }

  function zeigen(o, an) {
    o.visible = an;
    o.traverse(c => {
      if (istKollision(c)) return;                     // echte Kollisionskörper bleiben, was sie sind
      c.userData.istKollision = !an; c.userData.ausgeblendet = !an;
    });
  }

  function anwenden() {
    gruppen.forEach(g => {
      const ziel = g.knoten.get(aktuell) || g.knoten.get(g.grund);
      g.knoten.forEach(o => zeigen(o, o === ziel));
    });
    if (boxen) boxen.visible = true;
    neuFaerben && neuFaerben();
  }

  function dreiecke() {
    const m = holeModell(); let tri = 0; if (!m) return 0;
    m.traverse(o => {
      if (!o.isMesh || o.userData.istKollision) return;
      for (let k = o; k; k = k.parent) { if (k.visible === false) return; if (k === m) break; }
      const g = o.geometry; tri += (g.index ? g.index.count : g.attributes.position.count) / 3;
    });
    return Math.round(tri);
  }

  function bruchstueckVon(o, modell) {
    for (let k = o; k && k !== modell; k = k.parent) if (k.userData && k.userData.bruchstueck) return k;
    return null;
  }

  const api = {
    // Zustand für alle Objekte mit Zuständen (Objekte ohne diesen Zustand bleiben intakt)
    // plan (aus Python, für Zustände über extras): {zeigen: [pfad], verbergen: [pfad]} – Eltern vor Kindern
    schadenSetzen(z, plan) {
      aktuell = z || 'intakt'; anwenden();
      const m = holeModell(); planSichtbar = [];
      if (m && plan) {
        (plan.zeigen || []).forEach(p => { const o = findeKnoten(m, p); if (o) { zeigen(o, true); planSichtbar.push(o.name); } });
        (plan.verbergen || []).forEach(p => { const o = findeKnoten(m, p); if (o) zeigen(o, false); });
        neuFaerben && neuFaerben();
      }
      return api.schadenInfo();
    },
    schadenInfo() {
      const sichtbar = [], alle = new Set();
      gruppen.forEach(g => g.knoten.forEach((o, z) => { alle.add(z); if (o.visible) sichtbar.push(o.name); }));
      planSichtbar.forEach(n => sichtbar.includes(n) || sichtbar.push(n));
      return { zustand: aktuell, zustaende: [...alle], sichtbar, sonder: sonder.length, dreiecke: dreiecke(), boxen: boxen ? boxen.children.length : 0,
        bruchFarbig, objekte: gruppen.length };
    },
    // Kollisionsboxen (lokale Modellmeter): [{mitte, groesse, drehung_y}] – leer/null blendet aus
    kollisionsBoxen(liste) {
      const m = holeModell();
      if (boxen) { boxen.parent && boxen.parent.remove(boxen); boxen.traverse(o => o.geometry && o.geometry.dispose()); boxen = null; }
      if (!m || !liste || !liste.length) return 0;
      boxen = new THREE.Group(); boxen.name = 'pruefstand_boxen';
      const mat = new THREE.LineBasicMaterial({ color: BOX_FARBE, transparent: true, opacity: 0.95, depthTest: false, fog: false });
      liste.forEach(b => {
        const g = b.groesse || [1, 1, 1];
        const l = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(g[0] || 1e-3, g[1] || 1e-3, g[2] || 1e-3)), mat);
        l.position.set(...(b.mitte || [0, 0, 0])); l.rotation.y = +b.drehung_y || 0; l.renderOrder = 16;
        l.userData.istKollision = true; boxen.add(l);
      });
      boxen.userData.istKollision = true;
      m.add(boxen);
      return boxen.children.length;
    },
    bruchFarbig(an) { bruchFarbig = !!an; neuFaerben && neuFaerben(); return bruchFarbig; },
    // Grundriss-Overlay (core/dienste/grundriss.overlay_linien): [{punkte: [[x,y,z]…], farbe, geschlossen, ok, art}]
    // in Modellmetern, über das Modell gezeichnet (ohne Tiefentest); leer/null blendet aus
    grundrissLinien(liste) {
      const m = holeModell();
      if (grundriss) {
        grundriss.parent && grundriss.parent.remove(grundriss);
        grundriss.traverse(o => { o.geometry && o.geometry.dispose(); o.material && o.material.dispose(); });
        grundriss = null;
      }
      if (!m || !liste || !liste.length) return 0;
      grundriss = new THREE.Group(); grundriss.name = 'pruefstand_grundriss';
      liste.forEach(e => {
        const pkte = (e.punkte || []).map(p => new THREE.Vector3(+p[0] || 0, +p[1] || 0, +p[2] || 0));
        if (pkte.length < 2) return;
        const fehler = e.ok === false;
        const mat = new THREE.LineBasicMaterial({ color: new THREE.Color(e.farbe || '#ffffff'), transparent: true,
          opacity: fehler ? 1.0 : 0.9, depthTest: false, fog: false });
        const geo = new THREE.BufferGeometry().setFromPoints(pkte);
        const l = e.geschlossen === false ? new THREE.Line(geo, mat) : new THREE.LineLoop(geo, mat);
        l.renderOrder = fehler ? 19 : 18; l.userData.istKollision = true;
        l.userData.grundriss = { art: e.art, ok: e.ok, name: e.name };
        grundriss.add(l);
      });
      grundriss.userData.istKollision = true;
      m.add(grundriss);
      return grundriss.children.length;
    },
    grundrissInfo() {
      if (!grundriss || !grundriss.parent) return { linien: 0, rot: 0, arten: {} };
      const arten = {}; let rot = 0;
      grundriss.children.forEach(l => { const g = l.userData.grundriss || {}; arten[g.art] = (arten[g.art] || 0) + 1;
        if (g.ok === false) rot++; });
      return { linien: grundriss.children.length, rot, arten };
    },
  };

  return {
    api,
    // ruhe: Pfade aus zustaende.ruhe_verbergen (Regelsatz des Projekts) – gehen vor der eigenen Erkennung
    geladen(modell, ruhe) {
      boxen = null; grundriss = null; aktuell = 'intakt'; planSichtbar = []; gruppen = sammeln(modell);
      sonder = [];
      if (modell && ruhe && ruhe.length) {
        ruhe.forEach(p => { const o = findeKnoten(modell, p); if (o) { sonder.push([o, 'regel']); zeigen(o, false); } });
        return;
      }
      // nur der oberste Knoten zählt (Netze mit mehreren Teilen heißen im Viewer „Zerstoert_1“ … – das sind Kinder)
      const drin = new Set();
      if (modell) modell.traverse(o => {
        if (o.parent && drin.has(o.parent)) { drin.add(o); return; }
        const a = sonderArt(o); if (!a) return;
        sonder.push([o, a]);
        if (a !== 'phase') drin.add(o);                  // unter Bauphasen liegen weitere Kennzeichen (z. B. Betrieb)
      });
      sonder.forEach(([o, a]) => { if (a !== 'phase') zeigen(o, false); });
    },
    // nach modusAnwenden: Bruchstücke farbig (je Stück eine Farbe)
    farbenAnwenden(originale) {
      const m = holeModell(); if (!m || !bruchFarbig) return;
      const nr = new Map();
      m.traverse(o => {
        if (!o.isMesh || o.userData.istKollision || o.userData.rot) return;
        const b = bruchstueckVon(o, m); if (!b) return;
        if (!nr.has(b)) nr.set(b, nr.size);
        if (!originale.has(o)) originale.set(o, o.material);
        o.material = bruchMats[nr.get(b) % bruchMats.length];
      });
    },
  };
}
