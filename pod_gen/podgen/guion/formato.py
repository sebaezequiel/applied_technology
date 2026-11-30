import re

LINEA = re.compile(r"^(LOCUTOR_[12]):\s*(.*\S)\s*$")


class ErrorGuion(Exception):
    def __init__(self, mensaje: str, linea: int):
        super().__init__(f"Línea {linea}: {mensaje}" if linea else mensaje)
        self.linea = linea


def leer(texto: str) -> list[tuple[str, str]]:
    intervenciones = []
    for numero, linea in enumerate(texto.lstrip("﻿").splitlines(), start=1):
        if not linea.strip():
            continue
        partes = LINEA.match(linea.strip())
        if not partes:
            raise ErrorGuion("se esperaba 'LOCUTOR_1: ...' o 'LOCUTOR_2: ...'.", numero)
        intervenciones.append((partes.group(1), partes.group(2)))
    if len({locutor for locutor, _ in intervenciones}) < 2:
        raise ErrorGuion("El guion necesita a los dos locutores.", 0)
    return intervenciones


def para_voz(frase: str) -> str:
    sin_marcas = re.sub(r"\s*\[C\d+\]|[*_#`]+", "", frase)
    return re.sub(r"\s+", " ", sin_marcas).strip()
