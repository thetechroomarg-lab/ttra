"""Árbol de categorías de la sección del laburante: grupo > rubro > especialidad.

El árbol vive en trabajo_categorias.json. "Otros" no está en el archivo: es
implícito en cada nivel y, al elegirlo, la persona escribe qué hace.
"""
import json
from pathlib import Path

ARBOL_PATH = Path(__file__).parent / "trabajo_categorias.json"

TECNOLOGIA = "Tecnología y software"
OTROS = "Otros"
GRUPOS_SIN_LINKEDIN = {"Oficios y construcción", "Hogar y servicios", "Gastronomía"}


class CategoriaInvalida(ValueError):
    pass


def cargar_arbol() -> list[dict]:
    grupos = json.loads(ARBOL_PATH.read_text(encoding="utf-8"))
    return grupos + [{"nombre": OTROS, "rubros": []}]


def es_tecnologia(grupo: str) -> bool:
    return grupo == TECNOLOGIA


def linkedin_obligatorio(grupo: str) -> bool:
    return grupo not in GRUPOS_SIN_LINKEDIN


def _texto_otros(otros_texto: str | None) -> str:
    texto = (otros_texto or "").strip()
    if not texto:
        raise CategoriaInvalida("Contanos qué hacés en 'Otros'.")
    return texto


def validar_ruta(grupo: str, rubro: str | None, especialidad: str | None,
                 otros_texto: str | None) -> tuple[str, str | None, str | None, str | None]:
    grupos = {g["nombre"]: g for g in cargar_arbol()}
    if grupo not in grupos:
        raise CategoriaInvalida("Esa categoría no existe.")
    if grupo == OTROS:
        return OTROS, None, None, _texto_otros(otros_texto)
    rubros = {r["nombre"]: r for r in grupos[grupo]["rubros"]}
    if rubro == OTROS:
        return grupo, OTROS, None, _texto_otros(otros_texto)
    if rubro not in rubros:
        raise CategoriaInvalida("Ese rubro no es de la categoría elegida.")
    if especialidad == OTROS:
        return grupo, rubro, OTROS, _texto_otros(otros_texto)
    if especialidad not in rubros[rubro]["especialidades"]:
        raise CategoriaInvalida("Esa especialidad no es del rubro elegido.")
    return grupo, rubro, especialidad, None
