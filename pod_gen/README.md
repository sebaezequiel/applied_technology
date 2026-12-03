# pod_gen

Convierte un PDF o EPUB en un podcast en español, un MP3 por capítulo, con dos locutores.

## Puesta en marcha

1. Crear `.env` (no se versiona) con `EXPERIENTIAL_API_KEY=tu_clave` y `GEMINI_API_KEY=tu_clave`.
   No actives la facturación en ninguno de los dos para quedarte en la capa gratuita.
2. Instalar [Ollama](https://ollama.com) y ejecutar `ollama pull qwen2.5:7b` (el último respaldo).
3. Doble clic en `iniciar.bat` y abrir <http://127.0.0.1:8010>.

Opcionales en `.env`: `DEEPSEEK_MODEL`, `GPT_MODEL`, `GEMINI_MODEL`, `OLLAMA_MODEL`, `OLLAMA_URL`,
`OLLAMA_NUM_CTX`.

## Orden de los modelos

Cada capítulo usa el primero que tenga cupo:

1. DeepSeek (`deepseek-v4.1-flash:free`, vía Experiential)
2. GPT Luna (`gpt-6-luna:free`, vía Experiential)
3. Gemini (`GEMINI_MODEL`)
4. Ollama, en la PC

Si el límite es por minuto o el servicio tropieza, espera unos segundos y sigue con el mismo; si se
agotó el cupo, pasa al siguiente. El capítulo siguiente vuelve a empezar por DeepSeek. Una clave mala o
un modelo mal escrito detienen el libro con un aviso. Junto a cada capítulo se ve qué modelo lo terminó.

Según la documentación de Experiential, DeepSeek y GPT Luna comparten un cupo diario gratuito (se
renueva a las 00:00 UTC), y el texto que se envía puede quedar registrado en su plataforma.

Voces predeterminadas (edge-tts, gratis, necesitan internet y envían el guion a Microsoft):
Andrew como locutor 1 y Brian como locutor 2, voces multilingües que pronuncian en inglés los términos
y títulos. Tomás (Argentina) y Jorge (México) se pueden elegir en la pantalla; los libros ya cargados
conservan sus voces hasta que se cambien allí.
Como alternativa local hay voces de Piper, que se descargan en `voces/` la primera vez que se usan.
Las dos voces de un libro tienen que ser del mismo motor.

Los datos no se guardan junto al código sino en `C:\pod_gen-data` (como `C:\audix-data` en Audix):
libros, voces de Piper, clave (`_seguridad/`) y registro (`_registro/`). Para usar otra carpeta, poné
`POD_GEN_DATA_DIR=...` en el `.env`. Al arrancar, la app mueve ahí lo que haya quedado en la carpeta
del código, sin pisar nada que ya exista en destino.

Cada libro queda en `podcast_<nombre>/` con `capitulos/`, `guiones/`, `audio/`, la portada,
`ficha.md` y `estado.json`. La portada es la del EPUB o, en un PDF, la primera página.

Para corregir un guion, editá el `.txt` y pulsá "Regenerar audio". La app nunca sobrescribe un guion:
para que lo escriba de nuevo, borralo.

## Reproductor

- Los subtítulos avanzan con la voz; tocá una frase para saltar a ella.
- "Aa" cambia tamaño, interlineado, fuente, grosor y alineación. En Android, Verdana se ve como la
  fuente del sistema.
- Velocidad de 0,8× a 2×.
- Los colores siguen al sistema: blanco sobre negro o negro sobre blanco.
- Cada dispositivo recuerda sus ajustes, la velocidad y por dónde iba cada episodio.

Los tiempos de los subtítulos se guardan al generar el audio (`audio/<episodio>.subtitulos.json`).
Si un audio no los tiene, volvé a generarlo.

## Desde el celular

Desde el celular se puede hacer todo (importar, generar, escuchar) menos "Abrir carpeta". Los datos
quedan en la PC, que tiene que estar encendida y con pod_gen abierta (`iniciar.bat` o el arranque
automático).

Para que arranque sola, sin ventana, al iniciar sesión en Windows:

```powershell
powershell -ExecutionPolicy Bypass -File .\deploy\windows\3-arrancar-con-windows.ps1
```

Con eso ya no hace falta `iniciar.bat`. Después de actualizar el código, ejecutá el mismo comando para
reiniciarla. Con `-Quitar` al final se deshace. Los mensajes quedan en `C:\pod_gen-data\_registro\pod_gen.log`.

Con [Tailscale](https://tailscale.com) instalado y HTTPS activado (los pasos están en
[la guía de Audix](../audix/deploy/windows/despliegue.md)), una sola vez:

```powershell
powershell -ExecutionPolicy Bypass -File .\deploy\windows\1-crear-clave.ps1
```

```powershell
powershell -ExecutionPolicy Bypass -File .\deploy\windows\2-publicar-celular.ps1
```

El segundo muestra la dirección (`https://tu-pc.xxxxx.ts.net:8443`). Abrila en Chrome en el celular,
ingresá la clave y elegí "Agregar a pantalla principal".

Quién puede entrar: solo dispositivos de tu cuenta de Tailscale que además sepan la clave. En la PC
no se pide clave. No actives Tailscale Funnel, que publicaría la app en internet.

## Pruebas

```powershell
.venv\Scripts\python -m pytest -q
```

```powershell
.venv\Scripts\python -m scripts.probar_gemini
```

## Primera prueba (2026-11-30)

*A Philosophy of Software Design*, introducción (1.624 palabras), en un i7-8665U sin GPU. Tiempos del guion, sin audio.
Audio con edge-tts del guion de Gemini: unos 5,6 min de audio generados en 64 s.

| Modelo | Tiempo | Palabras | Citas verificadas |
|---|---|---|---|
| gemini-3.5-flash-lite | 8 s | 938 | 3 |
| qwen2.5:7b (Ollama) | 673 s | 1.000 | 0 |

```powershell
.venv\Scripts\python -m scripts.primera_prueba "libro.epub" --capitulo 5
```

## Guion por segmentos (2026-11-30)

Cada capítulo usa unos 6 pedidos al modelo (notas, esquema y un pedido por segmento).
Misma introducción con `gemini-3.5-flash-lite`: guion en 21 s, 1.338 palabras y 2 citas verificadas;
unos 8 min de audio. Con Ollama no se midió; es de esperar que tarde bastante más que antes.

Tras ajustar el estilo, la misma introducción dio 1.333 palabras y unos 8 min de audio. La app quita las
muletillas de asentimiento al empezar una intervención y vuelve a pedir el segmento si aparece una anécdota
personal. También vuelve a pedir el segmento si hay frases en inglés; los términos sueltos se dejan.
