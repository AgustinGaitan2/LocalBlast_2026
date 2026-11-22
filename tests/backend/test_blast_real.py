"""Prueba de integración opcional con el BLAST+ instalado en la máquina.

Se omite si `blastp` no está en el PATH o si no se creó la base de demostración
(`bash scripts/crear_base_demo.sh`). No reemplaza a las pruebas unitarias: comprueba que
el adaptador entiende la salida real de BLAST+.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from backend.adaptador_blast.adaptador_blast import ErrorBlast
from backend.adaptador_blast.adaptador_blast_cli import AdaptadorBlastCli
from backend.ejecucion.alineamiento import Alineamiento

RAIZ = Path(__file__).resolve().parents[2]
BASE_DEMO = RAIZ / "datos" / "blastdb" / "proteinas_demo.pin"

pytestmark = [
    pytest.mark.blast_real,
    pytest.mark.skipif(shutil.which("blastp") is None, reason="BLAST+ no está instalado"),
    pytest.mark.skipif(not BASE_DEMO.exists(), reason="falta la base de demostración"),
]


def leer_query_demo() -> str:
    """Lee la query FASTA de demostración."""
    return (RAIZ / "datos" / "ejemplo" / "proteina_demo.fasta").read_text(encoding="utf-8")


def test_blastp_real_sobre_la_base_de_demostracion():
    """CP-55 · Integración · CA-02 con BLAST+ real: el adaptador lee la salida real."""
    hits = AdaptadorBlastCli(directorio_trabajo=RAIZ).ejecutar(
        "blastp", leer_query_demo(), "datos/blastdb/proteinas_demo", False, {"evalue": 10}
    )

    assert len(hits) == 15
    assert hits[0]["id_hit"] == "demo_var01"
    assert hits[0]["identidades"] / hits[0]["longitud_alineamiento"] > 0.99


def test_blastp_real_con_una_base_inexistente():
    """CP-56 · Integración · R4 con BLAST+ real: una base inexistente produce ErrorBlast con el
    mensaje de BLAST+.
    """
    with pytest.raises(ErrorBlast, match="BLAST Database error"):
        AdaptadorBlastCli(directorio_trabajo=RAIZ).ejecutar(
            "blastp", leer_query_demo(), "datos/blastdb/no_existe", False, {}
        )


def leer_bloques_del_texto_de_blast() -> dict[str, list[tuple]]:
    """Lee los bloques del primer alineamiento de cada hit en la salida de texto de BLAST+ (-outfmt 0)."""
    texto = subprocess.run(
        ["blastp", "-db", "datos/blastdb/proteinas_demo", "-outfmt", "0"],
        input=leer_query_demo(), capture_output=True, text=True, cwd=RAIZ, check=True,
    ).stdout
    bloques = {}
    for seccion in texto.split("\n>")[1:]:
        primer_alineamiento = seccion.split(" Score =")[1]
        query = re.findall(r"^Query\s+(\d+)\s+(\S+)\s+(\d+)", primer_alineamiento, re.M)
        hit = re.findall(r"^Sbjct\s+(\d+)\s+(\S+)\s+(\d+)", primer_alineamiento, re.M)
        bloques[seccion.split()[0]] = [
            (int(qd), qs, int(qh), int(hd), hs, int(hh)) for (qd, qs, qh), (hd, hs, hh) in zip(query, hit)
        ]
    return bloques


def test_los_bloques_coinciden_con_la_salida_de_texto_de_blast():
    """CP-67 · Integración · CA-04: cada bloque coincide con el que imprime el propio BLAST+."""
    esperados = leer_bloques_del_texto_de_blast()
    hits = AdaptadorBlastCli(directorio_trabajo=RAIZ).ejecutar(
        "blastp", leer_query_demo(), "datos/blastdb/proteinas_demo", False, {}
    )

    for hit in hits:
        bloques = Alineamiento(hit, 420).dividir_en_bloques()
        obtenidos = [
            (b["query_desde"], b["query"], b["query_hasta"], b["hit_desde"], b["hit"], b["hit_hasta"])
            for b in bloques
        ]
        assert obtenidos == esperados[hit["id_hit"]], hit["id_hit"]
