"""El mensaje de WhatsApp del pedido lleva todo lo que interviene en la compra.

Ejecuta con node las funciones de landing.js que arman el texto.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
JS = (RAIZ / "web/static/landing.js").read_text(encoding="utf-8")


def _funcion(nombre):
    inicio = JS.index(f"function {nombre}(")
    return JS[inicio : JS.index("\n}", inicio) + 2]


def _correr(expresion):
    if not shutil.which("node"):
        pytest.skip("sin node")
    stubs = """
const catalogoListo = true;
const cotizacionActual = 1000;
const calcularDescuento = () => null;
const descuentoMailingAplicado = () => null;
const cargarRegaloPromo = () => null;
const totales = (c) => c.reduce((a, i) => ({usd: a.usd + i.usd * i.cantidad, pesos: a.pesos + i.pesos * i.cantidad}), {usd: 0, pesos: 0});
const preciosDe = (p) => p;
const preciosWhatsapp = (p, signo = "") => `${signo}USD ${p.usd} / ARS ${p.pesos}`;
"""
    codigo = stubs + _funcion("armarMensajeWhatsapp") + _funcion("sumarRegaloRemera")
    codigo += "\nconst carrito = [{nombre: 'Equipo', color: 'Black', cantidad: 1, usd: 100, pesos: 100000}];\n"
    codigo += f"process.stdout.write(JSON.stringify({expresion}));"
    salida = subprocess.run(["node", "-e", codigo], capture_output=True, text=True, check=True)
    return json.loads(salida.stdout)


def test_envio_con_cargo_figura_y_suma_al_total():
    mensaje = _correr("armarMensajeWhatsapp(carrito, '2027-01-02', {envioUsd: 3.21})")
    assert "- 🚚 Envío fuera de zona\n  USD 3.21 / ARS 3210" in mensaje
    assert "Total:\nUSD 103.21 / ARS 103210" in mensaje


def test_envio_a_coordinar_figura_sin_sumar():
    mensaje = _correr("armarMensajeWhatsapp(carrito, '2027-01-02', {envioACoordinar: true})")
    assert "- 🚚 Envío\n  A coordinar por WhatsApp" in mensaje
    assert "Total:\nUSD 100 / ARS 100000" in mensaje


def test_sin_envio_no_agrega_linea():
    assert "Envío" not in _correr("armarMensajeWhatsapp(carrito, '2027-01-02')")


def test_remera_de_regalo_va_en_el_detalle():
    mensaje = _correr("sumarRegaloRemera(armarMensajeWhatsapp(carrito, '2027-01-02'), 'L')")
    assert (
        "- 🎁 Remera The Tech Room Arg (talle L) — Regalo\n  Gratis\n\nEntrega solicitada: 2027-01-02"
        in mensaje
    )


def test_confirmar_abre_whatsapp_con_remera_y_envio():
    if not shutil.which("node"):
        pytest.skip("sin node")
    inicio = JS.index("async function confirmarPedidoCarrito(")
    confirmar = JS[inicio : JS.index("\n}", inicio) + 2]
    codigo = """
const catalogoListo = true, cotizacionActual = 1000, coordsDireccionEntregaActual = null;
let confirmandoPedido = false, ultimoResumenPedido = "", envioACoordinarPorWhatsapp = false;
let ofertaRemeraPendiente = null, abierto = "";
const calcularDescuento = () => null, descuentoMailingAplicado = () => null, cargarRegaloPromo = () => null;
const totales = (c) => c.reduce((a, i) => ({usd: a.usd + i.usd * i.cantidad, pesos: a.pesos + i.pesos * i.cantidad}), {usd: 0, pesos: 0});
const preciosDe = (p) => p, preciosWhatsapp = (p, s = "") => `${s}USD ${p.usd} / ARS ${p.pesos}`;
const elementos = {};
const document = {getElementById: (id) => elementos[id] ||= {value: id === "fecha-entrega" ? "2027-01-02" : "Calle 1", focus() {}}};
const mostrarResumenPedidoGuardado = () => { document.getElementById("btn-whatsapp-pedido").href = ultimoResumenPedido; };
const window = {open: (url) => { abierto = url; }, TTRARemeraGratis: async () => "L"};
const sessionStorage = {setItem() {}};
const confirmarCostoEnvio = async () => 3.21, confirmarEquipoElegido = async () => true;
const registrarPedidoEnClientes = async () => { ofertaRemeraPendiente = {}; return true; };
const borrarCheckoutPendiente = () => {}, vaciarCarrito = () => {}, borrarDescuentoMailing = () => {};
const borrarRegaloPromo = () => {}, registrarInteraccion = () => {}, abrirCarrito = mostrarResumenPedidoGuardado;
""" + _funcion("armarMensajeWhatsapp") + _funcion("sumarRegaloRemera") + confirmar + """
confirmarPedidoCarrito([{nombre: "Equipo", cantidad: 1, usd: 100, pesos: 100000}])
  .then(() => process.stdout.write(abierto));
"""
    mensaje = subprocess.run(["node", "-e", codigo], capture_output=True, text=True, check=True).stdout
    assert "- 🚚 Envío fuera de zona" in mensaje
    assert "Remera The Tech Room Arg (talle L) — Regalo" in mensaje
    assert "Total:\nUSD 103.21 / ARS 103210" in mensaje
    assert mensaje.endswith("Dirección de entrega: Calle 1")
