"""Local fixture only: prueba el carrito real y el visor sin pedidos ni emails reales."""
import json, os
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

BASE=os.environ.get('TTRA_TEST_URL','http://127.0.0.1:8018')
OUT=Path(__file__).resolve().parents[2]/'outputs'/'upsell-logistica'
CHARGER={'nombre':'Cargador Apple 20W Original (premio promocional)','usd':20,'pesos':34300,'transferencia':35361}
PHONE={'nombre':'iPhone 17 256GB','categoria':'Apple - iPhone','marca':'Apple','usd':1000,'pesos':1715000,'transferencia':1768042,'colores':['Negro'],'oferta_cargador':CHARGER}
EXTRAS=[{'nombre':'Cable Original Apple 1 metro USB-C a USB-C','categoria':'Accesorios','usd':35,'pesos':60025,'transferencia':61881,'colores':[]},{'nombre':'Noax Auriculares Bluetooth Noax Vox','categoria':'Accesorios','usd':45,'pesos':77175,'transferencia':79562,'colores':[]},{'nombre':'Xiaomi Mi Power Bank 20000mAh BHR9738GL','categoria':'Accesorios','usd':40,'pesos':68600,'transferencia':70722,'colores':[]}]

def api(route):
    path=route.request.url.split('/api/',1)[-1].split('?')[0]
    if path=='me': return route.fulfill(status=401,content_type='application/json',body='{}')
    data={'catalogo':{'secciones':{'Celulares':[PHONE],'Accesorios Celulares':EXTRAS},'modo_precio':'minorista'},'sugeridos':{'productos':EXTRAS},'recomendados':{'productos':[]},'noticias':{'titulares':[]},'cotizacion':{'valor':1715},'domicilios':[]}.get(path,{})
    route.fulfill(content_type='application/json',body=json.dumps(data))

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        browser=pw.chromium.launch()
        for width, height, theme in [(1366,768,'dark'),(390,844,'dark'),(375,667,'light'),(320,568,'light')]:
            context=browser.new_context(viewport={'width':width,'height':height},reduced_motion='reduce',color_scheme=theme)
            context.add_init_script(f"sessionStorage.setItem('ttra_portada_vista','1'); localStorage.setItem('ttra_classic_theme','{theme}')")
            context.route('**/*',lambda route: route.continue_() if route.request.url.startswith(BASE) else route.abort())
            context.route('**/api/**',api)
            page=context.new_page();errors=[];page.on('pageerror',lambda e: errors.append(str(e)))
            page.goto(BASE+'/catalogo',wait_until='domcontentloaded')
            assert page.locator('html').get_attribute('data-classic-theme') in (None,'dark')
            phone=page.locator('#secciones .card').filter(has_text=PHONE['nombre']);expect(phone).to_be_visible()
            select=phone.locator('select');select.select_option('Negro')
            phone.get_by_role('button',name='Agregar al carrito').click()
            dialog=page.locator('dialog.ttra-oferta-sugeridos[open]');expect(dialog).to_be_visible();expect(dialog.locator('.sugerido-item')).to_have_count(4)
            assert dialog.evaluate('(e)=>e.scrollWidth<=e.clientWidth+1')
            assert dialog.evaluate('(e)=>{const c=getComputedStyle(e).backgroundColor.match(/\\d+/g).map(Number);return c.slice(0,3).every(v=>v<100)}')
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
            button=dialog.get_by_role('button',name='Seguir sin extras');rect=button.bounding_box();assert rect and rect['y']>=0 and rect['y']+rect['height']<=height+1,rect
            page.screenshot(path=str(OUT/f'popup-{width}-{theme}.png'))
            dialog.locator('.sugerido-cargador .sugerido-agregar').click();dialog.locator('.sugeridos-grid .sugerido-agregar').first.click()
            expect(dialog.locator('.sugeridos-resumen')).to_contain_text('2 extras')
            photo=dialog.locator('.sugerido-cargador .sugerido-foto');photo.click();visor=page.locator('dialog.ai-visor[open]');expect(visor).to_be_visible();expect(visor.get_by_role('button',name='Cerrar',exact=True)).to_be_visible()
            page.wait_for_function("document.querySelector('.ai-visor-img')?.complete && document.querySelector('.ai-visor-img')?.naturalWidth>0")
            assert visor.evaluate('(e)=>e.scrollWidth<=e.clientWidth+1')
            page.screenshot(path=str(OUT/f'visor-{width}-{theme}.png'))
            visor.get_by_role('button',name='Cerrar',exact=True).click();expect(visor).to_have_count(0);expect(dialog.locator('.sugeridos-resumen')).to_contain_text('2 extras')
            dialog.locator('.sugeridos-grid .sugerido-agregar').nth(1).click()
            dialog.locator('.sugeridos-grid .sugerido-agregar').nth(2).click()
            expect(dialog.locator('.sugeridos-resumen')).to_contain_text('4 extras')
            dialog.get_by_role('button',name='Agregar seleccionados').click();expect(dialog).to_have_count(0)
            page.wait_for_function("JSON.parse(localStorage.getItem('ttra_carrito')).length === 5")
            cart=page.evaluate("JSON.parse(localStorage.getItem('ttra_carrito'))");assert len(cart)==5,cart
            promo=next(x for x in cart if x.get('upsell_descuento'));assert sum(bool(x.get('upsell_descuento')) for x in cart)==1;assert promo['usd']==30 and promo['sugerido_de']==PHONE['nombre'],cart
            assert not errors,errors
            print(f'PASS {width} × {height} {theme}: popup, photo, close, discount, storage')
            context.close()
        browser.close()
if __name__=='__main__': main()
