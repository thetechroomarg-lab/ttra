// Sin sesión, el ingreso va a la vista en el header, no escondido en el menú de la cuenta.
const header = document.querySelector('body > header');

async function haySesion() {
  try { return (await fetch('/api/me', { cache: 'no-store' })).ok; } catch { return false; }
}

if (header && !(await haySesion())) {
  const ingresar = document.createElement('a');
  ingresar.className = 'ttra-volver ttra-stock-ingresar';
  ingresar.href = '/login.html?volver=%2Favisos-stock';
  ingresar.textContent = 'Iniciar sesión';
  ingresar.addEventListener('click', async (event) => {
    event.preventDefault();
    const { abrirLoginEnPagina } = await import('/login-drawer.js');
    // Al entrar se recarga: el menú de la cuenta y el formulario toman la sesión.
    abrirLoginEnPagina(ingresar, () => location.reload());
  });
  header.insertBefore(ingresar, header.querySelector('.ttra-header-account'));
}
