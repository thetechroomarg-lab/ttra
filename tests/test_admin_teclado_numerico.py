from pathlib import Path
import re
ROOT = Path(__file__).resolve().parents[1]


def test_campos_de_importes_solicitan_teclado_numerico():
    app = (ROOT / 'web/app.py').read_text()
    assert re.search(r'id="saldo-favor-monto"[^>]*inputmode="decimal"', app)
    assert re.search(r'id="mov-monto"[^>]*inputmode="numeric"', app)
    assert re.search(r'input\.type = "number";\s*input\.inputMode = "decimal";', app)
    assert re.search(r'id="alta-celular"[^>]*inputmode="numeric"', app)
    assert 'TTRAdminPedir(`¿Cuánto le transferiste? ${{situacion}} Ingresá pesos enteros, sin puntos ni comas.`, "", "Enviar", "numeric")' in app
    assert 'TTRAdminPedir("Nuevo monto en pesos (sin puntos ni comas)", b.dataset.monto, "Enviar", "numeric")' in app


def test_todos_los_inputs_number_explicitan_el_teclado():
    for p in [ROOT/'web/app.py', *list((ROOT/'web/ui').glob('*.html')), *list((ROOT/'web/static').glob('*.html')), *list((ROOT/'web').glob('paginas_*.py'))]:
        for campo in re.findall(r'<input\b[^<>]*type=[\"\']number[\"\'][^<>]*>', p.read_text()):
            assert re.search(r'inputmode=[\"\'](?:numeric|decimal)[\"\']', campo), (str(p), campo)
