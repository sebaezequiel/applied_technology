// Biblioteca, libro y navegación entre pantallas (por #, para que funcione "atrás").

let libro = null; // el de la pantalla de libro
let situacion = { activo: false, mensaje: "" };
let enLaPc = false;
let huella = "";
let navegacion = 0;
let pasos = 0; // pantallas recorridas dentro de la app

const VISTAS = ["biblioteca", "libro", "reproductor"];
let vista = "";

function ver(nombre) {
  vista = nombre;
  for (const v of VISTAS) $(`vista-${v}`).hidden = v !== nombre;
  document.body.classList.toggle("en-reproductor", nombre === "reproductor");
}

function boton(texto, accion, clase = "boton") {
  const b = document.createElement("button");
  b.type = "button";
  b.className = clase;
  b.textContent = texto;
  b.addEventListener("click", () => intentar(accion));
  return b;
}

function elemento(etiqueta, texto, clase = "") {
  const e = document.createElement(etiqueta);
  e.textContent = texto;
  e.className = clase;
  return e;
}

// ---------- Biblioteca ----------

function tarjeta(l) {
  const item = document.createElement("li");
  const enlace = document.createElement("a");
  enlace.href = `#/libro/${l.id}`;
  const cuantos = l.episodios === 1 ? "1 episodio" : `${l.episodios} episodios`;
  enlace.append(
    crearPortada(l.portada, l.titulo, "portada-grande"),
    elemento("strong", l.titulo),
    elemento("small", [l.autor, cuantos].filter(Boolean).join(" · "), "gris"),
  );
  item.append(enlace);
  return item;
}

async function pintarBiblioteca() {
  const libros = await pedir("libros");
  $("vacio").hidden = libros.length > 0;
  $("estanteria").replaceChildren(...libros.map(tarjeta));
}

// ---------- Libro ----------

function duracion(segundos) {
  return segundos == null ? "" : `${Math.floor(segundos / 60)} min ${segundos % 60} s`;
}

function filaEpisodio(e, ocupado) {
  const fila = document.createElement("div");
  fila.className = "episodio";
  const parte = e.match(/_parte_(\d)/);
  const conAudio = libro.audios.includes(e);
  const escuchar = boton("", () => {
    Reproductor.abrir(libro, e, true);
    location.hash = `#/oir/${libro.id}/${e}`;
  }, "oir");
  escuchar.disabled = !conAudio;
  escuchar.setAttribute("aria-label", `Escuchar ${parte ? `parte ${parte[1]}` : "episodio"}`);
  escuchar.innerHTML = '<svg><use href="#i-play"/></svg>';
  escuchar.append(parte ? `Parte ${parte[1]}` : "Escuchar");
  const guion = boton("Guion", async () => {
    const respuesta = await Sesion.pedir(`libros/${libro.id}/guiones/${e}`);
    if (!respuesta.ok) throw new Error("El guion todavía no existe.");
    $("guion").textContent = await respuesta.text();
    $("dialogo-guion").showModal();
  }, "boton-texto");
  const regenerar = boton("Regenerar audio", async () => {
    const id = libro.id;
    regenerar.disabled = true;
    avisar("Generando audio…", true);
    try {
      await pedir(`libros/${id}/audio/${e}`, { method: "POST" });
      Reproductor.olvidar(id, e);
      avisar("Audio listo.");
      await refrescarLibro();
    } finally {
      regenerar.disabled = false;
    }
  }, "boton-texto");
  regenerar.disabled = ocupado;
  fila.append(escuchar, guion, regenerar);
  return fila;
}

function pintarLibro() {
  if (!libro) return;
  const ocupado = situacion.activo && situacion.libro === libro.id;
  $("libro-portada").replaceChildren(crearPortada(libro.portada, libro.titulo, "portada-ficha"));
  if (document.activeElement !== $("titulo")) $("titulo").value = libro.titulo;
  $("autor").textContent = libro.autor || "";
  $("voz1").value = libro.voces.LOCUTOR_1;
  $("voz2").value = libro.voces.LOCUTOR_2;
  $("al_agotar").value = libro.al_agotar;
  for (const id of ["titulo", "voz1", "voz2", "al_agotar"]) $(id).disabled = ocupado;
  $("generar").disabled = ocupado;
  $("pausar").disabled = !situacion.activo; // la pausa vale para el libro que esté en proceso
  $("abrir").hidden = !enLaPc;
  $("capitulos").replaceChildren(...libro.capitulos.map((c) => {
    const item = document.createElement("li");
    const etiqueta = document.createElement("label");
    const casilla = document.createElement("input");
    casilla.type = "checkbox";
    casilla.checked = c.seleccionado;
    casilla.disabled = ocupado;
    casilla.dataset.numero = c.numero;
    casilla.addEventListener("change", () => intentar(() => cambiar({
      seleccion: [...document.querySelectorAll("#capitulos input:checked")]
        .map((x) => Number(x.dataset.numero)),
    })));
    const texto = document.createElement("span");
    const detalle = [c.estado === "pendiente" && ocupado && c.seleccionado ? "en cola" : c.estado,
      `${c.palabras} palabras`, c.modelo, duracion(c.segundos), c.error].filter(Boolean).join(" · ");
    texto.append(elemento("span", `${c.numero}. ${c.titulo}`),
      elemento("small", detalle, c.error ? "error" : "gris"));
    etiqueta.append(casilla, texto);
    item.append(etiqueta, ...c.episodios.map((e) => filaEpisodio(e, ocupado)));
    return item;
  }));
}

function pintarEstado() {
  const propio = !situacion.libro || situacion.libro === libro?.id;
  let texto = propio ? situacion.mensaje || "" : "Se está procesando otro libro.";
  if (propio && situacion.reintento_en) {
    texto += ` Próximo intento: ${new Date(situacion.reintento_en * 1000).toLocaleTimeString()}`;
  }
  $("estado").textContent = texto;
}

function recibir(nuevo) {
  libro = nuevo;
  huella = JSON.stringify([libro, situacion.activo]);
  Reproductor.actualizarLibro(libro);
  pintarLibro();
}

async function refrescarLibro() {
  const id = libro.id;
  const nuevo = await pedir(`libros/${id}`);
  // Solo se repinta si cambió algo, para no interrumpir lo que se está tocando.
  if (libro?.id === id && JSON.stringify([nuevo, situacion.activo]) !== huella) recibir(nuevo);
}

async function cambiar(cambios) {
  try {
    recibir(await pedir(`libros/${libro.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(cambios),
    }));
  } catch (e) {
    pintarLibro(); // deja la pantalla como está guardado
    throw e;
  }
}

// ---------- Navegación ----------

async function navegar() {
  const turno = ++navegacion;
  const [, pantalla, id, episodio] = location.hash.split("/");
  if (pantalla === "oir" && id && episodio) {
    if (!Reproductor.es(id, episodio)) {
      const datos = await pedir(`libros/${id}`);
      if (turno !== navegacion) return;
      if (!datos.audios.includes(episodio)) {
        location.replace(`#/libro/${id}`);
        return;
      }
      Reproductor.abrir(datos, episodio, false);
    }
    ver("reproductor");
    Reproductor.alMostrar();
  } else if (pantalla === "libro" && id) {
    if (libro?.id !== id) {
      libro = null;
      ver("");
    }
    const [datos, ahora] = await Promise.all([pedir(`libros/${id}`), pedir("situacion")]);
    if (turno !== navegacion) return;
    situacion = ahora;
    recibir(datos);
    pintarEstado();
    ver("libro");
  } else {
    ver("biblioteca");
    await pintarBiblioteca();
  }
}

async function irAPantalla() {
  try {
    await navegar();
  } catch (e) {
    // No dejar la pantalla en blanco: se vuelve a la biblioteca.
    if (location.hash && location.hash !== "#/") location.replace("#/");
    throw e;
  }
}

async function actualizar() {
  if (document.hidden || vista !== "libro" || !libro || !$("acceso").hidden) return;
  situacion = await pedir("situacion");
  await refrescarLibro();
  pintarEstado();
}

window.addEventListener("hashchange", () => {
  pasos += 1;
  window.scrollTo(0, 0);
  intentar(irAPantalla);
});

Reproductor.alCambiarEpisodio((l, e) => {
  // Si se pasa de episodio con el reproductor abierto, la dirección lo acompaña.
  if (vista === "reproductor") history.replaceState(null, "", `#/oir/${l.id}/${e}`);
});

$("cerrar-reproductor").addEventListener("click", () => {
  if (pasos > 0) history.back();
  else location.hash = `#/libro/${Reproductor.actual().libro}`;
});
$("mini-abrir").addEventListener("click", () => {
  const { libro: id, episodio } = Reproductor.actual();
  location.hash = `#/oir/${id}/${episodio}`;
});

$("archivo").addEventListener("change", () => intentar(async () => {
  if (!$("archivo").files[0]) return;
  const datos = new FormData();
  datos.append("archivo", $("archivo").files[0]);
  $("importar-texto").textContent = "Leyendo el libro…";
  $("archivo").disabled = true;
  try {
    const nuevo = await pedir("libros", { method: "POST", body: datos });
    location.hash = `#/libro/${nuevo.id}`;
  } finally {
    $("importar-texto").textContent = "+ Importar PDF o EPUB";
    $("archivo").disabled = false;
    $("archivo").value = "";
  }
}));
$("titulo").addEventListener("change", () => intentar(() => cambiar({ titulo: $("titulo").value })));
$("titulo").addEventListener("keydown", (e) => {
  if (e.key !== "Enter") return;
  e.preventDefault(); // un título no tiene saltos de línea: Enter lo guarda
  $("titulo").blur();
});
for (const id of ["voz1", "voz2"]) {
  $(id).addEventListener("change", () => intentar(() => cambiar({
    voces: { LOCUTOR_1: $("voz1").value, LOCUTOR_2: $("voz2").value },
  })));
}
$("al_agotar").addEventListener("change",
  () => intentar(() => cambiar({ al_agotar: $("al_agotar").value })));
$("generar").addEventListener("click", () => intentar(async () => {
  situacion = await pedir(`libros/${libro.id}/generar`, { method: "POST" });
  pintarLibro();
  pintarEstado();
}));
$("pausar").addEventListener("click", () => intentar(async () => {
  situacion = await pedir("pausar", { method: "POST" });
  pintarEstado();
}));
$("abrir").addEventListener("click",
  () => intentar(() => pedir(`libros/${libro.id}/abrir`, { method: "POST" })));

async function arrancar() {
  const sesion = await Sesion.comprobar();
  if (!sesion.activa) return;
  enLaPc = sesion.local;
  $("salir").hidden = enLaPc;
  for (const voz of await pedir("voces")) {
    $("voz1").add(new Option(voz));
    $("voz2").add(new Option(voz));
  }
  setInterval(() => intentar(actualizar), 3000);
  await irAPantalla();
}

arrancar().catch(() => {
  avisar("No se pudo conectar con la PC. Revisá que esté encendida y recargá la página.", true);
});

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("sw.js").catch(() => {});
}
