const assert = require('node:assert/strict');
const fs = require('node:fs');
const home = fs.readFileSync('web/static/index.html','utf8');
assert.ok(!/<script\b[^>]*\bsrc=["']\/?navidad\.js(?:\?[^"']*)?["']/i.test(home),'La portada pública no debe cargar el modo Navidad');
console.log('Modo Navidad desactivado en la portada');
