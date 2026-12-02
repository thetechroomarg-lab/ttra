"""Tarjetas de la sección del laburante: validación de lo que carga cada persona."""
import logging
import re
import unicodedata
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from web.cuentas import normalizar_celular
from web.trabajo_categorias import (
    CategoriaInvalida, es_tecnologia, validar_ruta,
)
from web.trabajo_formulario import PerfilInvalido, validar_perfil

NOMBRE_MAX = 80
ZONA_MAX = 80
DESCRIPCION_MAX = 400
OTROS_TEXTO_MAX = 60
URL_MAX = 300
CV_MAX_BYTES = 5_000_000
PAGINA = 30
TARJETA_VIDA_DIAS = 60
MOTIVO_MAX = 300
BUCKET_CV = "cvs-laburantes"
MOVILIDAD_PROPIA = ("Auto propio", "Moto propia", "Bicicleta")
CAMPOS_PUBLICOS = ("id", "nombre", "zona", "descripcion", "grupo", "rubro",
                   "especialidad", "otros_texto", "linkedin", "github", "perfil")
ESTADOS = ("publicada", "oculta")
ORIGENES = ("usuario", "admin", "sistema")

log = logging.getLogger(__name__)


class TarjetaError(ValueError):
    pass


_EJEMPLOS_LINK = {"linkedin.com": ("LinkedIn", "www.linkedin.com/in/tu-nombre"),
                  "github.com": ("GitHub", "github.com/tu-usuario")}
_ESQUEMA = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")


def _mensaje_link(host: str) -> str:
    nombre, ejemplo = _EJEMPLOS_LINK.get(host, (host, host + "/tu-perfil"))
    return f"El link de {nombre} no parece válido. Ejemplo: {ejemplo}."


def validar_url_perfil(url: str, host: str) -> str:
    """Acepta el link con o sin esquema y lo devuelve siempre como https://..."""
    error = TarjetaError(_mensaje_link(host))
    url = url.strip() if isinstance(url, str) else ""
    if not url:
        raise error
    if url[:8].lower() == "https://":
        resto = url[8:]
    elif url[:7].lower() == "http://":
        resto = url[7:]
    elif url.startswith("//") or _ESQUEMA.match(url.split("/", 1)[0]):
        raise error
    else:
        resto = url
    normalizada = "https://" + resto
    if len(normalizada) > URL_MAX:
        raise error
    # Los navegadores leen "\" como "/" y ven espacios o controles de otra
    # forma que urlsplit: ante cualquiera de esos, el host podría ser otro.
    if "\\" in normalizada or any(c.isspace() or ord(c) < 32 or ord(c) == 127
                                   for c in normalizada):
        raise error
    try:
        partes = urlsplit(normalizada)
        nombre = (partes.hostname or "").lower()
        puerto = partes.port
    except ValueError:
        raise error
    if "@" in partes.netloc or puerto is not None:
        raise error
    if not (nombre == host or nombre.endswith("." + host)):
        raise error
    if partes.path in ("", "/") and not partes.query and not partes.fragment:
        raise error
    inicio, barra, camino = resto.partition("/")
    return "https://" + inicio.lower() + barra + camino


def _texto(datos: dict, clave: str, etiqueta: str, maximo: int) -> str:
    valor = datos.get(clave)
    valor = valor.strip() if isinstance(valor, str) else ""
    if not valor:
        raise TarjetaError(f"Falta completar: {etiqueta}.")
    if len(valor) > maximo:
        raise TarjetaError(f"{etiqueta[0].upper() + etiqueta[1:]}: máximo {maximo} caracteres.")
    return valor


def _link_opcional(datos: dict, clave: str, host: str):
    valor = datos.get(clave)
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return None
    return validar_url_perfil(valor, host)


def validar_datos(datos: dict) -> dict:
    if not isinstance(datos, dict):
        raise TarjetaError("Datos inválidos.")
    if datos.get("consentimiento") is not True:
        raise TarjetaError("Tenés que aceptar que tu tarjeta se publique.")
    nombre = _texto(datos, "nombre", "nombre", NOMBRE_MAX)
    zona = _texto(datos, "zona", "zona", ZONA_MAX)
    descripcion = _texto(datos, "descripcion", "descripción", DESCRIPCION_MAX)
    telefono = normalizar_celular(str(datos.get("telefono") or ""))
    if len(telefono) == 11 and telefono.startswith("0"):
        # El autofill del celular da "0351 301-7015": se descarta el 0 de área.
        telefono = telefono[1:]
    if len(telefono) != 10:
        raise TarjetaError("El celular tiene que tener 10 dígitos, con código de área.")
    for clave in ("grupo", "rubro", "especialidad", "otros_texto"):
        if datos.get(clave) is not None and not isinstance(datos[clave], str):
            raise TarjetaError("Datos inválidos.")
    otros = datos.get("otros_texto")
    if isinstance(otros, str) and len(otros.strip()) > OTROS_TEXTO_MAX:
        raise TarjetaError(f"Lo que hacés: máximo {OTROS_TEXTO_MAX} caracteres.")
    try:
        grupo, rubro, especialidad, otros_texto = validar_ruta(
            datos.get("grupo"), datos.get("rubro"), datos.get("especialidad"),
            otros)
    except CategoriaInvalida as e:
        raise TarjetaError(str(e))
    linkedin = _link_opcional(datos, "linkedin", "linkedin.com")
    github = _link_opcional(datos, "github", "github.com") if es_tecnologia(grupo) else None
    try:
        perfil = validar_perfil(datos.get("perfil", {}))
    except (PerfilInvalido, TypeError, AttributeError) as e:
        raise TarjetaError(f"Falta completar o revisar la pregunta: {e}.")
    return {
        "nombre": nombre, "telefono": telefono, "zona": zona,
        "descripcion": descripcion, "grupo": grupo, "rubro": rubro,
        "especialidad": especialidad, "otros_texto": otros_texto,
        "linkedin": linkedin, "github": github, "perfil": perfil,
    }


def cv_valido(contenido: bytes) -> bool:
    return (isinstance(contenido, bytes) and contenido.startswith(b"%PDF-")
            and len(contenido) <= CV_MAX_BYTES)


def _ahora() -> str:
    return datetime.now(timezone.utc).isoformat()


def _vence_en(desde=None) -> str:
    desde = desde or datetime.now(timezone.utc)
    return (desde + timedelta(days=TARJETA_VIDA_DIAS)).isoformat()


def esta_vencida(fila: dict, ahora=None) -> bool:
    """Una tarjeta vence cuando pasa su `vence_en`; sin ese dato cuenta como vigente."""
    valor = fila.get("vence_en")
    if not valor:
        return False
    try:
        vence = datetime.fromisoformat(str(valor).replace("Z", "+00:00"))
    except ValueError:
        return False
    if vence.tzinfo is None:
        vence = vence.replace(tzinfo=timezone.utc)
    return vence <= (ahora or datetime.now(timezone.utc))


def _sin_tildes(texto) -> str:
    base = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(c for c in base if not unicodedata.combining(c)).lower()


def _subir_cv(client, cv: bytes) -> str:
    if not cv_valido(cv):
        raise TarjetaError("cv_invalido")
    ruta = f"{uuid.uuid4()}.pdf"
    client.storage.from_(BUCKET_CV).upload(ruta, cv, {"content-type": "application/pdf"})
    return ruta


def _quitar_cv(client, ruta) -> None:
    if not ruta:
        return
    try:
        client.storage.from_(BUCKET_CV).remove([ruta])
    except Exception:
        log.exception("No se pudo borrar el CV %s", ruta)


def _una(resp):
    return resp.data[0] if resp.data else None


def crear(client, cliente_id: str, datos: dict, cv: bytes) -> dict:
    if not cv_valido(cv):
        raise TarjetaError("cv_invalido")
    if obtener_de_cliente(client, cliente_id):
        raise TarjetaError("ya_existe")
    ruta = _subir_cv(client, cv)
    ahora = _ahora()
    fila = {
        **datos, "id": str(uuid.uuid4()), "cliente_id": cliente_id, "cv_ruta": ruta,
        "estado": "publicada", "ocultada_por": None, "creado_en": ahora,
        "actualizado_en": ahora, "vence_en": _vence_en(),
    }
    try:
        resp = client.table("laburantes").insert(fila).execute()
    except Exception:
        _quitar_cv(client, ruta)
        raise
    return _una(resp) or fila


def obtener_de_cliente(client, cliente_id: str):
    return _una(client.table("laburantes").select("*").eq("cliente_id", cliente_id).execute())


def obtener_publica(client, tarjeta_id: str):
    fila = _una(client.table("laburantes").select("*").eq("id", tarjeta_id)
                .eq("estado", "publicada").execute())
    return None if fila and esta_vencida(fila) else fila


def actualizar(client, cliente_id: str, datos: dict, cv):
    actual = obtener_de_cliente(client, cliente_id)
    if not actual:
        raise TarjetaError("no_encontrada")
    cv_viejo = actual.get("cv_ruta")
    cambios = {**datos, "actualizado_en": _ahora()}
    ruta_nueva = _subir_cv(client, cv) if cv is not None else None
    if ruta_nueva:
        cambios["cv_ruta"] = ruta_nueva
    try:
        resp = client.table("laburantes").update(cambios).eq("id", actual["id"]).execute()
    except Exception:
        _quitar_cv(client, ruta_nueva)
        raise
    if ruta_nueva:
        _quitar_cv(client, cv_viejo)
    return _una(resp) or {**actual, **cambios}


def cambiar_estado(client, tarjeta_id: str, estado: str, por: str) -> dict:
    if estado not in ESTADOS or por not in ORIGENES:
        raise TarjetaError("estado_invalido")
    ahora = _ahora()
    cambios = {"estado": estado, "ocultada_por": por if estado == "oculta" else None,
               "actualizado_en": ahora}
    fila = _una(client.table("laburantes").update(cambios).eq("id", tarjeta_id).execute())
    if not fila:
        raise TarjetaError("no_encontrada")
    return fila


def renovar(client, tarjeta_id: str) -> dict:
    """Le da 60 días más a la tarjeta; si estaba oculta por el sistema o por la persona, vuelve a publicarse."""
    fila = _una(client.table("laburantes").select("*").eq("id", tarjeta_id).execute())
    if not fila:
        raise TarjetaError("no_encontrada")
    cambios = {"vence_en": _vence_en(), "actualizado_en": _ahora()}
    if fila.get("estado") == "oculta":
        if fila.get("ocultada_por") == "admin":
            raise TarjetaError("moderada")
        cambios.update({"estado": "publicada", "ocultada_por": None})
    actualizada = _una(client.table("laburantes").update(cambios).eq("id", tarjeta_id).execute())
    return actualizada or {**fila, **cambios}


def borrar(client, tarjeta_id: str) -> None:
    fila = _una(client.table("laburantes").select("*").eq("id", tarjeta_id).execute())
    if fila:
        _quitar_cv(client, fila.get("cv_ruta"))
    client.table("laburantes").delete().eq("id", tarjeta_id).execute()


def borrar_de_cliente(client, cliente_id: str) -> None:
    fila = obtener_de_cliente(client, cliente_id)
    if fila:
        borrar(client, fila["id"])


def tarjeta_publica(fila: dict) -> dict:
    return {campo: fila.get(campo) for campo in CAMPOS_PUBLICOS}


def whatsapp_url(fila: dict) -> str:
    return "https://wa.me/549" + fila["telefono"]


def url_cv_firmada(client, fila: dict, segundos: int = 300) -> str:
    resp = client.storage.from_(BUCKET_CV).create_signed_url(fila["cv_ruta"], segundos)
    return resp["signedURL"]


def _respuestas(fila: dict, clave: str) -> list:
    valor = (fila.get("perfil") or {}).get(clave)
    if isinstance(valor, list):
        return valor
    return [valor] if valor else []


def _coincide_texto(fila: dict, q: str) -> bool:
    campos = ("nombre", "descripcion", "zona", "grupo", "rubro", "especialidad", "otros_texto")
    pajar = " ".join(_sin_tildes(fila.get(c)) for c in campos)
    return all(palabra in pajar for palabra in _sin_tildes(q).split())


def listar_publicas(client, q: str = "", grupo=None, rubro=None, especialidad=None,
                    jornada=None, modalidad=None, movilidad_propia: bool = False,
                    pagina: int = 0) -> dict:
    filas = client.table("laburantes").select("*").eq("estado", "publicada").execute().data or []
    filas = [f for f in filas if not esta_vencida(f)]
    filas = sorted(filas, key=lambda f: f.get("creado_en") or "", reverse=True)
    filtradas = []
    for f in filas:
        if grupo and f.get("grupo") != grupo:
            continue
        if rubro and f.get("rubro") != rubro:
            continue
        if especialidad and f.get("especialidad") != especialidad:
            continue
        if jornada and jornada not in _respuestas(f, "jornada"):
            continue
        if modalidad and modalidad not in _respuestas(f, "modalidad"):
            continue
        if movilidad_propia and not any(m in MOVILIDAD_PROPIA for m in _respuestas(f, "movilidad")):
            continue
        if q and not _coincide_texto(f, q):
            continue
        filtradas.append(f)
    desde = max(pagina, 0) * PAGINA
    pagina_filas = filtradas[desde:desde + PAGINA]
    return {"tarjetas": [tarjeta_publica(f) for f in pagina_filas],
            "hay_mas": len(filtradas) > desde + PAGINA, "total": len(filtradas)}


def reportar(client, tarjeta_id: str, motivo: str) -> dict:
    if not obtener_publica(client, tarjeta_id):
        raise TarjetaError("no_encontrada")
    motivo = motivo.strip() if isinstance(motivo, str) else ""
    if not motivo or len(motivo) > MOTIVO_MAX:
        raise TarjetaError(f"El motivo debe tener entre 1 y {MOTIVO_MAX} caracteres.")
    fila = {"id": str(uuid.uuid4()), "laburante_id": tarjeta_id, "motivo": motivo,
            "creado_en": _ahora(), "resuelto_en": None}
    return _una(client.table("laburantes_reportes").insert(fila).execute()) or fila


def _reportes_sin_resolver(client) -> list:
    filas = client.table("laburantes_reportes").select("*").execute().data or []
    return [r for r in filas if not r.get("resuelto_en")]


def listar_admin(client) -> list:
    """Todas las tarjetas (ocultas incluidas), nuevas primero. Solo para el panel de admin."""
    abiertos = {}
    for r in _reportes_sin_resolver(client):
        abiertos[r["laburante_id"]] = abiertos.get(r["laburante_id"], 0) + 1
    filas = client.table("laburantes").select("*").execute().data or []
    filas = sorted(filas, key=lambda f: f.get("creado_en") or "", reverse=True)
    return [{**{k: v for k, v in f.items() if k != "cv_ruta"},
             "reportes_abiertos": abiertos.get(f["id"], 0)} for f in filas]


def reportes_abiertos(client) -> list:
    tarjetas = {f["id"]: f for f in client.table("laburantes").select("*").execute().data or []}
    salida = []
    for r in _reportes_sin_resolver(client):
        t = tarjetas.get(r["laburante_id"]) or {}
        salida.append({**r, "nombre": t.get("nombre"), "zona": t.get("zona")})
    return sorted(salida, key=lambda r: r.get("creado_en") or "", reverse=True)


def resolver_reporte(client, reporte_id: str) -> dict:
    fila = _una(client.table("laburantes_reportes").update({"resuelto_en": _ahora()})
                .eq("id", reporte_id).execute())
    if not fila:
        raise TarjetaError("no_encontrada")
    return fila


def conteo_otros(tarjetas: list) -> list:
    """Los textos libres de "Otros" con cuántas tarjetas los usan, el más repetido primero."""
    cuenta = {}
    for t in tarjetas:
        texto = (t.get("otros_texto") or "").strip()
        if texto:
            cuenta[texto] = cuenta.get(texto, 0) + 1
    return sorted(cuenta.items(), key=lambda par: -par[1])
