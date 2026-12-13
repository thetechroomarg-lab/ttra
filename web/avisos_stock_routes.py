"""Public opt-in form and lifecycle for the catalog stock alert worker."""
import asyncio
from contextlib import asynccontextmanager
import json
import logging
import os
import uuid
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, EmailStr, Field, field_validator

from web.avisos_stock import COLORES, StockAlertStore, colores_coincidentes, interpretar_busqueda, mejor_coincidencia, link_producto, normalizar, procesar_uno
from web.email_util import enviar_email
from web.login_rate_limit import LoginAttemptStore

logger = logging.getLogger(__name__)


class AvisoIn(BaseModel):
    busqueda: str = Field(min_length=3, max_length=160)
    color: str = Field(default='cualquiera', min_length=2, max_length=80)
    email: EmailStr | None = Field(default=None, max_length=254)
    sitio_web: str = Field(default='', max_length=200)  # honeypot

    @field_validator('busqueda', 'color')
    @classmethod
    def no_vacio(cls, value):
        if len(normalizar(value)) < 2:
            raise ValueError('Completá el producto y el color.')
        return value.strip()


def leer_catalogo(path):
    productos = json.loads(Path(path).read_text(encoding='utf-8'))
    if not isinstance(productos, list) or any(not isinstance(p, dict) or not isinstance(p.get('nombre'), str) for p in productos):
        raise ValueError('Catálogo inválido')
    return productos


class StockAlertWorker:
    def __init__(self, catalog_path):
        self.catalog_path = catalog_path
        self.wakeup = asyncio.Event()

    def store(self):
        default = Path(self.catalog_path()).parent / '.security' / 'avisos-stock.sqlite3'
        return StockAlertStore(os.environ.get('AVISOS_STOCK_PATH') or default)

    def notify(self):
        self.wakeup.set()

    def tick(self):
        # Check the published file every second: covers admin upload, atomic
        # replacements on a volume, and a deploy/restart while alerts are pending.
        productos = leer_catalogo(self.catalog_path())
        return procesar_uno(self.store(), productos, enviar_email)

    async def run(self):
        while True:
            self.wakeup.clear()
            try:
                await asyncio.to_thread(self.tick)
            except Exception as exc:
                logger.warning('No se pudo procesar avisos de stock (%s)', type(exc).__name__)
            try:
                await asyncio.wait_for(self.wakeup.wait(), timeout=1)
            except asyncio.TimeoutError:
                pass


def install(app, catalog_path, email_cuenta):
    worker = StockAlertWorker(catalog_path)
    app.state.stock_alerts = worker
    previous_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(application):
        async with previous_lifespan(application):
            task = None
            if os.environ.get('AVISOS_STOCK_EMAIL_ENABLED') == '1':
                if not os.environ.get('RESEND_API_KEY'):
                    raise RuntimeError('AVISOS_STOCK_EMAIL_ENABLED requiere RESEND_API_KEY')
                task = asyncio.create_task(worker.run())
            try:
                yield
            finally:
                if task:
                    task.cancel()
                    try:
                        await task
                    except asyncio.CancelledError:
                        pass

    app.router.lifespan_context = lifespan

    @app.get('/avisos-stock')
    def pagina():
        return FileResponse(Path(__file__).parent / 'static' / 'avisos-stock.html')

    @app.get('/api/avisos-stock/sesion')
    def sesion(request: Request):
        return JSONResponse({'autenticado': bool(email_cuenta(request))}, headers={'Cache-Control': 'private, no-store'})

    @app.get('/api/avisos-stock/colores')
    def colores():
        return COLORES

    @app.post('/api/avisos-stock')
    def registrar(entrada: AvisoIn, request: Request):
        respuesta = {'estado': 'guardado', 'mensaje': 'Listo. Te aviso por email cuando ingrese. Un solo correo para esta búsqueda.'}
        if entrada.sitio_web:
            return respuesta
        if entrada.color == 'cualquiera' and not interpretar_busqueda(entrada.busqueda, entrada.color)[1] if interpretar_busqueda(entrada.busqueda, entrada.color) else True:
            raise HTTPException(422, 'Escribí el modelo y el color que buscás.')
        if interpretar_busqueda(entrada.busqueda, entrada.color) is None:
            raise HTTPException(422, 'Escribí un producto y una sola preferencia de color, sin negaciones ni alternativas. El color del texto y el selector deben coincidir.')
        email = email_cuenta(request) or entrada.email
        if not email:
            return JSONResponse({'detail': 'Escribí tu email para recibir el aviso. No necesitás crear una cuenta.', 'email_requerido': True}, status_code=422)
        store = worker.store()
        limits = LoginAttemptStore(store.path.with_name('avisos-stock-limits.sqlite3'))
        # Railway peers share the edge IP. Scope this budget to a signed
        # session/account instead; the email budget also survives cookie resets.
        ident = request.session.get('cliente_id') or request.session.setdefault('avisos_stock_anon', str(uuid.uuid4()))
        if not limits.reserve(('stock-session', ident), 6, 600):
            raise HTTPException(429, 'Hiciste varios intentos. Volvé a probar en 10 minutos.')
        if not limits.reserve(('stock-email', str(email).lower()), 6, 3600):
            raise HTTPException(429, 'Ya recibí varias solicitudes para ese email. Probá más tarde.')
        try:
            productos = leer_catalogo(catalog_path())
        except (OSError, ValueError):
            raise HTTPException(503, 'Estoy actualizando el catálogo. Probá de nuevo en unos minutos.')
        match = mejor_coincidencia(entrada.busqueda, entrada.color, productos)
        if match:
            color_real = colores_coincidentes(entrada.busqueda, entrada.color, match)[0]
            mensaje = '¡Ya hay una coincidencia disponible!'
            if color_real:
                mensaje += f' Color: {color_real}.'
            return {'estado': 'disponible', 'mensaje': mensaje, 'color': color_real,
                    'nombre': match['nombre'], 'url': link_producto(match['nombre'])}
        try:
            store.registrar(str(email), entrada.busqueda, entrada.color)
        except ValueError as exc:
            raise HTTPException(429, str(exc)) from exc
        return respuesta
