const ListadoCompleto = (() => {
  const principales = ['Apple', 'Samsung', 'Xiaomi', 'Motorola'];
  const orden = [...principales, 'Electro', 'Accesorios'];
  const comparar = new Intl.Collator('es', {numeric:true, sensitivity:'base'}).compare;

  function agrupar(secciones) {
    const grupos = new Map();
    for (const [seccion, productos] of Object.entries(secciones)) {
      for (const p of productos) {
        const marca = p.marca?.trim();
        const nombre = principales.find(m => comparar(m, marca) === 0)
          || (seccion === 'Electro' && 'Electro')
          || (seccion.startsWith('Accesorios') && 'Accesorios')
          || (marca && marca !== 'Otras marcas' ? marca : 'Sin marca');
        if (!grupos.has(nombre)) grupos.set(nombre, []);
        grupos.get(nombre).push(p);
      }
    }
    const prioridad = m => m === 'Sin marca' ? orden.length + 1 :
      orden.includes(m) ? orden.indexOf(m) : orden.length;
    return [...grupos.keys()].sort((a,b) => prioridad(a)-prioridad(b) || comparar(a,b))
      .map(nombre => ({nombre, items:grupos.get(nombre).sort((a,b) => comparar(a.nombre,b.nombre))}));
  }

  function enlace(nombre) {
    const valor = encodeURIComponent(nombre).replace(/%20/g, '+')
      .replace(/[!'()*]/g, c => '%' + c.charCodeAt(0).toString(16).toUpperCase());
    return 'https://thetechroomarg.com/?producto=' + valor;
  }

  function mensajes(grupos, fecha) {
    const titulo = '*THE TECH ROOM ARG.*\nLista de precios · ' + fecha;
    const bloques = [];
    let todo = titulo;
    // Reservar lugar para numeración y repetir la marca al cambiar de parte.
    const limite = 4000 - titulo.length - '\nParte 999999 de 999999'.length;
    let parte = '';
    for (const {nombre, items} of grupos) {
      const icono = principales.includes(nombre) ? '📱' : '📦';
      const encabezado = '\n\n' + icono + ' *' + nombre.toUpperCase() + '*';
      todo += encabezado;
      for (const item of items) {
        const [usd, usa, usdt, pesos, transf] = item.valores;
        const texto = [
          '', '', '*' + item.nombre + '*',
          '💵 USD ' + usd + ' | 🪙 USDT ' + usdt,
          '🏦 Banco USA: USD ' + usa,
          '💰 Contado: $' + pesos,
          '💳 Transf.: $' + transf,
          '🔗 ' + enlace(item.nombre)
        ].join('\n');
        todo += texto;
        const inicio = item === items[0] ? encabezado : '';
        if (parte && parte.length + inicio.length + texto.length > limite) {
          bloques.push(parte);
          parte = '';
        }
        parte += (parte ? inicio : encabezado) + texto;
      }
    }
    if (parte) bloques.push(parte);
    return {todo, partes:bloques.map((b,i) => titulo + '\nParte ' + (i+1) + ' de ' + bloques.length + b)};
  }

  function boton(etiqueta, texto) {
    const btn = document.createElement('button');
    btn.className = 'lc-boton';
    btn.textContent = etiqueta;
    btn.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(texto);
      } catch {
        const campo = document.createElement('textarea');
        campo.value = texto;
        btn.after(campo);
        campo.select();
        let ok = false;
        try { ok = document.execCommand('copy'); } catch {}
        if (!ok) {
          btn.textContent = 'Copiá el texto seleccionado';
          campo.onblur = () => { campo.remove(); btn.textContent = etiqueta; };
          return;
        }
        campo.remove();
      }
      btn.textContent = '✓ ' + (etiqueta.startsWith('Parte') ? etiqueta + ' copiada' : 'Copiado');
      btn.classList.add('lc-ok');
    });
    return btn;
  }

  function controles(destino, datos, nombre) {
    const general = !nombre;
    destino.append(boton(general ? 'Copiar listado completo' : 'Copiar ' + nombre, datos.todo));
    if (!general && datos.partes.length < 2) return;
    const panel = document.createElement('details');
    const titulo = document.createElement('summary');
    titulo.textContent = 'Copiar por WhatsApp · ' + [...datos.todo].length.toLocaleString('es-AR') +
      ' caracteres · ' + datos.partes.length + (datos.partes.length === 1 ? ' parte' : ' partes');
    const fila = document.createElement('div');
    fila.className = 'lc-fila';
    datos.partes.forEach((texto,i) => fila.append(boton('Parte ' + (i+1), texto)));
    panel.append(titulo, fila);
    destino.append(panel);
  }

  function mostrar(secciones) {
    document.body.classList.add('vista-listado');
    document.title = 'Listado completo · The Tech Room Arg';
    document.getElementById('catalog-title').innerHTML = 'Listado completo<span>.</span>';
    document.querySelector('.catalog-intro > p').textContent = 'Compará precios o copiá el listado para WhatsApp.';
    document.getElementById('catalog-filters').hidden = true;
    document.getElementById('compartir-busqueda').hidden = true;
    const buscador = document.getElementById('catalog-search');
    const barra = buscador.closest('.catalog-search-wrap');
    barra.hidden = false;
    const main = document.getElementById('secciones');
    main.replaceChildren();
    const grupos = agrupar(secciones);
    const fecha = new Date().toLocaleDateString('es-AR', {timeZone:'America/Argentina/Cordoba'});
    const normalizar = t => t.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'');
    const formato = n => n == null ? '—' : n.toLocaleString('es-AR');
    const nav = document.createElement('nav');
    nav.className = 'lc-fila';
    nav.setAttribute('aria-label','Ir a una sección');
    const filas = [];
    for (const grupo of grupos) {
      const section = document.createElement('section');
      section.id = 'grupo-' + nav.children.length;
      const link = document.createElement('a');
      link.className = 'lc-boton';
      link.href = '#' + section.id;
      link.textContent = grupo.nombre;
      nav.append(link);
      section.innerHTML = '<div class="lc-fila"><h2></h2></div><div class="lc-productos"></div>';
      const cabecera = section.firstElementChild;
      cabecera.firstElementChild.textContent = grupo.nombre + ' · ' + grupo.items.length;
      const lista = section.querySelector('.lc-productos');
      grupo.items = grupo.items.map(p => {
        const precios = preciosDe(p);
        const valores = [precios.dolares, precios.bancoUsa, precios.usdt, p.pesos, p.transferencia].map(formato);
        const a = document.createElement('a');
        a.href = '/' + new URL(enlace(p.nombre)).search;
        a.className = 'lc-producto';
        a.textContent = p.nombre;
        const producto = document.createElement('article');
        producto.className = 'lc-item';
        const acciones = document.createElement('div');
        acciones.className = 'catalog-product-links';
        acciones.innerHTML = botonCompartirHtml() + botonEspecificacionesHtml(p) + botonFotoHtml(p);
        acciones.querySelector('.btn-compartir').addEventListener('click', () => abrirCompartirCatalogo(p));
        const importes = document.createElement('dl');
        const etiquetas = ['USD contado', 'USD banco USA', 'USDT', 'Pesos contado', 'Pesos transferencia'];
        const monedas = ['USD ', 'USD ', '', '$', '$'];
        valores.forEach((valor, i) => {
          const etiqueta = document.createElement('dt');
          etiqueta.textContent = etiquetas[i];
          const importe = document.createElement('dd');
          importe.textContent = valor === '—' ? valor : monedas[i] + valor;
          importes.append(etiqueta, importe);
        });
        producto.append(a, importes, acciones);
        lista.append(producto);
        filas.push({fila:producto, texto:normalizar([grupo.nombre,p.nombre,p.marca].join(' '))});
        return {nombre:p.nombre, valores};
      });
      controles(cabecera, mensajes([grupo], fecha), grupo.nombre);
      main.append(section);
      grupo.section = section;
      grupo.link = link;
    }
    const acciones = document.createElement('div');
    acciones.className = 'lc-acciones';
    if (filas.length) controles(acciones, mensajes(grupos, fecha));
    barra.before(acciones);
    main.prepend(nav);
    const subir = document.createElement('button');
    subir.className = 'lc-boton lc-subir';
    subir.textContent = '↑';
    subir.setAttribute('aria-label','Volver arriba');
    subir.onclick = () => window.scrollTo(0,0);
    main.append(subir);
    const actualizar = () => { subir.hidden = scrollY < innerHeight; };
    window.addEventListener('scroll', actualizar, {passive:true});
    actualizar();
    function filtrar() {
      const palabras = normalizar(buscador.value.trim()).split(/\s+/);
      let total = 0;
      for (const {fila, texto} of filas) {
        fila.hidden = !palabras.every(p => texto.includes(p));
        if (!fila.hidden) total++;
      }
      for (const {section,link} of grupos) {
        link.hidden = section.hidden = !section.querySelector('.lc-item:not([hidden])');
      }
      document.getElementById('contador-productos').textContent = total === filas.length ?
        total + ' productos' : total + ' de ' + filas.length + ' productos · Se copian las listas completas';
    }
    buscador.addEventListener('input', filtrar);
    filtrar();
  }
  return {mostrar, agrupar, mensajes};
})();
if (typeof module !== 'undefined') module.exports = ListadoCompleto;
