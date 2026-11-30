# pod_gen: diseño del MVP

Fecha: 2026-11-30. Boceto original: `pod_gen/Architecture.png`.

## Para qué

"Leer" libros técnicos y de negocios escuchándolos como una charla entre dos personas que
destaca lo importante de cada capítulo y cita frases, para vencer la procrastinación (como
`audix` con las novelas). Ejemplos: *Fundamentals of Data Engineering*, *A Philosophy of
Software Design*, *Designing Data-Intensive Applications*.

## Objetivos, no objetivos y anti-objetivos

Objetivos: de un PDF/EPUB a un MP3 por capítulo; podcast siempre en español; costo cero;
pausar y retomar; medir rendimiento y calidad.

No objetivos del MVP: reproductor propio o en el celular (segunda etapa, al estilo `audix`),
acceso remoto, OCR de PDF escaneados, EPUB con DRM, detectar capítulos en libros sin división,
modificar `audix`.

Sería un fracaso: citas inventadas, perder el avance al cortar, recortar texto de un capítulo
sin avisar, o requerir pagos.

## Restricciones

- Windows 11, i7-8665U, 16 GB de RAM, sin GPU dedicada.
- Solo capas gratuitas. Los cupos cambian: la app no fija números, reacciona a los errores del proveedor.
- En la capa gratuita Google puede usar lo enviado para mejorar sus productos (aceptado al elegir el enfoque mixto).
- Ollama, Piper y ffmpeg no estaban instalados.

## Enfoques considerados (generación de guiones)

| Enfoque | A favor | En contra |
|---|---|---|
| A. Solo local (Ollama) | privado, sin cuotas | lento en este equipo, guiones más flojos |
| B. Solo nube gratuita | rápido, mejor guion previsible | cupos; depende de terceros |
| **C. Mixto (elegido)** | calidad cuando hay cupo, sin quedar atado | más código, calidad desigual al alternar |

Elegido C por el usuario, empezando con Gemini y Ollama.

## Flujo

1. **Importar:** subir PDF/EPUB; ver capítulos detectados; marcar cuáles procesar; corregir el título.
2. **Guion,** capítulo a capítulo y en orden: sacar ideas y frases destacables, escribir la charla
   (unos 10 minutos, alrededor de 1.500 palabras; dos partes si el capítulo es muy denso) y
   actualizar la ficha del libro.
3. **Audio:** Piper lee cada intervención con la voz de su locutor; se une en un MP3. Es automático.
   Si se edita un guion, se regenera solo ese MP3.

## Reglas de contenido (acordadas)

- Libro en inglés o español; podcast siempre en español.
- El primer episodio de cada libro abre con `Bienvenidos, hoy hablaremos de "{libro}"`.
  La frase la agrega la app, no el modelo.
- Dos locutores: `LOCUTOR_1` explica; `LOCUTOR_2` pregunta, discute y pone ejemplos. No fingen anécdotas personales.
- Citas: solo frases presentes en el capítulo, verificadas por la app contra el texto original;
  en libros en inglés se traducen después de verificarlas.
- Memoria: `ficha.md` acumula pocas líneas por capítulo (ideas clave, términos, temas pendientes)
  y se pasa al siguiente. No se agrupan capítulos en bloques.

## Archivos por libro

```
podcast_<nombre_del_libro>/
  capitulos/  cap_01.txt
  guiones/    cap_01.txt     líneas "LOCUTOR_1: ..." / "LOCUTOR_2: ..."
  audio/      cap_01.mp3
  ficha.md
  estado.json
```

## Cupos y pausa

- Opción por libro cuando se agota el cupo: **esperar** o **seguir con Ollama**.
- Esperando, reintenta sola mientras la app esté abierta.
- Se guarda cada paso; tras pausar, cerrar o fallar, retoma desde el último paso guardado.

## Pantalla (navegador, solo en la PC)

```
Fundamentals of Data Engineering          [título editable]
Locutor 1: [voz ▾]   Locutor 2: [voz ▾]
Si se agota el cupo: (•) esperar  ( ) usar Ollama

[x] 1. Data Engineering Described     listo       [ver guion] [oír]
[x] 2. The Data Engineering Lifecycle generando…  Gemini
[ ] Index

[Generar]  [Pausar]                  [Abrir carpeta]
```

Cada capítulo muestra qué modelo lo generó y cuánto tardó.

## Decisiones técnicas (propuestas por Claude, aceptadas)

- Python 3.12 y FastAPI, escuchando solo en `127.0.0.1`.
- Copiar y adaptar dentro de `pod_gen` los separadores de capítulos de `audix`
  (`epub_a_capitulos.py`, `pdf_a_capitulos.py`), sin importar ni modificar `audix`.
- PDF: usar primero el índice interno del archivo; si no hay, las reglas actuales.
- La clave va en `pod_gen/.env` como `GEMINI_API_KEY`; nunca en Git. El modelo se configura ahí
  (`GEMINI_MODEL`, `OLLAMA_MODEL`), no en el código.

## Primera prueba

Un capítulo de principio a fin con cada proveedor, para escuchar las voces y comparar calidad y
tiempos antes de procesar un libro entero.

## Queda a criterio de quien construya

Cliente de Gemini (verificar la API vigente), modelos concretos, voces de Piper por defecto
(distinguibles entre sí), biblioteca para MP3, troceado según el contexto de cada modelo
(configurar el de Ollama para que no recorte), formato de `estado.json`, validación y reintento
de guiones mal formados, y tests.

## Decisiones tras la revisión (de Claude, pendientes de tu visto bueno)

1. **Medición:** basta con mostrar modelo y tiempo; la calidad se juzga escuchando y leyendo. Sin puntuaciones.
2. **Primera prueba:** un script puntual, fuera de la pantalla, que genera el mismo capítulo con cada
   proveedor y guarda ambos resultados por separado.
3. **Capítulo muy denso:** dos episodios, `cap_02_parte_1.mp3` y `cap_02_parte_2.mp3`; la app lo decide
   por la extensión del capítulo.
4. **Edición:** el guion se edita con un editor externo; cada capítulo tiene un botón "Regenerar audio".
   La app nunca sobrescribe un guion existente.
5. **Citas:** solo las frases presentadas como cita textual van marcadas y se verifican. Si una no
   coincide, no se presenta como cita (se reintenta o se elimina). Las paráfrasis no se verifican.
   El texto original de cada cita verificada se guarda junto al guion (`cap_01.citas.json`).

## Cambio de voces (decidido por el usuario, 2026-11-30)

El usuario pidió dos voces masculinas, una argentina de tono normal y una mexicana más aguda. Piper no
tiene voz argentina masculina, así que el motor predeterminado pasa a ser `edge-tts`:
`es-AR-TomasNeural` y `es-MX-JorgeNeural` (+15 Hz). Requiere internet y envía el guion a Microsoft.
Piper queda como alternativa local.

## Guion por segmentos (decidido por el usuario, 2026-11-30)

Los guiones de un solo pedido salían cortos y sonaban artificiales. Ahora cada episodio pide primero un
esquema (hasta 5 bloques, 4 pedidos) y después un pedido por bloque, con las últimas líneas anteriores
como enlace y cada cita ofrecida a un solo bloque. Las instrucciones piden intervenciones de largo
variable, desacuerdos y nada de muletillas de asentimiento. El modelo sigue siendo
`gemini-3.5-flash-lite`: un capítulo normal pasa de 2 a 6 pedidos. Los pasos se guardan en `trabajo/`
para no repetirlos si se corta el cupo y se borran al guardar el guion. El contador de uso queda fuera.

Voces predeterminadas desde el 2026-11-30 (elegidas por el usuario tras oír muestras, por la pronunciación
del inglés): `en-US-AndrewMultilingualNeural` y `en-US-BrianMultilingualNeural`.
