"""Servidor de prueba de la Sección del laburante, con base de datos FALSA.

Usa una base en memoria (nada toca producción, no se manda ningún mail) y carga
12 tarjetas de candidatos y 9 avisos de empleo de ejemplo (uno de ellos ya vencido,
para comprobar que no sale en la lista pública). Sirve para ver y probar /trabajo sin riesgo: la app
normal lee web/.env, que apunta a la base de producción.

Cómo usarlo (desde la raíz del repo):

    .venv/bin/python scripts/dev_trabajo_fake.py

Variables opcionales:
    DEV_PORT   puerto (default 8010)
    DEV_HOST   host (default 127.0.0.1). Con 0.0.0.0 el atajo /dev-login queda
               abierto a toda la red local: usarlo solo en una red de confianza.

URLs:
    /                 home (con el módulo del laburante)
    /trabajo          la sección, con las pestañas Busco Laburo / Busco Empleado
    /trabajo#laburo   abre directo la pestaña Busco Laburo (avisos de empleo)
    /trabajo#empleado abre directo la pestaña Busco Empleado (tarjetero de candidatos)
    /dev-login        entra como el cliente de prueba (dueño de 3 avisos) y va a /trabajo
    /dev-login2       entra como el segundo cliente de prueba (2 avisos, sin tarjeta) y va a /trabajo
    /dev-logout       cierra esa sesión
    /dev-admin        entra al panel como admin (sin clave) y va a /admin/trabajo
    /dev-correos      JSON con los mails que la app "mandó" (quedan capturados)
    /dev-envejecer    vence todas las tarjetas y todos los avisos (para ver cómo se renuevan)

Los límites de login se guardan en un archivo temporal, no en web/.security/.
Todo lo que empieza con /dev- existe solo en este script y desaparece al cerrarlo.
"""
import atexit
import os
import shutil
import sys
import tempfile
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PDF = b"%PDF-1.4\n%dev\n"
PERFIL_BASE = {"jornada": ["Tiempo completo"], "turnos": ["Mañana"], "inicio": "Ahora mismo",
               "modalidad": "Presencial", "movilidad": ["Transporte público"]}


def _ejemplos(ruta):
    return [
        ("Lucía Gómez", "3515550101", "Nueva Córdoba, Córdoba", "Barista con 2 años de experiencia en café de especialidad. Me gusta atender y soy puntual.", ruta("Gastronomía"), None, None, {**PERFIL_BASE, "turnos": ["Mañana", "Tarde"], "experiencia": "1 a 3 años"}),
        ("Marcos Ledesma", "3515550102", "Alta Gracia", "Electricista matriculado. Instalaciones, tableros y arreglos en el día.", ruta("Oficios y construcción"), None, None, {**PERFIL_BASE, "jornada": ["Por horas", "Changas o por trabajo"], "movilidad": ["Moto propia"], "carnet": "A (moto)", "hijos": "2"}),
        ("Sofía Ferreyra", "3515550103", "Cerro de las Rosas", "Vendedora de indumentaria, atención al público y manejo de caja.", ruta("Ventas y atención al cliente"), "https://www.linkedin.com/in/sofia-ejemplo", None, {**PERFIL_BASE, "jornada": ["Medio tiempo"], "turnos": ["Tarde"]}),
        ("Diego Paz", "3515550104", "Villa Carlos Paz", "Plomero y gasista, trabajo en el día y presupuesto sin cargo.", ruta("Oficios y construcción", 1), None, None, {**PERFIL_BASE, "movilidad": ["Auto propio"], "carnet": "B (auto)", "viaja": "Dentro de la provincia"}),
        ("Camila Ruiz", "3515550105", "Alberdi", "Asistente administrativa, Excel avanzado, facturación y atención telefónica.", ruta("Administración y contabilidad"), "https://ar.linkedin.com/in/camila-ejemplo", None, {**PERFIL_BASE, "modalidad": "Híbrido", "estudios": "Terciario", "idiomas": "Inglés intermedio"}),
        ("Tomás Vega", "3515550106", "Güemes", "Cocinero de línea con experiencia en turno noche y cocina caliente.", ruta("Gastronomía", 1), None, None, {**PERFIL_BASE, "turnos": ["Noche", "Rotativos"], "familia": "Tengo que retirar a mi hija del jardín a las 17"}),
        ("Rocío Aguirre", "3515550107", "Barrio Jardín", "Diseñadora gráfica junior. Identidad, redes y piezas para impresión. Portfolio online.", ruta("Diseño y creatividad"), "https://www.linkedin.com/in/rocio-ejemplo", None, {**PERFIL_BASE, "modalidad": "Remoto", "experiencia": "Menos de 1 año"}),
        ("Nicolás Herrera", "3515550108", "Villa Allende", "Desarrollador backend (Python y SQL). Busco primera experiencia formal.", ruta("Tecnología y software"), "https://www.linkedin.com/in/nico-ejemplo", "https://github.com/ejemplo/proyecto", {**PERFIL_BASE, "modalidad": "Remoto", "jornada": ["Tiempo completo", "Medio tiempo"], "estudios": "Universitario"}),
        ("Valentina Ortiz", "3515550109", "Centro", "Enfermera con 5 años de experiencia en clínica y atención domiciliaria.", ruta("Salud y bienestar"), "https://www.linkedin.com/in/vale-ejemplo", None, {**PERFIL_BASE, "turnos": ["Noche"], "experiencia": "Más de 5 años"}),
        ("Hugo Sánchez", "3515550110", "Alta Córdoba", "Carpintero con 15 años. Aberturas y muebles a medida, trabajo prolijo.", ruta("Oficios y construcción", 2), None, None, {**PERFIL_BASE, "movilidad": ["Auto propio"], "jornada": ["Tiempo completo", "Changas o por trabajo"]}),
        ("Julieta Moreno", "3515550111", "Nueva Córdoba", "Profe particular de matemática y física para secundario y CBC.", ruta("Educación"), "https://www.linkedin.com/in/juli-ejemplo", None, {**PERFIL_BASE, "jornada": ["Por horas"], "modalidad": "Cualquiera"}),
        ("Ezequiel Navarro", "3515550112", "Villa Belgrano", "Cadete con moto propia, conozco toda la ciudad. Disponibilidad inmediata.", ruta("Logística y transporte"), None, None, {**PERFIL_BASE, "movilidad": ["Moto propia"], "carnet": "A (moto)"}),
    ]


def _avisos(ruta):
    """(dueño: 0 cliente de prueba, 1 segundo cliente, 2 cuenta ajena; puesto, empresa, zona, sueldo, horario, ruta, vencido)."""
    return [
        (0, "Barista de turno mañana", "Café Los Nogales", "Nueva Córdoba", "$850.000 por mes", "Lunes a sábado de 7 a 13", ruta("Gastronomía"), False),
        (0, "Electricista de obra", "Instalaciones Medina", "Alta Gracia", "$1.100.000 por mes", "Lunes a viernes de 8 a 17", ruta("Oficios y construcción"), False),
        (0, "Vendedor/a de local", "Moda Centro", "Centro, Córdoba", "$780.000 + comisión", "Turno tarde, 6 horas", ruta("Ventas y atención al cliente"), False),
        (1, "Asistente administrativo", "Estudio Contable Ferreyra", "Cerro de las Rosas", "$900.000 por mes", "Lunes a viernes de 9 a 16", ruta("Administración y contabilidad"), False),
        (1, "Desarrollador/a backend junior", "Sierras Software", "Remoto desde Córdoba", "US$ 800 por mes", "Flexible, 6 horas", ruta("Tecnología y software"), False),
        (2, "Diseñador/a gráfico/a", "Imprenta Güemes", "Güemes, Córdoba", "$850.000 por mes", "Lunes a viernes de 9 a 15", ruta("Diseño y creatividad"), False),
        (2, "Enfermero/a para clínica", "Clínica Del Sol", "Nueva Córdoba", "Según convenio", "Turno noche, 12 horas", ruta("Salud y bienestar"), False),
        (2, "Cadete con moto propia", "Farmacia Alberdi", "Alberdi, Córdoba", "$700.000 + viáticos", "Lunes a sábado de 10 a 16", ruta("Logística y transporte"), False),
        (2, "Community manager (aviso vencido)", "Agencia Boreal", "Barrio Jardín", "$800.000 por mes", "Medio tiempo", ruta("Marketing y comunicación"), True),
    ]


def armar():
    """Arma la app con base falsa. Devuelve (app, cliente_falso).

    Lo primero que hace es reemplazar get_client: desde ahí ningún request puede
    llegar a la base real. Los mails quedan en cliente_falso.correos.
    """
    sys.path.insert(0, str(ROOT))
    from starlette.responses import JSONResponse, RedirectResponse
    from starlette.routing import Route

    import web.app as appmod
    import web.supabase_client as supabase_client
    from tests.fakes_supabase import FakeSupabaseClient
    from tests.helpers_trabajo import FakeStorageTrabajo
    from web import avisos, cuentas, email_util, laburantes, trabajo_categorias
    from web.ui_helpers import admin_session_version

    fake = FakeSupabaseClient()
    fake.storage = FakeStorageTrabajo()
    fake.correos = []
    appmod.get_client = lambda: fake
    supabase_client.get_client = lambda: fake

    def _enviar(destinatario, asunto, html, adjuntos=None, reply_to=None):
        fake.correos.append({"para": destinatario, "asunto": asunto, "html": html})

    appmod.enviar_email = _enviar
    email_util.enviar_email = _enviar

    cuentas.registrar_cliente(fake, "Persona", "De Prueba", "3511234567", "prueba@example.com", "ClavePrueba123")
    cuentas.registrar_cliente(fake, "Segunda", "Persona", "3517654321", "segunda@example.com", "ClavePrueba456")
    cliente_id, cliente2_id = (f["id"] for f in fake.table("clientes")._filas[:2])

    grupos = {g["nombre"]: g for g in trabajo_categorias.cargar_arbol()}

    def ruta(g, i=0, j=0):
        rubro = grupos[g]["rubros"][i]
        return g, rubro["nombre"], rubro["especialidades"][j]

    for nombre, tel, zona, desc, (g, r, e), linkedin, github, perfil in _ejemplos(ruta):
        laburantes.crear(fake, str(uuid.uuid4()), {
            "nombre": nombre, "telefono": tel, "zona": zona, "descripcion": desc,
            "grupo": g, "rubro": r, "especialidad": e, "otros_texto": None,
            "linkedin": linkedin, "github": github, "perfil": perfil}, PDF)

    for n, (dueno, puesto, empresa, zona, sueldo, horario, (g, r, e), vencido) in enumerate(_avisos(ruta)):
        fila = avisos.crear(fake, (cliente_id, cliente2_id, str(uuid.uuid4()))[dueno], {
            "puesto": puesto, "empresa": empresa, "zona": zona, "sueldo": sueldo, "horario": horario,
            "whatsapp": f"351555{n:04d}", "email_contacto": f"rrhh{n}@example.com",
            "grupo": g, "rubro": r, "especialidad": e, "otros_texto": None, "consentimiento": True})
        if vencido:
            for f in fake.table("avisos_empleo")._filas:
                if f["id"] == fila["id"]:
                    f["vence_en"] = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()

    # Un aviso externo (link al original, sin contacto propio) para ver su botón "Ir al aviso".
    avisos.crear_externo(fake, str(uuid.uuid4()), avisos.validar_externo({
        "puesto": "Moza/o (aviso externo)", "empresa": "La Lita Resto", "zona": "Córdoba",
        "origen_fuente": "La Voz Empleos", "origen_url": "https://empleos.clasificadoslavoz.com.ar/aviso/mozao-7",
        "grupo": "Gastronomía", "rubro": "Atención de salón", "especialidad": "Otros",
        "otros_texto": "Moza/o"}))

    async def dev_login(request):
        request.session["cliente_id"] = cliente_id
        return RedirectResponse("/trabajo")

    async def dev_login2(request):
        request.session["cliente_id"] = cliente2_id
        return RedirectResponse("/trabajo")

    async def dev_logout(request):
        request.session.clear()
        return RedirectResponse("/trabajo")

    async def dev_admin(request):
        # Mismas tres claves de sesión que deja el login real del admin.
        request.session["clientes_admin_ok"] = True
        request.session["clientes_admin_version"] = admin_session_version(appmod.ADMIN_CLIENTES_PASSWORD)
        request.session["clientes_admin_desde"] = time.time()
        return RedirectResponse("/admin/trabajo")

    async def dev_correos(request):
        return JSONResponse(fake.correos)

    async def dev_envejecer(request):
        ayer = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        for fila in fake.table("laburantes")._filas:
            fila["vence_en"] = ayer
        for fila in fake.table("avisos_empleo")._filas:
            fila["vence_en"] = ayer
        return JSONResponse({"ok": True, "vence_en": ayer})

    nuevas = [Route(f"/dev-{n}", f) for n, f in (
        ("login", dev_login), ("login2", dev_login2), ("logout", dev_logout), ("admin", dev_admin),
        ("correos", dev_correos), ("envejecer", dev_envejecer))]
    for r in nuevas:
        r.es_dev = True
    appmod.app.router.routes[0:0] = nuevas
    return appmod.app, fake


def quitar_rutas_dev(app):
    """Saca las rutas /dev-*; sirve para que los tests no las dejen en la app real."""
    app.router.routes[:] = [r for r in app.router.routes if not getattr(r, "es_dev", False)]


if __name__ == "__main__":
    os.chdir(ROOT)
    os.environ["SESSION_HTTPS_ONLY"] = "0"  # cookie de sesión por http://localhost
    # El límite de login se guarda en SQLite: va a un archivo temporal (se lee al importar web.app).
    # Asignación directa: un valor heredado podría apuntar al archivo de producción.
    temporal = tempfile.mkdtemp(prefix="ttra-dev-")
    atexit.register(shutil.rmtree, temporal, ignore_errors=True)
    os.environ["LOGIN_RATE_LIMIT_DB"] = os.path.join(temporal, "login-limits.sqlite3")
    host = os.environ.get("DEV_HOST", "127.0.0.1")
    puerto = int(os.environ.get("DEV_PORT", "8010"))
    app, _ = armar()
    print("=" * 64)
    print("SERVIDOR DE PRUEBA CON BASE FALSA (en memoria): no toca producción.")
    print(f"http://{host}:{puerto}/trabajo   |   /dev-login   /dev-admin   /dev-correos")
    if host != "127.0.0.1":
        print("AVISO: DEV_HOST expone /dev-login y /dev-admin a toda la red.")
    print("=" * 64, flush=True)
    import uvicorn
    uvicorn.run(app, host=host, port=puerto, log_level="warning")
