# pod_gen: reproductor con subtítulos y uso desde el celular

Fecha: 2026-11-30. Aprobado en conversación.

## Intención

Escuchar los podcasts con una interfaz tipo Spotify (similar a Audix), leyendo subtítulos sincronizados, y
poder hacer todo desde el celular (cargar libros, generar, escuchar). Los datos se guardan en la PC.

## Objetivos

- Biblioteca con portadas, vista de libro y reproductor, con mini reproductor.
- Subtítulos en lista que avanza sola, resaltando la frase actual; tocar una frase salta a ella.
  Sin etiquetas de locutor.
- Ajustes de subtítulos por dispositivo: tamaño, fuente, grosor, interlineado y alineación.
- Colores según el sistema: negro con texto blanco o blanco con texto negro. El color no se elige.
- Velocidad 0,8× · 1× · 1,25× · 1,5× · 2×.
- Portada pequeña en el reproductor.
- Desde el celular (Tailscale, con clave): todo lo que se hace en la PC salvo "Abrir carpeta".
- El script de Tailscale de Audix deja de vaciar las otras publicaciones.

## Fuera de alcance

Escuchar sin conexión con la PC, resaltar palabra por palabra, elegir colores, cambiar la portada a mano,
correr pod_gen como servicio de Windows.

## Enfoques

| Celular | Compensación | |
|---|---|---|
| A. Solo escuchar desde el celular | Menos pantallas y menos exposición | descartado |
| **B. Todo desde el celular** | Cumple "como Audix"; desde fuera se puede subir archivos y gastar cupo | **elegido** |
| C. Publicar episodios en Audix | El reproductor viviría en Audix y las apps quedarían atadas | descartado |

Sincronización: los tiempos se guardan al generar el audio. Transcribir después (lento sin GPU) y estimar por
largo de texto (se desfasa) se descartaron.

## Cómo

**Subtítulos** (`podgen/subtitulos.py`). El texto de cada intervención se parte en frases: por oración y, si
supera 140 caracteres, por comas, punto y coma o dos puntos. Se guarda `audio/<episodio>.subtitulos.json`:
`[{"inicio": s, "fin": s, "texto": "..."}]`.

- edge-tts: se piden marcas por palabra (comprobado con voces multilingües y regionales). Cada frase empieza
  en su primera palabra. El MP3 es de 48 kbps constantes, así que la duración de cada intervención es
  `bytes / 6000`.
- Piper: se sintetiza oración por oración y se cuentan muestras.
- Un audio sin ese archivo se reproduce y avisa que hay que regenerarlo.

**Portada.** Al importar: la del EPUB; en PDF, la primera página. `portada.jpg|png|webp` en la carpeta del
libro. Si falta, se muestra la inicial del título. Un fallo al extraerla no impide importar.

**Acceso.** `tailscale serve` publica `http://127.0.0.1:8010` en el puerto 8443. El servidor sigue escuchando
solo en `127.0.0.1`.

- Un pedido es "de la PC" solo si el Host es `127.0.0.1`/`localhost` **y** no trae cabeceras de proxy. Se
  usa como antes, sin clave.
- Cualquier otro exige sesión: clave con scrypt, cookie `podgen_sesion` HttpOnly, SameSite=Strict, Secure
  por HTTPS, y freno a intentos (mismo esquema que Audix, copiado: las apps no se acoplan).
- Sin clave creada, desde fuera no se entra.
- Hosts admitidos: `127.0.0.1`, `localhost`, `*.ts.net`. Se rechazan cambios pedidos desde otro sitio,
  y cuerpos de más de 60 MB. Cabeceras de seguridad como en Audix.
- La clave vive en `_seguridad/` (no se versiona) y la crea la persona con un script.

**Interfaz** (`web/`, sin dependencias). Vistas por `#hash` para que funcione "atrás" en Android. App
instalable (manifest, iconos, service worker que no cachea la API). Controles en la pantalla de bloqueo
(Media Session). Si el usuario desplaza los subtítulos, se deja de seguir unos segundos.

## Decisiones de quien construye

- Se recuerda en cada dispositivo la posición de cada episodio y la velocidad.
- Fuentes: solo las del dispositivo (no se descargan); en Android, Verdana se ve como la del sistema.
