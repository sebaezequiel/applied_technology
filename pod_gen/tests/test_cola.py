import pytest

from podgen import cola, config, proyecto
from podgen.proveedores.base import CupoAgotado, ErrorProveedor


class P:
    def __init__(self, nombre):
        self.nombre = nombre
        self.fallos, self.llamadas = [], 0

    def generar(self, *args):
        self.llamadas += 1
        if self.fallos:
            fallo = self.fallos.pop(0)
            if fallo:
                raise fallo
        return "ok"


CADENA = ("deepseek", "gpt", "gemini", "ollama")


class Entorno:
    """Dobles de generar_capitulo, audio.generar y dormir."""

    def __init__(self, tmp_path, capitulos=3, fallos=()):
        self.carpeta = proyecto.crear(tmp_path, "L", "", [(f"C{i}", "t") for i in range(capitulos)])
        self.fallos = list(fallos)
        self.guiones, self.audios, self.esperas = [], [], []
        self.modelos = [P(n) for n in CADENA]
        self.cola = cola.Cola(
            config.cargar(tmp_path), self.modelos,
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

    def pedir_al_modelo(self):
        """Como el generador real: cada capítulo hace pedidos al proveedor que le dan."""
        def generar(carpeta, numero, proveedor):
            proveedor.generar("i", "t")
            return self.generar(carpeta, numero, proveedor)

        self.cola.generar = generar


def test_orden(tmp_path):
    e = Entorno(tmp_path)
    estado = proyecto.leer(e.carpeta)
    estado["capitulos"][1]["seleccionado"] = False
    proyecto.guardar(e.carpeta, estado)
    e.cola.ejecutar(e.carpeta)
    assert [n for n, _ in e.guiones] == [1, 3]
    assert e.estados() == ["listo", "pendiente", "listo"]
    uno = proyecto.leer(e.carpeta)["capitulos"][0]
    assert uno["modelo"] == "deepseek" and uno["segundos"] is not None and uno["episodios"] == ["cap_01"]


def test_cupo_recorre_la_cadena_en_orden(tmp_path):
    e = Entorno(tmp_path, 1, [CupoAgotado(), CupoAgotado(), CupoAgotado()])
    e.cola.ejecutar(e.carpeta)
    assert e.guiones == [(1, "deepseek"), (1, "gpt"), (1, "gemini"), (1, "ollama")]
    assert proyecto.leer(e.carpeta)["capitulos"][0]["modelo"] == "ollama"
    assert e.esperas == [] and e.estados() == ["listo"]


def test_cada_capitulo_vuelve_al_primero(tmp_path):
    e = Entorno(tmp_path, 2, [CupoAgotado()])
    e.cola.ejecutar(e.carpeta)
    assert e.guiones == [(1, "deepseek"), (1, "gpt"), (2, "deepseek")]


def test_limite_por_minuto_espera_al_mismo_modelo(tmp_path):
    e = Entorno(tmp_path, 1)
    e.pedir_al_modelo()
    e.modelos[0].fallos = [CupoAgotado(reintentar_en=12)]
    e.cola.ejecutar(e.carpeta)
    assert e.guiones == [(1, "deepseek")] and e.modelos[0].llamadas == 2
    assert sum(e.esperas) == 12 and e.estados() == ["listo"]


def test_tropiezo_que_no_se_pasa_cambia_de_modelo(tmp_path):
    e = Entorno(tmp_path, 1)
    e.pedir_al_modelo()
    e.modelos[0].fallos = [CupoAgotado(reintentar_en=30)] * 10
    e.cola.ejecutar(e.carpeta)
    assert e.modelos[0].llamadas == 1 + cola.REINTENTOS_CORTOS
    assert e.guiones == [(1, "gpt")] and sum(e.esperas) == 30 * cola.REINTENTOS_CORTOS


def test_cupo_largo_cambia_sin_esperar(tmp_path):
    e = Entorno(tmp_path, 1)
    e.pedir_al_modelo()
    e.modelos[0].fallos = [CupoAgotado(reintentar_en=900)]
    e.cola.ejecutar(e.carpeta)
    assert e.modelos[0].llamadas == 1 and e.esperas == []
    assert e.guiones == [(1, "gpt")]


def test_sin_ninguno_disponible_espera_y_empieza_de_nuevo(tmp_path):
    e = Entorno(tmp_path, 1, [CupoAgotado(reintentar_en=5)] * 4)
    e.cola.ejecutar(e.carpeta)
    assert [m for _, m in e.guiones] == [*CADENA, "deepseek"]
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
    cola.Cola(config.cargar(tmp_path), [P("g")])
    assert e.estados() == ["pendiente"]


def test_listo_sin_mp3_se_rehace_solo_audio(tmp_path):
    e = Entorno(tmp_path, 1)
    e.cola.ejecutar(e.carpeta)
    (e.carpeta / "audio/cap_01.mp3").unlink()
    e.cola.ejecutar(e.carpeta)
    assert e.audios == ["cap_01", "cap_01"]
    assert e.estados() == ["listo"]
    assert proyecto.leer(e.carpeta)["capitulos"][0]["modelo"] == "deepseek"


def test_listo_completo_no_se_repite(tmp_path):
    e = Entorno(tmp_path, 1)
    e.cola.ejecutar(e.carpeta)
    e.cola.ejecutar(e.carpeta)
    assert len(e.guiones) == 1


def test_pausa_interrumpe_espera(tmp_path):
    e = Entorno(tmp_path, 2)
    e.pedir_al_modelo()
    e.modelos[0].fallos = [CupoAgotado(reintentar_en=90)]

    def dormir(segundos):
        e.esperas.append(segundos)
        e.cola.pausar()

    e.cola.dormir = dormir
    e.cola.ejecutar(e.carpeta)
    assert len(e.esperas) == 1 and e.modelos[0].llamadas == 1 and e.guiones == []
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
