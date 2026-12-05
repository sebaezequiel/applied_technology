"""API y pantalla. En la PC se usa sin clave; desde fuera (Tailscale) exige iniciar sesión.

El servidor escucha solo en 127.0.0.1: la única entrada desde otro dispositivo es el proxy.
"""

import json
import mimetypes
import os
import re
import shutil
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Query, Request, UploadFile
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from podgen import audio, config, proyecto, seguridad
from podgen.capitulos import importar
from podgen.cola import Cola
from podgen.guion.formato import ErrorGuion
from podgen.proveedores.experiential import Experiential

RAIZ = Path(__file__).resolve().parent.parent
LIBRO = re.compile(r"podcast_[a-z0-9_]+")
EPISODIO = re.compile(r"cap_\d+(_parte_\d)?")
PORTADA = re.compile(r"portada[.](jpg|png|webp)")
TIPOS = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".png": "image/png",
         ".jpg": "image/jpeg", ".webp": "image/webp",
         ".webmanifest": "application/manifest+json"}
HOSTS_DE_LA_PC = {"127.0.0.1", "localhost"}
HOSTS = [*HOSTS_DE_LA_PC, "*.ts.net"]  # ts.net: las direcciones de Tailscale
COOKIE_SESION = "podgen_sesion"  # las cookies no distinguen puertos: otro nombre que la de audix
CUERPO_MAXIMO = 60 * 1024 * 1024
CABECERAS_DE_SEGURIDAD = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; "
        "media-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; "
        "form-action 'self'; frame-ancestors 'none'"),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}

freno = seguridad.Freno()


def es_de_la_pc(pedido: Request) -> bool:
    """Pedido hecho en esta PC: al Host local y sin pasar por un proxy (como el de Tailscale)."""
    anfitrion = pedido.headers.get("host", "").rsplit(":", 1)[0]
    return anfitrion in HOSTS_DE_LA_PC and not any(
        nombre == "forwarded" or nombre.startswith(("x-forwarded-", "tailscale-"))
        for nombre in pedido.headers)


def _es_https(pedido: Request) -> bool:
    return pedido.url.scheme == "https" or pedido.headers.get("x-forwarded-proto") == "https"


def _viene_de_otro_sitio(pedido: Request) -> bool:
    if pedido.headers.get("sec-fetch-site") == "cross-site":
        return True
    origen = pedido.headers.get("origin")
    if origen is None:
        return False  # no es un navegador, o es del mismo sitio sin Origin
    propios = {pedido.headers.get("host"), pedido.headers.get("x-forwarded-host")}
    return urlsplit(origen).netloc not in propios


class Acceso(BaseModel):
    clave: str


class Cambios(BaseModel):
    titulo: str | None = None
    voces: dict[str, str] | None = None
    seleccion: list[int] | None = None


def crear_app(cfg, cola) -> FastAPI:
    app = FastAPI(title="pod_gen", docs_url=None, redoc_url=None)
    # No se confía en el registro de Windows: con nosniff, un tipo mal puesto rompe la pantalla.
    for extension, tipo in TIPOS.items():
        mimetypes.add_type(tipo, extension)
    web = RAIZ / "web"
    # Sin sesión solo se entregan estos archivos (hacen falta para pedir la clave). Se comparan
    # por igualdad exacta: todo lo demás está protegido.
    publicos = {"/"} | {"/" + a.relative_to(web).as_posix() for a in web.rglob("*") if a.is_file()}

    def con_sesion(pedido: Request) -> bool:
        return es_de_la_pc(pedido) or seguridad.sesion_valida(
            cfg.raiz_libros, pedido.cookies.get(COOKIE_SESION))

    def rechazo(pedido: Request):
        if pedido.method not in ("GET", "HEAD"):
            if _viene_de_otro_sitio(pedido):
                return JSONResponse({"detail": "Origen no permitido."}, status_code=403)
            largo = pedido.headers.get("content-length", "")
            if largo.isdigit() and int(largo) > CUERPO_MAXIMO:
                return JSONResponse({"detail": "El archivo es demasiado grande."}, status_code=413)
        ruta = pedido.scope["path"]
        if ruta == "/api/sesion" or (pedido.method in ("GET", "HEAD") and ruta in publicos):
            return None
        if not con_sesion(pedido):
            return JSONResponse({"detail": "Hace falta iniciar sesión."}, status_code=401)
        return None

    @app.middleware("http")
    async def proteger(pedido: Request, seguir):
        respuesta = rechazo(pedido) or await seguir(pedido)
        for nombre, valor in CABECERAS_DE_SEGURIDAD.items():
            respuesta.headers.setdefault(nombre, valor)
        if _es_https(pedido):
            respuesta.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        # La pantalla se revalida siempre; lo de la API, además, nunca en cachés compartidas.
        respuesta.headers.setdefault(
            "Cache-Control", "no-cache" if pedido.scope["path"] in publicos else "private, no-cache")
        return respuesta

    # Se agrega después para que sea lo primero que ve cada pedido.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=HOSTS)

    @app.get("/api/sesion")
    def sesion(pedido: Request):
        return {"local": es_de_la_pc(pedido), "configurada": seguridad.hay_clave(cfg.raiz_libros),
                "activa": con_sesion(pedido)}

    @app.post("/api/sesion", status_code=204)
    def entrar(acceso: Acceso, pedido: Request):
        if not seguridad.hay_clave(cfg.raiz_libros):
            raise HTTPException(503, "Todavía no se creó la clave en la PC.")
        espera = freno.segundos_de_espera()
        if espera:
            raise HTTPException(429, f"Demasiados intentos. Probá de nuevo en {espera} segundos.",
                                headers={"Retry-After": str(espera)})
        if not seguridad.clave_correcta(cfg.raiz_libros, acceso.clave):
            freno.anotar_fallo()
            raise HTTPException(401, "Clave incorrecta.")
        freno.reiniciar()
        respuesta = Response(status_code=204)
        respuesta.set_cookie(
            COOKIE_SESION, seguridad.abrir_sesion(cfg.raiz_libros),
            max_age=seguridad.DURACION_SESION, httponly=True, secure=_es_https(pedido),
            samesite="strict", path="/")
        return respuesta

    @app.delete("/api/sesion", status_code=204)
    def salir(pedido: Request):
        seguridad.cerrar_sesion(cfg.raiz_libros, pedido.cookies.get(COOKIE_SESION))
        respuesta = Response(status_code=204)
        respuesta.delete_cookie(COOKIE_SESION, path="/")
        return respuesta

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

    def url_portada(carpeta: Path, estado: dict) -> str | None:
        return f"/api/libros/{carpeta.name}/portada" if estado.get("portada") else None

    def audios(carpeta: Path, estado: dict) -> list[str]:
        return [e for c in estado["capitulos"] for e in c["episodios"]
                if (carpeta / "audio" / f"{e}.mp3").exists()]

    def duracion(carpeta: Path, episodio: str) -> float | None:
        """Lo que dura un audio: donde termina su última frase."""
        try:
            frases = json.loads((carpeta / "audio" / f"{episodio}.subtitulos.json").read_text("utf-8"))
            return round(frases[-1]["fin"], 1)
        except (OSError, ValueError, LookupError, TypeError):
            return None

    def ver(carpeta: Path) -> dict:
        estado = proyecto.leer(carpeta)
        lista = audios(carpeta, estado)
        return {"id": carpeta.name, **estado, "portada": url_portada(carpeta, estado),
                "audios": lista, "duraciones": {e: duracion(carpeta, e) for e in lista}}

    def libre(carpeta: Path) -> None:
        if cola.ocupado_con(carpeta):
            raise HTTPException(409, "El libro se está procesando. Pausalo para cambiarlo.")

    @app.get("/api/libros")
    def libros():
        lista = []
        for ruta in sorted(cfg.raiz_libros.glob("podcast_*/estado.json")):
            carpeta, estado = ruta.parent, proyecto.leer(ruta.parent)
            lista.append({
                "id": carpeta.name, "titulo": estado["titulo"], "autor": estado.get("autor", ""),
                "portada": url_portada(carpeta, estado),
                "episodios": len(audios(carpeta, estado))})
        return lista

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
            portada = importar.portada(ruta)
        return ver(proyecto.crear(cfg.raiz_libros, titulo, autor, capitulos, portada))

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
        if cambios.seleccion is not None:
            for capitulo in estado["capitulos"]:
                capitulo["seleccionado"] = capitulo["numero"] in cambios.seleccion
        proyecto.guardar(carpeta, estado)
        return ver(carpeta)

    @app.delete("/api/libros/{libro}", status_code=204)
    def eliminar(libro: str):
        carpeta = carpeta_de(libro)
        libre(carpeta)
        # Primero estado.json: si algo queda tomado, la carpeta ya no aparece como libro.
        (carpeta / "estado.json").unlink()
        try:
            shutil.rmtree(carpeta)
        except OSError:
            raise HTTPException(
                500, f"El libro se quitó, pero quedaron archivos en uso en {carpeta}.") from None
        return Response(status_code=204)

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

    @app.get("/api/libros/{libro}/portada")
    def portada(libro: str):
        carpeta = carpeta_de(libro)
        nombre = proyecto.leer(carpeta).get("portada") or ""
        if not PORTADA.fullmatch(nombre) or not (carpeta / nombre).exists():
            raise HTTPException(404, "Este libro no tiene portada.")
        return FileResponse(carpeta / nombre)

    @app.get("/api/libros/{libro}/subtitulos/{episodio}")
    def subtitulos_(libro: str, episodio: str):
        archivo_de(libro, episodio, "audio", "mp3")  # los de un audio borrado ya no valen
        return FileResponse(archivo_de(libro, episodio, "audio", "subtitulos.json"),
                            media_type="application/json")

    @app.get("/api/libros/{libro}/guiones/{episodio}")
    def guion(libro: str, episodio: str):
        return FileResponse(archivo_de(libro, episodio, "guiones", "txt"),
                            media_type="text/plain; charset=utf-8")

    @app.get("/api/libros/{libro}/audio/{episodio}")
    def escuchar(libro: str, episodio: str):
        return FileResponse(archivo_de(libro, episodio, "audio", "mp3"), media_type="audio/mpeg")

    @app.delete("/api/libros/{libro}/capitulos/{numero}")
    def borrar_capitulo(libro: str, numero: int, guion: bool = Query(False)):
        carpeta = carpeta_de(libro)
        libre(carpeta)
        estado = proyecto.leer(carpeta)
        capitulo = next((c for c in estado["capitulos"] if c["numero"] == numero), None)
        if capitulo is None:
            raise HTTPException(404, "Capítulo no encontrado.")
        for episodio in capitulo.get("episodios", []):
            (carpeta / "audio" / f"{episodio}.mp3").unlink(missing_ok=True)
            (carpeta / "audio" / f"{episodio}.subtitulos.json").unlink(missing_ok=True)
            if guion:
                (carpeta / "guiones" / f"{episodio}.txt").unlink(missing_ok=True)
                (carpeta / "guiones" / f"{episodio}.citas.json").unlink(missing_ok=True)
                for paso in (carpeta / "trabajo").glob(f"{episodio}_*.json"):
                    paso.unlink(missing_ok=True)
        if guion:
            base = f"cap_{numero:02d}"
            for notas in (carpeta / "trabajo").glob(f"{base}_t*.json"):
                notas.unlink(missing_ok=True)
            capitulo.update({"estado": "pendiente", "episodios": [], "modelo": None})
        else:
            capitulo["estado"] = "pendiente"
        proyecto.guardar(carpeta, estado)
        return {"ok": True}

    @app.post("/api/libros/{libro}/abrir")
    def abrir(libro: str, pedido: Request):
        if not es_de_la_pc(pedido):
            raise HTTPException(403, "La carpeta solo se puede abrir desde la PC.")
        os.startfile(carpeta_de(libro))
        return {"ok": True}

    app.mount("/", StaticFiles(directory=web, html=True))
    return app


def modelos(cfg) -> list:
    """Un solo modelo: espera hasta que se recupere el cupo."""
    return [Experiential(cfg, cfg.deepseek_model)]


def app_local() -> FastAPI:
    cfg = config.cargar(RAIZ)
    config.migrar(RAIZ, cfg.raiz_libros)  # libros que hayan quedado junto al código
    return crear_app(cfg, Cola(cfg, modelos(cfg)))
