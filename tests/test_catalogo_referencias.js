const {test} = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {runInNewContext} = require('node:vm');

const root = join(__dirname, '../web/static');
const index = JSON.parse(readFileSync(join(root, 'catalog-images/index.json')));
const script = readFileSync(join(root, 'catalog-images.js'), 'utf8');
const context = {window:{}, fetch:async () => ({ok:true, json:async () => index})};
runInNewContext(script.replace('window.TTRACatalogImages={enhance}', 'window.TTRACatalogImages={enhance,variante}'),context);
const {variante} = context.window.TTRACatalogImages;

test('Solo los colores indicados admiten una referencia sin color', async () => {
  for (const [nombre, colores] of Object.entries({
    'SAMSUNG A36 5g 128/8GB Dual':['Dark Blue','Dark Green'],
    'Parlante JBL PartyBox 720':['STOCK'],
    'Lenovo LP40 PRO':['Negro'],
    'Zenei Mochila De Viaje Carry On Zenei':['Gris'],
    'SKMEI Skmei 9185':['Negro (detalles blancos)']
  })) {
    for (const c of colores) {
      const v = variante(index[nombre], c);
      // La referencia sigue autorizada, pero una foto exacta del mismo color
      // publicada después tiene prioridad (también cuando comparte el archivo).
      const referencia = index[nombre].find(x => x.color === null && x.referenciaPara?.includes(c));
      assert.ok(referencia, `Falta referencia autorizada de ${nombre} / ${c}`);
      const exacta = index[nombre].find(x => x.color === c);
      assert.equal(v, exacta || referencia);
      assert.match(v.src, /\.webp$/);
      assert.equal((await context.window.ttraImagenProducto({nombre,colores:[c]})).src,v.src);
    }
    assert.match(variante(index[nombre], 'Color desconocido').src, /placeholder/);
  }
});

test('El color exacto tiene prioridad sobre la referencia', () => {
  const rows = index['Zenei Mochila De Viaje Carry On Zenei'];
  assert.equal(variante(rows,'Negro').color,'Negro');
  const propia = {color:'Gris',src:'gris.webp'};
  assert.equal(variante([...rows,propia],'Gris'),propia);
});
