// Service worker: deja la app instalable. "Red primero": con conexión se sirve siempre la versión
// nueva; la copia solo se usa si la PC no responde. La API (libros y audio) nunca se guarda.

const CACHE = "podgen-v2";
const ESTATICOS = [
  "./", "index.html", "styles.css", "comun.js", "sesion.js", "reproductor.js", "app.js",
  "manifest.webmanifest", "icons/icon-192.png", "icons/icon-512.png",
];
const RUTAS = new Set(ESTATICOS.map((ruta) => new URL(ruta, self.location).pathname));

self.addEventListener("install", (evento) => {
  evento.waitUntil(
    caches.open(CACHE).then((cache) => cache.addAll(ESTATICOS)).then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (evento) => {
  evento.waitUntil(
    caches.keys()
      .then((claves) => Promise.all(claves.filter((c) => c !== CACHE).map((c) => caches.delete(c))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (evento) => {
  const url = new URL(evento.request.url);
  if (evento.request.method !== "GET" || url.origin !== self.location.origin) return;
  if (!RUTAS.has(url.pathname)) return;
  evento.respondWith(
    fetch(evento.request)
      .then((respuesta) => {
        if (respuesta.ok) {
          const copia = respuesta.clone();
          caches.open(CACHE).then((cache) => cache.put(evento.request, copia));
        }
        return respuesta;
      })
      .catch(() => caches.match(evento.request, { ignoreSearch: true })),
  );
});
