"""Panel de admin de la bolsa de trabajo (/admin/trabajo)."""
import html

from web.ui_helpers import _CADETE_ESTILO, _CADETE_PWA_HEAD

_ESTILO = """<style>
  .tr-seccion { margin:0 0 28px; }
  .tr-tarjeta { border:1px solid var(--op-border); background:var(--op-surface-2); border-radius:var(--op-r-md); padding:14px 16px; margin:0 0 10px; }
  .tr-tarjeta h3 { margin:0; font-size:var(--op-fs-title); color:var(--op-text); }
  .tr-datos { margin:4px 0 0; color:var(--op-text-dim); font-size:var(--op-fs-small); line-height:1.6; overflow-wrap:anywhere; }
  .tr-acciones { display:flex; gap:8px; flex-wrap:wrap; margin-top:10px; }
  .tr-acciones button, .tr-modal-acciones button { border:1px solid var(--op-border-strong); border-radius:var(--op-r-sm); background:var(--op-surface-3); color:var(--op-text); cursor:pointer; font:inherit; font-weight:700; min-height:42px; padding:0 14px; }
  .tr-borrar, .tr-ok { background:#b3261e !important; border-color:#b3261e !important; color:#fff !important; }
  .tr-modal { position:fixed; inset:0; z-index:30; display:flex; align-items:center; justify-content:center; padding:20px; background:rgba(0,0,0,.7); -webkit-backdrop-filter:blur(6px); backdrop-filter:blur(6px); }
  .tr-modal[hidden] { display:none; }
  .tr-modal-contenido { width:min(440px,100%); background:var(--op-surface); border:1px solid var(--op-border-strong); border-radius:var(--op-r-md); padding:20px; box-sizing:border-box; }
  .tr-modal-contenido h2 { margin:0 0 12px; color:var(--op-text); font-size:var(--op-fs-title); }
  .tr-modal-contenido p { color:var(--op-text-dim); line-height:1.5; }
  .tr-modal-acciones { display:flex; gap:8px; justify-content:flex-end; }
</style>"""

_SCRIPT = """<script>
(function () {
  var aviso = document.getElementById("aviso");
  var modal = document.getElementById("tr-modal");
  var pendiente = null;
  async function enviar(url) {
    var r = await fetch(url, {method: "POST"});
    if (!r.ok) { aviso.textContent = "No se pudo guardar el cambio."; return false; }
    location.reload();
    return true;
  }
  document.querySelectorAll("[data-accion]").forEach(function (b) {
    b.addEventListener("click", function () {
      var id = encodeURIComponent(b.dataset.id);
      if (b.dataset.accion === "borrar") { pendiente = "/admin/trabajo/" + id + "/borrar"; modal.hidden = false; return; }
      b.disabled = true;
      var url = b.dataset.accion === "resolver" ? "/admin/trabajo/reportes/" + id + "/resolver"
                                                : "/admin/trabajo/" + id + "/" + b.dataset.accion;
      enviar(url).then(function (ok) { if (!ok) b.disabled = false; });
    });
  });
  document.getElementById("tr-cancelar").addEventListener("click", function () { pendiente = null; modal.hidden = true; });
  document.getElementById("tr-aceptar").addEventListener("click", function () { if (pendiente) enviar(pendiente); });
})();
</script>"""


def _e(valor) -> str:
    return html.escape(str(valor if valor is not None else ""))


def _tarjeta(t: dict) -> str:
    estado = t.get("estado")
    if estado == "oculta":
        quien = f" por {_e(t['ocultada_por'])}" if t.get("ocultada_por") else ""
        etiqueta = f"Oculta{quien}"
        boton = f'<button type="button" data-id="{_e(t.get("id"))}" data-accion="mostrar">Mostrar</button>'
    else:
        etiqueta = "Publicada"
        boton = f'<button type="button" data-id="{_e(t.get("id"))}" data-accion="ocultar">Ocultar</button>'
    categoria = " · ".join(_e(x) for x in (t.get("rubro"), t.get("especialidad")) if x)
    enlaces = " · ".join(_e(x) for x in (t.get("linkedin"), t.get("github")) if x)
    lineas = [f'{categoria}' if categoria else "", _e(t.get("zona")), _e(t.get("descripcion")), enlaces]
    cuerpo = "<br>".join(x for x in lineas if x)
    return (f'<article class="tr-tarjeta"><h3>{_e(t.get("nombre"))}</h3>'
            f'<p class="tr-datos">{etiqueta} · Reportes abiertos: {int(t.get("reportes_abiertos") or 0)}'
            f'{"<br>" + cuerpo if cuerpo else ""}</p>'
            f'<div class="tr-acciones">{boton}'
            f'<button type="button" class="tr-borrar" data-id="{_e(t.get("id"))}" data-accion="borrar">Borrar</button>'
            '</div></article>')


def _reporte(r: dict) -> str:
    return (f'<article class="tr-tarjeta"><h3>{_e(r.get("motivo"))}</h3>'
            f'<p class="tr-datos">{_e(r.get("nombre"))} · {_e(r.get("zona"))}</p>'
            f'<div class="tr-acciones"><button type="button" data-id="{_e(r.get("id"))}" '
            'data-accion="resolver">Resolver</button></div></article>')


def render_admin_trabajo(tarjetas: list, reportes: list, otros: list) -> str:
    lista = "".join(_tarjeta(t) for t in tarjetas) or '<p class="pago-ayuda">No hay tarjetas.</p>'
    abiertos = "".join(_reporte(r) for r in reportes) or '<p class="pago-ayuda">No hay reportes sin resolver.</p>'
    filas_otros = "".join(f'<div class="movimiento"><div>{_e(texto)}</div>'
                          f'<div class="movimiento-monto">{int(cantidad)}</div></div>'
                          for texto, cantidad in otros) or '<p class="pago-ayuda">Todavía no hay textos en "Otros".</p>'
    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<title>Bolsa de trabajo</title>{_CADETE_PWA_HEAD}{_CADETE_ESTILO}{_ESTILO}</head><body class="op-cadete">
<div class="panel">
  <div class="panel-header"><h1>Bolsa de trabajo</h1><a class="volver" href="/admin/clientes">← Volver</a></div>
  <p id="aviso" role="status" class="pago-ayuda"></p>
  <section class="tr-seccion"><h2>Reportes sin resolver ({len(reportes)})</h2>{abiertos}</section>
  <section class="tr-seccion"><h2>Tarjetas ({len(tarjetas)})</h2>{lista}</section>
  <section class="tr-seccion"><h2>Textos de "Otros"</h2>{filas_otros}</section>
</div>
<div class="tr-modal" id="tr-modal" hidden><div class="tr-modal-contenido" role="dialog" aria-modal="true" aria-labelledby="tr-titulo"><h2 id="tr-titulo">Borrar tarjeta</h2><p>Se borra la tarjeta y su CV. No se puede deshacer.</p><div class="tr-modal-acciones"><button type="button" id="tr-cancelar">Cancelar</button><button type="button" class="tr-ok" id="tr-aceptar">Aceptar</button></div></div></div>
{_SCRIPT}
</body></html>"""
