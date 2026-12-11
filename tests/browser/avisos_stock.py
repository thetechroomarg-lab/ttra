"""Local UI verification; all stock submissions intercepted, no real mail."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

BASE = os.environ.get('TTRA_TEST_URL', 'http://127.0.0.1:8041')
OUT = Path(__file__).resolve().parents[2] / 'outputs' / 'avisos-stock'
OUT.mkdir(parents=True, exist_ok=True)
with sync_playwright() as pw:
    browser = pw.chromium.launch()
    for width, theme in [(1440, 'dark'), (390, 'dark'), (390, 'light')]:
        context = browser.new_context(viewport={'width': width, 'height': 1000}, reduced_motion='reduce', service_workers='block')
        context.add_init_script("sessionStorage.setItem('ttra_portada_vista','1')")
        page = context.new_page()
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(BASE, wait_until='domcontentloaded')
        page.evaluate("document.documentElement.dataset.classicTheme = '"+theme+"'")
        section = page.locator('#ttra-aviso-stock')
        section.scroll_into_view_if_needed()
        expect(section).to_be_visible()
        expect(section.get_by_label('¿Qué producto buscás?')).to_be_visible()
        section.get_by_label('¿Qué producto buscás?').fill('iPhone 18 Pro 256GB')
        section.get_by_label('Color de preferencia').select_option('otro')
        section.get_by_label('Nombre del color').fill('Titanio natural')
        section.get_by_label('Tu email').fill('prueba@example.com')
        page.route('**/api/avisos-stock', lambda r: r.fulfill(status=503, json={'detail': 'Estoy actualizando el catálogo. Probá de nuevo en unos minutos.'}))
        section.get_by_role('button', name='Avisame cuando ingrese').click()
        expect(section.get_by_role('status')).to_contain_text('Probá de nuevo')
        expect(section.get_by_label('Tu email')).to_have_value('prueba@example.com')
        assert section.get_by_role('status').bounding_box()['y'] < 800
        page.screenshot(path=str(OUT / f'{width}-{theme}-error.png'))
        page.unroute('**/api/avisos-stock')
        bodies = []
        def success(route):
            bodies.append(route.request.post_data_json)
            route.fulfill(json={'estado': 'guardado', 'mensaje': 'Listo. Te aviso por email cuando ingrese. Un solo correo para esta búsqueda.'})
        page.route('**/api/avisos-stock', success)
        section.get_by_role('button', name='Avisame cuando ingrese').click()
        expect(section.get_by_role('status')).to_contain_text('Un solo correo')
        assert bodies[0]['color'] == 'Titanio natural'
        section.screenshot(path=str(OUT / f'{width}-{theme}-success.png'))
        expect(section.get_by_role('button', name='Crear otro aviso')).to_be_visible()
        section.get_by_role('button', name='Crear otro aviso').click()
        expect(section.get_by_label('¿Qué producto buscás?')).to_be_focused()
        section.screenshot(path=str(OUT / f'{width}-{theme}.png'))
        page.unroute('**/api/avisos-stock')
        page.route('**/api/avisos-stock', lambda r: r.fulfill(json={'estado': 'disponible', 'mensaje': '¡Ya hay una coincidencia disponible!', 'nombre': 'iPhone 15 128GB', 'url': 'https://thetechroomarg.com/?producto=iPhone+15+128GB'}))
        section.get_by_label('¿Qué producto buscás?').fill('iPhone 15')
        section.get_by_label('Tu email').fill('prueba@example.com')
        section.get_by_role('button', name='Avisame cuando ingrese').click()
        expect(section.get_by_role('link', name='Ver iPhone 15 128GB')).to_have_attribute('href', 'https://thetechroomarg.com/?producto=iPhone+15+128GB')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'horizontal overflow'
        assert not errors, errors
        context.close()
    browser.close()
print('Avisos stock: desktop/mobile, light/dark, error/retry/success, custom color and keyboard focus OK')
