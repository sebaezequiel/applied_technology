// Acceso con clave desde fuera de la PC. La sesión viaja en una cookie que este código no puede
// leer (HttpOnly): acá solo se le pregunta al servidor si está activa.

const Sesion = (() => {
  function mostrarAcceso(configurada = true) {
    if (!$("acceso").hidden) return;
    Reproductor.pausar(); // la app queda tapada hasta entrar
    $("acceso-texto").textContent = configurada
      ? "Ingresá tu clave para entrar."
      : "Todavía no se creó la clave. En la PC, ejecutá 1-crear-clave.ps1 y recargá esta página.";
    for (const id of ["clave", "entrar"]) $(id).hidden = !configurada;
    $("acceso-error").hidden = true;
    $("acceso").hidden = false;
    if (configurada) $("clave").focus();
  }

  async function pedir(ruta, opciones) {
    const respuesta = await fetch(`/api/${ruta}`, opciones);
    if (respuesta.status === 401 && ruta !== "sesion") mostrarAcceso();
    return respuesta;
  }

  async function comprobar() {
    const respuesta = await fetch("/api/sesion");
    if (!respuesta.ok) throw new Error("No se pudo conectar con la PC.");
    const estado = await respuesta.json();
    if (!estado.activa) mostrarAcceso(estado.configurada);
    return estado;
  }

  function mostrarError(texto) {
    $("acceso-error").textContent = texto;
    $("acceso-error").hidden = false;
  }

  async function entrar(evento) {
    evento.preventDefault();
    if (!$("clave").value) return;
    $("entrar").disabled = true;
    try {
      const respuesta = await fetch("/api/sesion", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ clave: $("clave").value }),
      });
      if (respuesta.ok) {
        location.reload(); // arranca limpia, ya con la sesión
        return;
      }
      const datos = await respuesta.json().catch(() => ({}));
      mostrarError(typeof datos.detail === "string" ? datos.detail : "No se pudo entrar.");
      $("clave").select();
    } catch {
      mostrarError("No se pudo conectar con la PC. Revisá que esté encendida.");
    } finally {
      $("entrar").disabled = false;
    }
  }

  async function salir() {
    await fetch("/api/sesion", { method: "DELETE" });
    location.reload();
  }

  $("form-acceso").addEventListener("submit", entrar);
  $("salir").addEventListener("click", () => intentar(salir));

  return { pedir, comprobar };
})();
