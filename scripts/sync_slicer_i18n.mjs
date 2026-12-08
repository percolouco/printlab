// Recopie dans le dictionnaire commun (app/static/i18n-en.js) les traductions du Slicer qui n'y sont pas encore.
import fs from 'fs';
const slicer = fs.readFileSync('app/slicer/static/js/i18n.js', 'utf8');
const enSrc = slicer.slice(slicer.indexOf('const EN = {') + 11, slicer.indexOf('\n};', slicer.indexOf('const EN = {')) + 2);
const EN = Function('return ' + enSrc)();
const path = 'app/static/i18n-en.js', g = fs.readFileSync(path, 'utf8');
const win = {}; Function('window', g)(win);
const add = Object.entries(EN).filter(([k]) => !(k in win.PL_EN));
if (add.length) fs.writeFileSync(path, g.replace(/\n};\s*$/, '\n' + add.map(([k, v]) => `${JSON.stringify(k)}: ${JSON.stringify(v)},`).join('\n') + '\n};\n'));
console.log(add.length, 'ajoutées');
