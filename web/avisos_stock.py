"""One-shot stock alerts. SQLite lives on the catalog's persistent volume.

A claimed alert freezes its email and idempotency key. Uncertain sends can only
retry inside Resend's 24-hour window (we use 23h); later they need reconciliation.
"""
import hashlib
import html
import json
import logging
import math
import os
import re
import sqlite3
import time
import unicodedata
import uuid
from contextlib import closing
from pathlib import Path
from urllib.parse import urlencode

logger = logging.getLogger(__name__)
RETRY_WINDOW = 23 * 3600
LEASE_SECONDS = 120
COLORES = {
    'cualquiera': 'Sin preferencia', 'negro': 'Negro', 'blanco': 'Blanco',
    'azul': 'Azul', 'verde': 'Verde', 'rojo': 'Rojo', 'rosa': 'Rosa',
    'violeta': 'Violeta', 'gris': 'Gris', 'plateado': 'Plateado',
    'dorado': 'Dorado', 'naranja': 'Naranja', 'amarillo': 'Amarillo',
}
_COLOR_ALIAS = {
    'negro': {'negro', 'black', 'jetblack'}, 'blanco': {'blanco', 'white'},
    'azul': {'azul', 'blue', 'navy', 'indigo', 'icyblue'},
    'verde': {'verde', 'green'}, 'rojo': {'rojo', 'red'},
    'rosa': {'rosa', 'pink'}, 'violeta': {'violeta', 'violet', 'purple', 'lavender'},
    'gris': {'gris', 'gray', 'grey', 'graphite', 'grafito'},
    'plateado': {'plateado', 'plateada', 'plata', 'silver'},
    'dorado': {'dorado', 'gold'}, 'naranja': {'naranja', 'orange'},
    'amarillo': {'amarillo', 'yellow'},
}
_VARIANTES = {'pro', 'max', 'plus', 'ultra', 'mini', 'lite', 'fe', 'air', 'edge', 'fusion', 'neo', 'power', 'play'}
_ACCESORIOS = {'funda', 'case', 'cargador', 'charger', 'cable', 'protector', 'vidrio', 'templado', 'correa', 'malla', 'strap', 'repuesto'}
_USADO = {'usado', 'usada', 'used', 'cpo', 'reacondicionado', 'swap'}
_STOP = {'busco', 'quiero', 'un', 'una', 'el', 'la', 'de', 'con', 'nuevo', 'nueva'}


def normalizar(value):
    value = ''.join(c for c in unicodedata.normalize('NFKD', value.lower()) if not unicodedata.combining(c))
    value = value.replace('+', ' plus ')
    value = re.sub(r'(\d)\s+(gb|tb)\b', r'\1\2', value)
    return ' '.join(re.findall(r'[a-z0-9]+', value))


def tokens(value):
    return set(normalizar(value).split())


def disponible(p):
    try:
        precio = float(p.get('usd', 0))
        if not math.isfinite(precio) or precio <= 0:
            return False
    except (ValueError, TypeError):
        return False
    if p.get('disponible') is False:
        return False
    if 'stock' in p:
        stock = p['stock']
        if isinstance(stock, (int, float)):
            return stock > 0
        return normalizar(str(stock)) in {'si', 'disponible', 'true'}
    # Published catalog omits unavailable products; absence is not zero stock.
    return True


def coincide(busqueda, color, p):
    if not isinstance(p, dict) or not disponible(p):
        return False
    q = tokens(busqueda) - _STOP
    name = tokens(str(p.get('nombre', '')))
    # 's/cargador' is a sales condition on phones, not an accessory type.
    tipo = tokens(re.sub(r'\b(?:s|sin|con)[ /]+cargador\b', '', normalizar(str(p.get('nombre', '')))))
    if (tipo & _ACCESORIOS) - (q & _ACCESORIOS):
        return False
    if not q or not (q - _USADO) <= name:
        return False
    if bool(q & _USADO) != bool((name | tokens(str(p.get('categoria', '')))) & _USADO):
        return False
    if (any(any(c.isdigit() for c in t) for t in q) or q & _VARIANTES) and q & _VARIANTES != name & _VARIANTES:
        return False
    color = normalizar(color)
    if color == 'cualquiera':
        return True
    for actual in p.get('colores') or []:
        if color in _COLOR_ALIAS:
            if tokens(str(actual)) & _COLOR_ALIAS[color]:
                return True
        elif color == normalizar(str(actual)):
            return True
    return False


def link_producto(nombre):
    return 'https://thetechroomarg.com/?' + urlencode({'producto': nombre})


def email_payload(row, p):
    nombre = str(p['nombre'])
    color = COLORES.get(row['color'], row['color'])
    return {
        'destinatario': row['email'],
        'asunto': 'Ya ingresó lo que buscabas · The Tech Room Arg',
        'html': '<!doctype html><html lang="es"><body style="font-family:Arial,sans-serif;color:#20231e;line-height:1.6">'
                '<h1>¡Ya ingresó lo que buscabas!</h1>'
                f'<p>Hay una coincidencia para tu búsqueda <strong>{html.escape(row["busqueda"])}</strong>'
                f' · color: {html.escape(color)}.</p><h2>{html.escape(nombre)}</h2>'
                f'<p><a href="{html.escape(link_producto(nombre), quote=True)}">Ver producto y disponibilidad</a></p>'
                '<p>Disponible al momento de este aviso, sujeto a ventas. Este aviso no reserva el producto.</p>'
                '<p>Este es el único correo de esta búsqueda. Tu aviso ya no volverá a enviarse.</p>'
                '<p>Vlad · The Tech Room Arg</p></body></html>',
    }


class StockAlertStore:
    def __init__(self, path):
        self.path = Path(path)

    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(fd)
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute('''CREATE TABLE IF NOT EXISTS avisos (
          id TEXT PRIMARY KEY, clave TEXT NOT NULL UNIQUE, email TEXT NOT NULL,
          busqueda TEXT NOT NULL, color TEXT NOT NULL, creado REAL NOT NULL,
          estado TEXT NOT NULL DEFAULT 'pendiente', payload TEXT,
          primer_intento REAL, siguiente REAL NOT NULL DEFAULT 0,
          email_id TEXT, error TEXT, enviado REAL
        )''')
        db.execute('CREATE INDEX IF NOT EXISTS avisos_cola ON avisos(estado, siguiente)')
        return db

    def registrar(self, email, busqueda, color, *, now=None):
        now = time.time() if now is None else now
        email, color = email.strip().lower(), normalizar(color)
        clave = hashlib.sha256(json.dumps([email, normalizar(busqueda), color]).encode()).hexdigest()
        with closing(self._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            existing = db.execute('SELECT id FROM avisos WHERE clave=?', (clave,)).fetchone()
            if existing:
                return existing['id']
            count = db.execute("SELECT count(*) FROM avisos WHERE email=? AND estado IN ('pendiente','enviando')", (email,)).fetchone()[0]
            if count >= 5:
                raise ValueError('Ya tenés cinco avisos pendientes para este email.')
            ident = str(uuid.uuid4())
            db.execute('INSERT INTO avisos(id,clave,email,busqueda,color,creado) VALUES (?,?,?,?,?,?)',
                       (ident, clave, email, busqueda.strip(), color, now))
            return ident

    def listar(self):
        with closing(self._connect()) as db:
            return [dict(r) for r in db.execute('SELECT * FROM avisos ORDER BY creado')]

    def pendientes(self):
        with closing(self._connect()) as db:
            return [dict(r) for r in db.execute("SELECT * FROM avisos WHERE estado='pendiente'")]

    def reservar(self, productos, *, now=None):
        now = time.time() if now is None else now
        with closing(self._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            db.execute("UPDATE avisos SET estado='revision',error='ventana_idempotente_vencida' WHERE estado='enviando' AND primer_intento <= ?", (now - RETRY_WINDOW,))
            retry = db.execute("SELECT * FROM avisos WHERE estado='enviando' AND siguiente<=? ORDER BY primer_intento LIMIT 1", (now,)).fetchone()
            chosen = dict(retry) if retry else None
            if not chosen:
                for r in db.execute("SELECT * FROM avisos WHERE estado='pendiente' ORDER BY creado"):
                    match = next((p for p in productos if coincide(r['busqueda'], r['color'], p)), None)
                    if match:
                        chosen = dict(r)
                        chosen['payload'] = json.dumps(email_payload(chosen, match), ensure_ascii=False)
                        chosen['primer_intento'] = now
                        break
            if not chosen:
                return None
            db.execute("UPDATE avisos SET estado='enviando',payload=?,primer_intento=?,siguiente=? WHERE id=?",
                       (chosen['payload'], chosen['primer_intento'], now + LEASE_SECONDS, chosen['id']))
            return chosen

    def resultado(self, ident, *, email_id=None, error=None, now=None):
        now = time.time() if now is None else now
        with closing(self._connect()) as db, db:
            if error:
                db.execute("UPDATE avisos SET error=?,siguiente=? WHERE id=? AND estado='enviando'", (error, now + LEASE_SECONDS, ident))
            else:
                db.execute("UPDATE avisos SET estado='enviado',email_id=?,enviado=?,error=NULL WHERE id=? AND estado='enviando'", (email_id, now, ident))


def procesar_uno(store, productos, sender, *, now=None):
    row = store.reservar(productos, now=now)
    if not row:
        return False
    payload = json.loads(row['payload'])
    try:
        email_id = sender(payload['destinatario'], payload['asunto'], payload['html'],
                          idempotency_key='aviso-stock/' + row['id'])
        if not email_id:
            raise RuntimeError('Resend no devolvió identificador')
    except Exception as exc:
        # Never log addresses, provider response bodies, or user search text.
        store.resultado(row['id'], error=type(exc).__name__, now=now)
        logger.warning('Aviso %s: envío pendiente de verificación (%s)', row['id'], type(exc).__name__)
    else:
        store.resultado(row['id'], email_id=email_id, now=now)
        logger.info('Aviso %s: envío aceptado', row['id'])
    return True
