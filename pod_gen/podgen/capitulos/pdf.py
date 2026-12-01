"""PDF -> capítulos: índice interno si existe; si no, títulos detectados (copiado de audix)."""

import logging
import re

import pdfplumber
import pymupdf

logging.getLogger("pdfminer").setLevel(logging.ERROR)

_PATRON_TITULO_NUMERADO = re.compile(r"^\d{1,2}(\.\d{1,2})*[.)]?\s+[A-ZÁÉÍÓÚÑÜ]")


_LARGO_MAXIMO_TITULO = 60


def _limpiar_prosa(lineas: list[str]) -> str:
    """Une líneas cortadas por el maquetado y reconstruye párrafos."""
    parrafos = []
    parrafo_actual = []

    for linea in lineas:
        linea_stripped = linea.strip()
        if not linea_stripped:
            if parrafo_actual:
                parrafos.append(" ".join(parrafo_actual))
                parrafo_actual = []
        else:
            # Si la línea anterior termina con guion, es una palabra cortada
            if parrafo_actual and parrafo_actual[-1].endswith("-"):
                parrafo_actual[-1] = parrafo_actual[-1][:-1] + linea_stripped
            else:
                parrafo_actual.append(linea_stripped)

    if parrafo_actual:
        parrafos.append(" ".join(parrafo_actual))

    return "\n\n".join(p for p in parrafos if p)


def _clave_repetida(linea: str) -> str:
    """
    Clave para comparar encabezados entre páginas: sin dígitos (los números de
    página cambian), sin espacios repetidos y en minúsculas.
    """
    sin_numeros = re.sub(r"\d+", "", linea)
    return re.sub(r"\s+", " ", sin_numeros).strip().lower()


def _encontrar_repetidas(paginas_lineas: list[list[str]], umbral: float = 0.3) -> set[str]:
    """
    Detecta claves de líneas que aparecen en más del `umbral` de páginas
    (encabezados y pies repetidos). Solo considera líneas cortas (< 60 caracteres).
    Devuelve claves normalizadas con _clave_repetida.
    """
    if not paginas_lineas:
        return set()
    from collections import Counter
    conteo: Counter = Counter()
    for lineas in paginas_lineas:
        vistas = set()
        for linea in lineas:
            limpia = linea.strip()
            if limpia and len(limpia) < 60:
                clave = _clave_repetida(limpia)
                if clave:
                    vistas.add(clave)
        for clave in vistas:
            conteo[clave] += 1
    total_paginas = len(paginas_lineas)
    # Un encabezado de páginas alternadas (izquierda/derecha) aparece en cerca de la mitad.
    # Se exige un mínimo de apariciones para no borrar líneas comunes por casualidad.
    minimo = 2 if total_paginas < 10 else 4
    return {
        clave for clave, n in conteo.items()
        if n >= minimo and n / total_paginas >= umbral
    }


def _extraer_lineas_con_tamano(pagina) -> list[tuple[str, float]]:
    """
    Devuelve lista de (texto_linea, tamaño_fuente_promedio) para la página.
    Agrupa los chars por línea (mismo y≈).
    """
    words = pagina.extract_words(extra_attrs=["size"])
    if not words:
        return []

    # Agrupa por línea (tolerancia vertical de 3 pts)
    lineas: dict[float, list] = {}
    for word in words:
        y = round(word["top"] / 3) * 3
        if y not in lineas:
            lineas[y] = []
        lineas[y].append(word)

    resultado = []
    for y in sorted(lineas):
        palabras = sorted(lineas[y], key=lambda w: w["x0"])
        texto = " ".join(w["text"] for w in palabras)
        tamano = sum(w.get("size", 10) for w in palabras) / len(palabras)
        resultado.append((texto, tamano))
    return resultado


def _tamano_cuerpo(lineas_con_tamano: list[tuple[str, float]]) -> float:
    """Estima el tamaño de fuente del cuerpo de texto (moda)."""
    from collections import Counter
    tamanios = [round(t) for _, t in lineas_con_tamano if t > 0]
    if not tamanios:
        return 10.0
    return Counter(tamanios).most_common(1)[0][0]


def _es_encabezado_apuntes(texto: str, tamano: float, tamano_cuerpo: float) -> bool:
    """
    Un título de apuntes es una línea corta que no parece parte de una oración:
    - Como máximo _LARGO_MAXIMO_TITULO caracteres
    - No termina en puntuación de oración (. , ; : ?)
    - Y además: letra más grande que el cuerpo, o toda en mayúsculas, o numerada ("2.1 Título")
    """
    t = texto.strip()
    if not t or len(t) > _LARGO_MAXIMO_TITULO or t[-1] in ".,;:?!¿":
        return False
    es_grande = tamano > tamano_cuerpo + 0.5
    es_mayuscula = t.isupper() and len(t) > 2
    es_numerado = bool(_PATRON_TITULO_NUMERADO.match(t))
    return es_grande or es_mayuscula or es_numerado


def _titulo_de_respaldo(lineas: list[str], numero: int) -> str:
    """
    Título para un capítulo sin encabezado. Usa la primera línea solo si es corta
    y no parece una oración; si no, usa "Capítulo N".
    """
    primera = next((linea.strip() for linea in lineas if linea.strip()), "")
    if primera and len(primera) <= _LARGO_MAXIMO_TITULO and primera[-1] not in ".,;:?!¿":
        return primera
    return f"Capítulo {numero}"


def _dividir_en_capitulos(
    paginas_lineas: list[list[str]],
    tamanos_por_pagina: list[list[tuple[str, float]]] | None = None,
) -> list[tuple[str, list[str]]]:
    """
    Recibe las líneas de cada página y devuelve lista de (titulo, lineas_del_capitulo).
    """
    repetidas = _encontrar_repetidas(paginas_lineas)

    # Aplana todo en una secuencia de (tipo_linea, texto, tamaño)
    lineas_globales: list[tuple[str, str, float]] = []  # tipo, texto, tamaño
    tamano_cuerpo_global = 10.0

    if tamanos_por_pagina:
        todos = [item for pagina in tamanos_por_pagina for item in pagina]
        tamano_cuerpo_global = _tamano_cuerpo(todos)

    for i, lineas_pag in enumerate(paginas_lineas):
        tamanos_pag = tamanos_por_pagina[i] if tamanos_por_pagina else []
        tamanos_dict = {t: s for t, s in tamanos_pag}

        for linea in lineas_pag:
            t = linea.strip()
            if not t or (len(t) < 60 and _clave_repetida(t) in repetidas):
                continue
            tamano = tamanos_dict.get(t, tamano_cuerpo_global)

            if _es_encabezado_apuntes(t, tamano, tamano_cuerpo_global):
                lineas_globales.append(("enc", t, tamano))
            else:
                lineas_globales.append(("text", t, tamano))

        lineas_globales.append(("salto_pagina", "", 0.0))

    # Con encabezados: acumular texto bajo cada encabezado
    capitulos = []
    titulo_actual = ""
    bloque_actual: list[str] = []

    for tipo_l, texto, _ in lineas_globales:
        if tipo_l == "enc":
            if bloque_actual or titulo_actual:
                capitulos.append((titulo_actual, bloque_actual))
            titulo_actual = texto
            bloque_actual = []
        elif tipo_l == "text":
            bloque_actual.append(texto)
        # salto_pagina: se ignora cuando hay encabezados explícitos

    if bloque_actual or titulo_actual:
        capitulos.append((titulo_actual, bloque_actual))

    # Fusiona capítulos que solo tienen título y ningún texto
    # Un título sin texto debajo no es un capítulo: su texto pasa a ser la primera
    # línea del capítulo siguiente, que conserva su propio título.
    fusionados: list[tuple[str, list[str]]] = []
    pendientes: list[str] = []
    for titulo, lineas in capitulos:
        if not lineas:
            if titulo:
                pendientes.append(titulo)
            continue
        fusionados.append((titulo, pendientes + lineas))
        pendientes = []
    if pendientes and fusionados:
        titulo_ultimo, lineas_ultimo = fusionados[-1]
        fusionados[-1] = (titulo_ultimo, lineas_ultimo + pendientes)

    # Elimina capítulos que quedaron vacíos al final
    return [(t, l) for t, l in fusionados if l]


def _cortes(indice: list) -> list[tuple[str, int]]:
    """(título, página desde 0) de las entradas que separan capítulos."""
    nivel = [e for e in indice if e[0] == 1]
    if any(re.match(r"\s*(part|parte)\b", e[1], re.I) for e in nivel):
        nivel = [e for e in indice if e[0] == 2] or nivel
    cortes = [(titulo.strip(), pagina - 1) for _, titulo, pagina, *_resto in nivel if pagina >= 1]
    return sorted(cortes, key=lambda corte: corte[1])  # estable: respeta el orden del índice


def _clave_titulo(texto: str) -> str:
    """Para comparar un título del índice con una línea: sin numeración ni puntuación."""
    texto = re.sub(r"^\s*\d+(\.\d+)*[.)]?\s+", "", texto)
    return " ".join(re.findall(r"\w+", texto.casefold()))


def _ubicar(cortes: list[tuple[str, int]], paginas: list[list[str]]) -> list[tuple[str, int]]:
    """
    (título, línea donde empieza) sobre todas las líneas seguidas. Varios capítulos en
    una página se separan por la línea de su título; si no aparece, se unen sus nombres.
    """
    inicios = [0]
    for pagina in paginas:
        inicios.append(inicios[-1] + len(pagina))
    ubicados: list[tuple[str, int]] = []
    pagina_anterior = None
    for titulo, pagina in cortes:
        if pagina >= len(paginas):
            continue
        anterior = ubicados[-1][1] if ubicados else -1
        clave = _clave_titulo(titulo)
        linea = next(
            (inicios[pagina] + i for i, texto in enumerate(paginas[pagina])
             if inicios[pagina] + i > anterior and clave and _clave_titulo(texto) == clave), None)
        if not ubicados:
            # Lo que precede al primer título en su página es parte del primer capítulo.
            linea = inicios[pagina]
        elif linea is None and pagina != pagina_anterior:
            linea = inicios[pagina]
        if linea is None or linea <= anterior:
            ubicados[-1] = (f"{ubicados[-1][0]} / {titulo}", anterior)
        else:
            ubicados.append((titulo, linea))
        pagina_anterior = pagina
    return ubicados


ANCHO_PORTADA = 600


def portada(origen) -> tuple[str, bytes]:
    """La primera página, dibujada como imagen."""
    with pymupdf.open(stream=origen.read_bytes(), filetype="pdf") as doc:
        pagina = doc[0]
        escala = ANCHO_PORTADA / pagina.rect.width
        imagen = pagina.get_pixmap(matrix=pymupdf.Matrix(escala, escala), alpha=False)
        return ".jpg", imagen.tobytes("jpg", jpg_quality=85)


def extraer(origen) -> tuple[str, str, list[tuple[str, str]]]:
    # Desde memoria: con un PDF dañado pymupdf puede dejar el archivo tomado.
    with pymupdf.open(stream=origen.read_bytes(), filetype="pdf") as doc:
        meta, indice = doc.metadata or {}, doc.get_toc()
    # El archivo se abre aquí para que se cierre aunque pdfplumber falle (importa en Windows).
    with open(origen, "rb") as archivo, pdfplumber.open(archivo) as pdf:
        con_tamano = [_extraer_lineas_con_tamano(p) for p in pdf.pages]
    paginas = [[t for t, _ in pagina] for pagina in con_tamano]
    cortes = _ubicar(_cortes(indice), paginas)
    if len(cortes) >= 2:
        repetidas = _encontrar_repetidas(paginas)
        lineas_todas = [linea for pagina in paginas for linea in pagina]
        crudos = []
        for i, (titulo, desde) in enumerate(cortes):
            hasta = cortes[i + 1][1] if i + 1 < len(cortes) else len(lineas_todas)
            crudos.append((titulo, [
                linea for linea in lineas_todas[desde:hasta]
                if _clave_repetida(linea) not in repetidas]))
    else:
        crudos = _dividir_en_capitulos(paginas, con_tamano)
    capitulos = []
    for titulo, lineas in crudos:
        texto = _limpiar_prosa(lineas)
        if texto.strip():
            capitulos.append((titulo or _titulo_de_respaldo(lineas, len(capitulos) + 1), texto))
    return meta.get("title") or origen.stem, meta.get("author") or "", capitulos
