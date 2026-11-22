"""Entidad Busqueda: raíz del agregado Busqueda–Alineamiento.

Reglas que viven acá:
    R2 · Al historial va el conjunto completo de alineamientos crudos: se crea un
         Alineamiento por cada hit que devolvió BLAST+, sin descartar ninguno.
    Los resultados se registran una sola vez (no se agregan a un conjunto anterior).
"""

from datetime import datetime

from backend.adaptador_blast.adaptador_blast import Hit
from backend.ejecucion.alineamiento import Alineamiento


class Busqueda:
    """Consulta BLAST con su configuración validada y los alineamientos que produjo."""

    def __init__(self, configuracion: dict, fecha: datetime) -> None:
        """Crea la búsqueda con la configuración validada y el momento en que se ejecuta."""
        self.secuencia: str = configuracion["secuencia"]
        self.variante: str = configuracion["variante"]
        self.modo: str = configuracion["modo"]
        self.base_datos: str = configuracion["base_datos"]
        self.parametros: dict = dict(configuracion.get("parametros") or {})
        self.fecha: datetime = fecha
        self._alineamientos: list[Alineamiento] = []
        self._resultados_registrados = False

    @property
    def es_remota(self) -> bool:
        """Indica si la búsqueda se ejecuta contra una base de NCBI (modo remoto)."""
        return self.modo == "remoto"

    @property
    def longitud_query(self) -> int:
        """Cantidad de residuos de la query, sin el encabezado FASTA ni espacios."""
        lineas = (linea for linea in self.secuencia.splitlines() if not linea.startswith(">"))
        return sum(len("".join(linea.split())) for linea in lineas)

    @property
    def alineamientos(self) -> tuple[Alineamiento, ...]:
        """Alineamientos de la búsqueda, en el orden en que los devolvió BLAST+."""
        return tuple(self._alineamientos)

    def registrar_resultados(self, hits: list[Hit]) -> None:
        """Crea un Alineamiento por cada hit de BLAST+; solo se puede hacer una vez."""
        if self._resultados_registrados:
            raise ValueError("La búsqueda ya tiene sus resultados registrados.")
        longitud = self.longitud_query
        self._alineamientos = [Alineamiento(hit, longitud) for hit in hits]
        self._resultados_registrados = True

    def armar_tabla_resultados(self) -> list[dict]:
        """Arma las filas de la tabla de resultados, una por alineamiento, con su detalle base a base."""
        return [
            {
                "id_hit": alineamiento.id_hit,
                "descripcion": alineamiento.descripcion,
                "score": alineamiento.score,
                "evalue": alineamiento.evalue,
                "porcentaje_identidad": alineamiento.calcular_porcentaje_identidad(),
                "porcentaje_cobertura": alineamiento.calcular_porcentaje_cobertura(),
                "alineamiento": {
                    "query_desde": alineamiento.query_desde,
                    "query_hasta": alineamiento.query_hasta,
                    "hit_desde": alineamiento.hit_desde,
                    "hit_hasta": alineamiento.hit_hasta,
                    "bloques": alineamiento.dividir_en_bloques(),
                },
            }
            for alineamiento in self._alineamientos
        ]
