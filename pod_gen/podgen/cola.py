"""Procesa un libro capítulo a capítulo: pausa, cambio de modelo sin cupo y reanudación.

Cada capítulo empieza por el primer modelo de la lista y pasa al siguiente cuando se agota."""

import threading
import time
from pathlib import Path

from podgen import audio, proyecto
from podgen.guion import generador
from podgen.proveedores.base import CupoAgotado


# Una espera de hasta ESPERA_CORTA es un límite por minuto o un tropiezo: se aguarda al mismo
# modelo. Una más larga, o que no se pasa en REINTENTOS_CORTOS, es falta de cupo: va el siguiente.
ESPERA_CORTA = 90
REINTENTOS_CORTOS = 3


class Pausado(Exception):
    pass


class _ConPausa:
    """Envuelve un proveedor para cortar entre llamadas cuando se pide pausa y para aguantar
    las esperas cortas sin cambiar de modelo."""

    def __init__(self, proveedor, pausa: threading.Event, esperar):
        self.proveedor, self.pausa, self.esperar = proveedor, pausa, esperar

    def __getattr__(self, nombre):
        return getattr(self.proveedor, nombre)

    def generar(self, *args):
        reintentos = 0
        while True:
            if self.pausa.is_set():
                raise Pausado()
            try:
                return self.proveedor.generar(*args)
            except CupoAgotado as error:
                if error.reintentar_en > ESPERA_CORTA or reintentos == REINTENTOS_CORTOS:
                    raise
                reintentos += 1
                self.esperar(error)


class Cola:
    def __init__(self, cfg, proveedores, generar=None, sonar=None, dormir=None):
        """`proveedores` va en orden de prioridad."""
        self.cfg, self.proveedores = cfg, list(proveedores)
        self.generar = generar or generador.generar_capitulo
        self.sonar = sonar or audio.generar
        self._pausa = threading.Event()
        self.dormir = dormir or self._pausa.wait
        self._candado = threading.Lock()
        self.hilo: threading.Thread | None = None
        self._situacion = self._vacia()
        self._recuperar()

    @staticmethod
    def _vacia(mensaje: str = "") -> dict:
        return {"libro": None, "capitulo": None, "mensaje": mensaje, "reintento_en": None}

    def _recuperar(self) -> None:
        """Lo que quedó 'generando' al cerrarse la app vuelve a estar pendiente."""
        for ruta in self.cfg.raiz_libros.glob("podcast_*/estado.json"):
            estado = proyecto.leer(ruta.parent)
            colgados = [c for c in estado["capitulos"] if c["estado"] == "generando"]
            for capitulo in colgados:
                capitulo["estado"] = "pendiente"
            if colgados:
                proyecto.guardar(ruta.parent, estado)

    def _actualizar(self, carpeta: Path, numero: int, **cambios) -> None:
        estado = proyecto.leer(carpeta)
        next(c for c in estado["capitulos"] if c["numero"] == numero).update(cambios)
        proyecto.guardar(carpeta, estado)

    def iniciar(self, carpeta: Path) -> None:
        with self._candado:
            if self.hilo and self.hilo.is_alive():
                if self._situacion["libro"] != carpeta.name or self._pausa.is_set():
                    raise RuntimeError("Hay un libro en proceso. Pausalo o esperá a que termine.")
                return
            self._pausa.clear()
            self._situacion = self._vacia("Empezando…") | {"libro": carpeta.name}
            self.hilo = threading.Thread(target=self._procesar, args=(carpeta,), daemon=True)
            self.hilo.start()

    def pausar(self) -> None:
        self._pausa.set()
        if self.hilo and self.hilo.is_alive():
            self._situacion["mensaje"] = "Pausando: termina el paso en curso…"

    def situacion(self) -> dict:
        activo = bool(self.hilo and self.hilo.is_alive())
        return self._situacion | {"activo": activo}

    def ocupado_con(self, carpeta: Path) -> bool:
        return self.situacion()["activo"] and self._situacion["libro"] == carpeta.name

    def regenerar_audio(self, carpeta: Path, episodio: str) -> None:
        voces = proyecto.leer(carpeta)["voces"]
        self.sonar(carpeta / "guiones" / f"{episodio}.txt",
                   carpeta / "audio" / f"{episodio}.mp3", voces, self.cfg.raiz_voces)

    def ejecutar(self, carpeta: Path) -> None:
        self._pausa.clear()
        self._procesar(carpeta)

    def _completo(self, carpeta: Path, capitulo: dict) -> bool:
        return capitulo["estado"] == "listo" and all(
            (carpeta / "guiones" / f"{e}.txt").exists() and (carpeta / "audio" / f"{e}.mp3").exists()
            for e in capitulo["episodios"])

    def _procesar(self, carpeta: Path) -> None:
        numeros = [c["numero"] for c in proyecto.leer(carpeta)["capitulos"] if c["seleccionado"]]
        for numero in numeros:
            capitulo = next(c for c in proyecto.leer(carpeta)["capitulos"] if c["numero"] == numero)
            if self._completo(carpeta, capitulo):
                continue
            if self._pausa.is_set() or not self._capitulo(carpeta, capitulo):
                if self._pausa.is_set():
                    self._situacion = self._vacia("En pausa.")
                return
        self._situacion = self._vacia("Listo.")

    def _capitulo(self, carpeta: Path, capitulo: dict) -> bool:
        numero = capitulo["numero"]
        segundos = capitulo["segundos"] or 0
        proveedor, *siguientes = self.proveedores
        self._situacion = {"libro": carpeta.name, "capitulo": numero,
                           "mensaje": f"Generando capítulo {numero}", "reintento_en": None}
        while True:
            self._actualizar(carpeta, numero, estado="generando", error=None)
            inicio = time.monotonic()
            try:
                estado = proyecto.leer(carpeta)
                hechos = capitulo["episodios"] and all(
                    (carpeta / "guiones" / f"{e}.txt").exists() for e in capitulo["episodios"])
                if hechos:  # solo falta audio: se conserva el modelo que escribió el guion
                    episodios, modelo = capitulo["episodios"], capitulo["modelo"]
                else:
                    episodios = self.generar(
                        carpeta, numero, _ConPausa(proveedor, self._pausa, self._esperar))
                    modelo = proveedor.nombre
                    self._actualizar(carpeta, numero, episodios=episodios, modelo=modelo)
                    capitulo |= {"episodios": episodios, "modelo": modelo}
                for episodio in episodios:
                    if self._pausa.is_set():
                        raise Pausado()
                    if not (carpeta / "audio" / f"{episodio}.mp3").exists():
                        self._situacion["mensaje"] = f"Generando audio de {episodio}"
                        self.sonar(carpeta / "guiones" / f"{episodio}.txt",
                                   carpeta / "audio" / f"{episodio}.mp3",
                                   estado["voces"], self.cfg.raiz_voces)
            except Pausado:
                segundos += time.monotonic() - inicio
                self._actualizar(carpeta, numero, estado="pendiente", segundos=round(segundos))
                return False
            except CupoAgotado as error:
                segundos += time.monotonic() - inicio
                self._actualizar(carpeta, numero, estado="pendiente", segundos=round(segundos))
                if siguientes:
                    proveedor, *siguientes = siguientes
                    self._situacion["mensaje"] = (
                        f"{error}. Capítulo {numero} con {proveedor.nombre}")
                    continue
                self._esperar(error)  # no queda ninguno: se vuelve a empezar la lista
                if self._pausa.is_set():
                    return False
                proveedor, *siguientes = self.proveedores
                continue
            except Exception as error:
                mensaje = str(error) or type(error).__name__
                self._actualizar(carpeta, numero, estado="error", error=mensaje,
                                 segundos=round(segundos + time.monotonic() - inicio))
                self._situacion = self._vacia(f"Detenido en el capítulo {numero}: {mensaje}")
                return False
            segundos += time.monotonic() - inicio
            self._actualizar(carpeta, numero, estado="listo", episodios=episodios,
                             modelo=modelo, segundos=round(segundos))
            return True

    def _esperar(self, error: CupoAgotado) -> None:
        anterior = self._situacion["mensaje"]
        self._situacion["mensaje"] = f"{error}. Esperando para reintentar."
        self._situacion["reintento_en"] = int(time.time()) + error.reintentar_en
        restante = error.reintentar_en
        while restante > 0 and not self._pausa.is_set():
            paso = min(restante, 60)
            self.dormir(paso)
            restante -= paso
        self._situacion["reintento_en"] = None
        if not self._pausa.is_set():
            self._situacion["mensaje"] = anterior
