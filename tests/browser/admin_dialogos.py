"""Browser regression against real HTML with fictional records and intercepted mutations."""
import json
import mimetypes
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect
from pytest import MonkeyPatch
from tests.test_app_saldo_cadete import _clientes
from web import app as appmod

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'outputs' / 'admin-dialogos'
BASE = 'https://admin-fixture.test'


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    monkeypatch = MonkeyPatch()
    fake, admin, cadete = _clientes(monkeypatch)
    hoy = appmod.entregas.ahora_argentina().date().isoformat()
    fake.table('movimientos_cadete').insert({'id':'demo-mov','tipo':'tarea','referencia_id':'demo-ref','descripcion':'Movimiento de prueba','monto_ars':6000,'creado_en':hoy+'T15:00:00+00:00'}).execute()
    fake.table('tareas_entrega').insert({'id':'demo-tarea','fecha_entrega':hoy,'titulo':'Tarea de prueba','nota':'Descripción demo','orden':1}).execute()
    fake.table('clientes').insert({'id':'demo-cliente','nombre':'Cliente de prueba','celular':'3510000000','email':'demo@example.invalid','provincia':'Córdoba'}).execute()
    fake.table('pagos_cadete').insert({'id':'demo-pago','monto_ars':1000,'creado_en':hoy+'T10:00:00+00:00','movimientos':0,'cadete':'alejo'}).execute()
    pages = {path: admin.get(path).text for path in ('/admin/cadete/saldo','/admin/clientes')}
    pages['/admin/cadete'] = cadete.get('/admin/cadete').text
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for width,height in [(1366,768),(390,844),(320,568)]:
            ctx = browser.new_context(viewport={'width':width,'height':height},color_scheme='light',reduced_motion='reduce',service_workers='block')
            mutations=[]; natives=[]; errors=[]
            def route(r):
                u=urlsplit(r.request.url)
                if u.hostname!='admin-fixture.test': return r.abort()
                if r.request.method!='GET':
                    mutations.append((r.request.method,u.path,r.request.post_data or ''))
                    # No actual transactions are sent. Error exercises restore/notice.
                    return r.fulfill(status=400,content_type='application/json',body=json.dumps({'error':'Error de prueba'}))
                if u.path in pages: return r.fulfill(content_type='text/html; charset=utf-8',body=pages[u.path])
                static=ROOT/'web'/'static'/u.path.lstrip('/')
                if static.is_file() and static.suffix in ('.js','.css','.woff2','.png','.svg','.webmanifest'):
                    return r.fulfill(path=str(static),content_type=mimetypes.guess_type(static.name)[0] or 'application/octet-stream')
                return r.fulfill(content_type='application/json',body='{}')
            ctx.route('**/*',route)
            page=ctx.new_page();page.on('dialog',lambda d:(natives.append(d.type),d.dismiss()));page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(BASE+'/admin/cadete/saldo',wait_until='domcontentloaded')
            select=page.get_by_role('button',name='Elegir comprobante');expect(select).to_be_visible()
            expect(page.locator('#pago-comprobante')).to_be_hidden()
            with page.expect_file_chooser() as chooser:
                select.click()
            chooser.value.set_files({'name':'comprobante-demo.pdf','mimeType':'application/pdf','buffer':b'%PDF-1.4\nprueba'})
            expect(page.locator('#pago-nombre-comprobante')).to_have_text('comprobante-demo.pdf')
            page.screenshot(path=str(OUT/f'archivo-{width}.png'))
            pagar=page.get_by_role('button',name='Registrar pago');pagar.click()
            dlg=page.locator('dialog.admin-dialogo[open]');expect(dlg).to_be_visible()
            expect(dlg).to_contain_text('¿Cuánto le transferiste?')
            assert dlg.evaluate('(d)=>d.scrollWidth<=d.clientWidth+1')
            assert dlg.evaluate('(d)=>getComputedStyle(d).backgroundColor.match(/\\d+/g).slice(0,3).every(v=>Number(v)<100)')
            page.screenshot(path=str(OUT/f'monto-{width}.png'))
            dlg.get_by_role('button',name='Cancelar').click();expect(dlg).to_have_count(0);assert not mutations
            pagar.click();dlg.locator('input').fill('0');dlg.get_by_role('button',name='Enviar').click();expect(dlg).to_contain_text('Ingresá un monto mayor a cero');dlg.get_by_role('button',name='Entendido').click();assert not mutations
            pagar.click();dlg.locator('input').fill('5.300');dlg.get_by_role('button',name='Enviar').click();expect(dlg).to_contain_text('¿Registrar un pago de $ 5.300?');expect(dlg).to_contain_text('le seguís debiendo $ 700');page.screenshot(path=str(OUT/f'confirmar-{width}.png'));dlg.get_by_role('button',name='Cancelar').click();assert not mutations
            pagar.click();dlg.locator('input').fill('7.000');dlg.get_by_role('button',name='Enviar').click();expect(dlg).to_contain_text('tu saldo a favor queda en $ 1.000');dlg.get_by_role('button',name='Aceptar').click();expect(dlg).to_contain_text('Error de prueba');assert len(mutations)==1 and mutations[0][:2]==('POST','/admin/cadete/movimientos/pagar');assert '7000' in mutations[0][2] and 'comprobante-demo.pdf' in mutations[0][2];dlg.get_by_role('button',name='Entendido').click();expect(pagar).to_be_enabled()
            # Edit/borrar use exact previous PUT/DELETE pathways, but cancel has no side effect.
            page.get_by_role('button',name='Editar monto').click();expect(dlg.locator('input')).to_have_value('6000');dlg.get_by_role('button',name='Cancelar').click();assert len(mutations)==1
            page.get_by_role('button',name='Borrar',exact=True).click();expect(dlg).to_contain_text('¿Borrar este movimiento?');dlg.get_by_role('button',name='Cancelar').click();assert len(mutations)==1
            page.goto(BASE+'/admin/clientes',wait_until='domcontentloaded')
            edit=page.locator('.btn-editar-texto-tarea').first;expect(edit).to_be_visible();edit.click();expect(dlg.locator('input')).to_have_value('Tarea de prueba');dlg.locator('input').fill('Título modificado');dlg.get_by_role('button',name='Aceptar').click();expect(dlg.locator('input')).to_have_value('Descripción demo');dlg.get_by_role('button',name='Cancelar').click();assert len(mutations)==1
            # Enlace en el editor conserva la selección original tras el panel flotante.
            page.locator('a[href="#clientes"]').click()
            page.locator('.cliente-check').first.check()
            page.locator('#btn-mail-masivo').click()
            expect(page.locator('#modal-mail')).to_be_visible()
            assert page.locator('#salir').evaluate('(e)=>!!e.closest("[inert]")'), 'El fondo debe quedar inerte'
            assert page.locator('#modal-mail').evaluate('(e)=>getComputedStyle(e).backdropFilter.includes("blur")')
            # Intentar enfocar una acción de fondo no puede sacar el foco del panel.
            page.locator('#salir').evaluate('(e)=>e.focus()')
            assert page.evaluate('!!document.activeElement.closest("#modal-mail")')
            for _ in range(9):
                page.keyboard.press('Tab')
                assert page.evaluate('!!document.activeElement.closest("#modal-mail")')
            editor=page.locator('#mail-mensaje');editor.fill('Texto de prueba')
            editor.evaluate('(e)=>{const r=document.createRange();r.selectNodeContents(e);const s=getSelection();s.removeAllRanges();s.addRange(r)}')
            page.locator('#mail-agregar-link').click();expect(dlg).to_contain_text('Pegá el enlace');dlg.locator('input').fill('https://example.invalid/demo');dlg.get_by_role('button',name='Aceptar').click();expect(editor.locator('a')).to_have_text('Texto de prueba');expect(editor.locator('a')).to_have_attribute('href','https://example.invalid/demo')
            page.locator('#mail-cancelar').click();assert len(mutations)==1
            expect(page.locator('#modal-mail')).to_be_hidden()
            assert not page.locator('#salir').evaluate('(e)=>!!e.closest("[inert]")')
            # Panel de Plan Canje situado dentro de una sección, no en la raíz.
            page.locator('a[href="#canjes"]').click()
            page.locator('#canje-modal-publicar').evaluate('(e)=>e.hidden=false')
            expect(page.locator('#canje-modal-publicar')).to_be_visible()
            assert page.locator('#salir').evaluate('(e)=>!!e.closest("[inert]")')
            assert not page.locator('#canje-publicar-usd').evaluate('(e)=>!!e.closest("[inert]")')
            page.locator('#canje-modal-publicar .canje-modal-cancelar').click()
            expect(page.locator('#canje-modal-publicar')).to_be_hidden()
            assert not page.locator('#salir').evaluate('(e)=>!!e.closest("[inert]")')
            # Un upload de comprobante antiguo conserva exactamente la ruta y FormData.
            page.goto(BASE+'/admin/cadete/saldo',wait_until='domcontentloaded')
            with page.expect_file_chooser() as chooser:
                page.get_by_role('button',name='Subir comprobante').click()
            chooser.value.set_files({'name':'viejo-demo.pdf','mimeType':'application/pdf','buffer':b'%PDF-1.4\nprueba'})
            expect(dlg).to_contain_text('Error de prueba');assert len(mutations)==2 and mutations[-1][:2]==('POST','/admin/cadete/pagos/demo-pago/comprobante') and 'viejo-demo.pdf' in mutations[-1][2];dlg.get_by_role('button',name='Entendido').click()
            assert not natives,natives
            assert not errors,errors
            print(f'PASS {width} × {height}: selector, pago, cancelaciones, errores, edición de tarea, sin ventanas nativas')
            ctx.close()
        browser.close()
    monkeypatch.undo()

if __name__=='__main__': main()
