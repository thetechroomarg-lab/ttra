import pytest

from web import trabajo_formulario as tf

OBLIGATORIAS = {
    "jornada": ["Tiempo completo"],
    "turnos": ["Mañana"],
    "inicio": "Ahora mismo",
    "modalidad": "Presencial",
    "movilidad": ["A pie"],
}


def _base(**extra):
    return {**OBLIGATORIAS, **extra}


def test_validar_perfil_exige_las_cinco_obligatorias():
    assert tf.validar_perfil(_base()) == OBLIGATORIAS
    for falta in OBLIGATORIAS:
        r = {k: v for k, v in OBLIGATORIAS.items() if k != falta}
        with pytest.raises(tf.PerfilInvalido) as e:
            tf.validar_perfil(r)
        assert falta in str(e.value)


def test_validar_perfil_rechaza_opcion_que_no_existe():
    with pytest.raises(tf.PerfilInvalido):
        tf.validar_perfil(_base(inicio="Mañana mismo"))
    with pytest.raises(tf.PerfilInvalido):
        tf.validar_perfil(_base(jornada=["Tiempo completo", "Inventada"]))


def test_validar_perfil_varias_no_acepta_vacio_ni_repetidos():
    with pytest.raises(tf.PerfilInvalido):
        tf.validar_perfil(_base(turnos=[]))
    with pytest.raises(tf.PerfilInvalido):
        tf.validar_perfil(_base(turnos=["Mañana", "Mañana"]))


def test_validar_perfil_descarta_ids_desconocidos():
    assert "otra_cosa" not in tf.validar_perfil(_base(otra_cosa="x"))


def test_respuestas_sensibles_vacias_no_se_guardan():
    r = tf.validar_perfil(_base(hijos="", familia="  "))
    assert "hijos" not in r and "familia" not in r


def test_texto_largo_se_rechaza():
    with pytest.raises(tf.PerfilInvalido):
        tf.validar_perfil(_base(familia="x" * 121))
    assert tf.validar_perfil(_base(familia=" hola "))["familia"] == "hola"


def test_preguntas_marca_hijos_y_familia_como_sensibles():
    sens = {p["id"] for p in tf.preguntas() if p["sensible"]}
    assert sens == {"hijos", "familia"}
    for p in tf.preguntas():
        if p["sensible"]:
            assert p["etiqueta"].endswith("(opcional, se muestra en tu tarjeta)")


def test_varias_devuelve_en_orden_de_opciones():
    r = tf.validar_perfil(_base(turnos=["Noche", "Mañana"]))
    assert r["turnos"] == ["Mañana", "Noche"]


def test_preguntas_devuelve_copia():
    tf.preguntas()[0]["opciones"].append("x")
    assert "x" not in tf.preguntas()[0]["opciones"]


@pytest.mark.parametrize("malo", [[["Mañana"]], [{"a": 1}], [1], "Mañana"])
def test_varias_con_items_que_no_son_texto_levanta_perfil_invalido(malo):
    with pytest.raises(tf.PerfilInvalido):
        tf.validar_perfil(_base(turnos=malo))


@pytest.mark.parametrize("malo", [[1, 2], "hola", 5])
def test_respuestas_que_no_es_dict_levanta_perfil_invalido(malo):
    with pytest.raises(tf.PerfilInvalido):
        tf.validar_perfil(malo)
