import zipfile
from pathlib import Path
from xml.etree import ElementTree

from podgen.capitulos import epub, pdf


class ErrorImportacion(Exception):
    """El archivo no se puede importar; el mensaje es para la persona."""


def _tiene_drm(ruta: Path) -> bool:
    with zipfile.ZipFile(ruta) as z:
        if "META-INF/encryption.xml" not in z.namelist():
            return False
        raiz = ElementTree.fromstring(z.read("META-INF/encryption.xml"))
    return any(
        e.get("URI", "").lower().endswith((".xhtml", ".html", ".htm"))
        for e in raiz.iter() if e.tag.endswith("CipherReference"))


def portada(ruta: Path) -> tuple[str, bytes] | None:
    """(extensión, contenido) o None: un libro sin portada se importa igual."""
    modulo = {".epub": epub, ".pdf": pdf}.get(ruta.suffix.lower())
    try:
        return modulo.portada(ruta) if modulo else None
    except Exception:
        return None


def extraer(ruta: Path) -> tuple[str, str, list[tuple[str, str]]]:
    extension = ruta.suffix.lower()
    if extension not in (".pdf", ".epub"):
        raise ErrorImportacion("Solo se admiten archivos PDF o EPUB.")
    try:
        if extension == ".epub" and _tiene_drm(ruta):
            raise ErrorImportacion("El EPUB está protegido con DRM y no se puede leer.")
        titulo, autor, capitulos = (epub if extension == ".epub" else pdf).extraer(ruta)
    except ErrorImportacion:
        raise
    except Exception as error:
        raise ErrorImportacion(
            f"No se pudo leer el archivo: puede estar dañado ({type(error).__name__}).") from error
    if not capitulos:
        motivo = (" Parece un PDF escaneado (imágenes), que todavía no se admite."
                  if extension == ".pdf" else "")
        raise ErrorImportacion("No se encontró texto en el archivo." + motivo)
    return titulo, autor, capitulos
