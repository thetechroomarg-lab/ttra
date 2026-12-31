// Plan Canje: el cliente elige su iPhone, sube las 8 fotos y me llega la
// solicitud (mail con las fotos + WhatsApp armado). Hace falta cuenta: sin
// sesión se abre el login en esta misma página y las fotos se conservan.
const ROTULOS = ['Frente', 'Reverso', 'Lado izquierdo', 'Lado derecho', 'Borde superior', 'Borde inferior', 'Batería', 'Piezas y servicio'];
// Las dos capturas llevan "Ver pasos": abre la ventana con la ruta en Ajustes.
const AYUDAS = { 'Batería': 'bateria', 'Piezas y servicio': 'piezas' };
const fotos = ROTULOS.map(() => null);
let enviando = false;

const $ = (id) => document.getElementById(id);
const dialogo = $('canje-dialog');
const selector = $('canje-equipo');
const error = $('canje-error');
const botonEnviar = $('canje-enviar');
let tabla = [];

// Cada hueco muestra el dibujo modelo de la lista de la página hasta que se sube la foto.
const modelos = [...document.querySelectorAll('.ttra-canje-fotos-lista svg')];
$('canje-slots').append(...ROTULOS.map((rotulo, i) => {
  const item = document.createElement('li');
  const boton = document.createElement('button');
  boton.type = 'button';
  boton.className = 'canje-slot';
  boton.dataset.slot = String(i);
  const guia = modelos[i]?.cloneNode(true) ?? document.createElement('span');
  guia.classList.add('canje-slot-vacio');
  const nombre = document.createElement('strong');
  nombre.textContent = rotulo;
  boton.append(guia, nombre);
  item.append(boton);
  if (AYUDAS[rotulo]) {
    const info = document.createElement('button');
    info.type = 'button';
    info.className = 'canje-info';
    info.dataset.ayuda = AYUDAS[rotulo];
    info.textContent = 'Ver pasos';
    info.setAttribute('aria-label', `Ver pasos: ${rotulo}`);
    item.append(info);
  }
  return item;
}));

function mostrarError(texto) { error.textContent = texto || ''; }

// Achica la foto en el teléfono: viaja rápido y entra en el mail.
async function comprimir(archivo) {
  const imagen = await createImageBitmap(archivo);
  const escala = Math.min(1, 1600 / Math.max(imagen.width, imagen.height));
  const lienzo = document.createElement('canvas');
  lienzo.width = Math.round(imagen.width * escala);
  lienzo.height = Math.round(imagen.height * escala);
  lienzo.getContext('2d').drawImage(imagen, 0, 0, lienzo.width, lienzo.height);
  const blob = await new Promise((ok) => lienzo.toBlob(ok, 'image/jpeg', 0.8));
  if (!blob) throw new Error('sin blob');
  return new File([blob], 'foto.jpg', { type: 'image/jpeg' });
}

function pintar() {
  document.querySelectorAll('.canje-slot').forEach((boton) => {
    const i = Number(boton.dataset.slot);
    const foto = fotos[i];
    boton.classList.toggle('con-foto', Boolean(foto));
    boton.querySelector('img')?.remove();
    boton.querySelector('.canje-slot-vacio').toggleAttribute('hidden', Boolean(foto));
    if (foto) {
      const img = document.createElement('img');
      img.alt = `${ROTULOS[i]} de tu iPhone`;
      img.src = foto.vista;
      boton.prepend(img);
    }
    boton.setAttribute('aria-label', foto ? `Cambiar la foto: ${ROTULOS[i]}` : `Agregar la foto: ${ROTULOS[i]}`);
  });
  const equipo = tabla.find((fila) => fila.id === selector.value);
  // Cada faltante (caja, cable) baja el valor US$ 15. El servidor recalcula con lo mismo.
  const faltan = [!$('canje-caja').checked && 'sin caja', !$('canje-cable').checked && 'sin cable'].filter(Boolean);
  const bateriaBaja = $('canje-bateria').checked; // menos de 85%: US$ 50 menos
  const valor = equipo ? Math.max(equipo.valor_usd - 15 * faltan.length - (bateriaBaja ? 50 : 0), 0) : 0;
  $('canje-valor').textContent = !equipo ? ''
    : `Te lo tomo a US$ ${valor.toLocaleString('es-AR')}${equipo.toma_como ? `, el precio de ${equipo.toma_como}` : ''}`;
  botonEnviar.disabled = enviando || !equipo || fotos.some((f) => !f);
}

async function cargarFoto(i, archivo) {
  try {
    const comprimida = await comprimir(archivo);
    if (fotos[i]) URL.revokeObjectURL(fotos[i].vista);
    fotos[i] = { archivo: comprimida, vista: URL.createObjectURL(comprimida) };
    mostrarError('');
  } catch {
    mostrarError('No pude leer esa foto. Probá con otra.');
  }
}

async function cargarTabla() {
  if (tabla.length) return;
  try {
    const r = await fetch('/api/canje/tabla');
    tabla = r.ok ? await r.json() : [];
  } catch { tabla = []; }
  selector.append(...tabla.map((fila) => new Option(`${fila.modelo} · ${fila.capacidad}`, fila.id)));
}

async function abrirPanel() {
  await cargarTabla();
  $('canje-formulario').hidden = false;
  $('canje-listo').hidden = true;
  mostrarError('');
  pintar();
  if (!dialogo.open) dialogo.showModal();
}

// El botón de la página abre el panel; las fotos se suben desde ahí, una por hueco.
$('canje-abrir').addEventListener('click', abrirPanel);

let slotActivo = 0;
document.querySelectorAll('.canje-slot').forEach((boton) => boton.addEventListener('click', () => {
  slotActivo = Number(boton.dataset.slot);
  $('canje-archivo-uno').click();
}));
$('canje-archivo-uno').addEventListener('change', async (evento) => {
  const archivo = evento.target.files[0];
  evento.target.value = '';
  if (archivo) await cargarFoto(slotActivo, archivo);
  pintar();
});
selector.addEventListener('change', pintar);
$('canje-caja').addEventListener('change', pintar);
$('canje-cable').addEventListener('change', pintar);
$('canje-bateria').addEventListener('change', pintar);

function cerrarPanel() {
  dialogo.close();
}
$('canje-cancelar').addEventListener('click', cerrarPanel);
$('canje-cerrar').addEventListener('click', () => {
  fotos.forEach((f, i) => { if (f) URL.revokeObjectURL(f.vista); fotos[i] = null; });
  selector.value = '';
  $('canje-caja').checked = false;
  $('canje-cable').checked = false;
  $('canje-bateria').checked = false;
  cerrarPanel();
});

async function hayCuenta() {
  try { return (await fetch('/api/me', { cache: 'no-store' })).ok; } catch { return false; }
}

async function enviar() {
  if (enviando) return;
  mostrarError('');
  // Se bloquea antes de verificar la sesión: un segundo toque mandaba todo de nuevo.
  enviando = true;
  botonEnviar.textContent = 'Enviando…';
  pintar();
  if (!(await hayCuenta())) {
    enviando = false;
    botonEnviar.textContent = 'Enviar';
    pintar();
    // Sin cuenta: login o registro sobre esta página y, al volver, se envía.
    const { abrirLoginEnPagina } = await import('/login-drawer.js');
    dialogo.close();
    abrirLoginEnPagina($('canje-abrir'), async () => { await abrirPanel(); enviar(); });
    return;
  }
  const datos = new FormData();
  datos.append('equipo', selector.value);
  datos.append('con_caja', $('canje-caja').checked ? '1' : '0');
  datos.append('con_cable', $('canje-cable').checked ? '1' : '0');
  datos.append('bateria_80_85', $('canje-bateria').checked ? '1' : '0');
  fotos.forEach((f, i) => datos.append('fotos', f.archivo, `${i + 1}.jpg`));
  try {
    const r = await fetch('/api/canje/solicitudes', { method: 'POST', body: datos });
    const cuerpo = await r.json().catch(() => ({}));
    if (r.status === 401) { enviando = false; botonEnviar.textContent = 'Enviar'; return enviar(); }
    if (!r.ok) throw new Error(cuerpo.error || cuerpo.detail || 'No pude enviar tu solicitud. Probá de nuevo.');
    $('canje-whatsapp').href = cuerpo.whatsapp_url;
    $('canje-formulario').hidden = true;
    $('canje-listo').hidden = false;
    // Igual que al confirmar un pedido: se abre WhatsApp con el mensaje armado.
    window.open(cuerpo.whatsapp_url, '_blank', 'noopener');
  } catch (e) {
    mostrarError(e.message || 'No pude enviar tu solicitud. Probá de nuevo.');
  } finally {
    enviando = false;
    botonEnviar.textContent = 'Enviar';
    pintar();
  }
}
botonEnviar.addEventListener('click', enviar);

// "Cómo obtenerla": ventana con los pasos de la captura. Solo se cierra con el botón (o Esc), no tocando afuera.
const ayuda = $('canje-ayuda');
document.querySelectorAll('.canje-info').forEach((boton) => boton.addEventListener('click', () => {
  ayuda.querySelectorAll('.canje-ayuda-contenido').forEach((bloque) => {
    const activo = bloque.dataset.ayuda === boton.dataset.ayuda;
    bloque.hidden = !activo;
    if (activo) $('canje-ayuda-titulo').textContent = bloque.dataset.titulo;
  });
  ayuda.showModal();
}));
$('canje-ayuda-cerrar').addEventListener('click', () => ayuda.close());
