"""Frases de un guion con el momento en que suenan, para los subtítulos."""

import math
import re
from pathlib import Path

LARGO_DE_FRASE = 140
HOLGURA = 80  # cuánto puede saltar la búsqueda de la siguiente palabra dicha

FIN_DE_ORACION = re.compile(r"[.!?…]+[\"'»”’)\]]*(?=\s)")
PAUSA = re.compile(r"[,;:—](?=\s)")


def ruta(mp3: Path) -> Path:
    return mp3.with_name(f"{mp3.stem}.subtitulos.json")


def _cortes_largos(texto: str, desde: int, hasta: int, maximo: int) -> list[int]:
    """Dónde cortar una oración larga: en una pausa y, si no hay, entre dos palabras."""
    cortes = []
    while len(texto[desde:hasta].strip()) > maximo:
        desde += len(texto[desde:hasta]) - len(texto[desde:hasta].lstrip())
        limite = desde + maximo
        pausas = [m.end() for m in PAUSA.finditer(texto, desde, limite + 1)
                  if m.end() - desde >= maximo // 4 and m.end() <= limite]
        if pausas:
            corte = pausas[-1]
        else:
            # Sin pausas se reparte parejo, para no dejar una palabra suelta al final.
            largo = len(texto[desde:hasta].strip())
            parejo = math.ceil(largo / math.ceil(largo / maximo))
            corte = texto.rfind(" ", desde + 1, desde + parejo + 1)
            if corte < 0:
                corte = texto.find(" ", limite)
            if corte < 0 or corte >= hasta:
                break
        cortes.append(corte)
        desde = corte
    return cortes


def partir(texto: str, maximo: int | None = LARGO_DE_FRASE) -> list[tuple[int, str]]:
    """(posición, frase): una por oración y, con `maximo`, las largas en trozos."""
    limites = [0, *(m.end() for m in FIN_DE_ORACION.finditer(texto)), len(texto)]
    frases = []
    for desde, hasta in zip(limites, limites[1:]):
        interiores = _cortes_largos(texto, desde, hasta, maximo) if maximo else []
        puntos = [desde, *interiores, hasta]
        for a, b in zip(puntos, puntos[1:]):
            frase = texto[a:b].strip()
            if frase:
                frases.append((texto.index(frase, a), frase))
    return frases


def _ubicar(texto: str, palabras: list[tuple[float, str]]) -> list[tuple[int, float]]:
    """(posición, segundo) de cada palabra dicha que se encuentra en el texto, en orden."""
    plano, cursor, perdidas, halladas = texto.lower(), 0, 0, []
    for segundo, palabra in palabras:
        buscada = palabra.lower()
        posicion = plano.find(buscada, cursor)
        if buscada and 0 <= posicion <= cursor + HOLGURA + perdidas:
            halladas.append((posicion, segundo))
            cursor, perdidas = posicion + len(buscada), 0
        else:  # la voz la leyó distinto (un número, una sigla)
            perdidas += 2 * len(buscada)
    return halladas


def alinear(texto: str, palabras: list[tuple[float, str]], inicio: float,
            duracion: float) -> list[dict]:
    """
    Frases de una intervención con tiempos absolutos. `palabras` trae el segundo de cada
    una contando desde `inicio`; sin marcas, el tiempo se reparte según el largo del texto.
    """
    frases = partir(texto)
    if not frases:
        return []
    halladas = _ubicar(texto, palabras)
    comienzos = [
        next((s for p, s in halladas if posicion <= p < posicion + len(frase)), None)
        for posicion, frase in frases]
    comienzos[0] = 0.0
    for i, (posicion, _) in enumerate(frases):
        if comienzos[i] is not None:
            continue
        siguiente = next((j for j in range(i + 1, len(frases)) if comienzos[j] is not None), None)
        hasta_posicion, hasta = ((len(texto), duracion) if siguiente is None
                                 else (frases[siguiente][0], comienzos[siguiente]))
        antes_posicion, antes = frases[i - 1][0], comienzos[i - 1]
        avance = (posicion - antes_posicion) / max(hasta_posicion - antes_posicion, 1)
        comienzos[i] = antes + (hasta - antes) * avance
    for i in range(len(comienzos)):
        anterior = comienzos[i - 1] if i else 0.0
        comienzos[i] = min(max(comienzos[i], anterior), duracion)
    finales = [*comienzos[1:], duracion]
    return [{"inicio": round(inicio + a, 3), "fin": round(inicio + b, 3), "texto": frase}
            for (_, frase), a, b in zip(frases, comienzos, finales)]
