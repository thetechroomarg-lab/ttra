import json
from datetime import datetime, timedelta, timezone

from web import resenias

AHORA = datetime(2026, 12, 3, 12, tzinfo=timezone.utc)


def _cruda(nombre, estrellas, texto, publicada):
    return {"name": nombre, "rating": estrellas, "publishTime": publicada,
            "relativePublishTimeDescription": "hace 1 semana",
            "originalText": {"text": texto}, "authorAttribution": {"displayName": f"Autor {nombre}"}}


class _Resp:
    def __init__(self, datos): self._d = datos
    def raise_for_status(self): pass
    def json(self): return self._d


def _falso_google(monkeypatch, reviews):
    monkeypatch.setenv("GOOGLE_PLACE_ID", "PLACE")
    monkeypatch.setattr(resenias.httpx, "get", lambda *a, **k: _Resp(
        {"reviews": reviews, "rating": 4.9, "userRatingCount": 31}))


def test_acumula_reseñas_y_publica_solo_4_y_5_estrellas_con_texto(tmp_path, monkeypatch):
    path = tmp_path / "r.json"
    _falso_google(monkeypatch, [
        _cruda("a", 5, "Excelente atención", "2026-11-30T10:00:00Z"),
        _cruda("b", 2, "Tardó mucho", "2026-11-29T10:00:00Z"),
        _cruda("c", 5, "", "2026-11-28T10:00:00Z"),
        _cruda("d", 4, "Todo bien", "2026-12-01T10:00:00Z"),
    ])
    datos = resenias.publicas(path, "KEY", AHORA)
    assert [r["texto"] for r in datos["resenias"]] == ["Todo bien", "Excelente atención"]
    assert datos["puntaje"] == 4.9 and datos["total"] == 31
    # Una consulta posterior suma las nuevas sin perder las viejas.
    _falso_google(monkeypatch, [_cruda("e", 5, "Muy recomendable", "2026-12-02T10:00:00Z")])
    datos = resenias.publicas(path, "KEY", AHORA + timedelta(hours=7))
    assert len(datos["resenias"]) == 3 and datos["resenias"][0]["texto"] == "Muy recomendable"


def test_no_vuelve_a_pedir_antes_de_6_horas(tmp_path, monkeypatch):
    path = tmp_path / "r.json"
    llamadas = []
    _falso_google(monkeypatch, [_cruda("a", 5, "Bien", "2026-11-30T10:00:00Z")])
    monkeypatch.setattr(resenias.httpx, "get", lambda *a, **k: llamadas.append(1) or _Resp({"reviews": []}))
    resenias.publicas(path, "KEY", AHORA)
    resenias.publicas(path, "KEY", AHORA + timedelta(hours=1))
    assert len(llamadas) == 1


def test_sin_api_key_o_si_google_falla_sirve_lo_guardado_sin_inventar(tmp_path, monkeypatch):
    path = tmp_path / "r.json"
    assert resenias.publicas(path, None, AHORA)["resenias"] == []
    monkeypatch.setenv("GOOGLE_PLACE_ID", "PLACE")
    def falla(*a, **k): raise RuntimeError("sin red")
    monkeypatch.setattr(resenias.httpx, "get", falla)
    assert resenias.publicas(path, "KEY", AHORA)["resenias"] == []
    assert json.loads(path.read_text())["intento"]


def test_card_de_reseña_abre_ventana_flotante_con_solo_cerrar():
    from pathlib import Path
    js = Path("web/static/resenias-home.js").read_text()
    css = Path("web/static/resenias-home.css").read_text()
    assert "ttra-resena-modal" in js and "textContent = 'Cerrar'" in js
    assert js.count("createElement('button')") == 1  # un único botón: Cerrar
    assert "backdrop-filter: blur" in css


def test_ventana_de_reseña_deja_los_gatos_desenfocados_detras():
    from pathlib import Path
    css = Path("web/static/resenias-home.css").read_text()
    assert "body.ttra-resena-abierta #ttra-header-cat-portal { z-index: 9992; }" in css
