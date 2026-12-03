"""Rutas de la sección del laburante: API pública y de la dueña de la tarjeta."""
import ipaddress
import json
import logging
import os
import uuid
from html import escape

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse

from web import cuentas, email_util, laburantes, mail_simple, trabajo_categorias, trabajo_formulario

log = logging.getLogger(__name__)
router = APIRouter()

_AVISO_EMAIL = os.environ.get("TRABAJO_AVISO_EMAIL", "thetechroomarg@gmail.com")
_SIN_CACHE = {"Cache-Control": "no-store"}
_CONTACTO = ("trabajo-contacto", 20, 600)
_REPORTE = ("trabajo-reporte", 5, 3600)
_CAMPOS_TEXTO = ("nombre", "telefono", "zona", "descripcion", "grupo")
_CAMPOS_OPCIONALES = ("rubro", "especialidad", "otros_texto", "linkedin", "github")


def _app():
    from web import app as appmod
    return appmod


def _error(mensaje: str, estado: int) -> JSONResponse:
    return JSONResponse({"error": mensaje}, status_code=estado)


def _error_tarjeta(e: laburantes.TarjetaError) -> JSONResponse:
    if str(e) == "ya_existe":
        return _error("Ya tenés una tarjeta publicada.", 409)
    if str(e) == "no_encontrada":
        return _error("Tarjeta no encontrada.", 404)
    return _error(str(e), 400)


def _ip_trabajo(request: Request) -> str:
    """Clave de los límites de uso de /trabajo.

    Detrás de Railway la dirección del par es la del proxy (igual para todos),
    así que ahí se usa la ÚLTIMA entrada de X-Forwarded-For: lo que inyecta quien
    llama queda a la izquierda y la que agrega el borde de la plataforma, a la
    derecha. Fuera de Railway (local, tests) se usa el par y se ignora el header.
    No verificado contra el comportamiento real de Railway (ver docs/trabajo-despliegue.md).
    """
    par = request.client.host if request.client else "desconocido"
    if not (os.environ.get("RAILWAY_ENVIRONMENT") or os.environ.get("RAILWAY_PROJECT_ID")):
        return par
    ultima = (request.headers.get("x-forwarded-for") or "").split(",")[-1].strip()
    try:
        return str(ipaddress.ip_address(ultima))
    except ValueError:
        return par


def _id_valido(valor: str) -> bool:
    try:
        uuid.UUID(valor)
    except (ValueError, AttributeError, TypeError):
        return False
    return True


def _no_encontrada() -> JSONResponse:
    return _error("Tarjeta no encontrada.", 404)


def _limitado(request: Request, regla) -> bool:
    nombre, limite, ventana = regla
    return not _app()._intentos_login_fallidos.reserve((nombre, _ip_trabajo(request)), limite, ventana)


def _sin_sesion():
    return _error("Sesión requerida", 401)


@router.get("/trabajo")
@router.get("/trabajo/")
def pagina_trabajo():
    return FileResponse(str(_app().BASE / "static" / "trabajo.html"))


@router.get("/api/trabajo/categorias")
def categorias():
    return trabajo_categorias.cargar_arbol()


@router.get("/api/trabajo/formulario")
def formulario():
    return {"preguntas": trabajo_formulario.preguntas()}


def _pagina(valor) -> int:
    try:
        return max(int(valor), 0)
    except (TypeError, ValueError):
        return 0


@router.get("/api/trabajo/tarjetas")
def tarjetas(request: Request):
    p = request.query_params
    resultado = laburantes.listar_publicas(
        _app().get_client(), q=p.get("q", ""), grupo=p.get("grupo") or None,
        rubro=p.get("rubro") or None, especialidad=p.get("especialidad") or None,
        jornada=p.get("jornada") or None, modalidad=p.get("modalidad") or None,
        movilidad_propia=p.get("movilidad_propia", "").lower() in ("true", "1"),
        pagina=_pagina(p.get("pagina")))
    return JSONResponse(resultado, headers=_SIN_CACHE)


@router.post("/api/trabajo/tarjetas/{tarjeta_id}/contacto")
def contacto(tarjeta_id: str, request: Request):
    if not _id_valido(tarjeta_id):
        return _no_encontrada()
    if _limitado(request, _CONTACTO):
        return _error("Demasiados pedidos. Probá en unos minutos.", 429)
    fila = laburantes.obtener_publica(_app().get_client(), tarjeta_id)
    if not fila:
        return _error("Tarjeta no encontrada.", 404)
    return JSONResponse({"whatsapp": laburantes.whatsapp_url(fila)}, headers=_SIN_CACHE)


@router.get("/api/trabajo/tarjetas/{tarjeta_id}/cv")
def cv(tarjeta_id: str, request: Request):
    if not _id_valido(tarjeta_id):
        return _no_encontrada()
    if _limitado(request, _CONTACTO):
        return _error("Demasiados pedidos. Probá en unos minutos.", 429)
    client = _app().get_client()
    fila = laburantes.obtener_publica(client, tarjeta_id)
    if not fila:
        return _error("Tarjeta no encontrada.", 404)
    return RedirectResponse(laburantes.url_cv_firmada(client, fila), status_code=302,
                            headers=_SIN_CACHE)


@router.post("/api/trabajo/tarjetas/{tarjeta_id}/reportar", status_code=201)
async def reportar(tarjeta_id: str, request: Request):
    if not _id_valido(tarjeta_id):
        return _no_encontrada()
    if _limitado(request, _REPORTE):
        return _error("Demasiados reportes. Probá más tarde.", 429)
    try:
        cuerpo = await request.json()
    except ValueError:
        cuerpo = None
    motivo = cuerpo.get("motivo") if isinstance(cuerpo, dict) else None
    try:
        laburantes.reportar(_app().get_client(), tarjeta_id, motivo)
    except laburantes.TarjetaError as e:
        return _error_tarjeta(e)
    try:
        email_util.enviar_email(
            _AVISO_EMAIL, "Reporte de una tarjeta de la bolsa de trabajo",
            mail_simple.html_mensaje("Moderación", "Reporte de una tarjeta", cuerpo_html=mail_simple.parrafo("Tarjeta <b>" + escape(tarjeta_id) + "</b> reportada:") + mail_simple.parrafo(escape(motivo.strip())), boton=("https://thetechroomarg.com/admin/trabajo", "Abrir moderación"), motivo="se reportó una publicación", con_sticker=False))
    except Exception:
        log.exception("No se pudo avisar del reporte de la tarjeta %s", tarjeta_id)
    return {"ok": True}


@router.get("/api/trabajo/mi-tarjeta")
def mi_tarjeta(request: Request):
    appmod = _app()
    if not appmod._sesion_activa(request):
        return _sin_sesion()
    client = appmod.get_client()
    cliente_id = request.session["cliente_id"]
    fila = laburantes.obtener_de_cliente(client, cliente_id)
    tarjeta = {k: v for k, v in fila.items() if k not in ("cliente_id", "cv_ruta")} if fila else None
    cuenta = cuentas.obtener_cliente(client, cliente_id) or {}
    prefill = {"nombre": f"{cuenta.get('nombre', '')} {cuenta.get('apellido', '')}".strip(),
               "telefono": cuenta.get("celular") or ""}
    return JSONResponse({"tarjeta": tarjeta, "prefill": prefill}, headers=_SIN_CACHE)


async def _leer_formulario(request: Request, cv_obligatorio: bool):
    """Devuelve (datos, cv) o una JSONResponse de error."""
    form = await request.form()
    cv_bytes = None
    archivo = form.get("cv")
    if archivo is not None and getattr(archivo, "filename", None):
        cv_bytes = await archivo.read(laburantes.CV_MAX_BYTES + 1)
        if len(cv_bytes) > laburantes.CV_MAX_BYTES:
            return _error("El CV pesa más de 5 MB.", 400)
    if cv_bytes is None and cv_obligatorio:
        return _error("Subí tu CV en PDF.", 400)
    try:
        perfil = json.loads(str(form.get("perfil") or "{}"))
    except (ValueError, RecursionError):
        return _error("Las respuestas del cuestionario no son válidas.", 400)
    if not isinstance(perfil, dict):
        return _error("Las respuestas del cuestionario no son válidas.", 400)
    datos = {c: str(form.get(c) or "") for c in _CAMPOS_TEXTO}
    for c in _CAMPOS_OPCIONALES:
        datos[c] = str(form.get(c) or "").strip() or None
    datos["perfil"] = perfil
    datos["consentimiento"] = str(form.get("consentimiento") or "").lower() in ("true", "1", "on")
    return datos, cv_bytes


@router.post("/api/trabajo/mi-tarjeta", status_code=201)
async def crear_tarjeta(request: Request):
    appmod = _app()
    if not appmod._sesion_activa(request):
        return _sin_sesion()
    leido = await _leer_formulario(request, cv_obligatorio=True)
    if isinstance(leido, JSONResponse):
        return leido
    datos, cv_bytes = leido
    client = appmod.get_client()
    cliente_id = request.session["cliente_id"]
    try:
        laburantes.crear(client, cliente_id, laburantes.validar_datos(datos), cv_bytes)
    except laburantes.TarjetaError as e:
        return _error_tarjeta(e)
    except Exception:
        if laburantes.obtener_de_cliente(client, cliente_id):
            return _error("Ya tenés una tarjeta publicada.", 409)
        raise
    return {"ok": True}


@router.put("/api/trabajo/mi-tarjeta")
async def actualizar_tarjeta(request: Request):
    appmod = _app()
    if not appmod._sesion_activa(request):
        return _sin_sesion()
    leido = await _leer_formulario(request, cv_obligatorio=False)
    if isinstance(leido, JSONResponse):
        return leido
    datos, cv_bytes = leido
    if cv_bytes is not None and not laburantes.cv_valido(cv_bytes):
        return _error("El CV tiene que ser un PDF de hasta 5 MB.", 400)
    try:
        laburantes.actualizar(appmod.get_client(), request.session["cliente_id"],
                              laburantes.validar_datos(datos), cv_bytes)
    except laburantes.TarjetaError as e:
        return _error_tarjeta(e)
    return {"ok": True}


@router.post("/api/trabajo/mi-tarjeta/visibilidad")
async def visibilidad(request: Request):
    appmod = _app()
    if not appmod._sesion_activa(request):
        return _sin_sesion()
    try:
        cuerpo = await request.json()
    except ValueError:
        cuerpo = None
    if not isinstance(cuerpo, dict) or not isinstance(cuerpo.get("visible"), bool):
        return _error("Indicá si la tarjeta queda visible.", 400)
    client = appmod.get_client()
    fila = laburantes.obtener_de_cliente(client, request.session["cliente_id"])
    if not fila:
        return _error("No tenés una tarjeta.", 404)
    if fila.get("estado") == "oculta" and fila.get("ocultada_por") == "admin":
        if cuerpo["visible"]:
            return _error("Esta tarjeta fue ocultada por moderación.", 403)
        return {"ok": True}
    laburantes.cambiar_estado(client, fila["id"], "publicada" if cuerpo["visible"] else "oculta", "usuario")
    return {"ok": True}


@router.post("/api/trabajo/mi-tarjeta/renovar")
def renovar(request: Request):
    appmod = _app()
    if not appmod._sesion_activa(request):
        return _sin_sesion()
    client = appmod.get_client()
    fila = laburantes.obtener_de_cliente(client, request.session["cliente_id"])
    if not fila:
        return _error("No tenés una tarjeta.", 404)
    try:
        laburantes.renovar(client, fila["id"])
    except laburantes.TarjetaError as e:
        if str(e) == "moderada":
            return _error("Esta tarjeta fue ocultada por moderación.", 403)
        return _error_tarjeta(e)
    return {"ok": True}


@router.post("/api/trabajo/mi-tarjeta/conseguido")
def conseguido(request: Request):
    appmod = _app()
    if not appmod._sesion_activa(request):
        return _sin_sesion()
    client = appmod.get_client()
    fila = laburantes.obtener_de_cliente(client, request.session["cliente_id"])
    if not fila:
        return _error("No tenés una tarjeta.", 404)
    laburantes.borrar(client, fila["id"])
    return {"ok": True}


def _es_admin(request: Request) -> bool:
    from web.ui_helpers import _clientes_admin_activo
    return _clientes_admin_activo(request)


@router.get("/admin/trabajo")
def admin_trabajo(request: Request):
    if not _es_admin(request):
        return RedirectResponse("/admin/clientes", status_code=303)
    from fastapi.responses import HTMLResponse
    from web import avisos
    from web.paginas_trabajo_admin import render_admin_trabajo
    client = _app().get_client()
    tarjetas = laburantes.listar_admin(client)
    return HTMLResponse(render_admin_trabajo(tarjetas, laburantes.reportes_abiertos(client),
                                             laburantes.conteo_otros(tarjetas),
                                             avisos.listar_admin(client), avisos.reportes_abiertos(client)),
                        headers=_SIN_CACHE)


def _accion_admin(request: Request, accion, id_=None):
    if not _es_admin(request):
        return _sin_sesion()
    if id_ is not None and not _id_valido(id_):
        return _no_encontrada()
    try:
        accion(_app().get_client())
    except laburantes.TarjetaError as e:
        return _error_tarjeta(e)
    return {"ok": True}


@router.post("/admin/trabajo/reportes/{reporte_id}/resolver")
def admin_trabajo_resolver(reporte_id: str, request: Request):
    return _accion_admin(request, lambda c: laburantes.resolver_reporte(c, reporte_id), reporte_id)


@router.post("/admin/trabajo/{tarjeta_id}/ocultar")
def admin_trabajo_ocultar(tarjeta_id: str, request: Request):
    return _accion_admin(request, lambda c: laburantes.cambiar_estado(c, tarjeta_id, "oculta", "admin"), tarjeta_id)


@router.post("/admin/trabajo/{tarjeta_id}/mostrar")
def admin_trabajo_mostrar(tarjeta_id: str, request: Request):
    return _accion_admin(request, lambda c: laburantes.cambiar_estado(c, tarjeta_id, "publicada", "admin"), tarjeta_id)


@router.post("/admin/trabajo/{tarjeta_id}/borrar")
def admin_trabajo_borrar(tarjeta_id: str, request: Request):
    return _accion_admin(request, lambda c: laburantes.borrar(c, tarjeta_id), tarjeta_id)
