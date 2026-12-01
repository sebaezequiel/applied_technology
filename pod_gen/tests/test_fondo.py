import socket
import sys

from podgen import fondo


def _puerto_libre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_sin_consola_sirve_la_app_y_anota_en_el_registro(tmp_path, monkeypatch):
    # Con pythonw no hay consola: sys.stdout y sys.stderr son None.
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    registro = tmp_path / "_registro" / "pod_gen.log"
    llamadas = []

    def servir(app, **opciones):
        llamadas.append((app, opciones))
        print("sirviendo")
        print("un aviso", file=sys.stderr)

    puerto = _puerto_libre()
    fondo.main(puerto, registro, servir)

    assert llamadas == [("podgen.api:app_local",
                         {"factory": True, "host": "127.0.0.1", "port": puerto})]
    texto = registro.read_text(encoding="utf-8")
    assert "sirviendo" in texto and "un aviso" in texto
    assert sys.stdout is None and sys.stderr is None


def test_si_ya_hay_algo_en_el_puerto_no_abre_otra(tmp_path):
    llamadas = []
    with socket.socket() as ocupado:
        ocupado.bind(("127.0.0.1", 0))
        ocupado.listen()
        fondo.main(ocupado.getsockname()[1], tmp_path / "pod_gen.log",
                   lambda *a, **k: llamadas.append(a))
    assert llamadas == []


def test_un_registro_grande_empieza_de_cero(tmp_path):
    registro = tmp_path / "pod_gen.log"
    registro.write_text("x" * (fondo.REGISTRO_MAXIMO + 1), encoding="utf-8")
    fondo.main(_puerto_libre(), registro, lambda *a, **k: print("nuevo"))
    assert registro.read_text(encoding="utf-8") == "nuevo\n"
