"use strict";

const DRAFT_KEY = "cv-web-form:draft";
const THEME_KEY = "cv-web-form:theme";
const PROBE_KEY = "cv-web-form:probe";

// The keys of build.SECTION_KEYS, each with build.py's own heading, except for projects:
// its "Open Source & Homelab" suits few people.
const HEADINGS = [
  ["summary", "Summary"], ["skills", "Skills"], ["experience", "Experience"],
  ["projects", "Projects"], ["education", "Education & Certifications"],
  ["volunteering", "Volunteering"], ["languages", "Languages"],
];

// The cv.yaml shape of everything the form holds. A list shows the shape of one entry.
const SHAPE = {
  name: "", title: "", tagline: "",
  contact: { email: "", phone: "", location: "", links: [{ label: "", url: "" }] },
  summary: "",
  skills: [{ group: "", items: [""] }],
  experience: [{ role: "", company: "", location: "", start: "", end: "", bullets: [{ text: "" }] }],
  projects: [{ name: "", url: "", text: "" }],
  education: [""],
  volunteering: [{ role: "", start: "", end: "", text: "" }],
  languages: "", clearance: "",
  section_titles: {},
};

// The lists shown as cards, keyed by the name on their add button.
const LISTS = {
  links: { path: "contact.links", noun: "link", title: "Link" },
  skills: { path: "skills", noun: "group of skills", title: "Skill group" },
  experience: { path: "experience", noun: "job", title: "Job" },
  projects: { path: "projects", noun: "project", title: "Project" },
  volunteering: { path: "volunteering", noun: "volunteering role", title: "Volunteering role" },
};

const MIME = {
  docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  txt: "text/plain;charset=utf-8",
  md: "text/markdown;charset=utf-8",
};

const $ = (selector) => document.querySelector(selector);
const form = $("#cv-form");
let bridge = null;

// ---------- data ----------

function blankEntry(shape) {
  return Object.fromEntries(Object.entries(shape).map(([k, v]) => [k, Array.isArray(v) ? [] : v]));
}

const entryShape = (name) => (name === "links" ? SHAPE.contact.links : SHAPE[name])[0];

function blankState() {
  const state = blankEntry(SHAPE);
  state.contact = blankEntry(SHAPE.contact);
  state.section_titles = { projects: "Projects" };
  state.skills = [blankEntry(SHAPE.skills[0])];
  state.experience = [blankEntry(SHAPE.experience[0])];
  return state;
}

const hasText = (value) => (typeof value === "string" ? value.trim() !== "" : Object.values(value).some(hasText));

const isGroup = (value) => Boolean(value) && typeof value === "object" && !Array.isArray(value);

// Returns `value` in the shape, with anything missing left blank (an older release saved less).
// Throws if something is there but of the wrong type.
function conform(shape, value) {
  if (value === undefined) value = typeof shape === "string" ? "" : Array.isArray(shape) ? [] : {};
  if (typeof shape === "string") {
    if (typeof value !== "string") throw new TypeError("not text");
    return value;
  }
  if (Array.isArray(shape)) {
    if (!Array.isArray(value)) throw new TypeError("not a list");
    return value.map((item) => conform(shape[0], item));
  }
  if (!isGroup(value)) throw new TypeError("not a group");
  return Object.fromEntries(Object.entries(shape).map(([k, v]) => [k, conform(v, value[k])]));
}

function loadDraft() {
  try {
    const saved = JSON.parse(localStorage.getItem(DRAFT_KEY));
    if (!isGroup(saved)) return blankState();
    const state = conform(SHAPE, { ...blankState(), ...saved });
    state.section_titles = blankState().section_titles; // for a draft saved without them
    for (const [key] of HEADINGS) {
      const title = saved.section_titles?.[key];
      if (typeof title === "string") state.section_titles[key] = title;
    }
    return state;
  } catch {
    return blankState();
  }
}

// Storage can be blocked or full; the form still works without it. Returns whether it worked.
function store(key, value) {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
    return true;
  } catch {
    return false;
  }
}

// The page's promises that rest on the draft carry the class "kept", hidden when it cannot be saved.
function setDraftFails(fails) {
  document.body.classList.toggle("no-draft", fails);
  $("#no-draft").hidden = !fails;
}

const saveDraft = () => setDraftFails(!store(DRAFT_KEY, JSON.stringify(state)));
const kept = (text) => el("span", { className: "kept" }, text);
const at = (path) => path.split(".").reduce((node, key) => node[key], state);

let state = loadDraft();

// ---------- form ----------

function el(tag, props, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter(Boolean));
  return node;
}

const idFor = (prefix, path) => `${prefix}-${path.replaceAll(".", "-")}`;

function field(path, label, { required, hint, rows, kind, type = "text", placeholder = "" } = {}) {
  const id = idFor("f", path);
  let value = at(path);
  if (kind === "lines") value = value.join("\n");
  if (kind === "bullets") value = value.map((b) => b.text).join("\n");

  const input = el(rows ? "textarea" : "input", { id, placeholder });
  if (rows) input.rows = rows;
  else input.type = type;
  input.value = value ?? "";
  input.dataset.field = path;
  if (kind) input.dataset.kind = kind;
  if (required) input.setAttribute("aria-required", "true");
  if (hint) input.setAttribute("aria-describedby", `${id}-hint`);

  return el("div", { className: "field" },
    el("label", { htmlFor: id }, label, required && el("span", { className: "required" }, " (required)")),
    hint && el("p", { className: "hint", id: `${id}-hint` }, hint),
    input);
}

const DATE_HINT = "For example 2022 or March 2022.";

const CARD_FIELDS = {
  links: (p) => [
    field(`${p}.label`, "Name of the link", { required: true, hint: "For example LinkedIn or Portfolio. Your CV shows the address itself." }),
    field(`${p}.url`, "Web address", { required: true }),
  ],
  skills: (p) => [
    field(`${p}.group`, "Name of this group", { required: true, hint: "For example Software or Customer service." }),
    field(`${p}.items`, "Skills", { required: true, rows: 4, kind: "lines", hint: "One skill on each line." }),
  ],
  experience: (p) => [
    field(`${p}.role`, "Your role", { required: true }),
    field(`${p}.company`, "Company or organisation", { required: true }),
    field(`${p}.location`, "Where it was"),
    field(`${p}.start`, "Started", { required: true, hint: DATE_HINT }),
    field(`${p}.end`, "Left", { required: true, hint: "A date, or Present if you still work there." }),
    field(`${p}.bullets`, "What you did", { required: true, rows: 6, kind: "bullets", hint: "One point on each line. Start with your strongest." }),
  ],
  projects: (p) => [
    field(`${p}.name`, "Name of the project", { required: true }),
    field(`${p}.url`, "Web address", { required: true }),
    field(`${p}.text`, "Description", { required: true, rows: 3 }),
  ],
  volunteering: (p) => [
    field(`${p}.role`, "Your role", { required: true }),
    field(`${p}.start`, "Started", { required: true, hint: DATE_HINT }),
    field(`${p}.end`, "Finished", { required: true, hint: "A date, or Present if you still do it." }),
    field(`${p}.text`, "What you did", { required: true, rows: 3 }),
  ],
};

function cards(name) {
  const { path, noun, title } = LISTS[name];
  const items = at(path);
  const list = items.map((_, i) => {
    const button = (action, text, disabled) => {
      const node = el("button", { type: "button", disabled }, text);
      node.dataset.action = action;
      node.dataset.list = name;
      node.dataset.index = i;
      node.setAttribute("aria-label", `${text}: ${title.toLowerCase()} ${i + 1}`);
      return node;
    };
    return el("fieldset", {},
      el("legend", {}, `${title} ${i + 1}`),
      ...CARD_FIELDS[name](`${path}.${i}`),
      el("div", { className: "buttons" },
        button("up", "Move up", i === 0),
        button("down", "Move down", i === items.length - 1),
        button("remove", "Remove")));
  });
  const add = el("button", { type: "button" }, `Add ${/^[aeiou]/.test(noun) ? "an" : "a"} ${noun}`);
  add.dataset.add = name;
  return [...list, add];
}

function section(path, title, ...children) {
  const node = el("section", { id: idFor("s", path), tabIndex: -1 }, el("h2", {}, title), ...children);
  node.setAttribute("aria-label", title);
  return node;
}

function render() {
  const moreOpen = Boolean(form.querySelector("details[open]"));
  form.replaceChildren(
    section("about", "About you",
      field("name", "Your name", { required: true }),
      field("title", "Job title", { required: true, hint: "Shown under your name." }),
      field("tagline", "Tagline", { hint: "A few words about what you do, shown after your job title." })),
    section("contact", "Contact",
      field("contact.email", "Email address", { required: true, type: "email" }),
      field("contact.phone", "Phone number", { type: "tel" }),
      field("contact.location", "Where you live", { hint: "A town or city is enough." }),
      ...cards("links")),
    section("summary-section", "Summary",
      field("summary", "About yourself", { required: true, rows: 5, hint: "A short paragraph for the top of your CV." })),
    section("skills", "Skills", ...cards("skills")),
    section("experience", "Experience", ...cards("experience")),
    section("projects", "Projects",
      el("p", { className: "hint" }, "On your CV this section is headed \"Projects\". You can change that under More options."),
      ...cards("projects")),
    section("education-section", "Education",
      field("education", "Education and qualifications", { required: true, rows: 4, kind: "lines", hint: "One on each line." })),
    section("volunteering", "Volunteering", ...cards("volunteering")),
    section("languages-section", "Languages",
      field("languages", "Languages you speak", { hint: "For example English (native), French (conversational)." })),
    el("details", { id: "s-section_titles", open: moreOpen },
      el("summary", {}, "More options"),
      field("clearance", "Security clearance", { hint: "Shown in bold under your contact details. Leave it empty if you have none." }),
      el("fieldset", {},
        el("legend", {}, "Section headings"),
        el("p", { className: "hint" }, "Leave a box empty to keep the usual heading."),
        ...HEADINGS.map(([key, title]) => field(`section_titles.${key}`, `Heading for ${key}`, { placeholder: title })))),
  );
}

function focusButton(name, index, action) {
  const buttons = [...form.querySelectorAll(`[data-list="${name}"][data-index="${index}"]`)];
  const wanted = buttons.find((b) => b.dataset.action === action && !b.disabled);
  (wanted || buttons.find((b) => !b.disabled))?.focus();
}

form.addEventListener("submit", (event) => event.preventDefault());

form.addEventListener("input", (event) => {
  const { field: path, kind } = event.target.dataset;
  if (!path) return;
  const keys = path.split(".");
  const key = keys.pop();
  const parent = keys.length ? at(keys.join(".")) : state;
  let value = event.target.value;
  // The bridge tidies each line; the draft keeps what was typed.
  if (kind) value = value ? value.split("\n") : [];
  if (kind === "bullets") value = value.map((text) => ({ text }));
  parent[key] = value;
  unmark(event.target);
  saveDraft();
});

form.addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  const { add, action, list } = button.dataset;
  const name = add || list;
  const items = at(LISTS[name].path);
  const index = Number(button.dataset.index);
  const other = action === "up" ? index - 1 : index + 1;

  if (action === "remove" && hasText(items[index])
      && !confirm(`Remove ${LISTS[name].title.toLowerCase()} ${index + 1}? This cannot be undone.`)) return;

  if (add) items.push(blankEntry(entryShape(name)));
  else if (action === "remove") items.splice(index, 1);
  else [items[index], items[other]] = [items[other], items[index]];

  clearErrors();
  render();
  saveDraft();
  if (add) form.querySelector(`[data-field^="${LISTS[name].path}.${items.length - 1}."]`).focus();
  else if (action === "remove") form.querySelector(`[data-add="${name}"]`).focus();
  else focusButton(name, other, action);
});

// ---------- errors ----------

// aria-describedby holds a field's hint and, while it has one, its error message.
function describe(node, errorId) {
  const ids = (node.getAttribute("aria-describedby") || "").split(" ").filter(Boolean);
  if (errorId) ids.push(errorId);
  else ids.splice(0, ids.length, ...ids.filter((id) => !id.startsWith("error-")));
  if (ids.length) node.setAttribute("aria-describedby", ids.join(" "));
  else node.removeAttribute("aria-describedby");
}

function unmark(node) {
  node.removeAttribute("aria-invalid");
  describe(node, null);
}

function clearErrors() {
  $("#errors").hidden = true;
  $("#errors").replaceChildren();
  for (const node of form.querySelectorAll("[aria-describedby], [aria-invalid]")) unmark(node);
}

// "Job 2: " for a problem in the second job, so that repeated messages can be told apart.
function where(path) {
  const list = Object.values(LISTS).find((l) => path.startsWith(`${l.path}.`));
  return list ? `${list.title} ${Number(path.slice(list.path.length + 1).split(".")[0]) + 1}: ` : "";
}

function showErrors(errors) {
  const links = errors.map(({ path, message }, i) => {
    const input = document.getElementById(idFor("f", path));
    input?.setAttribute("aria-invalid", "true");
    const target = input || document.getElementById(idFor("s", path)) || form;
    const link = el("a", { href: `#${target.id}`, id: `error-${i}` }, where(path) + message);
    if (target !== form) describe(target, link.id);
    link.addEventListener("click", (event) => {
      event.preventDefault();
      const folded = target.closest("details");
      if (folded) folded.open = true;
      target.focus();
      target.scrollIntoView({ block: "center" });
    });
    return el("li", {}, link);
  });
  const box = $("#errors");
  box.replaceChildren(el("p", {}, "Please fix these before downloading:"), el("ul", {}, ...links));
  box.hidden = false;
  box.focus();
}

// ---------- downloads ----------

const decode = (base64) => Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));

function save(bytes, type, name) {
  const url = URL.createObjectURL(new Blob([bytes], { type }));
  el("a", { href: url, download: name }).click();
  // Some browsers read the file after click() returns.
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}

function fontFaces() {
  return [["Regular", "normal", "normal"], ["Bold", "bold", "normal"],
          ["Italic", "normal", "italic"], ["BoldItalic", "bold", "italic"]]
    .map(([file, weight, style]) => `@font-face { font-family: Carlito; font-weight: ${weight}; font-style: ${style}; `
      + `src: url("${new URL(`fonts/Carlito-${file}.ttf`, location.href).href}") format("truetype"); }`)
    .join("\n");
}

async function printCv(html, stem) {
  const frame = $("#print-frame");
  const loaded = new Promise((resolve) => frame.addEventListener("load", resolve, { once: true }));
  // build.py escapes all text, so the only "</head>" is the real one.
  frame.srcdoc = html.replace("</head>", () => `<style>${fontFaces()}</style></head>`);
  await loaded;
  const page = frame.contentDocument;
  void page.body.offsetHeight; // lay the page out, so that the fonts it needs start loading
  await page.fonts.ready;
  const title = document.title;
  document.title = page.title = stem;
  try {
    frame.contentWindow.print();
  } finally {
    document.title = title;
  }
}

// What build.py is given. An emptied projects heading would otherwise get build.py's own.
function cvData() {
  const titles = state.section_titles;
  return JSON.stringify({ ...state, section_titles: { ...titles, projects: titles.projects?.trim() || "Projects" } });
}

async function download(format) {
  clearErrors();
  const data = cvData();
  const errors = JSON.parse(bridge.validate(data));
  if (errors.length) return showErrors(errors);
  const bytes = decode(bridge.make(data, format === "pdf" ? "html" : format));
  const name = bridge.filename(data, format);
  if (format === "pdf") await printCv(new TextDecoder().decode(bytes), name.slice(0, -".pdf".length));
  else save(bytes, MIME[format], name);
}

for (const format of ["pdf", "docx", "txt", "md"]) {
  $(`#dl-${format}`).addEventListener("click", async (event) => {
    const button = event.currentTarget;
    button.disabled = true; // a double-click must not open two print windows
    $("#status").textContent = "";
    try {
      await download(format);
    } catch (error) {
      console.error(error);
      $("#status").replaceChildren("Sorry, that file could not be made. Please try again.",
        kept(" Your details are still here, so you can also reload the page first."));
    } finally {
      button.disabled = false;
      if (document.activeElement === document.body) button.focus();
    }
  });
}

// ---------- other tabs ----------

// Another tab changed the draft. Show what it saved, so that this tab cannot overwrite it with old details.
function reloadDraft() {
  const focused = document.activeElement?.id;
  state = loadDraft();
  $("#print-frame").removeAttribute("srcdoc");
  clearErrors();
  render();
  if (focused) document.getElementById(focused)?.focus();
}

// If the draft cannot be saved, what is on screen is the only copy, so it stays.
const onlyOnScreen = () => document.body.classList.contains("no-draft");

window.addEventListener("storage", (event) => {
  if (event.key !== DRAFT_KEY && event.key !== null) return; // null: all storage was cleared
  if (!onlyOnScreen()) reloadDraft();
});

// A page restored from the back/forward cache may have missed that event.
window.addEventListener("pageshow", (event) => {
  if (event.persisted && !onlyOnScreen()) reloadDraft();
});

// ---------- clear and theme ----------

$("#clear").addEventListener("click", () => {
  if (!confirm("Clear everything you have typed? This cannot be undone.")) return;
  state = blankState();
  store(DRAFT_KEY, null);
  $("#print-frame").removeAttribute("srcdoc");
  clearErrors();
  form.querySelector("details").open = false;
  render();
  form.querySelector("input").focus();
});

function setTheme(theme) {
  document.documentElement.dataset.theme = theme;
  $("#theme").textContent = theme === "light" ? "Dark theme" : "Light theme";
}

$("#theme").addEventListener("click", () => {
  const theme = document.documentElement.dataset.theme === "light" ? "dark" : "light";
  setTheme(theme);
  store(THEME_KEY, theme);
});

// ---------- Python ----------

function addScript(src) {
  return new Promise((resolve, reject) => {
    document.head.append(el("script", { src, onload: resolve, onerror: () => reject(new Error(`cannot load ${src}`)) }));
  });
}

async function fetchFile(path) {
  const response = await fetch(path);
  if (!response.ok) throw new Error(`cannot load ${path}: ${response.status}`);
  return response;
}

async function startPython() {
  try {
    await addScript("pyodide/pyodide.js");
    const base = new URL("pyodide/", location.href).href;
    const python = await loadPyodide({ indexURL: base });
    const wheels = await (await fetchFile("pyodide/wheels.json")).json();
    await python.loadPackage(wheels.map((name) => base + name));
    for (const file of ["build.py", "bridge.py"]) {
      python.FS.writeFile(file, await (await fetchFile(file)).text());
    }
    // loadPackage only logs a failure, and build.py imports docx when first used.
    python.runPython("import docx, lxml, yaml");
    bridge = python.pyimport("bridge");
    for (const button of document.querySelectorAll("[id^='dl-']")) button.disabled = false;
    $("#status").textContent = "Ready.";
    document.body.dataset.ready = "true";
  } catch (error) {
    console.error(error);
    $("#status").replaceChildren("The download tool could not load. Check your connection and reload the page.",
      kept(" What you have typed is kept."));
  }
}

let theme = null;
try {
  theme = localStorage.getItem(THEME_KEY);
} catch { /* storage is blocked */ }
setTheme(theme === "light" ? "light" : "dark");
render();
setDraftFails(!store(PROBE_KEY, "1"));
store(PROBE_KEY, null);
startPython();
