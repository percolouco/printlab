// Cube de navigation (comme le « 3D navigator » d'OrcaSlicer, en bas à gauche de la vue) :
// il suit l'orientation de la caméra ; un clic sur une face oriente la vue (Dessus, Face, Droite…).
import * as THREE from 'three';
import { lang } from './i18n.js';

const LABELS = {
  fr: ['Droite', 'Gauche', 'Dessus', 'Dessous', 'Face', 'Arrière'],
  en: ['Right', 'Left', 'Top', 'Bottom', 'Front', 'Back'],
};
// faces de BoxGeometry (+x, -x, +y, -y, +z, -z) ; le cube est tourné de 90° autour de X pour passer en Z vers le haut
const VIEWS = ['right', 'left', 'top', 'bottom', 'front', 'back'];
const DIRS = {
  right: [1, 0, 0], left: [-1, 0, 0], top: [0, -0.0001, 1], bottom: [0, 0.0001, -1], front: [0, -1, 0], back: [0, 1, 0],
};

// thème sombre : cube sombre (comme Orca en mode sombre), d'après la couleur de fond de la page
function isDark() {
  const m = /(\d+)\D+(\d+)\D+(\d+)/.exec(getComputedStyle(document.body).backgroundColor || '');
  return m ? (0.299 * m[1] + 0.587 * m[2] + 0.114 * m[3]) < 110 : false;
}

function faceTexture(text, hover) {
  const c = document.createElement('canvas'); c.width = c.height = 128;
  const x = c.getContext('2d'), dark = isDark();
  x.fillStyle = hover ? (dark ? '#a5643c' : '#f0b48f') : (dark ? '#3c4249' : '#d9dcdf'); x.fillRect(0, 0, 128, 128);
  x.strokeStyle = dark ? '#5d656e' : '#9aa1a8'; x.lineWidth = 4; x.strokeRect(2, 2, 124, 124);
  x.fillStyle = dark ? '#e4e9ee' : '#3a3f45'; x.textAlign = 'center'; x.textBaseline = 'middle';
  let px = 30;   // police réduite pour que les mots longs (« Dessous », « Arrière ») tiennent dans la face
  do { x.font = `600 ${px}px system-ui, sans-serif`; px -= 1; } while (px > 14 && x.measureText(text).width > 112);
  x.fillText(text, 64, 66);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

export class NavCube {
  // camera / controls : ceux de la vue suivie ; onChange() : appelé après un changement de vue
  constructor(host, camera, controls, onChange) {
    this.camera = camera; this.controls = controls; this.onChange = onChange;
    const el = this.el = document.createElement('div');
    el.className = 'navcube';
    host.appendChild(el);
    const r = this.renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true });
    r.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
    r.setSize(112, 112);
    el.appendChild(r.domElement);
    this.scene = new THREE.Scene();
    this.cam = new THREE.OrthographicCamera(-1.25, 1.25, 1.25, -1.25, 0.1, 10);
    this.cam.up.set(0, 0, 1);
    const names = LABELS[lang()] || LABELS.fr;
    this.mats = names.map((n) => new THREE.MeshBasicMaterial({ map: faceTexture(n, false), toneMapped: false }));
    this.hoverMaps = names.map((n) => faceTexture(n, true));
    this.baseMaps = this.mats.map((m) => m.map);
    const cube = this.cube = new THREE.Mesh(new THREE.BoxGeometry(1.45, 1.45, 1.45), this.mats);
    // Y-haut -> Z-haut : +y devient le dessus, +z devient l'avant (-y)
    cube.rotation.x = Math.PI / 2;
    // ordre des matériaux après rotation : +x droite, -x gauche, +y(→+z) dessus, -y(→-z) dessous, +z(→-y) face, -z(→+y) arrière
    this.scene.add(cube);
    // axes X (rouge), Y (vert), Z (bleu) partant du coin avant gauche du dessous, comme Orca
    const o = new THREE.Vector3(-0.73, -0.73, -0.73);
    for (const [d, col] of [[[1, 0, 0], 0xe0303a], [[0, 1, 0], 0x3bb33b], [[0, 0, 1], 0x2f7bd9]]) {
      const g = new THREE.BufferGeometry().setFromPoints([o, o.clone().add(new THREE.Vector3(...d).multiplyScalar(1.75))]);
      this.scene.add(new THREE.Line(g, new THREE.LineBasicMaterial({ color: col })));
    }
    this.ray = new THREE.Raycaster();
    this.hover = -1;
    r.domElement.addEventListener('pointermove', (e) => this._hover(this._pick(e)));
    r.domElement.addEventListener('pointerleave', () => this._hover(-1));
    r.domElement.addEventListener('click', (e) => { const f = this._pick(e); if (f >= 0) this.setView(VIEWS[f]); });
    const loop = () => { requestAnimationFrame(loop); this.update(); };
    loop();
  }

  _pick(e) {
    const rc = this.renderer.domElement.getBoundingClientRect();
    const p = new THREE.Vector2(((e.clientX - rc.left) / rc.width) * 2 - 1, -((e.clientY - rc.top) / rc.height) * 2 + 1);
    this.ray.setFromCamera(p, this.cam);
    const h = this.ray.intersectObject(this.cube)[0];
    return h ? h.face.materialIndex : -1;
  }

  _hover(i) {
    if (i === this.hover) return;
    if (this.hover >= 0) this.mats[this.hover].map = this.baseMaps[this.hover];
    this.hover = i;
    if (i >= 0) this.mats[i].map = this.hoverMaps[i];
    this.renderer.domElement.style.cursor = i >= 0 ? 'pointer' : '';
  }

  // oriente la caméra suivie vers la face demandée, à la même distance de la cible
  setView(name) {
    const d = DIRS[name]; if (!d) return;
    const t = this.controls.target, dist = this.camera.position.distanceTo(t);
    this.camera.position.copy(t).add(new THREE.Vector3(...d).normalize().multiplyScalar(dist));
    this.controls.update();
    this.onChange?.(name);
  }

  // à appeler à chaque image : recopie l'orientation de la caméra suivie
  update() {
    if (!this.el.offsetParent) return;
    const dir = this.camera.position.clone().sub(this.controls.target).normalize();
    this.cam.position.copy(dir.multiplyScalar(4));
    this.cam.up.copy(this.camera.up);
    this.cam.lookAt(0, 0, 0);
    this.renderer.render(this.scene, this.cam);
  }
}
