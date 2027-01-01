import { COLORS, Editor, FONTS, loadPhoto } from "/static/editor.js";
import { disablePush, enablePush, pushState, syncPush, testPush } from "/static/push.js";

// ---------- Kleine Helfer ----------

const $ = (id) => document.getElementById(id);
const view = $("view"), tabs = $("tabs");

/** Baut ein Element. Text wird immer als Text gesetzt, nie als HTML. */
function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else if (k in el && k !== "list" && k !== "form") el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...children.flat(9).filter((c) => c != null && c !== false));
  return el;
}

const ICONS = {
  send: "M4 5h16v14H4zM4 6l8 7 8-7",
  post: "M3 12h4l2 3h6l2-3h4M5 5h14l2 7v7H3v-7z",
  printer: "M7 8V3h10v5M5 8h14a2 2 0 0 1 2 2v7h-4M7 17H3v-7a2 2 0 0 1 2-2M7 14h10v7H7z",
  people: "M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM2.5 20c0-3.6 2.9-6 6.500-6s6.500 2.400 6.500 6M16 4.500a3.500 3.500 0 0 1 0 6.500M18 14.500c2.200.8 3.500 2.800 3.500 5.500",
  turn: "M20 11a8 8 0 1 0-2.300 6.300M20 4v7h-7",
  text: "M5 6V4h14v2M12 4v16M9 20h6",
  portrait: "M7 3h10v18H7z",
  landscape: "M3 7h18v10H3z",
  swap: "M4 5h16v14H4zM4 16l5-5 4 4 3-3 4 4",
};
function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const p = document.createElementNS(svg.namespaceURI, "path");
  p.setAttribute("d", ICONS[name]);
  svg.append(p);
  return svg;
}

class ApiError extends Error {
  constructor(message, status) { super(message); this.status = status; }
}

async function api(path, { method = "GET", body } = {}) {
  let r;
  try {
    r = await fetch("/api" + path, {
      method, headers: { "X-PrintChat": "1", ...(body ? { "Content-Type": "application/json" } : {}) },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError("Keine Verbindung zum Server. Bist du online?", 0);
  }
  const data = await r.json().catch(() => ({}));
  if (r.status === 401 && state.me) { state.me = null; showLogin(); }
  if (!r.ok) throw new ApiError(data.detail || "Das hat nicht geklappt. Bitte noch einmal versuchen.", r.status);
  return data;
}
const post = (path, body = {}) => api(path, { method: "POST", body });

let toastTimer;
function toast(text) {
  $("toast").textContent = text;
  $("toast").className = "show";
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $("toast").className = ""; }, 4500);
}

/** Führt eine Aktion aus, sperrt solange den Knopf und zeigt Fehler an. */
const act = (fn) => async (e) => {
  const btn = e.currentTarget;
  btn.disabled = true;
  try { await fn(e); } catch (err) { toast(err.message); } finally { btn.disabled = false; }
};

function ask(question, yes, { danger = true } = {}) {
  return new Promise((done) => {
    const d = h("dialog", { class: "ask", onclose: () => { d.remove(); done(d.returnValue === "yes"); } },
      h("p", {}, question),
      h("form", { method: "dialog", class: "row" },
        h("button", { value: "no", class: "quiet" }, "Abbrechen"),
        h("button", { value: "yes", class: danger ? "danger" : "primary" }, yes)));
    document.body.append(d);
    d.showModal();
  });
}

function when(ts) {
  const d = new Date(ts * 1000), today = new Date().toDateString(), y = new Date(Date.now() - 864e5).toDateString();
  const time = d.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
  if (d.toDateString() === today) return "heute, " + time;
  if (d.toDateString() === y) return "gestern, " + time;
  return d.toLocaleDateString("de-DE", { day: "numeric", month: "short" }) + ", " + time;
}

function newRef() {
  return [...crypto.getRandomValues(new Uint8Array(12))].map((b) => b.toString(16).padStart(2, "0")).join("");
}

async function copy(text, field) {
  try { await navigator.clipboard.writeText(text); toast("Kopiert"); }
  catch { field.focus(); field.select(); toast("Markiert. Jetzt kopieren."); } // ohne HTTPS gibt es keine Zwischenablage
}

const state = { me: null, tab: "send", editor: null, chosen: new Set(), ref: null, overview: null };

function show(...nodes) {
  view.replaceChildren(...nodes);
  window.scrollTo(0, 0);
}

// ---------- Anmelden ----------

function field(label, props) {
  return h("label", { class: "field" }, h("span", {}, label), h("input", props));
}

function formView(title, intro, fields, button, submit) {
  tabs.hidden = true;
  const err = h("p", { class: "error", role: "alert" });
  const btn = h("button", { class: "primary big" }, button);
  show(h("form", {
    class: "welcome",
    onsubmit: async (e) => {
      e.preventDefault();
      btn.disabled = true; err.textContent = "";
      try { await submit(Object.fromEntries(new FormData(e.target))); }
      catch (x) { err.textContent = x.message; } finally { btn.disabled = false; }
    },
  }, h("h1", {}, title), h("p", { class: "lead" }, intro), fields, err, btn));
}

function showLogin() {
  formView("PrintChat", "Schick ein Foto, und es liegt bei deinen Freunden im Drucker.", [
    field("Name", { name: "name", autocomplete: "username", required: true, autocapitalize: "words" }),
    field("Passwort", { name: "password", type: "password", autocomplete: "current-password", required: true }),
  ], "Anmelden", async (v) => { await post("/login", v); await start(); });
}

async function showInvite(token) {
  let info;
  try { info = await post("/invite/check", { token }); }
  catch (e) {
    await start();
    return toast(e.message);
  }
  formView(info.new ? `Hallo ${info.name}` : "Neues Passwort", info.new
    ? "Schön, dass du dabei bist. Prüf deinen Namen und such dir ein Passwort aus."
    : "Such dir ein neues Passwort aus. Andere Geräte werden dabei abgemeldet.", [
    field("Name", { name: "name", value: info.name, autocomplete: "username", required: true, maxLength: 30 }),
    field("Passwort, mindestens 8 Zeichen", { name: "password", type: "password", autocomplete: "new-password", required: true, minLength: 8 }),
  ], "Loslegen", async (v) => { await post("/invite/accept", { token, ...v }); await start(); });
}

// ---------- Senden: Foto wählen und bearbeiten ----------

function photoInput(onPhoto) {
  return h("input", {
    type: "file", accept: "image/*", class: "sr",
    onchange: async (e) => {
      const file = e.target.files[0];
      e.target.value = "";
      if (!file) return;
      try { onPhoto(await loadPhoto(file)); }
      catch { toast("Dieses Bild kann dein Browser nicht öffnen. Probier ein JPEG oder PNG."); }
    },
  });
}

function openEditor(photo) {
  const text = state.editor?.text;
  state.editor = new Editor(photo);
  if (text) state.editor.text = text;
  state.editor.draw();
  state.ref = newRef();
  showEditor();
}

function showPick() {
  const input = photoInput(openEditor);
  show(h("section", { class: "pick" },
    h("h1", {}, "Welches Foto geht auf die Reise?"),
    h("label", { class: "slot" }, input, h("span", { class: "slot-button" }, "Foto auswählen"))));
}

function showEditor() {
  const ed = state.editor;
  const zoom = h("input", { type: "range", min: 1, max: 4, step: 0.01, oninput: (e) => ed.setZoom(+e.target.value), "aria-label": "Zoom" });
  const orient = h("button", { type: "button", class: "tool", onclick: () => ed.setOrientation(ed.orientation === "portrait" ? "landscape" : "portrait") });
  const stage = h("div", { class: "stage" }, ed.canvas);
  const size = h("input", { type: "range", min: 40, max: 260, "aria-label": "Schriftgröße", oninput: (e) => { ed.text.size = +e.target.value; ed.draw(); } });
  const area = h("textarea", {
    rows: 2, maxLength: 200, placeholder: "Dein Gruß", "aria-label": "Grußtext", value: ed.text.value,
    oninput: (e) => { ed.text.value = e.target.value; ed.draw(); },
  });
  const choose = (group, key, value) => (e) => {
    ed.text[key] = value;
    for (const b of group().children) b.setAttribute("aria-pressed", b === e.currentTarget);
    ed.draw();
  };
  const fonts = h("div", { class: "chips" }, FONTS.map((f) => h("button", {
    type: "button", class: "chip font-" + f.id, "aria-pressed": String(ed.text.font === f.id), onclick: choose(() => fonts, "font", f.id),
  }, f.label)));
  const colors = h("div", { class: "chips" }, COLORS.map(([name, c]) => {
    const b = h("button", { type: "button", class: "swatch", "aria-label": name, "aria-pressed": String(ed.text.color === c), onclick: choose(() => colors, "color", c) });
    b.style.setProperty("--c", c);
    return b;
  }));
  const ideas = h("div", { class: "chips" }, ["Frohe Weihnachten", "Guten Rutsch", "Alles Gute zum Geburtstag", "Liebe Grüße"].map((t) =>
    h("button", { type: "button", class: "chip", onclick: () => { area.value = ed.text.value = t; ed.draw(); } }, t)));
  const panel = h("div", { class: "panel", hidden: !ed.text.value }, area, ideas, fonts,
    h("div", { class: "row" }, colors, size));
  const textBtn = h("button", {
    type: "button", class: "tool", "aria-expanded": String(!panel.hidden),
    onclick: () => { panel.hidden = !panel.hidden; textBtn.setAttribute("aria-expanded", String(!panel.hidden)); if (!panel.hidden) area.focus(); },
  }, icon("text"), "Text");

  let shown;
  ed.onChange = () => {
    zoom.value = ed.zoom; size.value = ed.text.size;
    if (shown === ed.orientation) return;
    shown = ed.orientation;
    stage.className = "stage " + shown;
    orient.replaceChildren(icon(shown === "portrait" ? "landscape" : "portrait"), shown === "portrait" ? "Quer" : "Hoch");
  };
  ed.onChange();
  Promise.all(FONTS.map((f) => document.fonts.load(f.css, "aÄß"))).then(() => ed.draw()).catch(() => {});

  show(h("section", { class: "editor" }, stage, zoom,
    h("div", { class: "tools" }, orient,
      h("button", { type: "button", class: "tool", onclick: () => ed.turn() }, icon("turn"), "Drehen"),
      textBtn,
      h("label", { class: "tool" }, photoInput(openEditor), icon("swap"), "Anderes")),
    panel,
    h("button", { class: "primary big", onclick: showAddress }, "Weiter")));
}

// ---------- Senden: Empfänger ----------

function stamp(person, pressed, onclick) {
  const b = h("button", { type: "button", class: "stamp", "aria-pressed": String(pressed), disabled: !person.printer, onclick },
    h("span", { class: "stamp-face", "aria-hidden": "true" }, [...person.name][0].toUpperCase()),
    h("span", { class: "stamp-name" }, person.id === state.me.id ? "An mich" : person.name),
    !person.printer && h("span", { class: "hint" }, "noch kein Drucker"));
  return b;
}

async function showAddress() {
  const ed = state.editor;
  state.me = await api("/me").catch(() => state.me);
  if (!state.me) return;
  const preview = h("img", { alt: "Dein Foto", class: "preview " + ed.orientation, src: ed.canvas.toDataURL("image/jpeg", 0.85) });
  const go = h("button", { class: "primary big" });
  const label = () => {
    const n = state.chosen.size;
    go.disabled = !n;
    go.textContent = n > 1 ? `An ${n} Personen schicken` : n ? "Abschicken" : "Empfänger wählen";
  };
  const people = [...state.me.people].sort((a, b) => (a.id === state.me.id) - (b.id === state.me.id));
  for (const id of state.chosen) if (!people.some((p) => p.id === id && p.printer)) state.chosen.delete(id);
  const stamps = people.map((p) => stamp(p, state.chosen.has(p.id), (e) => {
    const on = !state.chosen.has(p.id);
    state.chosen[on ? "add" : "delete"](p.id);
    e.currentTarget.setAttribute("aria-pressed", String(on));
    label();
  }));
  label();
  go.addEventListener("click", async () => {
    go.disabled = true; go.textContent = "Wird verschickt …";
    const names = people.filter((p) => state.chosen.has(p.id)).map((p) => (p.id === state.me.id ? "dir" : p.name));
    try {
      await post("/jobs", { ref: state.ref, recipients: [...state.chosen], ...ed.export() });
      state.editor = null; state.chosen.clear();
      showSent(names);
    } catch (e) { toast(e.message); label(); }
  });
  show(h("section", { class: "address" },
    h("button", { class: "quiet back", onclick: showEditor }, "Zurück zum Bild"),
    h("div", { class: "envelope" }, preview),
    h("h1", {}, "An wen?"),
    h("div", { class: "stamps" }, stamps), go));
}

async function showSent(names) {
  const offer = h("div", { class: "offer" });
  const fill = async () => offer.replaceChildren(...[state.push && await pushState() === "off" && await pushOffer(fill)].filter(Boolean));
  await fill().catch(() => {});
  const list = new Intl.ListFormat("de").format(names);
  show(h("section", { class: "sent" },
    h("div", { class: "postmark", "aria-hidden": "true" }, h("span", {}, new Date().toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit" }))),
    h("h1", {}, `Unterwegs zu ${list}`),
    h("p", { class: "lead" }, "Gedruckt wird, sobald der Drucker bereit ist. Danach löscht der Server das Bild."),
    h("button", { class: "primary big", onclick: () => go("post") }, "Status ansehen"), offer,
    h("button", { class: "quiet", onclick: () => go("send") }, "Noch ein Foto schicken")));
}

// ---------- Post: Status der gesendeten Fotos ----------

const SENT = {
  queued: ["Wartet auf den Drucker", "wait"], printing: ["Wird gerade gedruckt", "busy"], printed: ["Gedruckt", "ok"],
  unclear: ["Ausdruck wird geprüft", "wait"], cancelled: ["Nicht gedruckt, gelöscht", "off"],
};

function sentList(items) {
  if (!items.length) return h("p", { class: "empty" }, "Noch nichts verschickt. Deine Fotos tauchen hier auf, bis sie gedruckt sind.");
  return h("ul", { class: "list" }, items.map((j) => {
    const [text, cls] = SENT[j.state];
    return h("li", {},
      h("div", {}, h("strong", {}, j.name), h("span", { class: "hint" }, "verschickt " + when(j.created))),
      h("span", { class: "badge " + cls }, j.state === "printed" ? `${text} ${when(j.updated)}` : text),
      (j.state === "queued" || j.state === "unclear") && h("button", {
        class: "quiet", onclick: act(async () => {
          if (await ask(`Foto an ${j.name} zurückziehen? Es wird gelöscht.`, "Zurückziehen")) { await post(`/jobs/${j.id}/cancel`); await refresh(true); }
        }),
      }, "Zurückziehen"));
  }));
}

// ---------- Mein Drucker ----------

const PROBLEMS = {
  cartridge_missing: "Kartusche leer oder nicht eingelegt. Das wartende Foto wird danach gedruckt.",
  paper_empty: "Das Papier ist leer.", cartridge_empty: "Die Kartusche ist leer.", battery_low: "Der Akku ist zu schwach. Steckt das Netzteil?",
  too_hot: "Der Drucker ist zu warm und macht eine Pause.", photo_stuck: "Im Drucker steckt noch das letzte Foto. Nimm es heraus, dann geht es in ein paar Minuten von selbst weiter.",
  printer_unreachable: "Die Druckerbrücke findet den Drucker nicht. Ist er an, und ist kein Handy mit ihm verbunden?",
  printer_error: "Der Drucker meldet einen Fehler.",
};
const INCOMING = { queued: "Wartet", sending: "Wird übertragen", printing: "Wird gedruckt", failed: "Druck klappt nicht", unclear: "Wurde es gedruckt?" };

function printerView({ printer: p, incoming }) {
  if (!p) return [h("h1", {}, "Mein Drucker"), h("p", { class: "empty" }, "Mit deinem Konto ist noch kein Drucker verbunden. Der Admin gibt dir dafür einen Geräteschlüssel.")];
  const status = !p.last_seen ? ["Noch nie gemeldet", "Trag den Geräteschlüssel in der Druckerbrücke ein.", "off"]
    : !p.online ? ["Nicht erreichbar", "Zuletzt gemeldet " + when(p.last_seen) + ". Hat die Druckerbrücke Strom und WLAN?", "bad"]
    : p.state === "busy" ? ["Druckt gerade", "Das dauert ein bis zwei Minuten.", "busy"]
    : p.problem ? [p.problem === "photo_stuck" ? "Bitte Foto entnehmen" : "Braucht deine Hilfe", PROBLEMS[p.problem], "bad"]
    : p.state === "ready" ? ["Bereit", "Neue Fotos werden sofort gedruckt.", "ok"]
    : ["Noch nicht bereit", "Die Druckerbrücke ist online und wartet auf den Drucker.", "wait"];
  const info = p.info.printer || {}, swap = p.blocked && /cartridge|paper/.test(p.problem);
  const reload = (fn) => act(async () => { await fn(); await refresh(true); });
  return [
    h("h1", {}, "Mein Drucker"),
    h("div", { class: "status " + status[2] }, h("strong", {}, status[0]), h("p", {}, status[1]),
      p.blocked && p.state !== "busy" && (swap
        ? h("div", { class: "actions" },
          h("button", { class: "primary", onclick: reload(() => post("/printer/resolved", { new_cartridge: true })) }, "Neue Kartusche ist drin"),
          h("button", { onclick: reload(() => post("/printer/resolved")) }, "Alte wieder eingelegt"))
        : h("button", { class: "primary", onclick: reload(() => post("/printer/resolved")) }, "Sofort weiterdrucken"))),
    p.sheets != null && h("p", { class: "facts" }, `${p.sheets} ${p.sheets === 1 ? "Foto" : "Fotos"} seit dem letzten Kartuschenwechsel`),
    info.battery != null && h("p", { class: "facts" }, `Akku etwa ${info.battery} %`),
    h("h2", {}, "Warteschlange"),
    incoming.length ? h("ul", { class: "list" }, incoming.map((j) => h("li", {},
      h("div", {}, h("strong", {}, "Von " + j.name), h("span", { class: "hint" }, when(j.created))),
      h("span", { class: "badge " + (j.state === "failed" || j.state === "unclear" ? "bad" : j.state === "queued" ? "wait" : "busy") }, INCOMING[j.state]),
      j.state === "unclear" && h("button", { onclick: reload(() => post(`/jobs/${j.id}/confirm`)) }, "Ja, ist da"),
      (j.state === "unclear" || j.state === "failed") && h("button", { onclick: reload(() => post(`/jobs/${j.id}/retry`)) }, "Noch mal drucken"))))
      : h("p", { class: "empty" }, "Nichts in der Warteschlange."),
    incoming.length > 0 && h("button", {
      class: "danger", onclick: act(async () => {
        if (await ask("Alle wartenden Fotos löschen? Sie werden nicht gedruckt.", "Alle löschen")) { await post("/printer/clear"); await refresh(true); }
      }),
    }, "Warteschlange leeren"),
    !swap && h("h2", {}, "Kartusche"),
    !swap && h("button", { onclick: act(async () => {
      if (await ask("Hast du eine neue Kartusche eingelegt? Dann zählt die App die Fotos wieder ab null.", "Ja, neu zählen", { danger: false })) { await post("/printer/resolved", { new_cartridge: true }); await refresh(true); }
    }) }, "Kartusche gewechselt"),
    (info.name || info.temperature != null || p.info.firmware) && h("p", { class: "hint" },
      [info.name, info.temperature != null && `Temperaturwert ${info.temperature}`, p.info.firmware && `Firmware ${p.info.firmware}`].filter(Boolean).join(" · ")),
  ];
}

// ---------- Freunde (Admin) ----------

function reveal(title, text, value) {
  const input = h("input", { readOnly: true, value, "aria-label": title });
  const d = h("dialog", { class: "ask", onclose: () => d.remove() }, h("h2", {}, title), h("p", {}, text), input,
    h("div", { class: "row" }, h("button", { class: "quiet", onclick: () => d.close() }, "Fertig"),
      h("button", { class: "primary", onclick: () => copy(value, input) }, "Kopieren")));
  document.body.append(d);
  d.showModal();
}
const showInviteLink = (name, link) => reveal(`Link für ${name}`, `Schick diesen Link an ${name}. Er gilt 7 Tage und nur einmal.`, link);

const UPDATE_ERRORS = {
  signature: "Signatur ungültig", download: "Laden abgebrochen", hash: "Datei beschädigt", flash: "Speichern fehlgeschlagen",
  rollback: "neue Version lief nicht, die alte läuft wieder", no_answer: "das Gerät hat es nicht installiert",
};

function firmwareBox(builds, again) {
  const pick = h("input", {
    type: "file", accept: ".pcfw", class: "sr", onchange: async (e) => {
      const file = e.target.files[0];
      e.target.value = "";
      if (!file) return;
      try {
        const url = await new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = no; r.readAsDataURL(file); });
        const fw = await post("/admin/firmware", { package: url.slice(url.indexOf(",") + 1) });
        toast(`Firmware ${fw.version} ist hochgeladen. Gib sie jetzt pro Gerät frei.`);
        await again();
      } catch (x) { toast(x.message || "Die Datei lässt sich nicht lesen."); }
    },
  });
  return h("details", {}, h("summary", {}, "Firmware der Druckerbrücken"),
    builds.length ? h("ul", { class: "list" }, builds.map((b) => h("li", {},
      h("div", {}, h("strong", {}, b.version), h("span", { class: "hint" }, `Build ${b.build}, hochgeladen ${when(b.created)}`)),
      h("button", { class: "quiet", onclick: act(async () => {
        if (await ask(`Firmware ${b.version} vom Server löschen? Offene Freigaben dafür enden.`, "Löschen")) { await api(`/admin/firmware/${b.build}`, { method: "DELETE" }); await again(); }
      }) }, "Löschen")))) : h("p", { class: "empty" }, "Noch keine Firmware hochgeladen."),
    h("label", { class: "upload" }, pick, "Firmware-Paket hochladen"));
}

async function showPeople() {
  const [users, builds] = await Promise.all([api("/admin/users"), api("/admin/firmware")]);
  if (state.tab !== "people") return;
  const again = async () => { state.me = await api("/me"); await showPeople(); };
  const versionOf = (build) => builds.find((b) => b.build === build)?.version ?? `Build ${build}`;
  const newest = builds[0];
  const row = (u) => h("li", {},
    h("div", {}, h("strong", {}, u.name + (u.admin && u.name !== "Admin" ? " (Admin)" : "")),
      h("span", { class: "hint" }, [u.active ? null : "Einladung offen",
        !u.printer ? "kein Drucker" : u.last_seen ? "Drucker zuletzt " + when(u.last_seen) : "Drucker noch nicht gemeldet",
        u.firmware.firmware && `Firmware ${u.firmware.firmware}`,
        u.waiting && `${u.waiting} wartend`].filter(Boolean).join(" · ")),
      u.update && h("span", { class: "badge " + (u.update.error ? "bad" : "wait") }, u.update.error
        ? `Update auf ${versionOf(u.update.build)} gescheitert: ${UPDATE_ERRORS[u.update.error] || u.update.error}` : `Update auf ${versionOf(u.update.build)} freigegeben`)),
    h("details", {}, h("summary", {}, "Verwalten"), h("div", { class: "actions" },
      h("button", {
        onclick: act(async () => {
          if (u.printer && !await ask(`Neuen Geräteschlüssel für ${u.name} erzeugen? Der alte gilt dann nicht mehr, und wartende Fotos werden gelöscht.`, "Neuen Schlüssel erzeugen")) return;
          const { key } = await post(`/admin/users/${u.id}/device`);
          await again();
          reveal(`Geräteschlüssel für ${u.name}`, "Trag ihn bei der WLAN-Einrichtung der Druckerbrücke ein. Er wird nur jetzt angezeigt.", key);
        }),
      }, u.printer ? "Neuer Geräteschlüssel" : "Drucker verbinden"),
      h("button", { onclick: act(async () => showInviteLink(u.name, (await post(`/admin/users/${u.id}/invite`)).invite)) }, u.active ? "Link für neues Passwort" : "Neuer Einladungslink"),
      newest && u.firmware.build != null && u.firmware.build < newest.build && (!u.update || u.update.error || u.update.build < newest.build) && h("button", {
        onclick: act(async () => {
          if (await ask(`Update auf ${newest.version} für ${u.name} freigeben? Probier neue Firmware zuerst an deinem eigenen Gerät aus.`, "Freigeben", { danger: false })) {
            await post(`/admin/users/${u.id}/update`, { build: newest.build }); await again();
          }
        }),
      }, `Update auf ${newest.version} freigeben`),
      u.update && h("button", { onclick: act(async () => { await post(`/admin/users/${u.id}/update`, { build: null }); await again(); }) }, "Update zurückziehen"),
      u.waiting > 0 && h("button", {
        class: "danger", onclick: act(async () => {
          if (await ask(`Alle wartenden Fotos für ${u.name} löschen?`, "Alle löschen")) { await post(`/admin/users/${u.id}/clear`); await again(); }
        }),
      }, "Warteschlange leeren"),
      !u.admin && h("button", {
        class: "danger", onclick: act(async () => {
          if (await ask(`${u.name} entfernen? Konto, Geräteschlüssel und wartende Fotos werden gelöscht.`, "Entfernen")) { await api(`/admin/users/${u.id}`, { method: "DELETE" }); await again(); }
        }),
      }, "Entfernen"))));
  const form = h("form", {
    class: "add", onsubmit: async (e) => {
      e.preventDefault();
      const v = Object.fromEntries(new FormData(e.target));
      try {
        const r = await post("/admin/users", { name: v.name, password: v.password || null });
        await again();
        if (r.invite) showInviteLink(v.name, r.invite); else toast(`${v.name} kann sich jetzt anmelden.`);
      } catch (x) { toast(x.message); }
    },
  }, field("Name", { name: "name", required: true, maxLength: 30, autocomplete: "off" }),
  h("details", {}, h("summary", {}, "Passwort selbst festlegen"),
    field("Passwort, mindestens 8 Zeichen", { name: "password", type: "password", minLength: 8, autocomplete: "new-password" })),
  h("button", { class: "primary" }, "Hinzufügen"));
  show(h("section", {}, h("h1", {}, "Freunde"), h("ul", { class: "list" }, users.map(row)), h("h2", {}, "Jemanden einladen"), form, firmwareBox(builds, again)));
}

// ---------- Benachrichtigungen ----------

const savePush = (sub) => post("/push/subscribe", sub);

/** Knopf oder Hinweis, je nachdem was auf diesem Handy möglich ist. `done` läuft nach dem Einschalten. */
async function pushOffer(done) {
  const s = await pushState();
  if (s === "off") {
    return h("button", { onclick: act(async () => { await enablePush(state.push.key, savePush); toast("Benachrichtigungen sind an"); done(); }) },
      "Benachrichtigungen einschalten");
  }
  const text = {
    install: "Für Benachrichtigungen brauchst du PrintChat als App: in Safari auf „Teilen“ tippen, dann „Zum Home-Bildschirm“. Öffne PrintChat danach von dort.",
    denied: "Benachrichtigungen sind für PrintChat blockiert. Du kannst sie in den Einstellungen deines Handys oder Browsers wieder erlauben.",
    https: "Benachrichtigungen gehen erst, wenn der Server über https:// erreichbar ist.",
    unsupported: "Dieser Browser kann keine Benachrichtigungen empfangen.",
  }[s];
  return text ? h("p", { class: "hint" }, text) : null;
}

async function notifications() {
  state.push = await api("/push");
  const box = h("section", { class: "notify" });
  const draw = async () => {
    const on = await pushState() === "on", offer = await pushOffer(draw);
    const save = act(() => post("/push/prefs", { printed: state.push.printed, received: state.push.received, printer: state.push.printer }));
    const choice = (key, label) => h("label", { class: "switch" }, h("input", {
      type: "checkbox", role: "switch", checked: state.push[key], onchange: (e) => { state.push[key] = e.target.checked; save(e); },
    }), h("span", {}, label));
    box.replaceChildren(h("h2", {}, "Benachrichtigungen"), ...(on ? [
      choice("printed", "Wenn ein Foto von mir gedruckt ist"),
      choice("received", "Wenn ein Foto für mich gedruckt ist"),
      choice("printer", "Wenn mein Drucker Hilfe braucht"),
      h("div", { class: "actions" }, h("button", { onclick: act(() => testPush(state.push.key, savePush)) }, "Testnachricht schicken"),
      h("button", { class: "quiet", onclick: act(async () => { await disablePush(); await post("/push/unsubscribe"); await draw(); }) }, "Auf diesem Gerät ausschalten")),
    ] : [offer]));
  };
  await draw();
  return box;
}

// ---------- Konto ----------

function account() {
  return h("details", { class: "account" }, h("summary", {}, `Angemeldet als ${state.me.name}`),
    h("form", {
      onsubmit: async (e) => {
        e.preventDefault();
        const f = e.target;
        try { await post("/password", Object.fromEntries(new FormData(f))); f.reset(); toast("Passwort geändert"); await syncPush(state.push.key, savePush); }
        catch (x) { toast(x.message); }
      },
    },
    field("Bisheriges Passwort", { name: "old", type: "password", required: true, autocomplete: "current-password" }),
    field("Neues Passwort, mindestens 8 Zeichen", { name: "new", type: "password", required: true, minLength: 8, autocomplete: "new-password" }),
    h("button", {}, "Passwort ändern")),
    h("button", { class: "quiet", onclick: act(async () => { await post("/logout"); await disablePush().catch(() => {}); state.me = null; state.editor = null; state.chosen.clear(); showLogin(); }) }, "Abmelden"));
}

// ---------- Navigation ----------

const TABS = [["send", "Senden"], ["post", "Status"], ["printer", "Drucker"], ["people", "Freunde"]];
let last = "", timer;

async function refresh(force) {
  const tab = state.tab;
  if (tab !== "post" && tab !== "printer") return;
  const data = await api("/overview");
  const json = tab + JSON.stringify(data);
  if (state.tab !== tab || (json === last && !force)) return;
  const first = !view.querySelector("#live[data-tab=" + tab + "]");
  last = json;
  const body = tab === "post" ? [h("h1", {}, "Unterwegs"), sentList(data.sent)] : printerView(data);
  const open = view.querySelector("#live");
  // Nur den Statusteil austauschen, damit ein offenes Passwortfeld nicht verschwindet.
  if (open && !first) open.replaceChildren(...body.flat().filter(Boolean));
  else show(h("section", {}, h("div", { id: "live", "data-tab": tab }, body), await notifications(), account()));
}

function go(tab) {
  state.tab = tab;
  last = "";
  tabs.hidden = false;
  tabs.replaceChildren(...TABS.filter(([id]) => id !== "people" || state.me.admin).map(([id, label]) =>
    h("button", { "aria-current": id === tab ? "page" : null, onclick: () => go(id) }, icon(id), h("span", {}, label))));
  clearInterval(timer);
  timer = setInterval(() => { if (!document.hidden && state.me) refresh().catch(() => {}); }, 8000);
  if (tab === "send") return state.editor ? showEditor() : showPick();
  (tab === "people" ? showPeople() : refresh(true)).catch((e) => toast(e.message));
}

const PAGES = { "#status": "post", "#drucker": "printer" };

async function start() {
  const page = location.hash;
  history.replaceState(null, "", "/");
  try { state.me = await api("/me"); } catch (e) {
    showLogin();
    if (e.status !== 401) toast(e.message);
    return;
  }
  api("/push").then((p) => { state.push = p; return syncPush(p.key, savePush); }).catch(() => {});
  go(PAGES[page] || "send");
}

document.addEventListener("visibilitychange", () => { if (!document.hidden && state.me) refresh().catch(() => {}); });
window.addEventListener("hashchange", boot);
navigator.serviceWorker?.addEventListener("message", (e) => { if (state.me && PAGES["#" + e.data.page]) go(PAGES["#" + e.data.page]); });
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});

function boot() {
  const token = location.hash.match(/^#einladung=(.+)$/)?.[1];
  return token ? showInvite(token) : start();
}
boot();
