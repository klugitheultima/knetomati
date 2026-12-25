// Knet-O-MatI 3D-Ansicht: schlanke Kollision für die Ego-Kamera (ohne Zusatzbibliothek).
// Spieler = senkrechter Zylinder (Radius r, von „Fuß + Stufe“ bis „Fuß + Höhe“): Was darunter liegt, ist eine Stufe
// und wird über den Boden-Strahl bestiegen; was im Zylinder-Band liegt, ist eine Wand. Der Test ist exakt: das Dreieck wird
// auf das Höhenband zugeschnitten und in die Grundebene (XZ) gelegt – der Zylinder berührt es genau dann, wenn der
// Abstand der Mittelachse zum Vieleck kleiner als r ist. Vorauswahl je Netz: Hüllkasten, dann ein XZ-Raster der Dreiecke.
// Reine Rechnung auf Float32Array (Weltkoordinaten, 9 Werte je Dreieck) – kein three.js, damit sie für sich prüfbar bleibt.

const EPS = 1e-9;

// ---------- Netz: Dreiecke + Hüllkasten + XZ-Raster ----------
export function netzBauen(tris) {
  const n = Math.floor(tris.length / 9);
  const box = [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity];
  const ty = new Float32Array(n * 2);                 // y-Bereich je Dreieck (schnelle Bandprüfung)
  for (let i = 0; i < n; i++) {
    let lo = Infinity, hi = -Infinity;
    for (let k = 0; k < 3; k++) {
      const o = i * 9 + k * 3;
      for (let a = 0; a < 3; a++) { const v = tris[o + a]; if (v < box[a]) box[a] = v; if (v > box[a + 3]) box[a + 3] = v; }
      const y = tris[o + 1]; if (y < lo) lo = y; if (y > hi) hi = y;
    }
    ty[i * 2] = lo; ty[i * 2 + 1] = hi;
  }
  const netz = { tris, n, box, ty, stempel: new Uint32Array(n), marke: 0 };
  if (!n) return netz;
  // Rastergröße: etwa ein Dreieck je Zelle, Zellen nicht kleiner als 0,25 m, höchstens 256 × 256
  const bx = Math.max(box[3] - box[0], 1e-3), bz = Math.max(box[5] - box[2], 1e-3);
  let zelle = Math.max(0.25, Math.sqrt(bx * bz / n) * 1.5);
  zelle = Math.max(zelle, bx / 256, bz / 256);
  const nx = Math.max(1, Math.ceil(bx / zelle)), nz = Math.max(1, Math.ceil(bz / zelle));
  const zellen = new Array(nx * nz);
  for (let i = 0; i < n; i++) {
    let x0 = Infinity, x1 = -Infinity, z0 = Infinity, z1 = -Infinity;
    for (let k = 0; k < 3; k++) {
      const x = tris[i * 9 + k * 3], z = tris[i * 9 + k * 3 + 2];
      if (x < x0) x0 = x; if (x > x1) x1 = x; if (z < z0) z0 = z; if (z > z1) z1 = z;
    }
    const ia = Math.min(nx - 1, Math.floor((x0 - box[0]) / zelle)), ib = Math.min(nx - 1, Math.floor((x1 - box[0]) / zelle));
    const ja = Math.min(nz - 1, Math.floor((z0 - box[2]) / zelle)), jb = Math.min(nz - 1, Math.floor((z1 - box[2]) / zelle));
    for (let a = ia; a <= ib; a++) for (let b = ja; b <= jb; b++) {
      const c = a * nz + b; (zellen[c] || (zellen[c] = [])).push(i);
    }
  }
  netz.raster = { zelle, nx, nz, zellen };
  return netz;
}

// Ruft f(netz, i) für jedes Dreieck auf, dessen Rasterzelle den XZ-Bereich berührt (jedes nur einmal)
function jeDreieck(netze, x0, z0, x1, z1, y0, y1, f) {
  for (const netz of netze) {
    const b = netz.box;
    if (!netz.n || x1 < b[0] || x0 > b[3] || z1 < b[2] || z0 > b[5] || y1 < b[1] || y0 > b[4]) continue;
    const r = netz.raster, st = netz.stempel;
    if (++netz.marke > 0xfffffff0) { st.fill(0); netz.marke = 1; }
    const m = netz.marke;
    const ia = Math.max(0, Math.floor((x0 - b[0]) / r.zelle)), ib = Math.min(r.nx - 1, Math.floor((x1 - b[0]) / r.zelle));
    const ja = Math.max(0, Math.floor((z0 - b[2]) / r.zelle)), jb = Math.min(r.nz - 1, Math.floor((z1 - b[2]) / r.zelle));
    for (let a = ia; a <= ib; a++) for (let c = ja; c <= jb; c++) {
      const liste = r.zellen[a * r.nz + c]; if (!liste) continue;
      for (const i of liste) {
        if (st[i] === m) continue; st[i] = m;
        if (netz.ty[i * 2 + 1] < y0 || netz.ty[i * 2] > y1) continue;
        if (f(netz, i) === false) return false;
      }
    }
  }
  return true;
}

// ---------- Dreieck ∩ Höhenband, in die Grundebene gelegt ----------
const puf = { a: new Float64Array(30), b: new Float64Array(30) };
function bandVieleck(t, o, y0, y1) {
  // Sutherland-Hodgman an y >= y0 und y <= y1; Ergebnis: Anzahl Punkte in puf.a (x, y, z je Punkt)
  let ein = puf.a, aus = puf.b, n = 3;
  for (let k = 0; k < 9; k++) ein[k] = t[o + k];
  for (let ebene = 0; ebene < 2; ebene++) {
    let m = 0;
    for (let i = 0; i < n; i++) {
      const j = (i + 1) % n;
      const yi = ein[i * 3 + 1], yj = ein[j * 3 + 1];
      const di = ebene === 0 ? yi - y0 : y1 - yi, dj = ebene === 0 ? yj - y0 : y1 - yj;
      if (di >= 0) { aus[m * 3] = ein[i * 3]; aus[m * 3 + 1] = yi; aus[m * 3 + 2] = ein[i * 3 + 2]; m++; }
      if ((di >= 0) !== (dj >= 0)) {
        const s = di / (di - dj);
        for (let a = 0; a < 3; a++) aus[m * 3 + a] = ein[i * 3 + a] + (ein[j * 3 + a] - ein[i * 3 + a]) * s;
        m++;
      }
    }
    n = m; const h = ein; ein = aus; aus = h;
    if (!n) break;
  }
  if (ein !== puf.a) for (let k = 0; k < n * 3; k++) puf.a[k] = ein[k];
  return n;
}

// Abstand des Punkts (px, pz) zum Vieleck in puf.a (XZ); innen = 0. Ergebnis in erg {d, nx, nz, innen}
function abstandXZ(n, px, pz, erg) {
  const p = puf.a;
  let best = Infinity, cx = 0, cz = 0, flaeche = 0, pos = 0, neg = 0;
  for (let i = 0; i < n; i++) {
    const j = (i + 1) % n;
    const ax = p[i * 3], az = p[i * 3 + 2], bx = p[j * 3], bz = p[j * 3 + 2];
    const ex = bx - ax, ez = bz - az, l2 = ex * ex + ez * ez;
    let s = l2 > EPS ? ((px - ax) * ex + (pz - az) * ez) / l2 : 0;
    s = s < 0 ? 0 : s > 1 ? 1 : s;
    const qx = ax + ex * s, qz = az + ez * s, d2 = (px - qx) * (px - qx) + (pz - qz) * (pz - qz);
    if (d2 < best) { best = d2; cx = qx; cz = qz; }
    const kreuz = ex * (pz - az) - ez * (px - ax);
    if (kreuz > 1e-12) pos++; else if (kreuz < -1e-12) neg++;
    flaeche += ax * bz - bx * az;
  }
  const innen = n >= 3 && Math.abs(flaeche) > 1e-8 && (pos === 0 || neg === 0);
  erg.innen = innen;
  erg.d = innen ? 0 : Math.sqrt(best);
  erg.nx = px - cx; erg.nz = pz - cz;
  return erg;
}

// Wie tief steckt der Zylinder (Achse x, z; Band y0 … y1; Radius r) in den Netzen? 0 = frei, r = ganz drin (innen).
// Mit schieben=true wird (x, z) zusätzlich aus allen seitlichen Berührungen herausgeschoben (Gleiten an Wänden).
const erg = { d: 0, nx: 0, nz: 0, innen: false };
export function eindringen(netze, x, z, y0, y1, r, schieben = false) {
  let tiefe = 0, px = x, pz = z;
  for (let runde = 0; runde < (schieben ? 4 : 1); runde++) {
    let bewegt = false; tiefe = 0;
    jeDreieck(netze, px - r, pz - r, px + r, pz + r, y0, y1, (netz, i) => {
      const n = bandVieleck(netz.tris, i * 9, y0, y1); if (!n) return;
      abstandXZ(n, px, pz, erg);
      if (erg.d >= r - 1e-6) return;
      if (erg.innen || erg.d < 1e-6) { tiefe = Math.max(tiefe, r); return; }
      const t = r - erg.d; tiefe = Math.max(tiefe, t);
      if (schieben) { px += erg.nx / erg.d * t; pz += erg.nz / erg.d * t; bewegt = true; }
    });
    if (!bewegt) break;
  }
  return { tiefe, x: px, z: pz };
}

// Höchste Fläche unter (x, z) bis zur Höhe yMax; null, wenn keine
export function bodenHoehe(netze, x, z, yMax) {
  let best = null;
  jeDreieck(netze, x, z, x, z, -Infinity, yMax, (netz, i) => {
    const t = netz.tris, o = i * 9;
    const ax = t[o], ay = t[o + 1], az = t[o + 2], bx = t[o + 3], by = t[o + 4], bz = t[o + 5], cx = t[o + 6], cy = t[o + 7], cz = t[o + 8];
    const d = (bz - cz) * (ax - cx) + (cx - bx) * (az - cz);
    if (Math.abs(d) < 1e-12) return;                                 // senkrecht: kein Boden
    const l1 = ((bz - cz) * (x - cx) + (cx - bx) * (z - cz)) / d;
    const l2 = ((cz - az) * (x - cx) + (ax - cx) * (z - cz)) / d;
    const l3 = 1 - l1 - l2;
    if (l1 < -1e-7 || l2 < -1e-7 || l3 < -1e-7) return;
    const y = l1 * ay + l2 * by + l3 * cy;
    if (y <= yMax + 1e-6 && (best === null || y > best)) best = y;
  });
  return best;
}

// Schneidet die Strecke a → b (3D) ein Dreieck? (Möller-Trumbore, beidseitig)
export function streckeTrifft(netze, a, b) {
  const dx = b[0] - a[0], dy = b[1] - a[1], dz = b[2] - a[2];
  let treffer = false;
  jeDreieck(netze, Math.min(a[0], b[0]), Math.min(a[2], b[2]), Math.max(a[0], b[0]), Math.max(a[2], b[2]),
    Math.min(a[1], b[1]), Math.max(a[1], b[1]), (netz, i) => {
      const t = netz.tris, o = i * 9;
      const e1x = t[o + 3] - t[o], e1y = t[o + 4] - t[o + 1], e1z = t[o + 5] - t[o + 2];
      const e2x = t[o + 6] - t[o], e2y = t[o + 7] - t[o + 1], e2z = t[o + 8] - t[o + 2];
      const px = dy * e2z - dz * e2y, py = dz * e2x - dx * e2z, pz = dx * e2y - dy * e2x;
      const det = e1x * px + e1y * py + e1z * pz;
      if (Math.abs(det) < 1e-12) return;
      const inv = 1 / det, sx = a[0] - t[o], sy = a[1] - t[o + 1], sz = a[2] - t[o + 2];
      const u = (sx * px + sy * py + sz * pz) * inv; if (u < 0 || u > 1) return;
      const qx = sy * e1z - sz * e1y, qy = sz * e1x - sx * e1z, qz = sx * e1y - sy * e1x;
      const v = (dx * qx + dy * qy + dz * qz) * inv; if (v < 0 || u + v > 1) return;
      const s = (e2x * qx + e2y * qy + e2z * qz) * inv;
      if (s >= 0 && s <= 1) { treffer = true; return false; }
    });
  return treffer;
}

// Einen waagrechten Schritt (dx, dz) mit Gleiten ausführen. Teilschritte ≤ 0,1 m (kleiner als r): so springt die Achse
// nie über eine Wandebene, auch nicht bei dünnen Wänden. Nie tiefer hinein als vorher (wer schon steckt, kommt heraus).
export function bewegen(netze, x, z, dx, dz, y0, y1, r) {
  const weg = Math.hypot(dx, dz);
  const n = Math.max(1, Math.ceil(weg / 0.1));
  let blockiert = false;
  for (let i = 0; i < n; i++) {
    const vor = eindringen(netze, x, z, y0, y1, r).tiefe;
    const g = eindringen(netze, x + dx / n, z + dz / n, y0, y1, r, true);
    const nach = eindringen(netze, g.x, g.z, y0, y1, r).tiefe;
    if (nach > 0.01 && nach > vor + 1e-4) { blockiert = true; continue; }
    if (Math.hypot(g.x - x - dx / n, g.z - z - dz / n) > 1e-4) blockiert = true;
    x = g.x; z = g.z;
  }
  return { x, z, blockiert };
}
