// One cart format for catalog cards and the existing checkout panel.
(() => {
  const key = 'ttra_carrito';
  let feedbackTimer;
  let vuelo = Promise.resolve();
  let colaOfertas = Promise.resolve();

  function leer() {
    const cart = JSON.parse(localStorage.getItem(key) || '[]');
    if (!Array.isArray(cart)) throw new Error('Carrito inválido');
    return cart;
  }

  function notificar(message, error = false) {
    let feedback = document.getElementById('ttra-cart-feedback');
    if (!feedback) {
      feedback = document.createElement('div');
      feedback.id = 'ttra-cart-feedback';
      feedback.className = 'ttra-cart-feedback';
      feedback.setAttribute('role', 'status');
      feedback.setAttribute('aria-live', 'polite');
      document.body.appendChild(feedback);
    }
    clearTimeout(feedbackTimer);
    feedback.textContent = message;
    feedback.classList.toggle('is-error', error);
    feedback.classList.add('is-visible');
    feedbackTimer = setTimeout(() => feedback.classList.remove('is-visible'), error ? 6000 : 2600);
  }

  function agregar(producto, color) {
    const cart = leer();
    const withoutVariants = !Array.isArray(producto.colores) || producto.colores.length === 0;
    const normalizeColor = (value) => withoutVariants && value === 'Color único' ? null : (value || null);
    const selectedColor = normalizeColor(color);
    const existing = cart.find((item) => item.nombre === producto.nombre && normalizeColor(item.color) === selectedColor);
    const promoCargador = producto.oferta_cargador?.nombre;
    if (existing?.sugerido_de) { notificar("Este complemento ya está en tu carrito."); return cart; }
    if (existing) {
      existing.cantidad = (Number(existing.cantidad) || 0) + 1;
      existing.color = selectedColor;
      if (promoCargador) existing.promo_cargador = promoCargador;
      if (producto.merch) existing.merch = true;
    } else {
      cart.push({
        nombre: producto.nombre,
        color: selectedColor,
        usd: producto.usd,
        pesos: producto.pesos,
        transferencia: producto.transferencia,
        cantidad: 1,
        ...(promoCargador ? { promo_cargador: promoCargador } : {}),
        // Merchandising propio: no entra en descuentos por cantidad ni en códigos (ver web/merchandising.py).
        ...(producto.merch ? { merch: true } : {}),
      });
    }
    // Persist first: no successful feedback or animation if storage fails.
    localStorage.setItem(key, JSON.stringify(cart));
    window.dispatchEvent(new Event('ttra:cart-change'));
    window.dispatchEvent(new Event('ttra:cart-added'));
    notificar(`${producto.nombre} agregado al carrito.`);
    // After the caller starts the card's flight, so the offer opens once it lands.
    setTimeout(() => { colaOfertas = colaOfertas.then(() => vuelo).then(() => ofrecerComplementos(producto)).catch(() => {}); });
    return cart;
  }

  // Cargador de premio promocional (ver web/promo_cargador.py): el servidor
  // marca los teléfonos que califican con oferta_cargador; se ofrece uno por
  // cada teléfono del carrito que lo habilita.
  const cantidad = (items) => items.reduce((n, it) => n + (Number(it.cantidad) || 0), 0);
  function cargadoresPendientes(cart, oferta) {
    const telefonos = cantidad(cart.filter((it) => it.promo_cargador === oferta.nombre));
    return telefonos - cantidad(cart.filter((it) => it.nombre === oferta.nombre));
  }

  function sumarCargador(oferta) {
    const cart = leer();
    if (cargadoresPendientes(cart, oferta) <= 0) return;
    const existing = cart.find((it) => it.nombre === oferta.nombre);
    if (existing) existing.cantidad = (Number(existing.cantidad) || 0) + 1;
    else cart.push({ nombre: oferta.nombre, color: null, usd: oferta.usd, pesos: oferta.pesos, transferencia: oferta.transferencia, cantidad: 1, promo: true });
    localStorage.setItem(key, JSON.stringify(cart));
    window.dispatchEvent(new Event('ttra:cart-change'));
    notificar(`${oferta.nombre} agregado al carrito.`);
  }

  function precioSugerido(producto, descuento) {
    const normal = Number(producto.usd);
    if (!descuento || !Number.isFinite(normal) || normal <= 5) return { usd: producto.usd, pesos: producto.pesos, transferencia: producto.transferencia };
    const precio = normal - 5;
    return { usd: precio, pesos: Math.round(Number(producto.pesos || 0) * precio / normal), transferencia: Math.round(Number(producto.transferencia || 0) * precio / normal) };
  }

  function ajustarSugeridos(carrito, catalogoPlano) {
    const bases = new Set(carrito.filter(it => !it.sugerido_de && !it.upsell_descuento).map(it => it.nombre));
    let aplicado = false;
    return carrito.flatMap(it => {
      if (!it.sugerido_de) return [it];
      const actual = catalogoPlano[it.nombre];
      if (!bases.has(it.sugerido_de) || !actual || !catalogoPlano[it.sugerido_de]) return [];
      const descuento = Boolean(it.upsell_descuento && !aplicado);
      if (descuento) aplicado = true;
      return [{ ...it, ...precioSugerido(actual, descuento), cantidad: 1, upsell_descuento: descuento }];
    });
  }

  const iconos = {
    cargador: '<path d="M8 3v5m8-5v5M6 8h12v9a3 3 0 0 1-3 3H9a3 3 0 0 1-3-3zM10 17h4"/>',
    audio: '<path d="M4 14v-3a8 8 0 0 1 16 0v3M4 13h4v7H4zM16 13h4v7h-4z"/>',
    cable: '<path d="M5 3h4v6H5zM15 15h4v6h-4zM7 9v2c0 3 10 1 10 4"/>',
    general: '<rect x="6" y="3" width="12" height="18" rx="3"/><path d="M10 7h4m-4 10h4"/>'
  };
  const tieneCodigo = () => Boolean(localStorage.getItem('ttra_descuento_mailing') || localStorage.getItem('ttra_regalo_promo') || localStorage.getItem('ttra_codigo_pendiente'));
  const usdTxt = n => `US$ ${new Intl.NumberFormat('es-AR', { maximumFractionDigits: 2 }).format(n)}`;
  function btn(texto, clase) { const b=document.createElement('button');b.type='button';b.className=clase;b.textContent=texto;return b; }
  function span(texto, clase) {const e=document.createElement('span');e.className=clase;e.textContent=texto;return e;}

  async function obtenerExtras(producto) {
    try {
      const r = await fetch(`/api/sugeridos?producto=${encodeURIComponent(producto.nombre)}`, { cache: 'no-store', signal: typeof AbortSignal !== 'undefined' && AbortSignal.timeout ? AbortSignal.timeout(3500) : undefined });
      if (!r.ok) return { productos: [] };
      const data = await r.json();
      return { productos: Array.isArray(data.productos) ? data.productos.slice(0,3) : [], oferta_cargador: data.oferta_cargador };
    } catch { return { productos: [] }; }
  }

  async function ofrecerComplementos(producto) {
    const oferta=producto.oferta_cargador;
    let actual; try {actual=leer();} catch {return;}
    if(!actual.some(it=>it.nombre===producto.nombre&&!it.sugerido_de))return;
    let cargador=oferta&&cargadoresPendientes(actual,oferta)>0?oferta:null;
    const extrasPromesa=obtenerExtras(producto);
    const inicial=cargador?null:await extrasPromesa;
    const extrasIniciales=inicial?.productos;
    actual=leer();
    if(!cargador&&inicial?.oferta_cargador) {
      actual.filter(it=>it.nombre===producto.nombre&&!it.sugerido_de).forEach(it=>it.promo_cargador=inicial.oferta_cargador.nombre);
      localStorage.setItem(key,JSON.stringify(actual));
      if(cargadoresPendientes(actual,inicial.oferta_cargador)>0)cargador=inicial.oferta_cargador;
    }
    if(!cargador&&!extrasIniciales?.some(p=>!actual.some(it=>it.nombre===p.nombre)))return;
    if(document.querySelector('.ttra-oferta-cargador[open]'))return;
    const dlg=document.createElement('dialog');dlg.className='ttra-oferta-cargador ttra-oferta-sugeridos';
    dlg.setAttribute('aria-label','Completá tu compra');
    const etiqueta=document.createElement('p');etiqueta.className='ttra-oferta-cargador-etiqueta';etiqueta.textContent='Producto agregado al carrito';
    const h=document.createElement('h2');h.textContent='Completá tu compra.';
    const intro=document.createElement('p');intro.className='sugeridos-intro';intro.textContent=`${producto.nombre} ya está en tu carrito.`;
    const grupo=document.createElement('div');grupo.className='sugeridos-grid';
    const titulo=document.createElement('p');titulo.className='sugeridos-titulo';titulo.textContent='Complementos sugeridos';titulo.hidden=true;
    const resumen=document.createElement('p');resumen.className='sugeridos-resumen';resumen.setAttribute('aria-live','polite');
    const acciones=document.createElement('div');acciones.className='ttra-oferta-cargador-acciones';
    const cancelar=btn('Seguir sin extras','');cancelar.value='cancelar';
    const aceptar=btn('Agregar seleccionados','');aceptar.value='aceptar';
    acciones.append(cancelar,aceptar);
    const seleccion=[];const tarjetas=[];
    let permiteDto=!tieneCodigo()&&!actual.some(it=>it.upsell_descuento);
    titulo.textContent=permiteDto?'Complementos sugeridos · US$ 5 de descuento en uno':'Complementos sugeridos';
    function pintar() {
      const elegible=permiteDto?seleccion.find(x=>!x.cargador):null;
      let total=0;
      tarjetas.forEach(t=>{
        const marcado=seleccion.includes(t);
        const dto=elegible===t;
        const precio=t.cargador?Number(t.p.usd):precioSugerido(t.p,dto).usd;
        t.precio.textContent=usdTxt(precio);
        t.boton.textContent=marcado?'✓ Seleccionado':'Agregar';t.boton.setAttribute('aria-pressed',String(marcado));
        if(!t.cargador)t.nota.textContent=dto?'Descuento de US$ 5 aplicado':permiteDto&&!elegible?`${usdTxt(precioSugerido(t.p,true).usd)} con promoción`:'Precio habitual';
        if(marcado)total+=Number(precio);
      });
      resumen.textContent=`${seleccion.length} ${seleccion.length===1?'extra':'extras'} · ${usdTxt(total)}`;
      aceptar.disabled=seleccion.length===0;
    }
    function tarjeta(p, esCargador) {
      const row=document.createElement('div');row.className='sugerido-item'+(esCargador?' sugerido-cargador':'');
      const foto=btn('','sugerido-foto');const nom=p.nombre.replace(/\s*\(premio promocional\)\s*$/i,'');
      const tipo=esCargador?'cargador':/auricular|buds|airpods|audio/i.test(nom)?'audio':/cable/i.test(nom)?'cable':'general';
      foto.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true">'+iconos[tipo]+'</svg><span>Ver foto</span>';
      foto.setAttribute('aria-label',`Ver foto de ${nom}`);
      foto.addEventListener('click',async()=>{ if(window.ttraAbrirImagenProducto){ const ok=await window.ttraAbrirImagenProducto({ ...p,nombre:nom,colores:selector?.value?[selector.value]:p.colores },foto);if(!ok)notificar('Imagen no disponible.',true);}else notificar('Imagen no disponible.',true);});
      const datos=document.createElement('div');datos.className='sugerido-datos';
      if(esCargador)datos.append(span('Cargador · precio promocional','sugerido-alerta'));
      const nombre=span(nom,'sugerido-nombre');
      const precio=span(usdTxt(p.usd),'sugerido-precio');
      const nota=span(esCargador?'Revisá si necesitás el adaptador.':'','sugerido-nota');
      datos.append(nombre,precio,nota);
      let selector=null;
      if(p.colores?.length){selector=document.createElement('select');selector.setAttribute('aria-label',`Color de ${nom}`);p.colores.forEach(c=>{const option=document.createElement('option');option.value=c;option.textContent=c;selector.append(option);});datos.append(selector);}
      const agregar=btn('Agregar','sugerido-agregar');agregar.setAttribute('aria-pressed','false');
      const t={p,cargador:esCargador,precio,nota,boton:agregar,selector};tarjetas.push(t);
      agregar.addEventListener('click',()=>{const i=seleccion.indexOf(t);if(i>=0)seleccion.splice(i,1);else seleccion.push(t);pintar();});
      row.append(foto,datos,agregar);return row;
    }
    dlg.append(etiqueta,h,intro);
    if(cargador){const noIncluido=!/\bcon\s+cargador\b/i.test(producto.nombre);const bloque=document.createElement('p');bloque.className='sugerido-advertencia';bloque.textContent=noIncluido?'Recordá que muchos teléfonos no incluyen cargador en la caja.':'Verificá el cargador incluido con tu equipo.';dlg.append(bloque,tarjeta(cargador,true));}
    dlg.append(titulo,grupo,resumen,acciones);
    function cargarExtras(extras){if(!dlg.open)return;const cart=leer();extras.filter(p=>!cart.some(it=>it.nombre===p.nombre)).slice(0,3).forEach(p=>grupo.append(tarjeta(p,false)));titulo.hidden=!grupo.children.length;pintar();}
    dlg.addEventListener('cancel',e=>e.preventDefault());
    cancelar.addEventListener('click',()=>dlg.close('cancelar'));
    aceptar.addEventListener('click',()=>dlg.close('aceptar'));
    const fin=new Promise(resolve=>dlg.addEventListener('close',()=>{
      try {
        if(dlg.returnValue==='aceptar'){
          const marcados=seleccion.filter(t=>!t.cargador);
          if(seleccion.some(t=>t.cargador))sumarCargador(cargador);
          const cart=leer();
          if(cart.some(it=>it.nombre===producto.nombre&&!it.sugerido_de)){
            let dto=permiteDto&&!tieneCodigo()&&!cart.some(it=>it.upsell_descuento);
            for(const t of marcados){ if(cart.some(it=>it.nombre===t.p.nombre))continue;
              const desc=dto;dto=false;cart.push({nombre:t.p.nombre,color:t.selector?.value||null,...precioSugerido(t.p,desc),cantidad:1,sugerido_de:producto.nombre,upsell_descuento:desc});
            }
            localStorage.setItem(key,JSON.stringify(cart));window.dispatchEvent(new Event('ttra:cart-change'));
            if(marcados.length)notificar('Complementos agregados al carrito.');
          }
        }
      }catch{notificar('No pude sumar los complementos. Probá de nuevo.',true);}
      finally{dlg.remove();resolve();}
    },{once:true}));
    document.body.append(dlg);dlg.showModal();pintar();
    if(extrasIniciales)cargarExtras(extrasIniciales);else extrasPromesa.then(data=>cargarExtras(data.productos)).catch(()=>{});
    return fin;
  }

  async function animar(source) {
    if (!source || document.documentElement.dataset.modo !== 'classic' ||
        window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const target = document.querySelector('.ttra-site-cart, #btn-carrito');
    if (!target || typeof source.animate !== 'function') return;
    const from = source.getBoundingClientRect();
    const to = (target.querySelector('svg') || target).getBoundingClientRect();
    if (!from.width || !from.height || !to.width) return;
    const x = to.left + to.width / 2;
    const y = to.top + to.height / 2;
    const dx = x - from.left - from.width / 2;
    const dy = y - from.top - from.height / 2;
    const ghost = source.cloneNode(true);
    ghost.removeAttribute('id');
    ghost.querySelectorAll('[id], [name]').forEach((element) => {
      element.removeAttribute('id');
      element.removeAttribute('name');
    });
    ghost.classList.add('ttra-cart-flight');
    ghost.setAttribute('aria-hidden', 'true');
    ghost.inert = true;
    Object.assign(ghost.style, {
      left: `${from.left}px`, top: `${from.top}px`,
      width: `${from.width}px`, height: `${from.height}px`,
    });
    const portal = document.createElement('div');
    portal.className = 'ttra-cart-portal';
    portal.setAttribute('aria-hidden', 'true');
    portal.style.left = `${x - 36}px`;
    portal.style.top = `${y - 36}px`;
    document.body.append(ghost, portal);
    source.classList.add('ttra-card-adding');
    try {
      const absorb = ghost.animate([
        { transform: 'translate(0, 0) rotate(0) scale(1)', opacity: 1, filter: 'blur(0)' },
        { transform: `translate(${dx * .18}px, ${dy * .35 - 35}px) rotate(-8deg) scale(.72)`, opacity: .95, offset: .35 },
        { transform: `translate(${dx * .84}px, ${dy * .9}px) rotate(14deg) scale(.17)`, opacity: .85, filter: 'blur(1px)', offset: .8 },
        { transform: `translate(${dx}px, ${dy}px) rotate(42deg) scale(.005)`, opacity: 0, filter: 'blur(3px)' },
      ], { duration: 760, easing: 'cubic-bezier(.4, 0, .65, 1)', fill: 'forwards' });
      const vortex = portal.animate([
        { transform: 'scale(.1) rotate(0deg)', opacity: 0 },
        { transform: 'scale(1) rotate(100deg)', opacity: .95, offset: .45 },
        { transform: 'scale(.95) rotate(220deg)', opacity: 1, offset: .8 },
        { transform: 'scale(0) rotate(300deg)', opacity: 0 },
      ], { duration: 900, easing: 'ease-in-out', fill: 'forwards' });
      vuelo = Promise.all([absorb.finished, vortex.finished]).catch(() => {});
      await Promise.all([absorb.finished, vortex.finished]);
      target.animate([{ transform: 'scale(1)' }, { transform: 'scale(1.12)' }, { transform: 'scale(1)' }], { duration: 220 });
    } catch {
      // Visual effects must never prevent an already-saved addition.
    } finally {
      ghost.remove();
      portal.remove();
      source.classList.remove('ttra-card-adding');
    }
  }

  window.TTRACarrito = { leer, agregar, animar, notificar, precioSugerido, ajustarSugeridos };
})();
