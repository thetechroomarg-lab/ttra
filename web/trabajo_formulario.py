"""Planilla de preguntas de la tarjeta del laburante.

Fuente única: el formulario del navegador se arma a partir de PREGUNTAS y el
servidor valida con las mismas definiciones. Módulo puro, sin I/O.
"""
import copy

SENSIBLE = "(opcional, se muestra en tu tarjeta)"


class PerfilInvalido(ValueError):
    pass


def _p(id, etiqueta, tipo, seccion, opciones=None, *, ayuda=None, max=None,
       obligatoria=False, sensible=False):
    return {
        "id": id, "etiqueta": etiqueta, "ayuda": ayuda, "tipo": tipo,
        "opciones": opciones, "max": max, "obligatoria": obligatoria,
        "sensible": sensible, "seccion": seccion,
    }


PREGUNTAS = [
    _p("jornada", "¿Qué jornada buscás?", "varias", "Disponibilidad",
       ["Tiempo completo", "Medio tiempo", "Por horas", "Fines de semana",
        "Changas o por trabajo"], ayuda="Podés elegir más de una.",
       obligatoria=True),
    _p("turnos", "¿En qué turnos podés trabajar?", "varias", "Disponibilidad",
       ["Mañana", "Tarde", "Noche", "Rotativos", "Cualquiera"],
       ayuda="Podés elegir más de uno.", obligatoria=True),
    _p("inicio", "¿Cuándo podés empezar?", "una", "Disponibilidad",
       ["Ahora mismo", "En 15 días", "En un mes", "A convenir"],
       obligatoria=True),
    _p("modalidad", "¿Qué modalidad preferís?", "una", "Disponibilidad",
       ["Presencial", "Remoto", "Híbrido", "Cualquiera"], obligatoria=True),
    _p("se_muda", "¿Te mudarías o trabajarías en otra ciudad?", "una",
       "Zona y movilidad", ["Sí", "No"]),
    _p("viaja", "¿Hasta dónde podés viajar por trabajo?", "una",
       "Zona y movilidad",
       ["No", "Dentro de mi ciudad", "Dentro de la provincia", "Todo el país"]),
    _p("movilidad", "¿Cómo te movés?", "varias", "Zona y movilidad",
       ["Auto propio", "Moto propia", "Bicicleta", "Transporte público",
        "A pie"], ayuda="Podés elegir más de una.", obligatoria=True),
    _p("carnet", "¿Tenés carnet de conducir?", "una", "Zona y movilidad",
       ["No tengo", "B (auto)", "A (moto)", "Profesional"]),
    _p("experiencia", "¿Cuántos años de experiencia tenés?", "una",
       "Sobre vos",
       ["Sin experiencia", "Menos de 1 año", "1 a 3 años", "3 a 5 años",
        "Más de 5 años"]),
    _p("estudios", "¿Qué nivel de estudios tenés?", "una", "Sobre vos",
       ["Primario", "Secundario", "Terciario", "Universitario",
        "Oficio con curso o certificado"]),
    _p("idiomas", "¿Qué idiomas hablás?", "texto", "Sobre vos", max=80,
       ayuda="Por ejemplo: inglés intermedio."),
    _p("hijos", f"¿Tenés hijos? {SENSIBLE}", "una", "Si querés contar más",
       ["Sin hijos", "1", "2", "3 o más"], sensible=True),
    _p("familia",
       f"¿Algo de tu situación familiar que influya en tus horarios? {SENSIBLE}",
       "texto", "Si querés contar más", max=120, sensible=True),
]

_POR_ID = {p["id"]: p for p in PREGUNTAS}


def preguntas() -> list[dict]:
    return copy.deepcopy(PREGUNTAS)


def _vacia(valor) -> bool:
    if valor is None:
        return True
    if isinstance(valor, str):
        return not valor.strip()
    if isinstance(valor, (list, tuple)):
        return len(valor) == 0
    return False


def _validar(p: dict, valor):
    pid, opciones = p["id"], p["opciones"]
    if p["tipo"] == "texto":
        if not isinstance(valor, str):
            raise PerfilInvalido(pid)
        texto = valor.strip()
        if len(texto) > p["max"]:
            raise PerfilInvalido(pid)
        return texto
    if p["tipo"] == "una":
        if not isinstance(valor, str) or valor not in opciones:
            raise PerfilInvalido(pid)
        return valor
    if not isinstance(valor, (list, tuple)):
        raise PerfilInvalido(pid)
    if any(not isinstance(v, str) for v in valor):
        raise PerfilInvalido(pid)
    if len(set(valor)) != len(valor) or any(v not in opciones for v in valor):
        raise PerfilInvalido(pid)
    return [o for o in opciones if o in valor]


def validar_perfil(respuestas: dict) -> dict:
    if respuestas is None:
        respuestas = {}
    if not isinstance(respuestas, dict):
        raise PerfilInvalido("respuestas")
    resultado = {}
    for p in PREGUNTAS:
        valor = respuestas.get(p["id"])
        if _vacia(valor):
            if p["obligatoria"]:
                raise PerfilInvalido(p["id"])
            continue
        resultado[p["id"]] = _validar(p, valor)
    return resultado
