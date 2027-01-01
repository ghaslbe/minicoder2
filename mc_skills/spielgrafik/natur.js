// Natur fuer three.js: tanne, laubbaum, busch, fels, grasbueschel, wolke. Jedes Teil besteht aus mehreren Formen statt aus EINEM Grundkoerper
// Aufruf: tanne(THREE, {hoehe: 3, seed: 7}) gibt eine THREE.Group zurueck, Fusspunkt bei y = 0. Anderer seed = anderer Baum.
import { zufall, stoff, knittern, faerbe, kontaktschatten, misch } from './grund.js';

/** Tanne. Der Weg vom Kegel zum Baum, Schritt fuer Schritt:
 *  1. Stamm, unten breiter: der Baum steht, statt zu schweben.
 *  2. Nicht EIN Kegel, sondern 4 bis 6 Stufen, die sich fast zur Haelfte ueberlappen und nach oben schmaler werden.
 *  3. Der untere Rand jeder Stufe ist gezackt (jede zweite Ecke weiter raus und tiefer): das sind die Astspitzen.
 *  4. Farbe je Ecke: Spitzen hell, innen und unter der naechsten Stufe dunkel, Unterseite fast schwarzgruen.
 *  5. Jede Stufe etwas anders gedreht, geneigt und gefaerbt: nichts ist exakt regelmaessig.
 *  6. Kontaktschatten am Boden. Mit schnee: true liegt auf jeder Stufe eine weisse Haube. */
export function tanne(THREE, o = {}) {
  const { hoehe = 3, breite = hoehe * 0.44, stufen = 5, seed = 1, farbe = 0x2f7d4f, spitzen = 0x86cf6e,
          stamm = 0x6b4428, schnee = false, schatten = true } = o;
  const r = zufall(seed), baum = new THREE.Group(), krone = new THREE.Group();
  baum.add(krone);
  const stammH = hoehe * 0.2;
  const holz = new THREE.Mesh(new THREE.CylinderGeometry(breite * 0.09, breite * 0.17, stammH * 1.7, 7), stoff(THREE, stamm));
  holz.position.y = stammH * 0.85;
  krone.add(holz);

  const unten = stammH * 0.75, schritt = (hoehe - unten) / (stufen + 0.9), h = schritt * 1.9;
  const nadel = stoff(THREE, 0, true), weiss = stoff(THREE, 0xf3f7ff, false, { roughness: 0.7 });
  for (let i = 0; i < stufen; i++) {
    const t = stufen > 1 ? i / (stufen - 1) : 0;                       // 0 = unterste Stufe, 1 = oberste
    const rad = breite * (1 - t * 0.74) * (0.92 + r() * 0.16), seg = 12;
    const grund = new THREE.Color(farbe).offsetHSL((r() - 0.5) * 0.03, 0, (r() - 0.5) * 0.05 + t * 0.03);
    const dunkel = grund.clone().multiplyScalar(0.55), hell = misch(THREE, grund, spitzen, 0.75);
    const geo = zackenkegel(THREE, rad, h, seg, r, 0.2, 0.1);
    faerbe(THREE, geo, (ort, richtung) => {
      if (richtung.y < -0.8) return dunkel.clone().multiplyScalar(0.6);          // Unterseite
      const k = (ort.y + h / 2) / h;                                             // 0 am Rand .. 1 an der Spitze
      const aussen = Math.hypot(ort.x, ort.z) / (rad * 1.2);
      return k > 0.8 ? dunkel : misch(THREE, grund, hell, (1 - k) * aussen * 1.4 - 0.15);
    });
    const stufe = new THREE.Mesh(geo, nadel);
    stufe.position.y = unten + i * schritt + h / 2;
    stufe.rotation.set((r() - 0.5) * 0.09, r() * Math.PI * 2, (r() - 0.5) * 0.09);
    krone.add(stufe);
    if (schnee) {                                                               // Haube: sitzt knapp ueber der Stufe
      const haube = new THREE.Mesh(zackenkegel(THREE, rad * 0.7, h * 0.64, seg, r, 0.16, 0.05), weiss);
      haube.position.y = stufe.position.y + h * 0.18 + 0.01;
      haube.rotation.copy(stufe.rotation);
      krone.add(haube);
    }
  }
  if (schatten) baum.add(kontaktschatten(THREE, breite * 1.15));
  const phase = r() * 6.28;
  baum.userData.wiegen = (zeit) => { krone.rotation.z = Math.sin(zeit * 1.2 + phase) * 0.02; };   // im Spieltakt aufrufen
  return baum;
}

/** Kegel mit gezacktem unterem Rand. raus/runter = wie weit die Spitzen vorstehen (Anteil von Radius / Hoehe). */
function zackenkegel(THREE, rad, h, seg, r, raus, runter) {
  const geo = new THREE.ConeGeometry(rad, h, seg, 2), p = geo.attributes.position;
  const wackel = Array.from({ length: seg }, () => 0.88 + r() * 0.24);
  for (let i = 0; i < p.count; i++) {
    const x = p.getX(i), y = p.getY(i), z = p.getZ(i), d = Math.hypot(x, z);
    if (d < 1e-4) continue;                                                     // Spitze und Mitte der Unterseite bleiben
    const k = ((Math.round(Math.atan2(z, x) / (Math.PI * 2 / seg)) % seg) + seg) % seg;
    if (y < -h / 2 + 1e-4) {                                                    // unterer Rand: abwechselnd Spitze und Kerbe
      const spitze = k % 2 === 0, f = (spitze ? 1 + raus : 1 - raus) * wackel[k];
      p.setXYZ(i, x * f, y + (spitze ? -runter : runter * 0.6) * h, z * f);
    } else {                                                                    // mittlerer Ring: leicht unrund
      p.setXYZ(i, x * wackel[k], y, z * wackel[k]);
    }
  }
  geo.computeVertexNormals();
  return geo;
}

/** Laubbaum: gebogener Stamm mit Ast, Krone aus mehreren geknitterten Ballen (unten dunkel, oben hell).
 *  farbe z.B. 0x4fa84a Sommer, 0xd9822b Herbst, 0xe9a0c0 Bluete. fruechte = Farbe kleiner Kugeln oder null. */
export function laubbaum(THREE, o = {}) {
  const { hoehe = 3, seed = 1, farbe = 0x4fa84a, licht = 0xc9e86a, stamm = 0x6b4428, fruechte = null, schatten = true } = o;
  const r = zufall(seed), baum = new THREE.Group(), krone = new THREE.Group();
  baum.add(krone);
  const stammH = hoehe * 0.5, dick = hoehe * 0.06, rinde = stoff(THREE, stamm);
  const unten = new THREE.Mesh(new THREE.CylinderGeometry(dick * 0.8, dick * 1.5, stammH * 0.6, 7), rinde);
  unten.position.y = stammH * 0.3;
  const oben = new THREE.Mesh(new THREE.CylinderGeometry(dick * 0.55, dick * 0.8, stammH * 0.55, 7), rinde);
  oben.position.set(dick * 0.5, stammH * 0.83, 0);
  oben.rotation.z = -0.2;
  const ast = new THREE.Mesh(new THREE.CylinderGeometry(dick * 0.25, dick * 0.4, stammH * 0.45, 5), rinde);
  ast.position.set(-dick * 1.6, stammH * 0.72, 0);
  ast.rotation.z = 0.9;
  krone.add(unten, oben, ast);

  const rad = hoehe * 0.27, mitte = hoehe * 0.72, laub = stoff(THREE, 0, true);
  const ballen = [[0, 0, 0, 1], [-0.75, -0.25, 0.2, 0.72], [0.75, -0.2, -0.15, 0.76], [0.1, 0.55, 0.1, 0.7],
                  [0.25, -0.3, 0.7, 0.62], [-0.3, -0.1, -0.7, 0.6]];
  ballen.forEach(([x, y, z, gr], i) => {
    const geo = knittern(THREE, new THREE.IcosahedronGeometry(rad * gr * (0.9 + r() * 0.2), 1), rad * 0.09, seed * 13 + i);
    const grund = new THREE.Color(farbe).offsetHSL((r() - 0.5) * 0.04, 0, (r() - 0.5) * 0.06);
    faerbe(THREE, geo, (ort, richtung) => misch(THREE, grund.clone().multiplyScalar(0.55), misch(THREE, grund, licht, 0.55), richtung.y * 0.6 + 0.45));
    const m = new THREE.Mesh(geo, laub);
    m.position.set(x * rad, mitte + y * rad, z * rad);
    m.scale.y = 0.85;
    krone.add(m);
  });
  if (fruechte !== null) {
    const kugel = new THREE.SphereGeometry(rad * 0.09, 8, 6), rot = stoff(THREE, fruechte, false, { flatShading: false, roughness: 0.4 });
    for (let i = 0; i < 7; i++) {
      const w = r() * 6.28, m = new THREE.Mesh(kugel, rot);
      m.position.set(Math.cos(w) * rad * 1.15, mitte - rad * (0.1 + r() * 0.5), Math.sin(w) * rad * 0.9 + rad * 0.3);
      krone.add(m);
    }
  }
  if (schatten) baum.add(kontaktschatten(THREE, rad * 1.7));
  const phase = r() * 6.28;
  baum.userData.wiegen = (zeit) => { krone.rotation.z = Math.sin(zeit * 1.1 + phase) * 0.018; };
  return baum;
}

/** Busch: drei bis fuenf niedrige Ballen, auf Wunsch mit Blueten (blueten = Farbe oder null). */
export function busch(THREE, o = {}) {
  const { groesse = 0.7, seed = 1, farbe = 0x3f9a48, licht = 0xb7e36b, blueten = null, schatten = true } = o;
  const r = zufall(seed), g = new THREE.Group(), laub = stoff(THREE, 0, true), n = 3 + Math.floor(r() * 3);
  for (let i = 0; i < n; i++) {
    const gr = groesse * (0.45 + r() * 0.3), w = i / n * 6.28 + r();
    const geo = knittern(THREE, new THREE.IcosahedronGeometry(gr, 1), gr * 0.12, seed * 7 + i);
    const grund = new THREE.Color(farbe).offsetHSL((r() - 0.5) * 0.04, 0, (r() - 0.5) * 0.08);
    faerbe(THREE, geo, (ort, richtung) => misch(THREE, grund.clone().multiplyScalar(0.5), misch(THREE, grund, licht, 0.5), richtung.y * 0.6 + 0.45));
    const m = new THREE.Mesh(geo, laub);
    m.position.set(Math.cos(w) * groesse * 0.42 * (i ? 1 : 0), gr * 0.62, Math.sin(w) * groesse * 0.3 * (i ? 1 : 0));
    m.scale.y = 0.8;
    g.add(m);
    if (blueten !== null) {
      for (let b = 0; b < 4; b++) {
        const a = r() * 6.28, hoch = 0.3 + r() * 0.6, bl = new THREE.Mesh(new THREE.IcosahedronGeometry(groesse * 0.07, 0), stoff(THREE, blueten, false, { roughness: 0.5 }));
        bl.position.set(m.position.x + Math.cos(a) * gr * 0.85 * Math.sqrt(1 - hoch * hoch), m.position.y + hoch * gr * 0.75, m.position.z + Math.sin(a) * gr * 0.85 * Math.sqrt(1 - hoch * hoch));
        g.add(bl);
      }
    }
  }
  if (schatten) g.add(kontaktschatten(THREE, groesse * 1.1));
  return g;
}

/** Fels: geknitterter Ball, unten flach, oben heller. decke = Farbe fuer alles, was nach oben zeigt (Moos 0x6fae4f, Schnee 0xf3f7ff, Glut 0xff7a2a) oder null. */
export function fels(THREE, o = {}) {
  const { groesse = 0.6, seed = 1, farbe = 0x7d8794, decke = null, schatten = true } = o;
  const r = zufall(seed), g = new THREE.Group();
  const geo = knittern(THREE, new THREE.IcosahedronGeometry(groesse, 1), groesse * 0.2, seed * 31);
  const p = geo.attributes.position;
  for (let i = 0; i < p.count; i++) if (p.getY(i) < -groesse * 0.35) p.setY(i, -groesse * 0.35);
  geo.computeVertexNormals();
  const grund = new THREE.Color(farbe), oben = decke === null ? grund.clone().offsetHSL(0, 0, 0.14) : new THREE.Color(decke);
  faerbe(THREE, geo, (ort, richtung) => richtung.y > 0.55 ? oben : misch(THREE, grund.clone().multiplyScalar(0.55), grund, richtung.y * 0.7 + 0.6));
  const m = new THREE.Mesh(geo, stoff(THREE, 0, true));
  m.scale.set(1 + r() * 0.5, 0.7 + r() * 0.3, 0.85 + r() * 0.3);
  m.position.y = groesse * 0.35 * m.scale.y;
  m.rotation.y = r() * 6.28;
  g.add(m);
  if (r() > 0.4) {                                                              // ein kleiner Nachbar macht aus einem Stein eine Gruppe
    const klein = m.clone();
    klein.scale.multiplyScalar(0.42);
    klein.position.set(groesse * 1.15, groesse * 0.35 * klein.scale.y, groesse * 0.3);
    klein.rotation.y = r() * 6.28;
    g.add(klein);
  }
  if (schatten) g.add(kontaktschatten(THREE, groesse * 1.5));
  return g;
}

/** Grasbueschel: ein paar duenne, nach aussen geneigte Halme. Viele davon am Plattformrand brechen die gerade Kante. */
export function grasbueschel(THREE, o = {}) {
  const { hoehe = 0.28, seed = 1, farbe = 0x58b54a } = o;
  const r = zufall(seed), g = new THREE.Group(), n = 5 + Math.floor(r() * 3);
  for (let i = 0; i < n; i++) {
    const h = hoehe * (0.6 + r() * 0.6), halm = new THREE.Mesh(new THREE.ConeGeometry(hoehe * 0.09, h, 4),
      stoff(THREE, new THREE.Color(farbe).offsetHSL((r() - 0.5) * 0.05, 0, (r() - 0.5) * 0.14)));
    const w = i / n * 6.28 + r() * 0.6, schraeg = 0.15 + r() * 0.4;
    halm.position.set(Math.cos(w) * hoehe * 0.16, h / 2, Math.sin(w) * hoehe * 0.16);
    halm.rotation.set(Math.sin(w) * schraeg, 0, -Math.cos(w) * schraeg);
    g.add(halm);
  }
  return g;
}

/** Wolke: flache, ueberlappende Ballen, oben weiss, unten blaugrau. Weit hinten und langsam ziehen lassen. */
export function wolke(THREE, o = {}) {
  const { breite = 3, seed = 1, farbe = 0xffffff, bauch = 0xb9c9e4 } = o;
  const r = zufall(seed), g = new THREE.Group(), n = 4 + Math.floor(r() * 3);
  const watte = new THREE.MeshStandardMaterial({ color: 0xffffff, vertexColors: true, roughness: 1 });
  for (let i = 0; i < n; i++) {
    const t = n > 1 ? i / (n - 1) : 0.5, gr = breite * (0.16 + 0.13 * Math.sin(t * Math.PI) + r() * 0.05);
    const geo = new THREE.IcosahedronGeometry(gr, 2);
    faerbe(THREE, geo, (ort, richtung) => misch(THREE, bauch, farbe, richtung.y * 0.9 + 0.75));
    const m = new THREE.Mesh(geo, watte);
    m.position.set((t - 0.5) * breite * 0.8, gr * 0.55 + r() * gr * 0.2, (r() - 0.5) * breite * 0.12);
    m.scale.y = 0.72;
    g.add(m);
  }
  return g;
}
