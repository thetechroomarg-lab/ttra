/* Tarjetero giratorio de la sección del laburante.
   Las tarjetas cuelgan de un eje: las de atrás asoman por arriba y la de
   adelante cae hacia quien mira al pasar. No es circular. Sin dependencias,
   sin sonido (solo vibración corta en el celular). */
(function () {
  'use strict';

  var VEL_MAX = 0.5;      // tarjetas por cuadro: tope del envión
  // Grados por tarjeta. Son 5 y no 11: con la tarjeta alta (340 a 460 px) la inclinación de 11° hacía
  // que las tarjetas de atrás quedaran escondidas detrás de la del frente.
  var PASO = 5;
  var PX_POR_TARJETA = 34;
  var FRICCION = 0.955;
  var RESORTE = 0.16;
  var AMORTIGUACION = 0.78;
  var AVISO_FINAL = 3;    // tarjetas antes del final en las que pide más

  function limitar(v, min, max) { return Math.max(min, Math.min(max, v)); }

  function crear(contenedor, opciones) {
    opciones = opciones || {};
    var render = opciones.renderTarjeta || function () { return document.createElement('div'); };

    var mq = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;
    var sinFisica = function () { return !window.PointerEvent || !!(mq && mq.matches); };

    var datos = [];
    var els = [];
    var modoLista = sinFisica();
    var pos = 0, vel = 0, destino = null, arrastrando = false, raf = 0;
    var ultTick = 0, avisadoEn = -1, indiceActivo = -1;
    var escenario, eje;
    // Un solo aviso para lectores de pantalla, fuera del contenedor, que se anuncia al asentarse.
    var aviso = document.createElement('div');
    aviso.className = 'tj-aviso';
    aviso.setAttribute('aria-live', 'polite');
    if (contenedor.parentNode) contenedor.parentNode.insertBefore(aviso, contenedor.nextSibling);

    contenedor.setAttribute('role', 'region');
    contenedor.setAttribute('aria-roledescription', 'tarjetero');
    contenedor.setAttribute('aria-label', 'Tarjetas de personas que buscan trabajo');
    contenedor.setAttribute('tabindex', '0');

    function total() { return els.length; }
    function indice() { return limitar(Math.round(pos), 0, Math.max(0, total() - 1)); }

    function armarBase() {
      contenedor.textContent = '';
      escenario = document.createElement('div');
      escenario.className = 'tj-escenario';
      escenario.setAttribute('role', 'presentation');
      eje = document.createElement('div');
      eje.className = 'tj-eje';
      eje.setAttribute('role', 'presentation');
      escenario.appendChild(eje);
      if (!modoLista) contenedor.appendChild(escenario);
      if (modoLista) { escenario = null; }
      contenedor.toggleAttribute('data-lista', modoLista);
      contenedor.style.touchAction = '';
    }

    function armarTarjetas() {
      armarBase();
      els = datos.map(function (t) { return preparar(render(t)); });
      var padre = modoLista ? contenedor : eje;
      els.forEach(function (e) { padre.appendChild(e); });
      contenedor.toggleAttribute('data-vacio', !els.length);
      pintar(true);
    }

    function preparar(e) {
      e.classList.add('tj-tarjeta');
      e.setAttribute('role', 'group');
      e.setAttribute('aria-roledescription', 'tarjeta');
      return e;
    }

    function pintar(forzar) {
      var n = total(), act = indice();
      els.forEach(function (e, i) {
        if (modoLista) {
          e.style.cssText = '';
          e.removeAttribute('aria-current');
          e.inert = false;
          return;
        }
        var d = pos - i, a = d * PASO, vis = true, op = 1, ty = 0, tz = 0;
        if (d < 0) {
          ty = d * 30;
          if (d < -4.4) vis = false; else if (d < -3.4) op = d + 4.4;
        } else if (d > 0) {
          ty = d * d * 70; tz = d * 40;
          if (d >= 1) vis = false; else op = Math.min(1, (1 - d) * 2.2);
        }
        e.style.display = vis ? 'block' : 'none';
        if (!vis) return;
        e.style.opacity = op;
        e.style.transform = 'translate3d(0,' + ty + 'px,' + tz + 'px) rotateX(' + (-a) + 'deg)';
        e.style.zIndex = Math.round(1000 - Math.abs(d) * 10);
        e.style.boxShadow = d > 0 ? '0 ' + (6 + d * 8) + 'px ' + (10 + d * 8) + 'px #0004' : '0 1px 2px #0002';
        var activa = i === act;
        if (!activa && !e.inert && e.contains(document.activeElement)) contenedor.focus({ preventScroll: true });
        e.inert = !activa;
        if (activa) e.setAttribute('aria-current', 'true'); else e.removeAttribute('aria-current');
      });
      if (forzar) els.forEach(function (e, i) { e.setAttribute('aria-label', (i + 1) + ' de ' + n); });
      if (n && (act !== indiceActivo || forzar)) {
        indiceActivo = act;
        if (opciones.contador) opciones.contador.textContent = (act + 1) + ' de ' + n;
        if (opciones.alCambiar) opciones.alCambiar(act, n);
        revisarFinal();
      } else if (!n) {
        indiceActivo = -1;
        if (opciones.contador) opciones.contador.textContent = '';
      }
    }

    function revisarFinal() {
      var n = total();
      if (!n || !opciones.alLlegarAlFinal) return;
      if (indiceActivo >= n - 1 - AVISO_FINAL && avisadoEn !== n) {
        avisadoEn = n;
        setTimeout(opciones.alLlegarAlFinal, 0);
      }
    }

    function anunciar() {
      var n = total();
      aviso.textContent = n ? 'Tarjeta ' + (indice() + 1) + ' de ' + n : '';
    }

    function vibrar() {
      var k = Math.round(pos);
      if (k === ultTick) return;
      ultTick = k;
      if (navigator.vibrate) { try { navigator.vibrate(6); } catch (e) { /* sin vibración */ } }
    }

    function paso() {
      var max = Math.max(0, total() - 1);
      vel = limitar(vel, -VEL_MAX, VEL_MAX);
      if (!arrastrando) {
        if (destino !== null) {
          vel = (vel + (destino - pos) * RESORTE) * AMORTIGUACION;
          pos += vel;
          if (Math.abs(destino - pos) < 0.002 && Math.abs(vel) < 0.002) { pos = destino; destino = null; vel = 0; }
        } else if (Math.abs(vel) > 0.004) {
          pos += vel; vel *= FRICCION;
          if (Math.abs(vel) < 0.02) destino = limitar(Math.round(pos + vel * 6), 0, max);
        }
      }
      if (pos < 0 || pos > max) { pos = limitar(pos, 0, max); if (destino === null) vel = 0; }
      vibrar();
      pintar();
      if (arrastrando || destino !== null || Math.abs(vel) > 0.004) raf = requestAnimationFrame(paso);
      else { raf = 0; anunciar(); }
    }
    function arrancar() { if (!raf) raf = requestAnimationFrame(paso); }

    function irA(i) {
      var n = total();
      if (!n) return;
      i = limitar(Math.round(i), 0, n - 1);
      if (modoLista) {
        pos = i;
        els[i].scrollIntoView({ block: 'nearest' });
        pintar();
        anunciar();
        return;
      }
      destino = i; vel = 0; arrancar();
    }

    // Arrastre: se captura el puntero recién al moverse, para no robarle el clic a los botones de la tarjeta.
    var y0 = 0, p0 = 0, ultY = 0, ultT = 0, capturado = false, hubo = false, idPuntero = null, muestras = 0;
    function alBajar(ev) {
      if (modoLista || (ev.pointerType === 'mouse' && ev.button !== 0)) return;
      arrastrando = true; capturado = false; hubo = false; idPuntero = ev.pointerId; muestras = 0;
      window.addEventListener('pointerup', alSoltar);
      window.addEventListener('pointercancel', alSoltar);
      destino = null; vel = 0; y0 = ultY = ev.clientY; p0 = pos; ultT = performance.now();
      arrancar();
    }
    function alMover(ev) {
      if (!arrastrando || ev.pointerId !== idPuntero) return;
      if (!capturado) {
        if (Math.abs(ev.clientY - y0) < 5) return;
        capturado = true; hubo = true;
        try { escenario.setPointerCapture(ev.pointerId); } catch (e) { /* ya soltado */ }
        escenario.classList.add('tj-arrastrando');
      }
      var ahora = performance.now(), dy = ultY - ev.clientY;
      pos = limitar(p0 + (y0 - ev.clientY) / PX_POR_TARJETA, 0, Math.max(0, total() - 1));
      muestras++;
      if (muestras >= 2) {   // la primera muestra tras el umbral da una velocidad poco confiable
        var dt = Math.max(16, ahora - ultT);
        vel = limitar(vel * 0.6 + (dy / PX_POR_TARJETA) / (dt / 16.7) * 0.4, -VEL_MAX, VEL_MAX);
      }
      ultY = ev.clientY; ultT = ahora;
    }
    function cancelarArrastre() {
      arrastrando = false;
      window.removeEventListener('pointerup', alSoltar);
      window.removeEventListener('pointercancel', alSoltar);
      if (escenario) escenario.classList.remove('tj-arrastrando');
    }
    function alSoltar(ev) {
      if (!arrastrando || (ev && ev.pointerId !== idPuntero)) return;
      cancelarArrastre();
      if (!hubo || performance.now() - ultT > 90) vel = 0;
      if (Math.abs(vel) < 0.004) destino = indice();
      arrancar();
    }
    function sinClicDespuesDeArrastrar(ev) {
      if (hubo) { ev.stopPropagation(); ev.preventDefault(); hubo = false; }
    }

    function alTeclear(ev) {
      var n = total(), act = indice(), salto = null;
      if (ev.key === 'ArrowUp') salto = act - 1;
      else if (ev.key === 'ArrowDown') salto = act + 1;
      else if (ev.key === 'PageUp') salto = act - 3;
      else if (ev.key === 'PageDown') salto = act + 3;
      else if (ev.key === 'Home') salto = 0;
      else if (ev.key === 'End') salto = n - 1;
      if (salto === null || !n) return;
      if (ev.target !== contenedor && ev.target.closest && ev.target.closest('input, textarea, select')) return;
      ev.preventDefault();
      irA(salto);
    }

    function enlazarEscenario() {
      if (!escenario) return;
      escenario.addEventListener('pointerdown', alBajar);
      escenario.addEventListener('pointermove', alMover);
      escenario.addEventListener('pointerup', alSoltar);
      escenario.addEventListener('pointercancel', alSoltar);
      escenario.addEventListener('lostpointercapture', alSoltar);
      escenario.addEventListener('dragstart', function (ev) { ev.preventDefault(); });
      escenario.addEventListener('click', sinClicDespuesDeArrastrar, true);
    }

    function armar() {
      cancelarArrastre();
      pos = limitar(pos, 0, Math.max(0, datos.length - 1));
      armarTarjetas();
      enlazarEscenario();
      if (opciones.anterior) opciones.anterior.hidden = modoLista;
      if (opciones.siguiente) opciones.siguiente.hidden = modoLista;
    }

    contenedor.addEventListener('keydown', alTeclear);
    if (opciones.anterior) opciones.anterior.addEventListener('click', function () { irA(indice() - 1); });
    if (opciones.siguiente) opciones.siguiente.addEventListener('click', function () { irA(indice() + 1); });

    var alCambiarPreferencia = function () {
      var nuevo = sinFisica();
      if (nuevo === modoLista) return;
      modoLista = nuevo;
      destino = null; vel = 0;
      armar();
    };
    if (mq) {
      if (mq.addEventListener) mq.addEventListener('change', alCambiarPreferencia);
      else if (mq.addListener) mq.addListener(alCambiarPreferencia);
    }

    armar();

    return {
      setTarjetas: function (lista) {
        datos = (lista || []).slice();
        pos = 0; vel = 0; destino = null; ultTick = 0; avisadoEn = -1; indiceActivo = -1;
        armar();
      },
      agregarTarjetas: function (lista) {
        if (!lista || !lista.length) return;
        var nuevos = lista.map(function (t) { return preparar(render(t)); });
        datos = datos.concat(lista);
        contenedor.removeAttribute('data-vacio');
        els = els.concat(nuevos);
        var padre = modoLista ? contenedor : eje;
        nuevos.forEach(function (e) { padre.appendChild(e); });
        pintar(true);
      },
      irA: irA,
      indice: indice
    };
  }

  window.Tarjetero = { crear: crear };
})();
