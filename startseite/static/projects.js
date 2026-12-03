// startseite: Projekttracker (Suche, Spaltenfilter, Sortieren, Bearbeiten)
(() => {
  "use strict";
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const table = $("#ptable");
  const tbody = $("tbody", table);
  const rows = $$("tr.prow", tbody);
  const search = $("#psearch");
  const filters = $$("[data-f]", table);
  const DONE = /^(erledigt|fertig|abgeschlossen|abgebrochen|storniert)$/i;
  const COLS = ["kunde", "projekt", "zugewiesen", "datum", "status"];

  function toast(msg, bad) {
    const t = $("#toast");
    t.textContent = msg;
    t.className = "show" + (bad ? " bad" : "");
    clearTimeout(t._h);
    t._h = setTimeout(() => (t.className = ""), 3500);
  }

  async function api(method, url, body) {
    const r = await fetch(url, {
      method,
      headers: { "Content-Type": "application/json", "X-Requested-With": "startseite" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    let d = {};
    try { d = await r.json(); } catch (_) { /* leer */ }
    if (!r.ok) {
      let msg = d.detail;
      if (Array.isArray(msg)) msg = "Ungültige Eingabe";
      throw new Error(msg || "Fehler " + r.status);
    }
    return d;
  }

  function openDialog(id, fill, onOk) {
    const dlg = $(id), form = $("form", dlg), err = $(".err", dlg);
    if (err) err.hidden = true;
    form.reset();
    if (fill) fill(form);
    form.onsubmit = async (e) => {
      e.preventDefault();
      const sub = e.submitter || $("button[value=ok]", form);
      sub.disabled = true;
      try {
        await onOk(form);
        dlg.close();
      } catch (x) {
        if (err) { err.textContent = x.message; err.hidden = false; }
      } finally {
        sub.disabled = false;
      }
    };
    dlg.showModal();
    const first = $("input:not([type=hidden]), select", form);
    if (first) first.focus();
  }

  // ------------------------------------------------ Suche + Filter (Zustand steht in der Adresse, teilbar)
  const words = (s) => s.toLowerCase().split(/\s+/).filter(Boolean);
  function apply(save = true) {
    const q = words(search.value);
    const f = Object.fromEntries(filters.map((el) => [el.dataset.f, el.value.trim()]));
    let n = 0;
    rows.forEach((r) => {
      const d = r.dataset;
      const all = COLS.map((c) => d[c]).join(" ").toLowerCase() + " " + r.cells[3].textContent;
      let show = q.every((w) => all.includes(w));
      for (const c of ["kunde", "projekt", "zugewiesen"]) {
        if (show && f[c]) show = words(f[c]).every((w) => d[c].toLowerCase().includes(w));
      }
      if (show && f.von) show = d.datum !== "" && d.datum >= f.von;
      if (show && f.bis) show = d.datum !== "" && d.datum <= f.bis;
      if (show && f.status) {
        show = f.status === "!done" ? !DONE.test(d.status) : d.status === f.status.slice(1);
      }
      r.hidden = !show;
      if (show) n++;
    });
    const active = q.length || Object.values(f).some(Boolean);
    $("#pcount").textContent = rows.length ? (active ? `${n} von ${rows.length}` : `${rows.length} Projekte`) : "";
    $("#preset").hidden = !active;
    $("#pnone").hidden = !rows.length ? false : n > 0;
    filters.forEach((el) => el.classList.toggle("on", !!el.value));
    if (save) {
      const u = new URLSearchParams();
      if (search.value.trim()) u.set("q", search.value.trim());
      for (const [k, v] of Object.entries(f)) if (v) u.set(k, v);
      if (sortState.col !== "datum" || sortState.dir !== "descending") u.set("sort", sortState.col + (sortState.dir === "ascending" ? "" : "-"));
      history.replaceState(null, "", location.pathname + (u.toString() ? "?" + u : ""));
    }
  }

  // ------------------------------------------------ Sortieren
  const sortState = { col: "datum", dir: "descending" };
  const coll = new Intl.Collator("de", { numeric: true, sensitivity: "base" });
  function sortBy(col, dir) {
    sortState.col = col; sortState.dir = dir;
    $$("th.sortable", table).forEach((th) => {
      if (th.dataset.col === col) th.setAttribute("aria-sort", dir); else th.removeAttribute("aria-sort");
    });
    const sign = dir === "ascending" ? 1 : -1;
    const sorted = [...rows].sort((a, b) => {
      const x = a.dataset[col], y = b.dataset[col];
      if (!x !== !y) return x ? -1 : 1;                       // leere Werte immer nach unten
      return sign * coll.compare(x, y) || sign * (+a.dataset.id - +b.dataset.id);
    });
    sorted.forEach((r) => tbody.appendChild(r));
  }
  $$("th.sortable", table).forEach((th) => th.addEventListener("click", () => {
    const col = th.dataset.col;
    const dir = sortState.col === col && sortState.dir === "ascending" ? "descending"
      : sortState.col === col ? "ascending" : (col === "datum" ? "descending" : "ascending");
    sortBy(col, dir);
    apply();
  }));

  // Zustand aus der Adresse uebernehmen
  const p = new URLSearchParams(location.search);
  search.value = p.get("q") || "";
  filters.forEach((el) => {
    const v = p.get(el.dataset.f);
    if (v && (el.tagName !== "SELECT" || [...el.options].some((o) => o.value === v))) el.value = v;
  });
  const s = p.get("sort");
  if (s) {
    const col = s.replace(/-$/, "");
    if (COLS.includes(col)) sortBy(col, s.endsWith("-") ? "descending" : "ascending");
  }
  apply(false);

  search.addEventListener("input", () => apply());
  filters.forEach((el) => el.addEventListener(el.tagName === "SELECT" || el.type === "date" ? "change" : "input", () => apply()));
  search.addEventListener("keydown", (e) => { if (e.key === "Escape") { search.value = ""; apply(); } });
  document.addEventListener("keydown", (e) => {
    if (e.key === "/" && !/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName) && !$("dialog[open]")) {
      e.preventDefault();
      search.focus();
    }
  });

  // ------------------------------------------------ Bearbeiten
  const today = () => {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  };
  const values = (f) => ({ kunde: f.kunde.value, projekt: f.projekt.value, zugewiesen: f.zugewiesen.value,
    datum: f.datum.value, status: f.status.value });
  const fillFrom = (d) => (f) => COLS.forEach((c) => (f[c].value = d[c] || ""));

  const actions = {
    login: () => openDialog("#dlg-login", null, async (f) => {
      await api("POST", "/api/login", { password: f.password.value });
      location.reload();
    }),
    logout: async () => {
      try { await api("POST", "/api/logout"); } finally { location.reload(); }
    },
    reset: () => {
      search.value = "";
      filters.forEach((el) => (el.value = ""));
      apply();
    },
    add: () => openDialog("#dlg-project", fillFrom({ datum: today(), status: "offen" }), async (f) => {
      await api("POST", "/api/projects", values(f));
      location.reload();
    }),
    copy: (row) => openDialog("#dlg-project", fillFrom({ ...row.dataset, projekt: "", datum: today(), status: "offen" }),
      async (f) => {
        await api("POST", "/api/projects", values(f));
        location.reload();
      }),
    edit: (row) => openDialog("#dlg-project", fillFrom(row.dataset), async (f) => {
      await api("PUT", "/api/projects/" + row.dataset.id, values(f));
      location.reload();
    }),
    delete: (row) => openDialog("#dlg-confirm", (f) => {
      $(".msg", f).textContent = `„${row.dataset.projekt}“ (${row.dataset.kunde}) wirklich löschen?`;
    }, async () => {
      await api("DELETE", "/api/projects/" + row.dataset.id);
      row.remove();
      rows.splice(rows.indexOf(row), 1);
      apply();
      toast("Gelöscht");
    }),
  };

  document.addEventListener("click", (e) => {
    const close = e.target.closest("[data-close]");
    if (close) { close.closest("dialog").close(); return; }
    const b = e.target.closest("[data-act]");
    if (!b || !actions[b.dataset.act]) return;
    e.preventDefault();
    Promise.resolve(actions[b.dataset.act](b.closest("tr.prow"))).catch((x) => toast(x.message, true));
  });
  // Doppelklick auf eine Zeile = bearbeiten (nur angemeldet)
  if (document.body.classList.contains("editing")) {
    tbody.addEventListener("dblclick", (e) => {
      const r = e.target.closest("tr.prow");
      if (r && !e.target.closest("button")) actions.edit(r);
    });
  }
})();
