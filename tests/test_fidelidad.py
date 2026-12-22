from tests.fakes_supabase import FakeSupabaseClient
from web import fidelidad


def _cliente(fake, sellos=0, codigo=None, tipo_cliente="minorista"):
    fake.table("clientes").insert({
        "id": "cliente-1", "nombre": "Juan", "apellido": "Pérez", "tipo_cliente": tipo_cliente,
        "sellos_fidelidad": sellos, "fidelidad_ultimo_codigo": codigo,
    }).execute()
    return "cliente-1"


def _leer(fake, cliente_id):
    return fake.table("clientes").select("*").eq("id", cliente_id).execute().data[0]


def test_suma_un_sello_sin_llegar_a_cinco():
    fake = FakeSupabaseClient()
    cliente_id = _cliente(fake, sellos=1)

    resultado = fidelidad.registrar_entrega_completada(fake, cliente_id, 500)

    cliente = _leer(fake, cliente_id)
    assert cliente["sellos_fidelidad"] == 2
    assert cliente["fidelidad_ultimo_codigo"] is None
    assert resultado == {"sellos_fidelidad": 2, "codigo_emitido": None}


def test_cinco_entregas_seguidas_emiten_el_codigo_recien_en_la_quinta():
    fake = FakeSupabaseClient()
    cliente_id = _cliente(fake, sellos=0)

    resultados = [
        fidelidad.registrar_entrega_completada(fake, cliente_id, 500)
        for _ in range(5)
    ]

    assert [r["codigo_emitido"] is not None for r in resultados] == [False] * 4 + [True]
    assert fake.table("codigos_descuento").select("*").execute().data.__len__() == 1


def test_al_llegar_a_cinco_emite_codigo_de_veinte_dolares_y_no_resetea():
    fake = FakeSupabaseClient()
    cliente_id = _cliente(fake, sellos=4)

    resultado = fidelidad.registrar_entrega_completada(fake, cliente_id, 500)

    cliente = _leer(fake, cliente_id)
    assert cliente["sellos_fidelidad"] == 5
    assert cliente["fidelidad_ultimo_codigo"] == resultado["codigo_emitido"]
    codigos = fake.table("codigos_descuento").select("*").eq("code", resultado["codigo_emitido"]).execute().data
    assert {k: v for k, v in codigos[0].items() if k != "aplicado_usd"} == {
        "cliente_id": cliente_id,
        "code": resultado["codigo_emitido"],
        "productos": [],
        "descuento_usd": 20,
        "tope_total_usd": 20,
        "activo": True,
    }


def test_no_suma_de_largo_si_ya_tiene_un_codigo_pendiente():
    fake = FakeSupabaseClient()
    cliente_id = _cliente(fake, sellos=5, codigo="TTRA-PENDIENTE")

    resultado = fidelidad.registrar_entrega_completada(fake, cliente_id, 500)

    cliente = _leer(fake, cliente_id)
    assert cliente["sellos_fidelidad"] == 5
    assert cliente["fidelidad_ultimo_codigo"] == "TTRA-PENDIENTE"
    assert cliente["fidelidad_resto_usd"] == 500
    assert resultado["codigo_emitido"] is None


def test_cliente_inexistente_no_hace_nada():
    fake = FakeSupabaseClient()

    assert fidelidad.registrar_entrega_completada(fake, "no-existe", 500) is None
    assert fake.table("codigos_descuento").select("*").execute().data == []


def test_marcar_codigo_usado_resetea_el_ciclo_si_coincide():
    fake = FakeSupabaseClient()
    cliente_id = _cliente(fake, sellos=5, codigo="TTRA-ABC123")

    reseteo = fidelidad.marcar_codigo_fidelidad_usado(fake, cliente_id, "TTRA-ABC123")

    cliente = _leer(fake, cliente_id)
    assert reseteo is True
    assert cliente["sellos_fidelidad"] == 0
    assert cliente["fidelidad_ultimo_codigo"] is None


def test_marcar_codigo_usado_ignora_codigos_que_no_son_de_fidelidad():
    fake = FakeSupabaseClient()
    cliente_id = _cliente(fake, sellos=5, codigo="TTRA-ABC123")

    reseteo = fidelidad.marcar_codigo_fidelidad_usado(fake, cliente_id, "TTRA-MAILING")

    cliente = _leer(fake, cliente_id)
    assert reseteo is False
    assert cliente["sellos_fidelidad"] == 5
    assert cliente["fidelidad_ultimo_codigo"] == "TTRA-ABC123"


def test_mayorista_no_junta_sellos():
    fake = FakeSupabaseClient()
    cliente_id = _cliente(fake, sellos=4, tipo_cliente="mayorista")

    assert fidelidad.registrar_entrega_completada(fake, cliente_id, 500) is None
    assert _leer(fake, cliente_id)["sellos_fidelidad"] == 4
    assert fake.table("codigos_descuento").select("*").execute().data == []


def test_si_otro_proceso_cambio_el_contador_no_emite_un_segundo_codigo():
    fake = FakeSupabaseClient()
    cliente_id = _cliente(fake, sellos=4)
    tabla = fake.table("clientes")
    select_original = tabla.select

    def select_con_carrera(*args, **kwargs):
        consulta = select_original(*args, **kwargs)
        execute_original = consulta.execute

        def execute():
            resultado = execute_original()
            # Lectura obsoleta: otro envío de recibo ya llevó el contador a 5.
            filas = [dict(f) for f in resultado.data]
            for fila in tabla._filas:
                fila["sellos_fidelidad"] = 5
                fila["fidelidad_ultimo_codigo"] = "TTRA-OTRO"
            resultado.data = filas
            return resultado

        consulta.execute = execute
        return consulta

    tabla.select = select_con_carrera

    resultado = fidelidad.registrar_entrega_completada(fake, cliente_id, 500)

    # Vuelve a leer: no emite otro código y la compra queda guardada.
    assert resultado["codigo_emitido"] is None
    assert fake.table("codigos_descuento").select("*").execute().data == []
    assert tabla._filas[0]["fidelidad_ultimo_codigo"] == "TTRA-OTRO"
    assert tabla._filas[0]["fidelidad_resto_usd"] == 500


def test_menos_de_quinientos_no_completa_sello_y_guarda_el_monto_exacto():
    fake = FakeSupabaseClient()
    cliente_id = _cliente(fake, sellos=0)

    fidelidad.registrar_entrega_completada(fake, cliente_id, 253)

    cliente = _leer(fake, cliente_id)
    assert cliente["sellos_fidelidad"] == 0
    assert cliente["fidelidad_resto_usd"] == 253
    assert fidelidad.tramos_del_resto(cliente["fidelidad_resto_usd"]) == 5


def test_el_sello_se_completa_al_sumar_quinientos_entre_compras():
    fake = FakeSupabaseClient()
    cliente_id = _cliente(fake, sellos=2)

    fidelidad.registrar_entrega_completada(fake, cliente_id, 253.5)
    fidelidad.registrar_entrega_completada(fake, cliente_id, 246.5)

    cliente = _leer(fake, cliente_id)
    assert cliente["sellos_fidelidad"] == 3
    assert cliente["fidelidad_resto_usd"] == 0


def test_una_compra_grande_llena_varios_sellos_y_guarda_lo_que_sobra():
    fake = FakeSupabaseClient()
    cliente_id = _cliente(fake, sellos=1)

    resultado = fidelidad.registrar_entrega_completada(fake, cliente_id, 1320)

    cliente = _leer(fake, cliente_id)
    assert cliente["sellos_fidelidad"] == 3
    assert cliente["fidelidad_resto_usd"] == 320
    assert resultado["codigo_emitido"] is None


def test_lo_que_excede_la_tarjeta_emite_un_solo_premio_y_queda_guardado():
    fake = FakeSupabaseClient()
    cliente_id = _cliente(fake, sellos=4)

    resultado = fidelidad.registrar_entrega_completada(fake, cliente_id, 3200)

    cliente = _leer(fake, cliente_id)
    assert cliente["sellos_fidelidad"] == 5
    assert cliente["fidelidad_resto_usd"] == 2700
    assert resultado["codigo_emitido"]
    assert len(fake.table("codigos_descuento").select("*").execute().data) == 1


def test_con_premio_pendiente_la_compra_se_guarda_para_la_proxima_tarjeta():
    fake = FakeSupabaseClient()
    cliente_id = _cliente(fake, sellos=5, codigo="TTRA-PENDIENTE")

    fidelidad.registrar_entrega_completada(fake, cliente_id, 700)

    cliente = _leer(fake, cliente_id)
    assert cliente["sellos_fidelidad"] == 5
    assert cliente["fidelidad_ultimo_codigo"] == "TTRA-PENDIENTE"
    assert cliente["fidelidad_resto_usd"] == 700
    assert fake.table("codigos_descuento").select("*").execute().data == []


def test_despues_de_usar_el_premio_lo_guardado_pasa_a_la_tarjeta_nueva():
    fake = FakeSupabaseClient()
    cliente_id = _cliente(fake, sellos=5, codigo="TTRA-PENDIENTE")
    fidelidad.registrar_entrega_completada(fake, cliente_id, 700)
    fidelidad.marcar_codigo_fidelidad_usado(fake, cliente_id, "TTRA-PENDIENTE")

    fidelidad.registrar_entrega_completada(fake, cliente_id, 100)

    cliente = _leer(fake, cliente_id)
    assert cliente["sellos_fidelidad"] == 1
    assert cliente["fidelidad_resto_usd"] == 300
