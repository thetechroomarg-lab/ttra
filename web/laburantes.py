"""Tarjetas de la sección del laburante: validación de lo que carga cada persona."""
from urllib.parse import urlsplit

from web.cuentas import normalizar_celular
from web.trabajo_categorias import (
    CategoriaInvalida, es_tecnologia, linkedin_obligatorio, validar_ruta,
)
from web.trabajo_formulario import PerfilInvalido, validar_perfil

NOMBRE_MAX = 80
ZONA_MAX = 80
DESCRIPCION_MAX = 400
OTROS_TEXTO_MAX = 60
URL_MAX = 300
CV_MAX_BYTES = 5_000_000
PAGINA = 30


class TarjetaError(ValueError):
    pass


def validar_url_perfil(url: str, host: str) -> str:
    url = url.strip() if isinstance(url, str) else ""
    if not url or len(url) > URL_MAX:
        raise TarjetaError("El link no es válido.")
    # Los navegadores leen "\" como "/" y ven espacios o controles de otra
    # forma que urlsplit: ante cualquiera de esos, el host podría ser otro.
    if "\\" in url or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url):
        raise TarjetaError("El link no es válido.")
    try:
        partes = urlsplit(url)
        nombre = (partes.hostname or "").lower()
        puerto = partes.port
    except ValueError:
        raise TarjetaError("El link no es válido.")
    if "@" in partes.netloc or puerto is not None:
        raise TarjetaError("El link no es válido.")
    if partes.scheme != "https" or not (nombre == host or nombre.endswith("." + host)):
        raise TarjetaError(f"El link tiene que ser https y de {host}.")
    return url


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
    if linkedin is None and linkedin_obligatorio(grupo):
        raise TarjetaError("Falta completar: LinkedIn.")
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
