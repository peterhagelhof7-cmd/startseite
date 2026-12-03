// startseite: Syslog-Ansicht (Datei wechseln, Filter sofort anwenden, live neu laden)
(() => {
  "use strict";
  const $ = (s, el = document) => el.querySelector(s);
  const form = $("#logform");
  const jump = $("#log-jump");
  if (jump) jump.addEventListener("change", () => { if (jump.value) location.href = jump.value; });
  if (!form) return;

  // Auswahllisten wirken sofort; leere Felder nicht in die Adresse schreiben
  form.querySelectorAll("select").forEach((s) => s.addEventListener("change", () => form.requestSubmit()));
  form.addEventListener("submit", () => {
    form.querySelectorAll("input[name], select[name]").forEach((el) => { if (!el.value) el.disabled = true; });
  });
  window.addEventListener("pageshow", () => form.querySelectorAll("[name]").forEach((el) => (el.disabled = false)));

  // live: alle 10 s neu laden, solange der Haken gesetzt ist (pro Tab gemerkt)
  const live = $("#live");
  if (live && !live.disabled) {
    const key = "startseite_live:" + location.pathname;
    live.checked = sessionStorage.getItem(key) === "1";
    let timer = null;
    const arm = () => {
      clearTimeout(timer);
      if (live.checked) timer = setTimeout(() => {
        if (!document.hidden && !window.getSelection().toString()) location.reload();
        else arm();
      }, 10000);
    };
    live.addEventListener("change", () => {
      sessionStorage.setItem(key, live.checked ? "1" : "0");
      arm();
    });
    arm();
  }
})();
