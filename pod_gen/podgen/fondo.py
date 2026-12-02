"""Arranca pod_gen sin ventana, para que se abra sola con Windows (ver deploy/windows)."""
import contextlib
import socket
import traceback
from pathlib import Path

import uvicorn

from podgen import config

PUERTO = 8010
RAIZ = Path(__file__).resolve().parent.parent
REGISTRO = config.carpeta_de_datos(RAIZ) / "_registro" / "pod_gen.log"
REGISTRO_MAXIMO = 1024 * 1024


def puerto_ocupado(puerto: int) -> bool:
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", puerto)) == 0


def main(puerto: int = PUERTO, registro: Path = REGISTRO, servir=uvicorn.run) -> None:
    if puerto_ocupado(puerto):
        return  # ya está abierta (iniciar.bat u otro arranque)
    registro.parent.mkdir(parents=True, exist_ok=True)
    grande = registro.exists() and registro.stat().st_size > REGISTRO_MAXIMO
    # Con pythonw no hay consola: todo lo que se imprima va al registro.
    with open(registro, "w" if grande else "a", encoding="utf-8", buffering=1) as salida:
        with contextlib.redirect_stdout(salida), contextlib.redirect_stderr(salida):
            try:
                servir("podgen.api:app_local", factory=True, host="127.0.0.1", port=puerto)
            except Exception:
                traceback.print_exc()
                raise


if __name__ == "__main__":
    config.migrar(RAIZ, config.carpeta_de_datos(RAIZ))
    main()
