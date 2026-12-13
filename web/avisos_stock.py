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
from functools import lru_cache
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
_STOP = {'busco', 'quiero', 'un', 'una', 'el', 'la', 'de', 'con', 'nuevo', 'nueva',
         'me', 'gustaria', 'interesa', 'necesito', 'estoy', 'buscando', 'recibir',
         'notificacion', 'aviso', 'avisame', 'avisar', 'cuando', 'llegue', 'lleguen',
         'ingrese', 'ingresen', 'haya', 'disponible', 'disponibles', 'stock',
         'que', 'sea', 'en', 'del', 'por', 'favor', 'color', 'colores', 'tenga',
         'capacidad', 'almacenamiento', 'memoria', 'telefono', 'celular'}

# Verified commercial names, scoped to the physical model. Unknown finishes
# are deliberately not guessed (e.g. Midnight/Starlight differ by product).
# Sources: https://www.apple.com/iphone-17/specs/
#          https://www.apple.com/es/iphone-17/
_ACABADOS = (
    {'modelo': {'iphone', '17'}, 'nombres': {'sage', 'salvia', 'verde salvia'}, 'familia': 'verde'},
    {'modelo': {'iphone', '17'}, 'nombres': {'mist blue', 'azul neblina'}, 'familia': 'azul'},
    {'modelo': {'iphone', '17'}, 'nombres': {'lavender', 'lavanda'}, 'familia': 'violeta'},
)
_COLORES_TEXTO = set(COLORES) - {'cualquiera'}
_COLORES_TEXTO |= {alias for aliases in _COLOR_ALIAS.values() for alias in aliases}
_COLORES_TEXTO |= {nombre for acabado in _ACABADOS for nombre in acabado['nombres']}


@lru_cache(maxsize=2048)
def interpretar_busqueda(busqueda, color):
    texto = normalizar(busqueda)
    # Negation/alternatives need clarification, not an opposite automatic match.
    if tokens(texto) & {'no', 'excepto', 'menos', 'o', 'sin'}:
        return None
    requisitos_color = [] if normalizar(color) == 'cualquiera' else [normalizar(color)]
    for term in sorted(_COLORES_TEXTO, key=lambda t: (-len(t.split()), -len(t), t)):
        pattern = r'(?<!\w)' + re.escape(term) + r'(?!\w)'
        if re.search(pattern, texto):
            requisitos_color.append(term)
            texto = re.sub(pattern, ' ', texto)
    familias = {f for r in requisitos_color for f in familias_color(r)}
    if len(familias) > 1:
        return None
    q = tokens(texto) - _STOP
    # Capacity alone isn't a product identity.
    identidad = q - _USADO - _VARIANTES
    identidad = {t for t in identidad if not re.fullmatch(r'\d+(?:gb|tb|g)?', t)}
    if not identidad:
        return None
    return q, requisitos_color


def familias_color(nombre):
    nombre = normalizar(nombre)
    familias = {familia for familia, aliases in _COLOR_ALIAS.items() if nombre in aliases}
    familias |= {a['familia'] for a in _ACABADOS if nombre in a['nombres']}
    return familias


def _acepta_color(requisito, actual, p):
    real = normalizar(actual)
    # Translate basic English color words; preserve specific commercial finishes.
    es_acabado = any(requisito in a['nombres'] for a in _ACABADOS)
    if not es_acabado:
        requisito = next((f for f, aliases in _COLOR_ALIAS.items() if requisito in aliases), requisito)
    if requisito == real:
        return True
    modelo = tokens(str(p.get('nombre', '')))
    for acabado in _ACABADOS:
        if acabado['modelo'] <= modelo and not modelo & _VARIANTES and real in acabado['nombres']:
            if requisito in acabado['nombres'] or requisito == acabado['familia']:
                return True
    return requisito in _COLOR_ALIAS and bool(tokens(actual) & _COLOR_ALIAS[requisito])


def colores_coincidentes(busqueda, color, p):
    interpretacion = interpretar_busqueda(busqueda, color)
    if interpretacion is None:
        return []
    _, requisitos = interpretacion
    colores = p.get('colores') or []
    if not requisitos:
        return colores or [None]
    return [c for c in colores if all(_acepta_color(r, str(c), p) for r in requisitos)]



def normalizar(value):
    value = ''.join(c for c in unicodedata.normalize('NFKD', value.lower()) if not unicodedata.combining(c))
    value = value.replace('+', ' plus ')
    value = re.sub(r'\bi\s+phone\b', 'iphone', value)
    value = re.sub(r'\b(gigas?|gigabytes?)\b', 'gb', value)
    value = re.sub(r'\b(teras?|terabytes?)\b', 'tb', value)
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
    interpretacion = interpretar_busqueda(busqueda, color)
    if interpretacion is None:
        return False
    q, _ = interpretacion
    name = tokens(str(p.get('nombre', '')))
    # 's/cargador' is a sales condition on phones, not an accessory type.
    tipo = tokens(re.sub(r'\b(?:s|sin|con)[ /]+cargador\b', '', normalizar(str(p.get('nombre', '')))))
    if (tipo & _ACCESORIOS) - (q & _ACCESORIOS):
        return False
    if not q or not (q - _USADO) <= name:
        return False
    if bool(q & _USADO) != bool((name | tokens(str(p.get('categoria', '')))) & _USADO):
        return False
    modelo_explicito = any(any(c.isdigit() for c in t) and not re.fullmatch(r'\d+(?:gb|tb|g)', t) for t in q)
    if (modelo_explicito or q & _VARIANTES) and q & _VARIANTES != name & _VARIANTES:
        return False
    return bool(colores_coincidentes(busqueda, color, p))


def mejor_coincidencia(busqueda, color, productos):
    interpretacion = interpretar_busqueda(busqueda, color)
    if interpretacion is None:
        return None
    q, _ = interpretacion
    candidatos = [p for p in productos if coincide(busqueda, color, p)]
    # Only rank candidates satisfying every explicit requirement. Prefer fewer
    # unspecified model qualifiers, then fewer extra terms; stable tie-break.
    return min(candidatos, key=lambda p: (
        len((tokens(p['nombre']) & _VARIANTES) - q),
        len(tokens(p['nombre']) - q), normalizar(p['nombre']),
    ), default=None)


def link_producto(nombre):
    return 'https://thetechroomarg.com/?' + urlencode({'producto': nombre})


def email_payload(row, p):
    nombre = str(p['nombre'])
    color = COLORES.get(row['color'], row['color'])
    coincidentes = colores_coincidentes(row['busqueda'], row['color'], p)
    color_real = str(coincidentes[0]) if coincidentes and coincidentes[0] else 'No informado'
    return {
        'destinatario': row['email'],
        'asunto': 'Ya ingresó lo que buscabas · The Tech Room Arg',
        'html': '<!doctype html><html lang="es"><body style="font-family:Arial,sans-serif;color:#20231e;line-height:1.6">'
                '<h1>¡Ya ingresó lo que buscabas!</h1>'
                f'<p>Hay una coincidencia para tu búsqueda <strong>{html.escape(row["busqueda"])}</strong>'
                f' · preferencia: {html.escape(color)}.</p><h2>{html.escape(nombre)}</h2>'
                f'<p>Color disponible: <strong>{html.escape(color_real)}</strong>.</p>'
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
                    match = mejor_coincidencia(r['busqueda'], r['color'], productos)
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
