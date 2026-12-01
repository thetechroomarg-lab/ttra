"""Correcciones de la revisión final de la sección del laburante."""
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from tests.helpers_trabajo import entorno_trabajo, iniciar_sesion
from tests.test_app_trabajo import _campos, _cliente, _publicar, _sembrar
from tests.test_laburantes import PDF, _cliente_fake, _crear
from web import laburantes as lab
from web import rutas_trabajo, trabajo_recordatorios as rec, trabajo_tokens as tok

MIGRACION = Path(__file__).resolve().parent.parent / "supabase" / "migrations" / "20261201_laburantes.sql"


# ── C1: contrato con la migración ──────────────────────────────────────────

def _tabla_sql(nombre):
    sql = MIGRACION.read_text(encoding="utf-8")
    m = re.search(r"create table if not exists %s \((.*?)\n\);" % nombre, sql, re.S | re.I)
    assert m, f"no encontré la tabla {nombre} en la migración"
    columnas = {}
    for linea in m.group(1).splitlines():
        linea = linea.strip().rstrip(",")
        if not linea or linea.startswith("--"):
            continue
        col = linea.split()[0]
        columnas[col] = linea.lower()
    return columnas


def _not_null(nombre):
    return [c for c, d in _tabla_sql(nombre).items() if "not null" in d or "primary key" in d]


def _checks(nombre):
    salida = {}
    for col, definicion in _tabla_sql(nombre).items():
        m = re.search(r"check \(\s*%s in \(([^)]*)\)" % col, definicion)
        if m:
            salida[col] = set(re.findall(r"'([^']*)'", m.group(1)))
    return salida


def _respeta_contrato(tabla, fila):
    for col in _not_null(tabla):
        assert fila.get(col) is not None, f"{tabla}.{col} es NOT NULL y se inserta vacío"
    for col, validos in _checks(tabla).items():
        if fila.get(col) is not None:
            assert fila[col] in validos, f"{tabla}.{col}={fila[col]!r} viola el check"


def test_el_parser_del_contrato_ve_las_columnas_esperadas():
    assert {"confirmada_en", "recordatorios_enviados", "cliente_id"} <= set(_not_null("laburantes"))
    assert _checks("laburantes")["estado"] == {"publicada", "oculta"}
    assert _checks("laburantes")["ocultada_por"] == {"usuario", "admin", "sistema"}
    assert "motivo" in _not_null("laburantes_reportes")


def test_crear_respeta_las_columnas_not_null_de_la_migracion():
    fake = _cliente_fake()
    _crear(fake)
    fila = fake.table("laburantes").select("*").execute().data[0]
    _respeta_contrato("laburantes", fila)
    assert fila["confirmada_en"] == fila["creado_en"]


def test_reportar_respeta_las_columnas_not_null_de_la_migracion():
    fake = _cliente_fake()
    t = _crear(fake)
    lab.reportar(fake, t["id"], "motivo")
    _respeta_contrato("laburantes_reportes", fake.table("laburantes_reportes").select("*").execute().data[0])


@pytest.mark.parametrize("estado,por", [("publicada", "usuario"), ("oculta", "admin"),
                                        ("oculta", "sistema"), ("oculta", "usuario")])
def test_cambiar_estado_respeta_los_checks(estado, por):
    fake = _cliente_fake()
    t = _crear(fake)
    lab.cambiar_estado(fake, t["id"], estado, por)
    _respeta_contrato("laburantes", fake.table("laburantes").select("*").execute().data[0])


# ── I1: reactivar reinicia el ciclo de recordatorios ───────────────────────

BASE = datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc)


def _oculta_por_el_sistema(fake, tid):
    fake.table("laburantes").update({
        "estado": "oculta", "ocultada_por": "sistema", "recordatorios_enviados": 2,
        "ultimo_recordatorio_en": (BASE + timedelta(days=56)).isoformat(),
        "confirmada_en": BASE.isoformat(), "creado_en": BASE.isoformat()}).eq("id", tid).execute()


def _el_cron_no_la_toca(fake, tid):
    enviados = []
    r = rec.enviar_recordatorios(fake, ahora=BASE + timedelta(days=200), base_url="https://x.test",
                                 enviar=lambda *a, **k: enviados.append(a))
    fila = fake.table("laburantes").select("*").eq("id", tid).execute().data[0]
    assert fila["estado"] == "publicada", r
    assert r["ocultadas"] == 0 and not [e for e in enviados if "oculta" in e[1]]


def test_cambiar_estado_publicada_reinicia_confirmacion_y_recordatorios():
    fake = _cliente_fake()
    t = _crear(fake)
    _oculta_por_el_sistema(fake, t["id"])
    fila = lab.cambiar_estado(fake, t["id"], "publicada", "usuario")
    assert fila["recordatorios_enviados"] == 0
    assert fila["confirmada_en"] > BASE.isoformat()


def test_reactivar_desde_el_panel_no_la_vuelve_a_ocultar_el_cron(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    tid = _sembrar(c, fake)
    _oculta_por_el_sistema(fake, tid)
    assert c.post("/api/trabajo/mi-tarjeta/visibilidad", json={"visible": True}).status_code == 200
    _el_cron_no_la_toca(fake, tid)


def test_mostrar_desde_admin_no_la_vuelve_a_ocultar_el_cron(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    tid = _sembrar(c, fake)
    _oculta_por_el_sistema(fake, tid)
    assert c.post("/admin/clientes/login", json={"password": "clave-admin"}).status_code == 200
    assert c.post(f"/admin/trabajo/{tid}/mostrar").status_code == 200
    _el_cron_no_la_toca(fake, tid)


def test_enlace_del_mail_no_la_vuelve_a_ocultar_el_cron(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    monkeypatch.setenv("SESSION_SECRET", "secreto-de-prueba")
    tid = _sembrar(c, fake)
    _oculta_por_el_sistema(fake, tid)
    assert c.post(f"/trabajo/seguir/{tok.crear_token(tid, 'seguir')}").status_code == 200
    _el_cron_no_la_toca(fake, tid)


def test_el_enlace_del_mail_hace_un_solo_update(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    monkeypatch.setenv("SESSION_SECRET", "secreto-de-prueba")
    tid = _sembrar(c, fake)
    _oculta_por_el_sistema(fake, tid)
    tabla = fake.table("laburantes").__class__
    llamadas = []
    original = tabla.update
    monkeypatch.setattr(tabla, "update", lambda self, datos, *a, **k: (llamadas.append(datos), original(self, datos, *a, **k))[1])
    c.post(f"/trabajo/seguir/{tok.crear_token(tid, 'seguir')}")
    assert len(llamadas) == 1


# ── I2: clave de los límites de uso ────────────────────────────────────────

class _Req:
    def __init__(self, peer, xff=None):
        self.client = type("C", (), {"host": peer})() if peer else None
        self.headers = {"x-forwarded-for": xff} if xff is not None else {}


def test_fuera_de_railway_se_ignora_x_forwarded_for(monkeypatch):
    monkeypatch.delenv("RAILWAY_ENVIRONMENT", raising=False)
    monkeypatch.delenv("RAILWAY_PROJECT_ID", raising=False)
    assert rutas_trabajo._ip_trabajo(_Req("10.0.0.1", "1.2.3.4")) == "10.0.0.1"


def test_en_railway_se_usa_la_ultima_entrada_de_x_forwarded_for(monkeypatch):
    monkeypatch.setenv("RAILWAY_ENVIRONMENT", "production")
    assert rutas_trabajo._ip_trabajo(_Req("10.0.0.1", "6.6.6.6, 190.1.2.3")) == "190.1.2.3"
    # un cliente que inyecta entradas a la izquierda no cambia la clave
    a = rutas_trabajo._ip_trabajo(_Req("10.0.0.1", "9.9.9.9, 190.1.2.3"))
    b = rutas_trabajo._ip_trabajo(_Req("10.0.0.1", "8.8.8.8, 7.7.7.7, 190.1.2.3"))
    assert a == b == "190.1.2.3"


def test_en_railway_dos_ips_reales_tienen_claves_distintas(monkeypatch):
    monkeypatch.setenv("RAILWAY_PROJECT_ID", "p")
    assert (rutas_trabajo._ip_trabajo(_Req("10.0.0.1", "190.1.2.3"))
            != rutas_trabajo._ip_trabajo(_Req("10.0.0.1", "190.1.2.4")))


@pytest.mark.parametrize("xff", [None, "", "no-es-ip", "1.2.3.4, basura", "1.2.3.4,"])
def test_en_railway_xff_invalido_cae_al_peer(monkeypatch, xff):
    monkeypatch.setenv("RAILWAY_ENVIRONMENT", "production")
    assert rutas_trabajo._ip_trabajo(_Req("10.0.0.1", xff)) == "10.0.0.1"


def test_el_limite_de_contacto_es_por_ip_real_en_railway(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    monkeypatch.setenv("RAILWAY_ENVIRONMENT", "production")
    tid = _sembrar(c, fake)
    ruta = f"/api/trabajo/tarjetas/{tid}/contacto"
    for _ in range(20):
        assert c.post(ruta, headers={"X-Forwarded-For": "6.6.6.6, 190.7.7.7"}).status_code == 200
    # la misma IP real, aunque cambie lo inyectado, ya está agotada
    assert c.post(ruta, headers={"X-Forwarded-For": "1.1.1.1, 190.7.7.7"}).status_code == 429
    # otra IP real tiene su propio cupo
    assert c.post(ruta, headers={"X-Forwarded-For": "6.6.6.6, 190.8.8.8"}).status_code == 200


# ── M2: autofill "0351 301-7015" ───────────────────────────────────────────

@pytest.mark.parametrize("entrada,esperado", [
    ("0351 301-7015", "3513017015"),
    ("03513017015", "3513017015"),
    ("3513017015", "3513017015"),
    ("351 301-7015", "3513017015"),
])
def test_telefono_con_cero_de_area_se_acepta(entrada, esperado):
    from tests.test_laburantes import _datos
    assert lab.validar_datos(_datos(telefono=entrada))["telefono"] == esperado


@pytest.mark.parametrize("entrada", [
    "13513017015", "0351 15 301-7015", "351 15 301701", "003513017015",
    "35130170", "", "abc",
])
def test_telefono_que_sigue_siendo_error(entrada):
    from tests.test_laburantes import _datos
    with pytest.raises(lab.TarjetaError):
        lab.validar_datos(_datos(telefono=entrada))


# ── M3: ids que no son UUID dan 404 sin tocar la base ──────────────────────

class _BaseProhibida:
    def table(self, *_a, **_k):
        raise AssertionError("no debería consultar la base con un id inválido")


@pytest.mark.parametrize("metodo,ruta", [
    ("post", "/api/trabajo/tarjetas/abc/contacto"),
    ("get", "/api/trabajo/tarjetas/abc/cv"),
    ("post", "/api/trabajo/tarjetas/abc/reportar"),
    ("post", "/admin/trabajo/abc/ocultar"),
    ("post", "/admin/trabajo/abc/mostrar"),
    ("post", "/admin/trabajo/abc/borrar"),
    ("post", "/admin/trabajo/reportes/abc/resolver"),
])
def test_id_que_no_es_uuid_da_404_sin_consultar_la_base(monkeypatch, metodo, ruta):
    c, fake = entorno_trabajo(monkeypatch)
    assert c.post("/admin/clientes/login", json={"password": "clave-admin"}).status_code == 200
    monkeypatch.setattr(fake, "table", _BaseProhibida().table)
    kwargs = {"json": {"motivo": "x"}} if ruta.endswith("reportar") else {}
    r = getattr(c, metodo)(ruta, follow_redirects=False, **kwargs)
    assert r.status_code == 404
    assert r.json()["error"]


def test_id_invalido_no_gasta_cupo_de_limite(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    for _ in range(30):
        assert c.post("/api/trabajo/tarjetas/abc/contacto").status_code == 404
    tid = _sembrar(c, fake)
    assert c.post(f"/api/trabajo/tarjetas/{tid}/contacto").status_code == 200


def test_uuid_valido_inexistente_sigue_dando_404(monkeypatch):
    c, _ = entorno_trabajo(monkeypatch)
    assert c.post(f"/api/trabajo/tarjetas/{uuid.uuid4()}/contacto").status_code == 404
