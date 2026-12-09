"""Genera los instructivos PDF que van adjuntos al mail de pedido confirmado.

Uso (desde la raíz del repo):
    .venv/bin/python scripts/generar_instructivos.py            # genera los 4 PDF
    .venv/bin/python scripts/generar_instructivos.py --png      # además deja un PNG por página para revisar

Los PDF quedan en web/instructivos/ y se commitean: el server solo los lee
(web/instructivos.py), no necesita Chromium. Si cambia un texto, se edita acá y se vuelve a correr.

El diseño es el del mail de pedido (Classic oscuro): grafito, títulos pesados que cierran con un
punto coral, números en Geist Mono, acentos en Instrument Serif y el sticker "Hola, soy Vlad".
"""
import argparse
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

RAIZ = Path(__file__).resolve().parent.parent
FUENTES = RAIZ / "web" / "static" / "fonts"
SALIDA = RAIZ / "web" / "instructivos"
WHATSAPP = "https://wa.me/543512145217"

CSS = """
@font-face { font-family:'Geist'; src:url('FUENTES/geist-latin-wght.woff2') format('woff2'); font-weight:100 900; }
@font-face { font-family:'Geist Mono'; src:url('FUENTES/geist-mono-latin-wght.woff2') format('woff2'); font-weight:100 900; }
@font-face { font-family:'Instrument Serif'; src:url('FUENTES/instrument-serif-latin-400-italic.woff2') format('woff2'); font-style:italic; }
@font-face { font-family:'Instrument Serif'; src:url('FUENTES/instrument-serif-latin-400-normal.woff2') format('woff2'); font-style:normal; }
@font-face { font-family:'Caveat'; src:url('FUENTES/caveat-variable.ttf') format('truetype'); font-weight:400 700; }

:root {
  --fondo:#101010; --bg:#1a1a1a; --panel:#262626; --borde:#3a3a3a;
  --texto:#e6e6e6; --blanco:#ffffff; --tenue:#a8a8a8; --coral:#ff6b5e; --verde:#34d399;
  --crema:#f2f2f2; --tinta:#161616; --tinta-tenue:#555555;
  --sans:'Geist','Helvetica Neue',Helvetica,Arial,sans-serif;
  --mono:'Geist Mono',Menlo,Consolas,monospace;
  --serif:'Instrument Serif',Georgia,serif;
  --mano:'Caveat','Bradley Hand',cursive;
}
@page { size:210mm 297mm; margin:0; }
* { box-sizing:border-box; margin:0; padding:0; }
html, body { background:var(--fondo); -webkit-print-color-adjust:exact; print-color-adjust:exact; }
body { font-family:var(--sans); color:var(--texto); font-size:13.5px; line-height:1.5; }
b, strong { font-weight:650; color:var(--blanco); }
a { color:inherit; text-decoration:none; }

.hoja { width:210mm; height:297mm; background:var(--fondo); position:relative; overflow:hidden;
  display:flex; flex-direction:column; page-break-after:always; break-after:page; }
.hoja:last-child { page-break-after:auto; break-after:auto; }

.tope { display:flex; align-items:center; justify-content:space-between; padding:13mm 15mm 0; }
.logo { background:#000; padding:9px 11px 9px 9px; }
.logo p { font:900 13px/0.9 var(--sans); letter-spacing:-0.7px; color:var(--blanco); }
.logo i { font-style:normal; color:var(--coral); }
.etiqueta { font:600 10px/1 var(--mono); letter-spacing:2px; text-transform:uppercase; color:var(--tenue); text-align:right; }
.etiqueta b { display:block; margin-top:7px; font:700 14px/1 var(--mono); letter-spacing:0.5px; color:var(--blanco); }

.cuerpo { flex:1; padding:9mm 15mm 0; display:flex; flex-direction:column; gap:13px; min-height:0; }
.cuerpo > * { flex-shrink:0; }

.pie { margin:0 15mm 11mm; padding-top:10px; border-top:1px solid var(--borde); display:flex; justify-content:space-between;
  font:500 9.5px/1 var(--mono); letter-spacing:1px; text-transform:uppercase; color:#7a7a7a; }
.pie span:first-child { color:var(--tenue); }

/* Portada de cada instructivo */
.ojo { font:600 10.5px/1 var(--mono); letter-spacing:2px; text-transform:uppercase; color:var(--coral); }
h1 { font:800 50px/0.96 var(--sans); letter-spacing:-2.4px; color:var(--blanco); margin-top:14px; }
h1 .c, h2 .c { color:var(--coral); }
.sub { font:italic 400 25px/1.15 var(--serif); color:var(--texto); margin-top:14px; }
.lede { font-size:14px; line-height:1.55; color:var(--tenue); margin-top:8px; max-width:150mm; }
.cuerpo > div:first-child:has(h1) { margin-bottom:8px; }
.fichas { display:flex; flex-wrap:wrap; gap:7px; margin-top:16px; }
.ficha { border:1px solid var(--borde); background:var(--bg); border-radius:999px; padding:6px 12px;
  font:600 10px/1 var(--mono); letter-spacing:1.2px; text-transform:uppercase; color:var(--texto); }
.ficha i { font-style:normal; color:var(--coral); margin-right:6px; }

/* Encabezado de sección */
.kicker { font:600 10.5px/1 var(--mono); letter-spacing:2px; text-transform:uppercase; color:var(--coral); }
h2 { font:800 38px/1 var(--sans); letter-spacing:-1.6px; color:var(--blanco); margin-top:11px; }
.bajada { font-size:14px; color:var(--tenue); margin-top:7px; }

/* Pasos */
.pasos { list-style:none; background:var(--bg); border:1px solid var(--borde); border-radius:14px; }
.pasos li { display:flex; gap:15px; padding:10px 17px; align-items:flex-start; }
.pasos li + li { border-top:1px solid var(--borde); }
.n { flex:none; width:30px; height:30px; border-radius:9px; background:var(--panel); border:1px solid var(--borde);
  display:flex; align-items:center; justify-content:center; font:700 14px/1 var(--mono); color:var(--coral); margin-top:1px; }
.pasos p { font-size:13.5px; line-height:1.5; color:var(--tenue); }
.pasos p b { color:var(--blanco); font-weight:650; }
.pasos p em { font-style:normal; font-family:var(--mono); font-size:12px; color:var(--texto); background:var(--panel);
  border:1px solid var(--borde); border-radius:5px; padding:1px 5px; white-space:nowrap; }

/* Tarjeta crema (como la de entrega del mail) */
.crema { background:var(--crema); color:var(--tinta); border-radius:14px; padding:15px 19px; }
.crema .rot { font:600 10px/1 var(--mono); letter-spacing:2px; text-transform:uppercase; color:#c6283b; }
.crema ul { list-style:none; margin-top:10px; display:flex; flex-direction:column; gap:6px; }
.crema li { display:flex; gap:10px; font-size:13.5px; line-height:1.4; color:var(--tinta); }
.crema li::before { content:''; flex:none; width:7px; height:7px; border-radius:2px; background:#c6283b; margin-top:6px; }
.crema li b { color:var(--tinta); }

/* Avisos */
.avisos { display:grid; grid-template-columns:1fr 1fr; gap:11px; }
.avisos.uno { grid-template-columns:1fr; }
.aviso { background:var(--bg); border:1px solid var(--borde); border-left:3px solid var(--verde); border-radius:12px; padding:12px 15px; }
.aviso.ojo-aviso { border-left-color:var(--coral); }
.aviso .t { font:600 10px/1 var(--mono); letter-spacing:2px; text-transform:uppercase; color:var(--verde); }
.aviso.ojo-aviso .t { color:var(--coral); }
.aviso p { font-size:13px; line-height:1.5; color:var(--tenue); margin-top:7px; }

/* Cards en grilla (hábitos, tipos de electro) */
.grilla { display:grid; grid-template-columns:1fr 1fr; gap:11px; }
.card { background:var(--bg); border:1px solid var(--borde); border-radius:14px; padding:14px 17px; }
.card.ancha { grid-column:1 / -1; }
.card h3 { font:800 19px/1.05 var(--sans); letter-spacing:-0.6px; color:var(--blanco); }
.card h3 .c { color:var(--coral); }
.card .mono { font:600 10px/1 var(--mono); letter-spacing:2px; text-transform:uppercase; color:var(--coral); margin-bottom:9px; display:block; }
.card ul { list-style:none; margin-top:9px; display:flex; flex-direction:column; gap:6px; }
.card li { display:flex; gap:9px; font-size:13px; line-height:1.45; color:var(--tenue); }
.card li::before { content:''; flex:none; width:5px; height:5px; border-radius:50%; background:var(--coral); margin-top:7px; }
.card p { font-size:13px; line-height:1.5; color:var(--tenue); margin-top:7px; }

/* Tabla de equivalencias */
.tabla { background:var(--bg); border:1px solid var(--borde); border-radius:14px; overflow:hidden; }
.tabla .fila { display:grid; grid-template-columns:1fr 24px 1fr; gap:6px; align-items:center; padding:7px 17px; font-size:13px; }
.tabla .fila + .fila { border-top:1px solid var(--borde); }
.tabla .cab { background:var(--panel); font:600 10px/1 var(--mono); letter-spacing:2px; text-transform:uppercase; color:var(--tenue); padding:10px 17px; }
.tabla .fila span:first-child { color:var(--tenue); }
.tabla .fila span:last-child { color:var(--blanco); font-weight:600; }
.tabla .fila .fl { color:var(--coral); font-family:var(--mono); text-align:center; }
.tabla.dos .fila { grid-template-columns:150px 1fr; }
.tabla.dos .fila span:first-child { color:var(--blanco); font-weight:650; }
.tabla.dos .fila span:last-child { color:var(--tenue); font-weight:400; }

/* Firma */
.firma { display:flex; align-items:center; gap:18px; margin-top:auto; padding-bottom:6px; }
.sticker { flex:none; width:128px; border:1px solid #ff7770; border-radius:9px; border-bottom:8px solid #e9524f; background:#fffaf2; text-align:center; }
.sticker .h { background:#e9524f; border-radius:8px 8px 0 0; padding:7px 0; font:900 17px/1 var(--sans); letter-spacing:4px; color:#fffaf2; }
.sticker .s { font:500 14px/1 var(--mano); color:#ba3936; padding-top:8px; }
.sticker .v { font:700 38px/1 var(--mano); color:#272a35; padding-bottom:7px; }
.firma .t1 { font:italic 400 24px/1.15 var(--serif); color:var(--blanco); }
.firma .t2 { font-size:13px; color:var(--tenue); margin-top:5px; }
.firma .t2 b { color:var(--blanco); }
"""


def esc(texto):
    return texto.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ---------- piezas ----------

def pasos(lista):
    filas = "".join(f'<li><span class="n">{i}</span><p>{texto}</p></li>' for i, texto in enumerate(lista, 1))
    return f'<ol class="pasos">{filas}</ol>'


def seccion(kicker, titulo, bajada=""):
    extra = f'<p class="bajada">{bajada}</p>' if bajada else ""
    return f'<div><p class="kicker">{kicker}</p><h2>{titulo}<span class="c">.</span></h2>{extra}</div>'


def crema(rotulo, items):
    lis = "".join(f"<li><span>{x}</span></li>" for x in items)
    return f'<div class="crema"><p class="rot">{rotulo}</p><ul>{lis}</ul></div>'


def aviso(titulo, texto, ojo=False):
    clase = "aviso ojo-aviso" if ojo else "aviso"
    return f'<div class="{clase}"><p class="t">{titulo}</p><p>{texto}</p></div>'


def avisos(*items, uno=False):
    return f'<div class="avisos{" uno" if uno else ""}">{"".join(items)}</div>'


def card(titulo, bullets=None, texto="", mono="", ancha=False):
    lis = f'<ul>{"".join(f"<li><span>{b}</span></li>" for b in bullets)}</ul>' if bullets else ""
    txt = f"<p>{texto}</p>" if texto else ""
    etiqueta = f'<span class="mono">{mono}</span>' if mono else ""
    return f'<div class="card{" ancha" if ancha else ""}">{etiqueta}<h3>{titulo}</h3>{txt}{lis}</div>'


def grilla(*cards):
    return f'<div class="grilla">{"".join(cards)}</div>'


def tabla_flecha(cab_izq, cab_der, filas):
    f = "".join(f'<div class="fila"><span>{a}</span><span class="fl">→</span><span>{b}</span></div>' for a, b in filas)
    return (f'<div class="tabla"><div class="fila cab" style="grid-template-columns:1fr 24px 1fr">'
            f'<span>{cab_izq}</span><span></span><span>{cab_der}</span></div>{f}</div>')


def tabla_dos(filas):
    f = "".join(f'<div class="fila"><span>{a}</span><span>{b}</span></div>' for a, b in filas)
    return f'<div class="tabla dos">{f}</div>'


def firma(frase="Gracias por confiar en mí."):
    return (f'<a class="firma" href="{WHATSAPP}"><div class="sticker"><p class="h">HOLA</p><p class="s">soy</p><p class="v">Vlad</p></div>'
            f'<div><p class="t1">{frase}</p>'
            f'<p class="t2">Si algo no te sale, <b>escribime por WhatsApp</b> y lo resolvemos juntos.</p></div></a>')


def portada(titulo, sub, lede, fichas=()):
    chips = "".join(f'<span class="ficha"><i>●</i>{f}</span>' for f in fichas)
    return (f'<div><p class="ojo">●&nbsp;&nbsp;Instructivo</p><h1>{titulo}<span class="c">.</span></h1>'
            f'<p class="sub">{sub}</p><p class="lede">{lede}</p>'
            f'{f"<div class=fichas>{chips}</div>" if chips else ""}</div>')


def hoja(etiqueta, numero, total, contenido):
    logo = '<div class="logo"><p>THE<br>TECH<br>ROOM<br>ARG<i>.</i></p></div>'
    return (f'<section class="hoja"><header class="tope">{logo}'
            f'<div class="etiqueta">Instructivo<b>{etiqueta}</b></div></header>'
            f'<main class="cuerpo">{contenido}</main>'
            f'<footer class="pie"><span>thetechroomarg.com</span><span>{numero} / {total}</span></footer></section>')


# ---------- contenido ----------

def embalaje():
    return avisos(aviso(
        "Mientras dure la garantía",
        "Conservá el <b>embalaje original completo</b>: caja, interiores, accesorios, manuales y bolsas. "
        "Lo vas a necesitar para hacer valer la garantía.", ojo=True), uno=True)


def habitos(items):
    return pasos(items)


HABITOS_CELULAR = [
    "<b>Entre 20% y 80%.</b> Cuando puedas, no la lleves a los extremos: cargar siempre al 100% y vaciarla hasta 0% la desgasta más rápido.",
    "<b>Lejos del calor.</b> No lo dejes al sol ni en el auto. Si se calienta mientras carga, sacale la funda.",
    "<b>Cargador de calidad.</b> Usá el original o uno certificado. Un cable pelado o trucho puede dañar la batería.",
    "<b>Sistema al día.</b> Las actualizaciones mejoran cómo el equipo gestiona la energía.",
    "<b>Brillo automático</b> y cerrá lo que no usás. Activá el ahorro de batería cuando no llegues a un enchufe.",
    "<b>Si lo guardás semanas,</b> dejalo con cerca del 50% de carga y apagado."]


def doc_iphone():
    p1 = (portada("Pasá todo a tu iPhone nuevo", "Venís de un iPhone o de un Android: elegí tu camino.",
                  "Contactos, fotos, chats y apps en tu iPhone, sin perder nada. Al final, cómo cuidar la batería.",
                  ["iPhone → iPhone", "Android → iPhone", "Batería"])
          + seccion("Camino 1 · 20 a 60 minutos", "De iPhone a iPhone")
          + crema("Antes de empezar", [
              "Los dos iPhone con la <b>última versión de iOS</b> (Ajustes › General › Actualización de software).",
              "Los dos <b>enchufados</b>, uno al lado del otro, con Wi‑Fi y Bluetooth activados.",
              "Tu <b>Apple ID y contraseña</b> a mano."])
          + pasos([
              "<b>Prendé el iPhone nuevo y acercalo al viejo.</b> En el viejo aparece “Configurar nuevo iPhone”: tocá Continuar.",
              "<b>Escaneá la animación</b> del nuevo con la cámara del viejo y poné el código de bloqueo del viejo cuando te lo pida.",
              "<b>Elegí “Transferir desde iPhone”.</b> Es directo y el más rápido. También podés usar la copia de iCloud.",
              "<b>Dejalos juntos y enchufados</b> hasta que termine. Puede llevar de unos minutos a una hora.",
              "<b>Cuando veas todo en el nuevo,</b> borrá el viejo: <b>Ajustes › General › Transferir o restablecer iPhone › Borrar contenido y ajustes</b>."])
          + avisos(
              aviso("Tip", "Antes de empezar, hacé la copia de WhatsApp: <b>Ajustes › Chats › Copia de seguridad</b>."),
              aviso("Ojo", "Revisá Apple Pay: puede pedirte validar de nuevo tus tarjetas.", ojo=True)))

    p2 = (seccion("Camino 2 · 30 a 90 minutos", "De Android a iPhone", "Se hace con la app gratuita de Apple <b>Pasar a iOS</b> (Move to iOS).")
          + crema("Antes de empezar", [
              "El iPhone nuevo <b>sin configurar</b>: el traspaso se hace durante la configuración inicial.",
              "El Android con <b>Wi‑Fi activado</b>, y los dos enchufados.",
              "Si usás una app de doble factor (Google Authenticator u otra), <b>pasá esas cuentas primero</b>: no viajan solas."])
          + pasos([
              "<b>Instalá “Pasar a iOS”</b> en tu Android, desde Google Play.",
              "<b>Prendé el iPhone</b> y seguí la configuración hasta “Transferir apps y datos”. Tocá <em>Desde Android</em>.",
              "<b>Abrí la app en el Android</b>, aceptá los términos y tocá Continuar.",
              "<b>Escribí el código</b> de 6 o 10 dígitos que muestra el iPhone.",
              "<b>Conectate a la red Wi‑Fi temporal</b> del iPhone y elegí qué pasar: contactos, mensajes, fotos y videos, correo y calendarios.",
              "<b>Esperá a que el iPhone termine la barra</b>, aunque el Android diga que ya está. Recién ahí seguí la configuración."])
          + avisos(
              aviso("Tip", "Las apps no se copian: se bajan de nuevo desde la App Store, y el iPhone te sugiere las que ya usabas."),
              aviso("Ojo", "No borres el Android hasta ver fotos, contactos y chats en el iPhone.", ojo=True)))

    p3 = (seccion("Para tu iPhone", "Cuidá la batería", "Los hábitos que más alargan su vida útil.")
          + habitos(HABITOS_CELULAR)
          + card("Ajustes de tu iPhone", bullets=[
              "<b>Ajustes › Batería › Salud de la batería</b>: ves cuánta capacidad conserva.",
              "Activá <b>Carga optimizada</b>.",
              "En iPhone 15 o posterior: <b>Ajustes › Batería › Carga › Límite de carga</b>, para frenar en 80%."], mono="Ajustes")
          + embalaje() + firma())
    return [p1, p2, p3]


def doc_android():
    p1 = (portada("Pasá todo a tu Android nuevo", "Venís de otro Android o de un iPhone: elegí tu camino.",
                  "Contactos, fotos, chats y apps en tu equipo nuevo, sin perder nada. Al final, cómo cuidar la batería.",
                  ["Android → Android", "iPhone → Android", "Batería"])
          + seccion("Camino 1 · 20 a 60 minutos", "De Android a Android")
          + crema("Antes de empezar", [
              "En el viejo: <b>Ajustes › Google › Copia de seguridad › Hacer copia ahora</b>.",
              "Los dos <b>enchufados</b>, uno al lado del otro, con Wi‑Fi activado.",
              "Tu <b>cuenta de Google y su contraseña</b>, y el bloqueo de pantalla del viejo."])
          + pasos([
              "<b>Prendé el Android nuevo</b> y seguí la configuración hasta “Copiar apps y datos”.",
              "<b>Elegí copiar desde un teléfono Android.</b> Con un cable USB entre los dos es más rápido; sin cable, seguí las indicaciones de las pantallas.",
              "<b>Confirmá la conexión en el viejo</b> cuando te lo pida y poné su bloqueo de pantalla.",
              "<b>Iniciá sesión con tu cuenta de Google</b> y elegí qué copiar: apps, contactos, fotos, mensajes y calendario.",
              "<b>Terminá la configuración.</b> Las apps pueden seguir bajándose un rato en segundo plano."])
          + avisos(
              aviso("Tip", "Si los dos son Samsung, usá <b>Smart Switch</b>: es la app de Samsung para pasar todo, con cable o sin cable."),
              aviso("WhatsApp", "Hacé la copia antes: <b>Ajustes › Chats › Copia de seguridad</b>. En el nuevo, verificá tu número y tocá Restaurar.")))

    p2 = (seccion("Camino 2 · 30 a 90 minutos", "De iPhone a Android", "Un paso antes de empezar evita que dejes de recibir mensajes.")
          + crema("Antes de sacar la SIM, en el iPhone", [
              "<b>Ajustes › Mensajes</b>: apagá iMessage.",
              "<b>Ajustes › FaceTime</b>: apagalo.",
              "Si no, los mensajes de otros iPhone pueden seguir yendo al equipo viejo.",
              "Los dos equipos, <b>enchufados</b>."])
          + pasos([
              "<b>Prendé el Android nuevo</b> y seguí la configuración hasta “Copiar apps y datos”. En Samsung se llama <em>Smart Switch</em>.",
              "<b>Elegí que vas a copiar desde un iPhone.</b> Conectá los dos con cable (es lo más rápido) o iniciá sesión con tu cuenta de iCloud.",
              "<b>En el iPhone, tocá “Confiar”</b> y poné tu código de bloqueo.",
              "<b>Elegí qué copiar:</b> contactos, calendarios, fotos y videos.",
              "<b>WhatsApp:</b> si el equipo te ofrece pasarlo, hacelo en esta misma configuración inicial.",
              "<b>Al terminar</b>, bajá tus apps desde Play Store e iniciá sesión en cada una."])
          + avisos(aviso("Qué no se pasa", "Los chats de iMessage, las apps y compras de la App Store, y los datos de un Apple Watch.", ojo=True), uno=True))

    p3 = (seccion("Para tu Android", "Cuidá la batería", "Los hábitos que más alargan su vida útil.")
          + habitos(HABITOS_CELULAR)
          + card("Ajustes de tu Android", bullets=[
              "Entrá a <b>Ajustes › Batería</b> y buscá “Protección de batería”, “Carga optimizada” o “Carga adaptable” (el nombre cambia según la marca).",
              "En Samsung, <b>Protección de batería</b> frena la carga en 85%.",
              "Activá el <b>ahorro de batería</b> cuando no llegues a un enchufe."], mono="Ajustes")
          + embalaje() + firma())
    return [p1, p2, p3]


def doc_notebook():
    p1 = (portada("Todo para tu notebook nueva", "Batería y cómo pasar tus datos.",
                  "Cuidá la batería desde el primer día. Después, cómo pasar tus archivos desde otra notebook o desde una MacBook.",
                  ["Batería", "Notebook → notebook", "MacBook → Windows"])
          + seccion("Lo que más importa", "Cinco reglas de oro")
          + pasos([
              "<b>No la dejes llegar a 0%.</b> Enchufala cuando baje del 20%: vaciarla seguido la desgasta.",
              "<b>Si vive enchufada, limitá la carga al 80%.</b> Estar al 100% todo el día la castiga (en la próxima hoja, cómo).",
              "<b>Que respire.</b> No la uses sobre la cama, un almohadón o el sillón: tapan la ventilación. Y nunca al sol ni en el auto.",
              "<b>Cargador correcto.</b> El original, o uno certificado de la misma potencia.",
              "<b>Si la guardás semanas,</b> apagada y con cerca del 50% de carga."])
          + seccion("En Windows", "Configurala en 2 minutos")
          + pasos([
              "Abrí <b>Inicio › Configuración › Sistema › Energía y batería</b>.",
              "<b>Modo de energía:</b> “Equilibrado” para el día a día; “Mejor eficiencia energética” si querés más autonomía.",
              "Activá <b>Ahorro de batería</b> y elegí que se prenda solo al llegar al 20%.",
              "Poné <b>“Apagar pantalla después de”</b> en 3 a 5 minutos con batería."]))

    p2 = (seccion("Límite de carga", "Frená la carga en 80%", "Lo da cada fabricante en su propia app, instalada o descargable gratis.")
          + tabla_dos([
              ("Lenovo", "App <b>Lenovo Vantage</b> › Modo de conservación"),
              ("ASUS", "App <b>MyASUS</b> › Cuidado de la batería"),
              ("Acer", "App <b>Acer Care Center</b> › Límite de carga"),
              ("Dell", "App <b>Dell Power Manager</b> › Configuración de batería"),
              ("Otras marcas", "Buscá “límite de carga” o “cuidado de batería” en su app oficial o en el BIOS")])
          + seccion("Salud de la batería", "Mirá cómo está la tuya")
          + pasos([
              "Click derecho en Inicio y abrí <b>Terminal</b> (o Símbolo del sistema).",
              "Escribí <em>powercfg /batteryreport</em> y Enter.",
              "Abrí el archivo <b>battery-report.html</b> que se guarda en tu carpeta de usuario.",
              "Compará <b>Capacidad de diseño</b> con <b>Capacidad de carga completa</b>: cuanto más parecidas, mejor está."])
          + avisos(aviso("Si es una notebook gamer", "Para jugar, <b>enchufala siempre</b>: con batería baja el rendimiento. Usá la batería para tareas livianas."), uno=True))

    p3 = (seccion("Camino 1 · desde otra notebook", "De notebook a notebook", "Las dos con Windows. Lo más cómodo es que tus archivos viajen por la nube.")
          + pasos([
              "<b>En la vieja, activá la copia de Windows:</b> <em>Configuración › Cuentas › Copia de seguridad de Windows</em>. Sube Escritorio, Documentos e Imágenes a tu cuenta de Microsoft (OneDrive).",
              "<b>En la nueva</b>, al configurar Windows iniciá sesión con la <b>misma cuenta de Microsoft</b> y elegí restaurar desde la copia.",
              "<b>Sin nube:</b> copiá tus carpetas (Escritorio, Documentos, Imágenes, Descargas, Videos y Música) a un disco externo o pendrive, y pasalas a la nueva.",
              "<b>Navegador:</b> iniciá sesión con tu cuenta de Chrome o Edge en la nueva y se sincronizan favoritos y contraseñas.",
              "<b>Programas:</b> no se copian. Mirá la lista en <em>Configuración › Aplicaciones › Aplicaciones instaladas</em> y reinstalalos. Office, Adobe y similares: iniciá sesión con tu cuenta.",
              "<b>Antes de vender o regalar la vieja:</b> <em>Configuración › Sistema › Recuperación › Restablecer este equipo › Quitar todo</em>."])
          + avisos(aviso("Ojo", "No borres la vieja hasta abrir tus archivos importantes en la nueva.", ojo=True), uno=True))

    p4 = (seccion("Camino 2 · desde una Mac", "De MacBook a Windows", "No hay un asistente oficial: se pasan los datos por la nube o con un disco.")
          + pasos([
              "<b>Archivos:</b> copialos a un disco externo o pendrive formateado en <b>exFAT</b> (Windows no lee el formato de Mac), o subilos a Google Drive, OneDrive o iCloud.",
              "<b>Fotos:</b> entrá a icloud.com › Fotos, elegí y descargá. O instalá <b>iCloud para Windows</b> (Microsoft Store) y se sincronizan solas.",
              "<b>Contactos:</b> en la app Contactos de la Mac, <em>Archivo › Exportar › Exportar vCard</em>. Importá ese archivo en tu cuenta de Google o de Microsoft.",
              "<b>Contraseñas y favoritos:</b> con Chrome o Edge sincronizados con tu cuenta se pasan solos. Si usás el llavero de iCloud, usá iCloud para Windows.",
              "<b>Documentos de Pages, Numbers o Keynote:</b> en la Mac, <em>Archivo › Exportar a</em> Word, Excel o PowerPoint, antes de borrar nada.",
              "<b>Cuando tengas todo en la nueva,</b> cerrá sesión de iCloud en la Mac antes de venderla o regalarla."])
          + embalaje() + firma())
    return [p1, p2, p3, p4]


def doc_macbook():
    p1 = (portada("Todo para tu MacBook nueva", "Pasá tus datos y cuidá la batería.",
                  "Tus archivos, apps y ajustes en la Mac nueva, con la herramienta oficial de Apple. En la segunda hoja, el camino desde Windows; en la tercera, la batería.",
                  ["Mac → Mac", "Windows → Mac", "Batería"])
          + seccion("Camino 1 · desde otra Mac", "De Mac a Mac")
          + crema("Antes de empezar", [
              "Las dos con <b>macOS actualizado</b> y <b>enchufadas</b>.",
              "En la <b>misma red Wi‑Fi</b>. Con cable Thunderbolt o Ethernet es bastante más rápido.",
              "Tu <b>Apple ID</b> a mano."])
          + pasos([
              "<b>Prendé la MacBook nueva</b> y seguí la configuración hasta “Transferir datos a esta Mac”. Si ya la configuraste: <em>Aplicaciones › Utilidades › Asistente de Migración</em>.",
              "<b>Elegí “Desde una Mac”</b> (o desde una copia de Time Machine).",
              "<b>En la Mac vieja</b> abrí el <b>Asistente de Migración</b> y elegí “A otra Mac”.",
              "<b>Controlá que el código</b> que aparece sea el mismo en las dos pantallas.",
              "<b>Elegí qué pasar:</b> apps, usuarios, documentos y ajustes. Y esperá: con Wi‑Fi puede llevar horas, así que dejalas enchufadas.",
              "<b>Iniciá sesión con tu Apple ID.</b> Fotos, contraseñas y archivos de iCloud se sincronizan solos."])
          + avisos(aviso("Antes de vender o regalar la vieja",
                         "Cerrá sesión de iCloud y de Mensajes, desactivá licencias (Adobe, Office) y borrala en "
                         "<b>Ajustes del Sistema › General › Transferir o restablecer › Borrar contenido y ajustes</b>.", ojo=True), uno=True))

    p2 = (seccion("Camino 2 · desde Windows", "De Windows a Mac", "Dos formas. La A es la más simple; la B copia también contactos, calendarios y mail.")
          + card("A · Con la nube o un pendrive", bullets=[
              "Subí tus archivos a <b>Google Drive, OneDrive o iCloud</b>, o copialos a un pendrive o disco externo.",
              "Si usás pendrive, formatealo en <b>exFAT</b>: la Mac lee NTFS pero no puede escribir en él.",
              "En la Mac, bajalos a Documentos, Escritorio o Fotos. Instalá tu navegador e iniciá sesión: favoritos y contraseñas se sincronizan."],
                 mono="Opción simple")
          + card("B · Asistente de Migración de Windows", bullets=[
              "En la PC, descargá <b>Windows Migration Assistant</b> de la página de soporte de Apple (buscá “Transferir de una PC a una Mac con el Asistente de Migración”) e instalalo.",
              "En la Mac: <b>Aplicaciones › Utilidades › Asistente de Migración › Desde una PC con Windows</b>. Te muestra un código.",
              "En la PC abrí el asistente, con las dos en la misma red, y escribí ese código. Elegí qué copiar y esperá."],
                 mono="Opción completa")
          + seccion("Primeros días", "Atajos que vas a usar")
          + tabla_flecha("En Windows", "En Mac", [
              ("Ctrl + C / V (copiar y pegar)", "⌘ Cmd + C / V"),
              ("Alt + Tab (cambiar de app)", "⌘ Cmd + Tab"),
              ("Win + Shift + S (captura)", "⌘ Cmd + Shift + 4"),
              ("Clic derecho", "Clic con dos dedos"),
              ("Buscar en el equipo", "⌘ Cmd + Espacio (Spotlight)"),
              ("Cerrar un programa trabado", "⌘ Cmd + Opción + Esc")]))

    p3 = (seccion("Para tu MacBook", "Cuidá la batería", "Los hábitos que más alargan su vida útil.")
          + pasos([
              "<b>Enchufala cuando baje del 20%.</b> Vaciarla seguido la desgasta.",
              "<b>Activá la Carga optimizada.</b> <em>Ajustes del Sistema › Batería › Salud de la batería (ⓘ)</em>. Aprende tu rutina y evita mantenerla al 100% de más.",
              "<b>Que respire.</b> No la uses sobre la cama o un almohadón, y nunca al sol ni en el auto.",
              "<b>Cargador correcto.</b> El original de tu MacBook, o uno certificado de la misma potencia.",
              "<b>Si la guardás semanas,</b> apagada y con cerca del 50% de carga."])
          + card("Mirá cómo está la tuya", bullets=[
              "<b>Ajustes del Sistema › Batería › Salud de la batería (ⓘ)</b>: te dice si el estado es Normal o si conviene un servicio.",
              "Para ver los ciclos de carga: menú Apple › <b>Acerca de esta Mac › Más información › Informe del sistema › Alimentación</b>.",
              "Con la batería baja, activá el <b>Modo de bajo consumo</b> en Ajustes del Sistema › Batería."], mono="Salud")
          + embalaje() + firma())
    return [p1, p2, p3]


def doc_electro():
    p1 = (portada("Sacale el jugo a tu electro", "Reglas simples para que dure y rinda.",
                  "Consejos generales que valen para casi cualquier electrodoméstico. Ante la duda con tu modelo, el manual del fabricante manda.",
                  ["Reglas generales", "Por tipo de equipo"])
          + seccion("Siempre", "Ocho reglas básicas")
          + pasos([
              "<b>Leé el manual</b> antes del primer uso: potencia, capacidad y qué no hacer.",
              "<b>Los equipos de mucha potencia</b> (freidoras, pavas, hornos) enchufalos directo a la pared, no a alargues finos.",
              "<b>Limpialo después de cada uso</b>, con el equipo apagado, desenchufado y frío.",
              "<b>Nunca sumerjas la base ni el cable.</b> Lavá solo las piezas que el manual dice que se pueden lavar.",
              "<b>No lo uses vacío:</b> pavas y cafeteras sin agua se queman.",
              "<b>Dejalo ventilar:</b> no lo tapes ni lo pegues a la pared o bajo una alacena mientras calienta.",
              "<b>Descalcificá</b> los que usan agua, más seguido si tu agua es dura, como indique el manual.",
              "<b>Guardá la caja y el recibo.</b> Los vas a necesitar si algo falla."])
          + embalaje())

    p2 = (seccion("Según tu equipo", "Consejos por tipo", "Cada uno con lo esencial. Siempre con el manual a mano.")
          + grilla(
              card("Cafeteras", bullets=["Usá agua limpia y cambiala todos los días.", "Vaciá y enjuagá el depósito y la bandeja de goteo.", "Descalcificá cada tanto, con el programa que indique el manual."], mono="Café"),
              card("Freidoras de aire", bullets=["No la llenes de más: el aire tiene que circular.", "Lavá la cesta con agua tibia y detergente, sin esponjas de metal.", "No pongas papel suelto que pueda volar hacia la resistencia."], mono="Cocina"),
              card("Robots aspiradores", bullets=["Vaciá el depósito después de cada uso.", "Sacale los pelos al cepillo y limpiá los sensores con un paño seco.", "Antes de arrancar, levantá cables y medias del piso."], mono="Limpieza"),
              card("Robots limpiapiscinas", bullets=["Sacalo del agua después de cada uso y enjuagalo con agua limpia.", "Limpiá el filtro y no lo dejes al sol.", "No lo hagas funcionar fuera del agua."], mono="Pileta"),
              card("Pavas y hervidores", bullets=["No pases la marca de nivel máximo.", "No hiervas en seco.", "Descalcificá seguido."], mono="Cocina"),
              card("Ollas y sartenes", bullets=["Usá utensilios de madera o silicona.", "Dejalas enfriar antes de lavarlas.", "Fuego medio: el fuego fuerte las daña."], mono="Cocina"),
              card("Heladeras térmicas", bullets=["Lavalas con agua y jabón neutro y secalas bien.", "Guardalas abiertas para que no tomen olor."], mono="Viaje", ancha=True))
          + firma())
    return [p1, p2]


def doc_general():
    p1 = (portada("Cuidá lo que compraste", "Buen uso, líquidos y electricidad.",
                  "Lo básico para que tu equipo dure: sin sustos, sin roturas y sin perder la garantía.",
                  ["Líquidos", "Electricidad", "Calor y golpes", "Limpieza"])
          + seccion("Lo que más equipos rompe", "Cuidado con los líquidos")
          + grilla(
              card("Lejos de la mesa", bullets=["Nada de tazas, mate ni botellas al lado.", "No lo cargues en el baño ni en la cocina.", "Cuidado con la lluvia y el sudor en la calle."], mono="Prevención"),
              card("“Resistente al agua” tiene límites", texto="La resistencia es a agua dulce, no es permanente y baja con golpes y el uso. No cubre mar, pileta, jabón ni bebidas.", mono="Ojo"))
          + pasos([
              "<b>Si se moja, apagalo</b> y desenchufalo enseguida.",
              "<b>Secá por fuera</b> con un paño suave. No uses secador, aire comprimido ni arroz.",
              "<b>No lo cargues ni lo prendas</b> hasta que esté bien seco. Si después no anda como siempre, escribime."])
          + avisos(aviso("La garantía no cubre líquidos", "Los daños por líquidos, igual que los golpes y el mal uso, quedan fuera de la garantía.", ojo=True), uno=True)
          + seccion("Cuidado con la electricidad", "Sobrecargas y cortes")
          + pasos([
              "<b>Enchufalo a una toma en buen estado.</b> Evitá alargues y zapatillas de mala calidad, y no cuelgues muchos equipos de uno solo.",
              "<b>Usá zapatilla con protección contra picos de tensión</b> para lo que más te importa."]))

    p2 = (seccion("Más cuidados", "Para que dure", "")
          + grilla(
              card("En tormentas y cortes", bullets=["Desenchufá el equipo y su cargador durante una tormenta eléctrica.", "Cuando vuelve la luz, esperá unos minutos antes de enchufar."], mono="Electricidad"),
              card("Cargador y cable", bullets=["Original o certificado, con la potencia correcta.", "Sin cables pelados, doblados ni apretados.", "Nunca cargues bajo la almohada ni tapado."], mono="Electricidad"),
              card("Calor", bullets=["No lo dejes al sol, en el auto ni cerca de una estufa.", "No tapes las rejillas de ventilación."], mono="Temperatura"),
              card("Golpes", bullets=["Usá funda y protector de pantalla.", "Llevalo en un bolso con interior acolchado, no suelto con llaves."], mono="Protección"),
              card("Limpieza", bullets=["Apagado y desenchufado.", "Paño de microfibra apenas húmedo; no rocíes líquido directo sobre el equipo.", "Sin lavandina, limpiavidrios ni solventes."], mono="Mantenimiento"),
              card("Puertos y conectores", bullets=["No fuerces el cable: si no entra, revisá el sentido o que el puerto no tenga suciedad.", "Si hay polvo, un cepillo seco y suave; nada metálico."], mono="Mantenimiento"))
          + avisos(aviso("Si algo anda raro", "Si se calienta de más, huele a quemado o la batería se hincha, <b>dejá de usarlo, desenchufalo y no lo abras</b>. Escribime.", ojo=True), uno=True)
          + embalaje() + firma())
    return [p1, p2]


DOCUMENTOS = {
    "iphone": ("iPhone", doc_iphone),
    "android": ("Android", doc_android),
    "notebook": ("Notebook", doc_notebook),
    "macbook": ("MacBook", doc_macbook),
    "electro": ("Electro", doc_electro),
    "general": ("Buen uso", doc_general),
}


def html_documento(slug):
    etiqueta, fabrica = DOCUMENTOS[slug]
    paginas = fabrica()
    hojas = "".join(hoja(etiqueta, i, len(paginas), p) for i, p in enumerate(paginas, 1))
    css = CSS.replace("FUENTES", FUENTES.as_uri())
    return f'<!doctype html><html lang="es"><head><meta charset="utf-8"><title>{etiqueta}</title><style>{css}</style></head><body>{hojas}</body></html>'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--png", action="store_true", help="deja un PNG por página en el scratchpad para revisar")
    ap.add_argument("--solo", help="generar solo este instructivo")
    args = ap.parse_args()
    SALIDA.mkdir(exist_ok=True)
    errores = []
    with sync_playwright() as p:
        navegador = p.chromium.launch()
        for slug in DOCUMENTOS:
            if args.solo and slug != args.solo:
                continue
            fuente = SALIDA / f"_{slug}.html"
            fuente.write_text(html_documento(slug), encoding="utf-8")
            pagina = navegador.new_page(viewport={"width": 794, "height": 1123})
            pagina.goto(fuente.as_uri())
            pagina.evaluate("document.fonts.ready")
            pagina.wait_for_timeout(300)
            # Cada hoja es de alto fijo: si el contenido se pasa, queda cortado. Se frena el build.
            desbordes = pagina.evaluate("""() => [...document.querySelectorAll('.hoja')].map((h, i) => {
                const c = h.querySelector('.cuerpo'); return [i + 1, c.scrollHeight - c.clientHeight]; }).filter(x => x[1] > 0)""")
            for numero, px in desbordes:
                errores.append(f"{slug}: la hoja {numero} se pasa {px}px")
            destino = SALIDA / f"{slug}.pdf"
            pagina.pdf(path=str(destino), width="210mm", height="297mm", print_background=True, prefer_css_page_size=True)
            print(f"{destino.relative_to(RAIZ)}  {destino.stat().st_size // 1024} KB")
            if args.png:
                for i, h in enumerate(pagina.query_selector_all(".hoja"), 1):
                    h.screenshot(path=f"/tmp/instructivo-{slug}-{i}.png")
            fuente.unlink()
            pagina.close()
        navegador.close()
    if errores:
        print("\n".join(errores), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
