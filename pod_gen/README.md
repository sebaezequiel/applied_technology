# pod_gen

Convierte un PDF o EPUB en un podcast en español, un MP3 por capítulo, con dos locutores.

## Puesta en marcha

1. Crear `.env` con `GEMINI_API_KEY=tu_clave` (no se versiona). No actives la facturación para quedarte en la capa gratuita.
2. Opcional: instalar [Ollama](https://ollama.com) y ejecutar `ollama pull qwen2.5:7b`.
3. Doble clic en `iniciar.bat` y abrir <http://127.0.0.1:8010>.

Opcionales en `.env`: `GEMINI_MODEL`, `OLLAMA_MODEL`, `OLLAMA_URL`, `OLLAMA_NUM_CTX`.

Voces predeterminadas (edge-tts, gratis, necesitan internet y envían el guion a Microsoft):
Tomás (Argentina) como locutor 1 y Jorge (México, tono algo más agudo) como locutor 2.
Como alternativa local hay voces de Piper, que se descargan en `voces/` la primera vez que se usan.
Las dos voces de un libro tienen que ser del mismo motor.

Cada libro queda en
`podcast_<nombre>/` con `capitulos/`, `guiones/`, `audio/`, `ficha.md` y `estado.json`.

Para corregir un guion, editá el `.txt` y pulsá "Regenerar audio". La app nunca sobrescribe un guion:
para que lo escriba de nuevo, borralo.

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
