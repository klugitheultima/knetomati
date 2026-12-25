// Knet-O-MatI 3D-Ansicht: Zustände (Ruhe, ausgefahren, ausgeklappt …) direkt im Bild.
// Ein Zustand ist eine Stellung aus einem Clip ({clip, stelle|zeit}) oder aus Gelenkwerten ({gelenke: {name: wert}});
// null heißt Ruhe (Stellung aus der Datei). Welche Zustände es gibt, ermittelt Python (core/dienste/zustaende.py).
// Der Zustand gilt für beide Seiten im Vergleich (Seite „a“ = gezeigte Version, „b“ = Vergleichsversion).
import * as THREE from 'three';
import { findeKnoten } from './bewegung.js';

const sauber = n => THREE.PropertyBinding.sanitizeNodeName(n || '');
const ease = k => (k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2);
const WEICH_MS = 520, START_MS = 260, GELENK_MS = 1400;

export function erstelleZustaende({ sende }) {
  const seiten = new Map();     // 'a' | 'b' -> {modell, clips, ruhe: Map(obj -> {p,q,s}), folge: [], schritt, mixer, aktion}
  let defs = [];                // Gelenk-Definitionen [{name, knoten, art, achse, punkt}]
  let liste = [];               // alle Zustände des Modells (ohne Ruhe) – für die Hülle beim Einpassen
  let aktuell = null;           // gewählter Zustand (null = Ruhe)
  let spielt = null;            // Name des gerade abgespielten Clips bzw. 'gelenke'

  const lese = o => ({ p: o.position.clone(), q: o.quaternion.clone(), s: o.scale.clone() });
  function schnappschuss(s) { const m = new Map(); s.ruhe.forEach((_, o) => m.set(o, lese(o))); return m; }
  function setzen(s, karte) { karte.forEach((v, o) => { o.position.copy(v.p); o.quaternion.copy(v.q); o.scale.copy(v.s); }); }
  const finde = findeKnoten;
  function ruheWelt(s, o) {       // Weltmatrix eines Knotens in Ruhestellung (ohne die Szene anzufassen)
    const m = new THREE.Matrix4(), kette = [];
    for (let k = o; k; k = k.parent) { kette.push(k); if (k === s.modell) break; }
    kette.reverse().forEach(k => {
      const r = s.ruhe.get(k); const l = new THREE.Matrix4();
      if (r) l.compose(r.p, r.q, r.s); else l.copy(k.matrix);
      m.multiply(l);
    });
    if (s.modell.parent) { s.modell.parent.updateWorldMatrix(true, false); m.premultiply(s.modell.parent.matrixWorld); }
    return m;
  }

  // Zielstellung aller Knoten für einen Zustand (ausgehend von der Ruhe)
  function ziel(s, spec) {
    const z = new Map(); s.ruhe.forEach((r, o) => z.set(o, { p: r.p.clone(), q: r.q.clone(), s: r.s.clone() }));
    if (!spec) return z;
    if (spec.clip) {
      const c = s.clips.find(x => x.name === spec.clip);
      if (!c) return z;                                   // diese Version kennt den Clip nicht: bleibt in Ruhe
      const t = spec.stelle === 'ende' ? c.duration : spec.stelle === 'mitte' ? c.duration / 2 : spec.stelle === 'anfang' ? 0 : Math.min(+spec.zeit || 0, c.duration);
      c.tracks.forEach(tr => {
        const pn = THREE.PropertyBinding.parseTrackName(tr.name);
        const o = THREE.PropertyBinding.findNode(s.modell, pn.nodeName); const e = o && z.get(o);
        if (!e) return;
        const w = tr.createInterpolant().evaluate(t);
        if (pn.propertyName === 'position') e.p.fromArray(w);
        else if (pn.propertyName === 'quaternion') e.q.fromArray(w).normalize();
        else if (pn.propertyName === 'scale') e.s.fromArray(w);
      });
      return z;
    }
    if (spec.gelenke) {
      Object.entries(spec.gelenke).forEach(([name, wert]) => {
        const g = defs.find(d => d.name === name); if (!g) return;
        const o = finde(s.modell, g.knoten); const e = o && z.get(o); if (!e) return;
        const elternW = o.parent && o !== s.modell ? ruheWelt(s, o.parent) : new THREE.Matrix4();
        const inv = elternW.clone().invert();
        const r = s.ruhe.get(o); const L0 = new THREE.Matrix4().compose(r.p, r.q, r.s);
        const achse = new THREE.Vector3(...(g.achse || [0, 1, 0])).normalize().transformDirection(inv);
        const punktW = g.punkt ? new THREE.Vector3(...g.punkt) : new THREE.Vector3().setFromMatrixPosition(ruheWelt(s, o));
        const punkt = punktW.applyMatrix4(inv);
        const M = new THREE.Matrix4();
        if (g.art === 'schiene') M.makeTranslation(achse.x * wert, achse.y * wert, achse.z * wert);
        else M.makeTranslation(punkt.x, punkt.y, punkt.z).multiply(new THREE.Matrix4().makeRotationAxis(achse, THREE.MathUtils.degToRad(+wert || 0)))
          .multiply(new THREE.Matrix4().makeTranslation(-punkt.x, -punkt.y, -punkt.z));
        M.multiply(L0).decompose(e.p, e.q, e.s);
      });
    }
    return z;
  }

  // ---------- Ablauf je Seite: Folge aus weichen Übergängen und Clips ----------
  function mixerStopp(s) {
    if (!s.mixer) return;
    const stand = schnappschuss(s);       // der Mixer setzt beim Stoppen die Ausgangswerte zurück – Stellung halten
    s.mixer.stopAllAction(); s.mixer.uncacheRoot(s.modell); s.mixer = null; s.aktion = null;
    setzen(s, stand);
  }
  function abbrechen(s) { s.folge = []; s.schritt = null; mixerStopp(s); }
  function weich(zielKarte, dauer) { return { art: 'weich', ziel: zielKarte, dauer }; }
  function starten(s) {
    s.schritt = s.folge.shift() || null;
    if (!s.schritt) return;
    const st = s.schritt; st.t0 = performance.now();
    if (st.art === 'weich') st.von = schnappschuss(s);
    if (st.art === 'clip') {
      const c = s.clips.find(x => x.name === st.name);
      if (!c) { starten(s); return; }
      s.mixer = new THREE.AnimationMixer(s.modell);
      s.aktion = s.mixer.clipAction(c); s.aktion.setLoop(THREE.LoopOnce, 1); s.aktion.clampWhenFinished = true;
      s.aktion.reset().play(); st.dauer = c.duration * 1000;
    }
  }
  function schrittSeite(s, dt) {
    if (!s.schritt && s.folge.length) starten(s);
    const st = s.schritt; if (!st) return;
    if (st.art === 'weich') {
      const k = st.dauer > 0 ? Math.min((performance.now() - st.t0) / st.dauer, 1) : 1, e = ease(k);
      st.ziel.forEach((z, o) => { const v = st.von.get(o); if (!v) return;
        o.position.lerpVectors(v.p, z.p, e); o.quaternion.slerpQuaternions(v.q, z.q, e); o.scale.lerpVectors(v.s, z.s, e); });
      if (k >= 1) { s.schritt = null; if (s.folge.length) starten(s); }
    } else if (st.art === 'clip') {
      if (s.mixer) s.mixer.update(dt);
      if (!s.aktion || s.aktion.time >= s.aktion.getClip().duration - 1e-6 || !s.aktion.isRunning()) {
        mixerStopp(s); s.schritt = null; if (s.folge.length) starten(s);
      }
    }
  }

  function fertigMelden() {
    if (!spielt) return;
    const laeuft = [...seiten.values()].some(s => s.schritt || s.folge.length);
    if (!laeuft) { spielt = null; sende('zustandStand', JSON.stringify(info())); }
  }
  function info() {
    return { zustand: aktuell, spielt, seiten: [...seiten.keys()],
      clips: seiten.get('a') ? seiten.get('a').clips.map(c => ({ name: c.name, dauer: c.duration })) : [],
      laeuft: [...seiten.values()].some(s => !!(s.schritt || s.folge.length)) };
  }

  const api = {
    zustandDefinieren(gelenke, zustaende) { defs = Array.isArray(gelenke) ? gelenke : []; liste = Array.isArray(zustaende) ? zustaende : []; },
    // spec: Zustand (null = Ruhe); weich: mit Übergang (sonst sofort)
    zustand(spec, weichAn = true) {
      aktuell = spec || null; spielt = null;
      seiten.forEach(s => { abbrechen(s); const z = ziel(s, aktuell);
        if (weichAn) { s.folge = [weich(z, WEICH_MS)]; } else setzen(s, z); });
      return true;
    },
    // Einmal abspielen: Clip (oder bei Gelenk-Zuständen langsam aus der Ruhe) und danach im gewählten Zustand stehen bleiben
    zustandAbspielen(spec, clipName) {
      const name = clipName || (spec && spec.clip) || null;
      if (!seiten.size || (!name && !(spec && spec.gelenke))) return false;
      aktuell = spec || null;                 // danach steht das Modell in diesem Zustand
      spielt = name || 'gelenke';
      seiten.forEach(s => {
        abbrechen(s);
        if (name && name !== 'gelenke' && s.clips.find(x => x.name === name)) {
          s.folge = [weich(ziel(s, { clip: name, stelle: 'anfang' }), START_MS), { art: 'clip', name }, weich(ziel(s, aktuell), WEICH_MS)];
        } else if (spec && spec.gelenke) {
          s.folge = [weich(ziel(s, null), START_MS), weich(ziel(s, spec), GELENK_MS)];
        } else s.folge = [weich(ziel(s, aktuell), WEICH_MS)];
      });
      sende('zustandStand', JSON.stringify(info()));
      return true;
    },
    // Clip-Leiste: Zwischenstellung zwischen Ruhe (k = 0) und dem Zustand (k = 1) – für Gelenk-Zustände ohne Clip
    zustandAnteil(spec, k) {
      const e = Math.max(0, Math.min(+k || 0, 1));
      spielt = null;
      seiten.forEach(s => { abbrechen(s); const a = ziel(s, null), b = ziel(s, spec);
        b.forEach((zb, o) => { const za = a.get(o); if (!za) return;
          o.position.lerpVectors(za.p, zb.p, e); o.quaternion.slerpQuaternions(za.q, zb.q, e); o.scale.lerpVectors(za.s, zb.s, e); }); });
      return true;
    },
    zustandStopp() { seiten.forEach(s => { abbrechen(s); setzen(s, ziel(s, aktuell)); }); fertigMelden(); },
    zustandInfo() { return info(); },
    // Für Tests: Weltlage eines Knotens auf Seite a/b
    zustandProbe(knoten, seite = 'a') {
      const s = seiten.get(seite); const o = s && finde(s.modell, knoten); if (!o) return null;
      o.updateWorldMatrix(true, false);
      const p = new THREE.Vector3(), q = new THREE.Quaternion(), sk = new THREE.Vector3(); o.matrixWorld.decompose(p, q, sk);
      return { pos: p.toArray(), quat: q.toArray() };
    },
  };

  return {
    api,
    geladen(seite, modell, clips) {
      const alt = seiten.get(seite); if (alt) abbrechen(alt);
      if (!modell) { seiten.delete(seite); return; }
      const s = { modell, clips: clips || [], ruhe: new Map(), folge: [], schritt: null, mixer: null, aktion: null };
      modell.traverse(o => s.ruhe.set(o, lese(o)));
      seiten.set(seite, s);
      if (aktuell) setzen(s, ziel(s, aktuell));          // neue Version / Vergleich: gleich im gewählten Zustand zeigen
    },
    // Hülle über alle Zustände: so passt die Kamera einmal für alle, und beim Umschalten muss sie sich nicht bewegen
    huelle(seite, obj, boxFn) {
      const s = seiten.get(seite);
      if (!s || s.modell !== obj || !liste.length) return boxFn(obj);
      const stand = schnappschuss(s), box = new THREE.Box3();
      [null, ...liste].forEach(spec => { setzen(s, ziel(s, spec)); box.union(boxFn(obj)); });
      setzen(s, stand); obj.updateWorldMatrix(true, true);
      return box;
    },
    weg(seite) { const s = seiten.get(seite); if (s) abbrechen(s); seiten.delete(seite); },
    schritt(dt) { seiten.forEach(s => schrittSeite(s, dt)); fertigMelden(); },
    // Für Bildschirmfotos: sofort in einen Zustand und wieder zurück, ohne dass man es sieht
    vorher(seite, spec) { const s = seiten.get(seite); if (!s) return null; const st = schnappschuss(s); setzen(s, ziel(s, spec)); return st; },
    nachher(seite, stand) { const s = seiten.get(seite); if (s && stand) setzen(s, stand); },
  };
}
