"""API local y pantalla. Solo para esta PC: valida Host y Origin."""

import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from podgen import audio, config, proyecto
from podgen.capitulos import importar
from podgen.cola import Cola
from podgen.guion.formato import ErrorGuion
from podgen.proveedores.gemini import Gemini
from podgen.proveedores.ollama import Ollama

RAIZ = Path(__file__).resolve().parent.parent
LIBRO = re.compile(r"podcast_[a-z0-9_]+")
EPISODIO = re.compile(r"cap_\d+(_parte_\d)?")
ORIGENES = {"http://127.0.0.1:8010", "http://localhost:8010"}


class Cambios(BaseModel):
    titulo: str | None = None
    voces: dict[str, str] | None = None
    al_agotar: Literal["esperar", "ollama"] | None = None
    seleccion: list[int] | None = None


def crear_app(cfg, cola) -> FastAPI:
    app = FastAPI(title="pod_gen", docs_url=None, redoc_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.middleware("http")
    async def mismo_origen(pedido: Request, seguir):
        origen = pedido.headers.get("origin")
        if pedido.method not in ("GET", "HEAD") and origen and origen not in ORIGENES:
            return JSONResponse({"detail": "Origen no permitido."}, status_code=403)
        return await seguir(pedido)

    def carpeta_de(libro: str) -> Path:
        carpeta = cfg.raiz_libros / libro
        if not LIBRO.fullmatch(libro) or not (carpeta / "estado.json").exists():
            raise HTTPException(404, "Libro no encontrado.")
        return carpeta

    def archivo_de(libro: str, episodio: str, sub: str, extension: str) -> Path:
        ruta = carpeta_de(libro) / sub / f"{episodio}.{extension}"
        if not EPISODIO.fullmatch(episodio) or not ruta.exists():
            raise HTTPException(404, "Archivo no encontrado.")
        return ruta

    def ver(carpeta: Path) -> dict:
        return {"id": carpeta.name, **proyecto.leer(carpeta)}

    def libre(carpeta: Path) -> None:
        if cola.ocupado_con(carpeta):
            raise HTTPException(409, "El libro se está procesando. Pausalo para cambiarlo.")

    @app.get("/api/libros")
    def libros():
        rutas = sorted(cfg.raiz_libros.glob("podcast_*/estado.json"))
        return [{"id": r.parent.name, "titulo": proyecto.leer(r.parent)["titulo"]} for r in rutas]

    @app.post("/api/libros", status_code=201)
    def subir(archivo: UploadFile):
        nombre = Path(archivo.filename or "libro").name
        # ebooklib puede dejar tomado un EPUB roto; en Windows eso no debe tapar el error real.
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporal:
            ruta = Path(temporal) / nombre
            with ruta.open("wb") as salida:
                shutil.copyfileobj(archivo.file, salida)
            try:
                titulo, autor, capitulos = importar.extraer(ruta)
            except importar.ErrorImportacion as error:
                raise HTTPException(400, str(error)) from None
        return ver(proyecto.crear(cfg.raiz_libros, titulo, autor, capitulos))

    @app.get("/api/libros/{libro}")
    def libro_(libro: str):
        return ver(carpeta_de(libro))

    @app.patch("/api/libros/{libro}")
    def cambiar(libro: str, cambios: Cambios):
        carpeta = carpeta_de(libro)
        libre(carpeta)
        estado = proyecto.leer(carpeta)
        if cambios.titulo is not None:
            if not cambios.titulo.strip():
                raise HTTPException(422, "El título no puede quedar vacío.")
            estado["titulo"] = " ".join(cambios.titulo.split())
        if cambios.voces is not None:
            if set(cambios.voces) != {"LOCUTOR_1", "LOCUTOR_2"} or not set(
                    cambios.voces.values()) <= set(audio.VOCES):
                raise HTTPException(422, "Voces no válidas.")
            estado["voces"] = cambios.voces
        if cambios.al_agotar is not None:
            estado["al_agotar"] = cambios.al_agotar
        if cambios.seleccion is not None:
            for capitulo in estado["capitulos"]:
                capitulo["seleccionado"] = capitulo["numero"] in cambios.seleccion
        proyecto.guardar(carpeta, estado)
        return ver(carpeta)

    @app.post("/api/libros/{libro}/generar")
    def generar(libro: str):
        try:
            cola.iniciar(carpeta_de(libro))
        except RuntimeError as error:
            raise HTTPException(409, str(error)) from None
        return cola.situacion()

    @app.post("/api/pausar")
    def pausar():
        cola.pausar()
        return cola.situacion()

    @app.get("/api/situacion")
    def situacion():
        return cola.situacion()

    @app.get("/api/voces")
    def voces():
        return audio.VOCES

    @app.get("/api/libros/{libro}/guiones/{episodio}")
    def guion(libro: str, episodio: str):
        return FileResponse(archivo_de(libro, episodio, "guiones", "txt"),
                            media_type="text/plain; charset=utf-8")

    @app.get("/api/libros/{libro}/audio/{episodio}")
    def escuchar(libro: str, episodio: str):
        return FileResponse(archivo_de(libro, episodio, "audio", "mp3"), media_type="audio/mpeg")

    @app.post("/api/libros/{libro}/audio/{episodio}")
    def regenerar(libro: str, episodio: str):
        archivo_de(libro, episodio, "guiones", "txt")
        carpeta = carpeta_de(libro)
        libre(carpeta)
        try:
            cola.regenerar_audio(carpeta, episodio)
        except ErrorGuion as error:
            raise HTTPException(422, str(error)) from None
        except Exception as error:
            raise HTTPException(500, f"No se pudo generar el audio: {error}") from None
        return {"ok": True}

    @app.post("/api/libros/{libro}/abrir")
    def abrir(libro: str):
        os.startfile(carpeta_de(libro))
        return {"ok": True}

    app.mount("/", StaticFiles(directory=RAIZ / "web", html=True))
    return app


def app_local() -> FastAPI:
    cfg = config.cargar(RAIZ)
    return crear_app(cfg, Cola(cfg, Gemini(cfg), Ollama(cfg)))
