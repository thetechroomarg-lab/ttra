import httpx

from web import email_util


class _RespuestaOk:
    status_code = 200
    text = ""


def _capturar_envio(monkeypatch):
    capturado = {}

    def post_falso(url, headers, json, timeout):
        capturado["json"] = json
        return _RespuestaOk()

    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setenv("RESEND_API_KEY", "clave-falsa")
    monkeypatch.setattr(httpx, "post", post_falso)
    return capturado


def test_enviar_email_con_reply_to_lo_manda_a_resend(monkeypatch):
    capturado = _capturar_envio(monkeypatch)

    email_util.enviar_email("cliente@x.com", "Asunto", "<p>hola</p>", reply_to="contacto@thetechroomarg.com")

    assert capturado["json"]["reply_to"] == ["contacto@thetechroomarg.com"]


def test_enviar_email_sin_reply_to_no_manda_la_clave(monkeypatch):
    capturado = _capturar_envio(monkeypatch)

    email_util.enviar_email("cliente@x.com", "Asunto", "<p>hola</p>")

    assert "reply_to" not in capturado["json"]


def test_enviar_email_manda_el_content_id_de_las_imagenes_inline(monkeypatch):
    capturado = _capturar_envio(monkeypatch)

    email_util.enviar_email("cliente@x.com", "Asunto", "<img src='cid:sello-lleno-1'>", [
        {"filename": "recibo.pdf", "content": b"%PDF"},
        {"filename": "sello-lleno-1.png", "content": b"png", "content_id": "sello-lleno-1"},
    ])

    pdf, sello = capturado["json"]["attachments"]
    assert "content_id" not in pdf
    assert sello["content_id"] == "sello-lleno-1"


def test_idempotencia_envia_clave_y_devuelve_id(monkeypatch):
    captured = {}
    def fake_post(url, headers, json, timeout):
        captured.update(headers)
        return httpx.Response(200, json={'id': 'email-123'})
    monkeypatch.delenv('PYTEST_CURRENT_TEST', raising=False)
    monkeypatch.setenv('RESEND_API_KEY', 'test-only')
    monkeypatch.setattr(httpx, 'post', fake_post)
    result = email_util.enviar_email('a@example.com', 'Stock', '<p>Stock</p>', idempotency_key='aviso-stock/123')
    assert captured['Idempotency-Key'] == 'aviso-stock/123'
    assert result == 'email-123'
