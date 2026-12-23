// Comportamiento común de la interfaz. Sin dependencias: mejora el HTML que ya
// funciona solo (si el script no carga, todos los formularios siguen andando).
(function () {
  "use strict";
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

  // toda tabla se puede desplazar de costado en pantallas chicas
  $$("main table").forEach((t) => {
    if (t.closest(".table-wrap")) return;
    const w = document.createElement("div"); w.className = "table-wrap";
    t.parentNode.insertBefore(w, t); w.appendChild(t);
  });

  // en las vistas de demostración ningún botón hace nada: se muestran deshabilitados
  $$(".demo-area button").forEach((b) => { b.disabled = true; b.title = "Vista de demostración: todavía no está conectado"; });

  // ---------- menú lateral en pantallas chicas
  const toggleNav = (open) => {
    document.body.classList.toggle("nav-open", open);
    $$(".menu-btn").forEach((b) => b.setAttribute("aria-expanded", String(open)));
  };
  $$(".menu-btn").forEach((b) => b.addEventListener("click", () => toggleNav(!document.body.classList.contains("nav-open"))));
  $$(".scrim").forEach((s) => s.addEventListener("click", () => toggleNav(false)));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") toggleNav(false); });

  // ---------- avisos: los de éxito se van solos, los de error quedan hasta cerrarlos
  $$(".toasts .flash").forEach((f) => {
    const close = document.createElement("button");
    close.type = "button"; close.className = "close"; close.setAttribute("aria-label", "Cerrar aviso"); close.textContent = "×";
    close.addEventListener("click", () => f.remove());
    f.appendChild(close);
    if (f.classList.contains("ok")) setTimeout(() => f.remove(), 6000);
  });

  // ---------- confirmación de acciones importantes
  const dlg = document.getElementById("confirm-dialog");
  function confirmar(form, submitter) {
    if (!dlg || typeof dlg.showModal !== "function") return Promise.resolve(window.confirm(form.dataset.confirm));
    dlg.querySelector("h2").textContent = form.dataset.confirmTitle || "¿Confirmás?";
    dlg.querySelector("p").textContent = form.dataset.confirm;
    const ok = dlg.querySelector("[value=ok]");
    ok.textContent = form.dataset.confirmOk || (submitter && submitter.textContent.trim()) || "Confirmar";
    ok.className = form.dataset.confirmDanger !== undefined ? "danger solid" : "primary";
    dlg.returnValue = "";
    dlg.showModal();
    return new Promise((res) => dlg.addEventListener("close", () => res(dlg.returnValue === "ok"), { once: true }));
  }

  // ---------- envío de formularios: confirmación + estado de carga + evita doble envío
  document.addEventListener("submit", async (e) => {
    const form = e.target;
    if (!(form instanceof HTMLFormElement)) return;
    if (form.dataset.confirm && !form.dataset.confirmed) {
      e.preventDefault();
      const submitter = e.submitter;
      if (await confirmar(form, submitter)) {
        form.dataset.confirmed = "1";
        if (submitter && submitter.name) {
          const h = document.createElement("input"); h.type = "hidden"; h.name = submitter.name; h.value = submitter.value; form.appendChild(h);
        }
        form.requestSubmit ? form.requestSubmit() : form.submit();
      }
      return;
    }
    if (form.method.toLowerCase() === "get") return;
    if (form.dataset.sending) { e.preventDefault(); return; }
    form.dataset.sending = "1";
    const btn = e.submitter || form.querySelector("button:not([type=button])");
    if (btn) { btn.classList.add("is-loading"); btn.setAttribute("aria-busy", "true"); }
    dirtyForms.delete(form);
    // si el navegador vuelve atrás (bfcache), se rehabilita
    window.addEventListener("pageshow", () => { delete form.dataset.sending; delete form.dataset.confirmed; if (btn) btn.classList.remove("is-loading"); }, { once: true });
  });

  // ---------- aviso de cambios sin guardar en formularios largos
  const dirtyForms = new Set();
  $$("form[data-guard]").forEach((f) => f.addEventListener("input", () => dirtyForms.add(f)));
  window.addEventListener("beforeunload", (e) => { if (dirtyForms.size) { e.preventDefault(); e.returnValue = ""; } });

  // ---------- arrastrar y soltar archivos sobre la zona de carga
  $$(".dropzone").forEach((z) => {
    const input = z.querySelector('input[type="file"]');
    if (!input) return;
    ["dragenter", "dragover"].forEach((t) => z.addEventListener(t, (e) => { e.preventDefault(); z.classList.add("drag"); }));
    ["dragleave", "drop"].forEach((t) => z.addEventListener(t, () => z.classList.remove("drag")));
    z.addEventListener("drop", (e) => {
      e.preventDefault();
      if (e.dataTransfer.files.length) { input.files = e.dataTransfer.files; input.dispatchEvent(new Event("change", { bubbles: true })); }
    });
  });

  // ---------- menús contextuales: se cierran al hacer clic afuera
  document.addEventListener("click", (e) => {
    $$("details.menu[open]").forEach((m) => { if (!m.contains(e.target)) m.removeAttribute("open"); });
  });

  // ---------- tablas: búsqueda, filtros combinables, orden y paginado
  const norm = (s) => String(s || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
  const parseVal = (cell, type) => {
    const raw = cell ? (cell.dataset.value !== undefined ? cell.dataset.value : cell.textContent.trim()) : "";
    if (type === "num") { const n = parseFloat(String(raw).replace(/\./g, "").replace(",", ".").replace(/[^\d.-]/g, "")); return isNaN(n) ? -Infinity : n; }
    if (type === "date") { const m = String(raw).match(/(\d{2})\/(\d{2})\/(\d{4})(?:\s+(\d{2}):(\d{2}))?/); return m ? `${m[3]}${m[2]}${m[1]}${m[4] || "00"}${m[5] || "00"}` : String(raw); }
    return norm(raw);
  };

  $$("[data-table]").forEach((wrap) => {
    const table = wrap.querySelector("table");
    const tbody = table && table.tBodies[0];
    if (!tbody) return;
    const rows = Array.from(tbody.rows).filter((r) => !r.classList.contains("empty-row") && !r.classList.contains("edit-row"));
    const search = wrap.querySelector("[data-search]");
    const filters = $$("[data-filter]", wrap);
    const counter = wrap.querySelector(".result-count");
    const pageSize = parseInt(wrap.dataset.pageSize || "0", 10);
    const pager = wrap.querySelector(".pager");
    let page = 0;
    rows.forEach((r) => (r._text = norm(r.textContent)));
    let noMatch = null;

    function apply() {
      const q = search ? norm(search.value).split(/\s+/).filter(Boolean) : [];
      const active = filters.map((f) => [f.dataset.filter, f.value]).filter(([, v]) => v);
      const visible = rows.filter((r) => q.every((w) => r._text.includes(w)) && active.every(([k, v]) => (r.dataset[k] || "") === v));
      const pages = pageSize ? Math.max(1, Math.ceil(visible.length / pageSize)) : 1;
      if (page >= pages) page = pages - 1;
      rows.forEach((r) => (r.hidden = true));
      visible.forEach((r, i) => (r.hidden = pageSize ? Math.floor(i / pageSize) !== page : false));
      if (counter) counter.textContent = visible.length === rows.length ? `${rows.length} en total` : `${visible.length} de ${rows.length}`;
      if (!visible.length && rows.length) {
        if (!noMatch) {
          noMatch = tbody.insertRow(); noMatch.className = "no-match";
          const c = noMatch.insertCell(); c.colSpan = table.tHead ? table.tHead.rows[0].cells.length : 1; c.className = "empty";
          c.textContent = "Nada coincide con la búsqueda o los filtros.";
        }
        noMatch.hidden = false;
      } else if (noMatch) noMatch.hidden = true;
      if (pager) {
        pager.hidden = pages <= 1;
        pager.querySelector(".pg-info").textContent = `Página ${page + 1} de ${pages}`;
        pager.querySelector(".pg-prev").disabled = page === 0;
        pager.querySelector(".pg-next").disabled = page >= pages - 1;
      }
      if (wrap.id) {
        const st = { q: search ? search.value : "" }; filters.forEach((f) => (st[f.dataset.filter] = f.value));
        try { sessionStorage.setItem("tbl:" + location.pathname + wrap.id, JSON.stringify(st)); } catch (_) {}
      }
    }
    // recupera la búsqueda y los filtros de la última vez en esta sesión
    if (wrap.id) {
      try {
        const st = JSON.parse(sessionStorage.getItem("tbl:" + location.pathname + wrap.id) || "null");
        if (st) { if (search && st.q) search.value = st.q; filters.forEach((f) => { if (st[f.dataset.filter] !== undefined) f.value = st[f.dataset.filter]; }); }
      } catch (_) {}
    }
    if (search) search.addEventListener("input", () => { page = 0; apply(); });
    filters.forEach((f) => f.addEventListener("change", () => { page = 0; apply(); }));
    if (pager) {
      pager.querySelector(".pg-prev").addEventListener("click", () => { page--; apply(); });
      pager.querySelector(".pg-next").addEventListener("click", () => { page++; apply(); });
    }
    $$("th[data-sort]", table).forEach((th) => {
      th.tabIndex = 0;
      const sort = () => {
        const idx = th.cellIndex, type = th.dataset.sort;
        const dir = th.getAttribute("aria-sort") === "ascending" ? "descending" : "ascending";
        $$("th[aria-sort]", table).forEach((o) => o.removeAttribute("aria-sort"));
        th.setAttribute("aria-sort", dir);
        const sorted = rows.slice().sort((a, b) => {
          const x = parseVal(a.cells[idx], type), y = parseVal(b.cells[idx], type);
          return (x > y ? 1 : x < y ? -1 : 0) * (dir === "ascending" ? 1 : -1);
        });
        sorted.forEach((r) => tbody.appendChild(r));
        rows.splice(0, rows.length, ...sorted);
        if (noMatch) tbody.appendChild(noMatch);
        apply();
      };
      th.addEventListener("click", sort);
      th.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); sort(); } });
    });
    apply();
  });

  // filas que llevan al detalle: clic en cualquier parte de la fila
  $$("tr[data-href]").forEach((tr) => tr.addEventListener("click", (e) => {
    if (e.target.closest("a, button, input, select, summary, form, label")) return;
    if (window.getSelection && String(window.getSelection())) return;
    location.href = tr.dataset.href;
  }));

  // "/" enfoca la búsqueda de la pantalla
  document.addEventListener("keydown", (e) => {
    if (e.key !== "/" || e.ctrlKey || e.metaKey || e.altKey) return;
    const t = e.target;
    if (t.closest && t.closest("input, textarea, select, [contenteditable]")) return;
    const s = document.querySelector("[data-search]");
    if (s) { e.preventDefault(); s.focus(); s.select(); }
  });

  // importes: "850.000" sin coma se leería como 850. Se avisa y no se envía hasta corregir.
  $$("input[data-money]").forEach((inp) => {
    const help = inp.getAttribute("aria-describedby") && document.getElementById(inp.getAttribute("aria-describedby"));
    const base = help ? help.textContent : "";
    const check = () => {
      const v = inp.value.trim();
      const ambiguo = /^\d{1,3}(\.\d{3})+$/.test(v);
      inp.setCustomValidity(ambiguo ? "Ambiguo: agregá la coma de los centavos, por ejemplo " + v + ",00" : "");
      if (help) { help.textContent = ambiguo ? "Ojo: con punto y sin coma no se sabe si son miles o centavos. Escribí " + v + ",00." : base; help.style.color = ambiguo ? "var(--err)" : ""; }
    };
    inp.addEventListener("input", check);
  });

  // filas de edición dentro de una tabla
  $$("[data-edit-row]").forEach((b) => b.addEventListener("click", () => {
    const r = document.getElementById(b.dataset.editRow);
    if (!r) return;
    r.hidden = !r.hidden;
    b.setAttribute("aria-expanded", String(!r.hidden));
    if (!r.hidden) { const i = r.querySelector("input, select"); if (i) i.focus(); }
  }));

  // botón para mostrar los pasos en pantallas chicas
  $$("[data-toggle]").forEach((b) => b.addEventListener("click", () => {
    const t = document.getElementById(b.dataset.toggle);
    if (!t) return;
    const open = t.classList.toggle("open");
    b.setAttribute("aria-expanded", String(open));
    b.textContent = open ? b.dataset.labelClose : b.dataset.labelOpen;
  }));
})();
