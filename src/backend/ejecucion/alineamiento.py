"""Entidad Alineamiento: un hit que devolvió BLAST+ para una búsqueda.

Reglas del negocio que viven acá:
    R1 · % identidad = identidades / longitud del alineamiento * 100
         % cobertura = tramo de la query cubierto / longitud de la query * 100
    R8 · El alineamiento base a base se presenta en bloques, cada uno con las
         coordenadas de la query y del hit donde empieza y termina (CA-04).
"""

from backend.adaptador_blast.adaptador_blast import Hit

HUECO = "-"


class Alineamiento:
    """Hit de BLAST+ que forma parte del agregado Busqueda y calcula sus propios porcentajes."""

    def __init__(self, hit: Hit, longitud_query: int) -> None:
        """Crea el alineamiento a partir de un hit, rechazando longitudes en cero."""
        if hit["longitud_alineamiento"] <= 0:
            raise ValueError("Un alineamiento no puede tener longitud 0.")
        if longitud_query <= 0:
            raise ValueError("La longitud de la query tiene que ser mayor que 0.")
        self.id_hit: str = hit["id_hit"]
        self.descripcion: str = hit["descripcion"]
        self.score: float = hit["score"]
        self.evalue: float = hit["evalue"]
        self.identidades: int = hit["identidades"]
        self.longitud_alineamiento: int = hit["longitud_alineamiento"]
        self.query_desde: int = hit["query_desde"]
        self.query_hasta: int = hit["query_hasta"]
        self.hit_desde: int = hit["hit_desde"]
        self.hit_hasta: int = hit["hit_hasta"]
        self.query_alineada: str = hit["query_alineada"]
        self.linea_coincidencias: str = hit["linea_coincidencias"]
        self.hit_alineado: str = hit["hit_alineado"]
        self.longitud_query: int = longitud_query

    def calcular_porcentaje_identidad(self) -> float:
        """Calcula qué porcentaje de las posiciones del alineamiento son idénticas."""
        return self.identidades / self.longitud_alineamiento * 100

    def calcular_porcentaje_cobertura(self) -> float:
        """Calcula qué porcentaje de la query cubre el alineamiento, sin pasar de 100."""
        # BLAST+ puede informar el tramo invertido (por ejemplo, en marcos negativos de blastx).
        tramo = abs(self.query_hasta - self.query_desde) + 1
        return min(tramo / self.longitud_query * 100, 100.0)

    def dividir_en_bloques(self, ancho: int = 60) -> list[dict]:
        """Divide el alineamiento base a base en bloques de `ancho` columnas, con sus coordenadas."""
        query = _Coordenadas(self.query_desde, self.query_hasta, self.query_alineada)
        hit = _Coordenadas(self.hit_desde, self.hit_hasta, self.hit_alineado)
        bloques = []
        for inicio in range(0, len(self.query_alineada), ancho):
            tramo_query = self.query_alineada[inicio:inicio + ancho]
            tramo_hit = self.hit_alineado[inicio:inicio + ancho]
            query_desde, query_hasta = query.avanzar(tramo_query)
            hit_desde, hit_hasta = hit.avanzar(tramo_hit)
            bloques.append({
                "query_desde": query_desde,
                "query": tramo_query,
                "query_hasta": query_hasta,
                "coincidencias": self.linea_coincidencias[inicio:inicio + ancho],
                "hit_desde": hit_desde,
                "hit": tramo_hit,
                "hit_hasta": hit_hasta,
            })
        return bloques


class _Coordenadas:
    """Posición que avanza sobre una secuencia a medida que se recorren los bloques del alineamiento.

    El sentido sale de las coordenadas (BLAST+ informa desde > hasta en la hebra inversa) y el
    paso, de cuántas posiciones ocupa cada residuo alineado (3 en las búsquedas traducidas).
    """

    def __init__(self, desde: int, hasta: int, alineada: str) -> None:
        """Calcula el sentido y el paso a partir de las coordenadas y de los residuos alineados."""
        residuos = len(alineada) - alineada.count(HUECO)
        self._sentido = 1 if hasta >= desde else -1
        self._paso = max(round((abs(hasta - desde) + 1) / max(residuos, 1)), 1)
        self._posicion = desde

    def avanzar(self, tramo: str) -> tuple[int, int]:
        """Devuelve la primera y la última posición del tramo, y queda en la siguiente."""
        ocupadas = (len(tramo) - tramo.count(HUECO)) * self._paso
        desde = self._posicion
        hasta = desde + self._sentido * (ocupadas - 1) if ocupadas else desde - self._sentido
        self._posicion = desde + self._sentido * ocupadas
        return desde, hasta
