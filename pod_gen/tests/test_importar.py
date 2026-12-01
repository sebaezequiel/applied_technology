import zipfile

import pymupdf
import pytest
from ebooklib import epub

from podgen.capitulos import importar


PNG = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 12, 18), False).tobytes("png")


def _epub(ruta, con_suelto=False, portada=None):
    libro = epub.EpubBook()
    libro.set_identifier("x")
    libro.set_title("Mi libro")
    libro.add_author("Ana")
    caps = []
    for nombre, titulo, texto in [("a", "Primero", "texto uno"), ("b", "Segundo", "texto dos")]:
        c = epub.EpubHtml(title=titulo, file_name=f"{nombre}.xhtml")
        c.content = f"<h1>{titulo}</h1><p>{texto}</p>"
        libro.add_item(c)
        caps.append(c)
    spine = list(caps)
    if con_suelto:
        s = epub.EpubHtml(title="", file_name="a2.xhtml")
        s.content = "<p>continuacion suelta</p>"
        libro.add_item(s)
        spine.insert(1, s)
    libro.toc = caps
    libro.spine = spine
    libro.add_item(epub.EpubNcx())
    libro.add_item(epub.EpubNav())
    if portada:
        libro.set_cover("tapa.png", portada, create_page=False)
    epub.write_epub(str(ruta), libro)
    return ruta


def _pdf(ruta, textos, indice=None):
    doc = pymupdf.open()
    for texto in textos:
        pagina = doc.new_page()
        if texto:
            pagina.insert_text((72, 72), texto)
    if indice:
        doc.set_toc(indice)
    doc.save(ruta)
    return ruta


# Textos distintos: una línea igual en todas las páginas se trata como encabezado repetido.
PAGINAS = [f"aqui se habla de {tema} con detalle." for tema in ("gatos", "perros", "peces", "aves")]


def test_epub_capitulos(tmp_path):
    titulo, autor, caps = importar.extraer(_epub(tmp_path / "l.epub"))
    assert (titulo, autor) == ("Mi libro", "Ana")
    assert [t for t, _ in caps] == ["Primero", "Segundo"]
    assert "texto uno" in caps[0][1] and "texto dos" in caps[1][1]


def test_epub_une_documento_fuera_del_indice(tmp_path):
    _, _, caps = importar.extraer(_epub(tmp_path / "l.epub", con_suelto=True))
    assert len(caps) == 2
    assert "continuacion suelta" in caps[0][1]


def test_pdf_usa_indice(tmp_path):
    ruta = _pdf(tmp_path / "l.pdf", PAGINAS, [[1, "Uno", 1], [1, "Dos", 3]])
    _, _, caps = importar.extraer(ruta)
    assert [t for t, _ in caps] == ["Uno", "Dos"]
    assert "peces" in caps[1][1] and "aves" in caps[1][1] and "perros" not in caps[1][1]


def test_pdf_partes_usa_nivel_dos(tmp_path):
    indice = [[1, "Part I", 1], [2, "Alfa", 1], [1, "Part II", 3], [2, "Beta", 3]]
    _, _, caps = importar.extraer(_pdf(tmp_path / "l.pdf", PAGINAS, indice))
    assert [t for t, _ in caps] == ["Alfa", "Beta"]


def test_pdf_sin_indice(tmp_path):
    _, _, caps = importar.extraer(_pdf(tmp_path / "l.pdf", PAGINAS))
    assert caps and "aves" in " ".join(t for _, t in caps)


def test_pdf_sin_texto(tmp_path):
    with pytest.raises(importar.ErrorImportacion, match="escaneado"):
        importar.extraer(_pdf(tmp_path / "l.pdf", [""]))


@pytest.mark.parametrize("cifrado,falla", [("a.xhtml", True), ("fuente.otf", False)])
def test_epub_drm(tmp_path, cifrado, falla):
    ruta = _epub(tmp_path / "l.epub")
    with zipfile.ZipFile(ruta, "a") as z:
        z.writestr(
            "META-INF/encryption.xml",
            f'<encryption><EncryptedData><CipherData><CipherReference URI="EPUB/{cifrado}"/>'
            "</CipherData></EncryptedData></encryption>")
    if falla:
        with pytest.raises(importar.ErrorImportacion, match="DRM"):
            importar.extraer(ruta)
    else:
        assert importar.extraer(ruta)[2]


@pytest.mark.parametrize("nombre", ["x.pdf", "x.epub", "x.docx"])
def test_invalido(tmp_path, nombre):
    (tmp_path / nombre).write_bytes(b"\x01basura" * 50)
    with pytest.raises(importar.ErrorImportacion):
        importar.extraer(tmp_path / nombre)


def test_pdf_dos_capitulos_en_la_misma_pagina(tmp_path):
    doc = pymupdf.open()
    for lineas in (["Uno", "aqui se habla de gatos con detalle."],
                   ["y los gatos terminan aqui.", "2 Dos", "ahora se habla de perros."],
                   ["tambien de peces."]):
        pagina = doc.new_page()
        for i, linea in enumerate(lineas):
            pagina.insert_text((72, 72 + 30 * i), linea)
    doc.set_toc([[1, "Uno", 1], [1, "Dos", 2], [1, "Tres", 3]])
    doc.save(tmp_path / "l.pdf")
    doc = pymupdf.open()
    _, _, caps = importar.extraer(tmp_path / "l.pdf")
    assert [t for t, _ in caps] == ["Uno", "Dos", "Tres"]
    assert "terminan" in caps[0][1] and "perros" not in caps[0][1]
    assert "perros" in caps[1][1] and "terminan" not in caps[1][1]


def test_pdf_varias_entradas_en_una_pagina_con_titulos_en_ella(tmp_path):
    doc = pymupdf.open()
    pagina = doc.new_page()
    for i, linea in enumerate(["Alfa", "texto sobre gatos.", "Beta", "texto sobre perros."]):
        pagina.insert_text((72, 72 + 30 * i), linea)
    doc.set_toc([[1, "Alfa", 1], [1, "Beta", 1]])
    doc.save(tmp_path / "l.pdf")
    _, _, caps = importar.extraer(tmp_path / "l.pdf")
    assert [t for t, _ in caps] == ["Alfa", "Beta"]
    assert "perros" not in caps[0][1] and "perros" in caps[1][1]


def test_pdf_si_no_encuentra_el_titulo_conserva_ambos_nombres(tmp_path):
    ruta = _pdf(tmp_path / "l.pdf", PAGINAS, [[1, "Uno", 1], [1, "Dos", 3], [1, "Tres", 3]])
    _, _, caps = importar.extraer(ruta)
    assert [t for t, _ in caps] == ["Uno", "Dos / Tres"]
    assert "aves" in caps[1][1]


def test_portada_del_epub(tmp_path):
    ruta = _epub(tmp_path / "l.epub", portada=PNG)
    assert importar.portada(ruta) == (".png", PNG)


def test_portada_del_pdf_es_la_primera_pagina(tmp_path):
    extension, datos = importar.portada(_pdf(tmp_path / "l.pdf", PAGINAS))
    assert extension == ".jpg" and datos[:2] == bytes([0xFF, 0xD8])
    assert pymupdf.Pixmap(datos).width == 600


def test_epub_sin_portada(tmp_path):
    assert importar.portada(_epub(tmp_path / "l.epub")) is None


@pytest.mark.parametrize("nombre", ["x.pdf", "x.epub"])
def test_portada_ilegible_no_falla(tmp_path, nombre):
    (tmp_path / nombre).write_bytes(b"basura" * 20)
    assert importar.portada(tmp_path / nombre) is None
