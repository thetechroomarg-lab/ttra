"""Public opt-in form and lifecycle for the catalog stock alert worker."""
import asyncio
from contextlib import asynccontextmanager
import json
import logging
import os
from pathlib import Path

from fastapi import HTTPException, Request
from pydantic import BaseModel, EmailStr, Field, field_validator

from web.avisos_stock import COLORES, StockAlertStore, coincide, link_producto, normalizar, procesar_uno
from web.email_util import enviar_email
from web.login_rate_limit import LoginAttemptStore

logger = logging.getLogger(__name__)


class AvisoIn(BaseModel):
    busqueda: str = Field(min_length=3, max_length=160)
    color: str = Field(min_length=2, max_length=80)
    email: EmailStr = Field(max_length=254)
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


def install(app, catalog_path):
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

    @app.get('/api/avisos-stock/colores')
    def colores():
        return COLORES

    @app.post('/api/avisos-stock')
    def registrar(entrada: AvisoIn, request: Request):
        respuesta = {'estado': 'guardado', 'mensaje': 'Listo. Te aviso por email cuando ingrese. Un solo correo para esta búsqueda.'}
        if entrada.sitio_web:
            return respuesta
        store = worker.store()
        limits = LoginAttemptStore(store.path.with_name('avisos-stock-limits.sqlite3'))
        ip = request.client.host if request.client else 'desconocido'
        if not limits.reserve(('stock-ip', ip), 6, 600):
            raise HTTPException(429, 'Hiciste varios intentos. Volvé a probar en 10 minutos.')
        if not limits.reserve(('stock-email', str(entrada.email).lower()), 6, 3600):
            raise HTTPException(429, 'Ya recibí varias solicitudes para ese email. Probá más tarde.')
        try:
            productos = leer_catalogo(catalog_path())
        except (OSError, ValueError):
            raise HTTPException(503, 'Estoy actualizando el catálogo. Probá de nuevo en unos minutos.')
        match = next((p for p in productos if coincide(entrada.busqueda, entrada.color, p)), None)
        if match:
            return {'estado': 'disponible', 'mensaje': '¡Ya hay una coincidencia disponible!',
                    'nombre': match['nombre'], 'url': link_producto(match['nombre'])}
        try:
            store.registrar(str(entrada.email), entrada.busqueda, entrada.color)
        except ValueError as exc:
            raise HTTPException(429, str(exc)) from exc
        return respuesta
