import pytest

from podgen import cola, config, proyecto
from podgen.proveedores.base import CupoAgotado, ErrorProveedor


class P:
    def __init__(self, nombre):
        self.nombre = nombre


class Entorno:
    """Dobles de generar_capitulo, audio.generar y dormir."""

    def __init__(self, tmp_path, capitulos=3, fallos=()):
        self.carpeta = proyecto.crear(tmp_path, "L", "", [(f"C{i}", "t") for i in range(capitulos)])
        self.fallos = list(fallos)
        self.guiones, self.audios, self.esperas = [], [], []
        self.cola = cola.Cola(
            config.cargar(tmp_path), P("gemini"), P("ollama"),
            generar=self.generar, sonar=self.sonar, dormir=self.dormir)

    def generar(self, carpeta, numero, proveedor):
        self.guiones.append((numero, proveedor.nombre))
        if self.fallos:
            fallo = self.fallos.pop(0)
            if fallo:
                raise fallo
        nombre = f"cap_{numero:02d}"
        ruta = carpeta / "guiones" / f"{nombre}.txt"
        if not ruta.exists():
            proyecto.escribir_atomico(ruta, "LOCUTOR_1: a\nLOCUTOR_2: b\n")
        return [nombre]

    def sonar(self, guion, destino, voces, raiz):
        self.audios.append(destino.stem)
        proyecto.escribir_atomico(destino, b"mp3")

    def dormir(self, segundos):
        self.esperas.append(segundos)

    def estados(self):
        return [c["estado"] for c in proyecto.leer(self.carpeta)["capitulos"]]

    def opcion(self, **cambios):
        proyecto.guardar(self.carpeta, proyecto.leer(self.carpeta) | cambios)


def test_orden(tmp_path):
    e = Entorno(tmp_path)
    estado = proyecto.leer(e.carpeta)
    estado["capitulos"][1]["seleccionado"] = False
    proyecto.guardar(e.carpeta, estado)
    e.cola.ejecutar(e.carpeta)
    assert [n for n, _ in e.guiones] == [1, 3]
    assert e.estados() == ["listo", "pendiente", "listo"]
    uno = proyecto.leer(e.carpeta)["capitulos"][0]
    assert uno["modelo"] == "gemini" and uno["segundos"] is not None and uno["episodios"] == ["cap_01"]


def test_cupo_ollama(tmp_path):
    e = Entorno(tmp_path, 2, [CupoAgotado()])
    e.opcion(al_agotar="ollama")
    e.cola.ejecutar(e.carpeta)
    assert e.guiones == [(1, "gemini"), (1, "ollama"), (2, "gemini")]
    assert proyecto.leer(e.carpeta)["capitulos"][0]["modelo"] == "ollama"


def test_cupo_espera_y_reintenta(tmp_path):
    e = Entorno(tmp_path, 1, [CupoAgotado(reintentar_en=5)])
    e.cola.ejecutar(e.carpeta)
    assert e.guiones == [(1, "gemini"), (1, "gemini")]
    assert sum(e.esperas) == 5 and e.estados() == ["listo"]


@pytest.mark.parametrize("fallo", [ErrorProveedor("clave mala"), OSError("disco")])
def test_error_detiene(tmp_path, fallo):
    e = Entorno(tmp_path, 2, [fallo])
    e.cola.ejecutar(e.carpeta)
    assert e.estados() == ["error", "pendiente"]
    assert str(fallo) in proyecto.leer(e.carpeta)["capitulos"][0]["error"]
    assert str(fallo) in e.cola.situacion()["mensaje"]


def test_retoma_generando(tmp_path):
    e = Entorno(tmp_path, 1)
    estado = proyecto.leer(e.carpeta)
    estado["capitulos"][0]["estado"] = "generando"
    proyecto.guardar(e.carpeta, estado)
    cola.Cola(config.cargar(tmp_path), P("g"), P("o"))
    assert e.estados() == ["pendiente"]


def test_listo_sin_mp3_se_rehace_solo_audio(tmp_path):
    e = Entorno(tmp_path, 1)
    e.cola.ejecutar(e.carpeta)
    (e.carpeta / "audio/cap_01.mp3").unlink()
    e.cola.ejecutar(e.carpeta)
    assert e.audios == ["cap_01", "cap_01"]
    assert e.estados() == ["listo"]
    assert proyecto.leer(e.carpeta)["capitulos"][0]["modelo"] == "gemini"


def test_listo_completo_no_se_repite(tmp_path):
    e = Entorno(tmp_path, 1)
    e.cola.ejecutar(e.carpeta)
    e.cola.ejecutar(e.carpeta)
    assert len(e.guiones) == 1


def test_pausa_interrumpe_espera(tmp_path):
    e = Entorno(tmp_path, 2, [CupoAgotado(reintentar_en=900)])

    def dormir(segundos):
        e.esperas.append(segundos)
        e.cola.pausar()

    e.cola.dormir = dormir
    e.cola.ejecutar(e.carpeta)
    assert len(e.esperas) == 1 and len(e.guiones) == 1
    assert e.estados() == ["pendiente", "pendiente"]


def test_hilo_y_un_solo_libro(tmp_path):
    import threading
    e = Entorno(tmp_path, 1)
    seguir = threading.Event()
    original = e.cola.generar
    e.cola.generar = lambda *a: (seguir.wait(5), original(*a))[1]
    e.cola.iniciar(e.carpeta)
    with pytest.raises(RuntimeError):
        e.cola.iniciar(tmp_path / "otro")
    seguir.set()
    e.cola.hilo.join(5)
    assert e.estados() == ["listo"]


def test_regenerar_audio(tmp_path):
    e = Entorno(tmp_path, 1)
    e.cola.ejecutar(e.carpeta)
    e.cola.regenerar_audio(e.carpeta, "cap_01")
    assert e.audios == ["cap_01", "cap_01"]
