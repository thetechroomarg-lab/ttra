from web.mailing import seguimiento


def test_mail_de_resenia_tiene_boton_a_google_maps_y_estilo_web():
    cuerpo = seguimiento._html_seguimiento("Ana", "iPhone 15")
    assert 'href="https://maps.app.goo.gl/crMrcybmq8RqQNBq9"' in cuerpo
    assert "Dejar mi reseña" in cuerpo
    assert "THE<br>TECH<br>ROOM<br>ARG" in cuerpo
    assert "Hola, Ana." in cuerpo
