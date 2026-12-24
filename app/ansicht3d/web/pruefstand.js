// Knet-O-MatI 3D-Ansicht, Prüfstand: Schadenszustände umschalten (KHR_node_visibility / extras.zustand),
// Kollisionsboxen aus beilagen/zustaende.json als Drahtgitter, Bruchstücke farbig absetzen.
// Welche Zustände es gibt und was geprüft wird, liest Python (core/dienste/pruefstand.py); hier wird nur angezeigt.
import * as THREE from 'three';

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

export function erstellePruefstand({ holeModell, istKollision, neuFaerben }) {
  let gruppen = [];            // [{basis, eltern, knoten: Map(zustand -> Object3D)}]
  let aktuell = 'intakt';
  let bruchFarbig = false;
  let boxen = null;            // THREE.Group mit den Kollisionsboxen (Kind des Modells)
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
      if (b) g.knoten.set('intakt', b);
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
      const ziel = g.knoten.get(aktuell) || g.knoten.get('intakt');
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
    schadenSetzen(z) { aktuell = z || 'intakt'; anwenden(); return api.schadenInfo(); },
    schadenInfo() {
      const sichtbar = [], alle = new Set();
      gruppen.forEach(g => g.knoten.forEach((o, z) => { alle.add(z); if (o.visible) sichtbar.push(o.name); }));
      return { zustand: aktuell, zustaende: [...alle], sichtbar, dreiecke: dreiecke(), boxen: boxen ? boxen.children.length : 0,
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
  };

  return {
    api,
    geladen(modell) { boxen = null; aktuell = 'intakt'; gruppen = sammeln(modell); },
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
