"""Una cita textual es «…»[Cn]; solo se conserva como cita si está verificada."""

import re
import unicodedata

PALABRAS_DE_CITA = 6
ENTRECOMILLADO = re.compile(r'(?:«([^«»\n]*)»|“([^“”\n]*)”|"([^"\n]*)")(\s*\[C(\d+)\])?')


def _normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFKC", texto).replace("­", "")
    texto = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", texto)
    texto = re.sub(r"[«»“”\"]", '"', texto)
    texto = re.sub(r"[‘’]", "'", texto)
    return re.sub(r"\s+", " ", texto).strip().casefold()


def verificar(candidatas: list[str], original: str) -> list[str]:
    fuente = _normalizar(original)
    presentes = []
    for cita in candidatas:
        limpia = _normalizar(cita).strip(' ".,;:')
        if limpia and limpia in fuente:
            presentes.append(cita)
    return presentes


def copiadas(guion: str, originales: dict[str, str]) -> bool:
    """True si alguna cita del guion repite el original en vez de traducirlo."""
    for m in ENTRECOMILLADO.finditer(guion):
        original = originales.get(f"C{m.group(5)}")
        dentro = next(g for g in m.groups()[:3] if g is not None)
        if original and verificar([dentro], original):
            return True
    return False


def depurar(guion: str, verificadas: dict[str, str], idioma: str) -> str:
    def revisar(m: re.Match) -> str:
        dentro = next(g for g in m.groups()[:3] if g is not None)
        etiqueta = f"C{m.group(5)}" if m.group(5) else None
        original = verificadas.get(etiqueta)
        valida = original is not None
        if valida and idioma == "es":
            valida = bool(verificar([dentro], original))
        if valida:
            return f"«{dentro}»[{etiqueta}]"
        # Un término corto sin etiqueta no se presenta como cita textual.
        if etiqueta is None and len(dentro.split()) < PALABRAS_DE_CITA:
            return m.group(0)
        return dentro

    texto = ENTRECOMILLADO.sub(revisar, guion)
    return re.sub(r"\s*\[(C\d+)\]", lambda m: m.group(0) if m.group(1) in verificadas
                  and texto[:m.start()].endswith("»") else "", texto)
