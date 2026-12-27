const test = require('node:test');
const assert = require('node:assert/strict');
const { agrupar, mensajes } = require('../web/static/listado-completo.js');

test('cada artículo aparece una vez, con las marcas principales primero', () => {
  const grupos = agrupar({
    Electro: [{nombre:'TV', marca:'Samsung'}, {nombre:'Radio', marca:'JBL'}],
    Celulares: [{nombre:'X'}, {nombre:'A 128', marca:'Apple'}, {nombre:'A 64', marca:'Apple'}, {nombre:'Y', marca:'Honor'}]
  });
  assert.deepEqual(grupos.map(g => g.nombre), ['Apple','Samsung','Electro','Honor','Sin marca']);
  assert.deepEqual(grupos.flatMap(g => g.items.map(p => p.nombre)), ['A 64','A 128','TV','Radio','Y','X']);
});

test('partes numeradas, sin perder ni cortar productos ni enlaces', () => {
  const items = Array.from({length:500}, (_,i) => ({nombre:'Móvil + ' + i, valores:['100','103','102','100.000','103.093']}));
  const {todo, partes} = mensajes([{nombre:'Apple', items}], '27/12/2026');
  assert.ok(partes.length > 10);
  partes.forEach((p,i) => {
    assert.ok(p.length <= 4000 && p.includes('Parte '+(i+1)+' de '+partes.length));
    assert.ok(p.includes('*Apple*'));
  });
  const urls = t => t.match(/https:[^\n]+/g);
  assert.deepEqual(urls(partes.join('\n')), urls(todo));
  assert.equal(urls(todo).length, 500);
  assert.equal(urls(todo)[0], 'https://thetechroomarg.com/?producto=M%C3%B3vil+%2B+0');
});
