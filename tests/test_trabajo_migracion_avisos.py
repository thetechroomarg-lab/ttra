"""Contrato de la migración de avisos de empleo y vencimiento de publicaciones."""
import re
from pathlib import Path

MIGRACION = (Path(__file__).resolve().parent.parent / "supabase" / "migrations"
             / "20261202_avisos_y_vencimiento.sql")


def _sql():
    return MIGRACION.read_text(encoding="utf-8")


def _tabla_sql(nombre):
    m = re.search(r"create table if not exists %s \((.*?)\n\);" % nombre, _sql(), re.S | re.I)
    assert m, f"no encontré la tabla {nombre} en la migración"
    columnas = {}
    for linea in m.group(1).splitlines():
        linea = linea.strip().rstrip(",")
        if not linea or linea.startswith("--"):
            continue
        columnas[linea.split()[0]] = linea.lower()
    return columnas


def test_columnas_not_null_de_avisos_se_cubren_en_crear():
    obligatorias = {
        c for c, d in _tabla_sql("avisos_empleo").items()
        if "not null" in d and "default" not in d and "primary key" not in d
    }
    assert obligatorias == {
        "cliente_id", "puesto", "empresa", "zona", "sueldo", "horario",
        "whatsapp", "email_contacto", "grupo", "vence_en",
    }


def test_vence_en_backfill_y_rls():
    sql = _sql().lower()
    assert "update laburantes set vence_en = now() + interval '60 days' where vence_en is null" in sql
    assert "alter column vence_en set not null" in sql
    assert "alter column vence_en set default now() + interval '60 days'" in sql
    for tabla in ("avisos_empleo", "avisos_reportes"):
        assert f"alter table {tabla} enable row level security" in sql
        assert f"revoke all on {tabla} from anon, authenticated" in sql
