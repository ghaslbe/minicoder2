// Gemeinsame Helfer fuer natur.js und dinge.js: fester Zufall, Flaechen knittern, Ecken einfaerben, weicher Bodenschatten
// Alle Funktionen bekommen THREE als ersten Wert; so ist es gleich, wie das Projekt three.js einbindet.

/** Zufall mit festem Startwert: derselbe seed gibt immer dieselbe Form (wichtig, sonst flackert die Welt bei jedem Laden). */
export function zufall(seed) {
  let a = (seed >>> 0) || 1;
  return () => {
    a = (a + 0x6D2B79F5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Matter Stoff mit sichtbaren Facetten. Mit ecken = true kommen die Farben aus faerbe(). */
export function stoff(THREE, farbe, ecken = false, mehr = {}) {
  return new THREE.MeshStandardMaterial({
    color: ecken ? 0xffffff : farbe, vertexColors: ecken, flatShading: true, roughness: 0.9, metalness: 0, ...mehr,
  });
}

/** Verschiebt jede Ecke ein Stueck, abhaengig von ihrem ORT (nicht von ihrer Nummer):
 *  doppelt gespeicherte Ecken wandern gemeinsam, die Form reisst nicht auf. */
export function knittern(THREE, geo, staerke, seed = 1) {
  const p = geo.attributes.position, v = new THREE.Vector3();
  const rausch = (x, y, z, k) => {
    const s = Math.sin(x * 127.1 + y * 311.7 + z * 74.7 + seed * 19.19 + k * 57.3) * 43758.5453;
    return (s - Math.floor(s)) * 2 - 1;
  };
  for (let i = 0; i < p.count; i++) {
    v.fromBufferAttribute(p, i);
    const x = Math.round(v.x * 1000), y = Math.round(v.y * 1000), z = Math.round(v.z * 1000);
    p.setXYZ(i, v.x + rausch(x, y, z, 1) * staerke, v.y + rausch(x, y, z, 2) * staerke, v.z + rausch(x, y, z, 3) * staerke);
  }
  geo.computeVertexNormals();
  return geo;
}

/** Gibt jeder Ecke eine Farbe: wie(ort, richtung) liefert eine THREE.Color. So bekommt EIN Koerper helle Spitzen,
 *  dunkle Unterseiten oder Schnee obenauf, ohne Textur. */
export function faerbe(THREE, geo, wie) {
  const p = geo.attributes.position, n = geo.attributes.normal;
  const farben = new Float32Array(p.count * 3), ort = new THREE.Vector3(), richtung = new THREE.Vector3();
  for (let i = 0; i < p.count; i++) {
    ort.fromBufferAttribute(p, i);
    richtung.fromBufferAttribute(n, i);
    const c = wie(ort, richtung, i);
    farben[i * 3] = c.r; farben[i * 3 + 1] = c.g; farben[i * 3 + 2] = c.b;
  }
  geo.setAttribute('color', new THREE.BufferAttribute(farben, 3));
  return geo;
}

let fleck = null;
/** Weicher dunkler Fleck unter einem Gegenstand. Ohne ihn schwebt alles; mit ihm steht es auf dem Boden.
 *  Liegt flach bei y = 0.02. Fuer bewegte Figuren: den Fleck am Boden lassen und beim Sprung kleiner und blasser machen. */
export function kontaktschatten(THREE, radius = 0.6, staerke = 0.38) {
  if (!fleck) {
    const c = document.createElement('canvas');
    c.width = c.height = 64;
    const g = c.getContext('2d'), v = g.createRadialGradient(32, 32, 2, 32, 32, 32);
    v.addColorStop(0, 'rgba(0,0,0,1)'); v.addColorStop(0.55, 'rgba(0,0,0,0.45)'); v.addColorStop(1, 'rgba(0,0,0,0)');
    g.fillStyle = v; g.fillRect(0, 0, 64, 64);
    fleck = new THREE.CanvasTexture(c);
  }
  const m = new THREE.Mesh(
    new THREE.PlaneGeometry(radius * 2, radius * 2),
    new THREE.MeshBasicMaterial({ map: fleck, transparent: true, opacity: staerke, depthWrite: false }));
  m.rotation.x = -Math.PI / 2;
  m.position.y = 0.02;
  m.renderOrder = 1;
  return m;
}

/** Mischt zwei Farben, ohne eine davon zu veraendern. */
export function misch(THREE, a, b, t) {
  return new THREE.Color(a).lerp(new THREE.Color(b), t > 0 ? Math.min(1, t) : 0);      // auch wenn t keine Zahl ist
}
