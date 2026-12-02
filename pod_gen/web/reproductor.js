// Reproductor: audio, subtítulos que siguen la voz, velocidad y ajustes de la letra.

const Reproductor = (() => {
  const VELOCIDADES = [0.8, 1, 1.25, 1.5, 2];
  const AJUSTES = { tamano: 26, interlineado: 1.4, fuente: "sistema", grosor: "600", alineacion: "left" };
  const ESPERA_PARA_SEGUIR = 5000; // tras desplazar la letra a mano
  const SALTO = 10; // segundos de los botones de adelantar y retroceder

  const audio = new Audio();
  audio.preload = "metadata";

  let actual = null; // { libro, episodio }
  let frases = [];
  let activa = -1;
  let posicionPendiente = null; // dónde empezar cuando el audio esté listo
  let ultimoGuardado = 0;
  let siguiendo = true;
  let relojSeguir = null;
  let arrastrando = false;
  let alCambiar = () => {};

  const es = (libro, episodio) => actual?.libro.id === libro && actual.episodio === episodio;
  const clavePosicion = () => `pos:${actual.libro.id}:${actual.episodio}`;
  const posicion = () => (audio.readyState ? audio.currentTime : posicionPendiente || 0);
  const total = () => (Number.isFinite(audio.duration) && audio.duration > 0
    ? audio.duration : frases.at(-1)?.fin || 0);

  function reloj(segundos) {
    const s = Math.floor(segundos || 0);
    const horas = Math.floor(s / 3600);
    const resto = `${String(Math.floor(s / 60) % 60).padStart(horas ? 2 : 1, "0")}:${String(s % 60).padStart(2, "0")}`;
    return horas ? `${horas}:${resto}` : resto;
  }

  function nombre(libro, episodio) {
    const capitulo = libro.capitulos.find((c) => c.episodios.includes(episodio));
    const parte = episodio.match(/_parte_(\d)/);
    return (capitulo?.titulo || episodio) + (parte ? ` · Parte ${parte[1]}` : "");
  }

  // ---------- Cargar un episodio ----------

  // Se llama directo desde el toque: así el celular permite empezar a sonar.
  function abrir(libro, episodio, reproducir) {
    if (es(libro.id, episodio)) {
      actual.libro = libro;
      if (reproducir) play();
      return;
    }
    guardarPosicion();
    actual = { libro, episodio };
    frases = [];
    activa = -1;
    posicionPendiente = Memoria.leer(clavePosicion(), null);
    audio.src = `/api/libros/${libro.id}/audio/${episodio}?v=${Date.now()}`;
    pintarPista();
    pintarLetra("Cargando subtítulos…");
    pintarAvance();
    if (reproducir) play();
    alCambiar(libro, episodio);
    intentar(cargarSubtitulos);
  }

  async function cargarSubtitulos() {
    const { libro, episodio } = actual;
    const respuesta = await Sesion.pedir(`libros/${libro.id}/subtitulos/${episodio}`);
    const datos = respuesta.ok ? await respuesta.json() : [];
    if (!es(libro.id, episodio)) return; // mientras tanto se eligió otro
    frases = datos;
    pintarLetra(frases.length ? ""
      : "Este audio no tiene subtítulos. Volvé a generarlo con «Regenerar audio».");
    pintarAvance();
    marcar();
  }

  // El audio se regeneró: lo cargado ya no corresponde.
  function olvidar(libro, episodio) {
    Memoria.guardar(`pos:${libro}:${episodio}`, null);
    if (!es(libro, episodio)) return;
    actual = null;
    audio.removeAttribute("src");
    audio.load();
    $("mini").hidden = true;
  }

  // El libro se eliminó: si estaba sonando, se corta.
  function cerrarLibro(libro) {
    if (actual?.libro.id === libro) olvidar(libro, actual.episodio);
  }

  function actualizarLibro(libro) {
    if (actual?.libro.id !== libro.id) return;
    actual.libro = libro;
    pintarPista();
  }

  // ---------- Controles ----------

  function play() {
    audio.play().catch((e) => {
      if (e.name !== "AbortError") avisar("No se pudo reproducir. Tocá el botón de nuevo.");
    });
  }

  const alternar = () => { if (actual) audio.paused ? play() : audio.pause(); };
  const pausar = () => audio.pause();

  function irA(segundos) {
    if (!actual) return;
    const destino = Math.min(Math.max(segundos, 0), total() || segundos);
    if (audio.readyState === 0) posicionPendiente = destino;
    else audio.currentTime = destino;
    marcar(destino);
    pintarAvance(destino);
  }

  const saltar = (segundos) => irA(posicion() + segundos);

  function vecino(paso) {
    const lista = actual?.libro.audios || [];
    return lista[lista.indexOf(actual?.episodio) + paso];
  }

  function saltarEpisodio(paso) {
    const episodio = vecino(paso);
    if (episodio) abrir(actual.libro, episodio, true);
    else if (paso < 0) irA(0);
  }

  function guardarPosicion() {
    // Antes de que cargue, la posición es 0 y pisaría la guardada.
    if (!actual || audio.readyState === 0 || audio.ended) return;
    Memoria.guardar(clavePosicion(), audio.currentTime > 5 ? Math.floor(audio.currentTime) : null);
  }

  // ---------- Pantalla ----------

  function pintarPista() {
    const { libro, episodio } = actual;
    const titulo = nombre(libro, episodio);
    $("pista-titulo").textContent = titulo;
    $("pista-libro").textContent = libro.titulo;
    $("mini-titulo").textContent = titulo;
    $("mini-libro").textContent = libro.titulo;
    $("pista-portada").replaceChildren(crearPortada(libro.portada, libro.titulo, "portada-chica"));
    $("mini-portada").replaceChildren(crearPortada(libro.portada, libro.titulo, "portada-chica"));
    $("siguiente").disabled = !vecino(1);
    if ("mediaSession" in navigator) {
      navigator.mediaSession.metadata = new MediaMetadata({
        title: titulo,
        artist: libro.titulo,
        artwork: [{ src: libro.portada || "icons/icon-512.png" }],
      });
    }
    pintarBoton();
  }

  function pintarBoton() {
    const sonando = !audio.paused;
    for (const [icono, boton] of [["icono-reproducir", "reproducir"], ["mini-icono", "mini-reproducir"]]) {
      $(icono).setAttribute("href", sonando ? "#i-pausa" : "#i-play");
      $(boton).setAttribute("aria-label", sonando ? "Pausar" : "Reproducir");
    }
  }

  function pintarAvance(segundos = posicion()) {
    const fin = total();
    const porcentaje = fin ? Math.min(100, (segundos / fin) * 100) : 0;
    $("avance").max = fin || 1;
    if (!arrastrando) $("avance").value = segundos;
    $("avance").style.setProperty("--avance", `${porcentaje}%`);
    $("mini-barra").style.setProperty("width", `${porcentaje}%`);
    $("transcurrido").textContent = reloj(segundos);
    $("total").textContent = reloj(fin);
  }

  // ---------- Subtítulos ----------

  function pintarLetra(mensaje) {
    $("sin-letra").textContent = mensaje;
    $("sin-letra").hidden = !mensaje;
    $("letra").replaceChildren(...frases.map((frase) => {
      const item = document.createElement("li");
      const boton = document.createElement("button");
      boton.type = "button";
      boton.textContent = frase.texto;
      boton.addEventListener("click", () => {
        volverASeguir();
        irA(frase.inicio + 0.01);
        play();
      });
      item.append(boton);
      return item;
    }));
    $("letra-caja").scrollTop = 0;
    volverASeguir();
  }

  // Resalta la última frase que ya empezó.
  function marcar(segundos = posicion()) {
    if (!frases.length) return;
    let desde = 0;
    let hasta = frases.length - 1;
    while (desde < hasta) {
      const medio = Math.ceil((desde + hasta) / 2);
      if (frases[medio].inicio <= segundos) desde = medio;
      else hasta = medio - 1;
    }
    if (desde === activa) return;
    $("letra").children[activa]?.classList.remove("activa");
    activa = desde;
    $("letra").children[activa]?.classList.add("activa");
    if (siguiendo) centrar("smooth");
  }

  function centrar(comportamiento) {
    const item = $("letra").children[activa];
    const caja = $("letra-caja");
    if (!item || !caja.clientHeight) return;
    // Un poco por encima del centro; si la frase no entra, se ve desde su comienzo.
    caja.scrollTo({
      top: item.offsetTop - Math.max(0, (caja.clientHeight - item.offsetHeight) * 0.4),
      behavior: comportamiento,
    });
  }

  function dejarDeSeguir() {
    if (!frases.length) return;
    siguiendo = false;
    $("seguir").hidden = false;
    clearTimeout(relojSeguir);
    relojSeguir = setTimeout(volverASeguir, ESPERA_PARA_SEGUIR);
  }

  function volverASeguir() {
    clearTimeout(relojSeguir);
    siguiendo = true;
    $("seguir").hidden = true;
    centrar("smooth");
  }

  // ---------- Velocidad y ajustes ----------

  function ponerVelocidad(valor) {
    const velocidad = VELOCIDADES.includes(valor) ? valor : 1;
    audio.defaultPlaybackRate = velocidad; // se conserva al cambiar de episodio
    audio.playbackRate = velocidad;
    Memoria.guardar("velocidad", velocidad);
    $("boton-velocidad").textContent = `${String(velocidad).replace(".", ",")}×`;
    for (const chip of $("velocidades").children) {
      chip.setAttribute("aria-pressed", String(Number(chip.value) === velocidad));
    }
  }

  let ajustes = { ...AJUSTES, ...Memoria.leer("subtitulos", {}) };

  function aplicarAjustes(cambios = {}) {
    ajustes = { ...ajustes, ...cambios };
    const letra = $("letra");
    letra.dataset.fuente = ajustes.fuente;
    letra.style.setProperty("--tamano", `${ajustes.tamano}px`);
    letra.style.setProperty("--interlineado", ajustes.interlineado);
    letra.style.setProperty("--grosor", ajustes.grosor);
    letra.style.setProperty("--alineacion", ajustes.alineacion);
    $("a-tamano").value = ajustes.tamano;
    $("a-interlineado").value = ajustes.interlineado;
    for (const grupo of document.querySelectorAll("[data-ajuste]")) {
      for (const chip of grupo.children) {
        chip.setAttribute("aria-pressed", String(chip.value === String(ajustes[grupo.dataset.ajuste])));
      }
    }
    Memoria.guardar("subtitulos", ajustes);
    centrar("auto");
  }

  // Abre una hoja (o la cierra si ya estaba) y acomoda la letra al espacio que queda.
  function abrirHoja(id) {
    for (const hoja of ["hoja-velocidad", "hoja-letra"]) {
      $(hoja).hidden = hoja !== id || !$(hoja).hidden;
    }
    centrar("auto");
  }

  const cerrarHojas = () => abrirHoja(null);

  // ---------- Eventos ----------

  function ciclo() {
    if (audio.paused || document.hidden) return;
    marcar();
    requestAnimationFrame(ciclo);
  }

  audio.addEventListener("loadedmetadata", () => {
    if (posicionPendiente !== null && posicionPendiente < audio.duration - 5) {
      audio.currentTime = posicionPendiente;
    }
    posicionPendiente = null;
    pintarAvance();
    marcar();
  });
  audio.addEventListener("durationchange", () => pintarAvance());
  audio.addEventListener("play", () => {
    $("mini").hidden = false;
    pintarBoton();
    requestAnimationFrame(ciclo);
  });
  audio.addEventListener("pause", () => { pintarBoton(); guardarPosicion(); });
  audio.addEventListener("timeupdate", () => {
    marcar();
    pintarAvance();
    if (Date.now() - ultimoGuardado > 5000) {
      ultimoGuardado = Date.now();
      guardarPosicion();
    }
  });
  audio.addEventListener("ended", () => {
    Memoria.guardar(clavePosicion(), null);
    if (vecino(1)) saltarEpisodio(1);
  });
  audio.addEventListener("error", () => {
    if (!actual) return;
    avisar("No se pudo cargar el audio. Revisá la conexión con la PC.");
    intentar(Sesion.comprobar); // puede haber vencido la sesión
  });
  window.addEventListener("pagehide", guardarPosicion);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) { marcar(); centrar("auto"); requestAnimationFrame(ciclo); }
  });

  $("reproducir").addEventListener("click", alternar);
  $("mini-reproducir").addEventListener("click", alternar);
  $("anterior").addEventListener("click", () => saltarEpisodio(-1));
  $("siguiente").addEventListener("click", () => saltarEpisodio(1));
  $("atras-10").addEventListener("click", () => saltar(-SALTO));
  $("adelante-10").addEventListener("click", () => saltar(SALTO));
  // En la compu: flechas para saltar 10 s.
  document.addEventListener("keydown", (e) => {
    if ($("vista-reproductor").hidden || !["ArrowLeft", "ArrowRight"].includes(e.key)) return;
    if (e.ctrlKey || e.altKey || e.metaKey) return;
    if (e.target instanceof Element && e.target.closest("input, textarea, select")) return;
    e.preventDefault();
    saltar((e.key === "ArrowLeft" ? -1 : 1) * SALTO);
  });
  $("avance").addEventListener("input", () => {
    arrastrando = true;
    $("transcurrido").textContent = reloj(Number($("avance").value));
  });
  $("avance").addEventListener("change", () => {
    arrastrando = false;
    volverASeguir();
    irA(Number($("avance").value));
  });

  for (const evento of ["wheel", "touchmove"]) {
    $("letra-caja").addEventListener(evento, dejarDeSeguir, { passive: true });
  }
  $("letra-caja").addEventListener("pointerdown", (e) => {
    cerrarHojas();
    if (e.target === $("letra-caja")) dejarDeSeguir(); // la barra de desplazamiento
  });
  $("letra-caja").addEventListener("keydown", (e) => {
    if (["ArrowUp", "ArrowDown", "PageUp", "PageDown", "Home", "End"].includes(e.key)) dejarDeSeguir();
  });
  $("seguir").addEventListener("click", volverASeguir);

  $("boton-velocidad").addEventListener("click", () => abrirHoja("hoja-velocidad"));
  $("boton-letra").addEventListener("click", () => abrirHoja("hoja-letra"));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") cerrarHojas(); });
  $("velocidades").replaceChildren(...VELOCIDADES.map((valor) => {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.value = valor;
    chip.textContent = `${String(valor).replace(".", ",")}×`;
    chip.addEventListener("click", () => { ponerVelocidad(valor); cerrarHojas(); });
    return chip;
  }));
  $("a-tamano").addEventListener("input", () => aplicarAjustes({ tamano: Number($("a-tamano").value) }));
  $("a-interlineado").addEventListener("input",
    () => aplicarAjustes({ interlineado: Number($("a-interlineado").value) }));
  for (const grupo of document.querySelectorAll("[data-ajuste]")) {
    for (const chip of grupo.children) {
      chip.addEventListener("click", () => aplicarAjustes({ [grupo.dataset.ajuste]: chip.value }));
    }
  }
  $("restablecer").addEventListener("click", () => aplicarAjustes(AJUSTES));

  if ("mediaSession" in navigator) {
    const acciones = {
      play, pause: pausar,
      previoustrack: () => saltarEpisodio(-1),
      nexttrack: () => saltarEpisodio(1),
      seekbackward: (d) => saltar(-(d.seekOffset || SALTO)),
      seekforward: (d) => saltar(d.seekOffset || SALTO),
      seekto: (d) => irA(d.seekTime),
    };
    for (const [accion, hacer] of Object.entries(acciones)) {
      try {
        navigator.mediaSession.setActionHandler(accion, hacer);
      } catch {
        // El navegador no ofrece este control.
      }
    }
  }

  ponerVelocidad(Memoria.leer("velocidad", 1));
  aplicarAjustes();

  return {
    abrir, es, olvidar, cerrarLibro, actualizarLibro, pausar,
    alMostrar() { cerrarHojas(); volverASeguir(); centrar("auto"); },
    alCambiarEpisodio(funcion) { alCambiar = funcion; },
    actual: () => actual && { libro: actual.libro.id, episodio: actual.episodio },
  };
})();
