const $ = (id) => document.getElementById(id);
let libro = null;
let situacion = { activo: false, mensaje: "" };
let error = "";

async function pedir(ruta, opciones) {
  const respuesta = await fetch("/api/" + ruta, opciones);
  const datos = await respuesta.json().catch(() => ({}));
  if (!respuesta.ok) {
    throw new Error(typeof datos.detail === "string" ? datos.detail : "Algo falló.");
  }
  return datos;
}

// Ejecuta una acción y muestra su error si falla.
async function intentar(accion) {
  error = "";
  try {
    await accion();
  } catch (e) {
    error = e.message;
  }
  avisar();
}

function avisar() {
  let texto = error || situacion.mensaje || "";
  if (!error && situacion.reintento_en) {
    texto += " Próximo intento: " + new Date(situacion.reintento_en * 1000).toLocaleTimeString();
  }
  $("aviso").textContent = texto;
}

function boton(texto, accion) {
  const b = document.createElement("button");
  b.textContent = texto;
  b.addEventListener("click", () => intentar(accion));
  return b;
}

function duracion(segundos) {
  return segundos == null ? "" : `${Math.floor(segundos / 60)} min ${segundos % 60} s`;
}

function pintar() {
  $("libro").hidden = !libro;
  if (!libro) return;
  const ocupado = situacion.activo && situacion.libro === libro.id;
  if (document.activeElement !== $("titulo")) $("titulo").value = libro.titulo;
  $("voz1").value = libro.voces.LOCUTOR_1;
  $("voz2").value = libro.voces.LOCUTOR_2;
  $("al_agotar").value = libro.al_agotar;
  for (const id of ["titulo", "voz1", "voz2", "al_agotar"]) $(id).disabled = ocupado;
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
    etiqueta.append(casilla, ` ${c.numero}. ${c.titulo} (${c.palabras} palabras)`);
    const detalle = document.createElement("small");
    detalle.textContent = [c.estado === "pendiente" && ocupado && c.seleccionado ? "en cola" : c.estado,
      c.modelo, duracion(c.segundos), c.error].filter(Boolean).join(" · ");
    item.append(etiqueta, detalle);
    for (const e of c.episodios) {
      const fila = document.createElement("div");
      fila.className = "fila";
      const base = `libros/${libro.id}`;
      fila.append(e, boton("ver guion", async () => {
        const r = await fetch(`/api/${base}/guiones/${e}`);
        if (!r.ok) throw new Error("El guion todavía no existe.");
        $("guion").textContent = await r.text();
        $("guion").hidden = false;
      }), boton("oír", async () => {
        const audio = $("reproductor");
        audio.src = `/api/${base}/audio/${e}?v=${Date.now()}`;
        audio.hidden = false;
        await audio.play();
      }), boton("Regenerar audio", async () => {
        $("aviso").textContent = "Generando audio…";
        await pedir(`${base}/audio/${e}`, { method: "POST" });
      }));
      item.append(fila);
    }
    return item;
  }));
}

async function cambiar(cambios) {
  try {
    libro = await pedir(`libros/${libro.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(cambios),
    });
  } finally {
    pintar();
  }
}

async function abrirLibro(id) {
  libro = id ? await pedir(`libros/${id}`) : null;
  $("guion").hidden = true;
  $("reproductor").hidden = true;
  pintar();
}

async function listar(elegido) {
  const libros = await pedir("libros");
  $("libros").replaceChildren(...libros.map((l) => new Option(`${l.titulo} (${l.id})`, l.id)));
  const id = elegido || libros[0]?.id;
  if (id) $("libros").value = id;
  await abrirLibro(id);
}

let anterior = "";
async function actualizar() {
  try {
    situacion = await pedir("situacion");
    if (libro) {
      const nuevo = await pedir(`libros/${libro.id}`);
      const huella = JSON.stringify([nuevo, situacion.activo]);
      // Solo se repinta si cambió algo, para no interrumpir lo que se está tocando.
      if (huella !== anterior) {
        anterior = huella;
        libro = nuevo;
        pintar();
      }
    }
    avisar();
  } catch {
    $("aviso").textContent = "Sin conexión con la aplicación.";
  }
}

$("archivo").addEventListener("change", () => intentar(async () => {
  const datos = new FormData();
  datos.append("archivo", $("archivo").files[0]);
  $("aviso").textContent = "Leyendo el libro…";
  try {
    const nuevo = await pedir("libros", { method: "POST", body: datos });
    await listar(nuevo.id);
  } finally {
    $("archivo").value = "";
  }
}));
$("libros").addEventListener("change", () => intentar(() => abrirLibro($("libros").value)));
$("titulo").addEventListener("change", () => intentar(() => cambiar({ titulo: $("titulo").value })));
for (const id of ["voz1", "voz2"]) {
  $(id).addEventListener("change", () => intentar(() => cambiar({
    voces: { LOCUTOR_1: $("voz1").value, LOCUTOR_2: $("voz2").value },
  })));
}
$("al_agotar").addEventListener("change",
  () => intentar(() => cambiar({ al_agotar: $("al_agotar").value })));
$("generar").addEventListener("click", () => intentar(async () => {
  situacion = await pedir(`libros/${libro.id}/generar`, { method: "POST" });
  pintar();
}));
$("pausar").addEventListener("click",
  () => intentar(async () => { situacion = await pedir("pausar", { method: "POST" }); }));
$("abrir").addEventListener("click",
  () => intentar(() => pedir(`libros/${libro.id}/abrir`, { method: "POST" })));

intentar(async () => {
  for (const voz of await pedir("voces")) {
    $("voz1").add(new Option(voz));
    $("voz2").add(new Option(voz));
  }
  await listar();
  setInterval(actualizar, 3000);
});
