/* Fondo de /trabajo: fotos de rubros ya desenfocadas, solo en desktop. Crea y desarma sus capas según el ancho. */
(function () {
  'use strict';
  var RUTA = '/trabajo-fondos/';
  var ARCHIVOS = [
    'fondo-01-refineria-noche', 'fondo-02-refineria-crepusculo', 'fondo-03-torres-alta-tension',
    'fondo-04-siderurgia', 'fondo-05-deposito', 'fondo-06-puerto', 'fondo-07-supermercado',
    'fondo-08-oficina', 'fondo-09-silos-agro', 'fondo-10-gruas-obra'
  ].map(function (n) { return RUTA + n + '.webp'; });
  // Velo extra por foto (0 a .3): las claras necesitan más para que el encabezado se lea. Mismo orden que ARCHIVOS.
  var EXTRA = [0, 0.05, 0.08, 0, 0, 0.12, 0, 0, 0.04, 0];
  var INTERVALO = 12000;
  var FUNDIDO = 1900;

  var contenedor = document.getElementById('trabajo-fondo');
  if (!contenedor || !window.matchMedia) return;
  var raiz = document.documentElement;
  var mqDesktop = window.matchMedia('(min-width: 1024px)');
  var mqMovimiento = window.matchMedia('(prefers-reduced-motion: reduce)');
  var mqDatos = window.matchMedia('(prefers-reduced-data: reduce)');

  var sesion = null; // estado de la sesión de fondo en curso (null = apagado)
  var modoActual = 'apagado';

  function ahorraDatos() {
    var c = navigator.connection;
    return (c && c.saveData === true) || mqDatos.matches;
  }
  // Mismas condiciones que el script inline de trabajo.html que marca "trabajo-fondo-pendiente": mantenerlas en sincronía.
  function modoDeseado() {
    if (!mqDesktop.matches || ahorraDatos()) return 'apagado';
    return mqMovimiento.matches ? 'estatico' : 'animado';
  }
  function enOcio(fn) {
    if (window.requestIdleCallback) return window.requestIdleCallback(fn, { timeout: 2500 });
    return window.setTimeout(fn, 200);
  }
  function cancelarOcio(id) {
    if (window.cancelIdleCallback && window.requestIdleCallback) window.cancelIdleCallback(id);
    else window.clearTimeout(id);
  }
  function cargar(url) {
    return new Promise(function (resolver, rechazar) {
      var img = new Image();
      img.onerror = function () { rechazar(new Error('no cargó')); };
      img.onload = function () {
        if (img.decode) img.decode().then(function () { resolver(); }, function () { resolver(); });
        else resolver();
      };
      img.src = url;
    });
  }

  function iniciar(modo) {
    var s = {
      modo: modo, vivo: true, capas: [], activa: -1, direccion: 0,
      timer: 0, ocio: 0, limpiezas: [], alCargar: null, indiceCarga: 0
    };
    sesion = s;
    raiz.classList.add('trabajo-fondo-pendiente');

    function crearCapa(url) {
      var capa = document.createElement('div');
      capa.className = 'trabajo-fondo__capa';
      capa.style.backgroundImage = 'url("' + url + '")';
      capa.style.setProperty('--extra', String(EXTRA[ARCHIVOS.indexOf(url)] || 0));
      contenedor.appendChild(capa);
      s.capas.push(capa);
      return capa;
    }
    function encender(capa) {
      capa.classList.remove('trabajo-fondo__capa--d0', 'trabajo-fondo__capa--d1', 'trabajo-fondo__capa--d2', 'trabajo-fondo__capa--d3');
      capa.classList.add('trabajo-fondo__capa--d' + (s.direccion % 4));
      s.direccion += 1;
      if (s.modo === 'animado') capa.classList.add('trabajo-fondo__capa--viva');
      capa.classList.add('trabajo-fondo__capa--visible');
      raiz.classList.add('trabajo-fondo-activo');
      raiz.classList.remove('trabajo-fondo-pendiente');
    }
    function apagar(capa) {
      capa.classList.remove('trabajo-fondo__capa--visible');
      var t = window.setTimeout(function () {
        if (s.vivo) capa.classList.remove('trabajo-fondo__capa--viva');
      }, FUNDIDO);
      s.limpiezas.push(function () { window.clearTimeout(t); });
    }
    function programar() {
      window.clearTimeout(s.timer);
      s.timer = 0;
      if (!s.vivo || s.modo !== 'animado' || document.hidden || s.capas.length < 2) return;
      s.timer = window.setTimeout(avanzar, INTERVALO);
    }
    function avanzar() {
      s.timer = 0;
      if (!s.vivo || document.hidden || s.capas.length < 2) return;
      var anterior = s.capas[s.activa];
      s.activa = (s.activa + 1) % s.capas.length;
      encender(s.capas[s.activa]);
      apagar(anterior);
      programar();
    }
    function alCambiarVisibilidad() {
      contenedor.classList.toggle('trabajo-fondo--pausado', document.hidden);
      if (document.hidden) { window.clearTimeout(s.timer); s.timer = 0; }
      else if (!s.timer) programar();
    }
    document.addEventListener('visibilitychange', alCambiarVisibilidad);
    s.limpiezas.push(function () { document.removeEventListener('visibilitychange', alCambiarVisibilidad); });
    s.limpiezas.push(function () { window.clearTimeout(s.timer); });

    function cargarResto() {
      s.alCargar = null;
      if (!s.vivo || s.modo !== 'animado') return;
      function siguiente() {
        s.ocio = 0;
        if (!s.vivo) return;
        if (s.indiceCarga >= ARCHIVOS.length) { if (s.activa < 0) raiz.classList.remove('trabajo-fondo-pendiente'); return; }
        var url = ARCHIVOS[s.indiceCarga++];
        cargar(url).then(function () {
          if (!s.vivo) return;
          var capa = crearCapa(url);
          if (s.activa < 0) { s.activa = 0; capa.getBoundingClientRect(); encender(capa); alCambiarVisibilidad(); }
          else if (s.capas.length === 2) programar();
        }, function () { /* una foto que falla se saltea */ }).then(function () {
          if (s.vivo) s.ocio = enOcio(siguiente);
        });
      }
      primera.then(function () { if (s.vivo) s.ocio = enOcio(siguiente); });
    }

    // Primera foto: se muestra apenas decodifica, con fundido desde el fondo oscuro.
    s.indiceCarga = 1;
    var primera = cargar(ARCHIVOS[0]).then(function () {
      if (!s.vivo) return;
      var capa = crearCapa(ARCHIVOS[0]);
      s.activa = 0;
      capa.getBoundingClientRect(); // fija el estado inicial para que el fundido corra
      encender(capa);
      alCambiarVisibilidad();
    }, function () { if (s.modo === 'estatico') raiz.classList.remove('trabajo-fondo-pendiente'); });


    if (modo === 'animado') {
      if (document.readyState === 'complete') cargarResto();
      else {
        s.alCargar = cargarResto;
        window.addEventListener('load', cargarResto, { once: true });
        s.limpiezas.push(function () { window.removeEventListener('load', cargarResto); });
      }
    }
  }

  function desarmar() {
    var s = sesion;
    sesion = null;
    if (!s) return;
    s.vivo = false;
    if (s.ocio) cancelarOcio(s.ocio);
    s.limpiezas.forEach(function (f) { f(); });
    while (contenedor.firstChild) contenedor.removeChild(contenedor.firstChild);
    contenedor.classList.remove('trabajo-fondo--pausado');
    raiz.classList.remove('trabajo-fondo-activo');
    raiz.classList.remove('trabajo-fondo-pendiente');
  }

  function evaluar() {
    var modo = modoDeseado();
    if (modo === modoActual) return;
    desarmar();
    modoActual = modo;
    if (modo !== 'apagado') iniciar(modo);
  }

  [mqDesktop, mqMovimiento, mqDatos].forEach(function (mq) {
    if (mq.addEventListener) mq.addEventListener('change', evaluar);
    else if (mq.addListener) mq.addListener(evaluar);
  });
  evaluar();
})();
