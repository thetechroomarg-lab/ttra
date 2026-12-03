"""Plantilla común para los mails automáticos "de texto": reseña, contraseña nueva,
descuento por lo que miró, mailing manual, avisos internos.

Reusa las piezas de mail_pedido.py (Classic oscuro, títulos pesados con punto coral,
botón coral con ↗, sticker "Hola, soy Vlad") para que todos los mails se vean como la web.
"""
import html

from .mail_pedido import (
    URL_SITIO, _BLANCO, _CORAL, _MONO, _SANS, _SERIF, _TENUE, _TEXTO,
    _bloque, _boton, _documento, _etiqueta, _logo, _pie, _sticker, _tabla,
)

__all__ = ["URL_SITIO", "html_mensaje", "parrafo", "bloque_html"]


def parrafo(texto_html):
    """Un párrafo del cuerpo; `texto_html` ya viene escapado por quien llama."""
    return f'<p style="margin:0 0 14px;font:400 16px/1.6 {_SANS};color:{_TENUE}">{texto_html}</p>'


def bloque_html(contenido, padding_top=14):
    """Franja con márgenes laterales para armar bloques propios (cards, listas)."""
    return _bloque(contenido, padding_top=padding_top)


def _encabezado(etiqueta):
    fila = (f'<tr><td valign="middle">{_logo()}</td>'
            f'<td valign="middle" align="right">{_etiqueta(html.escape(etiqueta))}</td></tr>')
    return f'<tr><td class="px" style="padding:24px 32px;border-bottom:1px solid #3a3a3a">{_tabla(fila)}</td></tr>'


def html_mensaje(etiqueta, titulo, saludo="", cuerpo_html="", boton=None, bloques_extra="",
                 cierre="Cualquier duda, respondé este mail y lo vemos.", motivo="te escribí desde la web",
                 preheader="", url_sitio=URL_SITIO, con_sticker=True):
    """`cuerpo_html` y `bloques_extra` van sin escapar (los arma quien llama con html.escape).
    `boton` = (url, texto) o None."""
    url_sitio = (url_sitio or URL_SITIO).rstrip("/")
    hero = (
        f'<p style="margin:0 0 22px;font:600 11px/1 {_MONO};letter-spacing:2px;text-transform:uppercase;color:{_CORAL}">'
        f'&#9679;&nbsp;&nbsp;{html.escape(etiqueta)}</p>'
        f'<p class="titulo" style="margin:0;font:800 46px/1 {_SANS};letter-spacing:-2px;color:{_BLANCO}">'
        f'{html.escape(titulo)}<span style="color:{_CORAL}">.</span></p>'
        + (f'<p style="margin:24px 0 0;font:italic 27px/1.15 {_SERIF};color:{_TEXTO}">{saludo}</p>' if saludo else "")
    )
    partes = [_encabezado(etiqueta), _bloque(hero, padding_top=44)]
    if cuerpo_html:
        partes.append(_bloque(cuerpo_html, padding_top=14))
    if bloques_extra:
        partes.append(bloques_extra)
    if boton:
        partes.append(_boton(boton[0], boton[1]))
    partes.append(_sticker(cierre) if con_sticker else "")
    partes.append(_pie(url_sitio, motivo, ""))
    return _documento(titulo, preheader or titulo, "".join(partes))
