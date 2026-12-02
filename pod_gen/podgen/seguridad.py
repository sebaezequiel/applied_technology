"""Acceso desde fuera de la PC: clave única, sesiones y freno a los intentos fallidos.

Copiado de audix para que las dos apps no dependan una de la otra.

La clave no se guarda: se guarda su derivado con scrypt y una sal aleatoria.
Las sesiones son tokens al azar; en disco solo queda su SHA-256.
Todo vive en `_seguridad/`, dentro de la carpeta de datos (por defecto C:/pod_gen-data).

Para crear o cambiar la clave, en la PC:

    python -m podgen.seguridad
"""

import hashlib
import hmac
import json
import secrets
import threading
import time
from pathlib import Path

from podgen import proyecto

NOMBRE_CARPETA = "_seguridad"
LARGO_MINIMO = 10
LARGO_MAXIMO = 200
DURACION_SESION = 30 * 24 * 3600  # 30 días
SESIONES_MAXIMAS = 10

# Parámetros de scrypt: ~32 MB de memoria por intento, caro de probar a fuerza bruta.
SCRYPT_N = 2 ** 15
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_MEMORIA = 128 * 1024 * 1024

_candado = threading.Lock()


class ClaveInvalida(ValueError):
    """La clave elegida no cumple los requisitos."""


def carpeta(datos: Path) -> Path:
    return Path(datos) / NOMBRE_CARPETA


def _leer(ruta: Path, vacio):
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return vacio


def _guardar(ruta: Path, contenido) -> None:
    proyecto.escribir_atomico(ruta, json.dumps(contenido))


def _derivar(clave: str, sal: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(
        clave.encode("utf-8"), salt=sal, n=n, r=r, p=p, maxmem=SCRYPT_MEMORIA, dklen=32)


# ---------- Clave ----------

def hay_clave(datos: Path) -> bool:
    registro = _leer(carpeta(datos) / "clave.json", None)
    return isinstance(registro, dict) and "hash" in registro


def guardar_clave(datos: Path, clave: str) -> None:
    """Crea o reemplaza la clave. Cierra todas las sesiones abiertas."""
    if len(clave) < LARGO_MINIMO:
        raise ClaveInvalida(f"La clave tiene que tener al menos {LARGO_MINIMO} caracteres")
    if len(clave) > LARGO_MAXIMO:
        raise ClaveInvalida(f"La clave no puede superar los {LARGO_MAXIMO} caracteres")
    sal = secrets.token_bytes(16)
    registro = {
        "algoritmo": "scrypt", "n": SCRYPT_N, "r": SCRYPT_R, "p": SCRYPT_P, "sal": sal.hex(),
        "hash": _derivar(clave, sal, SCRYPT_N, SCRYPT_R, SCRYPT_P).hex(),
    }
    with _candado:
        _guardar(carpeta(datos) / "clave.json", registro)
        _guardar(carpeta(datos) / "sesiones.json", {})


def clave_correcta(datos: Path, clave: str) -> bool:
    registro = _leer(carpeta(datos) / "clave.json", None)
    if not isinstance(registro, dict) or len(clave) > LARGO_MAXIMO:
        return False
    try:
        esperado = bytes.fromhex(registro["hash"])
        calculado = _derivar(
            clave, bytes.fromhex(registro["sal"]), registro["n"], registro["r"], registro["p"])
    except (KeyError, TypeError, ValueError):
        return False
    return hmac.compare_digest(calculado, esperado)


# ---------- Sesiones ----------

def _huella(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _sesiones_vigentes(datos: Path) -> dict:
    sesiones = _leer(carpeta(datos) / "sesiones.json", {})
    if not isinstance(sesiones, dict):
        return {}
    ahora = time.time()
    return {h: v for h, v in sesiones.items() if isinstance(v, (int, float)) and v > ahora}


def abrir_sesion(datos: Path) -> str:
    """Crea una sesión y devuelve su token (solo se entrega una vez, en la cookie)."""
    token = secrets.token_urlsafe(32)
    with _candado:
        sesiones = _sesiones_vigentes(datos)
        # Si hay demasiadas, se cierran las que vencen antes.
        while len(sesiones) >= SESIONES_MAXIMAS:
            del sesiones[min(sesiones, key=sesiones.get)]
        sesiones[_huella(token)] = time.time() + DURACION_SESION
        _guardar(carpeta(datos) / "sesiones.json", sesiones)
    return token


def sesion_valida(datos: Path, token: str | None) -> bool:
    if not token or len(token) > 200:
        return False
    return _huella(token) in _sesiones_vigentes(datos)


def cerrar_sesion(datos: Path, token: str | None) -> None:
    if not token:
        return
    with _candado:
        sesiones = _sesiones_vigentes(datos)
        if sesiones.pop(_huella(token), None) is not None:
            _guardar(carpeta(datos) / "sesiones.json", sesiones)


# ---------- Freno a intentos fallidos ----------

class Freno:
    """Tras varios fallos seguidos, bloquea los intentos por un rato que se va duplicando.

    Es global y no por IP: hay un solo usuario y detrás del proxy todas las
    conexiones llegan desde la misma dirección.
    """

    INTENTOS_LIBRES = 5
    ESPERA_INICIAL = 30
    ESPERA_MAXIMA = 15 * 60

    def __init__(self):
        self._candado = threading.Lock()
        self.reiniciar()

    def reiniciar(self) -> None:
        with self._candado:
            self._fallos = 0
            self._hasta = 0.0

    def segundos_de_espera(self) -> int:
        with self._candado:
            return max(0, int(self._hasta - time.time() + 0.999))

    def anotar_fallo(self) -> None:
        with self._candado:
            self._fallos += 1
            extra = self._fallos - self.INTENTOS_LIBRES
            if extra >= 0:
                espera = min(self.ESPERA_MAXIMA, self.ESPERA_INICIAL * (2 ** extra))
                self._hasta = time.time() + espera


# ---------- Uso desde la PC ----------

def _principal() -> int:
    import getpass

    from podgen import config

    raiz = Path(__file__).resolve().parent.parent
    datos = config.carpeta_de_datos(raiz)
    config.migrar(raiz, datos)  # si la clave estaba junto al código, se conserva
    print()
    print("pod_gen - crear o cambiar la clave para entrar desde el celular")
    if hay_clave(datos):
        print("Ya hay una clave. Si seguis, se reemplaza y se cierran todas las sesiones.")
    print(f"La clave tiene que tener al menos {LARGO_MINIMO} caracteres. No se muestra al escribir.")
    print()
    clave = getpass.getpass("Clave nueva: ")
    if clave != getpass.getpass("Repetila:    "):
        print("Las claves no coinciden. No se cambio nada.")
        return 1
    try:
        guardar_clave(datos, clave)
    except ClaveInvalida as error:
        print(f"{error}. No se cambio nada.")
        return 1
    print("Listo. Clave guardada.")
    return 0


if __name__ == "__main__":
    raise SystemExit(_principal())
