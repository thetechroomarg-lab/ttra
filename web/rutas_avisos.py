"""Rutas de los avisos de empleo: API pública, de la empresa dueña y reporte."""
import logging
from html import escape

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from web import avisos, email_util, laburantes, mail_simple
from web.rutas_trabajo import (
    _AVISO_EMAIL, _CONTACTO, _REPORTE, _SIN_CACHE, _app, _error, _es_admin, _id_valido,
    _limitado, _pagina, _sin_sesion)

log = logging.getLogger(__name__)
router = APIRouter()

_NO_ENCONTRADO = "Aviso no encontrado."


def _no_encontrado() -> JSONResponse:
    return _error(_NO_ENCONTRADO, 404)


def _limite() -> JSONResponse:
    return _error(f"Ya tenés {avisos.MAX_AVISOS_ACTIVOS} avisos activos. "
                  "Pausá o borrá uno para publicar otro.", 409)


async def _json(request: Request):
    try:
        return await request.json()
    except ValueError:
        return None


@router.get("/api/trabajo/avisos")
def listar(request: Request):
    p = request.query_params
    resultado = avisos.listar_publicas(
        _app().get_client(), q=p.get("q", ""), grupo=p.get("grupo") or None,
        rubro=p.get("rubro") or None, especialidad=p.get("especialidad") or None,
        pagina=_pagina(p.get("pagina")))
    return JSONResponse(resultado, headers=_SIN_CACHE)


@router.post("/api/trabajo/avisos/{aviso_id}/contacto")
def contacto(aviso_id: str, request: Request):
    if not _id_valido(aviso_id):
        return _no_encontrado()
    if _limitado(request, _CONTACTO):
        return _error("Demasiados pedidos. Probá en unos minutos.", 429)
    fila = avisos.obtener_publico(_app().get_client(), aviso_id)
    if not fila:
        return _no_encontrado()
    return JSONResponse(avisos.contacto_de(fila), headers=_SIN_CACHE)


@router.post("/api/trabajo/avisos/{aviso_id}/reportar", status_code=201)
async def reportar(aviso_id: str, request: Request):
    if not _id_valido(aviso_id):
        return _no_encontrado()
    if _limitado(request, _REPORTE):
        return _error("Demasiados reportes. Probá más tarde.", 429)
    cuerpo = await _json(request)
    motivo = cuerpo.get("motivo") if isinstance(cuerpo, dict) else None
    try:
        avisos.reportar(_app().get_client(), aviso_id, motivo)
    except avisos.AvisoError as e:
        if str(e) == "no_encontrada":
            return _no_encontrado()
        return _error(str(e), 400)
    try:
        email_util.enviar_email(
            _AVISO_EMAIL, "Reporte de un aviso de empleo",
            mail_simple.html_mensaje("Moderación", "Reporte de un aviso", cuerpo_html=mail_simple.parrafo("Aviso <b>" + escape(aviso_id) + "</b> reportado:") + mail_simple.parrafo(escape(motivo.strip())), boton=("https://thetechroomarg.com/admin/trabajo", "Abrir moderación"), motivo="se reportó una publicación", con_sticker=False))
    except Exception:
        log.exception("No se pudo avisar del reporte del aviso %s", aviso_id)
    return {"ok": True}


@router.get("/api/trabajo/mis-avisos")
def mis_avisos(request: Request):
    appmod = _app()
    if not appmod._sesion_activa(request):
        return _sin_sesion()
    lista = avisos.listar_de_cliente(appmod.get_client(), request.session["cliente_id"])
    return JSONResponse({"avisos": lista}, headers=_SIN_CACHE)


@router.get("/api/trabajo/mis-publicaciones")
def mis_publicaciones(request: Request):
    appmod = _app()
    if not appmod._sesion_activa(request):
        return _sin_sesion()
    client = appmod.get_client()
    cliente_id = request.session["cliente_id"]
    fila = laburantes.obtener_de_cliente(client, cliente_id)
    tarjeta = {k: v for k, v in fila.items() if k not in ("cliente_id", "cv_ruta")} if fila else None
    return JSONResponse({"tarjeta": tarjeta, "avisos": avisos.listar_de_cliente(client, cliente_id)},
                        headers=_SIN_CACHE)


@router.post("/api/trabajo/mis-avisos", status_code=201)
async def crear_aviso(request: Request):
    appmod = _app()
    if not appmod._sesion_activa(request):
        return _sin_sesion()
    cuerpo = await _json(request)
    client = appmod.get_client()
    try:
        datos = avisos.validar_datos(cuerpo)
        fila = avisos.crear(client, request.session["cliente_id"], datos)
    except avisos.AvisoError as e:
        if str(e) == "limite":
            return _limite()
        return _error(str(e), 400)
    return JSONResponse({"ok": True, "id": fila["id"]}, status_code=201)


def _propio(request: Request, aviso_id: str):
    """(client, fila) del aviso de la cuenta con sesión; fila None si no existe o es ajeno."""
    client = _app().get_client()
    if not _id_valido(aviso_id):
        return client, None
    return client, avisos.obtener_de_cliente(client, request.session["cliente_id"], aviso_id)


@router.put("/api/trabajo/mis-avisos/{aviso_id}")
async def actualizar_aviso(aviso_id: str, request: Request):
    if not _app()._sesion_activa(request):
        return _sin_sesion()
    client, fila = _propio(request, aviso_id)
    if not fila:
        return _no_encontrado()
    cuerpo = await _json(request)
    try:
        datos = avisos.validar_datos(cuerpo)
        avisos.actualizar(client, request.session["cliente_id"], aviso_id, datos)
    except avisos.AvisoError as e:
        if str(e) == "no_encontrada":
            return _no_encontrado()
        return _error(str(e), 400)
    return {"ok": True}


@router.delete("/api/trabajo/mis-avisos/{aviso_id}")
def borrar_aviso(aviso_id: str, request: Request):
    if not _app()._sesion_activa(request):
        return _sin_sesion()
    client, fila = _propio(request, aviso_id)
    if not fila:
        return _no_encontrado()
    avisos.borrar(client, aviso_id)
    return {"ok": True}


@router.post("/api/trabajo/mis-avisos/{aviso_id}/visibilidad")
async def visibilidad_aviso(aviso_id: str, request: Request):
    if not _app()._sesion_activa(request):
        return _sin_sesion()
    cuerpo = await _json(request)
    if not isinstance(cuerpo, dict) or not isinstance(cuerpo.get("visible"), bool):
        return _error("Indicá si el aviso queda visible.", 400)
    client, fila = _propio(request, aviso_id)
    if not fila:
        return _no_encontrado()
    if fila.get("estado") == "oculta" and fila.get("ocultada_por") == "admin":
        if cuerpo["visible"]:
            return _error("Este aviso fue ocultado por moderación.", 403)
        return {"ok": True}
    try:
        avisos.cambiar_estado(client, aviso_id, "publicada" if cuerpo["visible"] else "oculta", "usuario")
    except avisos.AvisoError as e:
        if str(e) == "limite":
            return _limite()
        return _no_encontrado()
    return {"ok": True}


@router.post("/api/trabajo/mis-avisos/{aviso_id}/renovar")
def renovar_aviso(aviso_id: str, request: Request):
    if not _app()._sesion_activa(request):
        return _sin_sesion()
    client, fila = _propio(request, aviso_id)
    if not fila:
        return _no_encontrado()
    try:
        avisos.renovar(client, aviso_id)
    except avisos.AvisoError as e:
        if str(e) == "moderado":
            return _error("Este aviso fue ocultado por moderación.", 403)
        if str(e) == "limite":
            return _limite()
        return _no_encontrado()
    return {"ok": True}


def _accion_admin(request: Request, accion, id_: str):
    if not _es_admin(request):
        return _sin_sesion()
    if not _id_valido(id_):
        return _no_encontrado()
    try:
        accion(_app().get_client())
    except avisos.AvisoError as e:
        if str(e) == "no_encontrada":
            return _no_encontrado()
        return _error(str(e), 400)
    return {"ok": True}


@router.post("/admin/trabajo/avisos/reportes/{reporte_id}/resolver")
def admin_resolver(reporte_id: str, request: Request):
    return _accion_admin(request, lambda c: avisos.resolver_reporte(c, reporte_id), reporte_id)


@router.post("/admin/trabajo/avisos/{aviso_id}/ocultar")
def admin_ocultar(aviso_id: str, request: Request):
    return _accion_admin(request, lambda c: avisos.cambiar_estado(c, aviso_id, "oculta", "admin"), aviso_id)


@router.post("/admin/trabajo/avisos/{aviso_id}/mostrar")
def admin_mostrar(aviso_id: str, request: Request):
    return _accion_admin(request, lambda c: avisos.cambiar_estado(c, aviso_id, "publicada", "admin"), aviso_id)


@router.post("/admin/trabajo/avisos/{aviso_id}/borrar")
def admin_borrar(aviso_id: str, request: Request):
    return _accion_admin(request, lambda c: avisos.borrar(c, aviso_id), aviso_id)
