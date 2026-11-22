"""AdaptadorBlastCli: invoca a BLAST+ por línea de comandos y lee su salida XML.

Es el único lugar del sistema que conoce el formato de BLAST+ (DA-03).

- Táctica "introducir concurrencia" (EC-01, DA-04): cada llamada a `ejecutar` lanza
  un subproceso propio de BLAST+ y espera su salida. No hay estado compartido entre
  búsquedas: los hits vuelven por la misma llamada que los pidió.
- Táctica "adaptar la interfaz" (EC-02): `leer_salida` toma los campos que conoce por
  su nombre; si la salida trae campos desconocidos, los ignora y los advierte con
  `registrar_advertencia`, sin tocar los conocidos (R5).

Quién ejecuta el comando se recibe por el constructor (`ejecutor`). En producción es
`ejecutar_subproceso` (BLAST+ real); para demostraciones y pruebas puede ser
`BlastSimulado`, que reemplaza al sistema externo BLAST+ y no al adaptador.
"""

import logging
import subprocess
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from backend.adaptador_blast.adaptador_blast import AdaptadorBlast, ErrorBlast, Hit

logger = logging.getLogger("localblast.adaptador_blast")


@dataclass(frozen=True)
class ResultadoComando:
    """Resultado de ejecutar un comando: código de salida, salida estándar y errores."""

    codigo: int
    salida: str
    errores: str


EjecutorComando = Callable[[list[str], str, Path | None, float | None], ResultadoComando]


def ejecutar_subproceso(
    comando: list[str], entrada: str, directorio: Path | None, limite_segundos: float | None
) -> ResultadoComando:
    """Ejecuta el comando como subproceso independiente y devuelve su resultado (DA-04)."""
    proceso = subprocess.run(
        comando,
        input=entrada,
        capture_output=True,
        text=True,
        cwd=directorio,
        timeout=limite_segundos,
        check=False,
    )
    return ResultadoComando(proceso.returncode, proceso.stdout, proceso.stderr)


# Parámetros pre-búsqueda que se traducen a opciones de BLAST+.
OPCIONES_BLAST = {
    "evalue": "-evalue",
    "word_size": "-word_size",
    "matrix": "-matrix",
    "gapopen": "-gapopen",
    "gapextend": "-gapextend",
    "max_target_seqs": "-max_target_seqs",
}

# Etiquetas del formato XML de BLAST+ (-outfmt 5, NCBI_BlastOutput.dtd) que el sistema conoce.
CAMPOS_CONOCIDOS = frozenset({
    "BlastOutput", "BlastOutput_program", "BlastOutput_version", "BlastOutput_reference",
    "BlastOutput_db", "BlastOutput_query-ID", "BlastOutput_query-def", "BlastOutput_query-len",
    "BlastOutput_query-seq", "BlastOutput_param", "BlastOutput_iterations", "BlastOutput_mbstat",
    "Parameters", "Parameters_matrix", "Parameters_expect", "Parameters_include",
    "Parameters_sc-match", "Parameters_sc-mismatch", "Parameters_gap-open", "Parameters_gap-extend",
    "Parameters_filter", "Parameters_pattern", "Parameters_entrez-query",
    "Iteration", "Iteration_iter-num", "Iteration_query-ID", "Iteration_query-def",
    "Iteration_query-len", "Iteration_hits", "Iteration_stat", "Iteration_message",
    "Statistics", "Statistics_db-num", "Statistics_db-len", "Statistics_hsp-len",
    "Statistics_eff-space", "Statistics_kappa", "Statistics_lambda", "Statistics_entropy",
    "Hit", "Hit_num", "Hit_id", "Hit_def", "Hit_accession", "Hit_len", "Hit_hsps",
    "Hsp", "Hsp_num", "Hsp_bit-score", "Hsp_score", "Hsp_evalue", "Hsp_query-from",
    "Hsp_query-to", "Hsp_hit-from", "Hsp_hit-to", "Hsp_pattern-from", "Hsp_pattern-to",
    "Hsp_query-frame", "Hsp_hit-frame", "Hsp_identity", "Hsp_positive", "Hsp_gaps",
    "Hsp_align-len", "Hsp_density", "Hsp_qseq", "Hsp_hseq", "Hsp_midline",
})

# Identificador que BLAST+ asigna a las secuencias de bases creadas sin -parse_seqids.
PREFIJO_ID_ORDINAL = "gnl|BL_ORD_ID|"


class AdaptadorBlastCli(AdaptadorBlast):
    """Adaptador que invoca a BLAST+ por línea de comandos y traduce su salida XML a hits."""

    def __init__(
        self,
        ejecutor: EjecutorComando = ejecutar_subproceso,
        directorio_blast: Path | None = None,
        directorio_trabajo: Path | None = None,
        limite_segundos: float | None = None,
    ) -> None:
        """Recibe quién ejecuta BLAST+ (real o simulado), dónde está y cuánto puede tardar."""
        self._ejecutor: EjecutorComando = ejecutor
        self._directorio_blast = directorio_blast
        self._directorio_trabajo = directorio_trabajo
        self._limite_segundos = limite_segundos

    def ejecutar(
        self,
        variante: str,
        secuencia: str,
        base_datos: str,
        remota: bool,
        parametros: dict,
    ) -> list[Hit]:
        """Lanza BLAST+ en un subproceso propio y devuelve los hits que leyó de su salida."""
        comando = self._armar_comando(variante, base_datos, remota, parametros)
        try:
            resultado = self._ejecutor(
                comando, secuencia, self._directorio_trabajo, self._limite_segundos
            )
        except FileNotFoundError:
            raise ErrorBlast(
                f"No se encontró el programa '{comando[0]}'. Verificá que BLAST+ esté "
                "instalado y en el PATH, o indicá su carpeta en LOCALBLAST_BLAST_DIR."
            ) from None
        except subprocess.TimeoutExpired:
            raise ErrorBlast(
                f"BLAST+ no terminó dentro del límite de {self._limite_segundos:g} segundos."
            ) from None
        if resultado.codigo != 0:
            mensaje = resultado.errores.strip()
            raise ErrorBlast(mensaje or f"BLAST+ terminó con código {resultado.codigo}.")
        return self.leer_salida(resultado.salida)

    def leer_salida(self, salida_xml: str) -> list[Hit]:
        """Lee los hits de la salida XML de BLAST+ y advierte los campos que no conoce."""
        try:
            raiz = ET.fromstring(salida_xml)
        except ET.ParseError as error:
            raise ErrorBlast(f"La salida de BLAST+ no es un XML válido: {error}") from None
        desconocidos = sorted({elemento.tag for elemento in raiz.iter()} - CAMPOS_CONOCIDOS)
        if desconocidos:
            self.registrar_advertencia(desconocidos)
        return [self._leer_hit(hit) for hit in raiz.iter("Hit")]

    def registrar_advertencia(self, campos: list[str]) -> None:
        """Deja en el registro una advertencia con los campos desconocidos de la salida."""
        logger.warning(
            "La salida de BLAST+ trae campos que el sistema no conoce y se ignoran: %s",
            ", ".join(campos),
        )

    # --- detalles del formato de BLAST+ -------------------------------------------

    def _armar_comando(
        self, variante: str, base_datos: str, remota: bool, parametros: dict
    ) -> list[str]:
        """Arma la línea de comandos de BLAST+ con la base, el modo y los parámetros."""
        programa = str(self._directorio_blast / variante) if self._directorio_blast else variante
        # Sin -query: BLAST+ lee la secuencia de la entrada estándar.
        comando = [programa, "-db", base_datos, "-outfmt", "5"]
        if remota:
            comando.append("-remote")
        for nombre, opcion in OPCIONES_BLAST.items():
            if nombre in parametros:
                comando += [opcion, str(parametros[nombre])]
        return comando

    def _leer_hit(self, hit: ET.Element) -> Hit:
        """Convierte un elemento <Hit> en un Hit, tomando su mejor alineamiento (primer HSP)."""
        hsp = hit.find("Hit_hsps/Hsp")  # El primer HSP es el de mejor score.
        if hsp is None:
            raise ErrorBlast("La salida de BLAST+ tiene un hit sin alineamientos (Hsp).")
        identificador = _leer_campo_obligatorio(hit, "Hit_id")
        descripcion = _leer_campo_obligatorio(hit, "Hit_def")
        if identificador.startswith(PREFIJO_ID_ORDINAL):
            # Base sin -parse_seqids: el identificador real es la primera palabra de la definición.
            identificador, _, descripcion = descripcion.partition(" ")
        query_desde, query_hasta = _orientar(
            int(_leer_campo_obligatorio(hsp, "Hsp_query-from")),
            int(_leer_campo_obligatorio(hsp, "Hsp_query-to")),
            int(hsp.findtext("Hsp_query-frame") or 0),
        )
        hit_desde, hit_hasta = _orientar(
            int(_leer_campo_obligatorio(hsp, "Hsp_hit-from")),
            int(_leer_campo_obligatorio(hsp, "Hsp_hit-to")),
            int(hsp.findtext("Hsp_hit-frame") or 0),
        )
        return Hit(
            id_hit=identificador,
            descripcion=descripcion,
            score=float(_leer_campo_obligatorio(hsp, "Hsp_bit-score")),
            evalue=float(_leer_campo_obligatorio(hsp, "Hsp_evalue")),
            identidades=int(_leer_campo_obligatorio(hsp, "Hsp_identity")),
            longitud_alineamiento=int(_leer_campo_obligatorio(hsp, "Hsp_align-len")),
            query_desde=query_desde,
            query_hasta=query_hasta,
            hit_desde=hit_desde,
            hit_hasta=hit_hasta,
            query_alineada=_leer_campo_obligatorio(hsp, "Hsp_qseq"),
            linea_coincidencias=_leer_campo_obligatorio(hsp, "Hsp_midline"),
            hit_alineado=_leer_campo_obligatorio(hsp, "Hsp_hseq"),
        )


def _orientar(desde: int, hasta: int, marco: int) -> tuple[int, int]:
    """Ordena las coordenadas según la hebra: en un marco negativo van de mayor a menor."""
    if marco < 0:
        return max(desde, hasta), min(desde, hasta)
    return desde, hasta


def _leer_campo_obligatorio(elemento: ET.Element, nombre: str) -> str:
    """Lee el texto de un campo obligatorio; lanza ErrorBlast si la salida no lo trae."""
    texto = elemento.findtext(nombre)
    if texto is None:
        raise ErrorBlast(f"La salida de BLAST+ no tiene el campo obligatorio {nombre}.")
    return texto
