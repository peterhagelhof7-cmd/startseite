// startseite: Kraftstoffpreise in der Kopfleiste (guenstigste offene Tankstelle je Sorte, Klick = alle)
(() => {
  "use strict";
  const box = document.getElementById("fuel");
  if (!box) return;
  const btn = box.querySelector(".fuel-btn"), pop = box.querySelector(".fuel-pop");
  let timer = 0, due = 0, loading = false;

  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  };
  // 1.659 -> 1,65 mit hochgestellter 9
  function price(v) {
    const s = el("span", "fp");
    if (!v) { s.textContent = "–"; return s; }
    const t = v.toFixed(3).replace(".", ",");
    s.append(t.slice(0, -1), el("sup", "", t.slice(-1)));
    return s;
  }

  function show(d) {
    btn.replaceChildren();
    for (const t of d.types) {
      const st = t.best === null ? null : d.stations[t.best];
      const item = el("span", "fuel-item"), top = el("span", "fuel-top");
      top.append(el("span", "fuel-type", t.label), price(st && st[t.id]));
      item.append(top, el("span", "fuel-name", st ? st.name : d.ts ? "keine offen" : "kein Preis"));
      btn.append(item);
    }
    if (d.demo) btn.append(el("span", "badge warn", "Demo"));
    btn.classList.toggle("stale", !!d.error);
    const when = d.ts ? new Date(d.ts).toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" }) : "–";
    btn.title = `Günstigste offene Tankstelle je Sorte, Stand ${when} Uhr` + (d.error ? `\n${d.error}` : "") + "\nKlick: alle Tankstellen";

    const tab = el("table"), hr = tab.createTHead().insertRow();
    hr.append(el("th", "", "Tankstelle"), ...d.types.map((t) => el("th", "num", t.label)));
    const body = tab.createTBody();
    d.stations.forEach((s) => {
      const tr = body.insertRow(), td = tr.insertCell();
      const name = el("b", "", s.name);
      td.append(name);
      if (s.status !== "open") {
        tr.className = "closed";
        td.append(" ", el("span", "badge", s.status === "closed" ? "geschlossen" : "keine Preise"));
      }
      td.append(el("div", "small muted", s.addr));
      for (const t of d.types) {
        const c = tr.insertCell();
        c.className = "num" + (s.status === "open" && t.best !== null && s[t.id] === d.stations[t.best][t.id] ? " best" : "");
        c.append(price(s[t.id]));
      }
    });
    const foot = el("p", "small muted", `Stand ${when} Uhr, neu alle 10 Minuten. Quelle: `);
    const a = el("a", "", "Tankerkönig");
    a.href = "https://www.tankerkoenig.de"; a.target = "_blank"; a.rel = "noopener noreferrer";
    foot.append(a, " / MTS-K (CC BY 4.0)");
    pop.replaceChildren(tab, foot);
    if (d.error) pop.append(el("p", "small fuel-err", d.error));
    if (d.demo) pop.append(el("p", "small muted", "Demo-Key: Preise nur zum Testen, nicht verlässlich."));
  }

  async function load() {
    if (loading) return;
    loading = true;
    let wait = 60;
    try {
      const r = await fetch("/api/fuel", { cache: "no-store" });
      if (r.status === 404) { box.hidden = true; return; }      // inzwischen ausgeschaltet
      if (!r.ok) throw new Error(r.status);
      const d = await r.json();
      show(d);
      wait = d.next_in;
    } catch (_) {
      btn.classList.add("stale");
      btn.title = "Startseite nicht erreichbar – letzter bekannter Stand";
    } finally { loading = false; }
    due = Date.now() + wait * 1000;
    clearTimeout(timer);
    timer = setTimeout(tick, wait * 1000);
  }
  // Tabs im Hintergrund fragen nicht ab, sondern erst wieder beim Anzeigen
  function tick() { if (!document.hidden) load(); }
  document.addEventListener("visibilitychange", () => { if (!document.hidden && due && Date.now() >= due) load(); });

  const toggle = (on) => { pop.hidden = !on; btn.setAttribute("aria-expanded", String(on)); };
  btn.addEventListener("click", () => toggle(pop.hidden));
  document.addEventListener("click", (e) => { if (!box.contains(e.target)) toggle(false); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") toggle(false); });
  load();
})();
