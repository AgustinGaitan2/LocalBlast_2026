"""Entidad Alineamiento: regla R1 (porcentajes de identidad y de cobertura), CA-02."""

import pytest

from backend.ejecucion.alineamiento import Alineamiento
from conftest import crear_hit


@pytest.mark.parametrize(
    ("identidades", "esperado"),
    [(300, 100.0), (299, 299 / 300 * 100), (0, 0.0)],
    ids=["todas-identicas", "una-distinta", "ninguna-identica"],
)
def test_porcentaje_identidad_es_identidades_sobre_longitud_del_alineamiento(identidades, esperado):
    """CP-04 · Caja negra, valores límite · CA-02 (% identidad). El alineamiento (300) es más corto
    que la query (420): así la prueba distingue el divisor correcto.
    """
    alineamiento = Alineamiento(crear_hit(identidades=identidades, longitud_alineamiento=300), 420)

    assert alineamiento.calcular_porcentaje_identidad() == pytest.approx(esperado)


@pytest.mark.parametrize(
    ("desde", "hasta", "esperado"),
    [
        (1, 420, 100.0),         # cubre toda la query
        (1, 210, 50.0),          # cubre la mitad
        (420, 211, 50.0),        # tramo informado al revés (marcos negativos de blastx)
        (1, 1, 1 / 420 * 100),   # límite inferior: un solo residuo
        (1, 430, 100.0),         # límite superior: no puede pasar de 100 %
    ],
    ids=["completa", "mitad", "invertida", "un-residuo", "tope-100"],
)
def test_porcentaje_cobertura_es_tramo_de_la_query_sobre_su_longitud(desde, hasta, esperado):
    """CP-05 · Caja negra, clases de equivalencia y valores límite · CA-02 (% cobertura)."""
    alineamiento = Alineamiento(crear_hit(query_desde=desde, query_hasta=hasta), 420)

    assert alineamiento.calcular_porcentaje_cobertura() == pytest.approx(esperado)


@pytest.mark.parametrize(
    ("hit", "longitud_query"),
    [(crear_hit(longitud_alineamiento=0), 420), (crear_hit(), 0)],
    ids=["alineamiento-de-largo-0", "query-de-largo-0"],
)
def test_no_se_crea_un_alineamiento_con_longitudes_en_cero(hit, longitud_query):
    """CP-06 · Caja negra, valores límite inválidos · CA-02 (y caja blanca de
    Alineamiento.__init__).
    """
    with pytest.raises(ValueError):
        Alineamiento(hit, longitud_query)


def bloques_de(**cambios):
    """Divide en bloques de 60 el alineamiento de un hit con los cambios indicados."""
    return Alineamiento(crear_hit(**cambios), 420).dividir_en_bloques()


def coordenadas(bloques):
    """Extrae de cada bloque las coordenadas de la query y del hit."""
    return [(b["query_desde"], b["query_hasta"], b["hit_desde"], b["hit_hasta"]) for b in bloques]


@pytest.mark.parametrize(
    ("columnas", "esperadas"),
    [
        (60, [(1, 60, 101, 160)]),
        (61, [(1, 60, 101, 160), (61, 61, 161, 161)]),
        (130, [(1, 60, 101, 160), (61, 120, 161, 220), (121, 130, 221, 230)]),
    ],
    ids=["un-bloque-justo", "un-residuo-de-mas", "tres-bloques"],
)
def test_el_alineamiento_se_divide_en_bloques_de_60_con_sus_coordenadas(columnas, esperadas):
    """CP-60 · Caja negra, valores límite · CA-04, R8: bloques de 60 columnas con sus coordenadas."""
    bloques = bloques_de(
        query_desde=1, query_hasta=columnas, hit_desde=101, hit_hasta=100 + columnas,
        query_alineada="A" * columnas, linea_coincidencias="A" * columnas, hit_alineado="A" * columnas,
    )

    assert coordenadas(bloques) == esperadas
    assert all(len(b["query"]) == len(b["coincidencias"]) == len(b["hit"]) for b in bloques)


def test_un_alineamiento_sin_columnas_no_tiene_bloques():
    """CP-60 · Caja blanca, dividir_en_bloques con el ciclo vacío (historial guardado sin el detalle)."""
    assert bloques_de(query_alineada="", linea_coincidencias="", hit_alineado="") == []


def test_los_huecos_no_avanzan_la_coordenada():
    """CP-61 · Caja negra · CA-04, R8: un hueco (-) ocupa una columna pero no una posición de la secuencia."""
    query = "A" * 60 + "-" * 60 + "A" * 10
    hit = "A" * 130

    bloques = bloques_de(
        query_desde=1, query_hasta=70, hit_desde=1, hit_hasta=130,
        query_alineada=query, linea_coincidencias=" " * 130, hit_alineado=hit,
    )

    # Un bloque formado solo por huecos se informa como hace BLAST+: termina antes de empezar.
    assert coordenadas(bloques) == [(1, 60, 1, 60), (61, 60, 61, 120), (61, 70, 121, 130)]


def test_en_la_hebra_inversa_las_coordenadas_del_hit_bajan():
    """CP-62 · Caja negra · CA-04, R8: si el hit está en la hebra inversa, sus coordenadas decrecen."""
    bloques = bloques_de(
        query_desde=1, query_hasta=70, hit_desde=500, hit_hasta=431,
        query_alineada="A" * 70, linea_coincidencias="|" * 70, hit_alineado="A" * 70,
    )

    assert coordenadas(bloques) == [(1, 60, 500, 441), (61, 70, 440, 431)]


def test_en_una_busqueda_traducida_cada_residuo_ocupa_tres_nucleotidos():
    """CP-63 · Caja negra · CA-04, R8: en blastx la query avanza de a tres nucleótidos por residuo."""
    bloques = bloques_de(
        query_desde=21, query_hasta=230, hit_desde=1, hit_hasta=70,
        query_alineada="M" * 70, linea_coincidencias="M" * 70, hit_alineado="M" * 70,
    )

    assert coordenadas(bloques) == [(21, 200, 1, 60), (201, 230, 61, 70)]
