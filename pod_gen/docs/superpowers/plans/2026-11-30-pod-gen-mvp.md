# pod_gen MVP Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** App local que convierte un PDF/EPUB en un MP3 por capítulo, como charla de podcast en español entre dos locutores.

**Architecture:** Paquete Python `podgen`: importadores de capítulos, proveedores de texto (Gemini, Ollama) tras una interfaz común, generador de guiones, audio con Piper y una cola de un solo hilo. Todo el estado vive en archivos por libro; FastAPI sirve una página estática en `127.0.0.1`.

**Tech Stack:** Python 3.12, FastAPI, uvicorn, ebooklib, beautifulsoup4, lxml, pdfplumber, pymupdf, google-genai, httpx, piper-tts, lameenc, python-dotenv, pytest.

**Spec:** `pod_gen/docs/superpowers/specs/2026-11-30-pod-gen-mvp-design.md`

## Global Constraints

- Rutas relativas a `pod_gen/`; comandos ejecutados desde allí con el venv activo (`py -3.12 -m venv .venv`).
- Rama `feat/pod-gen-diseno`. No importar ni modificar `audix`.
- Solo capas gratuitas. No fijar cupos numéricos en el código.
- Servidor solo en `127.0.0.1`, puerto 8010.
- Clave en `.env` como `GEMINI_API_KEY`; nunca en Git, logs ni respuestas HTTP. Modelos en `GEMINI_MODEL` (def. `gemini-3.8-flash`) y `OLLAMA_MODEL` (def. `qwen2.5:7b`).
- Podcast siempre en español. Locutores `LOCUTOR_1` (explica) y `LOCUTOR_2` (pregunta, discute, ejemplifica); sin anécdotas personales.
- Apertura exacta, puesta por la app solo en el primer episodio: `Bienvenidos, hoy hablaremos de "{libro}"`.
- Unas 1.500 palabras por episodio. Capítulo de más de 6.000 palabras: dos partes (`cap_02_parte_1`, `cap_02_parte_2`).
- La app nunca sobrescribe un guion existente.
- Escrituras atómicas (archivo temporal + `os.replace`), UTF-8.
- Tests sin red, sin modelos reales y sin voces reales (usar dobles).

## Review Focus

1. PDF escaneado, EPUB con DRM o archivo corrupto: error claro en español, sin carpeta a medias (Task 2).
2. Reimportar un libro o dos libros con el mismo título: no pisa la carpeta existente (Task 1).
3. App cerrada a mitad de un paso: nada parcial cuenta como hecho (Tasks 1 y 7).
4. Clave inválida o modelo inexistente: se detiene con mensaje, no espera para siempre (Task 3).
5. Guion editado con una línea mal formada: indica el número de línea y conserva el MP3 anterior (Task 6).

## File Structure

| Archivo | Responsabilidad |
|---|---|
| `podgen/config.py` | leer `.env` |
| `podgen/proyecto.py` | carpeta del libro, `estado.json`, ficha |
| `podgen/capitulos/{epub,pdf,importar}.py` | texto por capítulo |
| `podgen/proveedores/{base,gemini,ollama}.py` | llamadas a modelos |
| `podgen/guion/{formato,citas}.py` | validar guiones y citas |
| `podgen/guion/generador.py` | notas, guion, ficha |
| `podgen/audio.py` | Piper y MP3 |
| `podgen/cola.py` | orden, pausa, espera, retomar |
| `podgen/api.py`, `web/` | API y pantalla |
| `scripts/{probar_gemini,primera_prueba}.py` | pruebas reales |

---

### Task 1: Base y proyecto por libro

**Files:** Create `requirements.txt`, `podgen/__init__.py`, `podgen/config.py`, `podgen/proyecto.py`, `tests/conftest.py`, `tests/test_proyecto.py`

**Interfaces (Produces):**
- `config.Config(gemini_api_key: str, gemini_model: str, ollama_model: str, ollama_url: str, ollama_num_ctx: int, raiz_libros: Path, raiz_voces: Path)`; `config.cargar(raiz: Path) -> Config`. Defaults: `http://127.0.0.1:11434`, `8192`, `raiz`, `raiz/"voces"`.
- `proyecto.escribir_atomico(ruta: Path, datos: str | bytes) -> None`
- `proyecto.crear(raiz: Path, titulo: str, autor: str, capitulos: list[tuple[str, str]]) -> Path` (pares título, texto)
- `proyecto.leer(carpeta) -> dict`, `proyecto.guardar(carpeta, estado: dict) -> None`
- `estado.json`: `{"titulo","autor","voces":{"LOCUTOR_1","LOCUTOR_2"},"al_agotar":"esperar"|"ollama","capitulos":[{"numero","titulo","palabras","seleccionado","estado":"pendiente"|"generando"|"listo"|"error","error":null,"modelo":null,"segundos":null,"episodios":[]}]}`. Voces por defecto `es_AR-daniela-high` y `es_MX-ald-medium`.
- `proyecto.actualizar_ficha(carpeta, numero: int, texto: str) -> None`, `proyecto.leer_ficha(carpeta) -> str` (sección `## cap_NN`, reemplazable).

- [ ] **Step 1: `requirements.txt`** con las dependencias del Tech Stack; crear venv; `pip install -r requirements.txt`. Esperado: instala sin errores. Si falla algún wheel en 3.12, detenerse e informar.
- [ ] **Step 2: Tests que fallan**

```python
def test_crear_no_pisa(tmp_path):
    a = proyecto.crear(tmp_path, "Fundamentals of Data Engineering", "", [("Uno", "hola mundo")])
    b = proyecto.crear(tmp_path, "Fundamentals of Data Engineering", "", [("Uno", "otro")])
    assert a.name == "podcast_fundamentals_of_data_engineering"
    assert b.name == a.name + "_2"
    assert (a / "capitulos/cap_01.txt").read_text("utf-8") == "hola mundo"

def test_nombre_peligroso(tmp_path):
    c = proyecto.crear(tmp_path, '..\\..: "x"?', "", [("Uno", "t")])
    assert c.parent == tmp_path

def test_escritura_atomica_falla_sin_dañar(tmp_path, monkeypatch):
    r = tmp_path / "estado.json"; r.write_text("viejo")
    def falla(*a): raise OSError("corte")
    monkeypatch.setattr(os, "replace", falla)
    with pytest.raises(OSError):
        proyecto.escribir_atomico(r, "nuevo")
    assert r.read_text() == "viejo"

def test_ficha_se_reemplaza(tmp_path):
    proyecto.actualizar_ficha(tmp_path, 1, "a"); proyecto.actualizar_ficha(tmp_path, 1, "b")
    f = proyecto.leer_ficha(tmp_path)
    assert f.count("## cap_01") == 1 and "b" in f and "\na" not in f
```

- [ ] **Step 3:** `pytest tests/test_proyecto.py -v` → FAIL (módulo inexistente).
- [ ] **Step 4: Implementar** las firmas de arriba. Nombre: minúsculas, sin acentos, `[^a-z0-9]+`→`_`, máx. 80, vacío→`libro`.
- [ ] **Step 5:** tests → PASS. Commit `feat(pod_gen): proyecto por libro`.

### Task 2: Importar capítulos

**Files:** Create `podgen/capitulos/__init__.py`, `epub.py`, `pdf.py`, `importar.py`, `tests/test_importar.py`

**Interfaces (Produces):** `importar.ErrorImportacion(Exception)`; `importar.extraer(ruta: Path) -> tuple[str, str, list[tuple[str, str]]]` (título, autor, capítulos).

- Copiar de `../audix/backend/pipeline/epub_a_capitulos.py` (`limpiar`, `extraer_capitulo`, `metadato`) y de `pdf_a_capitulos.py` (limpieza y división, tipo `apuntes`; sin OCR ni portadas).
- EPUB: usar el título de la tabla de contenidos cuando exista. Unir al capítulo anterior los documentos del spine que no aparezcan en la tabla.
- PDF: si `pymupdf` `get_toc()` tiene 2 o más entradas de nivel 1, cortar por sus páginas (si el nivel 1 son "Part …", usar nivel 2); las páginas previas a la primera entrada se descartan. Si no, reglas copiadas.

- [ ] **Step 1: Tests que fallan.** Crear los archivos de prueba dentro del test (ebooklib, pymupdf):
  - `test_epub_capitulos`: dos capítulos → dos pares con esos títulos y textos.
  - `test_pdf_usa_indice`: 4 páginas, TOC en páginas 1 y 3 → 2 capítulos; el segundo contiene el texto de las páginas 3 y 4.
  - `test_pdf_sin_texto`: página en blanco → `pytest.raises(ErrorImportacion, match="escaneado")`.
  - `test_epub_drm`: zip con `META-INF/encryption.xml` que cifra un `.xhtml` → `match="DRM"` (fuentes cifradas solas no cuentan).
  - `test_corrupto`: bytes aleatorios `.pdf` y `.epub` → `ErrorImportacion`.
  - `test_extension`: `.docx` → `ErrorImportacion`.
- [ ] **Step 2:** `pytest tests/test_importar.py -v` → FAIL.
- [ ] **Step 3: Implementar** `extraer`; capítulos vacíos se omiten; lista vacía → error.
- [ ] **Step 4:** PASS. Commit `feat(pod_gen): importar capítulos`.

### Task 3: Proveedores de texto

**Files:** Create `podgen/proveedores/__init__.py`, `base.py`, `gemini.py`, `ollama.py`, `scripts/probar_gemini.py`, `tests/test_proveedores.py`

**Interfaces:**
- Consumes: `Config`.
- Produces: `base.Proveedor` (Protocol): `nombre: str`, `max_caracteres: int`, `generar(instrucciones: str, texto: str, esquema: dict | None = None) -> str`. Errores en `base`: `CupoAgotado(Exception)` con `reintentar_en: int` (segundos, def. 900); `ErrorProveedor(Exception)` (fatal); `RespuestaCortada(ErrorProveedor)`.
- `Gemini(cfg, cliente=None)`: `nombre = "gemini:<modelo>"`, `max_caracteres = 100_000`. `Ollama(cfg, http=None)`: `max_caracteres = 12_000`.

Gemini: `client.models.generate_content(model, contents, config)` con `system_instruction`, y `response_mime_type="application/json"` + `response_json_schema` si hay esquema. `errors.APIError`: código 429, 500, 503 → `CupoAgotado` (usar el retraso que sugiera el error si viene); resto → `ErrorProveedor`. Fallo de red → `CupoAgotado(60)`. `finish_reason` MAX_TOKENS → `RespuestaCortada`. Sin clave → `ErrorProveedor`.

Ollama: `POST /api/chat`, `stream: false`, `format` = esquema, `options.num_ctx`, timeout sin límite de lectura. No conecta o 404 de modelo → `ErrorProveedor` indicando `ollama pull <modelo>`. `done_reason == "length"` o `prompt_eval_count >= num_ctx - 16` → `RespuestaCortada`.

- [ ] **Step 1: Tests que fallan** con cliente falso: `test_gemini_429_es_cupo`, `test_gemini_clave_invalida_es_fatal` (400/401/403/404 → `ErrorProveedor`, no `CupoAgotado`), `test_error_no_incluye_clave`, `test_gemini_cortada`, `test_ollama_envia_num_ctx` (payload `["options"]["num_ctx"] == 8192`), `test_ollama_recorte_detectado`, `test_ollama_apagado`.
- [ ] **Step 2:** FAIL. **Step 3: Implementar.** **Step 4:** PASS.
- [ ] **Step 5:** `scripts/probar_gemini.py` pide "Responde solo: hola" y muestra modelo y respuesta. Run: `python -m scripts.probar_gemini`. Esperado: un saludo. Si el modelo no está en el cupo gratuito, informar al usuario y elegir otro `GEMINI_MODEL`; no activar facturación.
- [ ] **Step 6:** Commit `feat(pod_gen): proveedores Gemini y Ollama`.

### Task 4: Formato y citas

**Files:** Create `podgen/guion/__init__.py`, `formato.py`, `citas.py`, `tests/test_formato_citas.py`

**Interfaces (Produces):**
- `formato.ErrorGuion(Exception)` con `linea: int`; `formato.leer(texto: str) -> list[tuple[str, str]]` (locutor, frase).
- `formato.para_voz(frase: str) -> str`: quita marcas `[C1]` y restos de markdown.
- `citas.verificar(candidatas: list[str], original: str) -> list[str]`: las presentes, comparando sin distinguir mayúsculas, espacios, comillas tipográficas ni guiones de corte.
- `citas.depurar(guion: str, verificadas: dict[str, str], idioma: str) -> str`: `verificadas` es `{"C1": original}`.

Regla: una cita textual es `«…»[Cn]`. Todo entrecomillado (`«»`, `“”`, `""`) de 6 o más palabras sin etiqueta válida pierde las comillas (queda como paráfrasis). Etiqueta desconocida: igual y se quita. En `idioma == "es"`, el texto entre comillas debe coincidir además con el original.

- [ ] **Step 1: Tests que fallan:** líneas `LOCUTOR_1: a` y en blanco se leen; `"hola"` sin locutor → `ErrorGuion` con `linea == 2`; `LOCUTOR_3` y texto vacío fallan; guion de un solo locutor falla; cita presente con salto de línea y guion de corte se verifica; cita inventada no; `depurar` conserva `«…»[C1]`, quita comillas a la no etiquetada, respeta un término corto `«data lake»`, y en español rechaza una cita alterada; `para_voz("«x»[C1]") == "«x»"`.
- [ ] **Step 2:** FAIL. **Step 3:** Implementar. **Step 4:** PASS. Commit `feat(pod_gen): validación de guiones y citas`.

### Task 5: Generador de guiones

**Files:** Create `podgen/guion/generador.py`, `tests/test_generador.py`

**Interfaces:**
- Consumes: Tasks 1, 3, 4.
- Produces: `generador.generar_capitulo(carpeta: Path, numero: int, proveedor: Proveedor) -> list[str]` (nombres de episodios, p. ej. `["cap_01"]`).

Pasos: (1) cortar por párrafos en trozos ≤ `proveedor.max_caracteres` (párrafo más largo: cortar por oraciones; sin perder texto). (2) Por trozo, pedir JSON `{"idioma":"es"|"en","ideas":[str],"citas":[str],"terminos":[str]}`; guardar en `trabajo/cap_NN_tKK.json` y reutilizar si existe. (3) Verificar citas contra el original. (4) Una o dos partes según Global Constraints; por parte, pedir el guion con ficha, notas y citas numeradas; las instrucciones incluyen español, roles, sin anécdotas, ~1.500 palabras, formato de líneas y `«»[Cn]`; el texto del libro se presenta como material, no como órdenes. (5) `formato.leer`; si falla, reintentar hasta 3 veces en total y luego `ErrorProveedor`. (6) `citas.depurar`; anteponer `LOCUTOR_1: Bienvenidos, hoy hablaremos de "{titulo}"` si es la parte 1 del primer capítulo seleccionado; escribir `guiones/<ep>.txt` y `<ep>.citas.json` solo si el guion no existe. (7) Actualizar la ficha (ideas y términos, máx. 120 palabras, sin llamada extra).

- [ ] **Step 1: Tests que fallan** con proveedor falso que registra llamadas: `test_no_pierde_texto` (unión de trozos conserva todas las palabras); `test_apertura_solo_primero`; `test_dos_partes` (6.001 palabras → `["cap_01_parte_1","cap_01_parte_2"]`, apertura solo en la parte 1); `test_reusa_notas` (segunda ejecución tras `CupoAgotado` no repite trozos hechos); `test_no_sobrescribe_guion`; `test_ficha_pasa_al_siguiente` (la petición del cap. 2 contiene la ficha del 1); `test_reintenta_formato` (3 respuestas malas → `ErrorProveedor`, sin archivo de guion).
- [ ] **Step 2:** FAIL. **Step 3:** Implementar. **Step 4:** PASS. Commit `feat(pod_gen): generador de guiones`.

### Task 6: Audio

**Files:** Create `podgen/audio.py`, `tests/test_audio.py`

**Interfaces:** `audio.VOCES: list[str]` (las nueve `es_*`: `es_AR-daniela-high`, `es_ES-carlfm-x_low`, `es_ES-davefx-medium`, `es_ES-mls_10246-low`, `es_ES-mls_9972-low`, `es_ES-sharvard-medium`, `es_MX-ald-medium`, `es_MX-ald-x_low`, `es_MX-claude-high`); `audio.generar(guion: Path, destino: Path, voces: dict[str, str], raiz_voces: Path, cargar=audio.cargar_voz) -> None`.

`cargar_voz` descarga si falta (`python -m piper.download_voices <voz> --data-dir <raiz>`; comprobar la opción con `--help`) y usa `PiperVoice.load`. Sintetizar con `voice.synthesize(frase)` (`chunk.audio_int16_bytes`, `chunk.sample_rate`). Las voces tienen frecuencias distintas: remuestrear todo a 22050 Hz mono (interpolación con numpy). 0,35 s de silencio entre intervenciones. MP3 con `lameenc`, 96 kbps, escritura atómica. Añadir `voces/` a `.gitignore`.

- [ ] **Step 1: Tests que fallan** con voz falsa: `test_genera_mp3` (llama a cada voz con su locutor, sin `[C1]`; el archivo existe y no está vacío); `test_remuestrea` (voz a 16000 Hz produce la misma duración en muestras a 22050, ±1%); `test_linea_mala_conserva_mp3` (`ErrorGuion` con número de línea; el MP3 previo queda intacto).
- [ ] **Step 2:** FAIL. **Step 3:** Implementar. **Step 4:** PASS. Commit `feat(pod_gen): audio con Piper`.

### Task 7: Cola

**Files:** Create `podgen/cola.py`, `tests/test_cola.py`

**Interfaces:**
- Consumes: `generar_capitulo`, `audio.generar`, proveedores.
- Produces: `cola.Cola(cfg, gemini, ollama, generar=..., sonar=..., dormir=...)`; `iniciar(carpeta) -> None` (hilo único; si ya hay otro libro, `RuntimeError`), `pausar() -> None`, `regenerar_audio(carpeta, episodio) -> None`, `situacion() -> dict` (`{"libro","capitulo","mensaje","reintento_en"}`), `ejecutar(carpeta) -> None` (síncrono, para tests).

Capítulos seleccionados en orden. `CupoAgotado`: con `ollama`, ese capítulo se hace con Ollama y el siguiente vuelve a intentar Gemini; con `esperar`, dormir `reintentar_en` (interrumpible por pausa) y repetir. Otro error: capítulo en `error` y se detiene (no saltar: la ficha va en orden). Un capítulo es `listo` solo si todos sus guiones y MP3 existen; al arrancar, los `generando` vuelven a `pendiente`. Pausa: se aplica entre llamadas. Guardar `modelo` y `segundos` (acumulados, sin contar esperas).

- [ ] **Step 1: Tests que fallan:** `test_orden`, `test_cupo_ollama`, `test_cupo_espera_y_reintenta`, `test_error_detiene`, `test_retoma_generando`, `test_listo_sin_mp3_se_rehace_solo_audio`, `test_pausa_interrumpe_espera`.
- [ ] **Step 2:** FAIL. **Step 3:** Implementar. **Step 4:** PASS. Commit `feat(pod_gen): cola con pausa y cupos`.

### Task 8: API y pantalla

**Files:** Create `podgen/api.py`, `web/index.html`, `web/app.js`, `web/styles.css`, `iniciar.bat`, `README.md`, `tests/test_api.py`

**Interfaces:** `api.crear_app(cfg, cola) -> FastAPI`. Rutas bajo `/api`: `GET libros`, `POST libros` (multipart), `GET libros/{id}`, `PATCH libros/{id}` (título, voces, `al_agotar`, selección), `POST libros/{id}/generar`, `POST pausar`, `GET situacion`, `GET libros/{id}/guiones/{ep}`, `GET libros/{id}/audio/{ep}`, `POST libros/{id}/audio/{ep}` (regenerar), `POST libros/{id}/abrir` (`os.startfile`), `GET voces`.

Pantalla como el boceto del spec; consulta `situacion` cada 3 s; texto del libro insertado con `textContent`. `iniciar.bat` crea el venv si falta, arranca uvicorn en `127.0.0.1:8010` y abre el navegador.

- [ ] **Step 1: Tests que fallan:** subir EPUB crea libro; archivo inválido → 400 con mensaje; `PATCH` con voz desconocida → 422; `{id}` o `{ep}` con `..` → 404; `Host` ajeno → 400; `POST` con `Origin` ajeno → 403; ninguna respuesta contiene la clave.
- [ ] **Step 2:** FAIL. **Step 3:** Implementar. **Step 4:** `pytest -q` → PASS.
- [ ] **Step 5:** Arrancar, importar un EPUB de prueba en el navegador y recorrer la pantalla. Commit `feat(pod_gen): API y pantalla`.

### Task 9: Primera prueba real

**Files:** Create `scripts/primera_prueba.py`; Modify `README.md`

Run: `python -m scripts.primera_prueba "<libro>" --capitulo 1`. Genera en `podcast_prueba_gemini_*` y `podcast_prueba_ollama_*` (ya ignorados por Git) y muestra tiempo, palabras y citas verificadas por proveedor; si uno falla, informa y sigue con el otro.

- [ ] **Step 1:** Escribir el script y documentar instalar Ollama (lo instala el usuario desde ollama.com) y `ollama pull qwen2.5:7b`.
- [ ] **Step 2:** Pedir al usuario el libro y ejecutar. Esperado: dos MP3 y la tabla.
- [ ] **Step 3:** El usuario escucha y elige modelo y voces. Registrar tiempos reales en `README.md`. Commit `feat(pod_gen): primera prueba`.
