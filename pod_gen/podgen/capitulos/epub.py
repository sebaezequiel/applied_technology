"""EPUB -> capítulos. Limpieza copiada de audix, adaptada para usar la tabla de contenidos."""

import re
import warnings

from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning
from ebooklib import ITEM_DOCUMENT, epub

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

BLOQUES = ["h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "blockquote", "div"]


def limpiar(texto: str) -> str:
    texto = texto.replace("­", "")  # guiones invisibles de corte de línea
    # une palabras cortadas con guion al final de línea: "cor- tada" -> "cortada"
    texto = re.sub(r"(\w)-\s+([a-záéíóúñü])", r"\1\2", texto)
    texto = re.sub(r"[ \t\xa0]+", " ", texto)
    texto = re.sub(r"\n\s*\n+", "\n\n", texto)
    return texto.strip()


def extraer_capitulo(contenido: str):
    soup = BeautifulSoup(contenido, "lxml")
    for etiqueta in soup(["script", "style", "nav", "head"]):
        etiqueta.decompose()

    titulo = ""
    for etiqueta in ["h1", "h2", "h3"]:
        encabezado = soup.find(etiqueta)
        if encabezado and encabezado.get_text(strip=True):
            titulo = encabezado.get_text(" ", strip=True)
            break

    partes = []
    for bloque in soup.find_all(BLOQUES):
        if bloque.find(BLOQUES):  # solo tomamos bloques hoja, para no repetir texto
            continue
        texto = bloque.get_text(" ", strip=True)
        if texto:
            partes.append(texto)

    if not partes:  # plan B: texto suelto sin etiquetas de bloque
        partes = [soup.get_text(" ", strip=True)]

    return titulo, limpiar("\n\n".join(partes))


def metadato(libro, nombre: str) -> str:
    valores = libro.get_metadata("DC", nombre)
    return valores[0][0] if valores else ""


def _titulos_del_indice(entradas, titulos: dict) -> dict:
    for entrada in entradas:
        if isinstance(entrada, (tuple, list)):
            seccion, hijos = entrada
            _titulos_del_indice([seccion], titulos)
            _titulos_del_indice(hijos, titulos)
        else:
            archivo = (getattr(entrada, "href", "") or "").split("#")[0].split("/")[-1]
            if archivo and entrada.title:
                titulos.setdefault(archivo, entrada.title.strip())
    return titulos


IMAGENES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}


def portada(origen) -> tuple[str, bytes] | None:
    """(extensión, contenido) de la imagen de portada. Criterio copiado de audix."""
    libro = epub.read_epub(str(origen))
    # Primero lo que declara el propio EPUB; si no, una imagen que se llame "cover".
    declaradas = [libro.get_item_with_id(atributos.get("content", ""))
                  for _, atributos in libro.get_metadata("OPF", "meta")
                  if atributos.get("name") == "cover"]
    por_nombre = [i for i in libro.get_items()
                  if "cover" in f"{i.get_id()} {i.get_name()}".lower()]
    for item in [*declaradas, *por_nombre]:
        extension = IMAGENES.get(getattr(item, "media_type", None))
        if extension and item.get_content():
            return extension, item.get_content()
    return None


def extraer(origen) -> tuple[str, str, list[tuple[str, str]]]:
    libro = epub.read_epub(str(origen))
    documentos = {i.get_id(): i for i in libro.get_items_of_type(ITEM_DOCUMENT)}
    titulos = _titulos_del_indice(libro.toc, {})
    capitulos: list[list[str]] = []
    for idref, _lineal in libro.spine:
        item = documentos.get(idref)
        if item is None or isinstance(item, epub.EpubNav):
            continue
        encabezado, texto = extraer_capitulo(item.get_content().decode("utf-8", errors="replace"))
        if not texto:
            continue
        titulo = titulos.get(item.get_name().split("/")[-1])
        if titulos and titulo is None and capitulos:
            capitulos[-1][1] += "\n\n" + texto
        else:
            capitulos.append([titulo or encabezado or f"Capítulo {len(capitulos) + 1}", texto])
    return (
        metadato(libro, "title") or origen.stem,
        metadato(libro, "creator"),
        [(t, x) for t, x in capitulos],
    )
