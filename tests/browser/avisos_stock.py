"""Local browser verification; all email/session API calls are mocked."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

BASE = os.environ.get('TTRA_TEST_URL', 'http://127.0.0.1:8042')
OUT = Path(__file__).resolve().parents[2] / 'outputs' / 'avisos-stock'
OUT.mkdir(parents=True, exist_ok=True)
with sync_playwright() as pw:
    browser = pw.chromium.launch()
    for width, theme, logged in [(1440, 'dark', False), (390, 'dark', False), (390, 'light', False), (1440, 'dark', True), (390, 'dark', True)]:
        context = browser.new_context(viewport={'width': width, 'height': 1000}, reduced_motion='reduce', service_workers='block')
        context.add_init_script("sessionStorage.setItem('ttra_portada_vista','1')")
        context.add_init_script("localStorage.setItem('ttra_classic_theme', '"+theme+"')")
        page = context.new_page()
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.route('**/api/avisos-stock/sesion', lambda r: r.fulfill(json={'autenticado': logged}))
        page.goto(BASE, wait_until='domcontentloaded')
        entry = page.locator('#ttra-aviso-stock')
        expect(page.locator('#aviso-stock-form')).to_have_count(0)
        entry.scroll_into_view_if_needed()
        entry.screenshot(path=str(OUT / f'home-{width}-{theme}.png'))
        entry.get_by_role('link').click()
        expect(page).to_have_url(BASE + '/avisos-stock')
        form = page.locator('#aviso-stock-form')
        expect(form.get_by_role('button', name='Enviar aviso')).to_be_enabled()
        if logged:
            expect(form.get_by_label('Tu email')).to_be_hidden()
            expect(form.get_by_text('Te aviso al email de tu cuenta.')).to_be_visible()
        else:
            expect(form.get_by_label('Tu email')).to_be_visible()
            form.get_by_label('Tu email').fill('prueba@example.com')
        form.get_by_label('¿Qué producto buscás?').fill('Quiero un iPhone de 256GB verde')
        form.get_by_label('Color de preferencia').select_option('verde')
        page.screenshot(path=str(OUT / f'form-{width}-{theme}-{"cuenta" if logged else "invitado"}.png'), full_page=True)
        page.route('**/api/avisos-stock', lambda r: r.fulfill(status=503, json={'detail': 'Estoy actualizando el catálogo. Probá de nuevo en unos minutos.'}))
        form.get_by_role('button', name='Enviar aviso').click()
        expect(form.get_by_role('status')).to_contain_text('Probá de nuevo')
        expect(form.get_by_label('¿Qué producto buscás?')).to_have_value('Quiero un iPhone de 256GB verde')
        page.unroute('**/api/avisos-stock')
        bodies = []
        def success(route):
            bodies.append(route.request.post_data_json)
            route.fulfill(json={'estado': 'guardado', 'mensaje': 'Listo. Te aviso por email cuando ingrese. Un solo correo para esta búsqueda.'})
        page.route('**/api/avisos-stock', success)
        form.get_by_role('button', name='Enviar aviso').click()
        expect(form.get_by_role('status')).to_contain_text('Un solo correo')
        assert ('email' not in bodies[0]) if logged else bodies[0]['email'] == 'prueba@example.com'
        form.get_by_role('button', name='Crear otro aviso').click()
        expect(form.get_by_label('¿Qué producto buscás?')).to_be_focused()
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        assert not errors, errors
        context.close()
    # Session check failure is recoverable, never silently treated as a guest.
    context = browser.new_context(service_workers='block')
    page = context.new_page()
    page.route('**/api/avisos-stock/sesion', lambda r: r.fulfill(status=503, json={'detail': 'offline'}))
    page.goto(BASE + '/avisos-stock')
    expect(page.get_by_role('button', name='Enviar aviso')).to_be_disabled()
    expect(page.get_by_role('button', name='Volver a intentar')).to_be_visible()
    page.unroute('**/api/avisos-stock/sesion')
    page.route('**/api/avisos-stock/sesion', lambda r: r.fulfill(json={'autenticado': True}))
    page.get_by_role('button', name='Volver a intentar').click()
    expect(page.get_by_role('button', name='Enviar aviso')).to_be_enabled()
    expect(page.get_by_label('Tu email')).to_be_hidden()
    page.get_by_label('¿Qué producto buscás?').fill('iphone 18')
    page.route('**/api/avisos-stock', lambda r: r.fulfill(status=422, json={'email_requerido': True, 'detail': 'Escribí tu email para recibir el aviso.'}))
    page.get_by_role('button', name='Enviar aviso').click()
    expect(page.get_by_label('Tu email')).to_be_visible()
    expect(page.get_by_label('¿Qué producto buscás?')).to_have_value('iphone 18')
    context.close()
    browser.close()
print('PASS: homepage CTA, public page, guest/account, no-email payload for account, retries/session expiry, mobile/desktop, dark/light')
