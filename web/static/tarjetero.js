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
  var UMBRAL_RUEDA = 50;  // px de rueda o trackpad para pasar una tarjeta
  var ESPERA_RUEDA = 220; // ms en los que se ignora la rueda después de pasar una
  var ESPERA_GESTO = 250; // ms sin rueda que cierran un gesto

  function limitar(v, min, max) { return Math.max(min, Math.min(max, v)); }
  // Con una ficha abierta (u otro diálogo modal) el tarjetero de atrás no responde a nada.
  function hayDialogo() { return !!document.querySelector('dialog[open]'); }
  var INTERACTIVO = 'a, button, input, textarea, select, summary';

  function crear(contenedor, opciones) {
    opciones = opciones || {};
    var render = opciones.renderTarjeta || function () { return document.createElement('div'); };

    var mq = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;
    var sinFisica = function () { return !window.PointerEvent || !!(mq && mq.matches); };
    // En pantallas táctiles el escenario deja pasar el scroll vertical (touch-action: pan-y):
    // un deslizamiento horizontal gira las tarjetas y uno vertical hace scroll de la página.
    var tactilMq = window.matchMedia ? window.matchMedia('(pointer: coarse)') : null;

    var datos = [];
    var els = [];
    var modoLista = sinFisica();
    var pos = 0, vel = 0, destino = null, arrastrando = false, raf = 0;
    var ultTick = 0, avisadoEn = -1, indiceActivo = -1, ultCuadro = 0;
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

    var totalReal = 0; // total que informa el servidor; puede superar lo cargado hasta ahora
    function total() { return els.length; }
    function totalMostrado() { return Math.max(total(), totalReal); }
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
          if (opciones.alAbrir) e.tabIndex = 0;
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
        // La tarjeta del frente se puede enfocar y abrir con Enter o Espacio.
        if (opciones.alAbrir) { if (activa) e.tabIndex = 0; else e.removeAttribute('tabindex'); }
        if (activa) e.setAttribute('aria-current', 'true'); else e.removeAttribute('aria-current');
      });
      if (forzar) els.forEach(function (e, i) { e.setAttribute('aria-label', (i + 1) + ' de ' + totalMostrado()); });
      if (n && (act !== indiceActivo || forzar)) {
        indiceActivo = act;
        if (opciones.contador) opciones.contador.textContent = (act + 1) + ' de ' + totalMostrado();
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
      // La física está calibrada a 60 Hz: se escala por el tiempo real del cuadro (con tope)
      // para que en pantallas de 120 Hz la inercia y el resorte no corran al doble.
      var tiempo = performance.now();
      var k = ultCuadro ? Math.min(tiempo - ultCuadro, 50) / 16.7 : 1;
      ultCuadro = tiempo;
      vel = limitar(vel, -VEL_MAX, VEL_MAX);
      if (!arrastrando) {
        if (destino !== null) {
          vel = (vel + (destino - pos) * RESORTE * k) * Math.pow(AMORTIGUACION, k);
          pos += vel * k;
          if (Math.abs(destino - pos) < 0.002 && Math.abs(vel) < 0.002) { pos = destino; destino = null; vel = 0; }
        } else if (Math.abs(vel) > 0.004) {
          pos += vel * k; vel *= Math.pow(FRICCION, k);
          if (Math.abs(vel) < 0.02) destino = limitar(Math.round(pos + vel * 6), 0, max);
        }
      }
      if (pos < 0 || pos > max) { pos = limitar(pos, 0, max); if (destino === null) vel = 0; }
      vibrar();
      pintar();
      if (arrastrando || destino !== null || Math.abs(vel) > 0.004) raf = requestAnimationFrame(paso);
      else { raf = 0; ultCuadro = 0; anunciar(); }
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
    // c0/ultC son la coordenada del eje que gira las tarjetas: Y con mouse, X con el dedo.
    var c0 = 0, x0 = 0, y0 = 0, p0 = 0, ultC = 0, ultT = 0, capturado = false, hubo = false, idPuntero = null, muestras = 0;
    var tactil = false, horizontal = false;
    function alBajar(ev) {
      if (modoLista || hayDialogo() || (ev.pointerType === 'mouse' && ev.button !== 0)) return;
      arrastrando = true; capturado = false; hubo = false; idPuntero = ev.pointerId; muestras = 0;
      tactil = ev.pointerType === 'touch' && !!(tactilMq && tactilMq.matches); horizontal = false;
      window.addEventListener('pointerup', alSoltar);
      window.addEventListener('pointercancel', alSoltar);
      destino = null; vel = 0; x0 = ev.clientX; y0 = ev.clientY; c0 = ultC = y0; p0 = pos; ultT = performance.now();
      arrancar();
    }
    function alMover(ev) {
      if (!arrastrando || ev.pointerId !== idPuntero) return;
      if (!capturado) {
        var ddx = ev.clientX - x0, ddy = ev.clientY - y0;
        if (tactil) {
          if (Math.max(Math.abs(ddx), Math.abs(ddy)) < 5) return;
          // Bloqueo de eje: si el gesto es más vertical que horizontal se suelta
          // sin mover nada y el navegador hace scroll de la página.
          if (Math.abs(ddx) <= Math.abs(ddy)) { soltarParaScroll(); return; }
          horizontal = true; c0 = x0; ultC = ev.clientX;
        } else if (Math.abs(ddy) < 5) return;
        capturado = true; hubo = true;
        try { escenario.setPointerCapture(ev.pointerId); } catch (e) { /* ya soltado */ }
        escenario.classList.add('tj-arrastrando');
      }
      var coord = horizontal ? ev.clientX : ev.clientY;
      var ahora = performance.now(), dy = ultC - coord;
      pos = limitar(p0 + (c0 - coord) / PX_POR_TARJETA, 0, Math.max(0, total() - 1));
      muestras++;
      if (muestras >= 2) {   // la primera muestra tras el umbral da una velocidad poco confiable
        var dt = Math.max(16, ahora - ultT);
        vel = limitar(vel * 0.6 + (dy / PX_POR_TARJETA) / (dt / 16.7) * 0.4, -VEL_MAX, VEL_MAX);
      }
      ultC = coord; ultT = ahora;
    }
    function cancelarArrastre() {
      arrastrando = false;
      window.removeEventListener('pointerup', alSoltar);
      window.removeEventListener('pointercancel', alSoltar);
      if (escenario) escenario.classList.remove('tj-arrastrando');
    }
    function soltarParaScroll() {
      cancelarArrastre();
      vel = 0; destino = indice();
      arrancar();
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

    // Rueda del mouse o trackpad: el tarjetero es una subsección y pasa de a una tarjeta sin mover
    // la página. Solo se frena el scroll si el tarjetero realmente puede moverse para ese lado; en
    // la primera o la última tarjeta el evento sigue de largo y la página scrollea como siempre.
    var ruedaAcum = 0, ruedaUlt = 0, ruedaHasta = 0;
    function alRueda(ev) {
      if (modoLista || arrastrando || ev.ctrlKey || !total() || hayDialogo()) return;
      var escala = ev.deltaMode === 1 ? 16 : ev.deltaMode === 2 ? (contenedor.clientHeight || 400) : 1;
      var dy = ev.deltaY * escala, dx = ev.deltaX * escala;
      if (!dy || Math.abs(dx) > Math.abs(dy)) return;
      var dir = dy > 0 ? 1 : -1;
      var desde = destino !== null ? destino : indice();
      var objetivo = desde + dir;
      if (objetivo < 0 || objetivo > total() - 1) { ruedaAcum = 0; return; }
      ev.preventDefault();
      var ahora = performance.now();
      // Una pausa larga o un cambio de sentido arrancan un gesto nuevo.
      if (ahora - ruedaUlt > ESPERA_GESTO || (ruedaAcum && (ruedaAcum > 0) !== (dir > 0))) ruedaAcum = 0;
      ruedaUlt = ahora;
      // Mientras gira la tarjeta se ignora la inercia del trackpad, así no pasa todas de un saque.
      if (ahora < ruedaHasta) return;
      ruedaAcum += dy;
      if (Math.abs(ruedaAcum) < UMBRAL_RUEDA) return;
      ruedaAcum = 0;
      ruedaHasta = ahora + ESPERA_RUEDA;
      irA(objetivo);
    }

    // Clic (sin arrastre: el clic que sigue a un arrastre lo frena sinClicDespuesDeArrastrar) o
    // Enter/Espacio sobre una tarjeta: la abre. Las tarjetas de atrás son inert y no reciben el clic.
    function abrir(tarjeta) {
      var i = els.indexOf(tarjeta);
      if (i < 0 || !opciones.alAbrir || hayDialogo()) return false;
      if (!modoLista && i !== indice()) irA(i);
      opciones.alAbrir(i, tarjeta, datos[i]);
      return true;
    }
    function alClic(ev) {
      if (!ev.target.closest || ev.target.closest(INTERACTIVO)) return;
      var tarjeta = ev.target.closest('.tj-tarjeta');
      if (tarjeta && contenedor.contains(tarjeta)) abrir(tarjeta);
    }

    function alTeclear(ev) {
      if (hayDialogo()) return;
      if (ev.key === 'Enter' || ev.key === ' ') {
        if (!opciones.alAbrir || (ev.target.closest && ev.target.closest(INTERACTIVO))) return;
        var elegida = (ev.target.closest && ev.target.closest('.tj-tarjeta')) || els[indice()];
        if (elegida && abrir(elegida)) ev.preventDefault();
        return;
      }
      var n = total(), act = destino !== null ? destino : indice(), salto = null;
      if (ev.key === 'ArrowUp') salto = act - 1;
      else if (ev.key === 'ArrowDown') salto = act + 1;
      else if (ev.key === 'PageUp') salto = act - 3;
      else if (ev.key === 'PageDown') salto = act + 3;
      else if (ev.key === 'Home') salto = 0;
      else if (ev.key === 'End') salto = n - 1;
      if (salto === null || !n) return;
      if (ev.target !== contenedor && ev.target.closest && ev.target.closest('input, textarea, select')) return;
      salto = limitar(salto, 0, n - 1);
      if (salto === act) return;   // en la punta la tecla queda libre y la página scrollea
      ev.preventDefault();
      irA(salto);
    }

    function enlazarEscenario() {
      if (!escenario) return;
      escenario.addEventListener('pointerdown', alBajar);
      escenario.addEventListener('pointermove', alMover);
      escenario.addEventListener('pointerup', alSoltar);
      escenario.addEventListener('pointercancel', alSoltar);
      // Con el dedo el puntero ya viene capturado por el elemento tocado: al pasar la captura al
      // escenario ese elemento la pierde y el evento sube hasta acá. Solo cuenta perderla el escenario.
      escenario.addEventListener('lostpointercapture', function (ev) { if (ev.target === escenario) alSoltar(ev); });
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
    contenedor.addEventListener('wheel', alRueda, { passive: false });
    contenedor.addEventListener('click', alClic);
    // anterior/siguiente son opcionales: la página ya no los usa (se pasa con rueda, arrastre o teclado).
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
      setTotalReal: function (n) {
        n = Number(n);
        totalReal = isFinite(n) && n > 0 ? Math.floor(n) : 0;
        if (total()) pintar(true);
      },
      irA: irA,
      indice: indice
    };
  }

  window.Tarjetero = { crear: crear };
})();
