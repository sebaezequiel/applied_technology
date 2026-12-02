// Utilidades que comparten las pantallas.

const $ = (id) => document.getElementById(id);

let relojAviso = null;

// Mensaje breve sobre la pantalla. Con `fijo` queda hasta el próximo.
function avisar(texto, fijo = false) {
  clearTimeout(relojAviso);
  $("aviso").textContent = texto;
  $("aviso").hidden = !texto;
  if (texto && !fijo) relojAviso = setTimeout(() => avisar(""), 6000);
}

// Ejecuta una acción y muestra su error si falla.
async function intentar(accion) {
  try {
    await accion();
  } catch (e) {
    avisar(e instanceof TypeError ? "Sin conexión con la PC." : e.message);
  }
}

async function pedir(ruta, opciones) {
  const respuesta = await Sesion.pedir(ruta, opciones);
  const datos = await respuesta.json().catch(() => ({}));
  if (!respuesta.ok) {
    throw new Error(typeof datos.detail === "string" ? datos.detail : "Algo falló.");
  }
  return datos;
}

// La portada del libro o, si no hay o no carga, la inicial del título.
function crearPortada(url, titulo, clase) {
  const caja = document.createElement("span");
  caja.className = `portada ${clase}`;
  const inicial = () => {
    caja.classList.add("sin-portada");
    caja.textContent = (titulo.trim()[0] || "?").toUpperCase();
  };
  if (!url) {
    inicial();
    return caja;
  }
  const imagen = document.createElement("img");
  imagen.alt = "";
  imagen.src = url;
  imagen.addEventListener("error", inicial);
  caja.append(imagen);
  return caja;
}

// Preferencias de este dispositivo. Si el navegador no deja guardarlas, se usa el valor por defecto.
const Memoria = {
  leer(clave, defecto) {
    try {
      const valor = localStorage.getItem(`podgen:${clave}`);
      return valor === null ? defecto : JSON.parse(valor);
    } catch {
      return defecto;
    }
  },
  guardar(clave, valor) {
    try {
      if (valor === null) localStorage.removeItem(`podgen:${clave}`);
      else localStorage.setItem(`podgen:${clave}`, JSON.stringify(valor));
    } catch {
      // Sin almacenamiento: la preferencia dura hasta cerrar la página.
    }
  },
  borrarDesde(prefijo) {
    try {
      for (const clave of Object.keys(localStorage)) {
        if (clave.startsWith(`podgen:${prefijo}`)) localStorage.removeItem(clave);
      }
    } catch {
      // Sin almacenamiento no hay nada guardado.
    }
  },
};
