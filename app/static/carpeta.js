// "Conectar mi carpeta": usa la carpeta de la compu que elige la persona (Chrome o Edge).
// Guarda los archivos del mes en <carpeta>/<Cliente>/<Año>/<MM Mes>/ y abre el selector
// de archivos directamente en esa carpeta para subir. Nada sale de la compu sin que la
// persona toque un botón: el navegador pide permiso y la app solo ve esa carpeta.
(function () {
  const panel = document.getElementById("mi-carpeta");
  if (!panel) return;
  const soportado = "showDirectoryPicker" in window && window.isSecureContext;
  const $ = (sel) => panel.querySelector(sel);
  const estado = $(".carpeta-estado");
  const aviso = (txt, tipo) => { estado.textContent = txt; estado.className = "carpeta-estado small " + (tipo || "muted"); };

  if (!soportado) {
    panel.querySelectorAll("button").forEach((b) => (b.hidden = true));
    aviso("Para conectar tu carpeta abrí la app en Chrome o Edge desde la compu. Mientras tanto podés bajar cada archivo tocando su nombre.", "muted");
    return;
  }

  // ---------- guardar la carpeta elegida entre visitas (IndexedDB, solo en esta compu)
  const DB = "liquidador-carpeta", STORE = "handles", KEY = "raiz";
  const idb = () => new Promise((ok, mal) => {
    const r = indexedDB.open(DB, 1);
    r.onupgradeneeded = () => r.result.createObjectStore(STORE);
    r.onsuccess = () => ok(r.result); r.onerror = () => mal(r.error);
  });
  const leer = async () => { const db = await idb(); return new Promise((ok) => { const q = db.transaction(STORE).objectStore(STORE).get(KEY); q.onsuccess = () => ok(q.result || null); q.onerror = () => ok(null); }); };
  const guardar = async (h) => { const db = await idb(); return new Promise((ok, mal) => { const t = db.transaction(STORE, "readwrite"); t.objectStore(STORE).put(h, KEY); t.oncomplete = ok; t.onerror = () => mal(t.error); }); };

  async function permiso(h, pedir) {
    const opts = { mode: "readwrite" };
    if ((await h.queryPermission(opts)) === "granted") return true;
    return pedir && (await h.requestPermission(opts)) === "granted";
  }

  const limpio = (s) => String(s).replace(/[\\/:*?"<>|]+/g, "-").replace(/\s+/g, " ").trim();
  const ruta = [limpio(panel.dataset.cliente), String(panel.dataset.anio), limpio(panel.dataset.mes)];

  async function carpetaDelMes(raiz) {
    let dir = raiz;
    for (const parte of ruta) dir = await dir.getDirectoryHandle(parte, { create: true });
    return dir;
  }

  let raiz = null;
  function pintar() {
    const conectada = !!raiz;
    $(".btn-conectar").hidden = conectada;
    $(".btn-cambiar").hidden = !conectada;
    $(".btn-guardar").hidden = !conectada;
    document.querySelectorAll(".btn-desde-carpeta").forEach((b) => (b.hidden = !conectada));
    if (conectada) aviso("Carpeta conectada: " + raiz.name + ". Los archivos de este mes van a " + raiz.name + " / " + ruta.join(" / ") + ".", "ok");
    else aviso("Todavía no conectaste una carpeta. Elegí la carpeta donde guardás los clientes, por ejemplo Documentos > Liquidaciones.", "muted");
  }

  async function conectar() {
    try {
      const h = await window.showDirectoryPicker({ id: "liquidador", mode: "readwrite", startIn: "documents" });
      if (!(await permiso(h, true))) return aviso("No diste permiso para escribir en esa carpeta.", "warn");
      await guardar(h); raiz = h; pintar();
    } catch (e) { if (e.name !== "AbortError") aviso("No pude conectar la carpeta: " + e.message, "warn"); }
  }

  async function lista() {
    if (raiz && (await permiso(raiz, true))) return true;
    aviso("El navegador necesita que vuelvas a dar permiso a la carpeta. Tocá de nuevo el botón.", "warn");
    return false;
  }

  async function guardarMes() {
    if (!(await lista())) return;
    const docs = [...panel.querySelectorAll("[data-doc-id]")];
    if (!docs.length) return aviso("Este mes todavía no tiene archivos para guardar.", "muted");
    const btn = $(".btn-guardar"); btn.disabled = true;
    try {
      const dir = await carpetaDelMes(raiz);
      let n = 0;
      for (const d of docs) {
        aviso("Guardando " + d.dataset.nombre + "…", "muted");
        const r = await fetch("/documentos/" + d.dataset.docId, { credentials: "same-origin" });
        if (!r.ok) throw new Error("no pude bajar " + d.dataset.nombre);
        const archivo = await dir.getFileHandle(limpio(d.dataset.nombre), { create: true });
        const w = await archivo.createWritable();
        await w.write(await r.blob()); await w.close(); n++;
      }
      aviso("Listo: guardé " + n + (n === 1 ? " archivo" : " archivos") + " en " + raiz.name + " / " + ruta.join(" / ") + ".", "ok");
    } catch (e) { aviso("No se pudo terminar de guardar: " + e.message, "warn"); }
    finally { btn.disabled = false; }
  }

  // ---------- subir eligiendo desde la carpeta del mes
  document.querySelectorAll('form input[type="file"]').forEach((input) => {
    const b = document.createElement("button");
    b.type = "button"; b.className = "btn-desde-carpeta"; b.hidden = true;
    b.textContent = "Elegir de mi carpeta";
    input.insertAdjacentElement("afterend", b);
    b.addEventListener("click", async () => {
      if (!(await lista())) return;
      try {
        const [h] = await window.showOpenFilePicker({ startIn: await carpetaDelMes(raiz), multiple: false });
        const dt = new DataTransfer(); dt.items.add(await h.getFile());
        input.files = dt.files;
        input.dispatchEvent(new Event("change", { bubbles: true }));
        b.textContent = "Elegido: " + h.name;
      } catch (e) { if (e.name !== "AbortError") aviso("No pude abrir el archivo: " + e.message, "warn"); }
    });
  });

  $(".btn-conectar").addEventListener("click", conectar);
  $(".btn-cambiar").addEventListener("click", conectar);
  $(".btn-guardar").addEventListener("click", guardarMes);

  leer().then(async (h) => {
    if (h && (await h.queryPermission({ mode: "readwrite" })) !== "denied") raiz = h;
    pintar();
  }).catch(() => pintar());
})();
