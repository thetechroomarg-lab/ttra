from pathlib import Path

MIGRACION = Path(__file__).resolve().parents[1] / "supabase/migrations/20261204_consolidar_ignora_borrados.sql"


def test_rpc_no_consolida_con_pedidos_borrados():
    sql = MIGRACION.read_text()
    inicio = sql.index("select * into v_pedido")
    fin = sql.index("for update;", inicio)
    consulta = sql[inicio:fin]
    assert "and borrado_en is null" in consulta
    assert "and recibo_enviado_en is null" in consulta
