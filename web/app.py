import hashlib
import html
import json
import logging
import math
import os
import posixpath
import re
import secrets
import string
import threading
import time
import unicodedata
import uuid
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from pathlib import Path
from typing import Literal
from urllib.parse import quote, urlencode, urlparse

import httpx
from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, FileResponse, RedirectResponse, HTMLResponse, PlainTextResponse, Response
from web.public_static import PublicStaticFiles
from pydantic import BaseModel, EmailStr, Field
from starlette.middleware.sessions import SessionMiddleware

from web.historial_importado import tarjeta_importada
from web import listado_whatsapp, cadetes, canjes, paginas_canjes, pagos_entrega, buscador, catalogo, cuentas, cupones, domicilios, entregas, fidelidad, interacciones, mail_cuenta, mail_pedido, mayoristas, pedidos, promo_cargador, push_cadete, recibos, recibos_manuales, referidos, saldo_cadete, saldo_favor, slugs
from web.login_rate_limit import LoginAttemptStore
from web.ui_helpers import _clientes_admin_activo, admin_session_version
from web.email_util import EnvioEmailError, enviar_email
from web import aeo, mcp_publico, mail_simple, resenias, merchandising
from web.mailing import assets as mailing_assets, campanias, destinatarios, envio as mailing_envio, servicio as mailing_servicio, template as mailing_template
from web.productos import resolver_proveedor
from web.supabase_client import get_client
from web import cotizacion as cotizacion_admin
from web import precios_recibo
from web import ganancia_servicio
from web import remeras, upsell_logistica
from web import stock_usados
from web import zona_envio
from web.ui_helpers import (
    _html_direccion_entrega,
    CADETE_SLUG,
    _ADMIN_CLIENTES_ESTILO,
    _ADMIN_CLIENTES_PWA_HEAD,
    _ADMIN_CLIENTES_PWA_SCRIPT,
    _CADETE_ESTILO,
    _CADETE_PWA_HEAD,
    _DIAS_SEMANA,
    _ICONO_OJO,
    _ICONO_TACHO,
    _cadete_activo,
    _clientes_admin_activo,
    descuentos_pedido,
    _formatear_entero_ar,
    _formatear_fecha_ar,
    _json_para_script,
    _leer_ui,
    _link_whatsapp_cliente,
    _puede_operar_entrega,
    _query_maps,
    _ranking_productos_consultados,
)
from web.chat import responder
from web.reglas import WHATSAPP

# Interruptor: False = buscador gratis (sin IA). True = IA (Claude, tu API key).
# Para volver a la IA, cambiá esto a True y reiniciá el servidor.
USAR_IA = False

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("web")
# httpx/httpcore loguean cada request salvo Supabase en INFO, incluyendo la
# URL completa — y las consultas por email/celular (ej. login, reseteo de
# password) van como query string ahí (".../clientes?email=eq.juan@x.com").
# Con el nivel de arriba eso terminaba en los logs de Railway en texto plano.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

load_dotenv(Path(__file__).parent / ".env")

BASE = Path(__file__).parent
_UI_DIR = BASE / "ui"


def _leer_ui(nombre):
    """Lee un fragmento estatico de HTML/CSS desde web/ui/.

    Vive fuera de web/static/ (que se sirve publico) y fuera de app.py para que
    el modulo no cargue con decenas de KB de CSS inline. Lo que devuelve es
    identico al literal que habia antes: se inyecta igual en los f-strings.
    """
    return (_UI_DIR / nombre).read_text(encoding="utf-8")


# En producción (Railway) apunta a un volumen persistente vía la variable de
# entorno PRODUCTOS_PATH; en local, cae al archivo de siempre junto al código.
PRODUCTOS_PATH = Path(os.environ.get("PRODUCTOS_PATH", str(BASE / "productos.json")))
_MAILING_ASSETS_ENV = os.environ.get("MAILING_ASSETS_PATH")
MAILING_ASSETS_PATH = Path(_MAILING_ASSETS_ENV) if _MAILING_ASSETS_ENV else None
# No se sirve al navegador: se genera junto al catálogo para enriquecer el
# detalle administrativo de cada pedido sin exponer proveedores al público.
PROVEEDORES_PATH = Path(os.environ.get("PROVEEDORES_PATH", str(BASE / "proveedores.json")))
COSTOS_PATH = Path(os.environ.get(
    "COSTOS_PATH", str(PRODUCTOS_PATH.with_name("costos.json"))
))
CATALOGO_MANIFEST_PATH = Path(os.environ.get(
    "CATALOGO_MANIFEST_PATH",
    str(PRODUCTOS_PATH.with_name("catalogo-manifest.json")),
))
_CAMPOS_PRIVADOS_CATALOGO = frozenset({"costo", "margen", "proveedor", "capacidad"})
ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN")
ADMIN_CLIENTES_PASSWORD = os.environ.get("ADMIN_CLIENTES_PASSWORD")
if not ADMIN_CLIENTES_PASSWORD:
    # Sin fallback: esta contraseña es la única puerta al panel con datos de
    # clientes (nombre/celular/email/historial) y a poder resetear passwords
    # ajenas — un valor por defecto adivinable ahí es un agujero de seguridad,
    # no una comodidad de desarrollo. Mejor que el server no arranque.
    raise RuntimeError("ADMIN_CLIENTES_PASSWORD no configurado — no se puede iniciar el servidor")
# Tope de gasto por chat/cliente (USD). Al superarlo, se lo deriva al WhatsApp.
LIMITE_USD = 0.25
_gasto = {}  # sesion -> USD acumulado

# /docs, /redoc y /openapi.json listan todas las rutas (admin incluidas): solo se
# publican si se pide explícitamente con ENABLE_API_DOCS=1 (desarrollo local).
_API_DOCS = (os.environ.get("ENABLE_API_DOCS") or "").strip().lower() in {"1", "true", "yes", "on"}
app = FastAPI(
    docs_url="/docs" if _API_DOCS else None,
    redoc_url="/redoc" if _API_DOCS else None,
    openapi_url="/openapi.json" if _API_DOCS else None,
)
security_logger = logging.getLogger("web.security")


@app.get("/api/configuracion-publica")
async def configuracion_publica():
    """Configuración que el navegador necesita para servicios públicos.

    La clave de Maps se entrega al navegador porque la API de JavaScript la
    requiere allí. Su seguridad depende de las restricciones configuradas en
    Google Cloud, no de ocultarla en el código cliente.
    """
    return {"google_maps_api_key": os.environ.get("GOOGLE_MAPS_API_KEY", "").strip()}


@app.exception_handler(RequestValidationError)
async def _manejar_error_validacion(request: Request, exc: RequestValidationError):
    # El detalle default de FastAPI/Pydantic incluye "input" con el valor
    # crudo que falló la validación — si ese campo es una contraseña, la
    # devuelve en texto plano en la respuesta. Acá la reemplazamos por un
    # mensaje propio (mismo formato {"error": ...} que usa el resto de la
    # app) sin exponer ningún valor de entrada.
    campos = {".".join(str(p) for p in err["loc"] if p != "body") for err in exc.errors()}
    if "password" in campos:
        mensaje = "La contraseña tiene que tener al menos 8 caracteres."
    elif "email" in campos:
        mensaje = "Revisá el email: no parece válido."
    else:
        mensaje = "Revisá los datos ingresados e intentá de nuevo."
    return JSONResponse(status_code=422, content={"error": mensaje})


def _public_app_base_url(request: Request):
    base_publica = (os.environ.get("PUBLIC_APP_URL") or "").strip()
    if base_publica:
        return base_publica.rstrip("/")
    forwarded_host = (request.headers.get("x-forwarded-host") or "").split(",")[0].strip()
    if forwarded_host:
        forwarded_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip() or "https"
        return f"{forwarded_proto}://{forwarded_host}".rstrip("/")
    return str(request.base_url).rstrip("/")


def _public_login_url(request: Request):
    url = f"{_public_app_base_url(request)}/login.html"
    if request.query_params.get("modo") == "fallout":
        return f"{url}?modo=fallout"
    return url


def _public_producto_mailing_url(request: Request, nombre_producto: str, codigo: str):
    query = urlencode({
        "producto": slugs.slug(nombre_producto),
        "agregar": "1",
        "codigo": codigo,
    })
    return f"{_public_app_base_url(request)}/?{query}"


_CSP_REPORT_ONLY = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' https://www.googletagmanager.com https://maps.googleapis.com; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com; "
    "img-src 'self' data: blob: https:; "
    "connect-src 'self' https://*.google-analytics.com https://*.googletagmanager.com https://maps.googleapis.com; "
    "frame-src https://open.spotify.com https://www.google.com; "
    "frame-ancestors 'self'; base-uri 'self'; object-src 'none'; form-action 'self'"
)


_MAX_BODY_BYTES = 16 * 1024 * 1024  # holgado: el mayor upload legítimo es de 8 MB


@app.middleware("http")
async def limitar_tamano_cuerpo(request: Request, call_next):
    """Rechaza cuerpos declarados por encima del tope antes de leerlos."""
    declarado = request.headers.get("content-length")
    if declarado and declarado.isdigit() and int(declarado) > _MAX_BODY_BYTES:
        security_logger.warning("Cuerpo demasiado grande rechazado: %s %s", request.method, request.url.path)
        return JSONResponse({"error": "El pedido es demasiado grande"}, status_code=413)
    return await call_next(request)


@app.middleware("http")
async def mismo_origen(request: Request, call_next):
    """Defensa CSRF además de SameSite=Lax: un POST/PUT/PATCH/DELETE que trae
    Origin (todos los navegadores lo mandan) tiene que venir de este mismo
    sitio. Los pedidos server-to-server no mandan Origin y no se tocan."""
    origen = request.headers.get("origin")
    if request.method not in {"GET", "HEAD", "OPTIONS"} and origen is not None:
        # Un navegador no deja que otro sitio fije Host ni X-Forwarded-Host,
        # así que aceptar cualquiera de los dos no abre nada.
        propios = {
            (request.headers.get("host") or "").lower(),
            (request.headers.get("x-forwarded-host") or "").split(",")[0].strip().lower(),
            urlparse(os.environ.get("PUBLIC_APP_URL") or "").netloc.lower(),
        } - {""}
        if urlparse(origen).netloc.lower() not in propios:
            security_logger.warning("Origen no permitido: %s %s", request.method, request.url.path)
            return JSONResponse({"error": "Origen no permitido"}, status_code=403)
    return await call_next(request)


@app.middleware("http")
async def sin_cache_estaticos(request: Request, call_next):
    """Evita que el navegador se quede con una versión vieja de JS/CSS
    cacheada tras un simple F5 (cada refresh revalida contra el archivo
    real en disco)."""
    if _session_https_only:
        # TLS terminates at the platform edge; keep redirects HTTPS without
        # trusting caller-controlled forwarding headers for client identity.
        request.scope["scheme"] = "https"
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Content-Security-Policy"] = "frame-ancestors 'self'; base-uri 'self'; object-src 'none'"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), payment=(), geolocation=(self)"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    # CSP completa en modo "solo reportar": las páginas tienen <script> inline,
    # así que primero se miran las violaciones en la consola antes de exigirla.
    response.headers["Content-Security-Policy-Report-Only"] = _CSP_REPORT_ONLY
    if request.url.scheme == "https" or _session_https_only:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    path = _normalizar_ruta(request.url.path)
    if (path.startswith(("/api/", "/admin/")) or response.status_code >= 400
            or "text/html" in response.headers.get("content-type", "")
            or "application/json" in response.headers.get("content-type", "")):
        response.headers["Cache-Control"] = "private, no-store"
    if request.url.path.endswith((".js", ".css")):
        response.headers["Cache-Control"] = "no-cache"
    return response


_RUTAS_HTML_PUBLICAS = {"/login.html", "/index.html"}


def _normalizar_ruta(path):
    """Normaliza un path de request al MISMO criterio que usa StaticFiles
    para resolver qué archivo termina sirviendo: colapsa barras repetidas
    (incluida la excepción POSIX de "//" inicial, que posixpath.normpath por
    sí solo NO colapsa) y después resuelve segmentos "." y ".." con
    posixpath.normpath — esto último es imprescindible porque uvicorn ya
    decodifica %2e/%2f antes de que la app vea el path, así que
    "/foo/%2e%2e/" llega literalmente como "/foo/../" y hay que resolverlo
    como "/", no compararlo tal cual contra un sufijo .html."""
    ruta = re.sub(r"/+", "/", path)
    ruta = posixpath.normpath(ruta)
    if not ruta.startswith("/"):
        ruta = "/" + ruta
    return ruta.lower()


@app.middleware("http")
async def gate_paginas_html(request: Request, call_next):
    """El StaticFiles mount de más abajo serviría cualquier .html (incluido
    index.html o catalogo.html) sin pasar por el chequeo de sesión que sí
    tiene GET "/". Esto cierra ese agujero: cualquier .html estático, salvo
    login.html (la página de login/registro, que tiene que ser pública),
    requiere sesión activa — usando la MISMA normalización de path que
    aplica StaticFiles, no una comparación contra el path crudo (ver
    _normalizar_ruta). El mount además se registra con html=False (más
    abajo) para que ninguna variante que resuelva a un directorio sirva
    index.html automáticamente sin pasar por esta gate."""
    ruta_cruda = request.url.path
    ruta = _normalizar_ruta(ruta_cruda)

    if request.method in {"GET", "HEAD"} and ruta in {"/vaiven", "/vaiven.html"}:
        return pagina_vaiven(request)
    if request.method in {"GET", "HEAD"} and ruta in {"/bitu", "/bitu.html"}:
        return pagina_bitu(request)
    if request.method in {"GET", "HEAD"} and ruta in {"/fendi", "/fendi.html"}:
        return pagina_fendi(request)

    if ruta == "/" and ruta_cruda != "/":
        # "//", "///", "/./", "/foo/../", etc.: StaticFiles las resolvería
        # igual que "/", que ya está gateada por la ruta explícita
        # @app.get("/") — canonicalizamos ahí en vez de dejar que el mount
        # decida.
        return RedirectResponse("/")

    if ruta.endswith(".html") and ruta not in _RUTAS_HTML_PUBLICAS and not _sesion_activa(request):
        return RedirectResponse("/")

    # Con una contraseña temporal pendiente de cambio, ninguna pantalla del
    # catálogo es accesible todavía — todo redirige a login.html, que es
    # quien muestra el form obligatorio de "elegí tu contraseña nueva".
    if (ruta.endswith(".html") and ruta != "/login.html"
            and _sesion_activa(request) and _debe_cambiar_password(request)):
        return RedirectResponse("/login.html")

    return await call_next(request)


# SessionMiddleware se registra DESPUÉS de los middlewares de arriba a propósito:
# FastAPI hace add_middleware(insert al frente de la pila), así que lo último
# que se registra queda más "afuera" y corre primero en cada request — acá
# necesitamos que request.session ya exista cuando gate_paginas_html se ejecuta.
_session_secret = os.environ.get("SESSION_SECRET")
if not _session_secret:
    # Sin fallback: esta clave firma la cookie de sesión de todos los
    # clientes y del panel de admin — un valor fijo en el código deja
    # cualquier sesión (incluida la de admin) forjable por cualquiera que
    # lea el repo. Mejor que el server no arranque sin una clave propia.
    raise RuntimeError("SESSION_SECRET no configurado — no se puede iniciar el servidor")
_session_https_only_raw = (os.environ.get("SESSION_HTTPS_ONLY") or "").strip().lower()
if _session_https_only_raw in {"1", "true", "yes", "on"}:
    _session_https_only = True
elif _session_https_only_raw in {"0", "false", "no", "off"}:
    _session_https_only = False
else:
    _public_app_url = (os.environ.get("PUBLIC_APP_URL") or "").strip().lower()
    _session_https_only = bool(
        os.environ.get("RAILWAY_ENVIRONMENT")
        or os.environ.get("RAILWAY_PROJECT_ID")
        or _public_app_url.startswith("https://")
    )
app.add_middleware(SessionMiddleware, secret_key=_session_secret, https_only=_session_https_only)


def _cargar_productos():
    if not PRODUCTOS_PATH.exists():
        return []
    return cotizacion_admin.aplicar(
        json.loads(PRODUCTOS_PATH.read_text(encoding="utf-8")),
        cotizacion_admin.leer(PRODUCTOS_PATH),
    )


def _cargar_proveedores():
    if not PROVEEDORES_PATH.exists():
        return {}
    return json.loads(PROVEEDORES_PATH.read_text(encoding="utf-8"))


def _cargar_costos():
    """Load the private wholesale cost index without exposing its failures."""
    try:
        if not COSTOS_PATH.exists():
            return {}
        costos = json.loads(COSTOS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        logger.exception("No se pudo cargar el índice privado de costos")
        return {}
    return costos if isinstance(costos, dict) else {}


def _cargar_snapshot_mayorista():
    """Load exactly one committed product/cost generation, or fail closed."""
    try:
        manifiesto_antes = CATALOGO_MANIFEST_PATH.read_bytes()
        manifiesto = json.loads(manifiesto_antes)
        if (
            not isinstance(manifiesto, dict)
            or manifiesto.get("version") != 1
            or not isinstance(manifiesto.get("generacion"), str)
            or not manifiesto["generacion"].strip()
        ):
            return [], {}

        productos_bytes = PRODUCTOS_PATH.read_bytes()
        costos_bytes = COSTOS_PATH.read_bytes()
        manifiesto_despues = CATALOGO_MANIFEST_PATH.read_bytes()
        if manifiesto_antes != manifiesto_despues:
            return [], {}

        productos_hash = manifiesto.get("productos_sha256")
        costos_hash = manifiesto.get("costos_sha256")
        if (
            not isinstance(productos_hash, str)
            or not isinstance(costos_hash, str)
            or not secrets.compare_digest(
                hashlib.sha256(productos_bytes).hexdigest(), productos_hash
            )
            or not secrets.compare_digest(
                hashlib.sha256(costos_bytes).hexdigest(), costos_hash
            )
        ):
            return [], {}

        productos = json.loads(productos_bytes)
        costos = json.loads(costos_bytes)
        if not isinstance(productos, list) or not isinstance(costos, dict):
            return [], {}
        return cotizacion_admin.aplicar(productos, cotizacion_admin.leer(PRODUCTOS_PATH)), costos
    except (OSError, json.JSONDecodeError, UnicodeError, TypeError, ValueError):
        logger.exception("No se pudo cargar un snapshot mayorista consistente")
        return [], {}


_FOTO_MAX_PIXELES = 40_000_000


def _foto_valida(contenido):
    """Las fotos de series van al PDF del recibo: se chequea que sean una
    imagen de verdad y de un tamaño razonable antes de descomprimirlas (un
    JPEG chico de 2 MB puede ocupar cientos de MB en memoria)."""
    from io import BytesIO
    from PIL import Image as PILImage
    try:
        with PILImage.open(BytesIO(contenido)) as imagen:
            return (imagen.format in {"JPEG", "PNG", "WEBP"}
                    and imagen.width * imagen.height <= _FOTO_MAX_PIXELES)
    except Exception:
        return False


def _cliente():
    import anthropic
    return anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])


class ChatIn(BaseModel):
    mensaje: str = Field(min_length=1, max_length=1000)
    historial: list[dict] = Field(default_factory=list, max_length=20)
    sesion: str = Field(default="anon", max_length=100)


@app.post("/chat")
def chat(entrada: ChatIn, request: Request):
    if not _sesion_activa(request):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    if _debe_cambiar_password(request):
        raise HTTPException(status_code=403, detail="Tenés que elegir una contraseña nueva antes de seguir")
    productos = _cargar_productos()
    if not productos:
        logger.warning("productos.json vacío o ausente")
        return {"respuesta": "Estoy actualizando los precios, escribime al WhatsApp "
                             f"{WHATSAPP} 🙌"}

    # Modo GRATIS (sin IA): buscador determinístico, costo cero.
    if not USAR_IA:
        texto, genero, datos = buscador.responder_sin_ia(entrada.mensaje, entrada.sesion, productos)
        return {"respuesta": texto, "genero": genero}

    # Tope de gasto por sesión: si ya lo superó, no llamamos a la IA (costo 0).
    # El tope va por cliente logueado: `sesion` la manda el navegador y
    # cambiándola en cada request se salteaba el límite.
    clave_gasto = request.session.get("cliente_id") or entrada.sesion
    if _gasto.get(clave_gasto, 0.0) >= LIMITE_USD:
        logger.info("Sesión %s alcanzó el tope de USD %.2f", clave_gasto, LIMITE_USD)
        return {"respuesta": "¡Gracias por tu interés! 😊 Para seguir con tu consulta y "
                             f"cerrar la compra, escribime directo por WhatsApp 👉 {WHATSAPP}"}
    try:
        historial = [{"role": m.get("role"), "content": str(m.get("content", ""))[:2000]}
                     for m in entrada.historial if m.get("role") in {"user", "assistant"}]
        texto, costo, datos = responder(entrada.mensaje, historial,
                                        productos, _cliente())
        _gasto[clave_gasto] = _gasto.get(clave_gasto, 0.0) + costo
        logger.info("Sesión %s: acumulado USD %.4f / %.2f",
                    clave_gasto, _gasto[clave_gasto], LIMITE_USD)
        genero = (datos or {}).get("genero", "")
    except Exception:
        logger.exception("Error al responder")
        texto = ("Tengo un problema técnico en este momento 😅. Escribime directo al "
                 f"WhatsApp {WHATSAPP} y te atiendo enseguida.")
        genero = ""
    return {"respuesta": texto, "genero": genero}


# --- Panel simple para ver el registro de clientes ---

class ClientesLoginIn(BaseModel):
    password: str


class CadeteLoginIn(BaseModel):
    password: str
    email: str = ""


class CadeteCuentaIn(BaseModel):
    nombre: str = Field(min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=200)


class ClienteMayoristaIn(BaseModel):
    habilitado: bool


class PuntoEncuentroIn(BaseModel):
    fecha: date
    direccion: str = Field(default="", max_length=500)


class DerivarEntregaIn(BaseModel):
    derivado: bool
    observaciones: str | None = None
    # Slug del cadete destino; sin valor, el único cadete activo (o Alejo).
    cadete: str | None = Field(default=None, max_length=60)


class SuscripcionPushIn(BaseModel):
    endpoint: str
    keys: dict


class MailingOfertaIn(BaseModel):
    productos: list[str]


class MailingHeroIn(BaseModel):
    url: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    alt: str = Field(min_length=1, max_length=300)
    width: int = Field(gt=0, le=10000)
    height: int = Field(gt=0, le=10000)


class MailingCampaniaIn(BaseModel):
    campaign_id: str
    brief: str = Field(default="", max_length=2000)
    asunto: str = Field(min_length=1, max_length=200)
    preheader: str = Field(default="", max_length=300)
    nota: str | None = Field(default=None, max_length=2000)
    productos: list[str] = Field(min_length=1, max_length=20)
    hero: MailingHeroIn
    parent_id: str | None = None


class MailingConfirmacionIn(BaseModel):
    confirmacion: str


class ClienteNuevoAdminIn(BaseModel):
    nombre: str = Field(min_length=1, max_length=80)
    apellido: str = Field(min_length=1, max_length=80)
    celular: str = Field(min_length=6, max_length=30)
    email: EmailStr
    provincia: str = Field(default="Córdoba", min_length=2, max_length=80)
    direccion: str | None = Field(default=None, max_length=500)
    piso: str | None = Field(default=None, max_length=20)
    depto: str | None = Field(default=None, max_length=20)


class ClientesSeleccionadosIn(BaseModel):
    cliente_ids: list[str] = Field(min_length=1, max_length=100)


class MailingMasivoIn(ClientesSeleccionadosIn):
    mensaje: str = Field(min_length=1, max_length=5000)


def _nuevo_recibo_id(client):
    return client.rpc("siguiente_numero_recibo").execute().data


def _descargar_fotos_series(client, pedido):
    fotos = []
    for ruta in pedido.get("fotos_series") or []:
        try:
            contenido = client.storage.from_("recibos-series").download(ruta)
        except Exception:
            continue
        if contenido:
            fotos.append(contenido)
    return fotos


class DescuentoItemIn(BaseModel):
    nombre: str
    cantidad: int = Field(ge=1)


class DescuentoCodigoIn(BaseModel):
    codigo: str
    items: list[DescuentoItemIn]


class CodigoPromoIn(BaseModel):
    codigo: str


_DESCUENTO_MAILING_USD = 5




def _cadete_activo(request: Request):
    """Sesión de una cuenta de cadete aprobada y activa (se revalida contra la base)."""
    return bool(request.session.get("cadete_ok") and request.session.get("cadete_id")) and \
        cadetes.sesion_de_cuenta_valida(request.session, get_client)


def _slug_cadete(request: Request):
    """Slug (valor de asignado_a) del cadete con sesión; la clave única vieja es Alejo."""
    return request.session.get("cadete_slug") or CADETE_SLUG


def _cadete_destino(client, solicitado):
    """Slug al que se deriva: el pedido, o el único cadete activo, o Alejo.
    Rechaza a quien no esté aprobado y activo."""
    activos = cadetes.activos(client)
    slugs_activos = {cadetes.slug_de(c) for c in activos}
    slug = solicitado or (cadetes.slug_de(activos[0]) if len(activos) == 1 else CADETE_SLUG)
    if (slugs_activos and slug not in slugs_activos) or (not slugs_activos and slug != CADETE_SLUG):
        raise HTTPException(status_code=400, detail="Ese cadete no está disponible")
    return slug


def _monto_viaje(tarea):
    """" - $ 6.000" al final del título, solo si la tarea es de un cadete."""
    if not tarea.get("asignado_a"):
        return ""
    return f" - $ {_formatear_entero_ar(saldo_cadete.monto_de(tarea))}"


def _leyenda_visto(fila):
    """"✓ Visto" en el panel de Vlad cuando Alejo ya marcó la entrega/nota."""
    if not fila.get("asignado_a") or not fila.get("visto_en"):
        return ""
    fecha, _, hora = _formatear_fecha_ar(fila["visto_en"])
    return f'<br><span class="leyenda-visto">✓ Visto por {html.escape(cadetes.nombre_de(fila["asignado_a"]))} · {html.escape(fecha)} {html.escape(hora)}</span>'


def _boton_visto(fila, tipo):
    entidad_id = html.escape(fila.get("id", ""))
    if fila.get("visto_en"):
        return f'<button class="btn-visto visto" type="button" disabled>✓ Visto</button>'
    return f'<button class="btn-visto" type="button" data-id="{entidad_id}" data-tipo="{tipo}">Visto</button>'


def _monto_viaje_pedido(pedido):
    if not pedido.get("asignado_a"):
        return ""
    monto = saldo_cadete.monto_de(pedido, saldo_cadete.monto_pedido_ars(_cargar_cotizacion_catalogo()))
    return f" - $ {_formatear_entero_ar(monto)}"


def _puede_operar_entrega(request: Request, fila: dict):
    if _clientes_admin_activo(request):
        return True
    return _cadete_activo(request) and fila.get("asignado_a") == _slug_cadete(request)


def _json_para_script(valor):
    # json.dumps no escapa "<", ">" ni "&", así que un dato de usuario (ej. un
    # nombre de cliente) que contenga "</script>" cerraría el bloque e
    # inyectaría HTML/JS arbitrario. Usar esto en vez de json.dumps() para
    # cualquier valor con datos de usuario embebido dentro de un <script>.
    return (
        json.dumps(valor, ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )


def _activo(fila):
    return not fila.get("borrado_en")


def _quien_opera(request: Request):
    if _clientes_admin_activo(request):
        return "Vlad"
    if _cadete_activo(request):
        return _slug_cadete(request)
    return None


def _purgar_y_listar_papelera(client, asignado_a=None):
    limite = datetime.now(timezone.utc) - timedelta(hours=48)

    def _procesar(tabla):
        filas = client.table(tabla).select("*").not_.is_("borrado_en", "null").execute().data
        vivas, vencidas = [], []
        for fila in filas:
            borrado_en = fila.get("borrado_en")
            if not borrado_en:
                continue
            momento = datetime.fromisoformat(borrado_en)
            (vencidas if momento < limite else vivas).append(fila)
        for fila in vencidas:
            client.table(tabla).delete().eq("id", fila["id"]).execute()
        if asignado_a is not None:
            vivas = [f for f in vivas if f.get("asignado_a") == asignado_a or f.get("borrado_por") == asignado_a]
        vivas.sort(key=lambda f: f.get("borrado_en", ""), reverse=True)
        return vivas

    return _procesar("pedidos"), _procesar("tareas_entrega")


def _formatear_entero_ar(valor):
    if valor is None:
        return "—"
    return f"{int(valor):,}".replace(",", ".")


def _aclaracion_piso_depto(pedido):
    """'Piso 3 · Depto B' para mostrar junto a la dirección; vacío si no hay."""
    partes = []
    if (pedido.get("piso_entrega") or "").strip():
        partes.append(f"Piso {pedido['piso_entrega'].strip()}")
    if (pedido.get("depto_entrega") or "").strip():
        partes.append(f"Depto {pedido['depto_entrega'].strip()}")
    return " · ".join(partes)


def _query_maps(direccion, lat, lng):
    # Con coordenadas exactas (geolocalización del cliente al pedir, o el
    # punto elegido en el autocomplete) el link va directo a la casa puntual
    # — clave en barrios privados, donde la dirección de texto sola no
    # alcanza. Sin coordenadas, cae al texto de siempre.
    if lat is not None and lng is not None:
        return f"{lat},{lng}"
    return direccion


_TABLA_PUNTO_ENCUENTRO = "punto_encuentro"


def _punto_encuentro(client, fecha):
    """Dirección donde se cruzan Vlad y Alejo ese día, o None."""
    try:
        filas = client.table(_TABLA_PUNTO_ENCUENTRO).select("*").eq("fecha", fecha).execute().data
    except Exception:
        logger.exception("No se pudo leer el punto de encuentro")
        return None
    return filas[0] if filas and (filas[0].get("direccion") or "").strip() else None


def _punto_encuentro_html(punto, fecha, titulo):
    """Sección compartida por los dos paneles: dirección + Vamos, y el form para cargarla."""
    direccion = (punto or {}).get("direccion") or ""
    if direccion:
        link = "https://www.google.com/maps/search/?" + urlencode({"api": 1, "query": direccion})
        quien = "Vlad" if punto.get("actualizado_por") in (None, "", "Vlad") else cadetes.nombre_de(punto["actualizado_por"])
        contenido = (
            f'<div class="punto-encuentro-fila"><div class="punto-encuentro-direccion">{html.escape(direccion)}'
            f'<small>Cargado por {quien}</small></div>'
            f'<button class="btn-direcciones" type="button" data-maps="{html.escape(link)}">Vamos</button></div>'
        )
        texto_toggle = "Editar dirección"
    else:
        contenido = '<p class="punto-encuentro-vacio">Todavía no hay punto de encuentro.</p>'
        texto_toggle = "+ Agregar dirección"
    return (
        f'<section class="punto-encuentro"><h2>{titulo}</h2>{contenido}'
        f'<button id="punto-encuentro-toggle" class="punto-encuentro-toggle" type="button">{texto_toggle}</button>'
        f'<form id="form-punto-encuentro" class="punto-encuentro-form" data-fecha="{html.escape(fecha)}" hidden>'
        f'<div class="tarea-direccion-wrap"><input id="punto-encuentro-input" maxlength="500" placeholder="Dirección del punto de encuentro" autocomplete="off" value="{html.escape(direccion)}">'
        '<ul id="punto-encuentro-sugerencias" class="tarea-direccion-sugerencias" role="listbox" aria-label="Sugerencias de dirección" hidden></ul></div>'
        '<div class="punto-encuentro-acciones">'
        + ('<button id="punto-encuentro-borrar" type="button">Quitar</button>' if direccion else "")
        + '<button type="submit">Guardar</button></div></form></section>'
    )


def _punto_encuentro_js(funcion_autocomplete):
    return """
(() => {
  const form = document.getElementById("form-punto-encuentro");
  if (!form) return;
  const input = document.getElementById("punto-encuentro-input");
  document.getElementById("punto-encuentro-toggle").addEventListener("click", () => {
    form.hidden = !form.hidden;
    if (!form.hidden) input.focus();
  });
  async function guardar(direccion) {
    const r = await fetch("/admin/punto-encuentro", {
      method: "PUT", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({fecha: form.dataset.fecha, direccion}),
    });
    if (!r.ok) { await TTRAdminAviso("No se pudo guardar el punto de encuentro."); return; }
    location.reload();
  }
  form.addEventListener("submit", (e) => { e.preventDefault(); guardar(input.value.trim()); });
  document.getElementById("punto-encuentro-borrar")?.addEventListener("click", async () => {
    if (await TTRAdminConfirmar("¿Quitar el punto de encuentro?")) guardar("");
  });
  %s(input, document.getElementById("punto-encuentro-sugerencias"));
})();
""" % funcion_autocomplete




def _link_whatsapp_cliente(celular, texto=None):
    digitos = re.sub(r"\D", "", celular or "")
    if not digitos:
        return None
    if not digitos.startswith("54"):
        digitos = "549" + digitos
    link = f"https://wa.me/{digitos}"
    if texto:
        link += f"?text={quote(texto)}"
    return link


# Mensaje precargado al tocar "Vamos" en una entrega con cliente real y
# celular cargado: WhatsApp no permite disparar el envío de ubicación en
# tiempo real de forma automática (es una acción manual del chat, por
# privacidad), así que el mensaje avisa y el cadete comparte la ubicación
# con un toque más, ya con el chat abierto.
MENSAJE_EN_CAMINO = "¡Hola! Estoy en camino 🚗 Te envío mi ubicación en tiempo real para que puedas ver por dónde voy"


def _precios_mail_producto(producto):
    usd = producto.get("usd")
    pesos = producto.get("pesos")
    transferencia = producto.get("transferencia")
    if usd in (None, "") or pesos in (None, "") or transferencia in (None, ""):
        return None

    usd = int(usd)
    pesos = int(pesos)
    transferencia = int(transferencia)
    usd_promo = max(usd - _DESCUENTO_MAILING_USD, 0)
    banco_usa_promo = math.ceil(usd_promo / 0.975)
    usdt_promo = math.ceil(usd_promo / 0.99)

    if usd > 0:
        pesos_promo = max(round(usd_promo * (pesos / usd)), 0)
        transferencia_promo = max(round(usd_promo * (transferencia / usd)), 0)
    else:
        pesos_promo = pesos
        transferencia_promo = transferencia

    return {
        "usd_promo": usd_promo,
        "banco_usa_promo": banco_usa_promo,
        "usdt_promo": usdt_promo,
        "pesos_promo": pesos_promo,
        "transferencia_promo": transferencia_promo,
    }


def _generar_codigo_descuento(client):
    alfabeto = string.ascii_uppercase + string.digits
    for _ in range(12):
        codigo = "TTRA-" + "".join(secrets.choice(alfabeto) for _ in range(8))
        existe = client.table("codigos_descuento").select("*").eq("code", codigo).execute().data
        if not existe:
            return codigo
    raise RuntimeError("No se pudo generar un código de descuento único")


def _descuento_codigo_row(client, cliente_id, codigo):
    codigo = (codigo or "").strip().upper()
    if not codigo:
        return None
    filas = client.table("codigos_descuento").select("*").eq("code", codigo).execute().data
    if not filas:
        return None
    fila = filas[0]
    # Sin cliente = código público: lo puede usar cualquiera, una sola vez.
    if fila.get("cliente_id") not in (None, cliente_id):
        return None
    # Usado o reservado para otro pedido en curso: no se puede aplicar.
    if not cupones.disponible(client, fila):
        return None
    return fila


def _resolver_descuento_codigo(productos_catalogo, descuento_row, items):
    # El merchandising no participa de ninguna promoción, ni con código con tope (premio de fidelidad).
    productos_catalogo = [p for p in productos_catalogo if not p.get("merch")]
    disponibles = {p.get("nombre", "").strip(): p for p in productos_catalogo if p.get("nombre")}
    # Con tope (premio de fidelidad) el código vale para cualquier producto y
    # descuenta como máximo el tope en total, no por unidad.
    tope_total_usd = descuento_row.get("tope_total_usd")
    elegibles = (
        set(disponibles) if tope_total_usd is not None
        else set(descuento_row.get("productos") or [])
    )
    items_norm = []
    vistos = set()
    for item in items:
        nombre = (item.nombre or "").strip()
        if not nombre:
            continue
        items_norm.append({"nombre": nombre, "cantidad": int(item.cantidad)})
        vistos.add(nombre)

    productos_aplicables = [nombre for nombre in elegibles if nombre in disponibles and nombre in vistos]
    if not productos_aplicables:
        return None

    descuento_total = {"usd": Decimal("0"), "pesos": Decimal("0"), "transferencia": Decimal("0")}
    cantidad_total = 0
    for item in items_norm:
        if item["nombre"] not in productos_aplicables:
            continue
        producto = disponibles[item["nombre"]]
        try:
            usd = pedidos.decimal_monetario(producto.get("usd"))
            pesos = pedidos.decimal_monetario(producto.get("pesos"))
            transferencia = pedidos.decimal_monetario(producto.get("transferencia"))
        except ValueError:
            continue
        if usd <= 0:
            continue
        qty = item["cantidad"]
        cantidad_total += qty
        try:
            descuento_usd_unit = min(
                pedidos.decimal_monetario(
                    descuento_row.get("descuento_usd") or _DESCUENTO_MAILING_USD
                ),
                usd,
            )
        except ValueError:
            continue
        descuento_total["usd"] += descuento_usd_unit * qty
        descuento_total["pesos"] += round(descuento_usd_unit * (pesos / usd)) * qty
        descuento_total["transferencia"] += round(descuento_usd_unit * (transferencia / usd)) * qty

    if cantidad_total == 0:
        return None

    if tope_total_usd is not None:
        tope = pedidos.decimal_monetario(tope_total_usd)
        if descuento_total["usd"] > tope:
            proporcion = tope / descuento_total["usd"]
            descuento_total = {
                "usd": tope,
                "pesos": round(descuento_total["pesos"] * proporcion),
                "transferencia": round(descuento_total["transferencia"] * proporcion),
            }

    return {
        "codigo": descuento_row["code"],
        "productos": sorted(productos_aplicables),
        "cantidad": cantidad_total,
        "descuento_usd_por_item": pedidos.numero_monetario_db(
            descuento_row.get("descuento_usd") or _DESCUENTO_MAILING_USD
        ),
        "tope_total_usd": (
            None if tope_total_usd is None else pedidos.numero_monetario_db(tope_total_usd)
        ),
        "descuento": {
            moneda: pedidos.numero_monetario_db(valor)
            for moneda, valor in descuento_total.items()
        },
    }


def _validar_descuento_codigo(cliente_id, entrada: DescuentoCodigoIn):
    fila = _descuento_codigo_row(get_client(), cliente_id, entrada.codigo)
    if not fila:
        return None
    resultado = _resolver_descuento_codigo(_cargar_productos(), fila, entrada.items)
    if resultado is not None:
        # Un código de canje dice qué equipo deja el cliente en parte de pago.
        resultado["canje_equipo"] = canjes.equipo_por_codigo(get_client(), fila["code"])
    return resultado


def _codigo_promo_row(client, codigo):
    codigo = (codigo or "").strip().upper()
    if not codigo:
        return None
    filas = client.table("codigos_promo").select("*").eq("code", codigo).execute().data
    if not filas:
        return None
    fila = filas[0]
    if not fila.get("activo"):
        return None
    if int(fila.get("usos_actuales") or 0) >= int(fila.get("usos_maximos") or 0):
        return None
    return fila


def _mensaje_error_codigos_descuento(exc: Exception):
    texto = str(exc).lower()
    if "codigos_descuento" in texto or "relation" in texto or "does not exist" in texto:
        return (
            "Falta crear la tabla codigos_descuento en Supabase antes de enviar este mailing."
        )
    return "No se pudo guardar el código de descuento del mailing."


class _SanitizadorHtmlMailing(HTMLParser):
    """Conserva solo el formato seguro que puede escribirse desde el admin."""

    _ETIQUETAS = {"p", "div", "br", "strong", "b", "em", "i", "ul", "ol", "li", "a"}
    _PELIGROSAS = {"script", "style", "iframe", "object", "embed"}
    _NORMALIZADAS = {"b": "strong", "i": "em", "div": "p"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.partes = []
        self.abiertas = []
        self._bloqueadas = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in self._PELIGROSAS:
            self._bloqueadas += 1
            return
        if self._bloqueadas or tag not in self._ETIQUETAS:
            return
        tag = self._NORMALIZADAS.get(tag, tag)
        if tag == "br":
            self.partes.append("<br>")
            return
        if tag == "a":
            href = dict(attrs).get("href", "").strip()
            esquema = urlparse(href).scheme.lower()
            if esquema not in {"http", "https", "mailto"}:
                self.partes.append("<a>")
            else:
                self.partes.append(f'<a href="{html.escape(href, quote=True)}">')
        else:
            self.partes.append(f"<{tag}>")
        self.abiertas.append(tag)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in self._PELIGROSAS:
            self._bloqueadas = max(0, self._bloqueadas - 1)
            return
        if self._bloqueadas or tag not in self._ETIQUETAS or tag == "br":
            return
        tag = self._NORMALIZADAS.get(tag, tag)
        if tag in self.abiertas:
            while self.abiertas:
                abierta = self.abiertas.pop()
                self.partes.append(f"</{abierta}>")
                if abierta == tag:
                    break

    def handle_data(self, data):
        if not self._bloqueadas:
            self.partes.append(html.escape(data))

    def resultado(self):
        while self.abiertas:
            self.partes.append(f"</{self.abiertas.pop()}>")
        return "".join(self.partes).strip()


def _sanitizar_html_mailing(mensaje: str):
    sanitizador = _SanitizadorHtmlMailing()
    sanitizador.feed(mensaje)
    sanitizador.close()
    return sanitizador.resultado()


def _primer_nombre_cliente(cliente):
    nombre = str(cliente.get("nombre") or "").strip().split()
    return nombre[0] if nombre else "cliente"


def _html_mailing_para_cliente(mensaje_html: str, cliente):
    primer_nombre = html.escape(_primer_nombre_cliente(cliente))
    contenido = mensaje_html.replace("{primer nombre}", primer_nombre)
    contenido = contenido.replace("<p>", f'<p style="margin:0 0 14px;font:400 16px/1.6 Geist,Helvetica,Arial,sans-serif;color:#a8a8a8">')
    return mail_simple.html_mensaje(
        "Novedades", "Novedades de The Tech Room Arg", saludo=f"Hola, {primer_nombre}.",
        cuerpo_html=f'<div style="font:400 16px/1.6 Geist,Helvetica,Arial,sans-serif;color:#a8a8a8">{contenido}</div>',
        cierre="Saludos, Vlad.", motivo="sos cliente de The Tech Room Arg",
        preheader="Novedades de The Tech Room Arg",
    )


_LOGIN_MAX_INTENTOS = 8
_LOGIN_VENTANA_SEG = 15 * 60
_intentos_login_fallidos = LoginAttemptStore(
    os.environ.get("LOGIN_RATE_LIMIT_DB", str(PRODUCTOS_PATH.parent / ".security" / "login-limits.sqlite3"))
)


def _ip_cliente(request: Request):
    # Trust the ASGI peer address, never a caller-provided forwarding header.
    return request.client.host if request.client else "desconocido"


def _login_bloqueado(request: Request, ruta: str):
    return not _intentos_login_fallidos.reserve(
        (_ip_cliente(request), ruta), _LOGIN_MAX_INTENTOS, _LOGIN_VENTANA_SEG
    )


def _limpiar_login_fallido(request: Request, ruta: str):
    _intentos_login_fallidos.pop((_ip_cliente(request), ruta), None)


@app.post("/admin/clientes/login")
def admin_clientes_login(entrada: ClientesLoginIn, request: Request):
    if _login_bloqueado(request, "clientes"):
        security_logger.warning("Login de clientes bloqueado por exceso de intentos desde %s", _ip_cliente(request))
        return JSONResponse({"error": "Demasiados intentos. Probá de nuevo en unos minutos."}, status_code=429)
    if not secrets.compare_digest(entrada.password, ADMIN_CLIENTES_PASSWORD):
        security_logger.warning("Login de clientes fallido desde %s", _ip_cliente(request))
        return JSONResponse({"error": "Contraseña incorrecta"}, status_code=401)
    _limpiar_login_fallido(request, "clientes")
    request.session["clientes_admin_ok"] = True
    request.session["clientes_admin_version"] = admin_session_version(ADMIN_CLIENTES_PASSWORD)
    request.session["clientes_admin_desde"] = time.time()
    return {"ok": True}


@app.post("/admin/clientes/logout")
def admin_clientes_logout(request: Request):
    for clave in ("clientes_admin_ok", "clientes_admin_version", "clientes_admin_desde"):
        request.session.pop(clave, None)
    return {"ok": True}


@app.post("/admin/cadete/login")
def admin_cadete_login(entrada: CadeteLoginIn, request: Request):
    if _login_bloqueado(request, "cadete"):
        security_logger.warning("Login de cadete bloqueado por exceso de intentos desde %s", _ip_cliente(request))
        return JSONResponse({"error": "Demasiados intentos. Probá de nuevo en unos minutos."}, status_code=429)
    if entrada.email:
        cuenta = cadetes.autenticar(get_client(), entrada.email, entrada.password)
        if not cuenta:
            security_logger.warning("Login de cadete fallido desde %s", _ip_cliente(request))
            return JSONResponse({"error": "Email o contraseña incorrectos"}, status_code=401)
        if not cuenta.get("aprobado"):
            return JSONResponse({"error": "Tu cuenta todavía está pendiente de aprobación."}, status_code=403)
        _limpiar_login_fallido(request, "cadete")
        cadetes.cerrar_sesion(request.session)
        cadetes.iniciar_sesion(request.session, cuenta)
        security_logger.info("Login de cadete con cuenta %s", cuenta["id"])
        return {"ok": True}
    # Sin email no hay cuenta: la contraseña única de antes ya no existe.
    security_logger.warning("Login de cadete sin email desde %s", _ip_cliente(request))
    return JSONResponse({"error": "Email o contraseña incorrectos"}, status_code=401)


@app.post("/admin/cadete/cuenta")
def admin_cadete_crear_cuenta(entrada: CadeteCuentaIn, request: Request):
    """Cualquiera puede pedir su cuenta de cadete; queda pendiente hasta que
    Vlad la aprueba en /admin/cadetes. Con tope por hora contra spam."""
    if not _intentos_login_fallidos.reserve(("alta-cadete",), 10, 3600):
        security_logger.warning("Demasiados pedidos de alta de cadete")
        return JSONResponse({"error": "Demasiados intentos. Probá de nuevo más tarde."}, status_code=429)
    client = get_client()
    if cadetes.email_registrado(client, entrada.email):
        return JSONResponse({"error": "Ese email ya tiene una cuenta."}, status_code=409)
    cuenta = cadetes.crear_cuenta(client, entrada.email, entrada.password, entrada.nombre)
    security_logger.info("Alta de cadete pendiente: %s", cuenta["id"])
    push_cadete.enviar_push_admin(client, "🚴 Nuevo cadete por aprobar", cuenta["nombre"], "/admin/cadetes")
    return {"ok": True, "pendiente": True}


@app.post("/admin/cadete/logout")
def admin_cadete_logout(request: Request):
    cadetes.cerrar_sesion(request.session)
    return {"ok": True}


@app.get("/admin/cadete/push/vapid-public-key")
def admin_cadete_push_vapid_public_key(request: Request):
    if not _cadete_activo(request):
        raise HTTPException(status_code=401, detail="Sesión de cadete requerida")
    if not push_cadete.PUSH_CONFIGURADO:
        raise HTTPException(status_code=503, detail="Notificaciones no configuradas")
    return {"publicKey": push_cadete.VAPID_PUBLIC_KEY}


@app.post("/admin/cadete/push/suscribir")
def admin_cadete_push_suscribir(entrada: SuscripcionPushIn, request: Request):
    if not _cadete_activo(request):
        raise HTTPException(status_code=401, detail="Sesión de cadete requerida")
    try:
        push_cadete.guardar_suscripcion(get_client(), entrada.model_dump(), cadete=_slug_cadete(request))
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return {"ok": True}


@app.get("/admin/clientes/push/vapid-public-key")
def admin_clientes_push_vapid_public_key(request: Request):
    if not _clientes_admin_activo(request):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    if not push_cadete.PUSH_CONFIGURADO:
        raise HTTPException(status_code=503, detail="Notificaciones no configuradas")
    return {"publicKey": push_cadete.VAPID_PUBLIC_KEY}


@app.post("/admin/clientes/push/suscribir")
def admin_clientes_push_suscribir(entrada: SuscripcionPushIn, request: Request):
    if not _clientes_admin_activo(request):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    try:
        push_cadete.guardar_suscripcion(get_client(), entrada.model_dump(), push_cadete.TABLA_ADMIN)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception:
        logger.exception("No se pudo guardar la suscripción push del admin")
        return JSONResponse({"error": "No se pudo activar las notificaciones."}, status_code=503)
    return {"ok": True}


def _clientes_seleccionados(client, cliente_ids: list[str]):
    ids = list(dict.fromkeys(cliente_id for cliente_id in cliente_ids if cliente_id))
    clientes_por_id = {
        cliente.get("id"): cliente
        for cliente in client.table("clientes").select("*").execute().data
    }
    if any(cliente_id not in clientes_por_id for cliente_id in ids):
        raise ValueError("Uno o más clientes ya no existen")
    return [clientes_por_id[cliente_id] for cliente_id in ids]


@app.post("/admin/clientes/acciones/enviar-mail")
def admin_clientes_enviar_mail_masivo(entrada: MailingMasivoIn, request: Request):
    if not _clientes_admin_activo(request):
        raise HTTPException(status_code=401, detail="Sesión de admin requerida")
    try:
        clientes = _clientes_seleccionados(get_client(), entrada.cliente_ids)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e

    mensaje_html = _sanitizar_html_mailing(entrada.mensaje)
    if not re.sub(r"<[^>]+>", "", mensaje_html).strip():
        raise HTTPException(status_code=422, detail="El mensaje no puede estar vacío")
    enviados = 0
    fallidos = 0
    for cliente in clientes:
        try:
            enviar_email(
                cliente["email"],
                "Novedades de The Tech Room Arg",
                _html_mailing_para_cliente(mensaje_html, cliente),
            )
            enviados += 1
        except EnvioEmailError:
            logger.exception("No se pudo enviar mail masivo a %s", cliente.get("id"))
            fallidos += 1
    return {"ok": True, "enviados": enviados, "fallidos": fallidos}


@app.post("/admin/clientes/nuevo")
def admin_clientes_crear(entrada: ClienteNuevoAdminIn, request: Request):
    """Alta manual: misma cuenta que arma la skill /pedido, con mail de credenciales."""
    if not _clientes_admin_activo(request):
        raise HTTPException(status_code=401, detail="Sesión de admin requerida")
    client = get_client()
    try:
        nuevo = cuentas.crear_cliente_por_admin(
            client, entrada.nombre, entrada.apellido, entrada.celular, entrada.email,
            provincia=entrada.provincia, direccion=entrada.direccion,
        )
    except (cuentas.CelularDuplicadoError, cuentas.EmailDuplicadoError) as e:
        return JSONResponse({"error": str(e)}, status_code=409)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except Exception:
        logger.exception("No se pudo crear el cliente desde el admin")
        return JSONResponse({"error": "Supabase no está disponible en este momento"}, status_code=503)
    if nuevo["direccion"]:
        try:
            domicilios.crear(client, nuevo["id"], "Principal", nuevo["direccion"], predeterminado=True,
                             piso=entrada.piso, depto=entrada.depto)
        except Exception:
            logger.exception("No se pudo guardar el domicilio inicial del cliente %s", nuevo["id"])
    mail_enviado = True
    try:
        enviar_email(
            nuevo["email"], mail_cuenta.ASUNTO,
            mail_cuenta.html_cuenta_creada(nuevo["nombre"], nuevo["email"], nuevo["password"],
                                           _public_app_base_url(request)),
        )
    except EnvioEmailError:
        logger.exception("Cliente %s creado pero no se pudo mandar el mail de credenciales", nuevo["id"])
        mail_enviado = False
    respuesta = {"ok": True, "id": nuevo["id"], "nombre": f'{nuevo["nombre"]} {nuevo["apellido"]}',
                 "email": nuevo["email"], "mail_enviado": mail_enviado}
    if not mail_enviado:
        # Sin mail, la única forma de que el cliente reciba la contraseña es que
        # el admin se la pase a mano.
        respuesta["password_temporal"] = nuevo["password"]
    return respuesta


@app.post("/admin/clientes/acciones/eliminar")
def admin_clientes_eliminar_masivo(entrada: ClientesSeleccionadosIn, request: Request):
    if not _clientes_admin_activo(request):
        raise HTTPException(status_code=401, detail="Sesión de admin requerida")
    client = get_client()
    try:
        clientes = _clientes_seleccionados(client, entrada.cliente_ids)
        for cliente in clientes:
            cuentas.eliminar_cliente(client, cliente["id"])
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except Exception:
        logger.exception("No se pudo completar la eliminación masiva de clientes")
        return JSONResponse({"error": "No se pudieron eliminar todas las cuentas"}, status_code=503)
    return {"ok": True, "eliminados": len(clientes)}


@app.post("/admin/clientes/{cliente_id}/resetear-password")
def admin_clientes_resetear_password(cliente_id: str, request: Request):
    if not _clientes_admin_activo(request):
        raise HTTPException(status_code=401, detail="Sesión de admin requerida")
    try:
        client = get_client()
        resultado = cuentas.resetear_password_cliente(client, cliente_id)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except Exception:
        return JSONResponse({"error": "Supabase no está disponible en este momento"}, status_code=503)
    try:
        enviar_email(
            resultado["email"],
            "Tu nueva contraseña — The Tech Room Arg",
            mail_simple.html_mensaje(
                "Cuenta", "Tu nueva contraseña",
                cuerpo_html=mail_simple.parrafo("Se generó una nueva contraseña para tu cuenta:")
                + f'<p style="margin:0 0 14px;font:700 24px/1.2 \'Geist Mono\',Menlo,Consolas,monospace;'
                  f'letter-spacing:1px;color:#ffffff;word-break:break-all">{html.escape(resultado["password"])}</p>'
                + mail_simple.parrafo("Usala para ingresar y, si querés, cambiala después desde tu cuenta."),
                boton=("https://thetechroomarg.com/login.html", "Entrar a mi cuenta"),
                motivo="se generó una nueva contraseña para tu cuenta",
            ),
        )
    except EnvioEmailError:
        return JSONResponse(
            {"error": "La contraseña se reseteó pero no se pudo enviar el mail"}, status_code=502
        )
    return {"ok": True}


@app.post("/admin/clientes/{cliente_id}/eliminar")
def admin_clientes_eliminar(cliente_id: str, request: Request):
    if not _clientes_admin_activo(request):
        raise HTTPException(status_code=401, detail="Sesión de admin requerida")
    try:
        cuentas.eliminar_cliente(get_client(), cliente_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except Exception:
        logger.exception("No se pudo eliminar el cliente %s", cliente_id)
        return JSONResponse({"error": "No se pudo eliminar la cuenta en este momento"}, status_code=503)
    return {"ok": True}


@app.post("/admin/clientes/{cliente_id}/mayorista")
def admin_clientes_actualizar_mayorista(
    cliente_id: str, entrada: ClienteMayoristaIn, request: Request,
):
    if not _clientes_admin_activo(request):
        raise HTTPException(status_code=401, detail="Sesión de admin requerida")
    client = get_client()
    filas_cliente = client.table("clientes").select("*").eq("id", cliente_id).execute().data
    if not filas_cliente:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    if entrada.habilitado and not filas_cliente[0].get("auth_id"):
        raise HTTPException(status_code=400, detail="El contacto no tiene una cuenta habilitable")
    tipo_cliente = "mayorista" if entrada.habilitado else "minorista"
    actualizacion = {"tipo_cliente": tipo_cliente}
    if not entrada.habilitado:
        actualizacion["condiciones_mayorista_aceptadas_en"] = None
    client.table("clientes").update(actualizacion).eq("id", cliente_id).execute()
    if (filas_cliente[0].get("tipo_cliente") or "minorista") != tipo_cliente:
        # Cambio de tipo: sellos, premios y saldos de referidos arrancan de cero.
        referidos.reiniciar_beneficios(client, cliente_id)
    return {"ok": True, "tipo_cliente": tipo_cliente}


def _saldo_favor_del_pedido(client, pedido):
    """Saldo a favor (USD, Decimal) que se descuenta en este pedido.

    Una vez registrado el cobro queda fijo en `recibo_pago`; antes se calcula
    con lo que tenga el cliente, hasta cubrir el total. Si la tabla de saldos
    falla, la entrega sigue sin saldo en vez de frenarse.
    """
    guardado = pedido.get("recibo_pago")
    if isinstance(guardado, dict):
        try:
            return Decimal(str(guardado.get("saldo_favor_usd") or 0))
        except InvalidOperation:
            return Decimal(0)
    if pedido.get("recibo_enviado_en") or not pedido.get("cliente_id"):
        return Decimal(0)
    try:
        return saldo_favor.aplicable(client, pedido["cliente_id"], pedido["total_usd"])
    except Exception:
        logger.exception("No se pudo leer el saldo a favor del cliente %s", pedido.get("cliente_id"))
        return Decimal(0)


def _numero_json(valor):
    valor = Decimal(str(valor))
    return int(valor) if valor == valor.to_integral_value() else float(valor)


def _beneficios_para_recibo(client, cliente, request, primer_envio, monto_usd):
    """Sellos (contando esta compra) y link de referido para el mail del recibo.

    El mail sale antes de registrar la compra, así que en el primer envío se
    le suma acá. Los mayoristas no juntan sellos ni invitan.
    """
    if cliente.get("tipo_cliente") == "mayorista":
        return None
    sellos, resto = fidelidad.calcular(cliente, monto_usd if primer_envio else 0)
    if cliente.get("fidelidad_ultimo_codigo"):
        sellos = fidelidad.SELLOS_PARA_PREMIO
    link = None
    try:
        codigo = referidos.obtener_o_crear_codigo(client, cliente["id"])
        if codigo:
            link = f"{_public_app_base_url(request)}/login.html?{urlencode({'registro': '1', 'ref': codigo})}"
    except Exception:
        # Sin link el recibo igual sale: no vale la pena frenar la entrega.
        logger.exception("No se pudo armar el link de referido del recibo")
    return {
        "sellos": sellos, "sellos_para_premio": fidelidad.SELLOS_PARA_PREMIO,
        "resto_usd": resto, "usd_por_sello": fidelidad.USD_POR_SELLO,
        "tramos": fidelidad.tramos_del_resto(resto),
        "premio_fidelidad_usd": fidelidad.DESCUENTO_FIDELIDAD_USD,
        "link_referido": link, "premio_referido_usd": referidos.PREMIO_REFERIDO_USD,
    }


@app.get("/admin/pedidos/{pedido_id}/pagos")
def admin_pedido_opciones_pago(pedido_id: str, request: Request):
    if not _clientes_admin_activo(request):
        raise HTTPException(status_code=401, detail="Sesión de admin requerida")
    client = get_client()
    filas = client.table("pedidos").select("*").eq("id", pedido_id).execute().data
    if not filas or not _activo(filas[0]):
        raise HTTPException(status_code=404, detail="Pedido no encontrado")
    pedido = filas[0]
    if pedido.get("total_usd") is None or not pedido.get("detalle"):
        raise HTTPException(status_code=400, detail="El pedido no tiene detalle suficiente")
    if pedido.get("recibo_enviado_en"):
        raise HTTPException(status_code=409, detail="El recibo ya fue enviado. Actualizá la página.")
    clientes = client.table("clientes").select("*").eq("id", pedido.get("cliente_id")).execute().data
    cliente = clientes[0] if clientes else {}
    guardado = pedido.get("recibo_pago")
    aplicado = _saldo_favor_del_pedido(client, pedido)
    a_cobrar = Decimal(str(pedido["total_usd"])) - aplicado
    if guardado and pagos_entrega.numero(guardado["total_usd"]) != pagos_entrega.numero(a_cobrar):
        raise HTTPException(status_code=409, detail="El pedido cambió después de registrar el cobro. Revisá el pedido antes de enviar.")
    cotizacion = float(guardado["cotizacion"]) if guardado else _cargar_cotizacion_catalogo()
    return JSONResponse({"total_usd": _numero_json(a_cobrar), "cotizacion": cotizacion,
            "total_pedido_usd": pedido["total_usd"], "saldo_favor_usd": _numero_json(aplicado),
            "detalle": [{k: item.get(k) for k in ("nombre", "color", "cantidad", "usd_unitario")} for item in pedido["detalle"]],
            "version_precio": precios_recibo.version(pedido),
            "precio_editable": precios_recibo.editable(pedido),
            "cliente": " ".join(filter(None, [cliente.get("nombre"), cliente.get("apellido")])),
            "opciones": pagos_entrega.opciones(a_cobrar, cotizacion),
            "pago_guardado": pedido.get("recibo_pago")}, headers={"Cache-Control": "no-store"})


@app.post("/admin/pedidos/{pedido_id}/precios")
async def admin_pedido_editar_precios(pedido_id: str, request: Request):
    if not _clientes_admin_activo(request):
        raise HTTPException(status_code=401, detail="Sesión de admin requerida")
    client = get_client()
    filas = client.table("pedidos").select("*").eq("id", pedido_id).execute().data
    if not filas or not _activo(filas[0]):
        raise HTTPException(status_code=404, detail="Pedido no encontrado")
    pedido = filas[0]
    if not precios_recibo.editable(pedido):
        raise HTTPException(status_code=409, detail="El recibo ya está emitido o el cobro registrado. No se puede cambiar el precio.")
    try:
        entrada = await request.json()
        if not isinstance(entrada, dict):
            raise ValueError("Revisá los precios.")
        if entrada.get("version") != precios_recibo.version(pedido):
            raise HTTPException(status_code=409, detail="El pedido cambió. Cerrá y volvé a abrir el recibo antes de editar.")
        cambios = precios_recibo.actualizar(pedido, entrada.get("precios"))
    except (ValueError, TypeError, KeyError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    resultado = precios_recibo.filtrar_snapshot(client.table("pedidos").update(cambios), pedido).execute()
    if not resultado.data:
        raise HTTPException(status_code=409, detail="El pedido cambió o se está emitiendo. Cerrá y volvé a abrir el recibo.")
    return admin_pedido_opciones_pago(pedido_id, request)


@app.post("/admin/pedidos/{pedido_id}/recibo")
async def admin_pedido_enviar_recibo(pedido_id: str, request: Request):
    if not (_clientes_admin_activo(request) or _cadete_activo(request)):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    client = get_client()
    filas_pedido = client.table("pedidos").select("*").eq("id", pedido_id).execute().data
    if not filas_pedido or not _activo(filas_pedido[0]):
        raise HTTPException(status_code=404, detail="Pedido no encontrado")
    pedido = filas_pedido[0]
    if not _puede_operar_entrega(request, pedido):
        raise HTTPException(status_code=403, detail="Esta entrega no está asignada a tu usuario")
    if not pedido.get("detalle") or pedido.get("total_usd") is None:
        return JSONResponse(
            {"error": "Este pedido histórico no tiene el detalle necesario para emitir un recibo"},
            status_code=400,
        )
    filas_cliente = client.table("clientes").select("*").eq("id", pedido.get("cliente_id")).execute().data
    if not filas_cliente or not (filas_cliente[0].get("email") or "").strip():
        return JSONResponse({"error": "El cliente no tiene un email disponible"}, status_code=400)
    cliente = filas_cliente[0]
    formulario = await request.form() if request.headers.get("content-type", "").startswith("multipart/") else {}
    pago_recibo = pedido.get("recibo_pago")
    # El saldo a favor del cliente se descuenta del total; recién se gasta
    # (consumir) cuando el recibo sale, más abajo.
    saldo_aplicado = _saldo_favor_del_pedido(client, pedido)
    a_cobrar = Decimal(str(pedido["total_usd"])) - saldo_aplicado
    if "pagos" in formulario and not pedido.get("recibo_enviado_en"):
        try:
            entrada_pago = json.loads(formulario["pagos"])
            cotizacion = pago_recibo["cotizacion"] if pago_recibo else _cargar_cotizacion_catalogo()
            if not isinstance(entrada_pago, dict):
                raise ValueError("Seleccioná una forma de pago.")
            total_esperado = pago_recibo["total_usd"] if pago_recibo else entrada_pago.get("total_usd", a_cobrar)
            if pagos_entrega.numero(total_esperado) != pagos_entrega.numero(a_cobrar):
                return JSONResponse({"error": "Cambió el total del pedido. Cerrá la ventana y revisá los importes antes de enviar."}, status_code=409)
            if pagos_entrega.numero(entrada_pago.get("cotizacion")) != pagos_entrega.numero(cotizacion):
                return JSONResponse({"error": "Cambió la cotización. Cerrá la ventana y volvé a abrirla para revisar los importes."}, status_code=409)
            pago_recibo = pagos_entrega.validar(a_cobrar, cotizacion, entrada_pago)
            if saldo_aplicado > 0:
                pago_recibo = {**pago_recibo, "saldo_favor_usd": pagos_entrega.texto(saldo_aplicado),
                               "total_pedido_usd": pagos_entrega.texto(pagos_entrega.numero(pedido["total_usd"]))}
        except (ValueError, TypeError):
            return JSONResponse({"error": "Revisá las formas de pago y sus importes: deben cubrir exactamente el total."}, status_code=400)
    recibo_id = pedido.get("recibo_id") or _nuevo_recibo_id(client)
    ahora_recibo = datetime.now(timezone.utc).isoformat()
    emitido_en = pedido.get("recibo_emitido_en") or pedido.get("recibo_enviado_en") or ahora_recibo
    # Solo cuenta como de Alejo si no hay sesión de admin: Vlad puede tener
    # las dos abiertas en el mismo navegador.
    enviado_por_cadete = _quien_opera(request) not in (None, "Vlad")
    primer_envio_recibo = not pedido.get("recibo_enviado_en")
    saldo_usado = Decimal(str((pago_recibo or {}).get("saldo_favor_usd") or 0))
    saldo_restante = Decimal(0)
    if pedido.get("cliente_id"):
        try:
            saldo_restante = saldo_favor.saldo(client, pedido["cliente_id"]) - (saldo_usado if primer_envio_recibo else 0)
        except Exception:
            logger.exception("No se pudo leer el saldo a favor del cliente %s", pedido.get("cliente_id"))
    pedido_para_mail = {
        **pedido, "recibo_id": recibo_id, "recibo_emitido_en": emitido_en,
        "entregado_por_cadete": enviado_por_cadete, "recibo_pago": pago_recibo,
        "saldo_favor_restante_usd": str(max(saldo_restante, Decimal(0))),
    }
    try:
        # Guardar antes del correo: si el proveedor falla, el cobro sigue disponible.
        if not pedido.get("recibo_emitido_en") and not pedido.get("recibo_pago") and not pedido.get("recibo_enviado_en"):
            reserva = precios_recibo.filtrar_snapshot(
                client.table("pedidos").update({"recibo_pago": pago_recibo, "recibo_id": recibo_id,
                                               "recibo_emitido_en": emitido_en}), pedido).execute()
            if not reserva.data:
                return JSONResponse({"error": "El pedido cambió o se está emitiendo. Cerrá y revisá los importes."}, status_code=409)
        elif pago_recibo and not pedido.get("recibo_enviado_en"):
            client.table("pedidos").update({"recibo_pago": pago_recibo, "recibo_id": recibo_id,
                                           "recibo_emitido_en": emitido_en}).eq("id", pedido_id).execute()
        adjuntos_fotos = []
        fotos_pdf = []
        fotos_guardadas = list(pedido.get("fotos_series") or [])
        for foto in formulario.getlist("fotos")[:10] if formulario else []:
            if not getattr(foto, "filename", None):
                continue
            contenido = await foto.read()
            if not contenido or len(contenido) > 2_500_000:
                return JSONResponse({"error": "Cada foto comprimida debe pesar menos de 2,5 MB"}, status_code=400)
            if not _foto_valida(contenido):
                return JSONResponse({"error": "La foto tiene que ser JPG, PNG o WebP"}, status_code=400)
            nombre = f"serie-{uuid.uuid4().hex}.jpg"
            ruta = f"pedidos/{pedido_id}/{nombre}"
            client.storage.from_("recibos-series").upload(ruta, contenido, {"content-type": "image/jpeg"})
            fotos_guardadas.append(ruta)
            fotos_pdf.append(contenido)
            adjuntos_fotos.append({"filename": nombre, "content": contenido})
        pdf_adjunto = recibos.pdf_recibo(cliente, pedido_para_mail, fotos=fotos_pdf)
        beneficios = _beneficios_para_recibo(client, cliente, request, primer_envio=not pedido.get("recibo_enviado_en"),
                                              monto_usd=pedido.get("total_usd"))
        enviar_email(
            cliente["email"],
            f"Recibo {recibo_id} — The Tech Room Arg",
            recibos.html_recibo(cliente, pedido_para_mail, beneficios=beneficios),
            [{"filename": f"recibo-{recibo_id}.pdf", "content": pdf_adjunto}, *adjuntos_fotos,
             *recibos.adjuntos_sellos(beneficios)],
        )
    except EnvioEmailError as e:
        return JSONResponse({"error": str(e)}, status_code=502)
    actualizacion_pedido = {
        "recibo_id": recibo_id,
        "recibo_emitido_en": emitido_en,
        "recibo_enviado_en": ahora_recibo,
        "fotos_series": fotos_guardadas,
    }
    if enviado_por_cadete:
        observacion_previa = (pedido.get("observaciones_cadete") or "").strip()
        if "Entregado por Alejo" not in observacion_previa:
            actualizacion_pedido["observaciones_cadete"] = (
                f"{observacion_previa} · Entregado por Alejo" if observacion_previa else "Entregado por Alejo"
            )
    # Solo el primer envío cuenta como entrega: reenviar el recibo no suma otra vez.
    primer_envio = not pedido.get("recibo_enviado_en")
    client.table("pedidos").update(actualizacion_pedido).eq("id", pedido_id).execute()
    ganancia_servicio.intentar(ganancia_servicio.conciliar_venta, client, pedido_id)
    if primer_envio:
        try:
            # La remera de regalo sale del stock recién con el recibo enviado.
            remeras.descontar(remeras.talles_del_detalle(pedido.get("detalle")) + remeras.talles_vendidos(pedido.get("detalle")))
        except Exception:
            logger.exception("No se pudo descontar la remera del pedido %s", pedido_id)
        try:
            # Los usados son stock propio y de una sola unidad: salen del catálogo con el recibo.
            stock_usados.marcar_vendidos(pedido.get("detalle"), PRODUCTOS_PATH)
            stock_usados.dar_de_baja(pedido.get("detalle"), PRODUCTOS_PATH)
        except Exception:
            logger.exception("No se pudo dar de baja el usado del pedido %s", pedido_id)
        try:
            # Igual que los descuentos: el saldo a favor se gasta con el recibo enviado.
            saldo_favor.consumir(client, pedido.get("cliente_id"), pedido_id, saldo_usado)
        except Exception:
            logger.exception("No se pudo descontar el saldo a favor del pedido %s", pedido_id)
        # Regla de oro: el descuento usado en esta venta se le resta al
        # cliente recién ahora, con el recibo enviado.
        try:
            for codigo_usado in cupones.consumir_reservados(client, pedido_id):
                # Descuenta de cada bolsa lo que se usó; el resto queda guardado.
                referidos.aplicar_consumo(client, codigo_usado)
        except Exception:
            logger.exception("No se pudo consumir el descuento reservado del pedido %s", pedido_id)
    if pedido.get("cliente_id") and primer_envio:
        try:
            fidelidad.registrar_entrega_completada(client, pedido["cliente_id"], pedido.get("total_usd"))
        except Exception:
            # El recibo ya salió: perder un sello es preferible a mostrar un error.
            logger.exception("No se pudo registrar el sello de fidelidad del pedido %s", pedido_id)
        try:
            referidos.acreditar_por_compra(client, pedido["cliente_id"], pedido_id)
        except Exception:
            logger.exception("No se pudo acreditar el premio de referido del pedido %s", pedido_id)
    if primer_envio and pedido.get("asignado_a"):
        nombre = f"{cliente.get('nombre') or ''} {cliente.get('apellido') or ''}".strip() or "cliente"
        saldo_cadete.registrar(client, "pedido", pedido, f"Entrega a {nombre}",
                               saldo_cadete.monto_pedido_ars(_cargar_cotizacion_catalogo()),
                               cadete=pedido["asignado_a"])
    return {"ok": True, "recibo_id": recibo_id, "reenviado": bool(pedido.get("recibo_enviado_en"))}


@app.get("/admin/pedidos/{pedido_id}/recibo.pdf")
def admin_pedido_pdf_recibo(pedido_id: str, request: Request):
    if not _clientes_admin_activo(request):
        raise HTTPException(status_code=401, detail="Sesión de admin requerida")
    client = get_client()
    filas = client.table("pedidos").select("*").eq("id", pedido_id).execute().data
    if not filas or not _activo(filas[0]):
        raise HTTPException(status_code=404, detail="Pedido no encontrado")
    pedido = filas[0]
    if not pedido.get("recibo_enviado_en"):
        return JSONResponse({"error": "Este pedido todavía no tiene un recibo emitido"}, status_code=400)
    if not pedido.get("detalle") or pedido.get("total_usd") is None:
        return JSONResponse({"error": "Este pedido no tiene el detalle necesario para el recibo"}, status_code=400)
    emitido_en = pedido.get("recibo_emitido_en") or pedido["recibo_enviado_en"]
    if not pedido.get("recibo_emitido_en"):
        client.table("pedidos").update({"recibo_emitido_en": emitido_en}).eq("id", pedido_id).execute()
    clientes = client.table("clientes").select("*").eq("id", pedido.get("cliente_id")).execute().data
    if not clientes:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    contenido = recibos.pdf_recibo(
        clientes[0],
        {**pedido, "recibo_emitido_en": emitido_en},
        fotos=_descargar_fotos_series(client, pedido),
    )
    nombre = f"recibo-{pedido.get('recibo_id') or pedido_id}.pdf"
    return Response(contenido, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{nombre}"'})


@app.post("/admin/clientes/{cliente_id}/mailing-oferta")
def admin_clientes_mailing_oferta(cliente_id: str, entrada: MailingOfertaIn, request: Request):
    if not _clientes_admin_activo(request):
        raise HTTPException(status_code=401, detail="Sesión de admin requerida")

    client = get_client()
    filas = client.table("clientes").select("*").eq("id", cliente_id).execute().data
    if not filas:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    cliente = filas[0]
    email_cliente = (cliente.get("email") or "").strip()
    if not email_cliente:
        return JSONResponse({"error": "Este cliente no tiene email cargado"}, status_code=400)

    productos_catalogo = _cargar_productos()
    disponibles = {p.get("nombre", "").strip(): p for p in productos_catalogo if p.get("nombre")}
    pedidos = []
    vistos = set()
    for nombre in entrada.productos:
        nombre = (nombre or "").strip()
        if not nombre or nombre in vistos:
            continue
        vistos.add(nombre)
        pedidos.append(nombre)

    if not pedidos:
        return JSONResponse({"error": "Seleccioná al menos un producto"}, status_code=400)

    productos_disponibles = [nombre for nombre in pedidos if nombre in disponibles]
    productos_no_disponibles = [nombre for nombre in pedidos if nombre not in disponibles]

    if not productos_disponibles:
        return JSONResponse(
            {"error": "Ninguno de los productos seleccionados sigue disponible en el catálogo"},
            status_code=400,
        )

    nombre_cliente = f"{cliente.get('nombre', '')} {cliente.get('apellido', '')}".strip() or "cliente"
    productos_oferta = []
    productos_oferta_detalle = []
    for nombre in productos_disponibles:
        precios = _precios_mail_producto(disponibles[nombre])
        if not precios:
            continue
        productos_oferta.append(nombre)
        productos_oferta_detalle.append((nombre, precios))

    if not productos_oferta_detalle:
        return JSONResponse(
            {"error": "Los productos seleccionados no tienen precios válidos para armar la oferta"},
            status_code=400,
        )

    try:
        codigo = _generar_codigo_descuento(client)
        client.table("codigos_descuento").insert({
            "cliente_id": cliente_id,
            "code": codigo,
            "productos": productos_oferta,
            "descuento_usd": _DESCUENTO_MAILING_USD,
            "activo": False,
        }).execute()
    except Exception as e:
        logger.exception("No se pudo crear el código de descuento para mailing")
        return JSONResponse({"error": _mensaje_error_codigos_descuento(e)}, status_code=503)

    bloques_producto = []
    for nombre, precios in productos_oferta_detalle:
        link_producto = _public_producto_mailing_url(request, nombre, codigo)
        lineas = "".join(
            f'<p style="margin:2px 0 0;font:400 14px/1.5 Geist,Helvetica,Arial,sans-serif;color:#a8a8a8">{texto}</p>'
            for texto in (
                f"USD billete: U$D {precios['usd_promo']}",
                f"Dólar banco USA: U$D {precios['banco_usa_promo']}",
                f"USDT: U$D {precios['usdt_promo']}",
                f"Pesos contado: $ {_formatear_entero_ar(precios['pesos_promo'])}",
                f"Transferencia en pesos: $ {_formatear_entero_ar(precios['transferencia_promo'])}",
            )
        )
        bloques_producto.append(
            '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
            'style="border-collapse:collapse;margin:0 0 14px;background:#262626;border:1px solid #3a3a3a">'
            '<tr><td style="padding:18px 20px">'
            f'<p style="margin:0;font:800 17px/1.3 Geist,Helvetica,Arial,sans-serif;color:#ffffff">{html.escape(nombre)}</p>'
            f'<p style="margin:6px 0 8px;font:700 14px/1.4 Geist,Helvetica,Arial,sans-serif;color:#ff6b5e">'
            f'Promo especial: U$D {_DESCUENTO_MAILING_USD} de descuento</p>'
            f'{lineas}'
            f'<p style="margin:14px 0 0"><a href="{html.escape(link_producto)}" style="display:inline-block;'
            'padding:11px 16px;background:#ff6b5e;color:#101010;text-decoration:none;font:800 14px/1 '
            'Geist,Helvetica,Arial,sans-serif">Abrir con mi descuento &#8599;</a></p>'
            '</td></tr></table>'
        )

    html_mail = mail_simple.html_mensaje(
        "Descuento", "Lo que viste tiene descuento",
        saludo=f"Hola, {html.escape(nombre_cliente)}.",
        cuerpo_html=mail_simple.parrafo(
            f"Estuve viendo que miraste estos productos en The Tech Room Arg y te ofrezco un descuento de "
            f"U$D {_DESCUENTO_MAILING_USD} por producto si avanzás hoy."),
        bloques_extra=mail_simple.bloque_html("".join(bloques_producto) + mail_simple.parrafo(
            f"Tu código de descuento es <strong style=\"color:#ffffff\">{html.escape(codigo)}</strong>. "
            f"Cargalo en el checkout del carrito y se descuentan U$D {_DESCUENTO_MAILING_USD} por cada "
            "producto incluido en este mail.")),
        cierre="Si te interesa alguno, respondé este mail y te armo la propuesta.",
        motivo="miraste productos en la web",
        preheader=f"U$D {_DESCUENTO_MAILING_USD} de descuento por producto, solo si avanzás hoy",
    )
    try:
        enviar_email(
            email_cliente,
            "Descuento especial en productos que viste — The Tech Room Arg",
            html_mail,
        )
    except EnvioEmailError as e:
        return JSONResponse({"error": str(e)}, status_code=502)

    try:
        client.table("codigos_descuento").update({"activo": True}).eq("code", codigo).execute()
    except Exception as e:
        logger.exception("Se envió el mailing pero no se pudo activar el código de descuento")
        return JSONResponse(
            {"error": "El mail salió, pero no se pudo activar el código de descuento en Supabase."},
            status_code=503,
        )

    return {
        "ok": True,
        "codigo": codigo,
        "enviados": len(productos_oferta),
        "omitidos": productos_no_disponibles,
    }








_ICONO_OJO = (
    '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<path d="M1 12S5 5 12 5s11 7 11 7-4 7-11 7S1 12 1 12Z"/><circle cx="12" cy="12" r="3"/></svg>'
)

_ICONO_TACHO = (
    '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<path d="M3 6h18"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>'
    '<path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/></svg>'
)


_ADMIN_CLIENTES_ESTILO = """
<style>
  :root {
    --op-bg: #111318;
    --op-surface: #1b1e24;
    --op-surface-2: #23272f;
    --op-surface-3: #2c313c;
    --op-border: #2a2e37;
    --op-border-strong: #3d4451;
    --op-text: #f2f4f8;
    --op-text-dim: #aab0bd;
    --op-text-faint: #6f7683;
    --op-accent: #d52f27;
    --op-accent-hover: #b3231c;
    --op-accent-press: #9c211b;
    --op-accent-bg: #2a1216;
    --op-accent-border: #5c2430;
    --op-danger-text: #ff9baa;
    --op-success: #34d399;
    --op-success-bg: #133024;
    --op-success-border: #1f5c3f;
    --op-warning: #f5c66b;
    --op-input-bg: #12141a;
    --op-s1: 4px; --op-s2: 8px; --op-s3: 12px; --op-s4: 16px; --op-s5: 24px; --op-s6: 32px;
    --op-r-sm: 8px; --op-r-md: 12px; --op-r-lg: 16px;
    --op-fs-display: 22px; --op-fs-title: 17px; --op-fs-body: 14px; --op-fs-small: 13px; --op-fs-micro: 12px;
    --op-ease: cubic-bezier(.2,.8,.2,1); --op-dur: 140ms;
  }
  body { font-family: 'Segoe UI', system-ui, sans-serif; background:var(--op-bg); margin:0;
         min-height:100vh; display:flex; align-items:center; justify-content:center; padding:20px; box-sizing:border-box; }
  .tarjeta { background:var(--op-surface); border-radius:var(--op-r-lg); padding:28px 24px; width:100%; max-width:340px;
             box-shadow:0 1px 2px rgba(0,0,0,.4), 0 12px 28px -8px rgba(0,0,0,.55); box-sizing:border-box; border:1px solid var(--op-border); }
  .tarjeta h1 { margin:0 0 16px; color:var(--op-text); font-size:var(--op-fs-display); }
  .tarjeta input { width:100%; height:42px; padding:0 12px; font-size:16px; box-sizing:border-box;
                   border:2px solid var(--op-border-strong); border-radius:var(--op-r-md); margin-bottom:10px;
                   background:var(--op-input-bg); color:var(--op-text); }
  .tarjeta button { width:100%; height:44px; border:none; border-radius:var(--op-r-sm); background:var(--op-accent);
                    color:#fff; font-size:15px; font-weight:700; cursor:pointer;
                    transition:background-color var(--op-dur) var(--op-ease), transform var(--op-dur) var(--op-ease), box-shadow var(--op-dur) var(--op-ease); }
  .tarjeta button:hover { background:var(--op-accent-hover); transform:translateY(-1px); box-shadow:0 4px 10px rgba(213,47,39,.35); }
  .tarjeta button:active { background:var(--op-accent-press); transform:translateY(0); }
  .error { color:var(--op-danger-text); font-size:13px; margin:0 0 10px; }
  .panel { background:var(--op-surface); border-radius:var(--op-r-lg); padding:20px; max-width:1000px; width:100%;
           margin:20px auto; box-shadow:0 1px 2px rgba(0,0,0,.4), 0 12px 28px -8px rgba(0,0,0,.55); box-sizing:border-box;
           border:1px solid var(--op-border); }
  .panel-header { display:flex; align-items:center; justify-content:space-between; margin-bottom:14px; }
  .panel-header h1 { color:var(--op-text); font-size:var(--op-fs-display); margin:0; }
  .panel-header button { border:1px solid var(--op-border-strong); background:var(--op-surface-2); color:var(--op-text); border-radius:var(--op-r-sm);
                          padding:8px 14px; cursor:pointer; font-weight:700; transition:background-color var(--op-dur) var(--op-ease); }
  .panel-header button:hover { background:var(--op-surface-3); }
  .panel-header-acciones { display:flex; align-items:center; gap:10px; }
  .btn-clientes { border:1px solid var(--op-border-strong); background:var(--op-surface-2); border-radius:var(--op-r-sm); color:var(--op-text); font-size:14px; font-weight:700; padding:8px 14px; text-decoration:none; transition:background-color var(--op-dur) var(--op-ease); }
  .btn-clientes:hover { background:var(--op-surface-3); }
  table { width:100%; border-collapse:collapse; font-size:var(--op-fs-body); color:var(--op-text-dim); }
  th, td { text-align:left; padding:8px 10px; border-bottom:1px solid var(--op-border); }
  th { color:var(--op-text); }
  .vacio { color:var(--op-text-dim); text-align:center; padding:30px; }
  .scroll-hint { display:none; }
  .btn-historial { display:inline-flex; color:var(--op-text-dim); }
  .btn-historial:hover { color:var(--op-text); }
  .btn-eliminar { display:inline-flex; align-items:center; justify-content:center; border:1px solid var(--op-accent-border); border-radius:var(--op-r-sm); background:var(--op-surface-2); color:var(--op-danger-text); cursor:pointer; font-weight:700; padding:8px 10px; transition:background-color var(--op-dur) var(--op-ease); }
  .btn-eliminar:hover { background:var(--op-accent-bg); }
  .btn-eliminar:disabled { cursor:not-allowed; opacity:.55; }
  .cuenta-cliente-acciones { display:flex; flex-direction:column; align-items:flex-start; gap:6px; }
  .cuenta-cliente-acciones .btn-mayorista, .cuenta-cliente-acciones .btn-reset, .cuenta-cliente-acciones .btn-eliminar { box-sizing:border-box; width:100%; }
  .tipo-cliente { display:inline-block; border-radius:999px; font-size:var(--op-fs-micro); font-weight:700; margin:0; padding:3px 7px; }
  .tipo-cliente-mayorista { background:var(--op-success-bg); color:var(--op-success); }
  .tipo-cliente-minorista { background:var(--op-surface-2); color:var(--op-text-dim); }
  .tipo-cliente-sin-cuenta { background:var(--op-surface-2); color:var(--op-text-dim); }
  .btn-mayorista { border:1px solid var(--op-border-strong); border-radius:var(--op-r-sm); background:var(--op-surface-2); color:var(--op-text); cursor:pointer; font-weight:700; padding:8px 10px; transition:background-color var(--op-dur) var(--op-ease); }
  .btn-mayorista:hover { background:var(--op-surface-3); }
  .btn-mayorista:disabled { cursor:not-allowed; opacity:.55; }
  .btn-mayorista-activo { border-color:var(--op-accent-border); color:var(--op-danger-text); }
  .btn-reset { border:1px solid var(--op-border-strong); border-radius:var(--op-r-sm); background:var(--op-surface-2); color:var(--op-text); cursor:pointer; font-weight:700; padding:8px 10px; transition:background-color var(--op-dur) var(--op-ease); }
  .btn-reset:hover { background:var(--op-surface-3); }
  .acciones-masivas { display:none; align-items:center; gap:10px; margin:0 0 14px; flex-wrap:wrap; }
  .acciones-masivas.visible { display:flex; }
  .acciones-masivas span { color:var(--op-text-dim); font-size:var(--op-fs-small); }
  .acciones-masivas button { border:1px solid var(--op-border-strong); border-radius:var(--op-r-sm); padding:9px 12px; background:var(--op-surface-2); color:var(--op-text); cursor:pointer; font-weight:700; transition:background-color var(--op-dur) var(--op-ease); }
  .acciones-masivas button:hover { background:var(--op-surface-3); }
  #btn-mail-masivo { background:var(--op-surface-2); border:1px solid var(--op-border-strong); color:var(--op-text); }
  #btn-eliminar-masivo { background:var(--op-surface-2); border:1px solid var(--op-accent-border); color:var(--op-danger-text); }
  #btn-eliminar-masivo:hover { background:var(--op-accent-bg); }
  .filtros-clientes { display:flex; gap:8px; margin:0 0 14px; flex-wrap:wrap; }
  .filtros-clientes input, .filtros-clientes select { min-height:38px; box-sizing:border-box; border:1px solid var(--op-border-strong); border-radius:var(--op-r-sm); background:var(--op-input-bg); color:var(--op-text); padding:0 10px; font:inherit; }
  #filtro-clientes { flex:1 1 240px; }
  .paginacion-clientes { display:flex; align-items:center; justify-content:center; gap:12px; margin-top:14px; }
  .paginacion-clientes span { color:var(--op-text-dim); font-size:var(--op-fs-small); }
  .paginacion-clientes button { border:1px solid var(--op-border-strong); border-radius:var(--op-r-sm); background:var(--op-surface-2); color:var(--op-text); cursor:pointer; font-weight:700; padding:8px 14px; transition:background-color var(--op-dur) var(--op-ease); }
  .paginacion-clientes button:hover { background:var(--op-surface-3); }
  .paginacion-clientes button:disabled { cursor:not-allowed; opacity:.45; }
  .pedidos-hoy { margin:0 0 20px; padding:14px; border:1px solid var(--op-border-strong); border-radius:var(--op-r-md); box-shadow:0 1px 2px rgba(0,0,0,.4), 0 12px 28px -8px rgba(0,0,0,.55); }
  .pedidos-hoy-header { display:flex; align-items:center; justify-content:space-between; gap:12px; }
  .pedidos-hoy h2 { margin:0 0 10px; color:var(--op-text); font-size:var(--op-fs-title); }
  .tarea-cerrar { border:0; background:transparent; color:var(--op-text-dim); font-size:20px; line-height:1; cursor:pointer; padding:4px 8px; margin:0 0 10px; }
  .tarea-cerrar:hover, .tarea-cerrar:focus-visible { color:var(--op-text); }
  .form-tarea-entrega { margin:0 0 12px; }
  .form-fecha-label { display:block; margin:8px 0 4px; font-size:13px; color:var(--op-text-dim); }
  .form-tarea-entrega input { font-size:16px; }
  .form-tarea-entrega button { cursor:pointer; }
  .tarea-toggle { border:0; border-radius:var(--op-r-sm); background:var(--op-accent); color:#fff; cursor:pointer; font:inherit; font-weight:700; min-height:38px; padding:0 14px; transition:background-color var(--op-dur) var(--op-ease), transform var(--op-dur) var(--op-ease), box-shadow var(--op-dur) var(--op-ease); }
  .tarea-toggle:hover { background:var(--op-accent-hover); transform:translateY(-1px); box-shadow:0 4px 10px rgba(213,47,39,.35); }
  .tarea-toggle:active { background:var(--op-accent-press); transform:translateY(0); }
  .tarea-campos { display:grid; gap:8px; grid-template-columns:1.2fr 1.2fr 1.5fr 1.5fr auto; margin-top:8px; }
  .tarea-campos[hidden] { display:none; }
  .tarea-direccion-wrap { position:relative; min-width:0; }
  .tarea-campos input, .tarea-campos select { box-sizing:border-box; min-width:0; min-height:38px; border:1px solid var(--op-border-strong); border-radius:var(--op-r-sm); background:var(--op-input-bg); color:var(--op-text); padding:0 10px; font:inherit; }
  .tarea-direccion-wrap input { width:100%; }
  .tarea-campos input::placeholder { color:var(--op-text-dim); }
  .tarea-campos button { border:0; border-radius:var(--op-r-sm); background:var(--op-accent); color:#fff; cursor:pointer; font:inherit; font-weight:700; min-height:38px; padding:0 14px; transition:background-color var(--op-dur) var(--op-ease), transform var(--op-dur) var(--op-ease), box-shadow var(--op-dur) var(--op-ease); }
  .tarea-campos button:hover { background:var(--op-accent-hover); transform:translateY(-1px); box-shadow:0 4px 10px rgba(213,47,39,.35); }
  .tarea-campos button:active { background:var(--op-accent-press); transform:translateY(0); }
  .tarea-enviar-alejo { display:flex; align-items:center; gap:6px; color:var(--op-text); font-size:14px; white-space:nowrap; }
  .tarea-direccion-sugerencias { position:absolute; z-index:50; top:calc(100% + 4px); left:0; right:0; max-height:180px; overflow-y:auto; margin:0; padding:0; list-style:none; border:1px solid var(--op-border-strong); border-radius:var(--op-r-sm); background:var(--op-input-bg); box-shadow:0 8px 18px rgba(0,0,0,.28); }
  .tarea-direccion-sugerencias[hidden] { display:none; }
  .tarea-direccion-sugerencias button { display:block; width:100%; min-height:38px; padding:8px 10px; border:0; border-radius:0; border-bottom:1px solid var(--op-border); background:var(--op-input-bg); color:var(--op-text); text-align:left; font-weight:400; }
  .tarea-direccion-sugerencias li:last-child button { border-bottom:0; }
  .tarea-direccion-sugerencias button:hover, .tarea-direccion-sugerencias button:focus-visible { background:var(--op-surface-3); outline:0; }
  .pedido-hoy { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:12px; padding:10px 0; border-top:1px solid var(--op-border); color:var(--op-text-dim); font-size:var(--op-fs-body); }
  .pedido-hoy strong { color:var(--op-text); }
  .pedido-hoy-detalle { min-width:0; flex:1 1 auto; }
  .pedido-hoy.arrastrando { opacity:.5; }
  .arrastrar-entrega { flex:0 0 auto; width:32px; min-height:36px; border:1px solid var(--op-border-strong); border-radius:var(--op-r-sm); background:var(--op-surface-2); color:var(--op-text); cursor:grab; font:700 20px/1 sans-serif; touch-action:none; transition:background-color var(--op-dur) var(--op-ease); }
  .grupo-entregas { margin:0 0 18px; }
  .grupo-entregas h3 { margin:0 0 10px; font-size:16px; color:var(--op-text-dim); text-transform:uppercase; letter-spacing:.06em; }
  .arrastrar-entrega:hover { background:var(--op-surface-3); }
  .arrastrar-entrega:active { cursor:grabbing; }
  .pedido-hoy-detalle span { color:var(--op-text-dim); }
  .pedido-acciones { display:flex; align-items:center; gap:7px; flex:0 0 auto; flex-wrap:wrap; justify-content:flex-end; }
  .btn-enviar-recibo, .btn-recibo-nota, .btn-direcciones, .btn-agregar-direccion, .btn-agregar-direccion-tarea, .btn-editar-direccion, .btn-editar-direccion-tarea, .btn-editar-texto-tarea,
  .btn-editar-entrega, .btn-eliminar-entrega, .btn-completar-tarea, .btn-editar-tarea, .btn-eliminar-tarea,
  .btn-derivar-entrega, .btn-quitar-derivacion { flex:0 0 auto; box-sizing:border-box; border:1px solid var(--op-border-strong); border-radius:var(--op-r-sm); padding:8px 10px; background:var(--op-surface-2); color:var(--op-text); cursor:pointer; font-weight:700; display:inline-flex; align-items:center; justify-content:center; transition:background-color var(--op-dur) var(--op-ease), transform var(--op-dur) var(--op-ease), box-shadow var(--op-dur) var(--op-ease); }
  .btn-direcciones:hover, .btn-agregar-direccion:hover, .btn-agregar-direccion-tarea:hover, .btn-editar-direccion:hover, .btn-editar-direccion-tarea:hover, .btn-editar-texto-tarea:hover,
  .btn-editar-entrega:hover, .btn-editar-tarea:hover, .btn-derivar-entrega:hover { background:var(--op-surface-3); }
  .btn-enviar-recibo, .btn-completar-tarea, .btn-recibo-nota { background:var(--op-accent); border:0; color:#fff; }
  .btn-enviar-recibo:hover, .btn-completar-tarea:hover, .btn-recibo-nota:hover { background:var(--op-accent-hover); transform:translateY(-1px); box-shadow:0 4px 10px rgba(213,47,39,.35); }
  .btn-enviar-recibo:active, .btn-completar-tarea:active, .btn-recibo-nota:active { background:var(--op-accent-press); transform:translateY(0); }
  .btn-enviar-recibo:disabled, .btn-recibo-nota:disabled { opacity:.55; cursor:not-allowed; }
  .btn-eliminar-entrega, .btn-eliminar-tarea { border-color:var(--op-accent-border); color:var(--op-danger-text); }
  .btn-eliminar-entrega:hover, .btn-eliminar-tarea:hover { background:var(--op-accent-bg); }
  .btn-quitar-derivacion { background:var(--op-success-bg); border-color:var(--op-success-border); color:var(--op-success); }
  .btn-quitar-derivacion:hover { background:var(--op-surface-3); }
  .saldo-cadete-resumen { display:flex; flex-wrap:wrap; justify-content:space-between; gap:8px 16px; margin:0 0 16px; padding:14px 16px; background:var(--op-surface); border:1px solid var(--op-border-strong); border-radius:var(--op-r-md); color:var(--op-text); text-decoration:none; font-size:15px; }
  .saldo-cadete-resumen:hover { background:var(--op-surface-2); }
  .direccion-entrega { font-weight:600; }
  .observacion-cadete { color:var(--op-warning); }
  .punto-encuentro { margin:0 0 16px; padding:14px 16px; background:var(--op-surface); border:1px solid var(--op-border-strong); border-radius:var(--op-r-md); }
  .punto-encuentro h2 { margin:0 0 10px; font-size:var(--op-fs-body); }
  .punto-encuentro-fila { display:flex; align-items:center; justify-content:space-between; gap:12px; }
  .punto-encuentro-direccion { min-width:0; flex:1 1 auto; font-weight:700; overflow-wrap:anywhere; }
  .punto-encuentro-direccion small { display:block; margin-top:2px; color:var(--op-text-dim); font-weight:400; font-size:var(--op-fs-micro); }
  .punto-encuentro .btn-direcciones { flex:0 0 auto; min-height:44px; padding:0 18px; border:0; border-radius:var(--op-r-sm); background:var(--op-accent); color:#fff; font:inherit; font-weight:700; cursor:pointer; }
  .punto-encuentro-vacio { margin:0; color:var(--op-text-dim); }
  .punto-encuentro-toggle { margin-top:10px; min-height:40px; padding:0 12px; border:1px solid var(--op-border-strong); border-radius:var(--op-r-sm); background:var(--op-surface-2); color:var(--op-text); font:inherit; font-weight:700; cursor:pointer; }
  .punto-encuentro-form { display:grid; gap:8px; margin-top:10px; }
  .punto-encuentro-form[hidden] { display:none; }
  .punto-encuentro-form input { width:100%; box-sizing:border-box; min-height:44px; padding:0 12px; border:1px solid var(--op-border-strong); border-radius:var(--op-r-sm); background:var(--op-surface-2); color:var(--op-text); font:inherit; }
  .punto-encuentro-acciones { display:flex; gap:8px; justify-content:flex-end; }
  .punto-encuentro-acciones button { min-height:40px; padding:0 14px; border-radius:var(--op-r-sm); border:1px solid var(--op-border-strong); background:var(--op-surface-2); color:var(--op-text); font:inherit; font-weight:700; cursor:pointer; }
  .punto-encuentro-acciones button[type=submit] { background:var(--op-accent); border:0; color:#fff; }
  .leyenda-visto { color:var(--op-success); font-weight:700; }
  .total-cadete { font-weight:700; }
  .btn-whatsapp-cliente { display:inline-flex; align-items:center; justify-content:center; border:1px solid var(--op-success-border); border-radius:var(--op-r-sm); padding:8px 10px; background:var(--op-success-bg); color:var(--op-success); cursor:pointer; font-weight:700; text-decoration:none; text-align:center; transition:background-color var(--op-dur) var(--op-ease); }
  .btn-whatsapp-cliente:hover { background:var(--op-surface-3); }
  .historial-pedidos { margin:0 0 20px; padding:14px; border:1px solid var(--op-border-strong); border-radius:var(--op-r-md); box-shadow:0 1px 2px rgba(0,0,0,.4), 0 12px 28px -8px rgba(0,0,0,.55); }
  .historial-pedidos h2 { margin:0 0 10px; color:var(--op-text); font-size:var(--op-fs-title); }
  .historial-pedidos label { color:var(--op-text-dim); font-size:var(--op-fs-small); font-weight:700; }
  .historial-pedidos input { margin-left:8px; min-height:34px; border:1px solid var(--op-border-strong); border-radius:var(--op-r-sm); padding:0 8px; background:var(--op-input-bg); color:var(--op-text); font:inherit; }
  #filtro-historial-pedidos { box-sizing:border-box; display:block; margin:0 0 10px; min-height:38px; width:100%; }
  #fecha-historial-pedidos, #tarea-fecha { color-scheme:dark; }
  #fecha-historial-pedidos::-webkit-calendar-picker-indicator, #tarea-fecha::-webkit-calendar-picker-indicator { filter:none; opacity:.9; cursor:pointer; }
  #fecha-historial-pedidos { margin-bottom:18px; }
  .pedido-historico { padding:10px 0; border-top:1px solid var(--op-border); color:var(--op-text-dim); font-size:var(--op-fs-body); }
  .estado-recibo { display:inline-block; margin-top:4px; color:var(--op-text-dim); font-size:var(--op-fs-micro); }
  .acciones-recibo { display:inline-flex; gap:8px; margin-left:8px; vertical-align:middle; }
  .btn-ver-recibo-pdf, .btn-reenviar-recibo, .btn-eliminar-historial, .btn-eliminar-historial-tarea { display:inline-flex; align-items:center; justify-content:center; width:30px; height:30px; border:1px solid transparent; border-radius:var(--op-r-sm); background:transparent; color:var(--op-text); cursor:pointer; text-decoration:none; transition:background-color var(--op-dur) var(--op-ease); }
  .btn-ver-recibo-pdf:hover, .btn-reenviar-recibo:hover { background:var(--op-surface-2); }
  .btn-eliminar-historial, .btn-eliminar-historial-tarea { border-color:var(--op-accent-border); color:var(--op-danger-text); }
  .btn-eliminar-historial:hover, .btn-eliminar-historial-tarea:hover { background:var(--op-accent-bg); }
  .ordenar-columna { appearance:none; border:0; background:transparent; color:var(--op-text); font:inherit; font-weight:700; cursor:pointer; padding:0; }
  .ordenar-columna:hover { color:#fff; text-decoration:underline; }
  .modal-mail { position:fixed; inset:0; z-index:20; background:rgba(0,0,0,.7); align-items:center; justify-content:center; padding:20px; }
  .modal-mail[hidden] { display:none; }
  .modal-series { position:fixed; inset:0; z-index:30; background:rgba(0,0,0,.7); align-items:center; justify-content:center; padding:20px; }
  .modal-series[hidden] { display:none; }
  .modal-series-contenido { width:min(520px,100%); background:var(--op-surface); border:1px solid var(--op-border-strong); border-radius:var(--op-r-md); padding:20px; box-sizing:border-box; box-shadow:0 1px 2px rgba(0,0,0,.4), 0 12px 28px -8px rgba(0,0,0,.55); }
  .modal-series h2 { color:var(--op-text); font-size:var(--op-fs-title); margin:0 0 8px; }
  .modal-series p { color:var(--op-text-dim); font-size:var(--op-fs-small); }
  .series-fotos { display:grid; grid-template-columns:repeat(3,1fr); gap:8px; margin:12px 0; }
  .serie-foto { position:relative; }
  .serie-foto img { border-radius:var(--op-r-sm); display:block; height:90px; object-fit:cover; width:100%; }
  .serie-foto button { position:absolute; right:4px; top:4px; border:0; border-radius:50%; background:var(--op-accent); color:#fff; cursor:pointer; width:24px; height:24px; }
  .series-acciones { display:flex; gap:8px; }
  .series-acciones button { border:0; border-radius:var(--op-r-sm); color:#fff; cursor:pointer; font-weight:700; min-height:42px; padding:0 12px; transition:background-color var(--op-dur) var(--op-ease); }
  #series-agregar, #series-cancelar { background:var(--op-surface-2); border:1px solid var(--op-border-strong); color:var(--op-text); }
  #series-agregar:hover, #series-cancelar:hover { background:var(--op-surface-3); }
  #series-enviar { background:var(--op-accent); margin-left:auto; transition:background-color var(--op-dur) var(--op-ease), transform var(--op-dur) var(--op-ease), box-shadow var(--op-dur) var(--op-ease); }
  #series-enviar:hover { background:var(--op-accent-hover); transform:translateY(-1px); box-shadow:0 4px 10px rgba(213,47,39,.35); }
  #series-enviar:active { background:var(--op-accent-press); transform:translateY(0); }
  .modal-direccion { position:fixed; inset:0; z-index:30; background:rgba(0,0,0,.7); align-items:center; justify-content:center; padding:20px; }
  .modal-direccion[hidden] { display:none; }
  .modal-fecha-entrega { position:fixed; inset:0; z-index:30; background:rgba(0,0,0,.7); align-items:center; justify-content:center; padding:20px; }
  .modal-fecha-entrega[hidden] { display:none; }
  .modal-series, .modal-direccion { display:flex; }
  .modal-fecha-entrega { display:flex; }
  .modal-direccion-contenido { width:min(520px,100%); background:var(--op-surface); border:1px solid var(--op-border-strong); border-radius:var(--op-r-md); padding:20px; box-sizing:border-box; box-shadow:0 1px 2px rgba(0,0,0,.4), 0 12px 28px -8px rgba(0,0,0,.55); }
  .modal-fecha-contenido { width:min(420px,100%); background:var(--op-surface); border:1px solid var(--op-border-strong); border-radius:var(--op-r-md); padding:20px; box-sizing:border-box; box-shadow:0 1px 2px rgba(0,0,0,.4), 0 12px 28px -8px rgba(0,0,0,.55); }
  .modal-direccion h2 { color:var(--op-text); font-size:var(--op-fs-title); margin:0 0 12px; }
  .modal-fecha-entrega h2 { color:var(--op-text); font-size:var(--op-fs-title); margin:0 0 12px; }
  .modal-direccion input { box-sizing:border-box; width:100%; min-height:42px; border:1px solid var(--op-border-strong); border-radius:var(--op-r-sm); padding:0 10px; background:var(--op-input-bg); color:var(--op-text); font:inherit; }
  .modal-fecha-entrega input { box-sizing:border-box; width:100%; min-height:42px; border:1px solid var(--op-border-strong); border-radius:var(--op-r-sm); padding:0 10px; background:var(--op-input-bg); color:var(--op-text); color-scheme:dark; font:inherit; }
  .direccion-acciones { display:flex; gap:8px; margin-top:12px; }
  .piso-depto-fila { display:flex; gap:8px; margin-top:8px; }
  .piso-depto-fila[hidden] { display:none; }
  .piso-depto-fila input { flex:1; min-width:0; }
  .piso-depto { color:var(--op-text); font-weight:700; }
  .fecha-entrega-acciones { display:flex; gap:8px; margin-top:12px; }
  .direccion-acciones button { border:0; border-radius:var(--op-r-sm); color:#fff; cursor:pointer; font-weight:700; min-height:42px; padding:0 12px; transition:background-color var(--op-dur) var(--op-ease); }
  .fecha-entrega-acciones button { border:0; border-radius:var(--op-r-sm); color:#fff; cursor:pointer; font-weight:700; min-height:42px; padding:0 12px; transition:background-color var(--op-dur) var(--op-ease); }
  #direccion-cancelar { background:var(--op-surface-2); border:1px solid var(--op-border-strong); color:var(--op-text); }
  #direccion-cancelar:hover { background:var(--op-surface-3); }
  #direccion-guardar { background:var(--op-accent); margin-left:auto; transition:background-color var(--op-dur) var(--op-ease), transform var(--op-dur) var(--op-ease), box-shadow var(--op-dur) var(--op-ease); }
  #direccion-guardar:hover { background:var(--op-accent-hover); transform:translateY(-1px); box-shadow:0 4px 10px rgba(213,47,39,.35); }
  #direccion-guardar:active { background:var(--op-accent-press); transform:translateY(0); }
  #fecha-entrega-cancelar { background:var(--op-surface-2); border:1px solid var(--op-border-strong); color:var(--op-text); }
  #fecha-entrega-cancelar:hover { background:var(--op-surface-3); }
  #fecha-entrega-guardar { background:var(--op-accent); margin-left:auto; transition:background-color var(--op-dur) var(--op-ease), transform var(--op-dur) var(--op-ease), box-shadow var(--op-dur) var(--op-ease); }
  #fecha-entrega-guardar:hover { background:var(--op-accent-hover); transform:translateY(-1px); box-shadow:0 4px 10px rgba(213,47,39,.35); }
  #fecha-entrega-guardar:active { background:var(--op-accent-press); transform:translateY(0); }
  .modal-mail-contenido { width:min(520px, 100%); background:var(--op-surface); border:1px solid var(--op-border-strong); border-radius:var(--op-r-md); padding:20px; box-sizing:border-box; box-shadow:0 1px 2px rgba(0,0,0,.4), 0 12px 28px -8px rgba(0,0,0,.55); }
  .modal-mail h2 { margin:0 0 8px; color:var(--op-text); font-size:var(--op-fs-title); }
  .modal-mail p { margin:0 0 12px; color:var(--op-text-dim); font-size:var(--op-fs-small); }
  .mail-editor-toolbar { display:flex; gap:6px; flex-wrap:wrap; margin:0 0 8px; }
  .mail-editor-toolbar button { align-items:center; background:var(--op-surface-2); border:1px solid var(--op-border-strong); border-radius:6px; color:var(--op-text); cursor:pointer; display:inline-flex; font:inherit; font-weight:700; justify-content:center; min-height:32px; padding:4px 9px; transition:background-color var(--op-dur) var(--op-ease); }
  .mail-editor-toolbar button:hover { background:var(--op-surface-3); border-color:var(--op-text-dim); }
  .mail-editor { width:100%; min-height:160px; resize:vertical; overflow:auto; box-sizing:border-box; border:1px solid var(--op-border-strong); border-radius:var(--op-r-sm); padding:10px; color:var(--op-text); background:var(--op-input-bg); font:inherit; line-height:1.45; }
  .mail-editor:empty::before { color:var(--op-text-faint); content:attr(data-placeholder); pointer-events:none; }
  .mail-editor:focus { border-color:var(--op-text-dim); outline:0; }
  .mail-editor p { color:inherit; font-size:inherit; margin:0 0 10px; }
  .mail-editor ul, .mail-editor ol { margin:0 0 10px; padding-left:22px; }
  .modal-mail-acciones { display:flex; justify-content:flex-end; gap:8px; margin-top:12px; }
  .modal-mail-acciones button { border:0; border-radius:var(--op-r-sm); padding:9px 12px; cursor:pointer; font-weight:700; transition:background-color var(--op-dur) var(--op-ease); }
  #mail-cancelar { background:var(--op-surface-2); color:var(--op-text); border:1px solid var(--op-border-strong); }
  #mail-cancelar:hover { background:var(--op-surface-3); }
  #mail-enviar { background:var(--op-accent); color:#fff; transition:background-color var(--op-dur) var(--op-ease), transform var(--op-dur) var(--op-ease), box-shadow var(--op-dur) var(--op-ease); }
  #mail-enviar:hover { background:var(--op-accent-hover); transform:translateY(-1px); box-shadow:0 4px 10px rgba(213,47,39,.35); }
  #mail-enviar:active { background:var(--op-accent-press); transform:translateY(0); }
  .panel-header a.volver { color:var(--op-text-dim); text-decoration:none; font-weight:700; font-size:14px; }
  .panel-header a.volver:hover { color:var(--op-text); }
  .subseccion { margin-top:22px; }
  .subseccion h2 { color:var(--op-text); font-size:var(--op-fs-title); margin:0 0 10px; }
  .subseccion p { margin:0 0 12px; color:var(--op-text-dim); font-size:var(--op-fs-small); }
  .form-saldo-favor { display:flex; flex-wrap:wrap; gap:10px 12px; align-items:flex-end; margin:0 0 14px; }
  .form-saldo-favor label { display:grid; gap:4px; color:var(--op-text-dim); font-size:var(--op-fs-small); }
  .form-saldo-favor input { min-height:44px; }
  .form-saldo-favor #saldo-favor-motivo { min-width:min(360px, 100%); }
  .form-saldo-favor button { min-height:44px; }
  .acciones-mailing { display:flex; align-items:center; gap:10px; margin-top:16px; flex-wrap:wrap; }
  .acciones-mailing button { border:none; background:var(--op-accent); color:#fff; border-radius:var(--op-r-sm);
                             padding:10px 14px; cursor:pointer; font-weight:700;
                             transition:background-color var(--op-dur) var(--op-ease), transform var(--op-dur) var(--op-ease), box-shadow var(--op-dur) var(--op-ease); }
  .acciones-mailing button:hover { background:var(--op-accent-hover); transform:translateY(-1px); box-shadow:0 4px 10px rgba(213,47,39,.35); }
  .acciones-mailing button:active { background:var(--op-accent-press); transform:translateY(0); }
  .acciones-mailing button[disabled] { opacity:.45; cursor:not-allowed; }
  .acciones-mailing span { color:var(--op-text-dim); font-size:var(--op-fs-small); }
  .col-check { width:40px; text-align:center; }
  .col-check input { width:16px; height:16px; accent-color:var(--op-accent); cursor:pointer; }
  .tabla-scroll { width:100%; max-width:100%; overflow-x:auto; -webkit-overflow-scrolling:touch; }
  button, a[class*="btn"] { cursor:pointer; }
  button:focus-visible, a[class*="btn"]:focus-visible { outline:2px solid var(--op-accent); outline-offset:2px; }
  @media (prefers-reduced-motion: reduce) { *, *::before, *::after { transition:none !important; animation:none !important; } }
  @media (max-width: 640px) {
    body { align-items:flex-start; padding:12px; }
    .panel { margin:0; padding:16px; border-radius:var(--op-r-md); }
    .panel-header { align-items:stretch; flex-direction:column; gap:10px; }
    .panel-header-acciones { align-items:stretch; flex-direction:column; }
    .panel-header button, .panel-header a.volver { box-sizing:border-box; text-align:center; width:100%; }
    .panel-header .btn-clientes { box-sizing:border-box; text-align:center; width:100%; }
    .historial-pedidos input { box-sizing:border-box; display:block; margin:8px 0 0; max-width:100%; width:100%; }
    .filtros-clientes { flex-direction:column; }
    .filtros-clientes input, .filtros-clientes select { min-width:0; width:100%; }
    #filtro-clientes { flex:0 1 auto; min-height:38px; }
    .pedido-hoy { align-items:stretch; flex-direction:column; }
    .arrastrar-entrega { align-self:flex-start; min-height:42px; width:44px; }
    .tarea-campos { grid-template-columns:1fr; }
    .tarea-campos input, .tarea-campos select { min-height:44px; }
    .tarea-campos button, .tarea-toggle { min-height:44px; }
    .pedido-hoy-detalle, .pedido-historico { overflow-wrap:anywhere; word-break:break-word; }
    .pedido-acciones { display:grid; grid-template-columns:repeat(2, minmax(0, 1fr)); grid-template-areas:"recibo direcciones" "editar eliminar"; grid-auto-rows:auto; gap:7px; justify-content:stretch; width:100%; }
    .pedido-acciones > * { box-sizing:border-box; flex:1 1 140px; min-height:42px; }
    .pedido-acciones .btn-direcciones, .pedido-acciones .btn-agregar-direccion { align-items:center; display:flex; justify-content:center; }
    .pedido-acciones .btn-enviar-recibo, .pedido-acciones .btn-recibo-nota { grid-area:recibo; }
    .pedido-acciones .btn-direcciones { grid-area:direcciones; }
    .pedido-acciones .btn-editar-entrega { grid-area:editar; }
    .pedido-acciones .btn-eliminar-entrega { grid-area:eliminar; }
    .acciones-recibo { margin:8px 0 0; }
    .tabla-scroll { overflow:visible; }
    .tabla-scroll.tabla-historial { overflow-x:auto; -webkit-overflow-scrolling:touch; }
    .tabla-historial table { min-width:480px; }
    .scroll-hint { display:block; margin:0 0 6px; color:var(--op-text-faint); font-size:var(--op-fs-micro); }
    #tabla-clientes { min-width:0; font-size:13px; }
    #tabla-clientes thead { display:none; }
    #tabla-clientes, #tabla-clientes tbody, #tabla-clientes tr, #tabla-clientes td { box-sizing:border-box; display:block; width:100%; }
    #tabla-clientes tr[hidden] { display:none !important; }
    #tabla-clientes tbody { display:grid; gap:12px; }
    #tabla-clientes tr { background:var(--op-input-bg); border:1px solid var(--op-border); border-radius:var(--op-r-md); padding:4px 12px; }
    #tabla-clientes td { align-items:flex-start; border-bottom:1px solid var(--op-border); display:flex; gap:12px; justify-content:space-between; min-height:42px; padding:10px 0; white-space:normal; overflow-wrap:anywhere; vertical-align:top; }
    #tabla-clientes td::before { color:var(--op-text-dim); content:""; flex:0 0 82px; font-size:12px; font-weight:700; }
    #tabla-clientes td:nth-child(1)::before { content:"Seleccionar"; }
    #tabla-clientes td:nth-child(2)::before { content:"Nombre"; }
    #tabla-clientes td:nth-child(3)::before { content:"Celular"; }
    #tabla-clientes td:nth-child(4)::before { content:"Email"; }
    #tabla-clientes td:nth-child(5)::before { content:"Provincia"; }
    #tabla-clientes td:nth-child(6)::before { content:"Historial"; }
    #tabla-clientes td:nth-child(7)::before { content:"Cuenta"; }
    #tabla-clientes td:last-child { border-bottom:0; }
    #tabla-clientes .col-check { justify-content:flex-start; text-align:left; }
    #tabla-clientes .col-check::before { display:none; }
    #tabla-clientes .btn-reset, #tabla-clientes .btn-mayorista, #tabla-clientes .btn-eliminar { border-radius:var(--op-r-sm); box-sizing:border-box; min-height:44px; padding:8px 10px; width:100%; }
    #tabla-clientes td:nth-child(7) { flex-direction:column; align-items:stretch; gap:6px; }
    #tabla-clientes td:nth-child(7)::before { margin-bottom:2px; }
    #tabla-clientes .cuenta-cliente-acciones { width:100%; gap:8px; }
    .acciones-mailing { align-items:stretch; flex-direction:column; }
    .acciones-mailing button { width:100%; min-height:44px; }
    .modal-mail { align-items:flex-end; padding:12px; }
    .modal-mail-contenido { max-height:calc(100vh - 24px); overflow-y:auto; padding:16px; }
    .modal-mail-acciones { flex-direction:column-reverse; }
    .modal-mail-acciones button { min-height:44px; width:100%; }
  }
</style>
"""

# Alejo entra siempre desde el celular — a diferencia del panel de admin
# (pensado para escritorio, con overrides mobile en un @media), este es
# mobile-first sin media query: una sola columna y botones grandes siempre.
_CADETE_ESTILO = """
<style>
  :root {
    --op-bg: #111318;
    --op-surface: #1b1e24;
    --op-surface-2: #23272f;
    --op-surface-3: #2c313c;
    --op-border: #2a2e37;
    --op-border-strong: #3d4451;
    --op-text: #f2f4f8;
    --op-text-dim: #aab0bd;
    --op-text-faint: #6f7683;
    --op-accent: #d52f27;
    --op-accent-hover: #b3231c;
    --op-accent-press: #9c211b;
    --op-accent-bg: #2a1216;
    --op-accent-border: #5c2430;
    --op-danger-text: #ff9baa;
    --op-success: #34d399;
    --op-success-bg: #133024;
    --op-success-border: #1f5c3f;
    --op-warning: #f5c66b;
    --op-s1: 4px; --op-s2: 8px; --op-s3: 12px; --op-s4: 16px; --op-s5: 24px; --op-s6: 32px;
    --op-r-sm: 8px; --op-r-md: 12px; --op-r-lg: 16px;
    --op-fs-display: 22px; --op-fs-title: 17px; --op-fs-body: 14px; --op-fs-small: 13px; --op-fs-micro: 12px;
    --op-ease: cubic-bezier(.2,.8,.2,1); --op-dur: 140ms;
  }
  * { box-sizing:border-box; }
  body { margin:0; background:var(--op-bg); color:var(--op-text); font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif; }
  .tarjeta { max-width:360px; margin:60px auto; padding:24px; background:var(--op-surface); border-radius:var(--op-r-md); box-shadow:0 1px 2px rgba(0,0,0,.4), 0 12px 28px -8px rgba(0,0,0,.55); }
  .tarjeta h1 { font-size:var(--op-fs-display); margin:0 0 16px; }
  .tarjeta input, .tarjeta button { width:100%; padding:14px; border-radius:var(--op-r-sm); border:1px solid var(--op-border-strong); font-size:16px; margin-bottom:10px; box-sizing:border-box; }
  .tarjeta input { background:var(--op-surface-2); color:var(--op-text); font-family:inherit; }
  .tarjeta button { background:var(--op-accent); color:#fff; border:0; font-weight:700; cursor:pointer; transition:background-color var(--op-dur) var(--op-ease), transform var(--op-dur) var(--op-ease), box-shadow var(--op-dur) var(--op-ease); }
  .tarjeta button:hover { background:var(--op-accent-hover); transform:translateY(-1px); box-shadow:0 4px 10px rgba(213,47,39,.35); }
  .tarjeta button:active { background:var(--op-accent-press); transform:translateY(0); }
  .error { color:var(--op-danger-text); font-size:14px; }
  .panel { max-width:480px; margin:0 auto; padding:16px; }
  .panel-header { display:flex; align-items:center; justify-content:space-between; margin-bottom:16px; }
  .panel-header h1 { font-size:var(--op-fs-display); margin:0; }
  #salir { padding:12px 16px; min-height:44px; border-radius:var(--op-r-sm); border:1px solid var(--op-border-strong); background:var(--op-surface-2); color:var(--op-text); font-weight:700; cursor:pointer; transition:background-color var(--op-dur) var(--op-ease); }
  #salir:hover { background:var(--op-surface-3); }
  .panel-header-acciones { display:flex; align-items:center; gap:10px; }
  .btn-clientes { min-height:44px; display:inline-flex; align-items:center; border:1px solid var(--op-border-strong); background:var(--op-surface-2); border-radius:var(--op-r-sm); color:var(--op-text); font-size:14px; font-weight:700; padding:8px 14px; text-decoration:none; transition:background-color var(--op-dur) var(--op-ease); }
  .btn-clientes:hover { background:var(--op-surface-3); }
  .selector-fecha-cadete { display:flex; align-items:center; gap:8px; margin:0 0 16px; flex-wrap:wrap; }
  .selector-fecha-cadete label { color:var(--op-text-dim); font-size:var(--op-fs-small); font-weight:700; }
  .selector-fecha-cadete input { min-height:44px; box-sizing:border-box; border:1px solid var(--op-border-strong); border-radius:var(--op-r-sm); background:var(--op-surface-2); color:var(--op-text); padding:0 10px; font:inherit; color-scheme:dark; }
  .form-tarea-entrega { margin:0 0 16px; }
  .form-fecha-label { display:block; margin:8px 0 4px; font-size:13px; color:var(--op-text-dim); }
  .tarea-toggle, .tarea-cerrar { cursor:pointer; font:inherit; }
  .tarea-toggle { border:0; border-radius:var(--op-r-sm); background:var(--op-accent); color:#fff; font-weight:700; min-height:44px; padding:0 16px; transition:background-color var(--op-dur) var(--op-ease), transform var(--op-dur) var(--op-ease), box-shadow var(--op-dur) var(--op-ease); }
  .tarea-toggle:hover { background:var(--op-accent-hover); transform:translateY(-1px); box-shadow:0 4px 10px rgba(213,47,39,.35); }
  .tarea-toggle:active { background:var(--op-accent-press); transform:translateY(0); }
  .tarea-cerrar { border:0; background:transparent; color:var(--op-text-dim); font-size:20px; line-height:1; padding:4px 8px; margin:0 0 8px; }
  .tarea-cerrar:hover, .tarea-cerrar:focus-visible { color:var(--op-text); }
  .nota-campos { display:grid; gap:8px; grid-template-columns:1fr; margin-top:8px; }
  .nota-campos[hidden] { display:none; }
  .nota-campos input { box-sizing:border-box; width:100%; min-height:44px; border:1px solid var(--op-border-strong); border-radius:var(--op-r-sm); background:var(--op-surface-2); color:var(--op-text); padding:0 10px; font-size:16px; font-family:inherit; }
  .nota-campos input::placeholder { color:var(--op-text-dim); }
  .tarea-direccion-wrap { position:relative; min-width:0; }
  .tarea-direccion-sugerencias { position:absolute; z-index:50; top:calc(100% + 4px); left:0; right:0; max-height:180px; overflow-y:auto; margin:0; padding:0; list-style:none; border:1px solid var(--op-border-strong); border-radius:var(--op-r-sm); background:var(--op-surface-2); box-shadow:0 8px 18px rgba(0,0,0,.28); }
  .tarea-direccion-sugerencias[hidden] { display:none; }
  .tarea-direccion-sugerencias button { display:block; width:100%; min-height:44px; padding:8px 10px; border:0; border-radius:0; border-bottom:1px solid var(--op-border); background:var(--op-surface-2); color:var(--op-text); text-align:left; font-weight:400; }
  .tarea-direccion-sugerencias li:last-child button { border-bottom:0; }
  .tarea-direccion-sugerencias button:hover, .tarea-direccion-sugerencias button:focus-visible { background:var(--op-surface-3); outline:0; }
  .nota-campos button { border:0; border-radius:var(--op-r-sm); background:var(--op-accent); color:#fff; cursor:pointer; font:inherit; font-weight:700; min-height:44px; padding:0 14px; transition:background-color var(--op-dur) var(--op-ease), transform var(--op-dur) var(--op-ease), box-shadow var(--op-dur) var(--op-ease); }
  .nota-campos button:hover { background:var(--op-accent-hover); transform:translateY(-1px); box-shadow:0 4px 10px rgba(213,47,39,.35); }
  .nota-campos button:active { background:var(--op-accent-press); transform:translateY(0); }
  .nota-derivar-vlad-label { display:flex; align-items:center; gap:6px; color:var(--op-text); font-size:14px; }
  .nota-derivar-vlad-label input { width:auto; min-height:0; border:0; background:none; padding:0; border-radius:0; }
  .pedidos-hoy h2 { font-size:var(--op-fs-title); }
  .proximos-dias { margin-top:24px; }
  .proximos-dia { margin-bottom:8px; }
  .proximos-dia h3 { margin:0 0 8px; color:var(--op-text-dim); font-size:var(--op-fs-small); font-weight:700; text-transform:capitalize; }
  .pedido-hoy { display:flex; flex-direction:column; gap:12px; padding:16px; margin-bottom:12px; background:var(--op-surface); border:1px solid var(--op-border-strong); border-radius:var(--op-r-md); box-shadow:0 1px 2px rgba(0,0,0,.4), 0 12px 28px -8px rgba(0,0,0,.55); }
  .pedido-hoy-detalle { font-size:var(--op-fs-body); line-height:1.55; overflow-wrap:anywhere; word-break:break-word; }
  .direccion-entrega { font-weight:600; }
  .observacion-cadete { color:var(--op-warning); }
  .punto-encuentro { margin:0 0 16px; padding:14px 16px; background:var(--op-surface); border:1px solid var(--op-border-strong); border-radius:var(--op-r-md); }
  .punto-encuentro h2 { margin:0 0 10px; font-size:var(--op-fs-body); }
  .punto-encuentro-fila { display:flex; align-items:center; justify-content:space-between; gap:12px; }
  .punto-encuentro-direccion { min-width:0; flex:1 1 auto; font-weight:700; overflow-wrap:anywhere; }
  .punto-encuentro-direccion small { display:block; margin-top:2px; color:var(--op-text-dim); font-weight:400; font-size:var(--op-fs-micro); }
  .punto-encuentro .btn-direcciones { flex:0 0 auto; min-height:44px; padding:0 18px; border:0; border-radius:var(--op-r-sm); background:var(--op-accent); color:#fff; font:inherit; font-weight:700; cursor:pointer; }
  .punto-encuentro-vacio { margin:0; color:var(--op-text-dim); }
  .punto-encuentro-toggle { margin-top:10px; min-height:40px; padding:0 12px; border:1px solid var(--op-border-strong); border-radius:var(--op-r-sm); background:var(--op-surface-2); color:var(--op-text); font:inherit; font-weight:700; cursor:pointer; }
  .punto-encuentro-form { display:grid; gap:8px; margin-top:10px; }
  .punto-encuentro-form[hidden] { display:none; }
  .punto-encuentro-form input { width:100%; box-sizing:border-box; min-height:44px; padding:0 12px; border:1px solid var(--op-border-strong); border-radius:var(--op-r-sm); background:var(--op-surface-2); color:var(--op-text); font:inherit; }
  .punto-encuentro-acciones { display:flex; gap:8px; justify-content:flex-end; }
  .punto-encuentro-acciones button { min-height:40px; padding:0 14px; border-radius:var(--op-r-sm); border:1px solid var(--op-border-strong); background:var(--op-surface-2); color:var(--op-text); font:inherit; font-weight:700; cursor:pointer; }
  .punto-encuentro-acciones button[type=submit] { background:var(--op-accent); border:0; color:#fff; }
  .leyenda-visto { color:var(--op-success); font-weight:700; }
  .total-cadete { font-weight:700; font-size:16px; }
  .pedido-acciones { display:flex; flex-wrap:wrap; gap:8px; }
  .pedido-acciones > * { flex:1 1 120px; box-sizing:border-box; min-height:48px; font-size:15px; border-radius:var(--op-r-sm); font-weight:700; cursor:pointer; transition:background-color var(--op-dur) var(--op-ease), transform var(--op-dur) var(--op-ease), box-shadow var(--op-dur) var(--op-ease); }
  .btn-direcciones, .btn-editar-entrega, .btn-derivar-vlad, .btn-agregar-direccion-cadete { border:1px solid var(--op-border-strong); background:var(--op-surface-2); color:var(--op-text); }
  .btn-visto, .btn-recibo-nota { border:1px solid var(--op-border-strong); background:var(--op-surface-2); color:var(--op-text); }
  .btn-recibo-nota:hover { background:var(--op-surface-3); }
  /* Visto queda verde y fijo: una vez marcado no se puede desmarcar. */
  .btn-visto.visto, .btn-visto.visto:disabled { border:0; background:#16a34a; color:#fff; opacity:1; cursor:default; }
  .btn-direcciones:hover, .btn-editar-entrega:hover, .btn-derivar-vlad:hover, .btn-agregar-direccion-cadete:hover { background:var(--op-surface-3); }
  .btn-enviar-recibo, .btn-completar-tarea { border:0; background:var(--op-accent); color:#fff; }
  .btn-enviar-recibo:hover, .btn-completar-tarea:hover { background:var(--op-accent-hover); transform:translateY(-1px); box-shadow:0 4px 10px rgba(213,47,39,.35); }
  .btn-enviar-recibo:active, .btn-completar-tarea:active { background:var(--op-accent-press); transform:translateY(0); }
  @media (max-width: 700px) {
    .pedido-acciones { display:grid; grid-template-columns:repeat(2, minmax(0, 1fr)); }
    .pedido-acciones > * { min-width:0; }
    .pedido-acciones .btn-whatsapp-cliente { grid-column:1 / -1; }
  }
  .btn-enviar-recibo:disabled, .btn-recibo-nota:disabled { opacity:.55; cursor:not-allowed; }
  .btn-whatsapp-cliente { display:flex; align-items:center; justify-content:center; border:1px solid var(--op-success-border); background:var(--op-success-bg); color:var(--op-success); text-decoration:none; text-align:center; }
  .btn-whatsapp-cliente:hover { background:var(--op-surface-3); }
  .vacio { color:var(--op-text-dim); text-align:center; padding:48px 12px; }
  .modal-series { position:fixed; inset:0; z-index:30; background:rgba(0,0,0,.7); display:flex; align-items:center; justify-content:center; padding:16px; }
  .modal-series[hidden] { display:none; }
  .modal-series-contenido { width:100%; max-width:420px; background:var(--op-surface); border:1px solid var(--op-border-strong); border-radius:var(--op-r-md); padding:20px; box-shadow:0 1px 2px rgba(0,0,0,.4), 0 12px 28px -8px rgba(0,0,0,.55); }
  .modal-series h2 { font-size:var(--op-fs-title); margin:0 0 8px; }
  .modal-series p { color:var(--op-text-dim); font-size:var(--op-fs-small); }
  .modal-direccion-cadete { position:fixed; inset:0; z-index:30; background:rgba(0,0,0,.7); display:flex; align-items:center; justify-content:center; padding:16px; }
  .modal-direccion-cadete[hidden] { display:none; }
  .modal-direccion-cadete-contenido { width:100%; max-width:420px; background:var(--op-surface); border:1px solid var(--op-border-strong); border-radius:var(--op-r-md); padding:20px; box-sizing:border-box; box-shadow:0 1px 2px rgba(0,0,0,.4), 0 12px 28px -8px rgba(0,0,0,.55); }
  .modal-direccion-cadete h2 { font-size:var(--op-fs-title); margin:0 0 12px; }
  .modal-direccion-cadete input { box-sizing:border-box; width:100%; min-height:42px; border:1px solid var(--op-border-strong); border-radius:var(--op-r-sm); padding:0 10px; background:var(--op-input-bg); color:var(--op-text); font:inherit; }
  .modal-direccion-cadete .direccion-acciones { display:flex; gap:8px; margin-top:14px; }
  .piso-depto-fila { display:flex; gap:8px; margin-top:8px; }
  .piso-depto-fila[hidden] { display:none; }
  .piso-depto-fila input { flex:1; min-width:0; }
  .piso-depto { color:var(--op-text); font-weight:700; }
  .modal-direccion-cadete .direccion-acciones button { flex:1; min-height:44px; border-radius:var(--op-r-sm); font-weight:700; cursor:pointer; }
  .modal-recibo-manual { position:fixed; inset:0; z-index:30; background:rgba(0,0,0,.7); display:flex; align-items:center; justify-content:center; padding:20px; }
  .modal-recibo-manual[hidden] { display:none; }
  .modal-recibo-manual-contenido { position:relative; width:min(520px,100%); max-height:90vh; overflow-y:auto; background:var(--op-surface); border:1px solid var(--op-border-strong); border-radius:var(--op-r-md); padding:20px; box-sizing:border-box; box-shadow:0 1px 2px rgba(0,0,0,.4), 0 12px 28px -8px rgba(0,0,0,.55); }
  .modal-recibo-manual-cerrar { position:absolute; top:10px; right:10px; border:0; background:transparent; color:var(--op-text-dim); font-size:20px; line-height:1; cursor:pointer; padding:6px; min-width:32px; min-height:32px; }
  .modal-recibo-manual-cerrar:hover, .modal-recibo-manual-cerrar:focus-visible { color:var(--op-text); }
  .modal-recibo-manual h2 { color:var(--op-text); font-size:var(--op-fs-title); margin:0 0 12px; }
  .modal-recibo-manual label { display:block; color:var(--op-text-dim); font-size:var(--op-fs-small); margin:10px 0 4px; }
  .modal-recibo-manual input { box-sizing:border-box; width:100%; min-height:42px; border:1px solid var(--op-border-strong); border-radius:var(--op-r-sm); padding:0 10px; background:var(--op-input-bg); color:var(--op-text); font:inherit; }
  .recibo-manual-buscador { position:relative; }
  .recibo-manual-sugerencias { position:absolute; z-index:1; top:100%; left:0; right:0; margin:2px 0 0; padding:4px; list-style:none; background:var(--op-surface); border:1px solid var(--op-border-strong); border-radius:var(--op-r-sm); max-height:200px; overflow-y:auto; }
  .recibo-manual-sugerencias[hidden] { display:none; }
  .recibo-manual-sugerencias li { padding:8px; border-radius:var(--op-r-sm); cursor:pointer; color:var(--op-text); font-size:var(--op-fs-small); }
  .recibo-manual-sugerencias li:hover { background:var(--op-surface-2); }
  .recibo-manual-items { list-style:none; margin:10px 0; padding:0; }
  .recibo-manual-items li { display:flex; align-items:center; gap:8px; padding:6px 0; border-bottom:1px solid var(--op-border-strong); }
  .recibo-manual-items li span { flex:1; color:var(--op-text); font-size:var(--op-fs-small); }
  .recibo-manual-items li input { width:100px; min-height:36px; }
  .recibo-manual-items li button { border:0; background:transparent; color:var(--op-text-dim); font-size:18px; cursor:pointer; }
  .recibo-manual-total { color:var(--op-text); font-weight:600; margin:10px 0; }
  .series-fotos { display:flex; flex-wrap:wrap; gap:8px; margin:12px 0; }
  .serie-foto { position:relative; width:88px; height:88px; }
  .serie-foto img { width:100%; height:100%; object-fit:cover; border-radius:var(--op-r-sm); }
  .serie-foto button { position:absolute; top:-6px; right:-6px; width:24px; height:24px; border-radius:50%; border:0; background:var(--op-accent); color:#fff; font-weight:700; cursor:pointer; }
  .series-acciones { display:flex; flex-direction:column; gap:8px; margin-top:12px; }
  .series-acciones button { min-height:48px; border-radius:var(--op-r-sm); font-weight:700; cursor:pointer; border:1px solid var(--op-border-strong); background:var(--op-surface-2); color:var(--op-text); transition:background-color var(--op-dur) var(--op-ease); }
  .series-acciones button:hover { background:var(--op-surface-3); }
  #series-enviar { border:0; background:var(--op-accent); color:#fff; transition:background-color var(--op-dur) var(--op-ease), transform var(--op-dur) var(--op-ease), box-shadow var(--op-dur) var(--op-ease); }
  #series-enviar:hover { background:var(--op-accent-hover); transform:translateY(-1px); box-shadow:0 4px 10px rgba(213,47,39,.35); }
  #series-enviar:active { background:var(--op-accent-press); transform:translateY(0); }
  button, a[class*="btn"] { cursor:pointer; }
  button:focus-visible, a[class*="btn"]:focus-visible { outline:2px solid var(--op-accent); outline-offset:2px; }
  @media (prefers-reduced-motion: reduce) { *, *::before, *::after { transition:none !important; animation:none !important; } }
</style>
"""

_ADMIN_CLIENTES_PWA_HEAD = """
<script src="/fechas.js" defer></script>
<link rel="stylesheet" href="/admin-dialogos.css?v=3">
<script src="/admin-dialogos.js?v=2"></script>
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="manifest" href="/admin-clientes.webmanifest">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<meta name="theme-color" content="#111318">
"""

_CADETE_PWA_HEAD = """
<script src="/fechas.js" defer></script>
<link rel="stylesheet" href="/admin-dialogos.css?v=3">
<script src="/admin-dialogos.js?v=2"></script>
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="manifest" href="/admin-cadete.webmanifest">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<meta name="theme-color" content="#111318">
"""

_ADMIN_CLIENTES_PWA_SCRIPT = """
<script>
if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}
</script>
"""


# Alta de cliente desde /admin/clientes/lista: panel flotante (<dialog>) que
# llama a POST /admin/clientes/nuevo. Strings planos, no f-strings.
_ALTA_CLIENTE_ESTILO = _leer_ui("alta_cliente.css.html")
_ALTA_CLIENTE_HTML = """<dialog class="alta-cliente" id="alta-cliente" aria-labelledby="alta-cliente-titulo">
  <div class="alta-cliente-cabecera">
    <div><p class="alta-cliente-eyebrow">Clientes</p><h2 id="alta-cliente-titulo">Nuevo cliente<span>.</span></h2></div>
    <button class="alta-cliente-cerrar" id="alta-cliente-cerrar" type="button" aria-label="Cerrar">&#x2715;</button>
  </div>
  <form id="alta-cliente-form" novalidate>
    <p class="alta-cliente-intro">Se crea la cuenta con una contraseña temporal y le llega por mail. Al entrar por primera vez la tiene que cambiar.</p>
    <div class="alta-cliente-grilla">
      <div class="alta-campo"><label for="alta-nombre">Nombre</label><input id="alta-nombre" name="nombre" autocomplete="off" maxlength="80" required></div>
      <div class="alta-campo"><label for="alta-apellido">Apellido</label><input id="alta-apellido" name="apellido" autocomplete="off" maxlength="80" required></div>
      <div class="alta-campo alta-campo-ancho"><label for="alta-email">Email</label><input id="alta-email" name="email" type="email" inputmode="email" autocomplete="off" autocapitalize="off" spellcheck="false" maxlength="200" required></div>
      <div class="alta-campo"><label for="alta-celular">Celular</label><input id="alta-celular" name="celular" type="tel" inputmode="numeric" autocomplete="off" placeholder="351 123 4567" maxlength="30" required></div>
      <div class="alta-campo"><label for="alta-provincia">Provincia</label><select id="alta-provincia" name="provincia" required>OPCIONES</select></div>
      <p class="alta-cliente-separador">Domicilio <small>(opcional)</small></p>
      <div class="alta-campo alta-campo-ancho"><label for="alta-direccion">Dirección</label><div class="tarea-direccion-wrap"><input id="alta-direccion" name="direccion" autocomplete="off" placeholder="Ej.: Av. Colón 123, Córdoba" maxlength="500"><ul id="alta-direccion-sugerencias" class="tarea-direccion-sugerencias" role="listbox" aria-label="Sugerencias de dirección" hidden></ul></div></div>
      <div class="alta-campo"><label for="alta-piso">Piso <small>(opcional)</small></label><input id="alta-piso" name="piso" autocomplete="off" maxlength="20"></div>
      <div class="alta-campo"><label for="alta-depto">Depto <small>(opcional)</small></label><input id="alta-depto" name="depto" autocomplete="off" maxlength="20"></div>
    </div>
    <p class="alta-cliente-error" id="alta-cliente-error" role="alert" hidden></p>
    <div class="alta-cliente-acciones">
      <button class="alta-cliente-secundario" id="alta-cliente-cancelar" type="button">Cancelar</button>
      <button class="alta-cliente-primario" id="alta-cliente-crear" type="submit">Crear y enviar mail</button>
    </div>
  </form>
  <div class="alta-cliente-exito" id="alta-cliente-exito" hidden aria-live="polite">
    <span class="alta-cliente-exito-marca" aria-hidden="true">&#x2713;</span>
    <h3 id="alta-cliente-exito-titulo">Cliente creado</h3>
    <p id="alta-cliente-exito-texto"></p>
    <div class="alta-cliente-clave" id="alta-cliente-clave" hidden><code id="alta-cliente-clave-valor"></code><button class="alta-cliente-secundario" id="alta-cliente-copiar" type="button">Copiar</button></div>
    <div class="alta-cliente-acciones">
      <button class="alta-cliente-secundario" id="alta-cliente-otro" type="button">Cargar otro</button>
      <button class="alta-cliente-primario" id="alta-cliente-listo" type="button">Listo</button>
    </div>
  </div>
</dialog>""".replace("OPCIONES", '<option>Buenos Aires</option><option>Catamarca</option><option>Chaco</option><option>Chubut</option><option>Ciudad Autónoma de Buenos Aires</option><option selected>Córdoba</option><option>Corrientes</option><option>Entre Ríos</option><option>Formosa</option><option>Jujuy</option><option>La Pampa</option><option>La Rioja</option><option>Mendoza</option><option>Misiones</option><option>Neuquén</option><option>Río Negro</option><option>Salta</option><option>San Juan</option><option>San Luis</option><option>Santa Cruz</option><option>Santa Fe</option><option>Santiago del Estero</option><option>Tierra del Fuego</option><option>Tucumán</option>')
_ALTA_CLIENTE_JS = """
(() => {
  const dialogo = document.getElementById("alta-cliente");
  const form = document.getElementById("alta-cliente-form");
  const error = document.getElementById("alta-cliente-error");
  const crear = document.getElementById("alta-cliente-crear");
  const exito = document.getElementById("alta-cliente-exito");
  let huboAlta = false;
  const mostrarError = (texto) => { error.textContent = texto; error.hidden = !texto; };
  const reiniciar = () => {
    form.reset(); mostrarError(""); form.hidden = false; exito.hidden = true;
    form.querySelectorAll("[aria-invalid]").forEach((el) => el.removeAttribute("aria-invalid"));
  };
  const abrir = () => { reiniciar(); dialogo.showModal(); document.getElementById("alta-nombre").focus(); };
  const cerrar = () => dialogo.close();
  document.getElementById("btn-nuevo-cliente").addEventListener("click", abrir);
  document.getElementById("alta-cliente-cerrar").addEventListener("click", cerrar);
  document.getElementById("alta-cliente-cancelar").addEventListener("click", cerrar);
  document.getElementById("alta-cliente-listo").addEventListener("click", cerrar);
  document.getElementById("alta-cliente-otro").addEventListener("click", () => { reiniciar(); document.getElementById("alta-nombre").focus(); });
  dialogo.addEventListener("close", () => { if (huboAlta) location.reload(); });
  document.getElementById("alta-cliente-copiar").addEventListener("click", async (ev) => {
    try { await navigator.clipboard.writeText(document.getElementById("alta-cliente-clave-valor").textContent); ev.target.textContent = "Copiada"; } catch {}
  });
  form.addEventListener("input", (ev) => ev.target.removeAttribute("aria-invalid"));
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    mostrarError("");
    const faltantes = [...form.querySelectorAll("[required]")].filter((el) => !el.value.trim() || !el.checkValidity());
    form.querySelectorAll("[aria-invalid]").forEach((el) => el.removeAttribute("aria-invalid"));
    faltantes.forEach((el) => el.setAttribute("aria-invalid", "true"));
    if (faltantes.length) {
      mostrarError(faltantes.some((el) => el.type === "email" && el.value.trim()) ? "Revisá el email: no parece válido." : "Completá los campos marcados.");
      faltantes[0].focus();
      return;
    }
    const datos = Object.fromEntries(new FormData(form).entries());
    for (const k of Object.keys(datos)) { datos[k] = datos[k].trim(); if (!datos[k]) delete datos[k]; }
    crear.disabled = true; crear.textContent = "Creando…";
    let r, respuesta = {};
    try {
      r = await fetch("/admin/clientes/nuevo", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(datos) });
      respuesta = await r.json().catch(() => ({}));
    } catch { r = null; }
    crear.disabled = false; crear.textContent = "Crear y enviar mail";
    if (!r || !r.ok) {
      const detalle = Array.isArray(respuesta.detail) ? "Revisá los datos: hay un campo con un formato inválido." : (respuesta.error || respuesta.detail);
      mostrarError(detalle || "No se pudo crear el cliente. Probá de nuevo.");
      return;
    }
    huboAlta = true;
    const texto = document.getElementById("alta-cliente-exito-texto");
    texto.textContent = "";
    const nombre = document.createElement("b"); nombre.textContent = respuesta.nombre;
    const email = document.createElement("b"); email.textContent = respuesta.email;
    const clave = document.getElementById("alta-cliente-clave");
    if (respuesta.mail_enviado) {
      texto.append("La cuenta de ", nombre, " quedó creada y le mandé el mail con la contraseña temporal a ", email, ".");
      clave.hidden = true;
    } else {
      texto.append("La cuenta de ", nombre, " quedó creada, pero el mail a ", email, " no salió. Pasale esta contraseña temporal a mano:");
      document.getElementById("alta-cliente-clave-valor").textContent = respuesta.password_temporal || "";
      document.getElementById("alta-cliente-copiar").textContent = "Copiar";
      clave.hidden = false;
    }
    document.getElementById("alta-cliente-exito-titulo").textContent = respuesta.mail_enviado ? "Cliente creado" : "Cliente creado, sin mail";
    form.hidden = true; exito.hidden = false;
    document.getElementById("alta-cliente-listo").focus();
  });
})();
"""


_ADMIN_CLIENTES_ESTILO += _leer_ui("operations_editorial.css.html")


@app.get("/admin/clientes", response_class=HTMLResponse)
def admin_clientes(request: Request):
    return _admin_clientes_pagina(request, mostrar_clientes=False)


@app.get("/admin/clientes/lista", response_class=HTMLResponse)
def admin_clientes_lista(request: Request):
    return RedirectResponse("/admin/clientes#clientes", status_code=303)


def _admin_clientes_pagina(request: Request, mostrar_clientes: bool):
    if not _clientes_admin_activo(request):
        return f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<title>Clientes — Ingresar</title>{_ADMIN_CLIENTES_PWA_HEAD}{_ADMIN_CLIENTES_ESTILO}</head><body>
<div class="tarjeta">
  <h1>Panel de clientes</h1>
  <p id="err" class="error" style="display:none"></p>
  <input id="pass" type="password" placeholder="Contraseña" autofocus>
  <button id="btn">Ingresar</button>
</div>
<div class="modal-series" id="modal-series" hidden><div class="modal-series-contenido" role="dialog" aria-modal="true" aria-labelledby="series-titulo"><h2 id="series-titulo">Fotos de números de serie</h2><p>Sacá o seleccioná todas las fotos antes de enviar el recibo.</p><div id="series-fotos" class="series-fotos"></div><div class="series-acciones"><button id="series-agregar" type="button">Agregar foto</button><button id="series-cancelar" type="button">Cancelar</button><button id="series-enviar" type="button">Enviar recibo</button></div></div></div>
<script>
document.getElementById("btn").addEventListener("click", async () => {{
  const r = await fetch("/admin/clientes/login", {{
    method: "POST", headers: {{"Content-Type": "application/json"}},
    body: JSON.stringify({{password: document.getElementById("pass").value}})
  }});
  if (r.ok) {{ location.reload(); return; }}
  const err = document.getElementById("err");
  err.textContent = "Contraseña incorrecta";
  err.style.display = "block";
}});
document.getElementById("pass").addEventListener("keydown", (e) => {{
  if (e.key === "Enter") document.getElementById("btn").click();
}});
</script>
{_ADMIN_CLIENTES_PWA_SCRIPT}
</body></html>"""

    client = get_client()
    filas_clientes = client.table("clientes").select("*").execute().data
    clientes = [
        {
            "id": c.get("id") or "",
            "nombre": f"{c.get('nombre') or ''} {c.get('apellido') or ''}".strip(),
            "celular": c.get("celular") or "",
            "email": c.get("email") or "",
            "provincia": c.get("provincia") or "Sin especificar",
            "fecha": c.get("creado_en") or "",
            "tiene_cuenta": bool(c.get("auth_id")),
            "tipo_cliente": "mayorista" if c.get("tipo_cliente") == "mayorista" else "minorista",
            "direccion": c.get("direccion") or "",
        }
        for c in filas_clientes
    ]
    clientes.sort(key=lambda r: r.get("fecha", ""), reverse=True)
    clientes_por_id = {cliente["id"]: cliente for cliente in clientes}
    fecha_hoy = entregas.ahora_argentina().date().isoformat()
    pedidos = [] if mostrar_clientes else client.table("pedidos").select("*").execute().data
    pedidos = [p for p in pedidos if _activo(p)]
    fecha_historial = request.query_params.get("fecha_pedidos") or fecha_hoy
    try:
        fecha_historial = date.fromisoformat(fecha_historial).isoformat()
    except ValueError:
        fecha_historial = fecha_hoy
    pedidos_hoy = [p for p in pedidos if p.get("fecha_entrega") == fecha_hoy and not p.get("recibo_enviado_en")]
    # Filter in the database: the historical import exceeds PostgREST's
    # default 1,000-row page. Only these two dates are needed by this view.
    tareas = []
    if not mostrar_clientes:
        for fecha_tareas in sorted({fecha_hoy, fecha_historial}):
            tareas.extend(client.table("tareas_entrega").select("*").eq("fecha_entrega", fecha_tareas).execute().data)
        # Más las pendientes de cualquier fecha: una nota atrasada o a futuro
        # no puede quedar invisible solo porque no es de hoy.
        ids_tareas = {t.get("id") for t in tareas}
        tareas.extend(
            t for t in client.table("tareas_entrega").select("*").is_("completada_en", "null").execute().data
            if t.get("id") not in ids_tareas
        )
    tareas = [t for t in tareas if _activo(t)]
    tareas_hoy = [
        t for t in tareas
        if (t.get("fecha_entrega") or "") <= fecha_hoy and not t.get("completada_en")
    ]
    tareas_hoy.sort(key=lambda tarea: (tarea.get("fecha_entrega") or "", int(tarea.get("orden") or 0)))
    tareas_proximas = [
        t for t in tareas
        if (t.get("fecha_entrega") or "") > fecha_hoy and not t.get("completada_en")
    ]
    tareas_proximas.sort(key=lambda tarea: (tarea.get("fecha_entrega") or "", int(tarea.get("orden") or 0)))
    pedidos_historial = [
        pedido for pedido in pedidos
        if pedido.get("fecha_entrega") == fecha_historial
        and (pedido.get("recibo_enviado_en") or fecha_historial != fecha_hoy)
    ]
    tareas_historial = [
        tarea for tarea in tareas
        if tarea.get("fecha_entrega") == fecha_historial
        and (tarea.get("completada_en") or fecha_historial != fecha_hoy)
    ]

    def _descripcion_pedido(pedido):
        detalle = pedido.get("detalle") or []
        if detalle:
            return " | ".join(
                f"{item.get('nombre', '')} x{item.get('cantidad', 0)}"
                f" · Proveedor: {item.get('proveedor') or 'Proveedor no identificado'}"
                for item in detalle
            )
        return " | ".join(pedido.get("productos") or [])

    def _boton_recibo(pedido):
        pedido_id = html.escape(pedido.get("id", ""))
        if not pedido.get("detalle") or pedido.get("total_usd") is None:
            return ('<button class="btn-enviar-recibo" type="button" '
                    f'data-id="{pedido_id}" disabled title="Falta detalle histórico">Enviar recibo</button>')
        return (f'<button class="btn-enviar-recibo" type="button" '
                f'data-id="{pedido_id}">Enviar recibo</button>')

    # Cadetes a los que se puede derivar; sin cuentas todavía, solo Alejo (como siempre).
    opciones_cadete = [(cadetes.slug_de(c), c.get("nombre") or cadetes.nombre_de(cadetes.slug_de(c)))
                       for c in cadetes.activos(client)] or [(CADETE_SLUG, "Alejo")]

    def _control_derivar(entidad_id, tipo, asignado_a):
        entidad_id = html.escape(str(entidad_id))
        if asignado_a:
            return (f'<button class="btn-quitar-derivacion" type="button" data-id="{entidad_id}" data-tipo="{tipo}" '
                    f'data-cadete-nombre="{html.escape(cadetes.nombre_de(asignado_a))}">'
                    f'Derivado a {html.escape(cadetes.nombre_de(asignado_a))}</button>')
        if len(opciones_cadete) == 1:
            slug, nombre = opciones_cadete[0]
            return (f'<button class="btn-derivar-entrega" type="button" data-id="{entidad_id}" data-tipo="{tipo}" '
                    f'data-cadete="{html.escape(slug)}" data-cadete-nombre="{html.escape(nombre)}">Derivar a {html.escape(nombre)}</button>')
        opciones = "".join(f'<option value="{html.escape(slug)}">{html.escape(nombre)}</option>' for slug, nombre in opciones_cadete)
        return (f'<select class="sel-derivar-entrega" data-id="{entidad_id}" data-tipo="{tipo}" aria-label="Derivar a un cadete">'
                f'<option value="" selected disabled>Derivar a…</option>{opciones}</select>')

    def _controles_entrega(pedido):
        pedido_id = html.escape(pedido.get("id", ""))
        fecha = html.escape(pedido.get("fecha_entrega", ""))
        direccion = (pedido.get("direccion_entrega") or "").strip()
        boton_vamos = (
            f'<button class="btn-direcciones" type="button" '
            f'data-maps="https://www.google.com/maps/search/?{html.escape(urlencode({"api": 1, "query": _query_maps(direccion, pedido.get("lat"), pedido.get("lng"))}))}">Vamos</button>'
            if direccion else '<button class="btn-direcciones" type="button" disabled title="Agregá una dirección desde Más opciones">Vamos</button>'
        )
        boton_direcciones = (
            f'<button class="btn-editar-direccion" type="button" data-id="{pedido_id}" data-direccion="{html.escape(direccion)}" '
            f'data-piso="{html.escape(pedido.get("piso_entrega") or "")}" data-depto="{html.escape(pedido.get("depto_entrega") or "")}">Editar dirección</button>'
            if direccion else f'<button class="btn-agregar-direccion" type="button" data-id="{pedido_id}">Agregar dirección</button>'
        )
        cliente = clientes_por_id.get(pedido.get("cliente_id"), {})
        whatsapp = _link_whatsapp_cliente(cliente.get("celular"))
        boton_whatsapp = (f'<a class="btn-whatsapp-cliente" href="{html.escape(whatsapp)}" '
                          'target="_blank" rel="noopener noreferrer">WhatsApp</a>' if whatsapp else '')
        return (
            '<div class="pedido-acciones">'
            f'{_boton_recibo(pedido)}{boton_vamos}{boton_whatsapp}'
            '<details class="entrega-mas"><summary>Más opciones</summary><div class="entrega-menu">'
            f'{boton_direcciones}'
            f'<button class="btn-editar-entrega" type="button" data-id="{pedido_id}" data-fecha="{fecha}" data-tipo="pedido">Editar fecha</button>'
            f'{_control_derivar(pedido_id, "pedido", pedido.get("asignado_a"))}'
            f'<button class="btn-eliminar-entrega" type="button" data-id="{pedido_id}">Eliminar entrega</button>'
            '</div></details></div>'
        )

    def _acciones_tarea(tarea):
        tarea_id = html.escape(tarea.get("id", ""))
        fecha = html.escape(tarea.get("fecha_entrega", ""))
        direccion = (tarea.get("direccion") or "").strip()
        boton_direcciones = (
            f'<button class="btn-direcciones" type="button" '
            f'data-maps="https://www.google.com/maps/search/?{html.escape(urlencode({"api": 1, "query": direccion}))}">Vamos</button>'
            f'<button class="btn-editar-direccion-tarea" type="button" data-id="{tarea_id}" data-direccion="{html.escape(direccion)}">Editar dirección</button>'
            if direccion else f'<button class="btn-agregar-direccion-tarea" type="button" data-id="{tarea_id}">Agregar dirección</button>'
        )
        return (
            '<div class="pedido-acciones">'
            f'{boton_direcciones}'
            f'<button class="btn-completar-tarea" type="button" data-id="{tarea_id}">Completado</button>'
            f'<button class="btn-editar-tarea" type="button" data-id="{tarea_id}" data-fecha="{fecha}" data-tipo="tarea">Editar fecha</button>'
            f'<button class="btn-editar-texto-tarea" type="button" data-id="{tarea_id}" '
            f'data-titulo="{html.escape(tarea.get("titulo") or "")}" data-nota="{html.escape(tarea.get("nota") or "")}">Editar tarea</button>'
            f'{_control_derivar(tarea_id, "tarea", tarea.get("asignado_a"))}'
            f'<button class="btn-eliminar-tarea" type="button" data-id="{tarea_id}">Eliminar tarea</button>'
            '</div>'
        )

    def _etiqueta_fecha_tarea(tarea):
        fecha = tarea.get("fecha_entrega") or ""
        if not fecha or fecha == fecha_hoy:
            return ""
        prefijo = "Atrasada" if fecha < fecha_hoy else "Para el"
        return f'<br><span class="estado-recibo">{prefijo} {html.escape("/".join(reversed(fecha.split("-"))))}</span>'

    def _tarjeta_tarea(tarea, arrastrable=True):
        tarea_id = html.escape(tarea.get("id", ""))
        nombre_cliente = tarea.get("cliente_nombre") or clientes_por_id.get(tarea.get("cliente_id"), {}).get("nombre", "")
        detalle_cliente = f'<br><span>Cliente: {html.escape(nombre_cliente)}</span>' if nombre_cliente else ""
        return (
            (f'<div class="pedido-hoy" data-tipo-entrega="tarea" data-entrega-id="{tarea_id}"><button class="arrastrar-entrega" draggable="true" type="button" aria-label="Arrastrar tarea">≡</button><div class="pedido-hoy-detalle">'
             if arrastrable else f'<div class="pedido-hoy" data-entrega-id="{tarea_id}"><div class="pedido-hoy-detalle">')
            + f'<strong>Tarea: {html.escape(tarea.get("titulo") or "")}{_monto_viaje(tarea)}</strong>'
            f'{_etiqueta_fecha_tarea(tarea)}'
            f'{_html_direccion_entrega(tarea.get("direccion"))}{detalle_cliente}<br><span>{html.escape(tarea.get("nota") or "")}</span>{_leyenda_visto(tarea)}</div>'
            f'{_acciones_tarea(tarea)}</div>'
        )

    def _acciones_recibo_historial(pedido):
        if not pedido.get("recibo_enviado_en"):
            return ""
        pedido_id = html.escape(pedido.get("id", ""))
        ojo = ('<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
               'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M1 12s4-7 11-7 11 7 11 7-4 7-11 7S1 12 1 12Z"/><circle cx="12" cy="12" r="3"/></svg>')
        reenvio = ('<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
                   'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12a9 9 0 0 1-15.5 6.2"/><path d="M3 12A9 9 0 0 1 18.5 5.8"/><path d="M3 17v-5h5"/><path d="M21 7v5h-5"/></svg>')
        tacho = ('<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
                 'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 6h18"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/></svg>')
        return (f'<span class="acciones-recibo"><a class="btn-ver-recibo-pdf" href="/admin/pedidos/{pedido_id}/recibo.pdf" target="_blank" title="Ver PDF" aria-label="Ver PDF del recibo">{ojo}</a>'
                f'<button class="btn-reenviar-recibo" type="button" data-id="{pedido_id}" title="Reenviar recibo" aria-label="Reenviar recibo">{reenvio}</button>'
                f'<button class="btn-eliminar-historial" type="button" data-id="{pedido_id}" title="Eliminar del historial" aria-label="Eliminar del historial">{tacho}</button></span>')

    def _linea_piso_depto(pedido):
        aclaracion = _aclaracion_piso_depto(pedido)
        return f'<br><span class="piso-depto">{html.escape(aclaracion)}</span>' if aclaracion else ""

    cotizacion_entregas = _cargar_cotizacion_catalogo()

    def _productos_entrega(pedido):
        filas = []
        for item in pedido.get("detalle") or []:
            nombre = html.escape(item.get("nombre") or "Producto")
            color = f" · {html.escape(item['color'])}" if item.get("color") else ""
            proveedor = html.escape(item.get("proveedor") or "Proveedor no identificado")
            filas.append(f'<li><span>{nombre}{color} × {html.escape(str(item.get("cantidad") or 0))}</span>'
                         f'<span>{pagos_entrega.formatear(item.get("usd_subtotal") or 0)}</span><small>Proveedor: {proveedor}</small></li>')
        if not filas:
            filas = [f'<li><span>{html.escape(nombre)}</span></li>' for nombre in pedido.get("productos") or []]
        # Cada descuento va como renglón propio, y el total ya descontado al final.
        descuentos = descuentos_pedido(pedido)
        for rotulo, monto in descuentos:
            filas.append(f'<li class="entrega-descuento"><span>{html.escape(rotulo)}</span>'
                         f'<span>−{pagos_entrega.formatear(monto)}</span></li>')
        if descuentos and pedido.get("total_usd") is not None:
            filas.append(f'<li class="entrega-total"><strong>Total con descuentos</strong>'
                         f'<strong>{pagos_entrega.formatear(pedido["total_usd"])}</strong></li>')
        return '<ul class="entrega-productos">' + ''.join(filas) + '</ul>'

    def _tarjeta_pedido(pedido):
        return (
            f'<div class="pedido-hoy" data-pedido-id="{html.escape(pedido.get("id", ""))}" data-tipo-entrega="pedido" data-entrega-id="{html.escape(pedido.get("id", ""))}"><button class="arrastrar-entrega" draggable="true" type="button" aria-label="Arrastrar pedido">≡</button><div class="pedido-hoy-detalle"><strong>{html.escape(clientes_por_id.get(pedido.get("cliente_id"), {}).get("nombre", "Cliente"))}{_monto_viaje_pedido(pedido)}</strong> · '
            f'{html.escape(clientes_por_id.get(pedido.get("cliente_id"), {}).get("celular", "—"))}{_html_direccion_entrega(pedido.get("direccion_entrega"))}{_productos_entrega(pedido)}'
            f'{_linea_piso_depto(pedido)}{_leyenda_visto(pedido)}</div>'
            f'{_controles_entrega(pedido)}{pagos_entrega.resumen_html(pedido.get("total_usd"), cotizacion_entregas)}</div>'
        )

    entregas_pendientes = [
        ("pedido", pedido, pedido.get("orden_entrega")) for pedido in pedidos_hoy
    ] + [
        ("tarea", tarea, tarea.get("orden")) for tarea in tareas_hoy
    ]
    if entregas_pendientes and all(orden is not None for _, _, orden in entregas_pendientes):
        entregas_pendientes.sort(key=lambda entrega: int(entrega[2]))
    def _grupo_entregas(titulo, entregas, vacio):
        tarjetas = "".join(
            _tarjeta_pedido(entrega) if tipo == "pedido" else _tarjeta_tarea(entrega)
            for tipo, entrega, _ in entregas
        ) or f'<p class="vacio">{vacio}</p>'
        return (f'<div class="grupo-entregas"><h3>{titulo} ({len(entregas)})</h3>'
                f'<div class="grupo-entregas-lista">{tarjetas}</div></div>')

    def _slugs_de_cadetes(filas):
        """Slugs con entregas, en orden alfabético por nombre (hoy casi siempre uno)."""
        return sorted({f.get("asignado_a") for f in filas if f.get("asignado_a")}, key=lambda x: cadetes.nombre_de(x).lower())

    pedidos_hoy_html = _grupo_entregas(
        "Mis entregas", [e for e in entregas_pendientes if not e[1].get("asignado_a")],
        "No tenés entregas pendientes para hoy.",
    )
    for slug_cadete in dict.fromkeys([slug for slug, _ in opciones_cadete] + _slugs_de_cadetes(e[1] for e in entregas_pendientes)):
        nombre_cadete = cadetes.nombre_de(slug_cadete)
        pedidos_hoy_html += _grupo_entregas(
            f"Entregas de {nombre_cadete}", [e for e in entregas_pendientes if e[1].get("asignado_a") == slug_cadete],
            f"{nombre_cadete} no tiene entregas pendientes para hoy.",
        )
    if pedidos_historial or tareas_historial:
        def _pedido_historial_html(pedido):
            cliente_pedido = clientes_por_id.get(pedido.get("cliente_id"), {})
            nombre_cliente = (
                f"{cliente_pedido.get('nombre', '')} {cliente_pedido.get('apellido', '')}".strip()
                or "Cliente"
            )
            descripcion = _descripcion_pedido(pedido)
            busqueda = html.escape(f"{nombre_cliente} {descripcion}".lower())
            if pedido.get("recibo_enviado_en"):
                estado = "Recibo enviado originalmente: " + html.escape(pedido.get("recibo_emitido_en") or pedido.get("recibo_enviado_en", ""))
                acciones = _acciones_recibo_historial(pedido)
            else:
                estado = "Pendiente de recibo" if pedido.get("detalle") and pedido.get("total_usd") is not None else "Sin detalle histórico"
                acciones = _controles_entrega(pedido)
            observaciones = (pedido.get("observaciones_cadete") or "").strip()
            detalle_obs = (
                f'<br><span class="observacion-cadete">Observaciones: {html.escape(observaciones)}</span>'
                if observaciones else ""
            )
            return (
                f'<div class="pedido-historico" data-busqueda-historial="{busqueda}"><strong>{html.escape(nombre_cliente)}</strong>'
                f'{_productos_entrega(pedido) if pedido.get("detalle") else " · " + html.escape(descripcion) + " · U$D " + _formatear_entero_ar(pedido.get("total_usd")) + "<br>"}<span class="estado-recibo">'
                f'{estado}</span>{detalle_obs}{_leyenda_visto(pedido)}{acciones}'
                f'{pagos_entrega.resumen_html(pedido.get("total_usd"), cotizacion_entregas) if not pedido.get("recibo_enviado_en") else ""}'
                f'{"".join("<p>" + html.escape(linea) + "</p>" for linea in pagos_entrega.lineas_recibo(pedido))}</div>'
            )

        def _tarea_historial_html(tarea):
            importada = tarjeta_importada(tarea)
            if importada is not None:
                return importada
            nombre_cliente = tarea.get("cliente_nombre") or clientes_por_id.get(tarea.get("cliente_id"), {}).get("nombre", "")
            titulo = tarea.get("titulo") or "Tarea sin título"
            nota = tarea.get("nota") or ""
            tarea_id = html.escape(tarea.get("id", ""))
            busqueda = html.escape(f"{nombre_cliente} {titulo} {nota}".lower())
            detalle_cliente = f" · {html.escape(nombre_cliente)}" if nombre_cliente else ""
            detalle_nota = f" · {html.escape(nota)}" if nota else ""
            tacho = ('<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
                     'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 6h18"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/></svg>')
            if tarea.get("completada_en"):
                estado = f'Completada el {html.escape(tarea.get("completada_en"))}'
                titulo_tarjeta = "Tarea completada"
                acciones = f'<button class="btn-eliminar-historial-tarea" type="button" data-id="{tarea_id}" title="Eliminar del historial" aria-label="Eliminar del historial">{tacho}</button>'
            else:
                estado = "Pendiente"
                titulo_tarjeta = "Tarea"
                acciones = _acciones_tarea(tarea)
            observaciones = (tarea.get("observaciones_cadete") or "").strip()
            detalle_obs = (
                f'<br><span class="observacion-cadete">Observaciones: {html.escape(observaciones)}</span>'
                if observaciones else ""
            )
            return (
                f'<div class="pedido-historico" data-busqueda-historial="{busqueda}"><strong>{titulo_tarjeta}: {html.escape(titulo)}</strong>'
                f'{detalle_cliente}{detalle_nota}<br><span class="estado-recibo">{estado}</span>'
                f'{detalle_obs}{_leyenda_visto(tarea)}{acciones}</div>'
            )

        items_historial = (
            [(pedido, _pedido_historial_html(pedido)) for pedido in pedidos_historial]
            + [(tarea, _tarea_historial_html(tarea)) for tarea in tareas_historial]
        )

        def _grupo_historial(titulo, responsable, items):
            if not items:
                return ""
            return (f'<div class="grupo-entregas" data-responsable="{responsable}"><h3>{titulo} ({len(items)})</h3>'
                    f'<div class="grupo-entregas-lista">{"".join(h for _, h in items)}</div></div>')

        pedidos_historial_html = _grupo_historial(
            "Mis entregas", "admin", [i for i in items_historial if not i[0].get("asignado_a")]
        )
        for slug_cadete in _slugs_de_cadetes(i[0] for i in items_historial):
            pedidos_historial_html += _grupo_historial(
                f"Entregas de {cadetes.nombre_de(slug_cadete)}", slug_cadete,
                [i for i in items_historial if i[0].get("asignado_a") == slug_cadete],
            )
    else:
        pedidos_historial_html = '<p class="vacio">No hay pedidos para esta fecha.</p>'

    clientes_tarea_json = _json_para_script(
        [
            {"id": cliente["id"], "nombre": cliente["nombre"], "direccion": cliente.get("direccion") or ""}
            for cliente in sorted(clientes, key=lambda cliente: cliente["nombre"].casefold())
        ]
    )
    # El formulario de tareas está en cualquier día consultado: si no, cambiar
    # la fecha de consulta hacía desaparecer una tarea a medio cargar.
    form_tarea_html = (
        f'<form id="form-tarea-entrega" class="form-tarea-entrega"><button id="tarea-toggle" class="tarea-toggle" type="button">+ Nueva tarea</button>'
        f'<div id="tarea-campos" class="tarea-campos" hidden><input id="tarea-titulo" required maxlength="200" placeholder="Nueva tarea">'
        f'<label class="form-fecha-label" for="tarea-fecha">Fecha de la tarea</label>'
        f'<input id="tarea-fecha" type="date" required value="{fecha_hoy}" title="Fecha de la tarea">'
        f'<div class="tarea-direccion-wrap"><input id="tarea-cliente-busqueda" required maxlength="200" placeholder="Cliente" autocomplete="off"><input type="hidden" id="tarea-cliente"><ul id="tarea-cliente-sugerencias" class="tarea-direccion-sugerencias" role="listbox" aria-label="Clientes" hidden></ul></div>'
        f'<input id="tarea-nota" maxlength="1000" placeholder="Nota opcional"><div class="tarea-direccion-wrap"><input id="tarea-direccion" maxlength="500" placeholder="Agregar dirección" autocomplete="street-address"><ul id="tarea-direccion-sugerencias" class="tarea-direccion-sugerencias" role="listbox" aria-label="Sugerencias de dirección" hidden></ul></div>'
        + (
            f'<label class="tarea-enviar-alejo"><input type="checkbox" id="tarea-enviar-alejo"> Enviar a {html.escape(opciones_cadete[0][1])}</label>'
            if len(opciones_cadete) == 1 else
            '<select id="tarea-cadete" aria-label="Asignar la tarea a"><option value="">Para mí</option>'
            + "".join(f'<option value="{html.escape(slug)}">{html.escape(nombre)}</option>' for slug, nombre in opciones_cadete)
            + '</select>'
        )
        + f'<button type="submit">Agregar tarea</button></div></form>'
    )
    def _grupo_proximas(titulo, items):
        if not items:
            return ""
        return (f'<div class="grupo-entregas"><h3>{titulo} ({len(items)})</h3>'
                f'<div class="grupo-entregas-lista">{"".join(_tarjeta_tarea(t, arrastrable=False) for t in items)}</div></div>')

    proximas_html = (
        '<section class="pedidos-hoy"><div class="pedidos-hoy-header"><h2>Próximas tareas</h2></div>'
        + _grupo_proximas("Mías", [t for t in tareas_proximas if not t.get("asignado_a")])
        + "".join(
            _grupo_proximas(f"De {cadetes.nombre_de(slug_cadete)}", [t for t in tareas_proximas if t.get("asignado_a") == slug_cadete])
            for slug_cadete in _slugs_de_cadetes(tareas_proximas)
        )
        + '</section>'
        if tareas_proximas else ""
    )
    titulo_seccion_tareas = (
        f'Pedidos pendientes para hoy ({len(pedidos_hoy) + len(tareas_hoy)})'
        if fecha_historial == fecha_hoy else "Nueva tarea"
    )
    pendientes_hoy_seccion_html = (
        f'<section class="pedidos-hoy"><div class="pedidos-hoy-header"><h2>{titulo_seccion_tareas}</h2>'
        f'<button id="tarea-cerrar" class="tarea-cerrar" type="button" hidden aria-label="Cerrar formulario de tarea" title="Cerrar">✕</button></div>'
        f'{form_tarea_html}'
        f'{pedidos_hoy_html if fecha_historial == fecha_hoy else ""}</section>'
        f'{proximas_html if fecha_historial == fecha_hoy else ""}'
    )

    if not mostrar_clientes:
        saldo_resumen_html = ""
        for slug_saldo, nombre_saldo in opciones_cadete:
            resumen_saldo = saldo_cadete.resumen(saldo_cadete.listar(client, slug_saldo))
            saldo_resumen_html += (
                f'<a class="saldo-cadete-resumen" href="/admin/cadete/saldo?cadete={quote(slug_saldo, safe="")}"><span>Movimientos de {html.escape(nombre_saldo)}: '
                f'<strong>{resumen_saldo["movimientos_pendientes"]}</strong> sin pagar '
                f'({resumen_saldo["movimientos_total"]} en total)</span><span>'
                f'{"Saldo a favor" if resumen_saldo["saldo_pendiente"] < 0 else "Saldo a pagar"}: '
                f'<strong>$ {_formatear_entero_ar(abs(resumen_saldo["saldo_pendiente"]))}</strong></span></a>'
            )
        return f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<title>Administración — The Tech Room Arg.</title>{_ADMIN_CLIENTES_PWA_HEAD}{_ADMIN_CLIENTES_ESTILO}{_CONFIRMAR_COMPLETADO_ESTILO}{_leer_ui("entregas_pago.css.html")}{_leer_ui("admin_secciones.css.html")}{_leer_ui("admin_canjes.css.html")}</head><body class="admin-entregas">
<div class="panel">
  <div class="panel-header">
    <h1>Administración</h1>
    <div class="panel-header-acciones"><button id="salir" type="button">Cerrar sesión</button></div>
  </div>
  {_leer_ui("admin_secciones.html")}
  <div id="admin-seccion-pedidos">
  <div class="admin-seccion-cabecera"><h2>Pedidos y recibos</h2><button id="btn-notificaciones-admin" class="btn-clientes" type="button" hidden>Activar notificaciones</button></div>
  {saldo_resumen_html}
  {_punto_encuentro_html(_punto_encuentro(client, fecha_hoy), fecha_hoy, "Punto de encuentro con " + (opciones_cadete[0][1] if len(opciones_cadete) == 1 else "los cadetes"))}
  <section class="historial-pedidos"><h2>Historial de pedidos</h2><input id="filtro-historial-pedidos" type="search" placeholder="Buscar por cliente o producto"><label for="fecha-historial-pedidos">Fecha de consulta</label><input id="fecha-historial-pedidos" type="date" value="{fecha_historial}">{pedidos_historial_html}</section>
  {pendientes_hoy_seccion_html}
  </div>
<section id="admin-seccion-clientes" hidden>{_admin_clientes_pagina(request, True)}</section>
</div>
{_leer_ui("admin_secciones.js.html")}
{_leer_ui("admin_canjes.js.html")}
{_CONFIRMAR_COMPLETADO_HTML}
{_leer_ui("entregas_pago.html")}
{_leer_ui("entregas_pago.js.html")}
<div class="modal-direccion" id="modal-direccion" hidden><div class="modal-direccion-contenido" role="dialog" aria-modal="true" aria-labelledby="direccion-titulo"><h2 id="direccion-titulo">Dirección de entrega</h2><div class="tarea-direccion-wrap"><input id="direccion-entrega-admin" type="text" maxlength="500" placeholder="Ej.: Av. Colón 123, Córdoba" autocomplete="off"><ul id="direccion-entrega-admin-sugerencias" class="tarea-direccion-sugerencias" role="listbox" aria-label="Sugerencias de dirección" hidden></ul></div><div class="piso-depto-fila" id="piso-depto-admin"><input id="piso-entrega-admin" type="text" maxlength="20" placeholder="Piso (opcional)" aria-label="Piso"><input id="depto-entrega-admin" type="text" maxlength="20" placeholder="Depto (opcional)" aria-label="Departamento"></div><div class="direccion-acciones"><button id="direccion-cancelar" type="button">Cancelar</button><button id="direccion-guardar" type="button">Guardar dirección</button></div></div></div>
<div class="modal-fecha-entrega" id="modal-fecha-entrega" hidden><div class="modal-fecha-contenido" role="dialog" aria-modal="true" aria-labelledby="fecha-entrega-titulo"><h2 id="fecha-entrega-titulo">Editar fecha de entrega</h2><input id="fecha-entrega-admin" type="date"><div class="fecha-entrega-acciones"><button id="fecha-entrega-cancelar" type="button">Cancelar</button><button id="fecha-entrega-guardar" type="button">Guardar fecha</button></div></div></div>
<script>
document.getElementById("salir").addEventListener("click", async () => {{
  await fetch("/admin/clientes/logout", {{ method: "POST" }});
  location.reload();
}});
document.querySelectorAll(".btn-reenviar-recibo").forEach((btn) => {{
  btn.addEventListener("click", async () => {{
    if (!await TTRAdminConfirmar("¿Reenviar el recibo original por email?")) return;
    btn.disabled = true;
    const r = await fetch(`/admin/pedidos/${{btn.dataset.id}}/recibo`, {{ method: "POST" }});
    const datos = await r.json().catch(() => ({{}}));
    if (!r.ok) {{ await TTRAdminAviso(datos.error || "No se pudo reenviar el recibo."); btn.disabled = false; return; }}
    location.reload();
  }});
}});
let pedidoDireccionActivo = null;
let tareaDireccionActiva = null;
const modalDireccion = document.getElementById("modal-direccion");
const campoDireccion = document.getElementById("direccion-entrega-admin");
const filaPisoDepto = document.getElementById("piso-depto-admin");
const campoPiso = document.getElementById("piso-entrega-admin");
const campoDepto = document.getElementById("depto-entrega-admin");
// Piso/depto solo aplican a pedidos (las tareas manuales no los guardan).
function prepararPisoDepto(esPedido, btn) {{
  filaPisoDepto.hidden = !esPedido;
  campoPiso.value = esPedido ? (btn.dataset.piso || "") : "";
  campoDepto.value = esPedido ? (btn.dataset.depto || "") : "";
}}
document.querySelectorAll(".btn-agregar-direccion").forEach((btn) => {{
  btn.addEventListener("click", () => {{
    pedidoDireccionActivo = btn.dataset.id;
    tareaDireccionActiva = null;
    campoDireccion.value = "";
    prepararPisoDepto(true, btn);
    modalDireccion.hidden = false;
    document.getElementById("direccion-entrega-admin-sugerencias").hidden = true;
    campoDireccion.focus();
  }});
}});
document.querySelectorAll(".btn-agregar-direccion-tarea").forEach((btn) => {{
  btn.addEventListener("click", () => {{
    tareaDireccionActiva = btn.dataset.id;
    pedidoDireccionActivo = null;
    campoDireccion.value = "";
    prepararPisoDepto(false, btn);
    modalDireccion.hidden = false;
    document.getElementById("direccion-entrega-admin-sugerencias").hidden = true;
    campoDireccion.focus();
  }});
}});
document.querySelectorAll(".btn-direcciones").forEach((btn) => {{
  btn.addEventListener("click", () => {{ window.open(btn.dataset.maps, "_blank", "noopener"); }});
}});
document.querySelectorAll(".btn-editar-direccion").forEach((btn) => {{
  btn.addEventListener("click", () => {{
    pedidoDireccionActivo = btn.dataset.id;
    tareaDireccionActiva = null;
    campoDireccion.value = btn.dataset.direccion || "";
    prepararPisoDepto(true, btn);
    modalDireccion.hidden = false;
    document.getElementById("direccion-entrega-admin-sugerencias").hidden = true;
    campoDireccion.focus();
  }});
}});
document.querySelectorAll(".btn-editar-texto-tarea").forEach((btn) => {{
  btn.addEventListener("click", async (event) => {{
    const titulo = await TTRAdminPedir("Tarea:", btn.dataset.titulo || "");
    if (titulo === null) return;
    if (!titulo.trim()) {{ await TTRAdminAviso("La tarea no puede quedar vacía."); return; }}
    const nota = await TTRAdminPedir("Descripción (opcional):", btn.dataset.nota || "");
    if (nota === null) return;
    btn.disabled = true;
    const r = await fetch(`/admin/tareas-entrega/${{btn.dataset.id}}/texto`, {{
      method: "PUT", headers: {{"Content-Type": "application/json"}},
      body: JSON.stringify({{titulo: titulo.trim(), nota: nota.trim()}}),
    }});
    if (r.ok) location.reload();
    else {{ const d = await r.json().catch(() => ({{}})); await TTRAdminAviso(d.error || d.detail || "No se pudo editar la tarea."); btn.disabled = false; }}
  }});
}});
document.querySelectorAll(".btn-editar-direccion-tarea").forEach((btn) => {{
  btn.addEventListener("click", () => {{
    tareaDireccionActiva = btn.dataset.id;
    pedidoDireccionActivo = null;
    campoDireccion.value = btn.dataset.direccion || "";
    prepararPisoDepto(false, btn);
    modalDireccion.hidden = false;
    document.getElementById("direccion-entrega-admin-sugerencias").hidden = true;
    campoDireccion.focus();
  }});
}});
document.getElementById("direccion-cancelar").addEventListener("click", () => {{
  pedidoDireccionActivo = null;
  tareaDireccionActiva = null;
  modalDireccion.hidden = true;
}});
document.getElementById("direccion-guardar").addEventListener("click", async () => {{
  const direccion = campoDireccion.value.trim();
  if (!direccion) {{ campoDireccion.focus(); return; }}
  const boton = document.getElementById("direccion-guardar");
  boton.disabled = true;
  const destino = tareaDireccionActiva
    ? `/admin/tareas-entrega/${{tareaDireccionActiva}}/direccion`
    : `/admin/pedidos/${{pedidoDireccionActivo}}/direccion`;
  const r = await fetch(destino, {{
    method: "PUT", headers: {{"Content-Type": "application/json"}},
    body: JSON.stringify(tareaDireccionActiva
      ? {{direccion_entrega: direccion}}
      : {{direccion_entrega: direccion, piso_entrega: campoPiso.value.trim(), depto_entrega: campoDepto.value.trim()}}),
  }});
  const datos = await r.json().catch(() => ({{}}));
  if (!r.ok) {{ await TTRAdminAviso(datos.error || "No se pudo guardar la dirección."); boton.disabled = false; return; }}
  location.reload();
}});
let fechaEntregaActiva = null;
const modalFechaEntrega = document.getElementById("modal-fecha-entrega");
const campoFechaEntrega = document.getElementById("fecha-entrega-admin");
document.querySelectorAll(".btn-editar-entrega, .btn-editar-tarea").forEach((btn) => {{
  btn.addEventListener("click", () => {{
    fechaEntregaActiva = {{ tipo: btn.dataset.tipo, id: btn.dataset.id, fecha: btn.dataset.fecha }};
    campoFechaEntrega.value = btn.dataset.fecha;
    modalFechaEntrega.hidden = false;
    campoFechaEntrega.focus();
  }});
}});
document.getElementById("fecha-entrega-cancelar").addEventListener("click", () => {{
  fechaEntregaActiva = null;
  modalFechaEntrega.hidden = true;
}});
document.getElementById("fecha-entrega-guardar").addEventListener("click", async () => {{
  const fecha = campoFechaEntrega.value;
  if (!fecha) {{ campoFechaEntrega.focus(); return; }}
  if (!fechaEntregaActiva || fecha === fechaEntregaActiva.fecha) {{ modalFechaEntrega.hidden = true; return; }}
  const boton = document.getElementById("fecha-entrega-guardar");
  boton.disabled = true;
  const tabla = fechaEntregaActiva.tipo === "tarea" ? "tareas-entrega" : "pedidos";
  const r = await fetch(`/admin/${{tabla}}/${{fechaEntregaActiva.id}}/fecha-entrega`, {{
    method: "PUT", headers: {{"Content-Type": "application/json"}}, body: JSON.stringify({{fecha_entrega: fecha}}),
  }});
  const datos = await r.json().catch(() => ({{}}));
  if (!r.ok) {{
    await TTRAdminAviso(datos.error || "No se pudo editar la fecha de entrega.");
    boton.disabled = false;
    return;
  }}
  location.reload();
}});
document.querySelectorAll(".btn-eliminar-entrega").forEach((btn) => {{
  btn.addEventListener("click", async () => {{
    if (!await TTRAdminConfirmar("¿Eliminar esta entrega? Esta acción no se puede deshacer.")) return;
    btn.disabled = true;
    const r = await fetch(`/admin/pedidos/${{btn.dataset.id}}`, {{ method: "DELETE" }});
    const datos = await r.json().catch(() => ({{}}));
    if (!r.ok) {{ await TTRAdminAviso(datos.error || "No se pudo eliminar la entrega."); btn.disabled = false; return; }}
    location.reload();
  }});
}});
document.querySelectorAll(".btn-eliminar-tarea").forEach((btn) => {{
  btn.addEventListener("click", async () => {{
    if (!await TTRAdminConfirmar("¿Eliminar esta tarea? Esta acción no se puede deshacer.")) return;
    btn.disabled = true;
    const r = await fetch(`/admin/tareas-entrega/${{btn.dataset.id}}`, {{ method: "DELETE" }});
    const datos = await r.json().catch(() => ({{}}));
    if (!r.ok) {{ await TTRAdminAviso(datos.error || "No se pudo eliminar la tarea."); btn.disabled = false; return; }}
    location.reload();
  }});
}});
document.querySelectorAll(".btn-eliminar-historial").forEach((btn) => {{
  btn.addEventListener("click", async () => {{
    if (!await TTRAdminConfirmar("Este pedido ya tiene un recibo emitido y enviado al cliente. ¿Eliminarlo del historial de todas formas? Esta acción no se puede deshacer.")) return;
    btn.disabled = true;
    const r = await fetch(`/admin/pedidos/${{btn.dataset.id}}`, {{ method: "DELETE" }});
    const datos = await r.json().catch(() => ({{}}));
    if (!r.ok) {{ await TTRAdminAviso(datos.error || "No se pudo eliminar el pedido."); btn.disabled = false; return; }}
    location.reload();
  }});
}});
document.querySelectorAll(".btn-eliminar-historial-tarea").forEach((btn) => {{
  btn.addEventListener("click", async () => {{
    if (!await TTRAdminConfirmar("¿Eliminar esta tarea del historial? Esta acción no se puede deshacer.")) return;
    btn.disabled = true;
    const r = await fetch(`/admin/tareas-entrega/${{btn.dataset.id}}`, {{ method: "DELETE" }});
    const datos = await r.json().catch(() => ({{}}));
    if (!r.ok) {{ await TTRAdminAviso(datos.error || "No se pudo eliminar la tarea."); btn.disabled = false; return; }}
    location.reload();
  }});
}});
document.getElementById("fecha-historial-pedidos").addEventListener("change", (e) => {{
  guardarBorrador_tarea();
  const url = new URL(location.href);
  url.searchParams.set("fecha_pedidos", e.target.value);
  location.href = url.toString();
}});
const filtroHistorialPedidos = document.getElementById("filtro-historial-pedidos");
function filtrarHistorialPedidos() {{
  const texto = filtroHistorialPedidos.value.trim().toLowerCase();
  document.querySelectorAll("[data-busqueda-historial]").forEach((pedido) => {{
    pedido.hidden = Boolean(texto && !pedido.dataset.busquedaHistorial.includes(texto));
  }});
}}
filtroHistorialPedidos.addEventListener("input", filtrarHistorialPedidos);
let apiPlacesAdmin;
async function cargarApiPlacesAdmin() {{
  if (apiPlacesAdmin !== undefined) return apiPlacesAdmin;
  apiPlacesAdmin = fetch("/api/configuracion-publica")
    .then((respuesta) => respuesta.ok ? respuesta.json() : {{}})
    .then(async (configuracion) => {{
      if (!configuracion.google_maps_api_key) return null;
      await new Promise((resolver, rechazar) => {{
        const script = document.createElement("script");
        script.src = `https://maps.googleapis.com/maps/api/js?key=${{encodeURIComponent(configuracion.google_maps_api_key)}}&libraries=places&v=weekly`;
        script.async = true;
        script.onload = resolver;
        script.onerror = rechazar;
        document.head.append(script);
      }});
      return google.maps.importLibrary("places");
    }})
    .catch((error) => {{ console.error("No se pudo cargar Google Places", error); return null; }});
  return apiPlacesAdmin;
}}
function activarAutocompleteDireccion(input, lista) {{
  if (!input || !lista) return;
  let temporizador;
  function ocultar() {{ lista.replaceChildren(); lista.hidden = true; }}
  async function mostrar(texto) {{
    const places = await cargarApiPlacesAdmin();
    if (!places || texto !== input.value.trim()) return;
    const {{ AutocompleteSuggestion }} = places;
    const {{ suggestions }} = await AutocompleteSuggestion.fetchAutocompleteSuggestions({{
      input: texto,
      includedRegionCodes: ["ar"],
    }}).catch((error) => {{ console.error("Autocomplete de direccion fallo", error); return {{ suggestions: [] }}; }});
    if (texto !== input.value.trim() || !suggestions?.length) {{ ocultar(); return; }}
    lista.replaceChildren(...suggestions.slice(0, 5).map(({{ placePrediction }}) => {{
      const item = document.createElement("li");
      const boton = document.createElement("button");
      boton.type = "button";
      boton.textContent = placePrediction.text.text;
      boton.addEventListener("click", async () => {{
        const place = placePrediction.toPlace();
        await place.fetchFields({{ fields: ["formattedAddress"] }});
        input.value = place.formattedAddress || placePrediction.text.text;
        ocultar();
      }});
      item.append(boton);
      return item;
    }}));
    lista.hidden = false;
  }}
  input.addEventListener("input", () => {{
    clearTimeout(temporizador);
    const texto = input.value.trim();
    if (texto.length < 3) {{ ocultar(); return; }}
    temporizador = setTimeout(() => {{ mostrar(texto).catch(ocultar); }}, 250);
  }});
  document.addEventListener("pointerdown", (evento) => {{
    if (lista.hidden) return;
    if (evento.target === input || lista.contains(evento.target)) return;
    ocultar();
  }});
}}
activarAutocompleteDireccion(document.getElementById("tarea-direccion"), document.getElementById("tarea-direccion-sugerencias"));
activarAutocompleteDireccion(document.getElementById("direccion-entrega-admin"), document.getElementById("direccion-entrega-admin-sugerencias"));
activarAutocompleteDireccion(document.getElementById("alta-direccion"), document.getElementById("alta-direccion-sugerencias"));
{_punto_encuentro_js("activarAutocompleteDireccion")}
const CLIENTES_TAREA = {clientes_tarea_json};
const busquedaClienteTarea = document.getElementById("tarea-cliente-busqueda");
const idClienteTarea = document.getElementById("tarea-cliente");
const sugerenciasClienteTarea = document.getElementById("tarea-cliente-sugerencias");
function ocultarSugerenciasClienteTarea() {{
  sugerenciasClienteTarea.replaceChildren();
  sugerenciasClienteTarea.hidden = true;
}}
busquedaClienteTarea?.addEventListener("input", () => {{
  idClienteTarea.value = "";
  const texto = busquedaClienteTarea.value.trim().toLowerCase();
  if (!texto) {{ ocultarSugerenciasClienteTarea(); return; }}
  const coincidencias = CLIENTES_TAREA.filter((cliente) => cliente.nombre.toLowerCase().includes(texto)).slice(0, 8);
  if (!coincidencias.length) {{ ocultarSugerenciasClienteTarea(); return; }}
  sugerenciasClienteTarea.replaceChildren(...coincidencias.map((cliente) => {{
    const item = document.createElement("li");
    const boton = document.createElement("button");
    boton.type = "button";
    boton.textContent = cliente.nombre;
    boton.addEventListener("click", () => {{
      busquedaClienteTarea.value = cliente.nombre;
      idClienteTarea.value = cliente.id;
      if (cliente.direccion) document.getElementById("tarea-direccion").value = cliente.direccion;
      ocultarSugerenciasClienteTarea();
    }});
    item.append(boton);
    return item;
  }}));
  sugerenciasClienteTarea.hidden = false;
}});
document.addEventListener("pointerdown", (evento) => {{
  if (!sugerenciasClienteTarea || sugerenciasClienteTarea.hidden) return;
  if (evento.target.closest("#tarea-cliente-busqueda, #tarea-cliente-sugerencias")) return;
  ocultarSugerenciasClienteTarea();
}});
const listaEntregas = document.querySelector(".pedidos-hoy");
async function guardarOrdenEntregas() {{
  const items = Array.from(listaEntregas.querySelectorAll(".pedido-hoy[data-tipo-entrega]")).map((entrega) => ({{
    tipo: entrega.dataset.tipoEntrega,
    id: entrega.dataset.entregaId,
  }}));
  const respuesta = await fetch("/admin/entregas/orden", {{
    method: "PUT", headers: {{ "Content-Type": "application/json" }}, body: JSON.stringify({{ items }}),
  }});
  if (!respuesta.ok) {{ await TTRAdminAviso("No se pudo guardar el orden. Recargá la página e intentá nuevamente."); }}
}}
document.querySelectorAll(".arrastrar-entrega").forEach((tirador) => {{
  tirador.addEventListener("pointerdown", (evento) => {{
    if (evento.pointerType === "mouse") return;
    const entrega = tirador.closest(".pedido-hoy[data-tipo-entrega]");
    if (!entrega || !listaEntregas) return;
    evento.preventDefault();
    entrega.classList.add("arrastrando");
    tirador.setPointerCapture(evento.pointerId);
    const mover = (movimiento) => {{
      const destino = document.elementFromPoint(movimiento.clientX, movimiento.clientY)?.closest(".pedido-hoy[data-tipo-entrega]");
      if (!destino || destino === entrega || destino.parentNode !== entrega.parentNode) return;
      const mitad = destino.getBoundingClientRect().top + destino.offsetHeight / 2;
      destino.parentNode.insertBefore(entrega, movimiento.clientY < mitad ? destino : destino.nextSibling);
    }};
    const soltar = async () => {{
      entrega.classList.remove("arrastrando");
      document.removeEventListener("pointermove", mover);
      document.removeEventListener("pointerup", soltar);
      document.removeEventListener("pointercancel", soltar);
      await guardarOrdenEntregas();
    }};
      document.addEventListener("pointermove", mover);
      document.addEventListener("pointerup", soltar);
      document.addEventListener("pointercancel", soltar);
    }});
}});
let entregaNativaArrastrada = null;
document.querySelectorAll(".arrastrar-entrega").forEach((tirador) => {{
  tirador.addEventListener("dragstart", (evento) => {{
    entregaNativaArrastrada = tirador.closest(".pedido-hoy[data-tipo-entrega]");
    if (!entregaNativaArrastrada) return;
    entregaNativaArrastrada.classList.add("arrastrando");
    evento.dataTransfer.effectAllowed = "move";
  }});
  tirador.addEventListener("dragend", () => {{
    entregaNativaArrastrada?.classList.remove("arrastrando");
    entregaNativaArrastrada = null;
  }});
}});
document.querySelectorAll(".pedido-hoy[data-tipo-entrega]").forEach((destino) => {{
  destino.addEventListener("dragover", (evento) => {{
    if (!entregaNativaArrastrada || entregaNativaArrastrada === destino || destino.parentNode !== entregaNativaArrastrada.parentNode) return;
    evento.preventDefault();
    const mitad = destino.getBoundingClientRect().top + destino.offsetHeight / 2;
    destino.parentNode.insertBefore(entregaNativaArrastrada, evento.clientY < mitad ? destino : destino.nextSibling);
  }});
  destino.addEventListener("drop", async (evento) => {{
    if (!entregaNativaArrastrada) return;
    evento.preventDefault();
    entregaNativaArrastrada.classList.remove("arrastrando");
    entregaNativaArrastrada = null;
    await guardarOrdenEntregas();
  }});
}});
document.getElementById("tarea-toggle")?.addEventListener("click", (e) => {{
  e.currentTarget.hidden = true;
  document.getElementById("tarea-campos").hidden = false;
  document.getElementById("tarea-cerrar").hidden = false;
  document.getElementById("tarea-titulo").focus();
}});
document.getElementById("tarea-cerrar")?.addEventListener("click", () => {{
  document.getElementById("form-tarea-entrega").reset();
  document.getElementById("tarea-cliente").value = "";
  document.getElementById("tarea-campos").hidden = true;
  document.getElementById("tarea-cerrar").hidden = true;
  document.getElementById("tarea-toggle").hidden = false;
}});
document.getElementById("form-tarea-entrega")?.addEventListener("submit", async (e) => {{
  e.preventDefault();
  const r = await fetch("/admin/tareas-entrega", {{ method:"POST", headers:{{"Content-Type":"application/json"}}, body:JSON.stringify({{fecha_entrega:document.getElementById("tarea-fecha").value, titulo:document.getElementById("tarea-titulo").value, cliente_id:document.getElementById("tarea-cliente").value || null, cliente_nombre:document.getElementById("tarea-cliente-busqueda").value, nota:document.getElementById("tarea-nota").value, direccion:document.getElementById("tarea-direccion").value, enviar_a_alejo:Boolean(document.getElementById("tarea-enviar-alejo")?.checked), cadete:document.getElementById("tarea-cadete")?.value || null}}) }});
  if (!r.ok) {{ await TTRAdminAviso("No se pudo crear la tarea."); return; }}
  borrarBorrador_tarea();
  location.href = `/admin/clientes?fecha_pedidos=${{document.getElementById("tarea-fecha").value}}`;
}});
// Borrador del formulario: cambiar el día de consulta recarga la página;
// si había algo a medio cargar, se guarda y se restaura en el día nuevo.
const BORRADOR_tarea = "ttra_borrador_tarea";
const CAMPOS_tarea = ["tarea-titulo", "tarea-fecha", "tarea-cliente-busqueda", "tarea-cliente", "tarea-nota", "tarea-direccion", "tarea-enviar-alejo", "tarea-cadete"];
function guardarBorrador_tarea() {{
  if (!(document.getElementById("tarea-campos") && !document.getElementById("tarea-campos").hidden)) return;
  const datos = {{}};
  CAMPOS_tarea.forEach((id) => {{ const el = document.getElementById(id); if (el) datos[id] = el.type === "checkbox" ? el.checked : el.value; }});
  try {{ sessionStorage.setItem(BORRADOR_tarea, JSON.stringify(datos)); }} catch {{}}
}}
function borrarBorrador_tarea() {{ try {{ sessionStorage.removeItem(BORRADOR_tarea); }} catch {{}} }}
(() => {{
  let datos = null;
  try {{ datos = JSON.parse(sessionStorage.getItem(BORRADOR_tarea) || "null"); }} catch {{}}
  borrarBorrador_tarea();
  if (!datos) return;
  document.getElementById("tarea-toggle")?.click();
  CAMPOS_tarea.forEach((id) => {{ const el = document.getElementById(id); if (!el || !(id in datos)) return; if (el.type === "checkbox") el.checked = datos[id]; else el.value = datos[id]; }});
}})();
{_CONFIRMAR_COMPLETADO_JS}
function _rutaDerivar(tipo, id) {{
  return tipo === "pedido" ? `/admin/pedidos/${{id}}/derivar` : `/admin/tareas-entrega/${{id}}/derivar`;
}}
async function _derivarA(el, cadete, nombre) {{
  const observaciones = await TTRAdminPedir("Dejale una observación a " + nombre + " (opcional)", "");
  if (observaciones === null) {{ if (el.tagName === "SELECT") el.selectedIndex = 0; return; }}
  el.disabled = true;
  const r = await fetch(_rutaDerivar(el.dataset.tipo, el.dataset.id), {{
    method: "PUT", headers: {{"Content-Type": "application/json"}}, body: JSON.stringify({{derivado: true, observaciones, cadete}}),
  }});
  if (!r.ok) {{ await TTRAdminAviso("No se pudo derivar la entrega."); el.disabled = false; return; }}
  location.reload();
}}
document.querySelectorAll(".btn-derivar-entrega").forEach((btn) => {{
  btn.addEventListener("click", () => _derivarA(btn, btn.dataset.cadete, btn.dataset.cadeteNombre));
}});
document.querySelectorAll(".sel-derivar-entrega").forEach((sel) => {{
  sel.addEventListener("change", () => _derivarA(sel, sel.value, sel.options[sel.selectedIndex].text));
}});
document.querySelectorAll(".btn-quitar-derivacion").forEach((btn) => {{
  btn.addEventListener("click", async () => {{
    const nombre = btn.dataset.cadeteNombre || "el cadete";
    if (!await TTRAdminConfirmar(btn.dataset.tipo === "pedido" ? "¿Quitar pedido a " + nombre + "?" : "¿Quitar tarea a " + nombre + "?")) return;
    btn.disabled = true;
    const r = await fetch(_rutaDerivar(btn.dataset.tipo, btn.dataset.id), {{
      method: "PUT", headers: {{"Content-Type": "application/json"}}, body: JSON.stringify({{derivado: false}}),
    }});
    if (!r.ok) {{ await TTRAdminAviso("No se pudo quitar la derivación."); btn.disabled = false; return; }}
    location.reload();
  }});
}});
{_NOTIFICACIONES_ADMIN_JS}
</script>
{_ADMIN_CLIENTES_PWA_SCRIPT}
</body></html>"""

    provincias = sorted({c["provincia"] for c in clientes}, key=str.casefold)
    opciones_provincia_html = "".join(
        f'<option value="{html.escape(provincia)}">{html.escape(provincia)}</option>'
        for provincia in provincias
    )
    if not clientes:
        filas_html = '<tr><td colspan="7" class="vacio">Todavía no hay clientes registrados.</td></tr>'
    else:
        def _celda_cuenta(c):
            if not c.get("tiene_cuenta"):
                return (
                    '<div class="cuenta-cliente-acciones">'
                    '<span class="tipo-cliente tipo-cliente-sin-cuenta">'
                    'El cliente todavía no tiene una cuenta</span>'
                    '<button class="btn-mayorista" disabled>Habilitar mayorista</button>'
                    '</div>'
                )
            id_seguro = html.escape(c.get("id", ""))
            mayorista = c.get("tipo_cliente") == "mayorista"
            etiqueta = "Mayorista" if mayorista else "Minorista"
            clase_etiqueta = "tipo-cliente-mayorista" if mayorista else "tipo-cliente-minorista"
            texto_boton = "Quitar mayorista" if mayorista else "Habilitar mayorista"
            clase_boton = "btn-mayorista-activo" if mayorista else ""
            return (
                '<div class="cuenta-cliente-acciones">'
                f'<span class="tipo-cliente {clase_etiqueta}">{etiqueta}</span>'
                f'<button class="btn-mayorista {clase_boton}" data-id="{id_seguro}" '
                f'data-habilitado="{str(not mayorista).lower()}">{texto_boton}</button>'
                f'<button class="btn-reset" data-id="{id_seguro}">Resetear contraseña</button>'
                f'<button class="btn-eliminar" data-id="{id_seguro}" title="Eliminar cuenta" '
                f'aria-label="Eliminar cuenta">{_ICONO_TACHO}</button>'
                '</div>'
            )

        filas_html = "".join(
            f'<tr class="cliente-fila" data-busqueda="{html.escape(" ".join((c.get("nombre", ""), c.get("celular", ""), c.get("email", ""), c.get("provincia", ""))).lower())}" data-provincia="{html.escape(c.get("provincia", ""))}"><td class="col-check"><input class="cliente-check" type="checkbox" '
            f'value="{html.escape(c.get("id", ""))}" aria-label="Seleccionar cliente"></td>'
            f"<td>{html.escape(c.get('nombre', ''))}</td>"
            f"<td>{html.escape(c.get('celular', ''))}</td>"
            f"<td>{html.escape(c.get('email', '')) or '—'}</td>"
            f"<td>{html.escape(c.get('provincia', ''))}</td>"
            f'<td><a class="btn-historial" href="/admin/clientes/{html.escape(c.get("id", ""))}/historial" '
            f'title="Ver historial de pedidos" aria-label="Ver historial de pedidos">{_ICONO_OJO}</a></td>'
            f"<td>{_celda_cuenta(c)}</td></tr>"
            for c in clientes
        )
    return f"""{_ALTA_CLIENTE_ESTILO}
<div class="admin-clientes-contenido">
  <div class="admin-seccion-cabecera"><h2>Clientes ({len(clientes)})</h2><button id="btn-nuevo-cliente" class="btn-nuevo-cliente" type="button">+ Nuevo cliente</button></div>
  <div class="filtros-clientes">
    <input id="filtro-clientes" type="search" placeholder="Buscar por nombre, email, celular o provincia">
    <select id="filtro-provincia"><option value="">Todas las provincias</option>{opciones_provincia_html}</select>
    <select id="ordenar-clientes"><option value="fecha-desc">Ordenar: más recientes</option><option value="nombre-asc">Nombre: A a Z</option><option value="nombre-desc">Nombre: Z a A</option><option value="celular-asc">Celular</option><option value="provincia-asc">Provincia: A a Z</option></select>
  </div>
  <div class="acciones-masivas" id="acciones-masivas">
    <span id="seleccionados-texto">0 clientes seleccionados</span>
    <button id="btn-mail-masivo" type="button">Enviar mail</button>
    <button id="btn-eliminar-masivo" type="button">Eliminar seleccionados</button>
  </div>
  <div class="tabla-scroll"><table id="tabla-clientes">
    <thead><tr><th class="col-check"><input id="seleccionar-todos" type="checkbox" aria-label="Seleccionar todos"></th><th><button class="ordenar-columna" data-sort="nombre" data-sort-index="1">Nombre</button></th><th><button class="ordenar-columna" data-sort="celular" data-sort-index="2">Celular</button></th><th><button class="ordenar-columna" data-sort="email" data-sort-index="3">Email</button></th><th><button class="ordenar-columna" data-sort="provincia" data-sort-index="4">Provincia</button></th><th>Historial</th><th>Cuenta</th></tr></thead>
    <tbody>{filas_html}</tbody>
  </table></div>
  <div class="paginacion-clientes" id="paginacion-clientes" hidden></div>
</div>
{_ALTA_CLIENTE_HTML}
<div class="modal-mail" id="modal-mail" hidden>
  <div class="modal-mail-contenido" role="dialog" aria-modal="true" aria-labelledby="modal-mail-titulo">
    <h2 id="modal-mail-titulo">Enviar mail</h2>
    <p id="modal-mail-ayuda"></p>
    <div class="mail-editor-toolbar" aria-label="Formato del mensaje">
      <button type="button" data-mail-formato="bold" aria-label="Negrita"><strong>B</strong></button>
      <button type="button" data-mail-formato="italic" aria-label="Cursiva"><em>I</em></button>
      <button type="button" data-mail-formato="insertUnorderedList" aria-label="Lista">Lista</button>
      <button type="button" id="mail-agregar-link">Enlace</button>
    </div>
    <div id="mail-mensaje" class="mail-editor" contenteditable="true" role="textbox" aria-multiline="true" data-placeholder="Escribí el mensaje para los clientes seleccionados"></div>
    <div class="modal-mail-acciones"><button id="mail-cancelar" type="button">Cancelar</button><button id="mail-enviar" type="button">Enviar</button></div>
  </div>
</div>
<script>(() => {{
{_ALTA_CLIENTE_JS}
document.querySelectorAll(".btn-reset").forEach((btn) => {{
  btn.addEventListener("click", async () => {{
    if (!await TTRAdminConfirmar("¿Generar una contraseña nueva para este cliente y mandársela por mail?")) return;
    btn.disabled = true;
    btn.textContent = "Enviando...";
    const r = await fetch(`/admin/clientes/${{btn.dataset.id}}/resetear-password`, {{ method: "POST" }});
    const datos = await r.json();
    if (r.ok) {{
      await TTRAdminAviso("Listo, le llegó un mail con la contraseña nueva.");
      btn.textContent = "Resetear contraseña";
    }} else {{
      await TTRAdminAviso(datos.error || "No se pudo resetear la contraseña");
      btn.textContent = "Resetear contraseña";
    }}
    btn.disabled = false;
  }});
}});
document.querySelectorAll(".btn-eliminar").forEach((btn) => {{
  btn.addEventListener("click", async () => {{
    if (!await TTRAdminConfirmar("¿Eliminar esta cuenta definitivamente? También se borrarán sus pedidos e historial. Esta acción no se puede deshacer.")) return;
    btn.disabled = true;
    const r = await fetch(`/admin/clientes/${{btn.dataset.id}}/eliminar`, {{ method: "POST" }});
    const datos = await r.json();
    if (r.ok) {{ location.reload(); return; }}
    await TTRAdminAviso(datos.error || "No se pudo eliminar la cuenta");
    btn.disabled = false;
  }});
}});
document.querySelectorAll(".btn-mayorista").forEach((btn) => {{
  btn.addEventListener("click", async () => {{
    const habilitado = btn.dataset.habilitado === "true";
    const accion = habilitado ? "habilitar" : "quitar";
    if (!await TTRAdminConfirmar(`¿${{accion.charAt(0).toUpperCase() + accion.slice(1)}} acceso mayorista a este cliente?`)) return;
    btn.disabled = true;
    const r = await fetch(`/admin/clientes/${{btn.dataset.id}}/mayorista`, {{
      method: "POST", headers: {{"Content-Type": "application/json"}},
      body: JSON.stringify({{habilitado}}),
    }});
    const datos = await r.json().catch(() => ({{}}));
    if (!r.ok) {{ await TTRAdminAviso(datos.error || datos.detail || "No se pudo actualizar el acceso mayorista."); btn.disabled = false; return; }}
    location.reload();
  }});
}});
const checksClientes = Array.from(document.querySelectorAll(".cliente-check"));
const seleccionarTodos = document.getElementById("seleccionar-todos");
const accionesMasivas = document.getElementById("acciones-masivas");
const seleccionadosTexto = document.getElementById("seleccionados-texto");
const modalMail = document.getElementById("modal-mail");
const mailMensaje = document.getElementById("mail-mensaje");
const filtroClientes = document.getElementById("filtro-clientes");
const filtroProvincia = document.getElementById("filtro-provincia");
const ordenarClientesSelect = document.getElementById("ordenar-clientes");

function idsSeleccionados() {{ return checksClientes.filter((chk) => chk.checked).map((chk) => chk.value); }}
function actualizarSeleccion() {{
  const cantidad = idsSeleccionados().length;
  seleccionadosTexto.textContent = `${{cantidad}} cliente${{cantidad === 1 ? "" : "s"}} seleccionado${{cantidad === 1 ? "" : "s"}}`;
  accionesMasivas.classList.toggle("visible", cantidad > 0);
  seleccionarTodos.checked = checksClientes.length > 0 && cantidad === checksClientes.length;
  seleccionarTodos.indeterminate = cantidad > 0 && cantidad < checksClientes.length;
}}
checksClientes.forEach((chk) => chk.addEventListener("change", actualizarSeleccion));
seleccionarTodos.addEventListener("change", () => {{ checksClientes.forEach((chk) => {{ chk.checked = seleccionarTodos.checked; }}); actualizarSeleccion(); }});

const CLIENTES_POR_PAGINA = 50;
let paginaClientesActual = 1;
const contenedorPaginacionClientes = document.getElementById("paginacion-clientes");

function filasClientesQueCoincidenConFiltro() {{
  const texto = filtroClientes.value.trim().toLowerCase();
  const provincia = filtroProvincia.value;
  return Array.from(document.querySelectorAll("#tabla-clientes tbody .cliente-fila")).filter((fila) =>
    !((texto && !fila.dataset.busqueda.includes(texto)) || (provincia && fila.dataset.provincia !== provincia))
  );
}}

function renderizarPaginacionClientes(total, totalPaginas) {{
  if (!contenedorPaginacionClientes) return;
  if (totalPaginas <= 1) {{ contenedorPaginacionClientes.innerHTML = ""; contenedorPaginacionClientes.hidden = true; return; }}
  contenedorPaginacionClientes.hidden = false;
  const desde = (paginaClientesActual - 1) * CLIENTES_POR_PAGINA + 1;
  const hasta = Math.min(paginaClientesActual * CLIENTES_POR_PAGINA, total);
  contenedorPaginacionClientes.innerHTML =
    `<button type="button" id="pagina-clientes-anterior" ${{paginaClientesActual === 1 ? "disabled" : ""}}>Anterior</button>` +
    `<span>${{desde}}–${{hasta}} de ${{total}} · página ${{paginaClientesActual}} de ${{totalPaginas}}</span>` +
    `<button type="button" id="pagina-clientes-siguiente" ${{paginaClientesActual === totalPaginas ? "disabled" : ""}}>Siguiente</button>`;
  document.getElementById("pagina-clientes-anterior").addEventListener("click", () => {{
    if (paginaClientesActual <= 1) return;
    paginaClientesActual -= 1;
    actualizarVistaClientes();
    document.getElementById("tabla-clientes").scrollIntoView({{ behavior: "smooth", block: "start" }});
  }});
  document.getElementById("pagina-clientes-siguiente").addEventListener("click", () => {{
    if (paginaClientesActual >= totalPaginas) return;
    paginaClientesActual += 1;
    actualizarVistaClientes();
    document.getElementById("tabla-clientes").scrollIntoView({{ behavior: "smooth", block: "start" }});
  }});
}}

function actualizarVistaClientes() {{
  const coincidentes = filasClientesQueCoincidenConFiltro();
  const totalPaginas = Math.max(1, Math.ceil(coincidentes.length / CLIENTES_POR_PAGINA));
  if (paginaClientesActual > totalPaginas) paginaClientesActual = totalPaginas;
  const inicio = (paginaClientesActual - 1) * CLIENTES_POR_PAGINA;
  const fin = inicio + CLIENTES_POR_PAGINA;
  const coincidentesEnPagina = new Set(coincidentes.slice(inicio, fin));
  document.querySelectorAll("#tabla-clientes tbody .cliente-fila").forEach((fila) => {{
    fila.hidden = !coincidentesEnPagina.has(fila);
  }});
  renderizarPaginacionClientes(coincidentes.length, totalPaginas);
}}

function filtrarClientes() {{
  paginaClientesActual = 1;
  actualizarVistaClientes();
}}
filtroClientes.addEventListener("input", filtrarClientes);
filtroProvincia.addEventListener("change", filtrarClientes);

const columnasOrden = {{ nombre: 1, celular: 2, email: 3, provincia: 4 }};
function ordenarFilasClientes(campo, ascendente) {{
  const indice = columnasOrden[campo];
  const filas = Array.from(document.querySelectorAll("#tabla-clientes tbody .cliente-fila"));
  filas.sort((a, b) => a.cells[indice].textContent.trim().localeCompare(
    b.cells[indice].textContent.trim(), "es", {{ numeric: true, sensitivity: "base" }}
  ) * (ascendente ? 1 : -1));
  const cuerpo = document.querySelector("#tabla-clientes tbody");
  filas.forEach((fila) => cuerpo.appendChild(fila));
  paginaClientesActual = 1;
  actualizarVistaClientes();
}}
ordenarClientesSelect.addEventListener("change", () => {{
  const [campo, direccion] = ordenarClientesSelect.value.split("-");
  if (campo === "fecha") return;
  ordenarFilasClientes(campo, direccion === "asc");
}});

document.querySelectorAll(".ordenar-columna").forEach((btn) => {{
  btn.addEventListener("click", () => {{
    const ascendente = btn.dataset.orden !== "asc";
    document.querySelectorAll(".ordenar-columna").forEach((otro) => {{ otro.dataset.orden = ""; }});
    btn.dataset.orden = ascendente ? "asc" : "desc";
    ordenarFilasClientes(btn.dataset.sort, ascendente);
  }});
}});
actualizarVistaClientes();

document.getElementById("btn-mail-masivo").addEventListener("click", () => {{
  document.getElementById("modal-mail-ayuda").textContent = `El asunto será: Novedades de The Tech Room Arg. Se enviará a ${{idsSeleccionados().length}} cliente(s). Cada email comenzará con el nombre del cliente y terminará con “Saludos, Vlad.”.`;
  mailMensaje.innerHTML = "";
  modalMail.hidden = false;
  mailMensaje.focus();
}});
document.querySelectorAll("[data-mail-formato]").forEach((boton) => {{
  boton.addEventListener("click", () => {{
    mailMensaje.focus();
    document.execCommand(boton.dataset.mailFormato, false);
  }});
}});
document.getElementById("mail-agregar-link").addEventListener("click", async () => {{
  const seleccion = window.getSelection();
  const rango = seleccion?.rangeCount && mailMensaje.contains(seleccion.getRangeAt(0).commonAncestorContainer) ? seleccion.getRangeAt(0).cloneRange() : null;
  const url = await TTRAdminPedir("Pegá el enlace (https://...)");
  if (!url) return;
  mailMensaje.focus();
  if (rango) {{ seleccion.removeAllRanges(); seleccion.addRange(rango); }}
  document.execCommand("createLink", false, url);
}});
document.getElementById("mail-cancelar").addEventListener("click", () => {{ modalMail.hidden = true; }});
document.getElementById("mail-enviar").addEventListener("click", async () => {{
  const mensaje = mailMensaje.innerHTML.trim();
  if (!mailMensaje.textContent.trim()) {{ await TTRAdminAviso("Escribí un mensaje antes de enviar."); return; }}
  const boton = document.getElementById("mail-enviar");
  boton.disabled = true;
  const r = await fetch("/admin/clientes/acciones/enviar-mail", {{
    method: "POST", headers: {{"Content-Type": "application/json"}},
    body: JSON.stringify({{cliente_ids: idsSeleccionados(), mensaje}}),
  }});
  const datos = await r.json();
  boton.disabled = false;
  if (!r.ok) {{ await TTRAdminAviso(datos.error || "No se pudo enviar el mail."); return; }}
  modalMail.hidden = true;
  await TTRAdminAviso(`Mail enviado a ${{datos.enviados}} cliente(s). Fallidos: ${{datos.fallidos}}.`);
}});
document.getElementById("btn-eliminar-masivo").addEventListener("click", async () => {{
  const ids = idsSeleccionados();
  if (!await TTRAdminConfirmar(`¿Eliminar definitivamente ${{ids.length}} cuenta(s)? También se borrarán sus pedidos e historial. Esta acción no se puede deshacer.`)) return;
  const r = await fetch("/admin/clientes/acciones/eliminar", {{
    method: "POST", headers: {{"Content-Type": "application/json"}}, body: JSON.stringify({{cliente_ids: ids}}),
  }});
  const datos = await r.json();
  if (!r.ok) {{ await TTRAdminAviso(datos.error || "No se pudieron eliminar las cuentas."); return; }}
  location.reload();
}});
}})();</script>
"""



# Notificaciones push del panel de admin: avisan cuando entra un pedido de la
# web (ver push_cadete.enviar_push_admin). El sw.js es el mismo que el del
# cadete, así que si el navegador ya tiene una suscripción se reenvía para
# dejarla anotada también como del admin.
_NOTIFICACIONES_ADMIN_JS = """
(() => {
  const btn = document.getElementById("btn-notificaciones-admin");
  if (!btn || !("serviceWorker" in navigator) || !("PushManager" in window)) return;
  if (Notification.permission === "denied") return;
  const aBytes = (base64) => {
    const relleno = "=".repeat((4 - (base64.length % 4)) % 4);
    const crudo = atob((base64 + relleno).replace(/-/g, "+").replace(/_/g, "/"));
    return Uint8Array.from([...crudo].map((c) => c.charCodeAt(0)));
  };
  const guardar = (sub) => fetch("/admin/clientes/push/suscribir", {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(sub.toJSON()),
  });
  navigator.serviceWorker.ready.then(async (reg) => {
    const actual = await reg.pushManager.getSubscription();
    if (actual && Notification.permission === "granted") { guardar(actual); return; }
    btn.hidden = false;
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      try {
        if (await Notification.requestPermission() !== "granted") { btn.disabled = false; return; }
        const r = await fetch("/admin/clientes/push/vapid-public-key");
        if (!r.ok) { await TTRAdminAviso("Notificaciones no configuradas todavía."); btn.disabled = false; return; }
        const { publicKey } = await r.json();
        const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: aBytes(publicKey) });
        const g = await guardar(sub);
        if (!g.ok) { await TTRAdminAviso("No se pudieron activar las notificaciones."); btn.disabled = false; return; }
        btn.hidden = true;
      } catch (e) {
        console.error("No se pudo activar notificaciones", e);
        btn.disabled = false;
      }
    });
  });
})();
"""

# Confirmación de "Completado" en las notas, igual en el panel de Vlad y en el de Alejo:
# panel flotante con backlight sobre el fondo blureado, que solo se cierra con Aceptar o Cancelar.
_CONFIRMAR_COMPLETADO_ESTILO = """<style>
  /* Confirmación de "Completado": panel flotante con backlight sobre un fondo
     blureado. No se cierra tocando afuera: solo Aceptar o Cancelar. */
  body.modal-bloqueante-abierto { overflow:hidden; }
  .modal-confirmar-completado { position:fixed; inset:0; z-index:60; display:flex; align-items:center; justify-content:center; padding:16px; background:rgba(10,12,16,.55); backdrop-filter:blur(12px); -webkit-backdrop-filter:blur(12px); }
  .modal-confirmar-completado[hidden] { display:none; }
  .modal-confirmar-completado-contenido { width:100%; max-width:380px; padding:24px 20px 20px; background:var(--op-surface); color:var(--op-text); border-radius:var(--op-r-md, 12px); box-shadow:0 0 0 1px #ffffff5c, 0 0 36px #ffffff4d, 0 0 120px -8px #ffffff38, 0 30px 80px #000000b3; animation:confirmar-completado-entra .3s cubic-bezier(.2,.8,.2,1); }
  .modal-confirmar-completado h2 { margin:0 0 20px; font-size:19px; line-height:1.35; text-align:center; }
  .confirmar-completado-acciones { display:grid; grid-template-columns:1fr 1fr; gap:10px; }
  .confirmar-completado-acciones button { min-height:48px; border-radius:var(--op-r-sm, 8px); font:inherit; font-weight:700; cursor:pointer; }
  #confirmar-completado-cancelar { border:1px solid var(--op-border-strong); background:var(--op-surface-2); color:var(--op-text); }
  #confirmar-completado-aceptar { border:0; background:var(--op-accent); color:#fff; }
  #confirmar-completado-aceptar:disabled { opacity:.6; cursor:wait; }
  @keyframes confirmar-completado-entra { from { opacity:0; transform:translateY(14px) scale(.97); } to { opacity:1; transform:none; } }
  @media (prefers-reduced-motion: reduce) { .modal-confirmar-completado-contenido { animation:none; } }
</style>"""
_CONFIRMAR_COMPLETADO_HTML = (
    '<div class="modal-confirmar-completado" id="modal-confirmar-completado" hidden><div class="modal-confirmar-completado-contenido" role="alertdialog" aria-modal="true" aria-labelledby="confirmar-completado-titulo"><h2 id="confirmar-completado-titulo">¿Estás seguro de que completaste esta tarea?</h2><div class="confirmar-completado-acciones"><button id="confirmar-completado-cancelar" type="button">Cancelar</button><button id="confirmar-completado-aceptar" type="button">Aceptar</button></div></div></div>'
)
_CONFIRMAR_COMPLETADO_JS = """// "Completado" pide confirmación en un modal que no se cierra tocando afuera
// ni con Escape: hay que elegir Aceptar o Cancelar.
const modalConfirmarCompletado = document.getElementById("modal-confirmar-completado");
let completarTareaActiva = null;
function cerrarConfirmarCompletado() {
  modalConfirmarCompletado.hidden = true;
  document.body.classList.remove("modal-bloqueante-abierto");
  document.querySelector(".panel").inert = false;
  if (completarTareaActiva) completarTareaActiva.focus();
  completarTareaActiva = null;
}
document.querySelectorAll(".btn-completar-tarea").forEach((btn) => {
  btn.addEventListener("click", () => {
    completarTareaActiva = btn;
    modalConfirmarCompletado.hidden = false;
    document.body.classList.add("modal-bloqueante-abierto");
    document.querySelector(".panel").inert = true;
    document.getElementById("confirmar-completado-aceptar").disabled = false;
    document.getElementById("confirmar-completado-cancelar").focus();
  });
});
modalConfirmarCompletado.addEventListener("keydown", (e) => {
  if (e.key === "Escape") e.preventDefault();
});
document.getElementById("confirmar-completado-cancelar").addEventListener("click", cerrarConfirmarCompletado);
document.getElementById("confirmar-completado-aceptar").addEventListener("click", async (e) => {
  const btn = completarTareaActiva;
  if (!btn) return;
  e.currentTarget.disabled = true;
  btn.disabled = true;
  const r = await fetch(`/admin/tareas-entrega/${btn.dataset.id}/completar`, { method:"POST" });
  if (!r.ok) { cerrarConfirmarCompletado(); await TTRAdminAviso("No se pudo completar la tarea."); btn.disabled = false; return; }
  location.reload();
});"""

_CADETE_ESTILO += _leer_ui("operations_editorial.css.html")
_CADETE_ESTILO += """<style>
  .saldo-cadete-titulo { display:block; margin:0 0 16px; padding:14px 16px; border-radius:var(--op-r-md, 12px); background:var(--op-surface); border:1px solid var(--op-border-strong); color:var(--op-text); text-decoration:none; font-size:18px; }
  .saldo-cadete-titulo strong { font-size:26px; margin-left:6px; }
  .tareas-completadas .pedido-hoy { opacity:.85; }
  .btn-restaurar-tarea { min-height:44px; padding:0 14px; border:1px solid var(--op-border-strong); border-radius:var(--op-r-sm, 8px); background:var(--op-surface-2); color:var(--op-text); font:inherit; font-weight:700; cursor:pointer; }
  .btn-restaurar-tarea:hover { background:var(--op-surface-3); }
  .btn-restaurar-tarea:disabled { opacity:.6; cursor:wait; }
</style>"""


@app.get("/admin/cadete", response_class=HTMLResponse)
def admin_cadete(request: Request):
    if not _cadete_activo(request):
        return f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<title>Entregas — Ingresar</title>{_CADETE_PWA_HEAD}{_CADETE_ESTILO}</head><body>
<div class="tarjeta" id="vista-ingresar">
  <h1>Panel de entregas</h1>
  <p id="err" class="error" style="display:none"></p>
  <input id="email" type="email" placeholder="Email" autocomplete="username" autofocus>
  <input id="pass" type="password" placeholder="Contraseña" autocomplete="current-password">
  <button id="btn">Ingresar</button>
  <button id="ir-crear" type="button" style="background:none;border:0;box-shadow:none;margin-top:8px;text-decoration:underline;cursor:pointer;color:inherit">Crear cuenta</button>
</div>
<div class="tarjeta" id="vista-crear" hidden>
  <h1>Crear cuenta</h1>
  <p>Con tu email vas a recibir un aviso por cada nota o pedido que te asignen y por cada pago.</p>
  <p id="err2" class="error" style="display:none"></p>
  <input id="nombre" type="text" maxlength="100" placeholder="Nombre y apellido" autocomplete="name">
  <input id="email2" type="email" placeholder="Email" autocomplete="username">
  <input id="pass2" type="password" placeholder="Contraseña (mínimo 8 caracteres)" autocomplete="new-password">
  <input id="pass3" type="password" placeholder="Repetí la contraseña" autocomplete="new-password">
  <button id="btn-crear">Crear cuenta</button>
  <button id="ir-ingresar" type="button" style="background:none;border:0;box-shadow:none;margin-top:8px;text-decoration:underline;cursor:pointer;color:inherit">Ya tengo cuenta</button>
</div>
<script>
const $ = (id) => document.getElementById(id);
const post = (url, cuerpo) => fetch(url, {{method: "POST", headers: {{"Content-Type": "application/json"}}, body: JSON.stringify(cuerpo)}});
const aviso = (id, m) => {{ $(id).textContent = m; $(id).style.display = "block"; }};
$("ir-crear").addEventListener("click", () => {{ $("vista-ingresar").hidden = true; $("vista-crear").hidden = false; $("nombre").focus(); }});
$("ir-ingresar").addEventListener("click", () => {{ $("vista-crear").hidden = true; $("vista-ingresar").hidden = false; $("email").focus(); }});
$("btn").addEventListener("click", async () => {{
  const r = await post("/admin/cadete/login", {{email: $("email").value.trim(), password: $("pass").value}});
  if (r.ok) {{ location.reload(); return; }}
  const datos = await r.json().catch(() => ({{}}));
  aviso("err", datos.error || "Email o contraseña incorrectos");
}});
$("pass").addEventListener("keydown", (e) => {{ if (e.key === "Enter") $("btn").click(); }});
$("btn-crear").addEventListener("click", async () => {{
  if ($("pass2").value !== $("pass3").value) {{ aviso("err2", "Las contraseñas no coinciden"); return; }}
  const r = await post("/admin/cadete/cuenta", {{nombre: $("nombre").value.trim(), email: $("email2").value.trim(), password: $("pass2").value}});
  const datos = await r.json().catch(() => ({{}}));
  if (r.ok && datos.pendiente) {{
    $("vista-crear").innerHTML = "<h1>Cuenta creada</h1><p>Vlad tiene que aprobarla. Cuando lo haga, entrá con tu email y tu contraseña.</p>";
    return;
  }}
  aviso("err2", datos.error || "No se pudo crear la cuenta");
}});
</script>
{_ADMIN_CLIENTES_PWA_SCRIPT}
</body></html>"""

    client = get_client()
    fecha_hoy = entregas.ahora_argentina().date().isoformat()
    fecha_param = request.query_params.get("fecha", "")
    try:
        date.fromisoformat(fecha_param)
        fecha_consulta = fecha_param
    except ValueError:
        fecha_consulta = fecha_hoy

    def _label_fecha_entrega(fecha_iso):
        try:
            momento = datetime.fromisoformat(fecha_iso)
        except ValueError:
            return fecha_iso
        return f"{momento.strftime('%d/%m')} · {_DIAS_SEMANA[momento.weekday()]}"

    filas_clientes = client.table("clientes").select("*").execute().data
    clientes_por_id = {c.get("id"): c for c in filas_clientes}
    pedidos = client.table("pedidos").select("*").eq("asignado_a", _slug_cadete(request)).execute().data
    pedidos = [p for p in pedidos if _activo(p)]
    tareas = client.table("tareas_entrega").select("*").eq("asignado_a", _slug_cadete(request)).execute().data
    tareas = [t for t in tareas if _activo(t)]
    tareas_ids = {t.get("id") for t in tareas}
    tareas_con_recibo = {
        r.get("tarea_id") for r in client.table("recibos_manuales").select("*").execute().data
        if r.get("enviado_en") and r.get("tarea_id") in tareas_ids
    }
    pedidos_hoy = [
        pedido for pedido in pedidos
        if pedido.get("fecha_entrega") == fecha_consulta and not pedido.get("recibo_enviado_en")
    ]
    tareas_hoy = [
        tarea for tarea in tareas
        if tarea.get("fecha_entrega") == fecha_consulta and not tarea.get("completada_en")
    ]

    def _descripcion_pedido(pedido):
        detalle = pedido.get("detalle") or []
        if detalle:
            return " | ".join(
                f"{item.get('nombre', '')} x{item.get('cantidad', 0)}"
                for item in detalle
            )
        return " | ".join(pedido.get("productos") or [])

    def _boton_vamos(direccion, item_id, tipo, lat=None, lng=None, celular=None):
        if not direccion:
            return (
                f'<button class="btn-agregar-direccion-cadete" type="button" '
                f'data-id="{item_id}" data-tipo="{tipo}">Sin dirección cargada · Agregar</button>'
            )
        link_whatsapp = _link_whatsapp_cliente(celular, MENSAJE_EN_CAMINO)
        data_whatsapp = f' data-whatsapp="{html.escape(link_whatsapp)}"' if link_whatsapp else ""
        return (
            f'<button class="btn-direcciones" type="button"{data_whatsapp} '
            f'data-maps="https://www.google.com/maps/search/?{html.escape(urlencode({"api": 1, "query": _query_maps(direccion, lat, lng)}))}">Vamos</button>'
        )

    def _boton_whatsapp_cliente(celular):
        link = _link_whatsapp_cliente(celular)
        if not link:
            return ""
        return f'<a class="btn-whatsapp-cliente" href="{html.escape(link)}" target="_blank" rel="noopener">WhatsApp</a>'

    def _tarjeta_pedido_cadete(pedido):
        pedido_id = html.escape(pedido.get("id", ""))
        cliente = clientes_por_id.get(pedido.get("cliente_id"), {})
        nombre_cliente = f"{cliente.get('nombre', '')} {cliente.get('apellido', '')}".strip() or "Cliente"
        direccion = (pedido.get("direccion_entrega") or "").strip()
        if not pedido.get("detalle") or pedido.get("total_usd") is None:
            boton_recibo = (f'<button class="btn-enviar-recibo" type="button" data-id="{pedido_id}" '
                             'disabled title="Falta detalle histórico">Enviar recibo</button>')
        else:
            boton_recibo = f'<button class="btn-enviar-recibo" type="button" data-id="{pedido_id}">Enviar recibo</button>'
        observaciones = (pedido.get("observaciones_cadete") or "").strip()
        detalle_obs = (
            f'<br><span class="observacion-cadete">Observaciones: {html.escape(observaciones)}</span>'
            if observaciones else ""
        )
        aclaracion = _aclaracion_piso_depto(pedido)
        piso_depto = f'<br><span class="piso-depto">{html.escape(aclaracion)}</span>' if aclaracion else ""
        fecha = html.escape(pedido.get("fecha_entrega", ""))
        boton_fecha = (
            f'<button class="btn-editar-entrega" type="button" data-id="{pedido_id}" data-fecha="{fecha}" '
            'data-tipo="pedido">Editar fecha</button>'
        )
        boton_derivar_vlad = (
            f'<button class="btn-derivar-vlad" type="button" data-id="{pedido_id}" data-tipo="pedido">Derivar a Vlad</button>'
        )
        return (
            f'<div class="pedido-hoy"><div class="pedido-hoy-detalle"><strong>{html.escape(nombre_cliente)}{_monto_viaje_pedido(pedido)}</strong> · '
            f'{html.escape(cliente.get("celular") or "—")}{_html_direccion_entrega(direccion)}<br><span>{html.escape(_descripcion_pedido(pedido))}</span>'
            f'{piso_depto}{detalle_obs}<br><span class="total-cadete">Total a cobrar: U$D {_formatear_entero_ar(pedido.get("total_usd"))}</span></div>'
            f'<div class="pedido-acciones">{_boton_visto(pedido, "pedido")}{_boton_vamos(direccion, pedido_id, "pedido", pedido.get("lat"), pedido.get("lng"), cliente.get("celular"))}'
            f'{boton_fecha}{boton_derivar_vlad}{boton_recibo}{_boton_whatsapp_cliente(cliente.get("celular"))}</div></div>'
        )

    def _tarjeta_tarea_cadete(tarea):
        tarea_id = html.escape(tarea.get("id", ""))
        direccion = (tarea.get("direccion") or "").strip()
        cliente_tarea = clientes_por_id.get(tarea.get("cliente_id"), {})
        nombre_cliente = tarea.get("cliente_nombre") or ""
        detalle_cliente = f'<br><span>Cliente: {html.escape(nombre_cliente)}</span>' if nombre_cliente else ""
        observaciones = (tarea.get("observaciones_cadete") or "").strip()
        detalle_obs = (
            f'<br><span class="observacion-cadete">Observaciones: {html.escape(observaciones)}</span>'
            if observaciones else ""
        )
        fecha = html.escape(tarea.get("fecha_entrega", ""))
        boton_fecha = (
            f'<button class="btn-editar-entrega" type="button" data-id="{tarea_id}" data-fecha="{fecha}" '
            'data-tipo="tarea">Editar fecha</button>'
        )
        boton_derivar_vlad = (
            f'<button class="btn-derivar-vlad" type="button" data-id="{tarea_id}" data-tipo="tarea">Derivar a Vlad</button>'
        )
        texto_recibo = "Reenviar recibo" if tarea.get("id") in tareas_con_recibo else "Recibo"
        boton_recibo_manual = (
            f'<button class="btn-recibo-nota" type="button" data-id="{tarea_id}">{texto_recibo}</button>'
        )
        return (
            f'<div class="pedido-hoy"><div class="pedido-hoy-detalle">'
            f'<strong>Tarea: {html.escape(tarea.get("titulo") or "")}{_monto_viaje(tarea)}</strong>'
            f'{_html_direccion_entrega(direccion)}{detalle_cliente}<br><span>{html.escape(tarea.get("nota") or "")}</span>{detalle_obs}</div>'
            f'<div class="pedido-acciones">{_boton_visto(tarea, "tarea")}{_boton_vamos(direccion, tarea_id, "tarea", celular=cliente_tarea.get("celular"))}'
            f'{boton_fecha}{boton_derivar_vlad}{boton_recibo_manual}<button class="btn-completar-tarea" type="button" data-id="{tarea_id}">Completado</button>'
            f'{_boton_whatsapp_cliente(cliente_tarea.get("celular"))}</div></div>'
        )

    tarjetas = (
        [_tarjeta_pedido_cadete(pedido) for pedido in pedidos_hoy]
        + [_tarjeta_tarea_cadete(tarea) for tarea in tareas_hoy]
    )
    entregas_html = "".join(tarjetas) if tarjetas else (
        '<p class="vacio">No tenés entregas asignadas para hoy.</p>' if fecha_consulta == fecha_hoy
        else '<p class="vacio">No tenés entregas asignadas para ese día.</p>'
    )

    def _completada_en_ar(tarea):
        try:
            momento = datetime.fromisoformat(tarea.get("completada_en"))
        except (TypeError, ValueError):
            return None
        return momento.astimezone(entregas.ZONA_HORARIA)

    # Las notas completadas del día (por fecha de la nota o por el día en que se
    # tocó "Completado"), para poder restaurarlas si se completaron sin querer.
    tareas_completadas = sorted(
        (
            tarea for tarea in tareas
            if tarea.get("completada_en") and (
                tarea.get("fecha_entrega") == fecha_consulta
                or (_completada_en_ar(tarea) and _completada_en_ar(tarea).date().isoformat() == fecha_consulta)
            )
        ),
        key=lambda tarea: tarea.get("completada_en") or "",
        reverse=True,
    )

    def _tarjeta_tarea_completada(tarea):
        tarea_id = html.escape(tarea.get("id", ""))
        momento = _completada_en_ar(tarea)
        cuando = f" el {momento.strftime('%d/%m')} a las {momento.strftime('%H:%M')}" if momento else ""
        return (
            f'<div class="pedido-hoy tarea-completada"><div class="pedido-hoy-detalle">'
            f'<strong>Tarea: {html.escape(tarea.get("titulo") or "")}{_monto_viaje(tarea)}</strong>'
            f'<br><span>Para el {html.escape(_label_fecha_entrega(tarea.get("fecha_entrega") or ""))} · Completada{cuando}</span></div>'
            f'<div class="pedido-acciones"><button class="btn-restaurar-tarea" type="button" data-id="{tarea_id}">Restaurar</button></div></div>'
        )

    seccion_completadas = (
        f'<section class="pedidos-hoy tareas-completadas"><div class="pedidos-hoy-header">'
        f'<h2>Completadas ({len(tareas_completadas)})</h2></div>'
        + "".join(_tarjeta_tarea_completada(tarea) for tarea in tareas_completadas)
        + "</section>"
    ) if tareas_completadas else ""

    seccion_proximos = ""
    if fecha_consulta == fecha_hoy:
        pedidos_proximos = [
            pedido for pedido in pedidos
            if pedido.get("fecha_entrega", "") > fecha_hoy and not pedido.get("recibo_enviado_en")
        ]
        tareas_proximas = [
            tarea for tarea in tareas
            if tarea.get("fecha_entrega", "") > fecha_hoy and not tarea.get("completada_en")
        ]
        fechas_proximas = sorted({
            pedido.get("fecha_entrega") for pedido in pedidos_proximos
        } | {
            tarea.get("fecha_entrega") for tarea in tareas_proximas
        })
        proximos_html = "".join(
            f'<div class="proximos-dia"><h3>{html.escape(_label_fecha_entrega(fecha))}</h3>'
            + "".join(_tarjeta_pedido_cadete(pedido) for pedido in pedidos_proximos if pedido.get("fecha_entrega") == fecha)
            + "".join(_tarjeta_tarea_cadete(tarea) for tarea in tareas_proximas if tarea.get("fecha_entrega") == fecha)
            + "</div>"
            for fecha in fechas_proximas
        )
        total_proximos = len(pedidos_proximos) + len(tareas_proximas)
        if total_proximos:
            seccion_proximos = (
                f'<section class="pedidos-hoy proximos-dias"><div class="pedidos-hoy-header">'
                f'<h2>Próximos días ({total_proximos})</h2></div>{proximos_html}</section>'
            )

    try:
        saldo_alejo = saldo_cadete.resumen(saldo_cadete.listar(client, _slug_cadete(request)))["saldo_pendiente"]
        saldo_alejo_html = (
            f'<a class="saldo-cadete-titulo" href="/admin/cadete/saldo">'
            f'{"Cobrado por adelantado" if saldo_alejo < 0 else "Te debo"}: '
            f'<strong>$ {_formatear_entero_ar(abs(saldo_alejo))}</strong></a>'
        )
    except Exception:
        logger.exception("No se pudo calcular el saldo del cadete")
        saldo_alejo_html = ""
    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<title>Entregas asignadas</title>{_CADETE_PWA_HEAD}{_CADETE_ESTILO}{_CONFIRMAR_COMPLETADO_ESTILO}</head><body>
<div class="panel">
  <div class="panel-header">
    <h1>Entregas asignadas</h1>
    <div class="panel-header-acciones">
      <button id="btn-notificaciones" type="button" hidden>🔔 Activar notificaciones</button>
      <a class="btn-clientes" href="/admin/cadete/saldo">Saldo</a><a class="btn-clientes" href="/admin/cadete/papelera">Borrados</a><button id="salir">Cerrar sesión</button>
    </div>
  </div>
  {saldo_alejo_html}
  <div class="selector-fecha-cadete">
    <label for="fecha-cadete">Ver entregas del día</label>
    <input id="fecha-cadete" type="date" value="{fecha_consulta}">
  </div>
  <form id="form-nota-cadete" class="form-tarea-entrega">
    <button id="nota-toggle" class="tarea-toggle" type="button">+ Nueva nota</button>
    <button id="nota-cerrar" class="tarea-cerrar" type="button" hidden aria-label="Cerrar formulario de nota" title="Cerrar">✕</button>
    <div id="nota-campos" class="nota-campos" hidden>
      <input id="nota-titulo" required maxlength="200" placeholder="Nota">
      <label class="form-fecha-label" for="nota-fecha">Fecha de la nota</label>
      <input id="nota-fecha" type="date" required value="{fecha_consulta}" title="Fecha de la nota">
      <input id="nota-detalle" maxlength="1000" placeholder="Detalle opcional">
      <div class="tarea-direccion-wrap"><input id="nota-direccion" maxlength="500" placeholder="Agregar dirección (opcional)" autocomplete="off"><ul id="nota-direccion-sugerencias" class="tarea-direccion-sugerencias" role="listbox" aria-label="Sugerencias de dirección" hidden></ul></div>
      <label class="nota-derivar-vlad-label"><input type="checkbox" id="nota-derivar-vlad"> Derivar a Vlad</label>
      <button type="submit">Agregar nota</button>
    </div>
  </form>
  {_punto_encuentro_html(_punto_encuentro(client, fecha_consulta), fecha_consulta, "Punto de encuentro con Vlad")}
  <section class="pedidos-hoy"><div class="pedidos-hoy-header"><h2>Pendientes para {'hoy' if fecha_consulta == fecha_hoy else html.escape(_label_fecha_entrega(fecha_consulta))} ({len(pedidos_hoy) + len(tareas_hoy)})</h2></div>{entregas_html}</section>
  {seccion_proximos}
  {seccion_completadas}
</div>
{_CONFIRMAR_COMPLETADO_HTML}
<div class="modal-series" id="modal-series" hidden><div class="modal-series-contenido" role="dialog" aria-modal="true" aria-labelledby="series-titulo"><h2 id="series-titulo">Fotos de números de serie</h2><p>Sacá o seleccioná todas las fotos antes de enviar el recibo.</p><div id="series-fotos" class="series-fotos"></div><div class="series-acciones"><button id="series-agregar" type="button">Agregar foto</button><button id="series-cancelar" type="button">Cancelar</button><button id="series-enviar" type="button">Enviar recibo</button></div></div></div>
<div class="modal-direccion-cadete" id="modal-direccion-cadete" hidden><div class="modal-direccion-cadete-contenido" role="dialog" aria-modal="true" aria-labelledby="direccion-cadete-titulo"><h2 id="direccion-cadete-titulo">Dirección de entrega</h2><div class="tarea-direccion-wrap"><input id="direccion-cadete-input" type="text" maxlength="500" placeholder="Ej.: Av. Colón 123, Córdoba" autocomplete="off"><ul id="direccion-cadete-sugerencias" class="tarea-direccion-sugerencias" role="listbox" aria-label="Sugerencias de dirección" hidden></ul></div><div class="piso-depto-fila" id="piso-depto-cadete"><input id="piso-cadete-input" type="text" maxlength="20" placeholder="Piso (opcional)" aria-label="Piso"><input id="depto-cadete-input" type="text" maxlength="20" placeholder="Depto (opcional)" aria-label="Departamento"></div><div class="direccion-acciones"><button id="direccion-cadete-cancelar" type="button">Cancelar</button><button id="direccion-cadete-guardar" type="button">Guardar dirección</button></div></div></div>
<div class="modal-recibo-manual" id="modal-recibo-manual" hidden><div class="modal-recibo-manual-contenido" role="dialog" aria-modal="true" aria-labelledby="recibo-manual-titulo">
  <button id="recibo-manual-cerrar" class="modal-recibo-manual-cerrar" type="button" aria-label="Cerrar" title="Cerrar">✕</button>
  <h2 id="recibo-manual-titulo">Generar recibo</h2>
  <label for="recibo-manual-nombre">Nombre</label>
  <input id="recibo-manual-nombre" placeholder="Nombre del cliente">
  <label for="recibo-manual-email">Email</label>
  <input id="recibo-manual-email" type="email" placeholder="email@ejemplo.com">
  <label for="recibo-manual-item-buscar">Agregar ítem</label>
  <div class="recibo-manual-buscador">
    <input id="recibo-manual-item-buscar" autocomplete="off" placeholder="Escribí para buscar en el catálogo">
    <ul id="recibo-manual-sugerencias" class="recibo-manual-sugerencias" role="listbox" hidden></ul>
  </div>
  <ul id="recibo-manual-items" class="recibo-manual-items"></ul>
  <div class="recibo-manual-total">Total: US$ <span id="recibo-manual-total">0</span></div>
  <div class="series-acciones">
    <button id="recibo-manual-agregar-foto" type="button">Agregar foto</button>
    <button id="recibo-manual-cancelar" type="button">Cancelar</button>
    <button id="recibo-manual-enviar" type="button">Enviar</button>
  </div>
</div></div>
<script>
document.getElementById("salir").addEventListener("click", async () => {{
  await fetch("/admin/cadete/logout", {{ method: "POST" }});
  location.reload();
}});
document.getElementById("fecha-cadete").addEventListener("change", (e) => {{
  guardarBorrador_nota();
  location.href = `/admin/cadete?fecha=${{e.target.value}}`;
}});
document.getElementById("nota-toggle").addEventListener("click", (e) => {{
  e.currentTarget.hidden = true;
  document.getElementById("nota-campos").hidden = false;
  document.getElementById("nota-cerrar").hidden = false;
  document.getElementById("nota-titulo").focus();
}});
document.getElementById("nota-cerrar").addEventListener("click", () => {{
  document.getElementById("form-nota-cadete").reset();
  document.getElementById("nota-campos").hidden = true;
  document.getElementById("nota-cerrar").hidden = true;
  document.getElementById("nota-toggle").hidden = false;
}});
document.getElementById("form-nota-cadete").addEventListener("submit", async (e) => {{
  e.preventDefault();
  const r = await fetch("/admin/tareas-entrega", {{
    method:"POST", headers:{{"Content-Type":"application/json"}},
    body:JSON.stringify({{
      fecha_entrega:document.getElementById("nota-fecha").value,
      titulo:document.getElementById("nota-titulo").value,
      nota:document.getElementById("nota-detalle").value,
      direccion:document.getElementById("nota-direccion").value,
      derivar_a_vlad:document.getElementById("nota-derivar-vlad").checked,
      desde_panel_cadete:true,
    }}),
  }});
  if (!r.ok) {{ await TTRAdminAviso("No se pudo crear la nota."); return; }}
  borrarBorrador_nota();
  location.href = `/admin/cadete?fecha=${{document.getElementById("nota-fecha").value}}`;
}});
// Borrador del formulario: cambiar el día de consulta recarga la página;
// si había algo a medio cargar, se guarda y se restaura en el día nuevo.
const BORRADOR_nota = "ttra_borrador_nota";
const CAMPOS_nota = ["nota-titulo", "nota-fecha", "nota-detalle", "nota-direccion", "nota-derivar-vlad"];
function guardarBorrador_nota() {{
  if (!(!document.getElementById("nota-campos").hidden)) return;
  const datos = {{}};
  CAMPOS_nota.forEach((id) => {{ const el = document.getElementById(id); if (el) datos[id] = el.type === "checkbox" ? el.checked : el.value; }});
  try {{ sessionStorage.setItem(BORRADOR_nota, JSON.stringify(datos)); }} catch {{}}
}}
function borrarBorrador_nota() {{ try {{ sessionStorage.removeItem(BORRADOR_nota); }} catch {{}} }}
(() => {{
  let datos = null;
  try {{ datos = JSON.parse(sessionStorage.getItem(BORRADOR_nota) || "null"); }} catch {{}}
  borrarBorrador_nota();
  if (!datos) return;
  document.getElementById("nota-toggle").click();
  CAMPOS_nota.forEach((id) => {{ const el = document.getElementById(id); if (!el || !(id in datos)) return; if (el.type === "checkbox") el.checked = datos[id]; else el.value = datos[id]; }});
}})();

document.querySelectorAll(".btn-direcciones").forEach((btn) => {{
  btn.addEventListener("click", () => {{
    window.open(btn.dataset.maps, "_blank", "noopener");
    if (btn.dataset.whatsapp) location.href = btn.dataset.whatsapp;
  }});
}});
let direccionCadeteActiva = null;
const modalDireccionCadete = document.getElementById("modal-direccion-cadete");
const campoDireccionCadete = document.getElementById("direccion-cadete-input");
document.querySelectorAll(".btn-agregar-direccion-cadete").forEach((btn) => {{
  btn.addEventListener("click", () => {{
    direccionCadeteActiva = {{ id: btn.dataset.id, tipo: btn.dataset.tipo }};
    campoDireccionCadete.value = "";
    // Piso/depto solo para pedidos: las notas manuales no los guardan.
    document.getElementById("piso-depto-cadete").hidden = btn.dataset.tipo === "tarea";
    document.getElementById("piso-cadete-input").value = "";
    document.getElementById("depto-cadete-input").value = "";
    document.getElementById("direccion-cadete-sugerencias").hidden = true;
    modalDireccionCadete.hidden = false;
    campoDireccionCadete.focus();
  }});
}});
document.getElementById("direccion-cadete-cancelar").addEventListener("click", () => {{
  direccionCadeteActiva = null;
  modalDireccionCadete.hidden = true;
}});
document.getElementById("direccion-cadete-guardar").addEventListener("click", async () => {{
  if (!direccionCadeteActiva) return;
  const direccion = campoDireccionCadete.value.trim();
  if (!direccion) {{ campoDireccionCadete.focus(); return; }}
  const boton = document.getElementById("direccion-cadete-guardar");
  boton.disabled = true;
  const destino = direccionCadeteActiva.tipo === "tarea"
    ? `/admin/tareas-entrega/${{direccionCadeteActiva.id}}/direccion`
    : `/admin/pedidos/${{direccionCadeteActiva.id}}/direccion`;
  const r = await fetch(destino, {{
    method: "PUT", headers: {{"Content-Type": "application/json"}},
    body: JSON.stringify(direccionCadeteActiva.tipo === "tarea"
      ? {{direccion_entrega: direccion}}
      : {{direccion_entrega: direccion, piso_entrega: document.getElementById("piso-cadete-input").value.trim(), depto_entrega: document.getElementById("depto-cadete-input").value.trim()}}),
  }});
  const datos = await r.json().catch(() => ({{}}));
  if (!r.ok) {{ await TTRAdminAviso(datos.error || "No se pudo guardar la dirección."); boton.disabled = false; return; }}
  location.reload();
}});
{_CONFIRMAR_COMPLETADO_JS}
document.querySelectorAll(".btn-restaurar-tarea").forEach((btn) => {{
  btn.addEventListener("click", async () => {{
    btn.disabled = true;
    const r = await fetch(`/admin/tareas-entrega/${{btn.dataset.id}}/restaurar`, {{ method:"POST" }});
    if (!r.ok) {{ await TTRAdminAviso("No se pudo restaurar la tarea."); btn.disabled = false; return; }}
    location.reload();
  }});
}});
document.querySelectorAll(".btn-visto:not(.visto)").forEach((btn) => {{
  btn.addEventListener("click", async () => {{
    btn.disabled = true;
    const ruta = btn.dataset.tipo === "pedido"
      ? `/admin/pedidos/${{btn.dataset.id}}/visto`
      : `/admin/tareas-entrega/${{btn.dataset.id}}/visto`;
    const r = await fetch(ruta, {{ method:"POST" }});
    if (!r.ok) {{
      const err = await r.json().catch(() => ({{}}));
      await TTRAdminAviso(`No se pudo marcar como visto${{err.detail ? ": " + err.detail : "."}}`);
      btn.disabled = false;
      return;
    }}
    btn.classList.add("visto");
    btn.textContent = "✓ Visto";
  }});
}});
document.querySelectorAll(".btn-derivar-vlad").forEach((btn) => {{
  btn.addEventListener("click", async () => {{
    const esPedido = btn.dataset.tipo === "pedido";
    if (!await TTRAdminConfirmar(`¿Devolverle ${{esPedido ? "este pedido" : "esta nota"}} a Vlad?`)) return;
    btn.disabled = true;
    const ruta = esPedido
      ? `/admin/pedidos/${{btn.dataset.id}}/derivar`
      : `/admin/tareas-entrega/${{btn.dataset.id}}/derivar`;
    const r = await fetch(ruta, {{
      method:"PUT", headers:{{"Content-Type":"application/json"}}, body:JSON.stringify({{derivado:false}}),
    }});
    if (!r.ok) {{ await TTRAdminAviso(`No se pudo derivar ${{esPedido ? "el pedido" : "la nota"}}.`); btn.disabled = false; return; }}
    location.reload();
  }});
}});
document.querySelectorAll(".btn-editar-entrega").forEach((btn) => {{
  btn.addEventListener("click", async () => {{
    const fecha = await TTRAdminPedir("Nueva fecha de entrega (AAAA-MM-DD)", btn.dataset.fecha);
    if (!fecha || fecha === btn.dataset.fecha) return;
    btn.disabled = true;
    const ruta = btn.dataset.tipo === "pedido"
      ? `/admin/pedidos/${{btn.dataset.id}}/fecha-entrega`
      : `/admin/tareas-entrega/${{btn.dataset.id}}/fecha-entrega`;
    const r = await fetch(ruta, {{
      method: "PUT", headers: {{"Content-Type": "application/json"}}, body: JSON.stringify({{fecha_entrega: fecha}}),
    }});
    const datos = await r.json().catch(() => ({{}}));
    if (!r.ok) {{ await TTRAdminAviso(datos.error || "No se pudo editar la fecha de entrega."); btn.disabled = false; return; }}
    location.reload();
  }});
}});
async function comprimirFotoSerie(archivo) {{
  const imagen = await createImageBitmap(archivo);
  const escala = Math.min(1, 1600 / Math.max(imagen.width, imagen.height));
  const lienzo = document.createElement("canvas");
  lienzo.width = Math.round(imagen.width * escala); lienzo.height = Math.round(imagen.height * escala);
  lienzo.getContext("2d").drawImage(imagen, 0, 0, lienzo.width, lienzo.height);
  const blob = await new Promise((ok) => lienzo.toBlob(ok, "image/jpeg", .75));
  return new File([blob], "numero-serie.jpg", {{ type:"image/jpeg" }});
}}
let pedidoReciboActivo = null;
let fotosSerie = [];
const modalSeries = document.getElementById("modal-series");
const vistaFotosSerie = document.getElementById("series-fotos");
function renderFotosSerie() {{
  vistaFotosSerie.innerHTML = fotosSerie.map((foto, indice) => `<div class="serie-foto"><img src="${{URL.createObjectURL(foto)}}" alt="Foto de número de serie ${{indice + 1}}"><button type="button" data-indice="${{indice}}" aria-label="Quitar foto">×</button></div>`).join("");
  vistaFotosSerie.querySelectorAll("button").forEach((boton) => boton.addEventListener("click", () => {{ fotosSerie.splice(Number(boton.dataset.indice), 1); renderFotosSerie(); }}));
}}
function agregarFotoSerie() {{
  const selector = Object.assign(document.createElement("input"), {{ type:"file", accept:"image/*", capture:"environment" }});
  selector.addEventListener("change", async () => {{ if (selector.files?.[0]) {{ fotosSerie.push(await comprimirFotoSerie(selector.files[0])); renderFotosSerie(); }} }});
  selector.click();
}}
document.querySelectorAll(".btn-enviar-recibo").forEach((btn) => {{
  btn.addEventListener("click", async () => {{
    pedidoReciboActivo = btn; fotosSerie = []; renderFotosSerie(); modalSeries.hidden = false;
  }});
}});
document.getElementById("series-agregar").addEventListener("click", agregarFotoSerie);
document.getElementById("series-cancelar").addEventListener("click", () => {{ modalSeries.hidden = true; }});
document.getElementById("series-enviar").addEventListener("click", async () => {{
  if (!pedidoReciboActivo) return;
  const boton = document.getElementById("series-enviar"); boton.disabled = true; boton.textContent = "Enviando...";
  const adjuntos = new FormData(); fotosSerie.forEach((foto) => adjuntos.append("fotos", foto));
  const r = await fetch(`/admin/pedidos/${{pedidoReciboActivo.dataset.id}}/recibo`, {{ method:"POST", body:adjuntos }});
  const respuesta = await r.json().catch(() => ({{}}));
  if (!r.ok) {{ await TTRAdminAviso(respuesta.error || "No se pudo enviar el recibo."); boton.disabled = false; boton.textContent = "Enviar recibo"; modalSeries.hidden = true; return; }}
  location.reload();
}});
let catalogoRecibo = null;
async function cargarCatalogoRecibo() {{
  if (catalogoRecibo) return catalogoRecibo;
  const r = await fetch("/api/catalogo");
  const datos = await r.json().catch(() => ({{}}));
  catalogoRecibo = Object.values(datos.secciones || {{}}).flat();
  return catalogoRecibo;
}}
let itemsReciboManual = [];
let fotosReciboManual = [];
let tareaReciboManualActiva = null;
const modalReciboManual = document.getElementById("modal-recibo-manual");
function renderItemsReciboManual() {{
  const lista = document.getElementById("recibo-manual-items");
  lista.replaceChildren(...itemsReciboManual.map((item, indice) => {{
    const li = document.createElement("li");
    const span = document.createElement("span");
    span.textContent = item.nombre;
    const input = document.createElement("input");
    input.type = "number";
    input.inputMode = "decimal";
    input.min = "0";
    input.step = "0.01";
    input.value = item.precio_usd;
    input.dataset.indice = indice;
    input.className = "recibo-manual-precio";
    input.addEventListener("input", () => {{
      itemsReciboManual[Number(input.dataset.indice)].precio_usd = Number(input.value) || 0;
      actualizarTotalReciboManual();
    }});
    const boton = document.createElement("button");
    boton.type = "button";
    boton.dataset.indice = indice;
    boton.setAttribute("aria-label", "Quitar ítem");
    boton.textContent = "×";
    boton.addEventListener("click", () => {{
      itemsReciboManual.splice(Number(boton.dataset.indice), 1);
      renderItemsReciboManual();
      actualizarTotalReciboManual();
    }});
    li.append(span, input, boton);
    return li;
  }}));
}}
function actualizarTotalReciboManual() {{
  const total = itemsReciboManual.reduce((suma, item) => suma + (Number(item.precio_usd) || 0), 0);
  document.getElementById("recibo-manual-total").textContent = total.toFixed(2);
}}
const buscadorReciboManual = document.getElementById("recibo-manual-item-buscar");
const sugerenciasReciboManual = document.getElementById("recibo-manual-sugerencias");
buscadorReciboManual.addEventListener("input", async () => {{
  const texto = buscadorReciboManual.value.trim().toLowerCase();
  if (!texto) {{ sugerenciasReciboManual.hidden = true; return; }}
  const catalogo = await cargarCatalogoRecibo();
  const coincidencias = catalogo.filter((p) => (p.nombre || "").toLowerCase().includes(texto)).slice(0, 8);
  sugerenciasReciboManual.replaceChildren(...coincidencias.map((p, indice) => {{
    const li = document.createElement("li");
    li.dataset.indice = indice;
    li.dataset.nombre = p.nombre;
    li.dataset.usd = p.usd ?? 0;
    li.textContent = `${{p.nombre}} — US$ ${{p.usd ?? 0}}`;
    li.addEventListener("click", () => {{
      itemsReciboManual.push({{ nombre: li.dataset.nombre, precio_usd: Number(li.dataset.usd) || 0 }});
      renderItemsReciboManual();
      actualizarTotalReciboManual();
      buscadorReciboManual.value = "";
      sugerenciasReciboManual.hidden = true;
    }});
    return li;
  }}));
  sugerenciasReciboManual.hidden = coincidencias.length === 0;
}});
document.getElementById("recibo-manual-agregar-foto").addEventListener("click", () => {{
  const selector = Object.assign(document.createElement("input"), {{ type:"file", accept:"image/*", capture:"environment" }});
  selector.addEventListener("change", async () => {{
    if (selector.files?.[0]) fotosReciboManual.push(await comprimirFotoSerie(selector.files[0]));
  }});
  selector.click();
}});
document.querySelectorAll(".btn-recibo-nota").forEach((btn) => {{
  btn.addEventListener("click", () => {{
    tareaReciboManualActiva = btn.dataset.id;
    itemsReciboManual = []; fotosReciboManual = [];
    document.getElementById("recibo-manual-nombre").value = "";
    document.getElementById("recibo-manual-email").value = "";
    renderItemsReciboManual(); actualizarTotalReciboManual();
    modalReciboManual.hidden = false;
  }});
}});
document.getElementById("recibo-manual-cancelar").addEventListener("click", () => {{ modalReciboManual.hidden = true; }});
document.getElementById("recibo-manual-cerrar").addEventListener("click", () => {{ modalReciboManual.hidden = true; }});
document.getElementById("recibo-manual-enviar").addEventListener("click", async () => {{
  if (!tareaReciboManualActiva) return;
  const boton = document.getElementById("recibo-manual-enviar");
  const nombre = document.getElementById("recibo-manual-nombre").value.trim();
  const email = document.getElementById("recibo-manual-email").value.trim();
  if (!nombre || !email) {{ await TTRAdminAviso("Completá nombre y email."); return; }}
  if (itemsReciboManual.length === 0) {{ await TTRAdminAviso("Agregá al menos un ítem."); return; }}
  boton.disabled = true; boton.textContent = "Enviando...";
  const cuerpo = new FormData();
  cuerpo.append("nombre", nombre);
  cuerpo.append("email", email);
  cuerpo.append("items", JSON.stringify(itemsReciboManual));
  fotosReciboManual.forEach((foto) => cuerpo.append("fotos", foto));
  const r = await fetch(`/admin/tareas-entrega/${{tareaReciboManualActiva}}/recibo-manual`, {{ method:"POST", body:cuerpo }});
  const respuesta = await r.json().catch(() => ({{}}));
  boton.disabled = false; boton.textContent = "Enviar";
  if (!r.ok) {{ await TTRAdminAviso(respuesta.error || "No se pudo enviar el recibo."); return; }}
  modalReciboManual.hidden = true;
  await TTRAdminAviso(`Recibo ${{respuesta.recibo_id}} enviado.`);
}});
let apiPlacesCadete;
async function cargarApiPlacesCadete() {{
  if (apiPlacesCadete !== undefined) return apiPlacesCadete;
  apiPlacesCadete = fetch("/api/configuracion-publica")
    .then((respuesta) => respuesta.ok ? respuesta.json() : {{}})
    .then(async (configuracion) => {{
      if (!configuracion.google_maps_api_key) return null;
      await new Promise((resolver, rechazar) => {{
        const script = document.createElement("script");
        script.src = `https://maps.googleapis.com/maps/api/js?key=${{encodeURIComponent(configuracion.google_maps_api_key)}}&libraries=places&v=weekly`;
        script.async = true;
        script.onload = resolver;
        script.onerror = rechazar;
        document.head.append(script);
      }});
      return google.maps.importLibrary("places");
    }})
    .catch((error) => {{ console.error("No se pudo cargar Google Places", error); return null; }});
  return apiPlacesCadete;
}}
function activarAutocompleteDireccionCadete(input, lista) {{
  if (!input || !lista) return;
  let temporizador;
  function ocultar() {{ lista.replaceChildren(); lista.hidden = true; }}
  async function mostrar(texto) {{
    const places = await cargarApiPlacesCadete();
    if (!places || texto !== input.value.trim()) return;
    const {{ AutocompleteSuggestion }} = places;
    const {{ suggestions }} = await AutocompleteSuggestion.fetchAutocompleteSuggestions({{
      input: texto,
      includedRegionCodes: ["ar"],
    }}).catch((error) => {{ console.error("Autocomplete de direccion fallo", error); return {{ suggestions: [] }}; }});
    if (texto !== input.value.trim() || !suggestions?.length) {{ ocultar(); return; }}
    lista.replaceChildren(...suggestions.slice(0, 5).map(({{ placePrediction }}) => {{
      const item = document.createElement("li");
      const boton = document.createElement("button");
      boton.type = "button";
      boton.textContent = placePrediction.text.text;
      boton.addEventListener("click", async () => {{
        const place = placePrediction.toPlace();
        await place.fetchFields({{ fields: ["formattedAddress"] }});
        input.value = place.formattedAddress || placePrediction.text.text;
        ocultar();
      }});
      item.append(boton);
      return item;
    }}));
    lista.hidden = false;
  }}
  input.addEventListener("input", () => {{
    clearTimeout(temporizador);
    const texto = input.value.trim();
    if (texto.length < 3) {{ ocultar(); return; }}
    temporizador = setTimeout(() => {{ mostrar(texto).catch(ocultar); }}, 250);
  }});
  document.addEventListener("pointerdown", (evento) => {{
    if (lista.hidden) return;
    if (evento.target === input || lista.contains(evento.target)) return;
    ocultar();
  }});
}}
activarAutocompleteDireccionCadete(document.getElementById("nota-direccion"), document.getElementById("nota-direccion-sugerencias"));
activarAutocompleteDireccionCadete(document.getElementById("direccion-cadete-input"), document.getElementById("direccion-cadete-sugerencias"));
{_punto_encuentro_js("activarAutocompleteDireccionCadete")}

// --- Notificaciones push: avisa en el celu cuando Vlad asigna un pedido o
// una nota, sin tener la app abierta (ver web/push_cadete.py). Botón oculto
// por default: solo se muestra si el navegador soporta push y todavía no
// está suscripto (o el permiso no fue denegado de forma permanente).
function urlBase64ToUint8Array(base64String) {{
  const padding = "=".repeat((4 - (base64String.length % 4)) % 4);
  const base64 = (base64String + padding).replace(/-/g, "+").replace(/_/g, "/");
  const rawData = atob(base64);
  return Uint8Array.from([...rawData].map((c) => c.charCodeAt(0)));
}}

async function initNotificacionesCadete() {{
  const btn = document.getElementById("btn-notificaciones");
  if (!btn || !("serviceWorker" in navigator) || !("PushManager" in window)) return;
  if (Notification.permission === "denied") return;

  const reg = await navigator.serviceWorker.ready;
  const suscripcionActual = await reg.pushManager.getSubscription();
  if (suscripcionActual && Notification.permission === "granted") return; // ya activo

  btn.hidden = false;
  btn.addEventListener("click", async () => {{
    btn.disabled = true;
    try {{
      const permiso = await Notification.requestPermission();
      if (permiso !== "granted") {{ btn.disabled = false; return; }}
      const r = await fetch("/admin/cadete/push/vapid-public-key");
      if (!r.ok) {{ await TTRAdminAviso("Notificaciones no configuradas todavía."); btn.disabled = false; return; }}
      const {{ publicKey }} = await r.json();
      const sub = await reg.pushManager.subscribe({{
        userVisibleOnly: true,
        applicationServerKey: urlBase64ToUint8Array(publicKey),
      }});
      await fetch("/admin/cadete/push/suscribir", {{
        method: "POST", headers: {{"Content-Type": "application/json"}},
        body: JSON.stringify(sub.toJSON()),
      }});
      btn.hidden = true;
    }} catch (e) {{
      console.error("No se pudo activar notificaciones", e);
      btn.disabled = false;
    }}
  }});
}}
initNotificacionesCadete();
</script>
{_ADMIN_CLIENTES_PWA_SCRIPT}
</body></html>"""


@app.get("/admin/clientes/{cliente_id}/historial", response_class=HTMLResponse)
def admin_clientes_historial(cliente_id: str, request: Request):
    if not _clientes_admin_activo(request):
        return RedirectResponse("/admin/clientes")

    client = get_client()
    filas_cliente = client.table("clientes").select("*").eq("id", cliente_id).execute().data
    if not filas_cliente:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    cliente = filas_cliente[0]
    nombre_cliente = f"{cliente.get('nombre', '')} {cliente.get('apellido', '')}".strip()

    filas_pedidos = client.table("pedidos").select("*").eq("cliente_id", cliente_id).execute().data
    filas_pedidos = [p for p in filas_pedidos if _activo(p)]
    filas_pedidos.sort(key=lambda p: p.get("fecha", ""), reverse=True)
    try:
        filas_interacciones = client.table("interacciones_cliente").select("*").eq("cliente_id", cliente_id).execute().data
    except Exception:
        filas_interacciones = []
    filas_interacciones.sort(
        key=lambda i: ((i.get("fecha", "") or "")[:10], i.get("fecha", "") or ""),
        reverse=True,
    )
    ranking_consultados = _ranking_productos_consultados(filas_interacciones)

    def _tipo_evento_label(tipo):
        return {
            "view_item": "view item",
            "select_product": "view item",
            "view_product": "view item",
        }.get(tipo, tipo or "Interacción")

    def _detalle_interaccion(fila):
        producto = (fila.get("producto_nombre") or "").strip()
        return html.escape(producto) if producto else "—"

    if not filas_pedidos:
        filas_pedidos_html = '<tr><td colspan="5" class="vacio">Este cliente todavía no tiene pedidos confirmados.</td></tr>'
    else:
        def _fila_pedido(fila):
            fecha, dia, hora = _formatear_fecha_ar(fila.get("fecha", ""))
            productos_fila = [p for p in (fila.get("productos") or []) if p]
            detalle = html.escape(" | ".join(productos_fila)) or "—"
            return (
                f'<tr data-campaign-item="{detalle}" data-campaign-source="pedido" '
                f'data-campaign-products="{html.escape(json.dumps(productos_fila))}">'
                f'<td class="col-check"><input type="checkbox" class="chk-mailing" '
                f'aria-label="Seleccionar pedido confirmado"></td>'
                f"<td>{fecha}</td><td>{dia}</td><td>{hora}</td><td>{detalle}</td></tr>"
            )

        filas_pedidos_html = "".join(_fila_pedido(fila) for fila in filas_pedidos)

    if not filas_interacciones:
        filas_interacciones_html = '<tr><td colspan="6" class="vacio">Este cliente todavía no tiene historial de vistas registrado.</td></tr>'
    else:
        def _fila_interaccion(fila):
            fecha, dia, hora = _formatear_fecha_ar(fila.get("fecha", ""))
            evento = html.escape(_tipo_evento_label(fila.get('tipo_evento', '')))
            detalle = _detalle_interaccion(fila)
            productos_fila = [fila.get("producto_nombre")] if fila.get("producto_nombre") else []
            return (
                f'<tr data-campaign-item="{evento} — {detalle}" data-campaign-source="vista" '
                f'data-campaign-products="{html.escape(json.dumps(productos_fila))}">'
                f'<td class="col-check"><input type="checkbox" class="chk-mailing" '
                f'aria-label="Seleccionar interacción"></td>'
                f"<td>{fecha}</td><td>{dia}</td><td>{hora}</td>"
                f"<td>{evento}</td><td>{detalle}</td></tr>"
            )

        filas_interacciones_html = "".join(_fila_interaccion(fila) for fila in filas_interacciones)

    if not ranking_consultados:
        filas_consultados_html = '<tr><td colspan="4" class="vacio">Todavía no hay productos consultados para ordenar.</td></tr>'
    else:
        def _fila_consultado(fila):
            fecha, dia, hora = _formatear_fecha_ar(fila.get("ultima_fecha", ""))
            producto = html.escape(fila.get("producto", "")) or "—"
            return (
                f'<tr data-campaign-item="{producto}" data-campaign-source="ranking" '
                f'data-campaign-products="{html.escape(json.dumps([fila.get("producto", "")]))}">'
                f'<td class="col-check"><input type="checkbox" class="chk-mailing" '
                f'aria-label="Seleccionar producto consultado"></td>'
                f"<td>{producto}</td><td>{fila.get('vistas', 0)}</td><td>{fecha} {hora}</td></tr>"
            )

        filas_consultados_html = "".join(_fila_consultado(fila) for fila in ranking_consultados)

    email_cliente = html.escape(cliente.get("email", "") or "")
    try:
        saldo_actual = saldo_favor.saldo(client, cliente_id)
        filas_saldo = saldo_favor.movimientos(client, cliente_id)[:10]
    except Exception:
        logger.exception("No se pudo leer el saldo a favor del cliente %s", cliente_id)
        saldo_actual, filas_saldo = None, []
    movimientos_saldo_html = "".join(
        f'<tr><td>{html.escape(" ".join(_formatear_fecha_ar(m.get("creado_en"))[::2]))}</td>'
        f'<td>{"+" if float(m.get("monto_usd") or 0) > 0 else "−"} {saldo_favor.formatear(abs(float(m.get("monto_usd") or 0)))}</td>'
        f'<td>{html.escape(m.get("motivo") or "")}</td></tr>'
        for m in filas_saldo
    )
    saldo_html = (
        f'''<section class="subseccion" id="saldo-favor">
    <h2>Saldo a favor</h2>
    <p>Si el cliente pagó de más, anotalo acá: queda a su favor hasta su próxima compra y se descuenta solo cuando le enviás el recibo.</p>
    <p><strong id="saldo-favor-actual">{saldo_favor.formatear(saldo_actual)}</strong></p>
    <form id="form-saldo-favor" class="form-saldo-favor">
      <label>Monto en USD <input type="number" id="saldo-favor-monto" inputmode="decimal" step="0.01" required></label>
      <label>Motivo <input type="text" id="saldo-favor-motivo" maxlength="200" required placeholder="Ej: pagó de más en la compra del 12/12"></label>
      <button type="submit">Anotar saldo</button>
      <p id="saldo-favor-estado" role="status"></p>
    </form>
    <div class="tabla-scroll"><table><thead><tr><th>Fecha</th><th>Monto</th><th>Motivo</th></tr></thead><tbody>{movimientos_saldo_html}</tbody></table></div>
    <p class="scroll-hint">Un monto negativo corrige un saldo cargado de más.</p>
  </section>'''
        if saldo_actual is not None else ""
    )

    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<title>Historial — {html.escape(nombre_cliente)}</title>{_ADMIN_CLIENTES_PWA_HEAD}{_ADMIN_CLIENTES_ESTILO}</head><body>
<div class="panel">
  <div class="panel-header">
    <h1>Historial de {html.escape(nombre_cliente) or "cliente"}</h1>
    <a class="volver admin-volver ttra-volver ttra-volver-flecha" href="/admin/clientes/lista" aria-label="Volver" title="Volver"><svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M19 12H5M11 6l-6 6 6 6"/></svg></a>
  </div>
  {saldo_html}
  <section class="subseccion">
    <h2>Pedidos confirmados</h2>
    <p>Acá ves todo lo que el cliente cargó al carrito y confirmó.</p>
    <p class="scroll-hint">Deslizá para ver todas las columnas →</p>
    <div class="tabla-scroll tabla-historial"><table>
      <thead><tr><th class="col-check"></th><th>Fecha</th><th>Día</th><th>Hora</th><th>Productos</th></tr></thead>
      <tbody>{filas_pedidos_html}</tbody>
    </table></div>
  </section>
  <section class="subseccion">
    <h2>Productos más consultados</h2>
    <p>Ranking por cantidad de vistas de este cliente, ordenado de mayor a menor para decidir mejor el mailing.</p>
    <p class="scroll-hint">Deslizá para ver todas las columnas →</p>
    <div class="tabla-scroll tabla-historial"><table>
      <thead><tr><th class="col-check"></th><th>Producto</th><th>Vistas</th><th>Última vista</th></tr></thead>
      <tbody>{filas_consultados_html}</tbody>
    </table></div>
  </section>
  <section class="subseccion">
    <h2>Historial de vistas</h2>
    <p>Acá ves todas las interacciones de navegación, vistas e íconos que tocó el cliente.</p>
    <p class="scroll-hint">Deslizá para ver todas las columnas →</p>
    <div class="tabla-scroll tabla-historial"><table>
      <thead><tr><th class="col-check"></th><th>Fecha</th><th>Día</th><th>Hora</th><th>Evento</th><th>Detalle</th></tr></thead>
      <tbody>{filas_interacciones_html}</tbody>
    </table></div>
  </section>
  <div class="acciones-mailing">
    <button id="btn-preparar-mailing" {'disabled' if not email_cliente else ''}>Enviar mailing</button>
    <span id="mailing-ayuda">{'Seleccioná productos o vistas y se envía una oferta por mail si siguen disponibles en catálogo.' if email_cliente else 'Este cliente no tiene email disponible para mailing.'}</span>
  </div>
</div>
<script>
const btnMailing = document.getElementById("btn-preparar-mailing");
const checksMailing = [...document.querySelectorAll(".chk-mailing")];
const emailCliente = {_json_para_script(cliente.get("email", "") or "")};
const nombreCliente = {_json_para_script(nombre_cliente or "cliente")};
const clienteId = {_json_para_script(cliente.get("id", ""))};

const formSaldo = document.getElementById("form-saldo-favor");
if (formSaldo) {{
  formSaldo.addEventListener("submit", async (e) => {{
    e.preventDefault();
    const estado = document.getElementById("saldo-favor-estado");
    estado.textContent = "Guardando…";
    try {{
      const r = await fetch(`/admin/clientes/${{encodeURIComponent(clienteId)}}/saldo-favor`, {{
        method: "POST", headers: {{"Content-Type": "application/json"}},
        body: JSON.stringify({{monto_usd: Number(document.getElementById("saldo-favor-monto").value),
                              motivo: document.getElementById("saldo-favor-motivo").value}})
      }});
      const d = await r.json().catch(() => ({{}}));
      if (!r.ok) throw new Error(d.detail || "No se pudo guardar el saldo.");
      location.reload();
    }} catch (err) {{
      estado.textContent = err.message;
    }}
  }});
}}

function filasSeleccionadas() {{
  return checksMailing
    .filter((chk) => chk.checked)
    .map((chk) => chk.closest("tr"))
    .filter(Boolean);
}}

function actualizarEstadoMailing() {{
  if (!btnMailing || !emailCliente) return;
  btnMailing.disabled = filasSeleccionadas().length === 0;
}}

function productosSeleccionados() {{
  const productos = [];
  const vistos = new Set();
  for (const fila of filasSeleccionadas()) {{
    let lista = [];
    try {{
      lista = JSON.parse(fila.dataset.campaignProducts || "[]");
    }} catch {{
      lista = [];
    }}
    for (const producto of lista) {{
      if (!producto || vistos.has(producto)) continue;
      vistos.add(producto);
      productos.push(producto);
    }}
  }}
  return productos;
}}

checksMailing.forEach((chk) => chk.addEventListener("change", actualizarEstadoMailing));
actualizarEstadoMailing();

if (btnMailing) {{
  btnMailing.addEventListener("click", async () => {{
    const productos = productosSeleccionados();
    if (!emailCliente || productos.length === 0) return;
    btnMailing.disabled = true;
    const ayudaPrev = document.getElementById("mailing-ayuda").textContent;
    document.getElementById("mailing-ayuda").textContent = "Enviando mailing...";
    try {{
      const r = await fetch(`/admin/clientes/${{clienteId}}/mailing-oferta`, {{
        method: "POST",
        headers: {{"Content-Type": "application/json"}},
        body: JSON.stringify({{ productos }}),
      }});
      const datos = await r.json();
      if (!r.ok) {{
        document.getElementById("mailing-ayuda").textContent = datos.error || "No se pudo enviar el mailing.";
        return;
      }}
      const omitidos = (datos.omitidos || []).length
        ? ` Omitidos por falta de stock/catálogo: ${{datos.omitidos.join(", ")}}.`
        : "";
      document.getElementById("mailing-ayuda").textContent =
        `Mail enviado a ${{emailCliente}} con ${{datos.enviados}} producto(s).${{omitidos}}`;
    }} catch {{
      document.getElementById("mailing-ayuda").textContent = "No se pudo enviar el mailing.";
    }} finally {{
      actualizarEstadoMailing();
      if (!filasSeleccionadas().length) btnMailing.disabled = true;
    }}
  }});
}}
</script>
{_ADMIN_CLIENTES_PWA_SCRIPT}
</body></html>"""


class RegistroIn(BaseModel):
    nombre: str
    apellido: str
    celular: str
    email: EmailStr
    password: str = Field(min_length=8)
    provincia: str = Field(min_length=2, max_length=80)
    direccion: str = Field(min_length=3, max_length=500)
    piso: str | None = Field(default=None, max_length=20)
    depto: str | None = Field(default=None, max_length=20)
    lat: float | None = None
    lng: float | None = None
    codigo_referido: str | None = Field(default=None, max_length=20)


class LoginIn(BaseModel):
    email: str
    password: str


class CompletarSignupIn(BaseModel):
    access_token: str | None = None
    token_hash: str | None = None
    type: str | None = None


def _sesion_activa(request: Request):
    return bool(request.session.get("cliente_id"))


def _tipo_cliente_sesion(request: Request) -> str:
    """Resolve the persisted price tier; anonymous and failed lookups are retail."""
    if not _sesion_activa(request):
        return "minorista"
    try:
        filas = (get_client().table("clientes").select("tipo_cliente")
                 .eq("id", request.session["cliente_id"]).execute().data)
    except Exception:
        logger.exception("No se pudo resolver el tipo de cliente de la sesión")
        return "minorista"
    if filas and filas[0].get("tipo_cliente") == "mayorista":
        return "mayorista"
    return "minorista"


def _catalogo_autorizado(request: Request) -> tuple[list[dict], str]:
    """Return the product list and price tier authorized for this request."""
    tipo_cliente = _tipo_cliente_sesion(request)
    if tipo_cliente == "mayorista":
        productos_crudos, costos = _cargar_snapshot_mayorista()
    else:
        productos_crudos, costos = _cargar_productos(), None
        productos_crudos = productos_crudos + _productos_merchandising()
    productos = [
        {campo: valor for campo, valor in producto.items()
         if campo not in _CAMPOS_PRIVADOS_CATALOGO}
        for producto in productos_crudos
    ]
    request.state.productos_publicos_autorizados = productos
    if tipo_cliente == "mayorista":
        return mayoristas.catalogo_mayorista(productos, costos), tipo_cliente
    return productos, tipo_cliente


def _productos_merchandising():
    """Merchandising propio, aparte del catálogo (no lo toca ninguna actualización de catálogo)."""
    try:
        disponibles = merchandising.stock_de(get_client())
    except Exception:
        logger.exception("No se pudo leer el stock de la remera; se muestran todos los talles sin stock")
        disponibles = {}
    return merchandising.productos(_cargar_cotizacion_catalogo(), disponibles)


def _debe_cambiar_password(request: Request):
    return bool(request.session.get("debe_cambiar_password"))


def _anon_id_request(request: Request):
    return (request.headers.get("X-TTRA-ANON-ID") or "").strip() or None


def _sesion_desde_auth_user(request: Request, auth_id: str):
    filas = get_client().table("clientes").select("*").eq("auth_id", auth_id).execute().data
    if not filas:
        return None
    cliente = filas[0]
    request.session["cliente_id"] = cliente["id"]
    request.session["cliente_nombre"] = cliente["nombre"]
    request.session["debe_cambiar_password"] = bool(cliente.get("debe_cambiar_password"))
    return cliente


def _vincular_interacciones_anonimas(client, request: Request, cliente_id: str):
    anon_id = _anon_id_request(request)
    if not anon_id:
        return
    try:
        interacciones.vincular_interacciones_anonimas(client, anon_id, cliente_id)
    except Exception:
        logger.exception("No se pudieron vincular interacciones anónimas para %s", cliente_id)


@app.get("/login")
def pagina_login():
    return FileResponse(str(BASE / "static" / "login.html"))


@app.get("/registro")
def pagina_registro():
    return FileResponse(str(BASE / "static" / "login.html"))


@app.post("/registro")
def registro(entrada: RegistroIn, request: Request):
    try:
        client = get_client()
        cliente = cuentas.registrar_cliente(
            client, entrada.nombre, entrada.apellido, entrada.celular,
            entrada.email, entrada.password, entrada.provincia, entrada.direccion,
            email_redirect_to=_public_login_url(request),
        )
    except (cuentas.CelularDuplicadoError, cuentas.EmailDuplicadoError, ValueError) as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except Exception:
        logger.exception("No se pudo completar el registro (¿Supabase no disponible?)")
        return JSONResponse({"error": "No pude conectar, probá de nuevo en un momento"}, status_code=503)
    try:
        domicilios.crear(
            client, cliente["id"], "Principal", entrada.direccion,
            lat=entrada.lat, lng=entrada.lng, predeterminado=True,
            piso=entrada.piso, depto=entrada.depto,
        )
    except Exception:
        logger.exception("No se pudo guardar el domicilio inicial del registro")
    if entrada.codigo_referido:
        try:
            referente_id = referidos.resolver_referente(client, entrada.codigo_referido)
            if referente_id and referente_id != cliente["id"]:
                client.table("clientes").update({"referido_por": referente_id}).eq("id", cliente["id"]).execute()
        except Exception:
            # Un código roto no puede frenar el alta de la cuenta.
            logger.exception("No se pudo vincular el referido de %s", cliente["id"])
    if cliente["requiere_confirmacion_email"]:
        _vincular_interacciones_anonimas(client, request, cliente["id"])
        request.session.clear()
        return {
            "ok": True,
            "requiere_confirmacion_email": True,
            "email_redirect_to": _public_login_url(request),
        }
    request.session["cliente_id"] = cliente["id"]
    request.session["cliente_nombre"] = cliente["nombre"]
    request.session["debe_cambiar_password"] = False
    _vincular_interacciones_anonimas(client, request, cliente["id"])
    return {"ok": True, "requiere_confirmacion_email": False}


@app.post("/login")
def login(entrada: LoginIn, request: Request):
    # Límite por email y no por IP: detrás del edge de Railway todos los
    # clientes llegan con la misma IP, así que un límite por IP sería global.
    clave_email = ("email", (entrada.email or "").strip().lower(), "cliente")
    if not _intentos_login_fallidos.reserve(clave_email, _LOGIN_MAX_INTENTOS, _LOGIN_VENTANA_SEG):
        return JSONResponse({"error": "Demasiados intentos. Probá de nuevo en unos minutos."}, status_code=429)
    try:
        client_datos = get_client()
        cliente = cuentas.login_cliente(get_client(), client_datos, entrada.email, entrada.password)
    except cuentas.EmailNoConfirmadoError as e:
        return JSONResponse({"error": str(e)}, status_code=403)
    except Exception:
        logger.exception("No se pudo completar el login (¿Supabase no disponible?)")
        return JSONResponse({"error": "No pude conectar, probá de nuevo en un momento"}, status_code=503)
    if cliente is None:
        return JSONResponse({"error": "Usuario o contraseña incorrectos"}, status_code=401)
    _intentos_login_fallidos.pop(clave_email, None)
    request.session["cliente_id"] = cliente["id"]
    request.session["cliente_nombre"] = cliente["nombre"]
    request.session["debe_cambiar_password"] = cliente["debe_cambiar_password"]
    _vincular_interacciones_anonimas(client_datos, request, cliente["id"])
    return {"ok": True, "debe_cambiar_password": cliente["debe_cambiar_password"]}


@app.post("/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}


@app.post("/auth/completar-signup")
def auth_completar_signup(entrada: CompletarSignupIn, request: Request):
    client = get_client()
    auth_user = None
    try:
        if entrada.access_token:
            auth_user = client.auth.get_user(entrada.access_token).user
        elif entrada.token_hash and entrada.type:
            auth_resp = client.auth.verify_otp({
                "token_hash": entrada.token_hash,
                "type": entrada.type,
            })
            auth_user = getattr(auth_resp, "user", None)
        else:
            return JSONResponse({"error": "Faltan datos de verificación"}, status_code=400)
    except Exception:
        logger.exception("No se pudo completar la verificación del signup")
        return JSONResponse({"error": "No se pudo validar el link de verificación"}, status_code=400)

    if not auth_user:
        return JSONResponse({"error": "No se pudo validar el usuario verificado"}, status_code=400)

    cliente = _sesion_desde_auth_user(request, auth_user.id)
    if not cliente:
        return JSONResponse({"error": "La cuenta fue verificada pero no existe el cliente asociado"}, status_code=404)

    _vincular_interacciones_anonimas(client, request, cliente["id"])
    return {"ok": True, "debe_cambiar_password": bool(cliente.get("debe_cambiar_password"))}


class CambiarPasswordObligatorioIn(BaseModel):
    password: str = Field(min_length=8)


@app.post("/cambiar-password-obligatorio")
def cambiar_password_obligatorio(entrada: CambiarPasswordObligatorioIn, request: Request):
    if not _sesion_activa(request):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    try:
        cuentas.cambiar_password_obligatorio(get_client(), request.session["cliente_id"], entrada.password)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except Exception:
        logger.exception("No se pudo cambiar la contraseña obligatoria (¿Supabase no disponible?)")
        return JSONResponse({"error": "No pude conectar, probá de nuevo en un momento"}, status_code=503)
    request.session["debe_cambiar_password"] = False
    return {"ok": True}


@app.get("/api/me")
def api_me(request: Request):
    if not _sesion_activa(request):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    try:
        cliente = cuentas.obtener_cliente(get_client(), request.session["cliente_id"])
    except Exception:
        logger.exception("No se pudo obtener el perfil del cliente")
        return JSONResponse({"error": "No pude conectar, probá de nuevo en un momento"}, status_code=503)
    if cliente is None:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    tipo_cliente = _tipo_cliente_sesion(request)
    try:
        # El cupón único se recalcula con los saldos de hoy antes de mostrarlo.
        referidos.refrescar_cupon(get_client(), cliente["id"])
        cliente = cuentas.obtener_cliente(get_client(), cliente["id"]) or cliente
        resumen_referidos = referidos.resumen(get_client(), cliente["id"])
    except Exception:
        logger.exception("No se pudo leer el resumen de referidos")
        resumen_referidos = None
    # Código que el carrito puede aplicar solo, y si hay uno ya apartado en un
    # pedido en curso (se descuenta recién al enviarse el recibo).
    codigo_disponible = None
    descuento_reservado_usd = 0
    try:
        client_me = get_client()
        for codigo in dict.fromkeys(filter(None, [
            *canjes.codigos_aprobados_de(client_me, cliente["id"]),
            (resumen_referidos or {}).get("codigo_premio"), cliente.get("fidelidad_ultimo_codigo"),
        ])):
            fila = cupones.fila_por_codigo(client_me, codigo)
            if cupones.disponible(client_me, fila):
                codigo_disponible = codigo_disponible or codigo
            elif fila and not fila.get("usado_en") and cupones.reservado(client_me, fila):
                descuento_reservado_usd += float(fila.get("tope_total_usd") or fila.get("descuento_usd") or 0)
    except Exception:
        logger.exception("No se pudo resolver el descuento disponible")
    saldo_a_favor = 0
    try:
        saldo_a_favor = _numero_json(saldo_favor.saldo(get_client(), cliente["id"]))
    except Exception:
        logger.exception("No se pudo leer el saldo a favor")
    return {**cliente, "tipo_cliente": tipo_cliente, "modo_precio": tipo_cliente,
            "saldo_favor_usd": saldo_a_favor,
            "referidos": resumen_referidos, "codigo_descuento_disponible": codigo_disponible,
            "descuento_reservado_usd": round(descuento_reservado_usd, 2)}


class SaldoFavorIn(BaseModel):
    monto_usd: float
    motivo: str


@app.get("/admin/clientes/{cliente_id}/saldo-favor")
def admin_saldo_favor(cliente_id: str, request: Request):
    if not _clientes_admin_activo(request):
        raise HTTPException(status_code=401, detail="Sesión de admin requerida")
    client = get_client()
    return {"saldo_usd": _numero_json(saldo_favor.saldo(client, cliente_id)),
            "movimientos": [{"monto_usd": float(m.get("monto_usd") or 0), "motivo": m.get("motivo"),
                             "creado_en": m.get("creado_en")} for m in saldo_favor.movimientos(client, cliente_id)[:20]]}


@app.post("/admin/clientes/{cliente_id}/saldo-favor")
def admin_cargar_saldo_favor(cliente_id: str, entrada: SaldoFavorIn, request: Request):
    """Vlad anota que el cliente pagó de más (o corrige un saldo): queda a favor hasta su próxima compra."""
    if not _clientes_admin_activo(request):
        raise HTTPException(status_code=401, detail="Sesión de admin requerida")
    client = get_client()
    if not client.table("clientes").select("id").eq("id", cliente_id).execute().data:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    try:
        nuevo = saldo_favor.acreditar(client, cliente_id, entrada.monto_usd, entrada.motivo, por="Vlad")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "saldo_usd": _numero_json(nuevo)}


@app.post("/api/me/referido")
def api_me_referido(request: Request):
    if not _sesion_activa(request):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    try:
        codigo = referidos.obtener_o_crear_codigo(get_client(), request.session["cliente_id"])
    except referidos.MayoristaSinLinkError:
        return JSONResponse({"error": "Las cuentas mayoristas no tienen link de invitación."}, status_code=403)
    except Exception:
        logger.exception("No se pudo generar el código de referido")
        return JSONResponse({"error": "No pude conectar, probá de nuevo en un momento"}, status_code=503)
    if not codigo:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    url = f"{_public_app_base_url(request)}/login.html?{urlencode({'registro': '1', 'ref': codigo})}"
    return {"codigo": codigo, "url": url}


class ActualizarMeIn(BaseModel):
    nombre: str
    apellido: str
    celular: str


@app.put("/api/me")
def api_me_actualizar(entrada: ActualizarMeIn, request: Request):
    if not _sesion_activa(request):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    try:
        cliente = cuentas.actualizar_cliente(
            get_client(), request.session["cliente_id"],
            entrada.nombre, entrada.apellido, entrada.celular,
        )
    except (cuentas.CelularDuplicadoError, ValueError) as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except Exception:
        logger.exception("No se pudo actualizar el perfil del cliente")
        return JSONResponse({"error": "No pude conectar, probá de nuevo en un momento"}, status_code=503)
    return cliente


class DomicilioIn(BaseModel):
    alias: str = Field(min_length=1, max_length=80)
    direccion: str = Field(min_length=3, max_length=500)
    piso: str | None = Field(default=None, max_length=20)
    depto: str | None = Field(default=None, max_length=20)
    lat: float | None = None
    lng: float | None = None


@app.get("/api/domicilios")
def api_domicilios_listar(request: Request):
    if not _sesion_activa(request):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    try:
        return domicilios.listar(get_client(), request.session["cliente_id"])
    except Exception:
        logger.exception("No se pudieron obtener los domicilios")
        return JSONResponse({"error": "No pude conectar, probá de nuevo en un momento"}, status_code=503)


@app.post("/api/domicilios")
def api_domicilios_crear(entrada: DomicilioIn, request: Request):
    if not _sesion_activa(request):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    try:
        domicilio = domicilios.crear(
            get_client(), request.session["cliente_id"], entrada.alias, entrada.direccion,
            lat=entrada.lat, lng=entrada.lng, piso=entrada.piso, depto=entrada.depto,
        )
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except Exception:
        logger.exception("No se pudo guardar el domicilio")
        return JSONResponse({"error": "No pude conectar, probá de nuevo en un momento"}, status_code=503)
    return domicilio


@app.put("/api/domicilios/{domicilio_id}")
def api_domicilios_actualizar(domicilio_id: str, entrada: DomicilioIn, request: Request):
    if not _sesion_activa(request):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    try:
        domicilio = domicilios.actualizar(
            get_client(), request.session["cliente_id"], domicilio_id, entrada.alias, entrada.direccion,
            lat=entrada.lat, lng=entrada.lng, piso=entrada.piso, depto=entrada.depto,
        )
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except Exception:
        logger.exception("No se pudo actualizar el domicilio")
        return JSONResponse({"error": "No pude conectar, probá de nuevo en un momento"}, status_code=503)
    return domicilio


@app.delete("/api/domicilios/{domicilio_id}")
def api_domicilios_eliminar(domicilio_id: str, request: Request):
    if not _sesion_activa(request):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    try:
        domicilios.eliminar(get_client(), request.session["cliente_id"], domicilio_id)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except Exception:
        logger.exception("No se pudo eliminar el domicilio")
        return JSONResponse({"error": "No pude conectar, probá de nuevo en un momento"}, status_code=503)
    return {"ok": True}


@app.post("/api/domicilios/{domicilio_id}/predeterminado")
def api_domicilios_predeterminado(domicilio_id: str, request: Request):
    if not _sesion_activa(request):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    try:
        domicilios.marcar_predeterminado(get_client(), request.session["cliente_id"], domicilio_id)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except Exception:
        logger.exception("No se pudo marcar el domicilio como predeterminado")
        return JSONResponse({"error": "No pude conectar, probá de nuevo en un momento"}, status_code=503)
    return {"ok": True}


class CambiarPasswordPropioIn(BaseModel):
    password_actual: str
    password_nueva: str = Field(min_length=8)


@app.post("/api/me/password")
def api_me_password(entrada: CambiarPasswordPropioIn, request: Request):
    if not _sesion_activa(request):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    clave = ("cliente", request.session["cliente_id"], "password")
    if not _intentos_login_fallidos.reserve(clave, _LOGIN_MAX_INTENTOS, _LOGIN_VENTANA_SEG):
        return JSONResponse({"error": "Demasiados intentos. Probá de nuevo en unos minutos."}, status_code=429)
    try:
        cuentas.cambiar_password_propio(
            get_client(), get_client(), request.session["cliente_id"],
            entrada.password_actual, entrada.password_nueva,
        )
    except cuentas.PasswordActualIncorrectaError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except Exception:
        logger.exception("No se pudo cambiar la contraseña del cliente")
        return JSONResponse({"error": "No pude conectar, probá de nuevo en un momento"}, status_code=503)
    return {"ok": True}


@app.post("/api/me/condiciones-mayorista")
def api_aceptar_condiciones_mayorista(request: Request):
    if not _sesion_activa(request):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    if _tipo_cliente_sesion(request) != "mayorista":
        raise HTTPException(status_code=403, detail="Solo aplica a cuentas mayoristas")
    aceptadas_en = datetime.now(timezone.utc).isoformat()
    try:
        client = get_client()
        client.table("clientes").update(
            {"condiciones_mayorista_aceptadas_en": aceptadas_en}
        ).eq("id", request.session["cliente_id"]).execute()
    except Exception:
        logger.exception("No se pudo guardar la aceptación de condiciones mayoristas")
        return JSONResponse({"error": "No pude conectar, probá de nuevo en un momento"}, status_code=503)
    return {"ok": True, "condiciones_mayorista_aceptadas_en": aceptadas_en}


# Perfil y pedidos ya no tienen pantalla propia: son paneles flotantes de la
# home. Los links viejos (favoritos, mails) abren el panel correspondiente.
@app.get("/perfil")
@app.get("/perfil.html")
def pagina_perfil():
    return RedirectResponse("/?panel=perfil")


@app.get("/pedidos")
@app.get("/pedidos.html")
def pagina_pedidos():
    return RedirectResponse("/?panel=pedidos")


class DetallePedidoIn(BaseModel):
    nombre: str = Field(min_length=1, max_length=300)
    color: str | None = Field(default=None, max_length=100)
    cantidad: int = Field(ge=1, le=100)
    usd_unitario: Decimal = Field(ge=0)
    usd_subtotal: Decimal = Field(ge=0)
    sugerido_de: str | None = Field(default=None, max_length=300)
    upsell_descuento: bool = False


class PedidoIn(BaseModel):
    productos: list[str] = Field(min_length=1)
    fecha_entrega: date | None = None
    direccion_entrega: str | None = Field(default=None, max_length=500)
    piso_entrega: str | None = Field(default=None, max_length=20)
    depto_entrega: str | None = Field(default=None, max_length=20)
    detalle: list[DetallePedidoIn] = Field(default_factory=list)
    total_usd: Decimal | None = Field(default=None, ge=0)
    descuento_usd: Decimal = Field(default=0, ge=0)
    codigo_descuento: str | None = Field(default=None, max_length=100)
    codigo_promo: str | None = Field(default=None, max_length=100)
    lat: float | None = None
    lng: float | None = None
    envio_usd: Decimal = Field(default=0, ge=0)


class CotizarEnvioIn(BaseModel):
    lat: float | None = None
    lng: float | None = None


class EditarFechaEntregaIn(BaseModel):
    fecha_entrega: date


class EditarDireccionEntregaIn(BaseModel):
    direccion_entrega: str = Field(max_length=500)
    piso_entrega: str | None = Field(default=None, max_length=20)
    depto_entrega: str | None = Field(default=None, max_length=20)


class TareaEntregaIn(BaseModel):
    fecha_entrega: date
    titulo: str = Field(min_length=1, max_length=200)
    cliente_id: str | None = Field(default=None, max_length=36)
    cliente_nombre: str | None = Field(default=None, max_length=200)
    nota: str | None = Field(default=None, max_length=1000)
    direccion: str | None = Field(default=None, max_length=500)
    enviar_a_alejo: bool = False
    # Slug del cadete al que va la nota cuando la crea el admin.
    cadete: str | None = Field(default=None, max_length=60)
    derivar_a_vlad: bool = False
    # La nota se creó desde el panel de Alejo: rige su regla aunque el
    # navegador también tenga sesión de admin abierta.
    desde_panel_cadete: bool = False
    # Lo que se le paga a Alejo por esta tarea; sin valor, rige el monto fijo.
    monto_cadete: int | None = Field(default=None, ge=0, le=10_000_000)


class OrdenEntregaItemIn(BaseModel):
    tipo: Literal["pedido", "tarea"]
    id: str = Field(min_length=1, max_length=100)


class ReordenarEntregasIn(BaseModel):
    items: list[OrdenEntregaItemIn]


class InteraccionIn(BaseModel):
    tipo_evento: str
    producto_nombre: str | None = None
    categoria: str | None = None
    marca: str | None = None
    session_id: str | None = None
    metadata: dict = Field(default_factory=dict)


_EVENTOS_INTERACCION_PERMITIDOS = {"view_item", "select_product", "view_product"}


@app.post("/api/interacciones")
def api_interacciones(entrada: InteraccionIn, request: Request):
    if entrada.tipo_evento not in _EVENTOS_INTERACCION_PERMITIDOS:
        return {"ok": True}
    tipo_evento = (
        "view_item"
        if entrada.tipo_evento in {"select_product", "view_product"}
        else entrada.tipo_evento
    )
    anon_id = _anon_id_request(request)
    cliente_id = request.session.get("cliente_id")
    if not cliente_id and not anon_id:
        return {"ok": True}
    try:
        interacciones.guardar_interaccion(
            get_client(),
            tipo_evento,
            cliente_id=cliente_id,
            anon_id=anon_id,
            session_id=entrada.session_id,
            producto_nombre=entrada.producto_nombre,
            categoria=None,
            marca=None,
            metadata={},
        )
    except Exception:
        logger.exception("No se pudo guardar interacción %s", tipo_evento)
    return {"ok": True}


def _avisar_pedido_nuevo(cliente_id, productos, total_usd=None):
    """Push al panel de admin: "Nuevo pedido · Nombre Apellido" + qué pidió."""
    try:
        client = get_client()
        filas = client.table("clientes").select("*").eq("id", cliente_id).execute().data
        cliente = filas[0] if filas else {}
        nombre = f"{cliente.get('nombre') or ''} {cliente.get('apellido') or ''}".strip() or "Cliente"
        cuerpo = ", ".join(str(p) for p in productos if p)[:180] or "Pedido desde la web"
        if total_usd is not None:
            cuerpo += f" · U$D {_formatear_entero_ar(total_usd)}"
        push_cadete.enviar_push_admin(client, f"🛒 Nuevo pedido · {nombre}", cuerpo)
    except Exception:
        logger.exception("No se pudo avisar al admin del pedido nuevo")


def _mandar_mail_pedido(request, cliente_id, pedido):
    """Mail de pedido confirmado al cliente (ver web/mail_pedido.py)."""
    mail_pedido.notificar_pedido(get_client(), cliente_id, pedido, _public_app_base_url(request))


# Con remera para elegir, el mail de confirmación espera el talle para mostrarla.
# Si el cliente no lo elige, sale igual al vencer el plazo.
ESPERA_TALLE_SEG = 600
_mails_en_espera = {}


def _despachar_mail_en_espera(pedido_id, regalo=None):
    """Manda el mail retenido de un pedido, una sola vez."""
    pendiente = _mails_en_espera.pop(pedido_id, None)
    if not pendiente:
        return
    request, cliente_id, carga = pendiente
    if regalo:
        carga = {**carga, "detalle": list(carga.get("detalle") or []) + [regalo]}
    _mandar_mail_pedido(request, cliente_id, carga)


def _retener_mail_pedido(pedido_id, request, cliente_id, carga):
    _despachar_mail_en_espera(pedido_id)  # una carga anterior del mismo pedido no se pierde
    _mails_en_espera[pedido_id] = (request, cliente_id, carga)
    reloj = threading.Timer(ESPERA_TALLE_SEG, _despachar_mail_en_espera, args=(pedido_id,))
    reloj.daemon = True
    reloj.start()


@app.post("/api/envio/cotizar")
def api_cotizar_envio(entrada: CotizarEnvioIn, request: Request):
    # Cada cotización nueva consulta Google Routes (API con costo): tope por
    # sesión de cliente. Sin sesión comparten un único balde, más holgado.
    cliente = request.session.get("cliente_id")
    clave, limite = (("cliente", str(cliente)), 30) if cliente else (("anonimo",), 120)
    if not _intentos_login_fallidos.reserve(("envio-cotizar",) + clave, limite, 60):
        security_logger.warning("Límite de cotizaciones de envío excedido")
        return JSONResponse({"error": "Demasiadas consultas. Probá de nuevo en un minuto."}, status_code=429)
    return zona_envio.cotizar(entrada.lat, entrada.lng, _cargar_cotizacion_catalogo())


@app.post("/api/pedidos")
def api_pedidos(entrada: PedidoIn, request: Request, background_tasks: BackgroundTasks):
    """Envoltorio con logs: cualquier falla del checkout queda registrada con contexto.

    No se loguean dirección, teléfono ni coordenadas, solo ids, montos y zona.
    """
    cliente_id = request.session.get("cliente_id")
    logger.info(
        "checkout: pedido recibido cliente=%s items=%d total_usd=%s envio_usd=%s con_ubicacion=%s fecha=%s",
        cliente_id, len(entrada.detalle or []), entrada.total_usd, entrada.envio_usd,
        entrada.lat is not None and entrada.lng is not None, entrada.fecha_entrega,
    )
    try:
        respuesta = _crear_pedido(entrada, request, background_tasks)
    except HTTPException as exc:
        logger.warning("checkout: rechazado cliente=%s status=%s detalle=%s", cliente_id, exc.status_code, exc.detail)
        raise
    except Exception:
        logger.exception(
            "checkout: ERROR guardando pedido cliente=%s items=%d total_usd=%s envio_usd=%s",
            cliente_id, len(entrada.detalle or []), entrada.total_usd, entrada.envio_usd,
        )
        return JSONResponse({"error": "No pude guardar tu pedido"}, status_code=500)
    estado = getattr(respuesta, "status_code", 200)
    if estado >= 400:
        logger.warning("checkout: respuesta %s cliente=%s cuerpo=%s", estado, cliente_id, bytes(respuesta.body)[:300])
    else:
        logger.info("checkout: pedido guardado cliente=%s", cliente_id)
    return respuesta


def _crear_pedido(entrada: PedidoIn, request: Request, background_tasks: BackgroundTasks):
    cliente_id = request.session.get("cliente_id")
    if not cliente_id:
        raise HTTPException(status_code=401, detail="Sesión requerida")
    if _debe_cambiar_password(request):
        raise HTTPException(status_code=403, detail="Tenés que elegir una contraseña nueva antes de seguir")
    if not entrada.fecha_entrega:
        return JSONResponse({"error": "Elegí una fecha de entrega"}, status_code=400)
    if not entregas.fecha_entrega_valida(entrada.fecha_entrega):
        return JSONResponse({"error": "La fecha de entrega elegida ya no está disponible"}, status_code=400)
    client = get_client()
    catalogo_autorizado, modo_precio = _catalogo_autorizado(request)
    if not entrada.detalle:
        if modo_precio == "mayorista":
            return JSONResponse(
                {
                    "error": "Los precios cambiaron. Recargá el catálogo e intentá de nuevo.",
                    "conflicto": "catalogo",
                },
                status_code=409,
            )
        guardado = pedidos.guardar_pedido(
            client,
            cliente_id,
            entrada.productos,
            entrada.fecha_entrega,
            modo_precio=modo_precio,
            descuento_mayorista_usd=0,
        )
        background_tasks.add_task(_avisar_pedido_nuevo, cliente_id, list(entrada.productos or []))
        background_tasks.add_task(
            _mandar_mail_pedido, request, cliente_id,
            {**guardado, "productos": list(entrada.productos or []), "detalle": None, "total_usd": None},
        )
        return {"ok": True}
    if entrada.detalle and not (entrada.direccion_entrega or "").strip():
        return JSONResponse({"error": "Especificá dirección de entrega"}, status_code=400)

    error_precios = JSONResponse(
        {
            "error": "Los precios cambiaron. Recargá el catálogo e intentá de nuevo.",
            "conflicto": "catalogo",
        },
        status_code=409,
    )
    nombres_autorizados = [
        producto.get("nombre")
        for producto in catalogo_autorizado
        if producto.get("nombre")
    ]
    productos_publicos = getattr(
        request.state, "productos_publicos_autorizados", catalogo_autorizado
    )
    nombres_publicos = [
        producto.get("nombre")
        for producto in productos_publicos
        if producto.get("nombre")
    ]
    if (
        len(nombres_autorizados) != len(set(nombres_autorizados))
        or len(nombres_publicos) != len(set(nombres_publicos))
    ):
        return error_precios
    por_nombre = {
        producto.get("nombre"): producto
        for producto in catalogo_autorizado
        if producto.get("nombre")
    }
    publicos_por_nombre = {
        producto.get("nombre"): producto
        for producto in productos_publicos
        if producto.get("nombre")
    }
    proveedores = _cargar_proveedores()
    sugeridos = [it for it in entrada.detalle if it.sugerido_de or it.upsell_descuento]
    upsell_error = JSONResponse({"error": "La promoción de complementos cambió. Retirá los sugeridos y volvé a elegirlos.", "conflicto": "upsell"}, status_code=409)
    if sugeridos:
        # La marca del cliente no autoriza un precio ni una visita a un proveedor.
        if modo_precio != "minorista" or sum(it.upsell_descuento for it in sugeridos) > 1:
            return upsell_error
        if any(it.upsell_descuento for it in sugeridos) and (entrada.codigo_descuento or entrada.codigo_promo):
            return JSONResponse({"error": "El descuento de sugeridos no se acumula con códigos. Podés quitar el complemento promocional o el código y volver a confirmar.", "conflicto": "upsell"}, status_code=409)
        ruta = _proveedores_upsell_hoy(client)
        costos_upsell = _cargar_costos()
        bases = {it.nombre for it in entrada.detalle if not it.sugerido_de and not it.upsell_descuento}
        nombres = [it.nombre for it in entrada.detalle]
        for item in sugeridos:
            if not item.sugerido_de or item.sugerido_de not in bases or item.cantidad != 1 or nombres.count(item.nombre) != 1:
                return upsell_error
            base, candidato = por_nombre.get(item.sugerido_de), por_nombre.get(item.nombre)
            if not base or not candidato or not upsell_logistica.candidato_valido(base,candidato,proveedores,costos_upsell,ruta):
                return upsell_error
    detalle = []
    productos_pedido = []
    total_bruto_usd = Decimal("0")
    descuento_mayorista_usd = Decimal("0")
    cantidad_total = 0
    remeras_pedidas = {}
    # Cargador de premio promocional (ver promo_cargador): precio fijo, solo
    # minoristas, hasta uno por teléfono que califica, y no suma al descuento
    # por cantidad.
    cargadores_promo = {}
    telefonos_con_promo = {}
    for item in entrada.detalle:
        clave_promo = promo_cargador.PROMO_POR_NOMBRE.get(item.nombre)
        if clave_promo:
            precio_promo = pedidos.decimal_monetario(promo_cargador.PROMOS[clave_promo]["usd"])
            if (
                modo_precio != "minorista"
                or item.usd_unitario != precio_promo
                or item.usd_subtotal != precio_promo * item.cantidad
                or item.color not in (None, "Color único")
            ):
                return error_precios
            cargadores_promo[clave_promo] = cargadores_promo.get(clave_promo, 0) + item.cantidad
            total_bruto_usd += precio_promo * item.cantidad
            detalle.append({
                "nombre": item.nombre,
                "color": None,
                "cantidad": item.cantidad,
                "usd_unitario": pedidos.numero_monetario_db(precio_promo),
                "usd_subtotal": pedidos.numero_monetario_db(precio_promo * item.cantidad),
                "proveedor": "stock propio",
            })
            if item.nombre not in productos_pedido:
                productos_pedido.append(item.nombre)
            continue
        producto = por_nombre.get(item.nombre)
        if not producto or producto.get("usd") is None:
            return error_precios
        try:
            precio_autorizado = pedidos.decimal_monetario(producto.get("usd"))
        except ValueError:
            return error_precios
        if item.upsell_descuento:
            precio_autorizado -= upsell_logistica.DESCUENTO
        if precio_autorizado < 0 or item.usd_unitario != precio_autorizado:
            return error_precios

        colores = producto.get("colores")
        if isinstance(colores, list) and colores:
            if item.color not in colores:
                return error_precios
            color = item.color
        else:
            if item.color not in (None, "Color único"):
                return error_precios
            color = None

        subtotal_autorizado = precio_autorizado * item.cantidad
        if item.usd_subtotal != subtotal_autorizado:
            return error_precios
        total_bruto_usd += subtotal_autorizado
        es_merch = bool(producto.get("merch"))
        # El merchandising no cuenta para el descuento por cantidad ni para ninguna promoción.
        if not es_merch and not item.upsell_descuento:
            cantidad_total += item.cantidad
        if item.nombre == merchandising.NOMBRE_REMERA:
            remeras_pedidas[color] = remeras_pedidas.get(color, 0) + item.cantidad
        clave_telefono = promo_cargador.promo_para_producto(producto)
        if clave_telefono:
            telefonos_con_promo[clave_telefono] = telefonos_con_promo.get(clave_telefono, 0) + item.cantidad
        if modo_precio == "mayorista":
            producto_publico = publicos_por_nombre.get(item.nombre)
            if not producto_publico or producto_publico.get("usd") is None:
                return error_precios
            try:
                precio_publico = pedidos.decimal_monetario(
                    producto_publico.get("usd")
                )
            except ValueError:
                return error_precios
            if precio_publico < precio_autorizado:
                return error_precios
            descuento_mayorista_usd += (
                precio_publico - precio_autorizado
            ) * item.cantidad
        detalle.append({
            "nombre": item.nombre,
            "color": color,
            "cantidad": item.cantidad,
            "usd_unitario": pedidos.numero_monetario_db(precio_autorizado),
            "usd_subtotal": pedidos.numero_monetario_db(subtotal_autorizado),
            "proveedor": merchandising.PROVEEDOR if es_merch else resolver_proveedor(proveedores, item.nombre),
            **({"sugerido_de": item.sugerido_de, "upsell_descuento": item.upsell_descuento} if item.sugerido_de else {}),
        })
        etiqueta = f"{item.nombre} ({color})" if color else item.nombre
        if etiqueta not in productos_pedido:
            productos_pedido.append(etiqueta)

    if any(cantidad > telefonos_con_promo.get(clave, 0) for clave, cantidad in cargadores_promo.items()):
        return error_precios
    if remeras_pedidas:
        libres = merchandising.stock_de(client)
        if any(cantidad > libres.get(talle, 0) for talle, cantidad in remeras_pedidas.items()):
            return JSONResponse(
                {"error": "Ese talle de remera ya no tiene stock. Recargá el catálogo y elegí otro.", "conflicto": "catalogo"},
                status_code=409,
            )

    descuento_cantidad_usd = Decimal("0")
    if modo_precio == "minorista":
        if cantidad_total > 5:
            descuento_cantidad_usd = Decimal("7.5") * cantidad_total
        elif cantidad_total > 1:
            descuento_cantidad_usd = Decimal("5") * cantidad_total

    fila_descuento = None
    descuento_mailing_usd = Decimal("0")
    codigo_descuento = (entrada.codigo_descuento or "").strip().upper()
    if codigo_descuento and modo_precio == "minorista":
        fila_descuento = _descuento_codigo_row(client, cliente_id, codigo_descuento)
        descuento = (
            _resolver_descuento_codigo(catalogo_autorizado, fila_descuento, entrada.detalle)
            if fila_descuento
            else None
        )
        if not descuento:
            return JSONResponse(
                {
                    "error": "El código de descuento ya no es válido para este pedido.",
                    "conflicto": "codigo_descuento",
                },
                status_code=409,
            )
        descuento_mailing_usd = pedidos.decimal_monetario(
            descuento["descuento"]["usd"]
        )

    if sugeridos:
        for item in sugeridos:
            margen = upsell_logistica.margen(por_nombre[item.nombre], costos_upsell)
            if item.upsell_descuento:
                atribuible = upsell_logistica.DESCUENTO
            else:
                atribuible = descuento_cantidad_usd / cantidad_total if cantidad_total else Decimal("0")
                if fila_descuento and (fila_descuento.get("tope_total_usd") is not None or item.nombre in (fila_descuento.get("productos") or [])):
                    importe = pedidos.decimal_monetario(fila_descuento.get("descuento_usd") or _DESCUENTO_MAILING_USD)
                    atribuible += min(importe, descuento_mailing_usd, item.usd_unitario)
            if margen is None or margen - atribuible <= upsell_logistica.MARGEN_MINIMO:
                return upsell_error
    descuento_usd = min(
        descuento_cantidad_usd + descuento_mailing_usd,
        total_bruto_usd,
    )
    total_usd = total_bruto_usd - descuento_usd
    if entrada.total_usd != total_usd:
        return error_precios
    envio = zona_envio.cotizar(entrada.lat, entrada.lng, _cargar_cotizacion_catalogo())
    envio_pendiente_cotizacion = envio["zona"] == "consultar"
    logger.info(
        "checkout: zona de envio cliente=%s zona=%s km=%s pendiente_cotizacion=%s",
        cliente_id, envio["zona"], envio.get("distancia_km"), envio_pendiente_cotizacion,
    )
    envio_usd = Decimal("0") if envio_pendiente_cotizacion else pedidos.decimal_monetario(envio["envio_usd"])
    if entrada.envio_usd != envio_usd:
        return JSONResponse(
            {
                "error": "El costo de envío para esa dirección cambió.",
                "conflicto": "envio",
            },
            status_code=409,
        )
    if envio_usd:
        detalle.append({
            "nombre": zona_envio.NOMBRE_ENVIO,
            "color": None,
            "cantidad": 1,
            "usd_unitario": pedidos.numero_monetario_db(envio_usd),
            "usd_subtotal": pedidos.numero_monetario_db(envio_usd),
            "proveedor": "envío",
        })
        total_usd += envio_usd
    codigo_promo = (entrada.codigo_promo or "").strip().upper()
    if fila_descuento or codigo_promo:
        parametros = {
            "p_cliente_id": cliente_id,
            "p_codigo": fila_descuento["code"] if fila_descuento else None,
            "p_productos": productos_pedido,
            # La RPC contaría el envío como un producto (descuento por
            # cantidad, topes): va sin él y se suma abajo, con los extras.
            "p_detalle": [item for item in detalle if item.get("proveedor") != "envío"],
            "p_total_usd": pedidos.numero_monetario_db(total_usd - envio_usd),
            "p_descuento_usd": pedidos.numero_monetario_db(descuento_usd),
            "p_descuento_mailing_usd": pedidos.numero_monetario_db(
                descuento_mailing_usd
            ),
            "p_fecha_entrega": entrada.fecha_entrega.isoformat(),
            "p_direccion_entrega": (
                (entrada.direccion_entrega or "").strip() or None
            ),
            "p_modo_precio": modo_precio,
            "p_descuento_mayorista_usd": pedidos.numero_monetario_db(
                descuento_mayorista_usd
            ),
            "p_origen": "whatsapp",
            "p_codigo_promo": codigo_promo or None,
        }
        try:
            resultado = client.rpc(
                "guardar_pedido_con_descuento_mailing", parametros
            ).execute().data
        except Exception:
            logger.exception(
                "No se pudo guardar atomicamente el pedido con promociones"
            )
            return JSONResponse(
                {"error": "No pude confirmar las promociones y guardar el pedido."},
                status_code=503,
            )
        if not isinstance(resultado, dict):
            return JSONResponse(
                {"error": "No pude confirmar las promociones y guardar el pedido."},
                status_code=503,
            )
        if not resultado.get("ok"):
            if resultado.get("error") == "codigo_promo_no_disponible":
                return JSONResponse(
                    {
                        "error": "El código de regalo ya no está disponible para este pedido.",
                        "conflicto": "codigo_promo",
                    },
                    status_code=409,
                )
            return JSONResponse(
                {
                    "error": "El código de descuento ya no es válido para este pedido.",
                    "conflicto": "codigo_descuento",
                },
                status_code=409,
            )
        if not isinstance(resultado.get("pedido"), dict):
            return JSONResponse(
                {"error": "No pude confirmar las promociones y guardar el pedido."},
                status_code=503,
            )
        # La función guardar_pedido_con_descuento_mailing (RPC en Supabase) no
        # conoce lat/lng ni piso/depto: se completan acá con un update aparte
        # para no tener que tocar esa función en la base.
        extras = {}
        if envio_pendiente_cotizacion:
            extras["envio_pendiente_cotizacion"] = True
        if entrada.lat is not None and entrada.lng is not None:
            extras.update({"lat": entrada.lat, "lng": entrada.lng})
        piso, depto = domicilios.opcional(entrada.piso_entrega), domicilios.opcional(entrada.depto_entrega)
        if piso or depto:
            extras.update({"piso_entrega": piso, "depto_entrega": depto})
        guardado = resultado["pedido"]
        pedido_id_rpc = guardado.get("id")
        if envio_usd and pedido_id_rpc:
            extras.update({
                "detalle": list(guardado.get("detalle") or []) + [detalle[-1]],
                "total_usd": pedidos.numero_monetario_db(
                    pedidos.decimal_monetario(guardado.get("total_usd") or 0) + envio_usd
                ),
            })
        if extras and pedido_id_rpc:
            try:
                pedidos._escribir_pedido(
                    lambda datos: client.table("pedidos").update(datos).eq("id", pedido_id_rpc).execute(),
                    extras,
                )
            except Exception:
                logger.exception("No se pudieron guardar lat/lng/piso del pedido %s", pedido_id_rpc)
        # El código queda reservado para este pedido (lo hace la RPC); se
        # consume y se cierran fidelidad/referidos recién al enviar el recibo.
        # Se anota cuánto se aplicó para descontar solo eso de los saldos.
        if fila_descuento:
            try:
                client.table("codigos_descuento").update({
                    "aplicado_usd": pedidos.numero_monetario_db(descuento_mailing_usd),
                }).eq("code", fila_descuento["code"]).execute()
            except Exception:
                logger.exception("No se pudo anotar el descuento aplicado de %s", fila_descuento["code"])
    else:
        guardado = pedidos.guardar_pedido(
            client,
            cliente_id,
            productos_pedido,
            entrada.fecha_entrega,
            direccion_entrega=(entrada.direccion_entrega or "").strip() or None,
            detalle=detalle,
            total_usd=pedidos.numero_monetario_db(total_usd),
            descuento_usd=pedidos.numero_monetario_db(descuento_usd),
            modo_precio=modo_precio,
            descuento_mayorista_usd=pedidos.numero_monetario_db(
                descuento_mayorista_usd
            ),
            lat=entrada.lat,
            lng=entrada.lng,
            piso_entrega=domicilios.opcional(entrada.piso_entrega),
            depto_entrega=domicilios.opcional(entrada.depto_entrega),
            envio_pendiente_cotizacion=envio_pendiente_cotizacion,
        )
    ganancia_servicio.capturar_al_crear(client, guardado)
    background_tasks.add_task(
        _avisar_pedido_nuevo, cliente_id,
        [f"{item.get('nombre')} x{item.get('cantidad')}" for item in detalle], total_usd,
    )
    # El mail muestra lo que se compró ahora, aunque se haya sumado a un pedido
    # pendiente del mismo día y domicilio.
    carga_mail = {
        **(guardado or {}),
        "productos": productos_pedido,
        "detalle": detalle,
        "total_usd": pedidos.numero_monetario_db(total_usd),
        "descuento_usd": pedidos.numero_monetario_db(descuento_usd),
        "fecha_entrega": entrada.fecha_entrega.isoformat(),
        "direccion_entrega": (entrada.direccion_entrega or "").strip() or None,
        "piso_entrega": domicilios.opcional(entrada.piso_entrega),
        "depto_entrega": domicilios.opcional(entrada.depto_entrega),
    }
    respuesta = {"ok": True}
    try:
        if (
            modo_precio == "minorista"
            and guardado
            and guardado.get("id")
            and remeras.merece_remera(
                list(guardado.get("detalle") or detalle), _cargar_costos(), descuento_usd
            )
        ):
            oferta_remera = remeras.oferta(client)
            if oferta_remera:
                respuesta["remera"] = {"pedido_id": guardado["id"], **oferta_remera}
    except Exception:
        logger.exception("No se pudo evaluar la remera de regalo")
    if "remera" in respuesta:
        _retener_mail_pedido(guardado["id"], request, cliente_id, carga_mail)
    else:
        background_tasks.add_task(_mandar_mail_pedido, request, cliente_id, carga_mail)
    return respuesta


class RemeraIn(BaseModel):
    talle: str


@app.post("/api/pedidos/{pedido_id}/remera")
def api_pedido_elegir_remera(pedido_id: str, entrada: RemeraIn, request: Request, background_tasks: BackgroundTasks):
    cliente_id = request.session.get("cliente_id")
    if not cliente_id:
        raise HTTPException(status_code=401, detail="Sesión requerida")
    if entrada.talle not in remeras.TALLES:
        return JSONResponse({"error": "Elegí un talle válido."}, status_code=400)
    client = get_client()
    filas = client.table("pedidos").select("*").eq("id", pedido_id).execute().data
    if not filas or not _activo(filas[0]) or filas[0].get("cliente_id") != cliente_id:
        raise HTTPException(status_code=404, detail="Pedido no encontrado")
    pedido = filas[0]
    detalle = list(pedido.get("detalle") or [])
    if pedido.get("recibo_enviado_en") or pedido.get("modo_precio") not in (None, "minorista"):
        return JSONResponse({"error": "Este pedido no admite la remera."}, status_code=409)
    if not remeras.merece_remera(detalle, _cargar_costos(), pedido.get("descuento_usd") or 0):
        return JSONResponse({"error": "Este pedido no tiene remera de regalo."}, status_code=409)
    if not remeras.disponibles(client).get(entrada.talle):
        return JSONResponse(
            {"error": f"Ya no quedan remeras talle {entrada.talle}. Elegí otro talle."},
            status_code=409,
        )
    regalo = remeras.item_regalo(entrada.talle)
    client.table("pedidos").update(
        {"detalle": detalle + [regalo]}
    ).eq("id", pedido_id).execute()
    background_tasks.add_task(_despachar_mail_en_espera, pedido_id, regalo)
    return {"ok": True, "talle": entrada.talle}


def _detalle_cliente(pedido):
    return [
        {
            "nombre": item.get("nombre"),
            "color": item.get("color"),
            "cantidad": item.get("cantidad"),
            "usd_unitario": item.get("usd_unitario"),
            "usd_subtotal": item.get("usd_subtotal"),
        }
        for item in (pedido.get("detalle") or [])
    ]


def _pedido_cliente(pedido):
    entregado = bool(pedido.get("recibo_enviado_en"))
    return {
        "id": pedido.get("id"),
        "fecha": pedido.get("fecha"),
        "fecha_entrega": pedido.get("fecha_entrega"),
        "direccion_entrega": pedido.get("direccion_entrega"),
        "piso_entrega": pedido.get("piso_entrega"),
        "depto_entrega": pedido.get("depto_entrega"),
        "productos": pedido.get("productos") or [],
        "detalle": _detalle_cliente(pedido),
        "total_usd": pedido.get("total_usd"),
        "descuento_usd": pedido.get("descuento_usd"),
        "entregado": entregado,
        "recibo_emitido_en": pedido.get("recibo_emitido_en") if entregado else None,
        "tiene_recibo": entregado and bool(pedido.get("detalle")) and pedido.get("total_usd") is not None,
    }


@app.get("/api/pedidos")
def api_pedidos_listar(request: Request):
    if not _sesion_activa(request):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    cliente_id = request.session["cliente_id"]
    try:
        filas = get_client().table("pedidos").select("*").eq("cliente_id", cliente_id).execute().data
        pedidos_cliente = [p for p in filas if _activo(p)]
    except Exception:
        logger.exception("No se pudieron obtener los pedidos del cliente")
        return JSONResponse({"error": "No pude conectar, probá de nuevo en un momento"}, status_code=503)
    en_curso = sorted(
        (p for p in pedidos_cliente if not p.get("recibo_enviado_en")),
        key=lambda p: p.get("fecha_entrega") or "",
    )
    historial = sorted(
        (p for p in pedidos_cliente if p.get("recibo_enviado_en")),
        key=lambda p: p.get("recibo_enviado_en") or "",
        reverse=True,
    )
    return {
        "en_curso": [_pedido_cliente(p) for p in en_curso],
        "historial": [_pedido_cliente(p) for p in historial],
    }


def _pedido_propio(client, request, pedido_id):
    filas = client.table("pedidos").select("*").eq("id", pedido_id).execute().data
    if not filas or not _activo(filas[0]):
        raise HTTPException(status_code=404, detail="Pedido no encontrado")
    pedido = filas[0]
    if pedido.get("cliente_id") != request.session.get("cliente_id"):
        raise HTTPException(status_code=403, detail="Este pedido no te pertenece")
    return pedido


@app.put("/api/pedidos/{pedido_id}/direccion")
def api_pedido_editar_direccion(pedido_id: str, entrada: EditarDireccionEntregaIn, request: Request):
    if not _sesion_activa(request):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    client = get_client()
    pedido = _pedido_propio(client, request, pedido_id)
    if pedido.get("recibo_enviado_en"):
        return JSONResponse({"error": "Este pedido ya fue entregado"}, status_code=400)
    direccion = entrada.direccion_entrega.strip()
    if not direccion:
        return JSONResponse({"error": "Especificá una dirección"}, status_code=400)
    actualizacion = {
        "direccion_entrega": direccion,
        "piso_entrega": domicilios.opcional(entrada.piso_entrega),
        "depto_entrega": domicilios.opcional(entrada.depto_entrega),
        "lat": None,
        "lng": None,
    }
    client.table("pedidos").update(actualizacion).eq("id", pedido_id).execute()
    return {"ok": True}


@app.delete("/api/pedidos/{pedido_id}")
def api_pedido_eliminar(pedido_id: str, request: Request):
    if not _sesion_activa(request):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    client = get_client()
    pedido = _pedido_propio(client, request, pedido_id)
    if pedido.get("recibo_enviado_en"):
        return JSONResponse({"error": "Ya fue entregado, no se puede eliminar"}, status_code=400)
    pedidos.eliminar_pedido(client, pedido_id, request.session["cliente_id"])
    return {"ok": True}


@app.get("/api/pedidos/{pedido_id}/recibo.pdf")
def api_pedido_pdf_recibo(pedido_id: str, request: Request):
    if not _sesion_activa(request):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    client = get_client()
    pedido = _pedido_propio(client, request, pedido_id)
    if not pedido.get("recibo_enviado_en"):
        return JSONResponse({"error": "Este pedido todavía no tiene un recibo emitido"}, status_code=400)
    if not pedido.get("detalle") or pedido.get("total_usd") is None:
        return JSONResponse({"error": "Este pedido no tiene el detalle necesario para el recibo"}, status_code=400)
    emitido_en = pedido.get("recibo_emitido_en") or pedido["recibo_enviado_en"]
    clientes_fila = client.table("clientes").select("*").eq("id", pedido.get("cliente_id")).execute().data
    if not clientes_fila:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    contenido = recibos.pdf_recibo(
        clientes_fila[0],
        {**pedido, "recibo_emitido_en": emitido_en},
        fotos=_descargar_fotos_series(client, pedido),
    )
    nombre = f"recibo-{pedido.get('recibo_id') or pedido_id}.pdf"
    return Response(contenido, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{nombre}"'})


@app.put("/admin/pedidos/{pedido_id}/fecha-entrega")
def admin_pedido_editar_fecha(pedido_id: str, entrada: EditarFechaEntregaIn, request: Request):
    if not (_clientes_admin_activo(request) or _cadete_activo(request)):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    client = get_client()
    filas = client.table("pedidos").select("*").eq("id", pedido_id).execute().data
    if not filas or not _activo(filas[0]):
        raise HTTPException(status_code=404, detail="Pedido no encontrado")
    if not _puede_operar_entrega(request, filas[0]):
        raise HTTPException(status_code=403, detail="Esta entrega no está asignada a tu usuario")
    if filas[0].get("recibo_enviado_en"):
        return JSONResponse({"error": "No se puede editar una entrega con recibo emitido"}, status_code=400)
    pedido = pedidos.editar_fecha_entrega(client, pedido_id, entrada.fecha_entrega)
    return {"ok": True, "pedido_id": pedido["id"], "fecha_entrega": pedido["fecha_entrega"]}


def _expira_en_papelera(borrado_en):
    if not borrado_en:
        return "—"
    try:
        momento = datetime.fromisoformat(borrado_en.replace("Z", "+00:00"))
    except ValueError:
        return "—"
    if momento.tzinfo is None:
        momento = momento.replace(tzinfo=timezone.utc)
    restante = timedelta(hours=48) - (datetime.now(timezone.utc) - momento)
    if restante <= timedelta(0):
        return "se está por purgar"
    horas = int(restante.total_seconds() // 3600)
    if horas < 1:
        return "se borra definitivamente en menos de 1 h"
    return f"se borra definitivamente en {horas} h"


def _tarjeta_papelera(tipo, fila, clientes_por_id):
    item_id = html.escape(fila.get("id", ""))
    if tipo == "pedido":
        cliente = clientes_por_id.get(fila.get("cliente_id"), {})
        titulo = f"Pedido de {html.escape(cliente.get('nombre', '') or 'cliente')}"
    else:
        titulo = f"Nota: {html.escape(fila.get('titulo') or '')}"
    borrado_por = html.escape(fila.get("borrado_por") or "—")
    borrado_en_raw = fila.get("borrado_en")
    fecha, dia_semana, hora = _formatear_fecha_ar(borrado_en_raw)
    borrado_en = html.escape(f"{fecha} · {dia_semana} · {hora}" if borrado_en_raw else "—")
    expira = html.escape(_expira_en_papelera(borrado_en_raw))
    return (
        f'<div class="papelera-item"><div class="papelera-item-detalle">'
        f'<strong>{titulo}</strong><br><span>Borrado por {borrado_por} · {borrado_en}</span>'
        f'<br><span class="papelera-item-expira">{expira}</span></div>'
        f'<div class="papelera-item-acciones">'
        f'<button class="btn-restaurar-papelera" type="button" data-tipo="{tipo}" data-id="{item_id}">Restaurar</button>'
        f'</div></div>'
    )


def _pagina_papelera(request: Request, titulo_pagina: str, pedidos_borrados, tareas_borradas, clientes_por_id, url_salir, pwa_head=None, estilo=None):
    pwa_head = _ADMIN_CLIENTES_PWA_HEAD if pwa_head is None else pwa_head
    estilo = _ADMIN_CLIENTES_ESTILO if estilo is None else estilo
    items_html = "".join(
        [_tarjeta_papelera("pedido", p, clientes_por_id) for p in pedidos_borrados]
        + [_tarjeta_papelera("tarea", t, clientes_por_id) for t in tareas_borradas]
    ) or '<p class="papelera-vacia">No hay elementos borrados.</p>'
    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<title>{titulo_pagina}</title>{pwa_head}{estilo}
<style>
  .papelera-item {{ display:flex; justify-content:space-between; align-items:center; gap:12px; padding:12px; border:1px solid var(--op-border-strong); border-radius:var(--op-r-sm); margin-bottom:8px; background:var(--op-surface); }}
  .papelera-item-detalle span {{ color:var(--op-text-dim); font-size:var(--op-fs-small); }}
  .papelera-vacia {{ color:var(--op-text-dim); padding:20px 0; }}
</style>
</head><body>
<div class="panel">
  <div class="panel-header"><h1>{titulo_pagina}</h1>
    <div class="panel-header-acciones"><a class="volver admin-volver ttra-volver ttra-volver-flecha" href="{url_salir}" aria-label="Volver" title="Volver"><svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M19 12H5M11 6l-6 6 6 6"/></svg></a></div>
  </div>
  <section>{items_html}</section>
</div>
<script>
document.querySelectorAll(".btn-restaurar-papelera").forEach((btn) => {{
  btn.addEventListener("click", async () => {{
    btn.disabled = true;
    const r = await fetch(`/admin/papelera/${{btn.dataset.tipo}}/${{btn.dataset.id}}/restaurar`, {{ method: "POST" }});
    if (!r.ok) {{ await TTRAdminAviso("No se pudo restaurar."); btn.disabled = false; return; }}
    location.reload();
  }});
}});
</script>
</body></html>"""


@app.get("/admin/papelera", response_class=HTMLResponse)
def admin_papelera(request: Request):
    if not _clientes_admin_activo(request):
        raise HTTPException(status_code=401, detail="Sesión de admin requerida")
    client = get_client()
    pedidos_borrados, tareas_borradas = _purgar_y_listar_papelera(client)
    clientes_por_id = {c.get("id"): c for c in client.table("clientes").select("*").execute().data}
    if request.query_params.get("fragmento") == "1":
        return "".join(
            [_tarjeta_papelera("pedido", p, clientes_por_id) for p in pedidos_borrados]
            + [_tarjeta_papelera("tarea", t, clientes_por_id) for t in tareas_borradas]
        ) or '<p class="papelera-vacia">No hay elementos borrados.</p>'
    return RedirectResponse("/admin/clientes#borrados", status_code=303)


@app.get("/admin/cadete/papelera", response_class=HTMLResponse)
def admin_cadete_papelera(request: Request):
    if not _cadete_activo(request):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    client = get_client()
    pedidos_borrados, tareas_borradas = _purgar_y_listar_papelera(client, asignado_a=_slug_cadete(request))
    clientes_por_id = {c.get("id"): c for c in client.table("clientes").select("*").execute().data}
    return _pagina_papelera(
        request, "Borrados", pedidos_borrados, tareas_borradas, clientes_por_id, "/admin/cadete",
        pwa_head=_CADETE_PWA_HEAD, estilo=_CADETE_ESTILO,
    )


@app.post("/admin/papelera/{tipo}/{item_id}/restaurar")
def admin_papelera_restaurar(tipo: Literal["pedido", "tarea"], item_id: str, request: Request):
    if not (_clientes_admin_activo(request) or _cadete_activo(request)):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    client = get_client()
    tabla = "pedidos" if tipo == "pedido" else "tareas_entrega"
    filas = client.table(tabla).select("*").eq("id", item_id).execute().data
    if not filas:
        raise HTTPException(status_code=404, detail="No encontrado")
    fila = filas[0]
    if not fila.get("borrado_en"):
        raise HTTPException(status_code=404, detail="No está borrado")
    if not _clientes_admin_activo(request):
        propio = fila.get("asignado_a") == _slug_cadete(request) or fila.get("borrado_por") == _slug_cadete(request)
        if not propio:
            raise HTTPException(status_code=403, detail="No podés restaurar este elemento")
    if tipo == "pedido":
        pedidos.restaurar_pedido(client, item_id)
    else:
        client.table("tareas_entrega").update({"borrado_en": None, "borrado_por": None}).eq("id", item_id).execute()
    return {"ok": True, "tipo": tipo, "id": item_id}


def _mandar_mail_cancelacion(request, pedido):
    """Mail de pedido cancelado al cliente (ver web/mail_pedido.py)."""
    mail_pedido.notificar_cancelacion(get_client(), pedido, _public_app_base_url(request))


@app.delete("/admin/pedidos/{pedido_id}")
def admin_pedido_eliminar(pedido_id: str, request: Request, background_tasks: BackgroundTasks):
    if not _clientes_admin_activo(request):
        raise HTTPException(status_code=401, detail="Sesión de admin requerida")
    client = get_client()
    filas = client.table("pedidos").select("*").eq("id", pedido_id).execute().data
    if not filas or not _activo(filas[0]):
        raise HTTPException(status_code=404, detail="Pedido no encontrado")
    pedidos.eliminar_pedido(client, pedido_id, _quien_opera(request))
    # Uno ya entregado se borra del historial como limpieza: no es una cancelación.
    if not filas[0].get("recibo_enviado_en"):
        background_tasks.add_task(_mandar_mail_cancelacion, request, filas[0])
    return {"ok": True}


@app.put("/admin/pedidos/{pedido_id}/direccion")
def admin_pedido_agregar_direccion(pedido_id: str, entrada: EditarDireccionEntregaIn, request: Request):
    if not (_clientes_admin_activo(request) or _cadete_activo(request)):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    direccion = entrada.direccion_entrega.strip()
    if not direccion:
        return JSONResponse({"error": "Ingresá una dirección de entrega"}, status_code=400)
    client = get_client()
    filas = client.table("pedidos").select("*").eq("id", pedido_id).execute().data
    if not filas or not _activo(filas[0]):
        raise HTTPException(status_code=404, detail="Pedido no encontrado")
    if not _puede_operar_entrega(request, filas[0]):
        raise HTTPException(status_code=403, detail="Esta entrega no está asignada a tu usuario")
    if filas[0].get("recibo_enviado_en"):
        return JSONResponse({"error": "No se puede editar una entrega con recibo emitido"}, status_code=400)
    cambios = {
        "direccion_entrega": direccion,
        "piso_entrega": domicilios.opcional(entrada.piso_entrega),
        "depto_entrega": domicilios.opcional(entrada.depto_entrega),
    }
    client.table("pedidos").update(cambios).eq("id", pedido_id).execute()
    return {"ok": True, "pedido_id": pedido_id, **cambios}


@app.put("/admin/pedidos/{pedido_id}/derivar")
def admin_pedido_derivar(pedido_id: str, entrada: DerivarEntregaIn, request: Request):
    es_admin = _clientes_admin_activo(request)
    es_cadete = _cadete_activo(request)
    if not (es_admin or es_cadete):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    client = get_client()
    filas = client.table("pedidos").select("*").eq("id", pedido_id).execute().data
    if not filas or not _activo(filas[0]):
        raise HTTPException(status_code=404, detail="Pedido no encontrado")
    if not es_admin:
        # El cadete solo puede devolverle a Vlad un pedido que ya es suyo
        # (nunca auto-asignarse uno ajeno ni tocar sus observaciones).
        if entrada.derivado or filas[0].get("asignado_a") != _slug_cadete(request):
            raise HTTPException(status_code=403, detail="No podés derivar este pedido")
        client.table("pedidos").update({"asignado_a": None}).eq("id", pedido_id).execute()
        return {"ok": True, "pedido_id": pedido_id, "asignado_a": None}
    asignado_a = _cadete_destino(client, entrada.cadete) if entrada.derivado else None
    observaciones = ((entrada.observaciones or "").strip() or None) if entrada.derivado else None
    client.table("pedidos").update({
        "asignado_a": asignado_a, "observaciones_cadete": observaciones, "visto_en": None,
    }).eq("id", pedido_id).execute()
    if asignado_a:
        filas_cliente = client.table("clientes").select("nombre,apellido").eq("id", filas[0].get("cliente_id")).execute().data
        nombre_cliente = (
            f"{filas_cliente[0].get('nombre', '')} {filas_cliente[0].get('apellido', '')}".strip()
            if filas_cliente else ""
        ) or "un cliente"
        push_cadete.enviar_push_cadete(
            client, "📦 Nuevo pedido asignado", f"Te asignaron la entrega de {nombre_cliente}.", slug=asignado_a
        )
    return {"ok": True, "pedido_id": pedido_id, "asignado_a": asignado_a}


@app.put("/admin/entregas/orden")
def admin_reordenar_entregas(entrada: ReordenarEntregasIn, request: Request):
    if not _clientes_admin_activo(request):
        raise HTTPException(status_code=401, detail="Sesión de admin requerida")
    client = get_client()
    fecha_hoy = entregas.ahora_argentina().date().isoformat()
    pedidos_hoy = [
        pedido for pedido in client.table("pedidos").select("*").execute().data
        if _activo(pedido) and pedido.get("fecha_entrega") == fecha_hoy and not pedido.get("recibo_enviado_en")
    ]
    tareas_hoy = [
        tarea for tarea in client.table("tareas_entrega").select("*").eq("fecha_entrega", fecha_hoy).execute().data
        if _activo(tarea) and not tarea.get("completada_en")
    ]
    esperados = {("pedido", pedido["id"]) for pedido in pedidos_hoy} | {("tarea", tarea["id"]) for tarea in tareas_hoy}
    recibidos = [(item.tipo, item.id) for item in entrada.items]
    if len(recibidos) != len(set(recibidos)) or set(recibidos) != esperados:
        return JSONResponse({"error": "Las entregas cambiaron. Recargá el listado."}, status_code=409)
    for orden, (tipo, entrega_id) in enumerate(recibidos, start=1):
        tabla, campo = ("pedidos", "orden_entrega") if tipo == "pedido" else ("tareas_entrega", "orden")
        client.table(tabla).update({campo: orden}).eq("id", entrega_id).execute()
    return {"ok": True}


@app.post("/admin/tareas-entrega")
def admin_crear_tarea_entrega(entrada: TareaEntregaIn, request: Request):
    es_admin = _clientes_admin_activo(request)
    es_cadete = _cadete_activo(request)
    if not (es_admin or es_cadete):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    client = get_client()
    existentes = client.table("tareas_entrega").select("orden").eq(
        "fecha_entrega", entrada.fecha_entrega.isoformat()
    ).execute().data
    orden = max((int(t.get("orden") or 0) for t in existentes), default=0) + 1
    # El admin decide con el checkbox "Enviar a Alejo" si la tarea le queda
    # asignada o no. El cadete crea notas propias asignadas a él por default,
    # salvo que tilde "Derivar a Vlad" al crearla (se la manda directo, sin
    # el paso extra de derivarla después).
    if es_admin and not entrada.desde_panel_cadete:
        asignado_a = _cadete_destino(client, entrada.cadete) if (entrada.enviar_a_alejo or entrada.cadete) else None
    else:
        asignado_a = None if entrada.derivar_a_vlad else _slug_cadete(request)
    tarea = {
        "id": str(uuid.uuid4()),
        "fecha_entrega": entrada.fecha_entrega.isoformat(),
        "titulo": entrada.titulo.strip(),
        "cliente_id": (entrada.cliente_id or "").strip() or None,
        "cliente_nombre": (entrada.cliente_nombre or "").strip() or None,
        "nota": (entrada.nota or "").strip() or None,
        "direccion": (entrada.direccion or "").strip() or None,
        "orden": orden,
        "asignado_a": asignado_a,
    }
    if entrada.monto_cadete is not None:
        # Lo que se le paga a Alejo lo define solo el admin: si no, el cadete
        # podría crearse una tarea con el monto que quiera y completarla.
        if not es_admin or entrada.desde_panel_cadete:
            raise HTTPException(status_code=403, detail="Solo el admin define el monto de una tarea")
        tarea["monto_cadete"] = entrada.monto_cadete
    client.table("tareas_entrega").insert(tarea).execute()
    if es_admin and asignado_a:
        push_cadete.enviar_push_cadete(client, "📝 Nueva nota asignada", tarea["titulo"], slug=asignado_a)
    return {"ok": True, "tarea": tarea}


@app.post("/admin/tareas-entrega/{tarea_id}/completar")
def admin_completar_tarea_entrega(tarea_id: str, request: Request):
    if not (_clientes_admin_activo(request) or _cadete_activo(request)):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    client = get_client()
    filas = client.table("tareas_entrega").select("*").eq("id", tarea_id).execute().data
    if not filas or not _activo(filas[0]):
        raise HTTPException(status_code=404, detail="Tarea no encontrada")
    if not _puede_operar_entrega(request, filas[0]):
        raise HTTPException(status_code=403, detail="Esta tarea no está asignada a tu usuario")
    completada_en = datetime.now(timezone.utc).isoformat()
    actualizacion_tarea = {"completada_en": completada_en}
    if _quien_opera(request) not in (None, "Vlad"):
        observacion_previa = (filas[0].get("observaciones_cadete") or "").strip()
        if "Entregado por " not in observacion_previa:
            entregado = f"Entregado por {cadetes.nombre_de(_slug_cadete(request))}"
            actualizacion_tarea["observaciones_cadete"] = (
                f"{observacion_previa} · {entregado}" if observacion_previa else entregado
            )
    client.table("tareas_entrega").update(actualizacion_tarea).eq("id", tarea_id).execute()
    if filas[0].get("asignado_a"):
        saldo_cadete.registrar(client, "tarea", filas[0], filas[0].get("titulo"), cadete=filas[0]["asignado_a"])
    return {"ok": True, "tarea_id": tarea_id, "completada_en": completada_en}


@app.post("/admin/tareas-entrega/{tarea_id}/restaurar")
def admin_restaurar_tarea_entrega(tarea_id: str, request: Request):
    """Deshace un "Completado": la nota vuelve a pendientes y su monto se
    resta de lo que se le debe a Alejo (completarla de nuevo lo vuelve a sumar)."""
    if not (_clientes_admin_activo(request) or _cadete_activo(request)):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    client = get_client()
    filas = client.table("tareas_entrega").select("*").eq("id", tarea_id).execute().data
    if not filas or not _activo(filas[0]):
        raise HTTPException(status_code=404, detail="Tarea no encontrada")
    if not _puede_operar_entrega(request, filas[0]):
        raise HTTPException(status_code=403, detail="Esta tarea no está asignada a tu usuario")
    if not filas[0].get("completada_en"):
        raise HTTPException(status_code=409, detail="La tarea no está completada")
    observaciones = (filas[0].get("observaciones_cadete") or "").strip()
    observaciones = re.sub(r"(?:\s*·\s*)?Entregado por [^·]+", "", observaciones).strip(" ·") or None
    client.table("tareas_entrega").update(
        {"completada_en": None, "observaciones_cadete": observaciones}
    ).eq("id", tarea_id).execute()
    restado = saldo_cadete.anular(client, "tarea", tarea_id)
    return {"ok": True, "tarea_id": tarea_id, "monto_restado": restado}


@app.put("/admin/tareas-entrega/{tarea_id}/direccion")
def admin_tarea_agregar_direccion(tarea_id: str, entrada: EditarDireccionEntregaIn, request: Request):
    if not (_clientes_admin_activo(request) or _cadete_activo(request)):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    direccion = entrada.direccion_entrega.strip()
    if not direccion:
        return JSONResponse({"error": "Ingresá una dirección de entrega"}, status_code=400)
    client = get_client()
    filas = client.table("tareas_entrega").select("*").eq("id", tarea_id).execute().data
    if not filas or not _activo(filas[0]):
        raise HTTPException(status_code=404, detail="Tarea no encontrada")
    if not _puede_operar_entrega(request, filas[0]):
        raise HTTPException(status_code=403, detail="Esta tarea no está asignada a tu usuario")
    client.table("tareas_entrega").update({"direccion": direccion}).eq("id", tarea_id).execute()
    return {"ok": True, "tarea_id": tarea_id, "direccion": direccion}


class EditarTextoTareaIn(BaseModel):
    titulo: str = Field(max_length=200)
    nota: str = Field(default="", max_length=1000)


@app.put("/admin/tareas-entrega/{tarea_id}/texto")
def admin_tarea_editar_texto(tarea_id: str, entrada: EditarTextoTareaIn, request: Request):
    if not _clientes_admin_activo(request):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    titulo = entrada.titulo.strip()
    if not titulo:
        return JSONResponse({"error": "La tarea no puede quedar vacía"}, status_code=400)
    nota = entrada.nota.strip() or None
    client = get_client()
    filas = client.table("tareas_entrega").select("*").eq("id", tarea_id).execute().data
    if not filas or not _activo(filas[0]):
        raise HTTPException(status_code=404, detail="Tarea no encontrada")
    client.table("tareas_entrega").update({"titulo": titulo, "nota": nota}).eq("id", tarea_id).execute()
    return {"ok": True, "tarea_id": tarea_id, "titulo": titulo, "nota": nota}


@app.put("/admin/punto-encuentro")
def admin_punto_encuentro(entrada: PuntoEncuentroIn, request: Request):
    """Vlad o Alejo cargan (o quitan) la dirección donde se encuentran ese día."""
    quien = _quien_opera(request)
    if not quien:
        raise HTTPException(status_code=401, detail="Sesión requerida")
    fila = {
        "fecha": entrada.fecha.isoformat(),
        "direccion": entrada.direccion.strip() or None,
        "actualizado_por": quien,
        "actualizado_en": datetime.now(timezone.utc).isoformat(),
    }
    client = get_client()
    if client.table(_TABLA_PUNTO_ENCUENTRO).select("fecha").eq("fecha", fila["fecha"]).execute().data:
        client.table(_TABLA_PUNTO_ENCUENTRO).update(fila).eq("fecha", fila["fecha"]).execute()
    else:
        client.table(_TABLA_PUNTO_ENCUENTRO).insert(fila).execute()
    # Su panel no se refresca solo: sin aviso, Alejo no se entera del punto
    # que fijó Vlad hasta que recarga la página.
    if quien == "Vlad" and fila["direccion"]:
        push_cadete.enviar_push_cadete(client, "📍 Punto de encuentro", fila["direccion"])
    return {"ok": True, **fila}


def _marcar_visto(request: Request, tabla: str, entidad_id: str):
    """Alejo marca que ya vio la entrega/nota: solo se guarda la hora, nada más cambia.

    El botón solo existe en el panel de Alejo, así que alcanza con su sesión
    aunque en el mismo navegador también esté abierta la de admin.
    """
    if not _cadete_activo(request):
        raise HTTPException(status_code=403, detail="Solo el cadete puede marcar como visto")
    client = get_client()
    filas = client.table(tabla).select("*").eq("id", entidad_id).execute().data
    if not filas or not _activo(filas[0]):
        raise HTTPException(status_code=404, detail="No encontrado")
    if filas[0].get("asignado_a") != _slug_cadete(request):
        raise HTTPException(status_code=403, detail="No está asignado a tu usuario")
    visto_en = filas[0].get("visto_en")
    if not visto_en:
        visto_en = datetime.now(timezone.utc).isoformat()
        client.table(tabla).update({"visto_en": visto_en}).eq("id", entidad_id).execute()
    return {"ok": True, "visto_en": visto_en}


@app.post("/admin/pedidos/{pedido_id}/visto")
def admin_pedido_visto(pedido_id: str, request: Request):
    return _marcar_visto(request, "pedidos", pedido_id)


@app.post("/admin/tareas-entrega/{tarea_id}/visto")
def admin_tarea_visto(tarea_id: str, request: Request):
    return _marcar_visto(request, "tareas_entrega", tarea_id)


@app.put("/admin/tareas-entrega/{tarea_id}/derivar")
def admin_tarea_derivar(tarea_id: str, entrada: DerivarEntregaIn, request: Request):
    es_admin = _clientes_admin_activo(request)
    es_cadete = _cadete_activo(request)
    if not (es_admin or es_cadete):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    client = get_client()
    filas = client.table("tareas_entrega").select("*").eq("id", tarea_id).execute().data
    if not filas or not _activo(filas[0]):
        raise HTTPException(status_code=404, detail="Tarea no encontrada")
    if not es_admin:
        # El cadete solo puede devolverle a Vlad una nota que ya es suya
        # (nunca auto-asignarse una tarea ajena ni tocar sus observaciones).
        if entrada.derivado or filas[0].get("asignado_a") != _slug_cadete(request):
            raise HTTPException(status_code=403, detail="No podés derivar esta tarea")
        client.table("tareas_entrega").update({"asignado_a": None}).eq("id", tarea_id).execute()
        return {"ok": True, "tarea_id": tarea_id, "asignado_a": None}
    asignado_a = _cadete_destino(client, entrada.cadete) if entrada.derivado else None
    observaciones = ((entrada.observaciones or "").strip() or None) if entrada.derivado else None
    client.table("tareas_entrega").update({
        "asignado_a": asignado_a, "observaciones_cadete": observaciones, "visto_en": None,
    }).eq("id", tarea_id).execute()
    if asignado_a:
        push_cadete.enviar_push_cadete(client, "📝 Nueva nota asignada", filas[0].get("titulo") or "", slug=asignado_a)
    return {"ok": True, "tarea_id": tarea_id, "asignado_a": asignado_a}


@app.put("/admin/tareas-entrega/{tarea_id}/fecha-entrega")
def admin_tarea_editar_fecha(tarea_id: str, entrada: EditarFechaEntregaIn, request: Request):
    if not (_clientes_admin_activo(request) or _cadete_activo(request)):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    client = get_client()
    filas = client.table("tareas_entrega").select("*").eq("id", tarea_id).execute().data
    if not filas or not _activo(filas[0]):
        raise HTTPException(status_code=404, detail="Tarea no encontrada")
    if not _puede_operar_entrega(request, filas[0]):
        raise HTTPException(status_code=403, detail="Esta tarea no está asignada a tu usuario")
    fecha_entrega = entrada.fecha_entrega.isoformat()
    existentes = client.table("tareas_entrega").select("orden").eq("fecha_entrega", fecha_entrega).execute().data
    orden = max((int(tarea.get("orden") or 0) for tarea in existentes), default=0) + 1
    client.table("tareas_entrega").update({
        "fecha_entrega": fecha_entrega,
        "orden": orden,
    }).eq("id", tarea_id).execute()
    return {"ok": True, "tarea_id": tarea_id, "fecha_entrega": fecha_entrega}


@app.delete("/admin/tareas-entrega/{tarea_id}")
def admin_tarea_eliminar(tarea_id: str, request: Request):
    if not _clientes_admin_activo(request):
        raise HTTPException(status_code=401, detail="Sesión de admin requerida")
    client = get_client()
    filas = client.table("tareas_entrega").select("*").eq("id", tarea_id).execute().data
    if not filas or not _activo(filas[0]):
        raise HTTPException(status_code=404, detail="Tarea no encontrada")
    client.table("tareas_entrega").update({
        "borrado_en": datetime.now(timezone.utc).isoformat(),
        "borrado_por": _quien_opera(request),
    }).eq("id", tarea_id).execute()
    return {"ok": True, "tarea_id": tarea_id}


@app.post("/admin/tareas-entrega/{tarea_id}/recibo-manual")
async def admin_tarea_recibo_manual(tarea_id: str, request: Request):
    if not (_clientes_admin_activo(request) or _cadete_activo(request)):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    client = get_client()
    filas = client.table("tareas_entrega").select("*").eq("id", tarea_id).execute().data
    if not filas or not _activo(filas[0]):
        raise HTTPException(status_code=404, detail="Nota no encontrada")
    tarea = filas[0]
    if not _puede_operar_entrega(request, tarea):
        raise HTTPException(status_code=403, detail="Esta nota no está asignada a tu usuario")

    formulario = await request.form()
    nombre_cliente = (formulario.get("nombre") or "").strip()
    email_cliente = (formulario.get("email") or "").strip()
    if not nombre_cliente or not email_cliente:
        return JSONResponse({"error": "Nombre y email son obligatorios"}, status_code=400)
    try:
        items_crudos = json.loads(formulario.get("items") or "[]")
        items = recibos_manuales.construir_items(items_crudos)
    except (ValueError, TypeError) as e:
        return JSONResponse({"error": str(e)}, status_code=400)

    total_usd = recibos_manuales.calcular_total(items)
    recibo_id = _nuevo_recibo_id(client)
    emitido_en = datetime.now(timezone.utc).isoformat()
    pedido_para_mail = recibos_manuales.armar_pedido_like(
        nombre_cliente, items, total_usd, recibo_id, emitido_en, _quien_opera(request),
    )
    partes_nombre = nombre_cliente.split(" ", 1)
    cliente_para_mail = {
        "nombre": partes_nombre[0],
        "apellido": partes_nombre[1] if len(partes_nombre) > 1 else "",
        "email": email_cliente,
    }

    fotos_pdf, adjuntos_fotos, fotos_guardadas = [], [], []
    for foto in formulario.getlist("fotos")[:10]:
        if not getattr(foto, "filename", None):
            continue
        contenido = await foto.read()
        if not contenido or len(contenido) > 2_500_000:
            return JSONResponse({"error": "Cada foto comprimida debe pesar menos de 2,5 MB"}, status_code=400)
        if not _foto_valida(contenido):
            return JSONResponse({"error": "La foto tiene que ser JPG, PNG o WebP"}, status_code=400)
        nombre_archivo = f"serie-{uuid.uuid4().hex}.jpg"
        ruta = f"recibos-manuales/{tarea_id}/{nombre_archivo}"
        client.storage.from_("recibos-series").upload(ruta, contenido, {"content-type": "image/jpeg"})
        fotos_guardadas.append(ruta)
        fotos_pdf.append(contenido)
        adjuntos_fotos.append({"filename": nombre_archivo, "content": contenido})

    try:
        pdf_adjunto = recibos.pdf_recibo(cliente_para_mail, pedido_para_mail, fotos=fotos_pdf)
        enviar_email(
            email_cliente,
            f"Recibo {recibo_id} — The Tech Room Arg",
            recibos.html_recibo(cliente_para_mail, pedido_para_mail),
            [{"filename": f"recibo-{recibo_id}.pdf", "content": pdf_adjunto}, *adjuntos_fotos],
        )
    except EnvioEmailError as e:
        return JSONResponse({"error": str(e)}, status_code=502)

    registro = {
        "id": str(uuid.uuid4()),
        "tarea_id": tarea_id,
        "nombre_cliente": nombre_cliente,
        "email_cliente": email_cliente,
        "items": items,
        "total_usd": total_usd,
        "fotos_series": fotos_guardadas,
        "recibo_id": recibo_id,
        "creado_por": _quien_opera(request),
        "creado_en": emitido_en,
        "enviado_en": datetime.now(timezone.utc).isoformat(),
    }
    client.table("recibos_manuales").insert(registro).execute()
    client.table("tareas_entrega").update({"completada_en": emitido_en}).eq("id", tarea_id).execute()
    return {"ok": True, "recibo_id": recibo_id}


@app.get("/api/entregas-disponibles")
def api_entregas_disponibles():
    ahora = entregas.ahora_argentina()
    opciones = entregas.opciones_entrega(ahora)
    return {"opciones": [{**opcion, "etiqueta": entregas.etiqueta_entrega(opcion["fecha"], ahora)} for opcion in opciones]}


@app.post("/api/descuentos/validar")
def api_descuentos_validar(entrada: DescuentoCodigoIn, request: Request):
    cliente_id = request.session.get("cliente_id")
    if not cliente_id:
        raise HTTPException(status_code=401, detail="Sesión requerida")
    if _debe_cambiar_password(request):
        raise HTTPException(status_code=403, detail="Tenés que elegir una contraseña nueva antes de seguir")
    descuento = _validar_descuento_codigo(cliente_id, entrada)
    if not descuento:
        return JSONResponse({"error": "Código inválido o sin productos aplicables para este carrito"}, status_code=400)
    return {"ok": True, **descuento}


@app.post("/api/descuentos/consumir")
def api_descuentos_consumir(entrada: DescuentoCodigoIn, request: Request):
    cliente_id = request.session.get("cliente_id")
    if not cliente_id:
        raise HTTPException(status_code=401, detail="Sesión requerida")
    if _debe_cambiar_password(request):
        raise HTTPException(status_code=403, detail="Tenés que elegir una contraseña nueva antes de seguir")
    return JSONResponse(
        {"error": "Este endpoint fue retirado; el código se consume al guardar el pedido."},
        status_code=410,
    )


@app.post("/api/codigos-promo/validar")
def api_codigos_promo_validar(entrada: CodigoPromoIn, request: Request):
    cliente_id = request.session.get("cliente_id")
    if not cliente_id:
        raise HTTPException(status_code=401, detail="Sesión requerida")
    if _debe_cambiar_password(request):
        raise HTTPException(status_code=403, detail="Tenés que elegir una contraseña nueva antes de seguir")
    fila = _codigo_promo_row(get_client(), entrada.codigo)
    if not fila:
        return JSONResponse({"error": "Código inválido o ya alcanzó el límite de usos"}, status_code=400)
    return {"ok": True, "codigo": fila["code"], "producto_regalo": fila["producto_regalo"]}


@app.post("/api/codigos-promo/consumir")
def api_codigos_promo_consumir(entrada: CodigoPromoIn, request: Request):
    cliente_id = request.session.get("cliente_id")
    if not cliente_id:
        raise HTTPException(status_code=401, detail="Sesión requerida")
    if _debe_cambiar_password(request):
        raise HTTPException(status_code=403, detail="Tenés que elegir una contraseña nueva antes de seguir")
    return JSONResponse(
        {"error": "Este endpoint fue retirado; el regalo se consume al guardar el pedido."},
        status_code=410,
    )


@app.post("/vaiven/acceso")
def habilitar_album_vaiven(request: Request):
    if not _sesion_activa(request):
        return JSONResponse({"error": "Sesión requerida"}, status_code=401,
                            headers={"Cache-Control": "no-store"})
    access = secrets.token_urlsafe(24)
    request.session["vaiven_access"] = {"value": access, "expires": time.time() + 120}
    return JSONResponse({"access": access}, headers={"Cache-Control": "no-store"})


@app.get("/vaiven")
@app.get("/vaiven/")
@app.get("/vaiven.html")
def pagina_vaiven(request: Request):
    grant = request.session.get("vaiven_access", {})
    access = request.query_params.get("access", "")
    allowed = (_sesion_activa(request) and bool(access) and access.isascii() and isinstance(grant, dict)
               and grant.get("expires", 0) > time.time()
               and secrets.compare_digest(access, grant.get("value", "")))
    if not allowed:
        return FileResponse(str(BASE / "static" / "vaiven-denied.html"), status_code=403,
                            headers={"Cache-Control": "no-store"})
    request.session.pop("vaiven_access", None)
    return FileResponse(str(BASE / "static" / "vaiven.html"), headers={"Cache-Control": "no-store"})


@app.post("/bitu/acceso")
def habilitar_album_bitu(request: Request):
    if not _sesion_activa(request):
        return JSONResponse({"error": "Sesión requerida"}, status_code=401,
                            headers={"Cache-Control": "no-store"})
    access = secrets.token_urlsafe(24)
    request.session["bitu_access"] = {"value": access, "expires": time.time() + 120}
    return JSONResponse({"access": access}, headers={"Cache-Control": "no-store"})


@app.get("/plan-canje")
@app.get("/plan-canje/")
def pagina_plan_canje():
    return FileResponse(str(BASE / "static" / "plan-canje.html"))


# ---- Plan Canje: solicitudes de iPhone usado como parte de pago ----

# Fotos que pide la página (frente, reverso, costado y batería) y tope de
# solicitudes abiertas por cliente, para que nadie llene el panel.
_CANJE_FOTOS = len(canjes.ROTULOS_FOTOS)
_CANJE_PENDIENTES_MAX = 3
_CANJE_AVISO_EMAIL = os.environ.get("CANJE_AVISO_EMAIL", "thetechroomarg@gmail.com")


@app.get("/api/canje/tabla")
def api_canje_tabla():
    return canjes.cargar_tabla()


@app.post("/api/canje/solicitudes", status_code=201)
async def api_canje_solicitar(request: Request):
    if not _sesion_activa(request):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    formulario = await request.form()
    equipo = canjes.buscar_equipo(str(formulario.get("equipo") or ""))
    if equipo is None:
        return JSONResponse({"error": "Elegí el modelo y la capacidad de tu iPhone"}, status_code=400)
    # Caja y cable se declaran siempre (cada faltante baja el valor US$ 15): sin
    # el dato no se calcula nada, así un formulario viejo no pasa de largo.
    caja, cable = str(formulario.get("con_caja") or ""), str(formulario.get("con_cable") or "")
    if caja not in ("0", "1") or cable not in ("0", "1"):
        return JSONResponse({"error": "Indicá si tenés la caja original y si entregás el cable"}, status_code=400)
    con_caja, con_cable = caja == "1", cable == "1"
    bateria = str(formulario.get("bateria_80_85") or "")
    if bateria not in ("0", "1"):
        return JSONResponse({"error": "Actualizá la página e indicá si tu batería tiene menos de 85%"}, status_code=400)
    fotos = [f for f in formulario.getlist("fotos") if getattr(f, "filename", None)]
    if len(fotos) != _CANJE_FOTOS:
        return JSONResponse({"error": f"Necesito las {_CANJE_FOTOS} fotos: frente, reverso, lados, bordes y las capturas de batería y de piezas y servicio"},
                            status_code=400)
    contenidos = []
    for foto in fotos:
        contenido = await foto.read()
        if not contenido or len(contenido) > 2_500_000:
            return JSONResponse({"error": "Cada foto comprimida debe pesar menos de 2,5 MB"}, status_code=400)
        if not _foto_valida(contenido):
            return JSONResponse({"error": "Las fotos tienen que ser JPG, PNG o WebP"}, status_code=400)
        contenidos.append(contenido)

    client = get_client()
    cliente_id = request.session["cliente_id"]
    cliente = cuentas.obtener_cliente(client, cliente_id)
    if cliente is None:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    abiertas = [c for c in client.table("canjes").select("*").eq("cliente_id", cliente_id).eq("estado", "pendiente").execute().data or []]
    # El mismo formulario mandado dos veces (doble toque, reintento) es una sola solicitud.
    repetida = next((c for c in abiertas if canjes.es_reenvio(c, equipo, con_caja, con_cable, bateria == "1")), None)
    if repetida:
        return _respuesta_canje(repetida, cliente, equipo)
    if len(abiertas) >= _CANJE_PENDIENTES_MAX:
        return JSONResponse({"error": "Ya tenés solicitudes esperando mi respuesta. Esperá a que las revise."}, status_code=429)

    canje_id = str(uuid.uuid4())
    rutas, adjuntos = [], []
    for indice, contenido in enumerate(contenidos, start=1):
        rotulo = unicodedata.normalize("NFKD", canjes.ROTULOS_FOTOS[indice - 1]).encode("ascii", "ignore").decode()
        nombre = f"{indice}-{rotulo.lower().replace(' ', '-')}.jpg"
        ruta = f"canjes/{canje_id}/{nombre}"
        client.storage.from_(canjes.BUCKET).upload(ruta, contenido, {"content-type": "image/jpeg"})
        rutas.append(ruta)
        adjuntos.append({"filename": nombre, "content": contenido})
    canje = canjes.crear_solicitud(client, cliente_id, equipo, rutas, canje_id=canje_id, con_caja=con_caja, con_cable=con_cable,
                                   bateria_80_85=bateria == "1")
    try:
        enviar_email(
            _CANJE_AVISO_EMAIL, canjes.asunto_aviso(canje, cliente),
            canjes.html_aviso_vlad(canje, cliente, _public_app_base_url(request)),
            adjuntos, reply_to=cliente.get("email") or None,
        )
    except Exception:
        # La solicitud ya está guardada y se ve en /admin/canjes.
        logger.exception("No se pudo enviar el aviso del canje %s", canje_id)
    return _respuesta_canje(canje, cliente, equipo)


def _respuesta_canje(canje, cliente, equipo):
    mensaje = (f"Hola Vlad, soy {cliente.get('nombre') or ''} {cliente.get('apellido') or ''}. "
               f"Te mandé las fotos de mi {equipo['modelo']} {equipo['capacidad']} para el Plan Canje "
               f"(US$ {canje['valor_usd']}"
               f"{', ' + canjes.texto_accesorios(canje) if canjes.texto_accesorios(canje) else ''}). ¿Lo podés revisar?").replace("  ", " ")
    return {"ok": True, "id": canje["id"], "whatsapp_url": f"{WHATSAPP}?text={quote(mensaje)}"}


def _canje_admin_o_401(request: Request):
    if not _clientes_admin_activo(request):
        raise HTTPException(status_code=401, detail="Sesión de admin requerida")


@app.get("/admin/canjes", response_class=HTMLResponse)
def admin_canjes(request: Request):
    _canje_admin_o_401(request)
    if request.query_params.get("fragmento") != "1":
        return RedirectResponse("/admin/clientes#canjes", status_code=303)
    client = get_client()
    clientes = {c["id"]: c for c in client.table("clientes").select("*").execute().data if c.get("id")}
    return paginas_canjes.html_fragmento(
        canjes.listar(client), clientes,
        stock_usados.leer_registro(PRODUCTOS_PATH), _cargar_cotizacion_catalogo())


@app.get("/admin/canjes/{canje_id}/foto/{indice}")
def admin_canje_foto(canje_id: str, indice: int, request: Request):
    _canje_admin_o_401(request)
    canje = canjes.obtener(get_client(), canje_id)
    fotos = (canje or {}).get("fotos") or []
    if not 0 <= indice < len(fotos):
        raise HTTPException(status_code=404, detail="Foto no encontrada")
    try:
        contenido = get_client().storage.from_(canjes.BUCKET).download(fotos[indice])
    except Exception:
        logger.exception("No se pudo leer la foto %s del canje %s", indice, canje_id)
        raise HTTPException(status_code=502, detail="No pude leer la foto")
    return Response(contenido, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})


class CanjeRechazoIn(BaseModel):
    motivo: str = ""


def _avisar_resultado_canje(client, canje, request):
    cliente = cuentas.obtener_cliente(client, canje["cliente_id"]) or {}
    if not cliente.get("email"):
        return False
    try:
        enviar_email(cliente["email"], canjes.asunto_resultado(canje),
                     canjes.html_resultado_cliente(canje, cliente, _public_app_base_url(request)))
        return True
    except Exception:
        logger.exception("No se pudo avisar al cliente el resultado del canje %s", canje["id"])
        return False


@app.post("/admin/canjes/{canje_id}/aprobar")
def admin_canje_aprobar(canje_id: str, request: Request):
    _canje_admin_o_401(request)
    client = get_client()
    try:
        canje, codigo = canjes.aprobar(client, canje_id)
    except canjes.CanjeError as exc:
        return JSONResponse({"error": str(exc)}, status_code=409)
    avisado = _avisar_resultado_canje(client, canje, request)
    return {"ok": True, "codigo": codigo, "valor_usd": canje["valor_usd"], "avisado": avisado}


@app.post("/admin/canjes/{canje_id}/rechazar")
def admin_canje_rechazar(canje_id: str, entrada: CanjeRechazoIn, request: Request):
    _canje_admin_o_401(request)
    client = get_client()
    try:
        canje = canjes.rechazar(client, canje_id, entrada.motivo)
    except canjes.CanjeError as exc:
        return JSONResponse({"error": str(exc)}, status_code=409)
    avisado = _avisar_resultado_canje(client, canje, request)
    return {"ok": True, "avisado": avisado}


@app.post("/admin/canjes/{canje_id}/cancelar")
def admin_canje_cancelar(canje_id: str, entrada: CanjeRechazoIn, request: Request):
    _canje_admin_o_401(request)
    client = get_client()
    try:
        canje = canjes.cancelar(client, canje_id, entrada.motivo)
    except canjes.CanjeError as exc:
        return JSONResponse({"error": str(exc)}, status_code=409)
    avisado = _avisar_resultado_canje(client, canje, request)
    return {"ok": True, "avisado": avisado}


class CanjePublicarIn(BaseModel):
    usd: int = Field(gt=0, le=100000)
    color: str = Field(min_length=1, max_length=40)
    bateria: int = Field(ge=1, le=100)


@app.post("/admin/canjes/{canje_id}/publicar")
def admin_canje_publicar(canje_id: str, entrada: CanjePublicarIn, request: Request):
    _canje_admin_o_401(request)
    client = get_client()
    canje = canjes.obtener(client, canje_id)
    if canje is None:
        return JSONResponse({"error": "No encontré la solicitud"}, status_code=404)
    if canje.get("estado") != "aprobado":
        return JSONResponse({"error": "Solo se publican equipos de canjes aprobados"}, status_code=409)
    fotos = []
    try:
        for ruta in (canje.get("fotos") or [])[:stock_usados.FOTOS_PUBLICAS]:
            fotos.append(client.storage.from_(canjes.BUCKET).download(ruta))
    except Exception:
        logger.exception("No se pudieron leer las fotos del canje %s", canje_id)
        return JSONResponse({"error": "No pude leer las fotos del cliente"}, status_code=502)
    if not fotos:
        return JSONResponse({"error": "Este canje no tiene fotos para publicar"}, status_code=409)
    try:
        publicado = stock_usados.publicar(
            PRODUCTOS_PATH, canje, fotos, entrada.usd, entrada.color.strip(), entrada.bateria,
            _cargar_cotizacion_catalogo())
    except stock_usados.UsadoError as exc:
        return JSONResponse({"error": str(exc)}, status_code=409)
    return {"ok": True, "nombre": publicado["nombre"], "color": publicado["color"], "usd": publicado["usd"]}


@app.post("/admin/canjes/{canje_id}/quitar-de-tienda")
def admin_canje_quitar_de_tienda(canje_id: str, request: Request):
    _canje_admin_o_401(request)
    try:
        stock_usados.quitar(PRODUCTOS_PATH, canje_id)
    except stock_usados.UsadoError as exc:
        return JSONResponse({"error": str(exc)}, status_code=409)
    return {"ok": True}


@app.get("/catalog-images/index.json")
def indice_imagenes_catalogo():
    """El índice estático más las fotos de los usados publicados desde Plan Canje."""
    indice = json.loads((BASE / "static" / "catalog-images" / "index.json").read_text(encoding="utf-8"))
    for nombre, variantes in stock_usados.entradas_de_imagenes(PRODUCTOS_PATH).items():
        # Primero las publicadas: el front toma la primera variante que coincide por color.
        indice[nombre] = [*variantes, *indice.get(nombre, [])]
    # Merchandising: sus fotos viven aparte (static/merch-images), no las pisa ningún export del catálogo.
    try:
        indice.update(json.loads((BASE / "static" / "merch-images" / "index.json").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        logger.warning("No se pudo leer el índice de imágenes de merchandising")
    return JSONResponse(indice, headers={"Cache-Control": "no-cache"})


@app.get("/catalog-images/usados/{canje_id}/{archivo}")
def foto_usado_publicado(canje_id: str, archivo: str):
    if not re.fullmatch(r"[0-9a-f-]{36}", canje_id) or not re.fullmatch(r"[1-9][0-9]?\.jpg", archivo):
        raise HTTPException(status_code=404)
    ruta = stock_usados.ruta_foto(PRODUCTOS_PATH, canje_id, archivo)
    if ruta is None:
        raise HTTPException(status_code=404)
    return FileResponse(str(ruta), media_type="image/jpeg", headers={"Cache-Control": "public, max-age=3600"})


@app.get("/blackhole")
@app.get("/blackhole/")
def pagina_blackhole():
    return FileResponse(str(BASE / "static" / "blackhole.html"))


@app.get("/bitu")
@app.get("/bitu/")
@app.get("/bitu.html")
def pagina_bitu(request: Request):
    grant = request.session.get("bitu_access", {})
    access = request.query_params.get("access", "")
    allowed = (_sesion_activa(request) and bool(access) and access.isascii() and isinstance(grant, dict)
               and grant.get("expires", 0) > time.time()
               and secrets.compare_digest(access, grant.get("value", "")))
    if not allowed:
        return FileResponse(str(BASE / "static" / "vaiven-denied.html"), status_code=403,
                            headers={"Cache-Control": "no-store"})
    request.session.pop("bitu_access", None)
    return FileResponse(str(BASE / "static" / "bitu.html"), headers={"Cache-Control": "no-store"})


@app.post("/fendi/acceso")
def habilitar_album_fendi(request: Request):
    if not _sesion_activa(request):
        return JSONResponse({"error": "Sesión requerida"}, status_code=401,
                            headers={"Cache-Control": "no-store"})
    access = secrets.token_urlsafe(24)
    request.session["fendi_access"] = {"value": access, "expires": time.time() + 120}
    return JSONResponse({"access": access}, headers={"Cache-Control": "no-store"})


@app.get("/fendi")
@app.get("/fendi/")
@app.get("/fendi.html")
def pagina_fendi(request: Request):
    grant = request.session.get("fendi_access", {})
    access = request.query_params.get("access", "")
    allowed = (_sesion_activa(request) and bool(access) and access.isascii() and isinstance(grant, dict)
               and grant.get("expires", 0) > time.time()
               and secrets.compare_digest(access, grant.get("value", "")))
    if not allowed:
        return FileResponse(str(BASE / "static" / "vaiven-denied.html"), status_code=403,
                            headers={"Cache-Control": "no-store"})
    request.session.pop("fendi_access", None)
    return FileResponse(str(BASE / "static" / "fendi.html"), headers={"Cache-Control": "no-store"})


@app.post("/mcp")
async def mcp(request: Request):
    """MCP público de solo lectura (web/mcp_publico.py). El POST es el transporte
    del protocolo: nada de lo que llega acá modifica datos."""
    try:
        mensaje = json.loads(await request.body())
    except (ValueError, UnicodeError):
        return JSONResponse({"jsonrpc": "2.0", "id": None,
                             "error": {"code": -32700, "message": "Parse error"}}, status_code=400)
    respuesta = mcp_publico.responder(mensaje, _cargar_productos, _cargar_cotizacion_catalogo)
    if respuesta is None:
        return Response(status_code=202)
    return JSONResponse(respuesta)


@app.api_route("/mcp", methods=["GET", "DELETE"])
def mcp_sin_sesion():
    return Response(status_code=405, headers={"Allow": "POST"})


@app.get("/llms.txt")
def llms_txt():
    return PlainTextResponse(aeo.llms_txt(_cargar_productos(), _cargar_cotizacion_catalogo()))


@app.get("/catalogo")
def pagina_catalogo(request: Request):
    if _sesion_activa(request) and _debe_cambiar_password(request):
        return RedirectResponse("/login.html")
    categoria = request.query_params.get("categoria")
    ruta = "/catalogo"
    titulo = "Todo el catálogo"
    descripcion = "Explorá las categorías de The Tech Room Arg en Córdoba."
    datos_productos = ""
    if categoria in catalogo.SECCIONES:
        ruta += "?categoria=" + quote(categoria)
        titulo = categoria
        descripcion = f"Consultá modelos y precios de {categoria} en Córdoba, en pesos y dólares."
        # Solo datos públicos: precios minoristas y únicamente sin sesión iniciada.
        if categoria == merchandising.CATEGORIA:
            items = "".join(f"<li>{html.escape(n)}</li>" for n in sorted(merchandising.nombres()))
        else:
            productos = catalogo.secciones_catalogo(_cargar_productos())[categoria]
            unicos = list({p["nombre"]: p for p in productos}.values())
            anonimo = not _sesion_activa(request)
            items = "".join(
                f"<li>{html.escape(p['nombre'])}"
                + (f": {aeo.precios(p)}" if anonimo and aeo.con_precio([p]) else "")
                + "</li>"
                for p in unicos
            )
            if anonimo and aeo.con_precio(unicos):
                datos_productos = ('\n  <script type="application/ld+json">'
                                   f"{_json_para_script(aeo.item_list(categoria, unicos))}</script>")
    else:
        items = "".join(
            f'<li><a href="/catalogo?categoria={quote(c)}">{html.escape(c)}</a></li>'
            for c in catalogo.SECCIONES
        )

    # catalogo.js reemplaza la lista inicial al cargar las tarjetas interactivas.
    pagina = (BASE / "static" / "catalogo.html").read_text(encoding="utf-8")
    pagina = pagina.replace(
        "<title>THE TECH ROOM ARG — Catálogo</title>",
        f'<title>{html.escape(titulo)} en Córdoba · The Tech Room Arg</title>\n'
        f'  <link rel="canonical" href="https://www.thetechroomarg.com{ruta}">\n'
        f'  <meta name="description" content="{html.escape(descripcion)}">'
        f"{datos_productos}",
    )
    pagina = pagina.replace("Todo el catálogo<span>", html.escape(titulo) + "<span>")
    contenido = f"<ul>{items}</ul>" if items else ""
    return HTMLResponse(pagina.replace('<main id="secciones"></main>',
                                       f'<main id="secciones">{contenido}</main>'))


@app.get("/listado-whatsapp")
def pagina_listado_whatsapp(request: Request):
    """Sección exclusiva para mayoristas: los demás vuelven al inicio."""
    if not _sesion_activa(request):
        return RedirectResponse("/login.html")
    if _debe_cambiar_password(request):
        return RedirectResponse("/login.html")
    if _tipo_cliente_sesion(request) != "mayorista":
        return RedirectResponse("/")
    return FileResponse(str(BASE / "static" / "listado-whatsapp.html"),
                        headers={"Cache-Control": "no-store"})


@app.get("/api/listado-whatsapp")
def api_listado_whatsapp(request: Request):
    if not _sesion_activa(request):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    productos, tipo_cliente = _catalogo_autorizado(request)
    if tipo_cliente != "mayorista":
        raise HTTPException(status_code=403, detail="Solo para cuentas mayoristas")
    return JSONResponse(
        {
            "cotizacion": _cargar_cotizacion_catalogo(),
            "secciones": listado_whatsapp.secciones_listado(productos),
            "ganancias": _ganancias_listado_guardadas(request.session["cliente_id"]),
        },
        headers={"Cache-Control": "no-store"},
    )


def _ganancias_listado_guardadas(cliente_id):
    """Ganancias por rango que el mayorista dejó guardadas; vacío si no hay o no se pueden leer."""
    try:
        filas = (get_client().table("clientes").select("listado_ganancias")
                 .eq("id", cliente_id).execute().data)
    except Exception:
        logger.exception("No se pudieron leer las ganancias del listado")
        return {}
    return listado_whatsapp.limpiar_ganancias(filas[0].get("listado_ganancias")) if filas else {}


class GananciasListadoIn(BaseModel):
    ganancias: dict


@app.put("/api/listado-whatsapp/ganancias")
def api_guardar_ganancias_listado(entrada: GananciasListadoIn, request: Request):
    if not _sesion_activa(request):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    if _tipo_cliente_sesion(request) != "mayorista":
        raise HTTPException(status_code=403, detail="Solo para cuentas mayoristas")
    ganancias = listado_whatsapp.limpiar_ganancias(entrada.ganancias)
    try:
        get_client().table("clientes").update(
            {"listado_ganancias": ganancias}
        ).eq("id", request.session["cliente_id"]).execute()
    except Exception:
        logger.exception("No se pudieron guardar las ganancias del listado")
        return JSONResponse({"error": "No pude guardar, probá de nuevo en un momento"}, status_code=503)
    return {"ok": True, "ganancias": ganancias}



@app.get("/api/catalogo")
def api_catalogo(request: Request):
    productos, modo_precio = _catalogo_autorizado(request)
    # Si el catálogo de proveedores está vacío (actualización en curso) se avisa igual, pero el
    # merchandising propio sigue visible: no depende de esas actualizaciones.
    if not any(not p.get("merch") for p in productos):
        return {"secciones": catalogo.secciones_catalogo(productos),
                "mensaje": "Estoy actualizando los precios",
                "modo_precio": modo_precio}
    secciones = catalogo.secciones_catalogo(productos)
    if modo_precio == "minorista":
        secciones = promo_cargador.con_ofertas(secciones, _cargar_cotizacion_catalogo())
    return {"secciones": secciones, "modo_precio": modo_precio}


_MAILING_PUBLICO_ESTILO = '<meta name="viewport" content="width=device-width, initial-scale=1">\n<style>\n  @font-face { font-family:"Barlow Condensed"; src:url("/fonts/barlow-condensed-latin-700-normal.woff2") format("woff2"); font-weight:700; font-display:swap; }\n  body { font-family: system-ui, sans-serif; background:#1a1a1a; color:#ecebe4;\n         margin:0; min-height:100vh; display:flex; align-items:center; justify-content:center; padding:20px; box-sizing:border-box; }\n  .tarjeta { background:#0d0d0c; border-radius:4px; padding:28px 24px; width:100%; max-width:420px;\n             box-shadow:0 0 0 8px #2a2926, 0 22px 48px rgba(0,0,0,0.7); box-sizing:border-box; }\n  .tarjeta h1 { margin:0 0 10px; font:700 30px/1 "Barlow Condensed", "Arial Narrow", sans-serif; text-transform:uppercase; }\n  .tarjeta .colores { color:#9d9b92; font-size:15px; line-height:1.5; margin:0 0 18px; }\n  .precios p { margin:4px 0; font-size:15px; }\n  .precios strong { font-size:20px; color:#ffb21a; }\n  .btn-wa { display:block; text-align:center; margin-top:20px; background:#d52f27; color:#fff;\n            font:700 19px/1 "Barlow Condensed", "Arial Narrow", sans-serif; letter-spacing:.05em; text-transform:uppercase;\n            text-decoration:none; padding:16px; border-radius:3px; }\n  .link-catalogo { display:block; text-align:center; margin-top:14px; color:#ffb21a; font-size:14px; text-decoration:none; }\n</style>\n'


def _mailing_baja_cliente_no_encontrado():
    return HTMLResponse(
        f"<!doctype html><html lang='es'><head><meta charset='utf-8'>"
        f"<title>No encontramos esa cuenta</title>{_MAILING_PUBLICO_ESTILO}</head>"
        f"<body><div class='tarjeta'><h1>No encontramos esa cuenta</h1>"
        f"<p class='colores'>El link puede estar vencido. Escribime por WhatsApp si seguís recibiendo mails.</p>"
        f"<a class='btn-wa' href='{WHATSAPP}'>Escribir por WhatsApp</a></div></body></html>",
        status_code=404,
    )


@app.get("/mailing/baja/{cliente_id}", response_class=HTMLResponse)
def mailing_baja(cliente_id: str):
    client = get_client()
    filas = client.table("clientes").select("*").eq("id", cliente_id).execute().data
    if not filas:
        return _mailing_baja_cliente_no_encontrado()
    return HTMLResponse(
        f"<!doctype html><html lang='es'><head><meta charset='utf-8'>"
        f"<title>Confirmar baja — The Tech Room Arg</title>{_MAILING_PUBLICO_ESTILO}</head>"
        f"<body><div class='tarjeta'><h1>¿Querés dejar de recibir novedades por mail?</h1>"
        f"<p class='colores'>Si confirmás, no vas a recibir más mails de novedades.</p>"
        # Confirmar es un POST: los antivirus de los mails abren los links
        # (GET) solos, y no pueden dar de baja a nadie sin que lo pida.
        f"<form method='post' action='/mailing/baja/{html.escape(cliente_id, quote=True)}/confirmar'>"
        f"<button class='btn-wa' type='submit' style='border:0;width:100%;cursor:pointer;font:inherit'>"
        f"Sí, dejar de recibir novedades</button></form>"
        f"<a class='link-catalogo' href='{WHATSAPP}'>Cancelar</a></div></body></html>"
    )


@app.get("/mailing/baja/{cliente_id}/confirmar")
def mailing_baja_confirmar_link_viejo(cliente_id: str):
    # Links de confirmación que hayan quedado en mails viejos: muestran la
    # pantalla de confirmar en vez de dar de baja directo.
    return RedirectResponse(f"/mailing/baja/{quote(cliente_id, safe='')}", status_code=303)


@app.post("/mailing/baja/{cliente_id}/confirmar", response_class=HTMLResponse)
def mailing_baja_confirmar(cliente_id: str):
    client = get_client()
    filas = client.table("clientes").select("*").eq("id", cliente_id).execute().data
    if not filas:
        return _mailing_baja_cliente_no_encontrado()
    client.table("clientes").update({"no_mailing": True}).eq("id", cliente_id).execute()
    return HTMLResponse(
        f"<!doctype html><html lang='es'><head><meta charset='utf-8'>"
        f"<title>Listo — The Tech Room Arg</title>{_MAILING_PUBLICO_ESTILO}</head>"
        f"<body><div class='tarjeta'><h1>Listo</h1>"
        f"<p class='colores'>No vas a recibir más mails de novedades. Si te arrepentís, escribime por WhatsApp.</p>"
        f"<a class='btn-wa' href='{WHATSAPP}'>Escribir por WhatsApp</a></div></body></html>"
    )


@app.get("/api/link-producto")
def api_link_producto(ref: str = ""):
    """Resuelve el ?producto= de un link compartido (slug nuevo o nombre de un
    link viejo) al nombre del producto en el catálogo de hoy. None = ya no está
    en stock: la landing muestra el cartel de sin stock."""
    return {"nombre": slugs.resolver_producto(ref, _cargar_productos())}


@app.get("/api/productos")
def api_productos():
    """Catálogo público de solo lectura — mismos datos que ya se muestran en
    el catálogo, expuestos como feed para consumidores externos (ej. la rutina
    de mailing corriendo en un checkout que no tiene productos.json local)."""
    return _cargar_productos()


def _proveedores_upsell_hoy(client):
    """Consulta privada: nunca devuelve filas ni proveedores al navegador."""
    try:
        filas = []
        for inicio in range(0, 10000, 500):
            lote = client.table("pedidos").select("fecha,detalle,borrado_en,recibo_enviado_en").is_("borrado_en", "null").is_("recibo_enviado_en", "null").range(inicio, inicio + 499).execute().data or []
            filas.extend(lote)
            if len(lote) < 500:
                return upsell_logistica.proveedores_del_dia(filas, entregas.ahora_argentina())
        return set()
    except Exception:
        logger.exception("No se pudo determinar la ruta de sugeridos")
        return set()


@app.get("/api/sugeridos")
def api_sugeridos(producto: str, request: Request):
    catalogo_autorizado, modo = _catalogo_autorizado(request)
    if modo != "minorista" or not producto or len(producto) > 300:
        return {"productos": []}
    base = next((p for p in catalogo_autorizado if p.get("nombre") == producto), None)
    if not base or catalogo.seccion_de(base) not in ("Celulares", "Tablets", "Notebooks y Macbooks"):
        return {"productos": []}
    try:
        ruta = _proveedores_upsell_hoy(get_client())
    except Exception:
        ruta = set()
    productos = upsell_logistica.sugerencias(base, catalogo_autorizado, _cargar_proveedores(), _cargar_costos(), ruta, modo)
    clave_cargador = promo_cargador.promo_para_producto(base)
    oferta_cargador = promo_cargador.item_promo(clave_cargador, _cargar_cotizacion_catalogo()) if clave_cargador else None
    return JSONResponse({"productos": productos, "oferta_cargador": oferta_cargador}, headers={"Cache-Control": "no-store"})


@app.get("/api/recomendados")
def api_recomendados(request: Request, limit: int = 16):
    productos_autorizados, _modo_precio = _catalogo_autorizado(request)
    productos_autorizados = [p for p in productos_autorizados if not p.get("merch")]  # el merch no va en recomendados
    if not productos_autorizados:
        return {"productos": []}

    filas_interacciones = []
    cliente_id = request.session.get("cliente_id")
    anon_id = _anon_id_request(request)
    if cliente_id or anon_id:
        try:
            query = get_client().table("interacciones_cliente").select("*")
            if cliente_id:
                filas_interacciones = query.eq("cliente_id", cliente_id).execute().data
            else:
                filas_interacciones = query.eq("anon_id", anon_id).execute().data
        except Exception:
            logger.exception("No se pudieron cargar interacciones para recomendaciones")

    limite = max(1, min(limit, 24))
    ranking = interacciones.recomendar_nombres(
        productos_autorizados, filas_interacciones, limite=limite
    )
    por_nombre = {
        producto["nombre"]: producto
        for producto in productos_autorizados
        if producto.get("nombre")
    }
    return {
        "productos": [
            {
                **por_nombre[candidato["nombre"]],
                "motivo_recomendacion": candidato["motivo_recomendacion"],
            }
            for candidato in ranking
            if candidato["nombre"] in por_nombre
        ]
    }


# Fallback para instalaciones antiguas o una actualización incompleta. La fuente
# normal es la cotización publicada atómicamente con el catálogo.
COTIZACION_DOLAR = 1730


def _cargar_cotizacion_catalogo():
    manual = cotizacion_admin.leer(PRODUCTOS_PATH)
    if manual is not None:
        return manual["valor"]
    try:
        manifiesto = json.loads(CATALOGO_MANIFEST_PATH.read_text(encoding="utf-8"))
        cotizacion = manifiesto.get("cotizacion")
        if (
            isinstance(cotizacion, bool)
            or not isinstance(cotizacion, (int, float))
            or not math.isfinite(cotizacion)
            or cotizacion <= 0
        ):
            return COTIZACION_DOLAR
        return cotizacion
    except (OSError, json.JSONDecodeError, UnicodeError, TypeError, ValueError):
        logger.warning("No se pudo cargar la cotización del catálogo")
        return COTIZACION_DOLAR


@app.get("/api/cotizacion")
def api_cotizacion():
    return {"valor": _cargar_cotizacion_catalogo()}


@app.get("/admin/cotizacion", response_class=HTMLResponse)
def admin_cotizacion(request: Request):
    if not _clientes_admin_activo(request):
        return RedirectResponse("/admin/clientes", status_code=303)
    return RedirectResponse("/admin/clientes#cotizacion", status_code=303)


@app.post("/admin/cotizacion")
async def admin_cotizacion_guardar(request: Request):
    if not _clientes_admin_activo(request):
        return JSONResponse({"error": "Ingresá al panel de administración para cambiar la cotización."}, status_code=401)
    try:
        datos = await request.json()
        valor = cotizacion_admin.validar(datos.get("valor") if isinstance(datos, dict) else None)
    except (ValueError, TypeError):
        return JSONResponse({"error": "Ingresá un número mayor que cero, de hasta 9 dígitos, sin puntos ni comas."}, status_code=400)
    try:
        guardado = cotizacion_admin.guardar(PRODUCTOS_PATH, valor)
    except OSError:
        logger.exception("No se pudo guardar la cotización administrativa")
        return JSONResponse({"error": "No se pudo guardar la cotización. Intentá nuevamente."}, status_code=503)
    return {"ok": True, **guardado}


NOTICIAS_RSS_URL = (
    "https://news.google.com/rss/search?q=politica%20OR%20economia%20OR%20finanzas"
    "&hl=es-419&gl=AR&ceid=AR:es-419"
)
NOTICIAS_TTL_SEG = 600  # 10 minutos: evita golpear Google News en cada visita
_noticias_cache = {"titulares": [], "actualizado": 0.0}


def _link_noticia_seguro(link):
    """El link viene de un feed externo y el navegador lo usa como href: solo http(s)."""
    link = (link or "").strip()
    return link if urlparse(link).scheme in {"http", "https"} else ""


def _separar_titulo_y_fuente(titulo_crudo, link):
    link = _link_noticia_seguro(link)
    # Google News agrega " - Nombre del medio" al final de cada título.
    m = re.match(r"^(.*)\s+-\s+([^-]+)$", titulo_crudo.strip())
    if not m:
        return {"titulo": titulo_crudo.strip(), "fuente": "", "link": link}
    return {"titulo": m.group(1).strip(), "fuente": m.group(2).strip(), "link": link}


@app.get("/api/noticias")
def api_noticias():
    ahora = time.time()
    if ahora - _noticias_cache["actualizado"] < NOTICIAS_TTL_SEG and _noticias_cache["titulares"]:
        return {"titulares": _noticias_cache["titulares"]}
    try:
        r = httpx.get(NOTICIAS_RSS_URL, timeout=6, headers={"User-Agent": "Mozilla/5.0"})
        r.raise_for_status()
        if "<!DOCTYPE" in r.text.upper() or "<!ENTITY" in r.text.upper():
            raise ValueError("El feed de noticias trae DTD/entidades: se descarta")
        raiz = ET.fromstring(r.text)
        titulares = [
            _separar_titulo_y_fuente(item.findtext("title", ""), item.findtext("link", ""))
            for item in raiz.findall(".//item")
        ]
        titulares = [t for t in titulares if t["titulo"]][:12]
        if titulares:
            _noticias_cache["titulares"] = titulares
            _noticias_cache["actualizado"] = ahora
    except Exception:
        logger.exception("No se pudieron obtener las noticias")
    return {"titulares": _noticias_cache["titulares"]}


@app.post("/admin/mailing/campanias", status_code=201)
def admin_crear_campania_mailing(
    entrada: MailingCampaniaIn,
    request: Request,
    x_admin_token: str = Header(default=""),
):
    if not ADMIN_TOKEN or not secrets.compare_digest(x_admin_token, ADMIN_TOKEN):
        raise HTTPException(status_code=401, detail="Token inválido")
    if MAILING_ASSETS_PATH is None:
        raise HTTPException(status_code=503, detail="MAILING_ASSETS_PATH no configurado")
    catalogo_actual = _cargar_productos()
    if not catalogo_actual:
        raise HTTPException(status_code=503, detail="El catálogo no está disponible")
    if len(set(entrada.productos)) != len(entrada.productos):
        raise HTTPException(status_code=422, detail="No repitas productos en la campaña")
    try:
        productos = mailing_servicio.seleccionar_productos(catalogo_actual, entrada.productos)
        mailing_servicio.verificar_asset(
            MAILING_ASSETS_PATH, entrada.campaign_id, entrada.hero.model_dump(),
            _public_app_base_url(request),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    base_url = _public_app_base_url(request)
    html_preview = mailing_template.armar_html(
        productos,
        nota=entrada.nota,
        cliente_id="__CLIENTE_ID__",
        base_url=base_url,
        hero=entrada.hero.model_dump(),
        preheader=entrada.preheader,
    )
    client = get_client()
    try:
        manifiesto = {
            "campaign_id": str(uuid.UUID(entrada.campaign_id)),
            "parent_id": entrada.parent_id,
            "brief": entrada.brief,
            "asunto": entrada.asunto,
            "preheader": entrada.preheader,
            "nota": entrada.nota,
            "productos": productos,
            "catalog_sha256": mailing_servicio.huella_comercial(productos),
            "hero": entrada.hero.model_dump(),
            "asset_url": entrada.hero.url,
            "asset_sha256": entrada.hero.sha256,
            "html": html_preview,
            "destinatarios_preview": len(destinatarios.clientes_elegibles(client)),
            "armado_en": datetime.now(timezone.utc).isoformat(),
        }
        if entrada.parent_id:
            padre = campanias.obtener_version(client, entrada.parent_id)
            if not padre:
                raise ValueError("La versión original no existe")
            if padre["campaign_id"] != manifiesto["campaign_id"]:
                raise ValueError("La regeneración debe conservar la campaña original")
        version = campanias.crear_version(client, manifiesto)
    except campanias.InvalidTransition as exc:
        raise HTTPException(status_code=409, detail="La versión de campaña cambió") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception:
        logger.exception("No se pudo crear la versión de mailing")
        raise HTTPException(status_code=503, detail="No se pudo guardar la campaña")
    return version


@app.get("/admin/mailing/campanias/{version_id}")
def admin_obtener_campania_mailing(
    version_id: str,
    request: Request,
    x_admin_token: str = Header(default=""),
):
    if not ADMIN_TOKEN or not secrets.compare_digest(x_admin_token, ADMIN_TOKEN):
        raise HTTPException(status_code=401, detail="Token inválido")
    client = get_client()
    version = campanias.obtener_version(client, version_id)
    if not version:
        raise HTTPException(status_code=404, detail="Campaña no encontrada")
    productos_actuales = _cargar_productos()
    actuales_por_nombre = {p.get("nombre"): p for p in productos_actuales}
    productos_version = version["manifest"].get("productos") or []
    productos_live = [
        actuales_por_nombre.get(p.get("nombre")) for p in productos_version
    ]
    catalogo_vigente = bool(productos_live) and all(productos_live) and secrets.compare_digest(
        mailing_servicio.huella_comercial(productos_live),
        str(version["manifest"].get("catalog_sha256", "")),
    )
    asset_disponible = False
    if MAILING_ASSETS_PATH is not None:
        try:
            mailing_servicio.verificar_asset(
                MAILING_ASSETS_PATH,
                version["campaign_id"],
                version["manifest"].get("hero") or {},
                _public_app_base_url(request),
            )
            asset_disponible = True
        except ValueError:
            asset_disponible = False
    elegibles = destinatarios.clientes_elegibles(client)
    return {
        **version,
        "destinatarios_actuales": len(elegibles),
        "catalogo_vigente": catalogo_vigente,
        "asset_disponible": asset_disponible,
        "envio_disponible": bool(
            version["estado"] == "aprobado" and catalogo_vigente and asset_disponible
        ),
    }


@app.post("/admin/mailing/campanias/{version_id}/aprobar")
def admin_aprobar_campania_mailing(
    version_id: str,
    request: Request,
    x_admin_token: str = Header(default=""),
):
    if not ADMIN_TOKEN or not secrets.compare_digest(x_admin_token, ADMIN_TOKEN):
        raise HTTPException(status_code=401, detail="Token inválido")
    if MAILING_ASSETS_PATH is None:
        raise HTTPException(status_code=503, detail="MAILING_ASSETS_PATH no configurado")
    client = get_client()
    version = campanias.obtener_version(client, version_id)
    if not version:
        raise HTTPException(status_code=404, detail="Campaña no encontrada")
    hero = version["manifest"].get("hero") or {}
    try:
        mailing_servicio.verificar_asset(
            MAILING_ASSETS_PATH, version["campaign_id"], hero,
            _public_app_base_url(request),
        )
        return campanias.transicionar(client, version_id, "previsualizado", "aprobado")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except campanias.InvalidTransition as exc:
        raise HTTPException(status_code=409, detail="La campaña no está disponible para aprobación") from exc


@app.post("/admin/mailing/campanias/{version_id}/enviar")
def admin_enviar_campania_mailing(
    version_id: str,
    entrada: MailingConfirmacionIn,
    request: Request,
    x_admin_token: str = Header(default=""),
):
    if not ADMIN_TOKEN or not secrets.compare_digest(x_admin_token, ADMIN_TOKEN):
        raise HTTPException(status_code=401, detail="Token inválido")
    try:
        uuid_version = str(uuid.UUID(version_id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Campaña no encontrada") from exc
    if not secrets.compare_digest(
        entrada.confirmacion.encode("utf-8"), f"ENVIAR {uuid_version}".encode("utf-8")
    ):
        raise HTTPException(status_code=422, detail="La confirmación no coincide con la versión")
    if MAILING_ASSETS_PATH is None:
        raise HTTPException(status_code=503, detail="MAILING_ASSETS_PATH no configurado")
    try:
        resultado = mailing_envio.enviar_version(
            get_client(),
            uuid_version,
            _cargar_productos(),
            enviar_email,
            assets_root=MAILING_ASSETS_PATH,
        )
    except mailing_envio.CampaniaDesactualizada as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except mailing_envio.AssetAusente as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except campanias.InvalidTransition as exc:
        raise HTTPException(status_code=409, detail="La campaña no está aprobada para envío") from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception:
        logger.exception("No se pudo completar envío de campaña %s", uuid_version)
        raise HTTPException(status_code=503, detail="No se pudo completar el envío")
    return {"ok": True, **resultado.__dict__}


@app.post("/admin/productos")
async def admin_subir_productos(request: Request, x_admin_token: str = Header(default="")):
    if not ADMIN_TOKEN:
        raise HTTPException(status_code=503, detail="ADMIN_TOKEN no configurado en el servidor")
    if not secrets.compare_digest(x_admin_token, ADMIN_TOKEN):
        raise HTTPException(status_code=401, detail="Token inválido")
    try:
        productos = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Body inválido: se espera JSON")
    if not isinstance(productos, list):
        raise HTTPException(status_code=400, detail="Se espera una lista de productos")
    PRODUCTOS_PATH.parent.mkdir(parents=True, exist_ok=True)
    PRODUCTOS_PATH.write_text(json.dumps(productos, ensure_ascii=False, indent=2), encoding="utf-8")
    app.state.stock_alerts.notify()
    return {"ok": True, "productos": len(productos)}


@app.post("/admin/mailing/assets/{campaign_id}")
async def admin_subir_asset_mailing(
    campaign_id: str,
    request: Request,
    archivo: UploadFile = File(...),
    x_admin_token: str = Header(default=""),
):
    if not ADMIN_TOKEN or not secrets.compare_digest(x_admin_token, ADMIN_TOKEN):
        raise HTTPException(status_code=401, detail="Token inválido")
    if MAILING_ASSETS_PATH is None:
        raise HTTPException(status_code=503, detail="MAILING_ASSETS_PATH no configurado")
    try:
        contenido = await archivo.read(mailing_assets.MAX_BYTES + 1)
        asset = mailing_assets.guardar_asset(
            MAILING_ASSETS_PATH, campaign_id, contenido, archivo.content_type or ""
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        await archivo.close()
    base = _public_app_base_url(request)
    url = f"{base}/mailing/assets/{campaign_id}/{asset.filename}"
    return {
        "ok": True,
        "url": url,
        "filename": asset.filename,
        "sha256": asset.sha256,
        "content_type": asset.content_type,
        "width": asset.width,
        "height": asset.height,
    }


@app.get("/mailing/assets/{campaign_id}/{filename}")
def mailing_asset_publico(campaign_id: str, filename: str):
    if MAILING_ASSETS_PATH is None:
        raise HTTPException(status_code=404, detail="Asset no encontrado")
    try:
        uuid_campania = uuid.UUID(campaign_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Asset no encontrado") from exc
    match = re.fullmatch(r"([0-9a-f]{64})\.(jpg|png|webp)", filename)
    if not match:
        raise HTTPException(status_code=404, detail="Asset no encontrado")
    digest, extension = match.groups()
    media_type = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}[extension]
    path = MAILING_ASSETS_PATH / str(uuid_campania) / filename
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Asset no encontrado")
    contenido = path.read_bytes()
    if not secrets.compare_digest(hashlib.sha256(contenido).hexdigest(), digest):
        raise HTTPException(status_code=404, detail="Asset no encontrado")
    return Response(
        content=contenido,
        media_type=media_type,
        headers={
            "Cache-Control": "public, max-age=31536000, immutable",
            "X-Content-Type-Options": "nosniff",
        },
    )


@app.api_route("/", methods=["GET", "HEAD"])
def pagina_inicio(request: Request):
    if _sesion_activa(request) and _debe_cambiar_password(request):
        return FileResponse(str(BASE / "static" / "login.html"))
    return FileResponse(str(BASE / "static" / "index.html"))


# html=False a propósito: con html=True, StaticFiles resuelve cualquier
# path que apunte a un directorio (incluida la raíz) sirviendo su
# index.html automáticamente, sin pasar por gate_paginas_html ni por la
# ruta explícita GET "/" — es la causa raíz del bypass que encontramos.
# GET "/" ya tiene su propia ruta explícita arriba; los .html reales
# (index.html, catalogo.html, login.html) se siguen sirviendo igual porque
# StaticFiles los sirve por nombre de archivo exacto, con o sin html=True.
class MovimientoCadeteIn(BaseModel):
    descripcion: str = Field(min_length=1, max_length=300)
    monto_ars: int = Field(ge=0, le=10_000_000)


class MontoMovimientoCadeteIn(BaseModel):
    monto_ars: int = Field(ge=0, le=10_000_000)


_SALDO_CADETE_ESTILO = """
<style>
  .saldo-total { padding:16px; margin:0 0 16px; background:var(--op-surface); border:1px solid var(--op-border-strong); border-radius:var(--op-r-md); }
  .saldo-total p { margin:0; color:var(--op-text-dim); font-size:var(--op-fs-small); }
  .saldo-total strong { display:block; font-size:28px; margin:4px 0; color:var(--op-text); }
  .movimiento { display:flex; justify-content:space-between; align-items:flex-start; gap:12px; padding:12px 14px; margin-bottom:8px; background:var(--op-surface); border:1px solid var(--op-border); border-radius:var(--op-r-sm); font-size:var(--op-fs-body); }
  .movimiento.pagado { opacity:.55; }
  .movimiento small { display:block; color:var(--op-text-dim); font-size:var(--op-fs-micro); margin-top:2px; }
  .movimiento-monto { font-weight:700; white-space:nowrap; text-align:right; }
  .movimiento-acciones { display:flex; gap:6px; margin-top:6px; justify-content:flex-end; }
  .movimiento-acciones button, .saldo-admin button, .saldo-admin input { min-height:40px; border-radius:var(--op-r-sm); border:1px solid var(--op-border-strong); background:var(--op-surface-2); color:var(--op-text); font:inherit; padding:0 10px; }
  .saldo-admin { display:grid; gap:8px; margin:0 0 16px; }
  .saldo-admin form { display:grid; grid-template-columns:minmax(0,1fr) 84px auto; gap:8px; }
  .saldo-admin input { width:100%; min-width:0; box-sizing:border-box; }
  .saldo-admin #pagar { background:var(--op-accent); border:0; color:#fff; font-weight:700; cursor:pointer; min-height:44px; }
  .saldo-admin #pagar:disabled { opacity:.5; cursor:not-allowed; }
  #form-pago { display:grid; grid-template-columns:1fr; gap:8px; }
  .comprobante-label { display:grid; gap:4px; color:var(--op-text-dim); font-size:var(--op-fs-small); }
  .comprobante-label input[hidden], input[data-pago][hidden] { display:none !important; }
  .comprobante-label #pago-elegir-comprobante { min-height:44px; cursor:pointer; font-weight:700; }
  .comprobante-label #pago-nombre-comprobante { overflow-wrap:anywhere; }
  .comprobante-label #pago-elegir-comprobante:hover { background:var(--op-surface-3); }
  .movimiento.pago { border-color:var(--op-success); }
  .movimiento.a-favor { border-style:dashed; border-color:var(--op-success); }
  .movimiento.a-favor small { color:var(--op-success); }
  .saldo-total.a-favor strong { color:var(--op-success); }
  .pago-ayuda { margin:0; color:var(--op-text-dim); font-size:var(--op-fs-small); }
  .ver-comprobante, .btn-subir-comprobante { display:inline-flex; align-items:center; justify-content:center; box-sizing:border-box; min-height:40px; margin-top:8px; padding:0 14px; border:0; border-radius:var(--op-r-sm); background:var(--op-accent); color:#fff; font:inherit; font-weight:700; text-decoration:none; cursor:pointer; transition:background-color var(--op-dur) var(--op-ease), transform var(--op-dur) var(--op-ease), box-shadow var(--op-dur) var(--op-ease); }
  .ver-comprobante:hover, .btn-subir-comprobante:hover { background:var(--op-accent-hover); transform:translateY(-1px); box-shadow:0 4px 10px rgba(213,47,39,.35); }
  .ver-comprobante:active, .btn-subir-comprobante:active { background:var(--op-accent-press); transform:translateY(0); }
  .sin-comprobante { display:block; margin-top:4px; color:var(--op-text-dim); font-size:var(--op-fs-micro); }
  a.volver { color:var(--op-text-dim); text-decoration:none; font-weight:700; }
</style>
"""


@app.get("/admin/cadete/saldo", response_class=HTMLResponse)
def admin_cadete_saldo(request: Request):
    es_admin = _clientes_admin_activo(request)
    if not (es_admin or _cadete_activo(request)):
        return RedirectResponse("/admin/cadete", status_code=303)
    client = get_client()
    activos_cadete = cadetes.activos(client)
    if es_admin:
        slug_vista = _cadete_destino(client, request.query_params.get("cadete") or None)
    else:
        slug_vista = _slug_cadete(request)
    movimientos = saldo_cadete.listar(client, slug_vista)
    resumen = saldo_cadete.resumen(movimientos)
    saldo = resumen["saldo_pendiente"]
    nombre_vista = cadetes.nombre_de(slug_vista)

    def _fila(m):
        fecha, dia, hora = _formatear_fecha_ar(m.get("creado_en"))
        estado = f"Pagado {_formatear_fecha_ar(m.get('pagado_en'))[0]}" if m.get("pagado_en") else "Pendiente"
        mid = html.escape(m.get("id") or "")
        acciones = ""
        if es_admin and not m.get("pagado_en"):
            acciones = (f'<div class="movimiento-acciones"><button type="button" class="btn-monto" data-id="{mid}" '
                        f'data-monto="{int(m.get("monto_ars") or 0)}">Editar monto</button>'
                        f'<button type="button" class="btn-borrar-mov" data-id="{mid}">Borrar</button></div>')
        cubierto = cubiertos.get(m.get("id"), 0)
        if cubierto:
            estado = ("Descontado del saldo a favor" if cubierto >= int(m.get("monto_ars") or 0)
                      else f"Pendiente · $ {_formatear_entero_ar(cubierto)} descontados del saldo a favor")
        return (f'<div class="movimiento{" pagado" if m.get("pagado_en") else ""}{" a-favor" if cubierto else ""}"><div>{html.escape(m.get("descripcion") or "")}'
                f'<small>{fecha} {hora} · {estado}</small></div><div class="movimiento-monto">$ {_formatear_entero_ar(m.get("monto_ars"))}{acciones}</div></div>')

    def _fila_pago(p):
        fecha, _, hora = _formatear_fecha_ar(p.get("creado_en"))
        pid = html.escape(p.get("id") or "")
        comprobante = (
            f'<a class="ver-comprobante" href="/admin/cadete/pagos/{pid}/comprobante" target="_blank">Ver comprobante</a>'
            if p.get("comprobante") else '<span class="sin-comprobante">Sin comprobante</span>'
        )
        # El monto de un pago ya hecho no se edita, y el comprobante se sube una sola vez.
        subir = (
            f'<button type="button" class="btn-subir-comprobante">Subir comprobante</button>'
            f'<input type="file" accept="image/*,application/pdf" data-pago="{pid}" hidden>'
            if es_admin and not p.get("comprobante") else ""
        )
        cantidad = int(p.get("movimientos") or 0)
        titulo = f"Pago de {cantidad} movimientos" if cantidad else "Pago a cuenta"
        return (f'<div class="movimiento pago"><div>{html.escape(titulo)}'
                f'<small>{fecha} {hora}</small>{comprobante}{subir}</div>'
                f'<div class="movimiento-monto">$ {_formatear_entero_ar(p.get("monto_ars"))}</div></div>')

    if es_admin:
        saldo_cadete.registrar_pagos_viejos(client, slug_vista)
    pagos = saldo_cadete.listar_pagos(client, slug_vista)
    # El saldo a favor no tiene fila propia: se ve en el total y en lo que va cubriendo.
    cubiertos, _ = saldo_cadete.cobertura(movimientos)
    # Un solo historial por fecha, más nuevo arriba: cada pago queda en el día en
    # que se hizo, con lo sumado después por encima y lo que pagó por debajo.
    historial = sorted(
        [(m.get("creado_en") or "", _fila(m)) for m in movimientos if not saldo_cadete.es_saldo_a_favor(m)]
        + [(p.get("creado_en") or "", _fila_pago(p)) for p in pagos],
        key=lambda item: item[0], reverse=True,
    )
    lista = "".join(fila for _, fila in historial) or '<p class="vacio">Todavía no hay movimientos.</p>'
    admin_html = ""
    if es_admin:
        admin_html = (
            '<div class="saldo-admin"><form id="form-mov"><input id="mov-desc" required maxlength="300" placeholder="Movimiento manual">'
            f'<input id="mov-monto" type="number" inputmode="numeric" min="0" required value="{saldo_cadete.MONTO_POR_MOVIMIENTO}"><button type="submit">Sumar</button></form>'
            # El monto no viene precargado: Vlad lo ingresa al tocar el botón, así
            # también puede pagar de más (o adelantar) cuando quiera.
            f'<form id="form-pago" data-saldo="{saldo}">'
            '<div class="comprobante-label"><span>Comprobante de transferencia (opcional)</span>'
            '<button id="pago-elegir-comprobante" type="button" aria-describedby="pago-nombre-comprobante">Elegir comprobante</button>'
            '<input id="pago-comprobante" type="file" accept="image/*,application/pdf" hidden>'
            '<span id="pago-nombre-comprobante" role="status">Ningún archivo seleccionado</span></div>'
            '<button id="pagar" type="submit">Registrar pago</button>'
            '<p class="pago-ayuda">Podés pagar menos de lo pendiente (lo que falta sigue como deuda) o más (lo de más queda a favor y se descuenta de lo próximo).</p>'
            '</form></div>'
        )
    volver = "/admin/clientes" if es_admin else "/admin/cadete"
    selector_html = ""
    if es_admin and len(activos_cadete) > 1:
        enlaces = []
        for c in activos_cadete:
            actual = ' aria-current="page"' if cadetes.slug_de(c) == slug_vista else ""
            enlaces.append(
                f'<a class="btn-clientes" href="/admin/cadete/saldo?cadete={quote(cadetes.slug_de(c), safe="")}"{actual}>'
                f'{html.escape(c.get("nombre") or "")}</a>'
            )
        selector_html = '<nav class="saldo-selector">' + "".join(enlaces) + '</nav>'
    if saldo < 0:
        titulo_total = "Saldo a favor tuyo (ya pagado)" if es_admin else "Ya cobrado por adelantado"
        detalle_total = f"Cada movimiento nuevo se descuenta de acá · {resumen['movimientos_total']} en total"
    else:
        titulo_total = "Saldo a pagar" if es_admin else "Total a cobrar"
        detalle_total = f'{resumen["movimientos_pendientes"]} movimientos sin pagar · {resumen["movimientos_total"]} en total'

    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<title>Saldo</title>{_CADETE_PWA_HEAD}{_CADETE_ESTILO}{_SALDO_CADETE_ESTILO}</head><body class="op-cadete">
<div class="panel">
  <div class="panel-header"><h1>Saldo{" de " + html.escape(nombre_vista) if es_admin else ""}</h1><a class="volver admin-volver ttra-volver ttra-volver-flecha" href="{volver}" aria-label="Volver" title="Volver"><svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M19 12H5M11 6l-6 6 6 6"/></svg></a></div>
  {selector_html}
  <div class="saldo-total{" a-favor" if saldo < 0 else ""}"><p>{titulo_total}</p><strong>$ {_formatear_entero_ar(abs(saldo))}</strong>
    <p>{detalle_total}</p></div>
  {admin_html}
  <section>{lista}</section>
</div>
<script>
const CADETE = {_json_para_script(slug_vista)};
const _conCadete = (url) => url + (url.includes("?") ? "&" : "?") + "cadete=" + encodeURIComponent(CADETE);
async function enviar(url, method, body) {{
  const r = await fetch(url, {{method, headers: {{"Content-Type": "application/json"}}, body: body ? JSON.stringify(body) : undefined}});
  if (!r.ok) {{ await TTRAdminAviso("No se pudo guardar"); return; }}
  location.reload();
}}
document.getElementById("form-mov")?.addEventListener("submit", (e) => {{
  e.preventDefault();
  enviar(_conCadete("/admin/cadete/movimientos"), "POST", {{descripcion: document.getElementById("mov-desc").value, monto_ars: Number(document.getElementById("mov-monto").value)}});
}});
const formPago = document.getElementById("form-pago");
const comprobantePago = document.getElementById("pago-comprobante");
document.getElementById("pago-elegir-comprobante")?.addEventListener("click", () => comprobantePago.click());
comprobantePago?.addEventListener("change", () => {{
  document.getElementById("pago-nombre-comprobante").textContent = comprobantePago.files[0]?.name || "Ningún archivo seleccionado";
}});
const pesos = (n) => "$ " + Math.round(n).toLocaleString("es-AR");
formPago?.addEventListener("submit", async (e) => {{
  e.preventDefault();
  const saldo = Number(formPago.dataset.saldo) || 0;
  const situacion = saldo > 0 ? `Le debés ${{pesos(saldo)}}.` : saldo < 0 ? `Tenés ${{pesos(-saldo)}} a favor.` : "No le debés nada.";
  const valor = await TTRAdminPedir(`¿Cuánto le transferiste? ${{situacion}} Ingresá pesos enteros, sin puntos ni comas.`, "", "Enviar", "numeric");
  if (valor === null) return;
  const monto = Math.round(Number(valor.replace(/[^0-9]/g, "")) || 0);
  if (monto <= 0) {{ await TTRAdminAviso("Ingresá un monto mayor a cero"); return; }}
  const aFavor = monto - saldo;
  let pregunta = `¿Registrar un pago de ${{pesos(monto)}}?`;
  if (aFavor < 0) pregunta += ` Es menos de los ${{pesos(saldo)}} pendientes: le seguís debiendo ${{pesos(-aFavor)}}`;
  else {{
    if (saldo > 0) pregunta += ` Cubre los ${{pesos(saldo)}} pendientes`;
    if (aFavor > 0) pregunta += `${{saldo > 0 ? " y" : ""}} tu saldo a favor queda en ${{pesos(aFavor)}}`;
  }}
  if (!await TTRAdminConfirmar(pregunta + ".")) return;
  const boton = document.getElementById("pagar");
  boton.disabled = true;
  const datos = new FormData();
  datos.append("monto", String(monto));
  const archivo = document.getElementById("pago-comprobante").files[0];
  if (archivo) datos.append("comprobante", archivo);
  const r = await fetch(_conCadete("/admin/cadete/movimientos/pagar"), {{method: "POST", body: datos}});
  if (!r.ok) {{
    const err = await r.json().catch(() => ({{}}));
    await TTRAdminAviso(err.error || "No se pudo registrar el pago");
    boton.disabled = false;
    return;
  }}
  location.reload();
}});
document.querySelectorAll(".btn-subir-comprobante").forEach((boton) => boton.addEventListener("click", () => boton.nextElementSibling.click()));
document.querySelectorAll("input[type=file][data-pago]").forEach((input) => input.addEventListener("change", async () => {{
  const archivo = input.files[0];
  if (!archivo) return;
  const datos = new FormData();
  datos.append("comprobante", archivo);
  const r = await fetch(`/admin/cadete/pagos/${{input.dataset.pago}}/comprobante`, {{method: "POST", body: datos}});
  if (!r.ok) {{
    const err = await r.json().catch(() => ({{}}));
    await TTRAdminAviso(err.error || "No se pudo subir el comprobante");
    input.value = "";
    return;
  }}
  location.reload();
}}));
document.querySelectorAll(".btn-monto").forEach((b) => b.addEventListener("click", async () => {{
  const v = await TTRAdminPedir("Nuevo monto en pesos (sin puntos ni comas)", b.dataset.monto, "Enviar", "numeric");
  if (v !== null && v.trim() !== "" && !isNaN(Number(v))) enviar("/admin/cadete/movimientos/" + b.dataset.id, "PUT", {{monto_ars: Math.round(Number(v))}});
}}));
document.querySelectorAll(".btn-borrar-mov").forEach((b) => b.addEventListener("click", async () => {{
  if (await TTRAdminConfirmar("¿Borrar este movimiento?")) enviar("/admin/cadete/movimientos/" + b.dataset.id, "DELETE");
}}));
</script>
</body></html>"""


def _exigir_admin(request: Request):
    if not _clientes_admin_activo(request):
        raise HTTPException(status_code=401, detail="Sesión requerida")


@app.get("/admin/cadetes", response_class=HTMLResponse)
def admin_cadetes(request: Request):
    if not _clientes_admin_activo(request):
        return RedirectResponse("/admin/clientes", status_code=303)
    cuentas = sorted(cadetes._cuentas(get_client()), key=lambda c: (bool(c.get("aprobado")), (c.get("nombre") or "").lower()))

    def _fila(c):
        cid = html.escape(str(c.get("id")))
        if not c.get("aprobado"):
            estado = "Pendiente de aprobación"
            if cadetes.slug_de(c) == cadetes.SLUG_PRIMER_CADETE:
                estado += " · al aprobarla toma las entregas, notas y saldo que ya estaban a nombre de Alejo"
            boton = f'<button type="button" class="btn-accion" data-id="{cid}" data-accion="aprobar">Aprobar</button>'
        elif c.get("activo"):
            estado, boton = "Activo", f'<button type="button" class="btn-accion btn-baja" data-id="{cid}" data-accion="desactivar">Dar de baja</button>'
        else:
            estado, boton = "De baja", f'<button type="button" class="btn-accion" data-id="{cid}" data-accion="activar">Reactivar</button>'
        return (f'<div class="movimiento"><div>{html.escape(c.get("nombre") or "")}<small>{html.escape(c.get("email") or "")} · {estado}</small></div>'
                f'<div class="movimiento-monto">{boton}</div></div>')

    lista = "".join(_fila(c) for c in cuentas) or '<p class="vacio">Todavía no se registró ningún cadete.</p>'
    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<title>Cadetes</title>{_CADETE_PWA_HEAD}{_CADETE_ESTILO}{_SALDO_CADETE_ESTILO}</head><body class="op-cadete">
<div class="panel">
  <div class="panel-header"><h1>Cadetes</h1><a class="volver admin-volver ttra-volver ttra-volver-flecha" href="/admin/clientes" aria-label="Volver" title="Volver"><svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M19 12H5M11 6l-6 6 6 6"/></svg></a></div>
  <p class="pago-ayuda">Quien se registra con la clave del cadete queda pendiente hasta que lo apruebes. Solo los aprobados aparecen para derivarles entregas y notas.</p>
  <p id="aviso" role="status" class="pago-ayuda"></p>
  <section>{lista}</section>
</div>
<script>
document.querySelectorAll(".btn-accion").forEach((b) => b.addEventListener("click", async () => {{
  if (b.dataset.accion === "desactivar" && !b.dataset.confirmar) {{
    b.dataset.confirmar = "1"; b.textContent = "¿Seguro? Tocá de nuevo"; setTimeout(() => {{ delete b.dataset.confirmar; b.textContent = "Dar de baja"; }}, 4000); return;
  }}
  b.disabled = true;
  const r = await fetch("/admin/cadetes/" + encodeURIComponent(b.dataset.id) + "/" + b.dataset.accion, {{method: "POST"}});
  if (!r.ok) {{ document.getElementById("aviso").textContent = "No se pudo guardar el cambio."; b.disabled = false; return; }}
  location.reload();
}}));
</script>
</body></html>"""


def _cambiar_estado_cadete(request: Request, cadete_id: str, cambios: dict):
    _exigir_admin(request)
    client = get_client()
    if not client.table("cadetes").select("id").eq("id", cadete_id).execute().data:
        raise HTTPException(status_code=404, detail="Cadete no encontrado")
    client.table("cadetes").update(cambios).eq("id", cadete_id).execute()
    cadetes._cache.clear()
    security_logger.info("Cambio de estado de cadete %s: %s", cadete_id, sorted(cambios))
    return {"ok": True}


@app.post("/admin/cadetes/{cadete_id}/aprobar")
def admin_cadetes_aprobar(cadete_id: str, request: Request):
    return _cambiar_estado_cadete(request, cadete_id, {"aprobado": True, "activo": True})


@app.post("/admin/cadetes/{cadete_id}/desactivar")
def admin_cadetes_desactivar(cadete_id: str, request: Request):
    return _cambiar_estado_cadete(request, cadete_id, {"activo": False})


@app.post("/admin/cadetes/{cadete_id}/activar")
def admin_cadetes_activar(cadete_id: str, request: Request):
    return _cambiar_estado_cadete(request, cadete_id, {"activo": True})


@app.post("/admin/cadete/movimientos")
def admin_cadete_sumar_movimiento(entrada: MovimientoCadeteIn, request: Request):
    _exigir_admin(request)
    fila = {"id": f"manual-{uuid.uuid4()}", "monto_cadete": entrada.monto_ars,
            "fecha_entrega": entregas.ahora_argentina().date().isoformat()}
    movimiento = saldo_cadete.registrar(
        get_client(), "ajuste", fila, entrada.descripcion,
        cadete=_cadete_destino(get_client(), request.query_params.get("cadete") or None),
    )
    if not movimiento:
        return JSONResponse({"error": "No se pudo guardar el movimiento"}, status_code=500)
    return {"ok": True, "movimiento": movimiento}


@app.put("/admin/cadete/movimientos/{movimiento_id}")
def admin_cadete_editar_movimiento(movimiento_id: str, entrada: MontoMovimientoCadeteIn, request: Request):
    _exigir_admin(request)
    get_client().table(saldo_cadete.TABLA).update({"monto_ars": entrada.monto_ars}).eq("id", movimiento_id).execute()
    return {"ok": True}


@app.delete("/admin/cadete/movimientos/{movimiento_id}")
def admin_cadete_borrar_movimiento(movimiento_id: str, request: Request):
    _exigir_admin(request)
    get_client().table(saldo_cadete.TABLA).delete().eq("id", movimiento_id).execute()
    return {"ok": True}


_COMPROBANTE_TIPOS = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp",
                      "image/heic": "heic", "application/pdf": "pdf"}
_COMPROBANTE_MAX_BYTES = 8_000_000


async def _subir_comprobante(request: Request, client):
    """Sube el comprobante del form, si vino. Devuelve (ruta, error)."""
    if not request.headers.get("content-type", "").startswith("multipart/"):
        return None, None
    archivo = (await request.form()).get("comprobante")
    if not getattr(archivo, "filename", None):
        return None, None
    extension = _COMPROBANTE_TIPOS.get(archivo.content_type or "")
    if not extension:
        return None, JSONResponse({"error": "El comprobante tiene que ser una imagen o un PDF"}, status_code=400)
    contenido = await archivo.read()
    if not contenido or len(contenido) > _COMPROBANTE_MAX_BYTES:
        return None, JSONResponse({"error": "El comprobante debe pesar menos de 8 MB"}, status_code=400)
    ruta = f"pagos-cadete/{uuid.uuid4().hex}.{extension}"
    client.storage.from_(saldo_cadete.BUCKET_COMPROBANTES).upload(
        ruta, contenido, {"content-type": archivo.content_type})
    return ruta, None


@app.post("/admin/cadete/movimientos/pagar")
async def admin_cadete_registrar_pago(request: Request):
    _exigir_admin(request)
    client = get_client()
    cadete = _cadete_destino(client, request.query_params.get("cadete") or None)
    monto = None
    if request.headers.get("content-type", "").startswith("multipart/"):
        valor = str((await request.form()).get("monto") or "").strip()
        if valor:
            try:
                monto = int(round(float(valor)))
            except ValueError:
                return JSONResponse({"error": "El monto no es válido"}, status_code=400)
    try:
        saldo_cadete.validar_pago(client, monto, cadete)
    except saldo_cadete.PagoInvalido as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    ruta, error = await _subir_comprobante(request, client)
    if error:
        return error
    try:
        resultado = saldo_cadete.registrar_pago(client, ruta, monto, cotizacion=_cargar_cotizacion_catalogo(), cadete=cadete)
    except saldo_cadete.PagoInvalido as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    push_cadete.enviar_mail_pago_cadete(client, resultado["monto"], resultado["pagados"], resultado["saldo_a_favor"], slug=cadete, saldo_restante=resultado["saldo_restante"])
    return {"ok": True, **resultado}


@app.post("/admin/cadete/pagos/{pago_id}/comprobante")
async def admin_cadete_subir_comprobante(pago_id: str, request: Request):
    """Sube el comprobante de un pago ya hecho, una sola vez. El monto no se toca."""
    _exigir_admin(request)
    client = get_client()
    filas = client.table(saldo_cadete.TABLA_PAGOS).select("*").eq("id", pago_id).execute().data
    if not filas:
        raise HTTPException(status_code=404, detail="Pago no encontrado")
    if filas[0].get("comprobante"):
        return JSONResponse({"error": "Este pago ya tiene comprobante"}, status_code=409)
    ruta, error = await _subir_comprobante(request, client)
    if error:
        return error
    if not ruta:
        return JSONResponse({"error": "Elegí un archivo"}, status_code=400)
    client.table(saldo_cadete.TABLA_PAGOS).update({"comprobante": ruta}).eq("id", pago_id).execute()
    return {"ok": True, "comprobante": ruta}


@app.get("/admin/cadete/pagos/{pago_id}/comprobante")
def admin_cadete_ver_comprobante(pago_id: str, request: Request):
    if not (_clientes_admin_activo(request) or _cadete_activo(request)):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    client = get_client()
    filas = client.table(saldo_cadete.TABLA_PAGOS).select("*").eq("id", pago_id).execute().data
    if not filas or not filas[0].get("comprobante"):
        raise HTTPException(status_code=404, detail="Comprobante no encontrado")
    ruta = filas[0]["comprobante"]
    contenido = client.storage.from_(saldo_cadete.BUCKET_COMPROBANTES).download(ruta)
    extension = ruta.rsplit(".", 1)[-1]
    tipo = next((t for t, e in _COMPROBANTE_TIPOS.items() if e == extension), "application/octet-stream")
    return Response(content=contenido, media_type=tipo, headers={"Cache-Control": "private, no-store"})


# Comparison endpoints must precede the catch-all static mount.
from web.comparativa_routes import install as install_comparison_routes


def _comparison_client():
    import anthropic
    return anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"], timeout=45.0, max_retries=0)


install_comparison_routes(app, lambda request: _catalogo_autorizado(request), PRODUCTOS_PATH, lambda: _comparison_client())

from web.ganancia_routes import router as ganancia_router
app.include_router(ganancia_router)

from web.rutas_trabajo import router as trabajo_router
app.include_router(trabajo_router)
from web.rutas_avisos import router as avisos_router
app.include_router(avisos_router)

@app.get("/api/resenias")
def api_resenias():
    datos = resenias.publicas(PRODUCTOS_PATH.with_name("resenias-google.json"),
                              os.environ.get("GOOGLE_PLACES_API_KEY"))
    return JSONResponse(datos, headers={"Cache-Control": "public, max-age=600"})


from web.avisos_stock_routes import install as install_stock_alerts
def _email_avisos_stock(request):
    if not _sesion_activa(request):
        return None
    try:
        filas = (get_client().table("clientes").select("email")
                 .eq("id", request.session["cliente_id"]).execute().data)
    except Exception as exc:
        logger.warning("No se pudo resolver la cuenta para aviso de stock (%s)", type(exc).__name__)
        raise HTTPException(503, "No pude consultar tu cuenta. Probá de nuevo en un momento.") from exc
    if not filas:
        request.session.pop("cliente_id", None)
        return None
    email = filas[0].get("email")
    if not email:
        raise HTTPException(503, "Tu cuenta no tiene un email disponible. Revisalo en tu perfil.")
    return email


install_stock_alerts(app, lambda: PRODUCTOS_PATH, lambda request: _email_avisos_stock(request))

app.mount("/", PublicStaticFiles(directory=str(BASE / "static"), html=False), name="static")
