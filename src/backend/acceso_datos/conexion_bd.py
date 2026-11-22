"""ConexionBD: frontera hacia el motor de base de datos (SQLite).

Es lo único que conoce el motor: abre la conexión, ejecuta las sentencias y confirma
la transacción. Regla R7: el registro del historial se escribe completo o no se
escribe (si una sentencia falla, se deshace todo).

Cada llamada abre su propia conexión, así que puede usarse desde varios hilos a la vez
(EC-01). El esquema se crea al construir el objeto si todavía no existe, y a un historial
creado con una versión anterior se le agregan las columnas que le faltan.
"""

import sqlite3
from pathlib import Path

ESQUEMA = Path(__file__).with_name("esquema.sql")

# Columnas agregadas después de la primera versión del esquema: (tabla, columna, definición).
COLUMNAS_AGREGADAS = (
    ("alineamiento", "hit_desde", "INTEGER NOT NULL DEFAULT 0"),
    ("alineamiento", "hit_hasta", "INTEGER NOT NULL DEFAULT 0"),
    ("alineamiento", "query_alineada", "TEXT NOT NULL DEFAULT ''"),
    ("alineamiento", "linea_coincidencias", "TEXT NOT NULL DEFAULT ''"),
    ("alineamiento", "hit_alineado", "TEXT NOT NULL DEFAULT ''"),
)

Sentencia = tuple[str, tuple]


class ConexionBD:
    """Frontera hacia el motor SQLite: abre conexiones y ejecuta transacciones."""

    def __init__(self, ruta: Path, limite_espera_segundos: float = 30.0) -> None:
        """Prepara la base en la ruta indicada y crea el esquema si todavía no existe."""
        self._ruta = ruta
        self._limite_espera_segundos = limite_espera_segundos
        ruta.parent.mkdir(parents=True, exist_ok=True)
        conexion = self._abrir_conexion()
        try:
            conexion.executescript(ESQUEMA.read_text(encoding="utf-8"))
            self._agregar_columnas_faltantes(conexion)
        finally:
            conexion.close()

    def ejecutar_transaccion(self, registro: list[Sentencia]) -> None:
        """Ejecuta todas las sentencias del registro en una sola transacción (todas o ninguna)."""
        conexion = self._abrir_conexion()
        try:
            with conexion:  # confirma al salir, o deshace todo si hubo una excepción
                for sentencia, valores in registro:
                    conexion.execute(sentencia, valores)
        finally:
            conexion.close()

    def _agregar_columnas_faltantes(self, conexion: sqlite3.Connection) -> None:
        """Agrega a un historial de una versión anterior las columnas que el esquema sumó después."""
        for tabla, columna, definicion in COLUMNAS_AGREGADAS:
            existentes = {fila[1] for fila in conexion.execute(f"PRAGMA table_info({tabla})")}
            if columna not in existentes:
                conexion.execute(f"ALTER TABLE {tabla} ADD COLUMN {columna} {definicion}")
        conexion.commit()

    def _abrir_conexion(self) -> sqlite3.Connection:
        """Abre una conexión nueva con las claves foráneas activadas."""
        conexion = sqlite3.connect(self._ruta, timeout=self._limite_espera_segundos)
        conexion.execute("PRAGMA foreign_keys = ON")
        return conexion
