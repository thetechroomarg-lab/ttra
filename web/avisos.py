"""Avisos de empleo ("busco empleado"): validación y acceso a datos, gemelo de laburantes."""
import re
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from web import laburantes
from web.cuentas import normalizar_celular
from web.laburantes import MOTIVO_MAX, PAGINA, _ahora, _sin_tildes, _una, esta_vencida
from web.trabajo_categorias import CategoriaInvalida, validar_ruta

AVISO_VIDA_DIAS = 30
MAX_AVISOS_ACTIVOS = 3
PUESTO_MAX = 80
EMPRESA_MAX = 80
ZONA_MAX = 80
SUELDO_MAX = 60
HORARIO_MAX = 80
EMAIL_MAX = 120
OTROS_TEXTO_MAX = laburantes.OTROS_TEXTO_MAX
CAMPOS_PUBLICOS = ("id", "puesto", "empresa", "zona", "sueldo", "horario", "grupo",
                   "rubro", "especialidad", "otros_texto", "vence_en", "origen_url",
                   "origen_fuente")
# Portales de los que se toman avisos externos: el link solo puede apuntar a estos dominios.
HOSTS_ORIGEN = ("empleos.clasificadoslavoz.com.ar", "www.randstad.com.ar", "ar.jooble.org",
                "ar.jobsora.com", "ar.computrabajo.com", "www.bumeran.com.ar",
                "www.zonajobs.com.ar", "ar.linkedin.com", "www.linkedin.com", "ar.indeed.com",
                "empleo.adecco.com.ar", "www.empleosit.com.ar")
FUENTE_MAX = 60
URL_MAX = 300
ESTADOS = laburantes.ESTADOS
ORIGENES = laburantes.ORIGENES


class AvisoError(ValueError):
    pass


def _texto(datos: dict, clave: str, etiqueta: str, maximo: int) -> str:
    valor = datos.get(clave)
    valor = valor.strip() if isinstance(valor, str) else ""
    if not valor:
        raise AvisoError(f"Falta completar: {etiqueta}.")
    if len(valor) > maximo:
        raise AvisoError(f"{etiqueta[0].upper() + etiqueta[1:]}: máximo {maximo} caracteres.")
    return valor


# Sin espacios ni caracteres que dejen colar parámetros o partes de URL en el mailto:.
_MAIL = re.compile(r"""[^@\s?&%#/:<>,;"'\\]+@[^@\s?&%#/:<>,;"'\\]+""")


def _mail_valido(mail: str) -> bool:
    if not _MAIL.fullmatch(mail):
        return False
    dominio = mail.split("@")[1]
    return "." in dominio and all(parte for parte in dominio.split("."))


def validar_datos(datos: dict) -> dict:
    if not isinstance(datos, dict):
        raise AvisoError("Datos inválidos.")
    if datos.get("consentimiento") is not True:
        raise AvisoError("Tenés que aceptar que tu aviso se publique.")
    puesto = _texto(datos, "puesto", "puesto", PUESTO_MAX)
    empresa = _texto(datos, "empresa", "empresa", EMPRESA_MAX)
    zona = _texto(datos, "zona", "zona", ZONA_MAX)
    sueldo = _texto(datos, "sueldo", "sueldo", SUELDO_MAX)
    horario = _texto(datos, "horario", "horario", HORARIO_MAX)
    whatsapp = normalizar_celular(str(datos.get("whatsapp") or ""))
    if len(whatsapp) == 11 and whatsapp.startswith("0"):
        # El autofill del celular da "0351 301-7015": se descarta el 0 de área.
        whatsapp = whatsapp[1:]
    if len(whatsapp) != 10:
        raise AvisoError("El WhatsApp tiene que tener 10 dígitos, con código de área.")
    email = _texto(datos, "email_contacto", "mail de contacto", EMAIL_MAX)
    if not _mail_valido(email):
        raise AvisoError("El mail de contacto no parece válido. Ejemplo: rrhh@tuempresa.com.")
    for clave in ("grupo", "rubro", "especialidad", "otros_texto"):
        if datos.get(clave) is not None and not isinstance(datos[clave], str):
            raise AvisoError("Datos inválidos.")
    otros = datos.get("otros_texto")
    if isinstance(otros, str) and len(otros.strip()) > OTROS_TEXTO_MAX:
        raise AvisoError(f"Lo que buscás: máximo {OTROS_TEXTO_MAX} caracteres.")
    try:
        grupo, rubro, especialidad, otros_texto = validar_ruta(
            datos.get("grupo"), datos.get("rubro"), datos.get("especialidad"), otros)
    except CategoriaInvalida as e:
        raise AvisoError(str(e))
    return {
        "puesto": puesto, "empresa": empresa, "zona": zona, "sueldo": sueldo,
        "horario": horario, "whatsapp": whatsapp, "email_contacto": email,
        "grupo": grupo, "rubro": rubro, "especialidad": especialidad,
        "otros_texto": otros_texto,
    }


def validar_externo(datos: dict) -> dict:
    """Aviso tomado de otro portal: sin contacto propio, con link al aviso original."""
    if not isinstance(datos, dict):
        raise AvisoError("Datos inválidos.")
    puesto = _texto(datos, "puesto", "puesto", PUESTO_MAX)
    zona = _texto(datos, "zona", "zona", ZONA_MAX)
    fuente = _texto(datos, "origen_fuente", "fuente", FUENTE_MAX)
    url = _texto(datos, "origen_url", "link del aviso", URL_MAX)
    partes = urlsplit(url)
    if partes.scheme != "https" or partes.hostname not in HOSTS_ORIGEN or partes.username:
        raise AvisoError("El link del aviso tiene que ser https de un portal conocido.")
    opcionales = {}
    for clave, maximo in (("empresa", EMPRESA_MAX), ("sueldo", SUELDO_MAX),
                          ("horario", HORARIO_MAX)):
        valor = datos.get(clave)
        valor = valor.strip() if isinstance(valor, str) else ""
        if len(valor) > maximo:
            raise AvisoError(f"{clave.capitalize()}: máximo {maximo} caracteres.")
        opcionales[clave] = valor
    otros = datos.get("otros_texto")
    if isinstance(otros, str) and len(otros.strip()) > OTROS_TEXTO_MAX:
        raise AvisoError(f"Lo que buscás: máximo {OTROS_TEXTO_MAX} caracteres.")
    try:
        grupo, rubro, especialidad, otros_texto = validar_ruta(
            datos.get("grupo"), datos.get("rubro"), datos.get("especialidad"), otros)
    except CategoriaInvalida as e:
        raise AvisoError(str(e))
    return {
        "puesto": puesto, "zona": zona, **opcionales, "whatsapp": "", "email_contacto": "",
        "grupo": grupo, "rubro": rubro, "especialidad": especialidad,
        "otros_texto": otros_texto, "origen_url": url, "origen_fuente": fuente,
    }


def crear_externo(client, cliente_id: str, datos: dict) -> dict:
    """Alta de un aviso externo ya validado. No cuenta para el máximo por cuenta."""
    ahora = _ahora()
    fila = {
        **datos, "id": str(uuid.uuid4()), "cliente_id": cliente_id,
        "estado": "publicada", "ocultada_por": None, "creado_en": ahora,
        "actualizado_en": ahora, "vence_en": _vence_en(),
    }
    return _una(_tabla(client).insert(fila).execute()) or fila


def _vence_en(desde=None) -> str:
    desde = desde or datetime.now(timezone.utc)
    return (desde + timedelta(days=AVISO_VIDA_DIAS)).isoformat()


def esta_activo(fila: dict, ahora=None) -> bool:
    return fila.get("estado") == "publicada" and not esta_vencida(fila, ahora)


def _tabla(client):
    return client.table("avisos_empleo")


def _de_cliente(client, cliente_id: str) -> list:
    return _tabla(client).select("*").eq("cliente_id", cliente_id).execute().data or []


def activos_de(client, cliente_id: str, excluir_id=None) -> int:
    return sum(1 for f in _de_cliente(client, cliente_id)
               if f.get("id") != excluir_id and esta_activo(f))


def _controlar_limite(client, fila: dict) -> None:
    """Un aviso inactivo que vuelve a estar activo no puede pasar el máximo de la cuenta."""
    if esta_activo(fila):
        return
    if activos_de(client, fila.get("cliente_id"), excluir_id=fila.get("id")) >= MAX_AVISOS_ACTIVOS:
        raise AvisoError("limite")


def crear(client, cliente_id: str, datos: dict) -> dict:
    if activos_de(client, cliente_id) >= MAX_AVISOS_ACTIVOS:
        raise AvisoError("limite")
    ahora = _ahora()
    fila = {
        **datos, "id": str(uuid.uuid4()), "cliente_id": cliente_id,
        "estado": "publicada", "ocultada_por": None, "creado_en": ahora,
        "actualizado_en": ahora, "vence_en": _vence_en(),
    }
    return _una(_tabla(client).insert(fila).execute()) or fila


def _sin_cliente(fila: dict) -> dict:
    return {k: v for k, v in fila.items() if k != "cliente_id"}


def listar_de_cliente(client, cliente_id: str) -> list:
    filas = sorted(_de_cliente(client, cliente_id),
                   key=lambda f: f.get("creado_en") or "", reverse=True)
    return [_sin_cliente(f) for f in filas]


def obtener_de_cliente(client, cliente_id: str, aviso_id: str):
    return _una(_tabla(client).select("*").eq("id", aviso_id)
                .eq("cliente_id", cliente_id).execute())


def actualizar(client, cliente_id: str, aviso_id: str, datos: dict) -> dict:
    actual = obtener_de_cliente(client, cliente_id, aviso_id)
    if not actual:
        raise AvisoError("no_encontrada")
    cambios = {**datos, "actualizado_en": _ahora()}
    resp = _tabla(client).update(cambios).eq("id", aviso_id).execute()
    return _una(resp) or {**actual, **cambios}


def cambiar_estado(client, aviso_id: str, estado: str, por: str) -> dict:
    if estado not in ESTADOS or por not in ORIGENES:
        raise AvisoError("estado_invalido")
    if estado == "publicada" and por == "usuario":
        actual = _una(_tabla(client).select("*").eq("id", aviso_id).execute())
        if not actual:
            raise AvisoError("no_encontrada")
        _controlar_limite(client, actual)
    cambios = {"estado": estado, "ocultada_por": por if estado == "oculta" else None,
               "actualizado_en": _ahora()}
    fila = _una(_tabla(client).update(cambios).eq("id", aviso_id).execute())
    if not fila:
        raise AvisoError("no_encontrada")
    return fila


def renovar(client, aviso_id: str) -> dict:
    """Le da 30 días más al aviso; si estaba oculto por el sistema o por la persona, vuelve a publicarse."""
    fila = _una(_tabla(client).select("*").eq("id", aviso_id).execute())
    if not fila:
        raise AvisoError("no_encontrada")
    cambios = {"vence_en": _vence_en(), "actualizado_en": _ahora()}
    if fila.get("estado") == "oculta" and fila.get("ocultada_por") == "admin":
        raise AvisoError("moderado")
    _controlar_limite(client, fila)
    if fila.get("estado") == "oculta":
        cambios.update({"estado": "publicada", "ocultada_por": None})
    actualizada = _una(_tabla(client).update(cambios).eq("id", aviso_id).execute())
    return actualizada or {**fila, **cambios}


def borrar(client, aviso_id: str) -> None:
    _tabla(client).delete().eq("id", aviso_id).execute()


def borrar_de_cliente(client, cliente_id: str) -> None:
    _tabla(client).delete().eq("cliente_id", cliente_id).execute()


def aviso_publico(fila: dict) -> dict:
    return {campo: fila.get(campo) for campo in CAMPOS_PUBLICOS}


def contacto_de(fila: dict) -> dict:
    if fila.get("origen_url"):
        return {"enlace": fila["origen_url"]}
    return {"whatsapp": "https://wa.me/549" + fila["whatsapp"],
            "mail": "mailto:" + fila["email_contacto"]}


def obtener_publico(client, aviso_id: str):
    fila = _una(_tabla(client).select("*").eq("id", aviso_id)
                .eq("estado", "publicada").execute())
    return None if fila and esta_vencida(fila) else fila


def _coincide_texto(fila: dict, q: str) -> bool:
    campos = ("puesto", "empresa", "zona", "grupo", "rubro", "especialidad", "otros_texto")
    pajar = " ".join(_sin_tildes(fila.get(c)) for c in campos)
    return all(palabra in pajar for palabra in _sin_tildes(q).split())


def listar_publicas(client, q: str = "", grupo=None, rubro=None, especialidad=None,
                    pagina: int = 0) -> dict:
    filas = _tabla(client).select("*").eq("estado", "publicada").execute().data or []
    filas = sorted((f for f in filas if not esta_vencida(f)),
                   key=lambda f: f.get("creado_en") or "", reverse=True)
    filtradas = []
    for f in filas:
        if grupo and f.get("grupo") != grupo:
            continue
        if rubro and f.get("rubro") != rubro:
            continue
        if especialidad and f.get("especialidad") != especialidad:
            continue
        if q and not _coincide_texto(f, q):
            continue
        filtradas.append(f)
    desde = max(pagina, 0) * PAGINA
    return {"avisos": [aviso_publico(f) for f in filtradas[desde:desde + PAGINA]],
            "hay_mas": len(filtradas) > desde + PAGINA, "total": len(filtradas)}


def reportar(client, aviso_id: str, motivo: str) -> dict:
    if not obtener_publico(client, aviso_id):
        raise AvisoError("no_encontrada")
    motivo = motivo.strip() if isinstance(motivo, str) else ""
    if not motivo or len(motivo) > MOTIVO_MAX:
        raise AvisoError(f"El motivo debe tener entre 1 y {MOTIVO_MAX} caracteres.")
    fila = {"id": str(uuid.uuid4()), "aviso_id": aviso_id, "motivo": motivo,
            "creado_en": _ahora(), "resuelto_en": None}
    return _una(client.table("avisos_reportes").insert(fila).execute()) or fila


def _reportes_sin_resolver(client) -> list:
    filas = client.table("avisos_reportes").select("*").execute().data or []
    return [r for r in filas if not r.get("resuelto_en")]


def listar_admin(client) -> list:
    """Todos los avisos (ocultos incluidos), nuevos primero, sin datos de contacto."""
    abiertos = {}
    for r in _reportes_sin_resolver(client):
        abiertos[r["aviso_id"]] = abiertos.get(r["aviso_id"], 0) + 1
    filas = _tabla(client).select("*").execute().data or []
    filas = sorted(filas, key=lambda f: f.get("creado_en") or "", reverse=True)
    privados = ("whatsapp", "email_contacto", "cliente_id")
    return [{**{k: v for k, v in f.items() if k not in privados},
             "reportes_abiertos": abiertos.get(f["id"], 0)} for f in filas]


def reportes_abiertos(client) -> list:
    avisos = {f["id"]: f for f in _tabla(client).select("*").execute().data or []}
    salida = []
    for r in _reportes_sin_resolver(client):
        a = avisos.get(r["aviso_id"]) or {}
        salida.append({**r, "puesto": a.get("puesto"), "empresa": a.get("empresa"),
                       "zona": a.get("zona")})
    return sorted(salida, key=lambda r: r.get("creado_en") or "", reverse=True)


def resolver_reporte(client, reporte_id: str) -> dict:
    fila = _una(client.table("avisos_reportes").update({"resuelto_en": _ahora()})
                .eq("id", reporte_id).execute())
    if not fila:
        raise AvisoError("no_encontrada")
    return fila
