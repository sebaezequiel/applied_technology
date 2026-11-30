# Reproductor con subtítulos y celular: plan de implementación

> Ejecución en la misma sesión (superpowers:executing-plans), con TDD en el código Python.

**Goal:** reproductor tipo Spotify con subtítulos sincronizados, usable desde el celular.

**Architecture:** el audio genera además un JSON de frases con tiempos; FastAPI sirve portada, subtítulos y
sesión; la web es HTML, CSS y JS sin dependencias; Tailscale publica el puerto local.

**Tech Stack:** Python 3.12, FastAPI, edge-tts ≥ 7.2, Piper, PyMuPDF, ebooklib, pytest.

**Spec:** `../specs/2026-11-30-pod-gen-reproductor-design.md`

## Global Constraints

- El servidor escucha solo en `127.0.0.1:8010`; fuera de la PC se entra por Tailscale en `:8443`.
- Sin colores elegibles: `#000`/`#fff` según `prefers-color-scheme`.
- Velocidades: 0.8, 1, 1.25, 1.5, 2. Frases de hasta 140 caracteres. edge-tts: duración = bytes / 6000.
- Sin dependencias nuevas ni recursos externos en la web.
- Commits: solo cuando la persona los pida.

## Review Focus

1. Marca de palabra que no aparece en el texto (número leído distinto): la frase igual recibe un tiempo
   creciente.
2. Pedido por el proxy con `Host: localhost`: no cuenta como pedido de la PC.
3. Libro viejo sin portada o episodio sin subtítulos: se ve y se escucha.
4. Portada rota o PDF que no se puede dibujar: el libro se importa igual.
5. Regenerar audio: los subtítulos quedan los del audio nuevo; si falla, se conservan ambos anteriores.

## Tareas

### 1. Frases y tiempos

**Files:** crear `podgen/subtitulos.py`, `tests/test_subtitulos.py`; modificar `podgen/audio.py`,
`tests/test_audio.py`, `requirements.txt`.

**Produces:**
- `partir(texto: str, maximo: int | None = 140) -> list[tuple[int, str]]` (posición, frase).
- `alinear(texto: str, palabras: list[tuple[float, str]], inicio: float, duracion: float) -> list[dict]`
  (`{"inicio","fin","texto"}`, tiempos absolutos).
- `ruta(mp3: Path) -> Path` → `<episodio>.subtitulos.json`.
- `audio.pedir_a_edge(texto, voz, tono) -> tuple[bytes, list[tuple[float, str]]]`.

- [ ] Tests: partir por oración y por comas; alinear con marcas completas, con una palabra ausente y sin
  marcas; edge y Piper escriben el JSON con tiempos acumulados; si falla, se conservan MP3 y JSON.
- [ ] Verlos fallar, implementar, `pytest -q` en verde.

### 2. Portadas

**Files:** modificar `podgen/capitulos/importar.py`, `podgen/proyecto.py`, `podgen/api.py`,
`tests/test_importar.py`, `tests/test_api.py`.

**Produces:** `importar.portada(ruta) -> tuple[str, bytes] | None` (extensión, contenido);
`proyecto.guardar_portada(carpeta, portada)`; `GET /api/libros/{libro}/portada`;
`GET /api/libros` → `{id,titulo,autor,portada,episodios}`; `GET /api/libros/{libro}` agrega `audios`;
`GET /api/libros/{libro}/subtitulos/{episodio}`.

- [ ] Tests: portada EPUB, primera página de PDF, EPUB sin portada, fallo que no impide importar; rutas nuevas.
- [ ] Verlos fallar, implementar, verde.

### 3. Acceso desde el celular

**Files:** crear `podgen/seguridad.py`, `tests/test_acceso.py`; modificar `podgen/api.py`, `.gitignore`.

**Produces:** `GET/POST/DELETE /api/sesion`; `GET /api/sesion` → `{local, configurada, activa}`;
`python -m podgen.seguridad`.

- [ ] Tests: PC sin clave; remoto 401, 503 sin clave, entrar, cookie, salir; proxy con Host local; freno;
  otro origen 403; cuerpo grande 413; "abrir" 403 remoto; estáticos públicos.
- [ ] Verlos fallar, implementar (copiando `audix/backend/seguridad.py`), verde.

### 4. Interfaz

**Files:** `web/index.html`, `web/styles.css`, `web/app.js` (biblioteca y libro), `web/reproductor.js`
(audio, subtítulos, ajustes), `web/sesion.js`, `web/manifest.webmanifest`, `web/sw.js`, `web/icons/`.

- [ ] Biblioteca, libro (todo lo que hoy hace la pantalla), reproductor, mini reproductor, panel "Aa",
  acceso con clave, app instalable.
- [ ] Verificar en el navegador con un libro de ejemplo: claro, oscuro y ancho de celular.

### 5. Celular y documentación

**Files:** crear `deploy/windows/1-crear-clave.ps1`, `deploy/windows/2-publicar-celular.ps1`; modificar
`README.md`, `../audix/deploy/windows/2-instalar-tailscale.ps1`.

- [ ] Quitar `serve reset` del script de Audix; `serve --bg --https=8443` para pod_gen.
- [ ] Comprobar la sintaxis de los scripts. No ejecutarlos: cambian la configuración de la PC.
