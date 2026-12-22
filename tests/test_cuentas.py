import pytest

from tests.fakes_supabase import FakeSupabaseClient
from web import cuentas


def test_normalizar_celular_saca_el_codigo_de_pais_argentino():
    """"+543513017015" y "3513017015" son el mismo número de celular — sin
    esto, se migran/registran como dos clientes distintos."""
    assert cuentas.normalizar_celular("+543513017015") == "3513017015"
    assert cuentas.normalizar_celular("543513017015") == "3513017015"
    assert cuentas.normalizar_celular("3513017015") == "3513017015"


def test_normalizar_celular_no_toca_numeros_que_no_empiezan_con_54():
    assert cuentas.normalizar_celular("351 123-4567") == "3511234567"


def test_capitalizar_nombre_y_apellido_normaliza_cada_palabra():
    assert cuentas.capitalizar_nombre("  roDRIGO   martin ") == "Rodrigo Martin"
    assert cuentas.capitalizar_nombre("pERez pelossi") == "Perez Pelossi"


def test_registrar_cliente_exitoso():
    client = FakeSupabaseClient()
    cliente = cuentas.registrar_cliente(
        client, "Ana", "Gómez", "351 123-4567", "ana@x.com", "clave1234"
    )
    assert cliente["nombre"] == "Ana"
    assert cliente["apellido"] == "Gómez"
    assert cliente["celular"] == "3511234567"  # normalizado, sin espacios ni guiones
    assert cliente["email"] == "ana@x.com"
    assert cliente["id"]  # uuid propio asignado
    assert cliente["requiere_confirmacion_email"] is False


def test_registrar_y_actualizar_cliente_capitalizan_nombre_y_apellido():
    client = FakeSupabaseClient()
    cliente = cuentas.registrar_cliente(
        client, "roDRIGO martin", "pERez pelossi", "3511234567", "rodrigo@x.com", "clave1234"
    )
    assert cliente["nombre"] == "Rodrigo Martin"
    assert cliente["apellido"] == "Perez Pelossi"

    actualizado = cuentas.actualizar_cliente(
        client, cliente["id"], "jULIETA", "isRAILEVICH", "3511234567"
    )
    assert actualizado["nombre"] == "Julieta"
    assert actualizado["apellido"] == "Israilevich"


def test_registrar_cliente_pasa_redirect_de_confirmacion_y_detecta_pendiente():
    client = FakeSupabaseClient()
    client.auth.next_sign_up_session = None

    cliente = cuentas.registrar_cliente(
        client,
        "Ana",
        "Gómez",
        "351 123-4567",
        "ana@x.com",
        "clave1234",
        email_redirect_to="https://thetechroomarg.com/login.html",
    )

    assert cliente["requiere_confirmacion_email"] is True
    assert client.auth.last_sign_up_payload["options"]["email_redirect_to"] == (
        "https://thetechroomarg.com/login.html"
    )


def test_registrar_cliente_celular_duplicado_de_cuenta_ya_activa():
    client = FakeSupabaseClient()
    cuentas.registrar_cliente(client, "Ana", "Gómez", "3511234567", "ana@x.com", "clave1234")
    with pytest.raises(cuentas.CelularDuplicadoError):
        cuentas.registrar_cliente(client, "Otra", "Persona", "3511234567", "otra@x.com", "clave1234")


def test_registrar_cliente_email_duplicado():
    client = FakeSupabaseClient()
    cuentas.registrar_cliente(client, "Ana", "Gómez", "3511234567", "ana@x.com", "clave1234")
    with pytest.raises(cuentas.EmailDuplicadoError):
        cuentas.registrar_cliente(client, "Otra", "Persona", "3519999999", "ana@x.com", "clave1234")


def test_registrar_cliente_no_vincula_lead_por_telefono_sin_verificar():
    client = FakeSupabaseClient()
    client.table("clientes").insert({
        "id": "id-lead-1", "auth_id": None, "nombre": "Ana", "apellido": "",
        "celular": "3511234567", "email": "",
    }).execute()
    with pytest.raises(cuentas.CelularDuplicadoError):
        cuentas.registrar_cliente(client, "Ana", "Gómez", "3511234567", "ana@x.com", "clave1234")
    row = client.table("clientes").select("*").eq("id", "id-lead-1").execute().data[0]
    assert row["auth_id"] is None and row["email"] == ""


def test_registrar_cliente_hace_rollback_si_falla_el_perfil():
    client = FakeSupabaseClient()

    def _insert_que_falla(_payload):
        raise Exception("boom: fila inválida")

    client.table("clientes").insert = _insert_que_falla
    with pytest.raises(cuentas.CelularDuplicadoError):
        cuentas.registrar_cliente(client, "Ana", "Gómez", "3511234567", "ana@x.com", "clave1234")
    # El usuario de auth no debe quedar húmedo tras el rollback.
    assert "ana@x.com" not in client.auth._usuarios_por_email


def test_login_cliente_correcto():
    client = FakeSupabaseClient()
    cuentas.registrar_cliente(client, "Ana", "Gómez", "3511234567", "ana@x.com", "clave1234")
    cliente = cuentas.login_cliente(client, client, "ana@x.com", "clave1234")
    assert cliente is not None
    assert cliente["nombre"] == "Ana"


def test_login_cliente_password_incorrecta():
    client = FakeSupabaseClient()
    cuentas.registrar_cliente(client, "Ana", "Gómez", "3511234567", "ana@x.com", "clave1234")
    assert cuentas.login_cliente(client, client, "ana@x.com", "otraclave") is None


def test_login_cliente_sin_cuenta():
    client = FakeSupabaseClient()
    assert cuentas.login_cliente(client, client, "nadie@x.com", "loquesea") is None


def test_login_cliente_propaga_error_que_no_es_de_credencial():
    """Si Supabase está caído (timeout, conexión rechazada, etc.), no hay que
    disfrazarlo de "usuario no encontrado": hay que dejarlo propagar para que
    el endpoint de arriba lo distinga y devuelva un 503 en vez de un 401."""
    client = FakeSupabaseClient()

    def _sign_in_roto(_credenciales):
        raise Exception("connection timed out")

    client.auth.sign_in_with_password = _sign_in_roto
    with pytest.raises(Exception, match="connection timed out"):
        cuentas.login_cliente(client, client, "ana@x.com", "clave1234")


def test_login_cliente_email_no_confirmado_levanta_error_especifico():
    """Si Supabase tiene la confirmación de email activada (el default en
    proyectos nuevos) y el usuario todavía no confirmó, sign_in_with_password
    falla con un mensaje que menciona "confirm" — hay que distinguirlo de una
    contraseña incorrecta para poder mostrar un mensaje útil."""
    client = FakeSupabaseClient()

    def _sign_in_no_confirmado(_credenciales):
        raise Exception("Email not confirmed")

    client.auth.sign_in_with_password = _sign_in_no_confirmado
    with pytest.raises(cuentas.EmailNoConfirmadoError):
        cuentas.login_cliente(client, client, "ana@x.com", "clave1234")


def test_registrar_cliente_insert_falla_por_email_duplicado():
    """Caso concreto: el INSERT final falla por una violación de unique de
    email que no fue detectada por los chequeos previos (p. ej. condición de
    carrera). Debe levantarse EmailDuplicadoError, no CelularDuplicadoError,
    y el usuario de auth recién creado debe hacer rollback."""
    client = FakeSupabaseClient()

    # Monkeypatchea insert para simular falla de unique constraint en email
    original_table = client.table

    def patched_table(nombre):
        tabla = original_table(nombre)
        if nombre == "clientes":
            def failing_insert(_payload):
                raise Exception('duplicate key value violates unique constraint "clientes_email_key"')
            tabla.insert = failing_insert
        return tabla

    client.table = patched_table

    with pytest.raises(cuentas.EmailDuplicadoError):
        cuentas.registrar_cliente(
            client, "Otra", "Persona", "3519999999", "x@example.com", "clave1234"
        )
    # El usuario de auth debe haber hecho rollback
    assert "x@example.com" not in client.auth._usuarios_por_email


def test_registrar_cliente_no_vincula_fila_invitada_solo_por_email():
    """Un email por sí solo NO alcanza para reclamar una fila existente: si
    alcanzara, cualquiera que supiera el email de un cliente migrado podría
    registrarse con ese email y "robar" su fila (nombre, celular, pedidos)
    sin ninguna verificación de que es su dueño real. La vinculación de una
    fila invitada es solo por celular (ver test de arriba)."""
    client = FakeSupabaseClient()
    client.table("clientes").insert({
        "id": "id-mayorista-1", "auth_id": None, "nombre": "Mayorista Uno", "apellido": "",
        "celular": "pendiente-xxx", "email": "mayorista@x.com", "tipo_cliente": "mayorista",
    }).execute()

    cliente = cuentas.registrar_cliente(
        client, "Impostor", "Impostor", "3512223344", "mayorista@x.com", "clave1234"
    )

    # Se crea una fila NUEVA, distinta de la del mayorista — no se tocó su fila.
    assert cliente["id"] != "id-mayorista-1"
    filas = client.table("clientes").select("*").eq("celular", "pendiente-xxx").execute().data
    assert len(filas) == 1
    assert filas[0]["id"] == "id-mayorista-1"
    assert filas[0]["auth_id"] is None  # la fila del mayorista sigue intacta, sin dueño

    # Nota: en la práctica esto no llega a pasar en absoluto, porque el
    # email ya está en uso por la fila del mayorista y `EmailDuplicadoError`
    # (arriba, test_registrar_cliente_email_duplicado) actúa primero SI ese
    # email ya tiene una cuenta de Supabase Auth real asociada. Este test usa
    # un doble que no simula ese chequeo cruzado; lo importante acá es
    # documentar que el criterio de vinculación en sí no acepta el email
    # como prueba de identidad.


def test_resetear_password_cliente_genera_una_password_nueva():
    client = FakeSupabaseClient()
    cliente = cuentas.registrar_cliente(
        client, "Ana", "Gómez", "3511234567", "ana@x.com", "claveVieja1"
    )

    resultado = cuentas.resetear_password_cliente(client, cliente["id"])

    assert resultado["email"] == "ana@x.com"
    assert resultado["password"] != "claveVieja1"
    assert len(resultado["password"]) == 12
    # La password vieja ya no sirve, la nueva sí.
    assert cuentas.login_cliente(client, client, "ana@x.com", "claveVieja1") is None
    assert cuentas.login_cliente(client, client, "ana@x.com", resultado["password"]) is not None


def test_resetear_password_cliente_inexistente():
    client = FakeSupabaseClient()
    with pytest.raises(ValueError):
        cuentas.resetear_password_cliente(client, "id-que-no-existe")


def test_resetear_password_cliente_sin_cuenta_activa():
    """Un lead invitado (sin auth_id, nunca se registró) no tiene password
    que resetear."""
    client = FakeSupabaseClient()
    client.table("clientes").insert({
        "id": "id-lead-1", "auth_id": None, "nombre": "Lead", "apellido": "",
        "celular": "3510000000", "email": "lead@x.com",
    }).execute()

    with pytest.raises(ValueError):
        cuentas.resetear_password_cliente(client, "id-lead-1")


def test_resetear_password_marca_debe_cambiar_password():
    client = FakeSupabaseClient()
    cliente = cuentas.registrar_cliente(
        client, "Ana", "Gómez", "3511234567", "ana@x.com", "claveVieja1"
    )

    temporal = cuentas.resetear_password_cliente(client, cliente["id"])["password"]

    perfil = cuentas.login_cliente(client, client, "ana@x.com", temporal)
    assert perfil["debe_cambiar_password"] is True


def test_cambiar_password_obligatorio_limpia_la_flag_y_actualiza_la_password():
    client = FakeSupabaseClient()
    cliente = cuentas.registrar_cliente(
        client, "Ana", "Gómez", "3511234567", "ana@x.com", "claveVieja1"
    )
    temporal = cuentas.resetear_password_cliente(client, cliente["id"])["password"]

    cuentas.cambiar_password_obligatorio(client, cliente["id"], "claveNuevaElegida1")

    # La temporal ya no sirve, la elegida por el usuario sí, y la flag se limpió.
    assert cuentas.login_cliente(client, client, "ana@x.com", temporal) is None
    perfil = cuentas.login_cliente(client, client, "ana@x.com", "claveNuevaElegida1")
    assert perfil is not None
    assert perfil["debe_cambiar_password"] is False


def test_cambiar_password_obligatorio_cliente_inexistente():
    client = FakeSupabaseClient()
    with pytest.raises(ValueError):
        cuentas.cambiar_password_obligatorio(client, "id-que-no-existe", "claveNueva1")


def test_obtener_cliente_incluye_estado_de_fidelidad():
    fake = FakeSupabaseClient()
    fake.table("clientes").insert({
        "id": "cliente-1", "nombre": "Juan", "apellido": "Pérez",
        "sellos_fidelidad": 3, "fidelidad_ultimo_codigo": "TTRA-X",
    }).execute()

    perfil = cuentas.obtener_cliente(fake, "cliente-1")

    assert perfil["sellos_fidelidad"] == 3
    assert perfil["fidelidad_ultimo_codigo"] == "TTRA-X"


def test_obtener_cliente_sin_columnas_de_fidelidad_arranca_en_cero():
    fake = FakeSupabaseClient()
    fake.table("clientes").insert({"id": "cliente-1", "nombre": "Juan", "apellido": "Pérez"}).execute()

    perfil = cuentas.obtener_cliente(fake, "cliente-1")

    assert perfil["sellos_fidelidad"] == 0
    assert perfil["fidelidad_resto_usd"] == 0
    assert perfil["fidelidad_ultimo_codigo"] is None


# ---- eliminar_cliente y la tarjeta de la bolsa de trabajo ----

def _cliente_con_storage():
    from tests.helpers_trabajo import FakeStorageTrabajo
    client = FakeSupabaseClient()
    client.storage = FakeStorageTrabajo()
    cliente = cuentas.registrar_cliente(
        client, "Ana", "Gómez", "351 123-4567", "ana@x.com", "clave1234"
    )
    return client, cliente


def _filas_tarjetas(client):
    return client.table("laburantes").select("*").execute().data


def test_eliminar_cliente_borra_su_tarjeta_y_su_cv():
    from web import laburantes
    client, cliente = _cliente_con_storage()
    laburantes.crear(client, cliente["id"], {"nombre": "Ana Gómez"}, b"%PDF-1.4 cv")
    assert len(client.storage.guardados) == 1

    cuentas.eliminar_cliente(client, cliente["id"])

    assert client.storage.guardados == {}
    assert _filas_tarjetas(client) == []
    assert client.table("clientes").select("*").eq("id", cliente["id"]).execute().data == []


def test_eliminar_cliente_sin_tarjeta_sigue_funcionando():
    client, cliente = _cliente_con_storage()

    cuentas.eliminar_cliente(client, cliente["id"])

    assert client.table("clientes").select("*").eq("id", cliente["id"]).execute().data == []


def test_eliminar_cliente_sigue_aunque_falle_el_borrado_del_cv(monkeypatch, caplog):
    from web import laburantes
    client, cliente = _cliente_con_storage()

    def _falla(*_args, **_kwargs):
        raise RuntimeError("storage caído")

    monkeypatch.setattr(laburantes, "borrar_de_cliente", _falla)

    with caplog.at_level("ERROR"):
        cuentas.eliminar_cliente(client, cliente["id"])

    assert client.table("clientes").select("*").eq("id", cliente["id"]).execute().data == []
    assert cliente["id"] in caplog.text
