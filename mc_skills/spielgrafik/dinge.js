// Spielgegenstaende fuer three.js: muenze, sprungfeder, stacheln, fahne, plattform. Jedes Teil mit Rand, Fase, Farbverlauf und kleiner Bewegung
// Aufruf: muenze(THREE, {radius: 0.3}) gibt eine THREE.Group zurueck. Bewegungen stehen in gruppe.userData (z.B. drehen(zeit)).
import { zufall, stoff, knittern, faerbe, kontaktschatten, misch } from './grund.js';

/** Muenze. Der Weg von der gelben Scheibe zur Muenze:
 *  1. Dicke: ein flacher Zylinder, keine Flaeche. 2. Erhabener, hellerer Rand (Ring).
 *  3. Vertieftes, dunkleres Feld mit einem Zeichen darin (Stern), das wieder hell ist.
 *  4. Glanz: etwas Metall, glatte Flaeche, eigenes Leuchten, damit sie auch im Schatten Gold bleibt.
 *  5. Sie dreht sich und wippt. Groesse: Radius etwa ein Viertel der Figurenhoehe, nicht mehr. */
export function muenze(THREE, o = {}) {
  const { radius = 0.3, farbe = 0xf4b62c, zeichen = 'stern' } = o;
  const g = new THREE.Group(), dreh = new THREE.Group(), dicke = radius * 0.2;
  g.add(dreh);
  const gold = (f, rau) => new THREE.MeshStandardMaterial({ color: f, metalness: 0.45, roughness: rau, emissive: f, emissiveIntensity: 0.3 });
  const hell = misch(THREE, farbe, 0xfff3b0, 0.55), tief = new THREE.Color(farbe).multiplyScalar(0.82);
  const scheibe = new THREE.Mesh(new THREE.CylinderGeometry(radius * 0.86, radius * 0.86, dicke * 0.7, 32), gold(tief, 0.45));
  scheibe.rotation.x = Math.PI / 2;
  const rand = new THREE.Mesh(new THREE.TorusGeometry(radius * 0.9, dicke * 0.5, 10, 32), gold(hell, 0.25));
  dreh.add(scheibe, rand);
  if (zeichen) {
    const form = new THREE.Shape();
    const ecken = zeichen === 'stern' ? 5 : 4, innen = zeichen === 'stern' ? 0.45 : 0.999;
    for (let i = 0; i < ecken * 2; i++) {
      const w = i / (ecken * 2) * Math.PI * 2 + Math.PI / 2, rr = radius * 0.55 * (i % 2 ? innen : 1);
      form[i ? 'lineTo' : 'moveTo'](Math.cos(w) * rr, Math.sin(w) * rr);
    }
    form.closePath();
    const geo = new THREE.ExtrudeGeometry(form, { depth: dicke * 1.0, bevelEnabled: true, bevelThickness: dicke * 0.12, bevelSize: dicke * 0.12, bevelSegments: 1 });
    geo.translate(0, 0, -dicke * 0.5);                                            // ragt auf beiden Seiten gleich weit heraus
    dreh.add(new THREE.Mesh(geo, gold(hell, 0.3)));
  }
  g.userData.drehen = (zeit, versatz = 0) => {                                  // im Spieltakt aufrufen; versatz je Muenze anders
    dreh.rotation.y = zeit * 2.4 + versatz;
    dreh.position.y = Math.sin(zeit * 2.2 + versatz) * radius * 0.18;
  };
  return g;
}

/** Sprungfeder: Fuss, sichtbare Spirale, rote Kappe mit hellem Rand. userData.druecken(k) mit k 0..1 staucht sie,
 *  beim Absprung kurz auf 1 und zurueck auf 0 federn lassen. */
export function sprungfeder(THREE, o = {}) {
  const { breite = 0.8, hoehe = 0.55, farbe = 0xe5483b, metall = 0xb9c2cf } = o;
  const g = new THREE.Group(), stahl = new THREE.MeshStandardMaterial({ color: metall, metalness: 0.5, roughness: 0.35, emissive: metall, emissiveIntensity: 0.12 });
  const fuss = new THREE.Mesh(new THREE.CylinderGeometry(breite * 0.46, breite * 0.52, hoehe * 0.16, 16), stoff(THREE, 0x4a5261, false, { flatShading: false }));
  fuss.position.y = hoehe * 0.08;
  class Wendel extends THREE.Curve {
    getPoint(t, ziel = new THREE.Vector3()) {
      const w = t * Math.PI * 2 * 3.5;
      return ziel.set(Math.cos(w) * breite * 0.3, t, Math.sin(w) * breite * 0.3);
    }
  }
  const spirale = new THREE.Mesh(new THREE.TubeGeometry(new Wendel(), 72, breite * 0.055, 7), stahl);
  const kappe = new THREE.Group();
  const deckel = new THREE.Mesh(new THREE.CylinderGeometry(breite * 0.5, breite * 0.44, hoehe * 0.2, 20), stoff(THREE, farbe, false, { flatShading: false, roughness: 0.5 }));
  const wulst = new THREE.Mesh(new THREE.TorusGeometry(breite * 0.47, hoehe * 0.05, 8, 24), stoff(THREE, misch(THREE, farbe, 0xffffff, 0.55), false, { flatShading: false, roughness: 0.4 }));
  wulst.rotation.x = Math.PI / 2;
  wulst.position.y = hoehe * 0.08;
  kappe.add(deckel, wulst);
  g.add(fuss, spirale, kappe, kontaktschatten(THREE, breite * 0.75));
  g.userData.druecken = (k) => {
    const lang = hoehe * 0.66 * (1 - 0.6 * Math.min(1, Math.max(0, k)));
    spirale.position.y = hoehe * 0.14;
    spirale.scale.y = lang;
    kappe.position.y = hoehe * 0.14 + lang + hoehe * 0.08;
  };
  g.userData.druecken(0);
  return g;
}

/** Stacheln: Sockel mit Nieten, darauf ungleich hohe Spitzen, unten dunkel und an der Spitze fast weiss. */
export function stacheln(THREE, o = {}) {
  const { anzahl = 4, breite = 0.32, hoehe = 0.5, seed = 1, farbe = 0x8d99ab, spitze = 0xffffff, sockel = 0x3b4352 } = o;
  const r = zufall(seed), g = new THREE.Group(), stahl = stoff(THREE, 0, true, { metalness: 0.3, roughness: 0.45 });
  const lang = anzahl * breite;
  const bank = new THREE.Mesh(new THREE.BoxGeometry(lang + breite * 0.3, hoehe * 0.22, breite * 1.3), stoff(THREE, sockel));
  bank.position.y = hoehe * 0.11;
  g.add(bank);
  for (let i = 0; i < anzahl; i++) {
    const h = hoehe * (0.8 + r() * 0.3), geo = new THREE.ConeGeometry(breite * 0.42, h, 6, 3);
    faerbe(THREE, geo, (ort) => misch(THREE, new THREE.Color(farbe).multiplyScalar(0.6), spitze, Math.pow(Math.max(0, (ort.y + h / 2) / h), 1.6)));
    const zahn = new THREE.Mesh(geo, stahl);
    zahn.position.set((i + 0.5) * breite - lang / 2, hoehe * 0.2 + h / 2, 0);
    zahn.rotation.y = r() * 1.0;
    g.add(zahn);
    const niete = new THREE.Mesh(new THREE.SphereGeometry(breite * 0.09, 8, 6), stoff(THREE, farbe, false, { flatShading: false, metalness: 0.4, roughness: 0.4 }));
    niete.position.set(zahn.position.x, hoehe * 0.11, breite * 0.66);
    g.add(niete);
  }
  return g;
}

/** Fahne: Fuss, Stange, Knauf und ein Tuch, das weht. userData.wehen(zeit) im Spieltakt aufrufen. */
export function fahne(THREE, o = {}) {
  const { hoehe = 2.6, farbe = 0x35b36b, streifen = 0xffffff, stange = 0xe8ecf2 } = o;
  const g = new THREE.Group(), glatt = { flatShading: false, roughness: 0.5 };
  const fuss = new THREE.Mesh(new THREE.CylinderGeometry(hoehe * 0.07, hoehe * 0.1, hoehe * 0.06, 12), stoff(THREE, 0x6d7686, false, glatt));
  fuss.position.y = hoehe * 0.03;
  const mast = new THREE.Mesh(new THREE.CylinderGeometry(hoehe * 0.018, hoehe * 0.022, hoehe, 8), stoff(THREE, stange, false, glatt));
  mast.position.y = hoehe / 2;
  const knauf = new THREE.Mesh(new THREE.SphereGeometry(hoehe * 0.04, 12, 8), new THREE.MeshStandardMaterial({ color: 0xf4b62c, metalness: 0.45, roughness: 0.3, emissive: 0xf4b62c, emissiveIntensity: 0.2 }));
  knauf.position.y = hoehe;
  const b = hoehe * 0.42, h = hoehe * 0.27, geo = new THREE.PlaneGeometry(b, h, 14, 6);
  geo.translate(b / 2, 0, 0);                                                    // linke Kante an der Stange
  const ruhe = geo.attributes.position.clone();
  faerbe(THREE, geo, (ort) => Math.abs(ort.y) < h * 0.13 ? new THREE.Color(streifen) : new THREE.Color(farbe));
  const tuch = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ color: 0xffffff, vertexColors: true, side: THREE.DoubleSide, roughness: 0.8 }));
  tuch.position.set(hoehe * 0.02, hoehe - h / 2 - hoehe * 0.05, 0);
  g.add(fuss, mast, knauf, tuch, kontaktschatten(THREE, hoehe * 0.22));
  g.userData.wehen = (zeit) => {
    const p = geo.attributes.position;
    for (let i = 0; i < p.count; i++) {
      const x = ruhe.getX(i), frei = x / b;                                      // an der Stange fest, am Ende frei
      p.setZ(i, Math.sin(x * 7 - zeit * 5) * frei * h * 0.22);
      p.setY(i, ruhe.getY(i) + Math.sin(x * 5 - zeit * 4) * frei * h * 0.06);
    }
    p.needsUpdate = true;
    geo.computeVertexNormals();
  };
  g.userData.wehen(0);
  return g;
}

/** Plattform: statt eines glatten Kastens eine kleine Insel.
 *  1. Der Rumpf wird nach unten schmaler und ist geknittert (Fels oder Erde), die Unterseite dunkel.
 *  2. Obenauf liegt eine eigene Decke (Gras, Schnee, Laub), die ein Stueck uebersteht.
 *  3. An der Vorderkante haengen ungleich lange Zotteln herab: die Kante ist keine gerade Linie mehr.
 *  4. deckeBild / rumpfBild: geladene Texturen (kachelbar); sie werden nach der Groesse wiederholt.
 *  Die begehbare Flaeche bleibt exakt breite x tiefe, ihre Oberkante liegt bei y = 0. */
export function plattform(THREE, o = {}) {
  const { breite = 4, hoehe = 1.1, tiefe = 2, seed = 1, decke = 0x5fbf4a, rumpf = 0x8a5a33, deckeBild = null, rumpfBild = null, zotteln = true } = o;
  const r = zufall(seed), g = new THREE.Group(), dick = Math.min(0.22, hoehe * 0.3);
  const kachel = (bild, bx, by) => {
    if (!bild) return null;
    const t = bild.clone();
    t.wrapS = t.wrapT = THREE.RepeatWrapping;
    t.repeat.set(Math.max(1, Math.round(bx / 2)), Math.max(1, Math.round(by / 2)));
    t.needsUpdate = true;
    return t;
  };
  const geo = new THREE.BoxGeometry(breite, hoehe - dick, tiefe, Math.max(2, Math.round(breite * 1.5)), 3, 2);
  const p = geo.attributes.position, halb = (hoehe - dick) / 2;
  for (let i = 0; i < p.count; i++) {                                           // nach unten schmaler
    const k = (halb - p.getY(i)) / (hoehe - dick);
    p.setX(i, p.getX(i) * (1 - k * 0.22));
    p.setZ(i, p.getZ(i) * (1 - k * 0.3));
  }
  knittern(THREE, geo, Math.min(0.07, hoehe * 0.06), seed * 17);
  for (let i = 0; i < p.count; i++) if (p.getY(i) > halb - 0.02) p.setY(i, halb);   // Oberseite bleibt eben
  geo.computeVertexNormals();
  const erde = new THREE.Color(rumpfBild ? 0xffffff : rumpf);
  faerbe(THREE, geo, (ort, richtung) => richtung.y < -0.5 ? erde.clone().multiplyScalar(0.4)
    : misch(THREE, erde.clone().multiplyScalar(0.55), erde, (ort.y + halb) / (hoehe - dick) + 0.15));
  const koerper = new THREE.Mesh(geo, stoff(THREE, 0, true, { map: kachel(rumpfBild, breite, hoehe) }));
  koerper.position.y = -dick - halb;
  const oben = new THREE.Mesh(new THREE.BoxGeometry(breite + 0.12, dick, tiefe + 0.12),
    stoff(THREE, deckeBild ? 0xffffff : decke, false, { map: kachel(deckeBild, breite, tiefe), flatShading: false }));
  oben.position.y = -dick / 2;
  g.add(koerper, oben);
  if (zotteln) {
    const farbe = new THREE.Color(decke), n = Math.round(breite * 3.2);
    for (let i = 0; i < n; i++) {
      const lang = dick * (0.9 + r() * 1.5), zipfel = new THREE.Mesh(new THREE.ConeGeometry(breite / n * 0.62, lang, 4),
        stoff(THREE, farbe.clone().offsetHSL(0, 0, (r() - 0.5) * 0.1)));
      zipfel.rotation.x = Math.PI;                                               // Spitze nach unten
      zipfel.position.set((i + 0.5) / n * breite - breite / 2, -dick * 0.6 - lang / 2, tiefe / 2 + 0.05);
      g.add(zipfel);
    }
  }
  return g;
}
