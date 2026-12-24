"use strict";

const DRAFT_KEY = "cv-web-form:draft";
const THEME_KEY = "cv-web-form:theme";
const PROBE_KEY = "cv-web-form:probe";

const BUILD_PROJECTS_HEADING = "Open Source & Homelab";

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
  yaml: "application/yaml;charset=utf-8",
};

const FILE_LIMIT = 1_000_000; // bytes, as in bridge.py, which gives the message
const PDF_LIMIT = 5_000_000; // likewise
const UNREADABLE = "This file could not be read. It may be damaged, or not a saved CV.";
const UNREADABLE_PDF = "This file could not be read as a PDF. The form is unchanged.";
const NO_EXAMPLE = "The example could not load. Check your connection and try again.";
const BAD_DEFAULT = "The default variant in this file cannot be used."; // as bridge.py words it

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

// A saved file can hold empty values and numbers under keys the form does not know.
const hasText = (value) => (typeof value === "string" ? value.trim() !== ""
  : Object.values(value ?? {}).some(hasText));

const isGroup = (value) => Boolean(value) && typeof value === "object" && !Array.isArray(value);

// Returns `value` in the shape, with anything missing left blank (an older release saved less).
// Keys the shape does not have are kept, so that a saved file gets them back. Throws if something is there but of the wrong type.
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
  return { ...value, ...Object.fromEntries(Object.entries(shape).map(([k, v]) => [k, conform(v, value[k])])) };
}

// A draft or an opened file as the form holds it.
function toState(saved) {
  const state = conform(SHAPE, { ...blankState(), ...saved });
  const titles = { ...blankState().section_titles, ...state.section_titles }; // for one saved without them
  for (const [key] of HEADINGS) {
    if (typeof titles[key] !== "string") delete titles[key];
  }
  state.section_titles = titles;
  return state;
}

function loadDraft() {
  try {
    const saved = JSON.parse(localStorage.getItem(DRAFT_KEY));
    return isGroup(saved) ? toState(saved) : blankState();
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

function saveDraft() {
  setDraftFails(!store(DRAFT_KEY, JSON.stringify(state)));
  changed();
}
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
      el("p", { className: "hint" }, "You can change the heading of this section on your CV under More options."),
      ...cards("projects")),
    section("education-section", "Education",
      field("education", "Education and qualifications", { required: true, rows: 4, kind: "lines", hint: "One on each line." })),
    section("volunteering", "Volunteering", ...cards("volunteering")),
    section("languages-section", "Languages",
      field("languages", "Languages you speak", { hint: "For example English (native), French (conversational)." })),
    el("details", { id: "s-section_titles", open: moreOpen },
      el("summary", {}, "More options"),
      field("clearance", "Security clearance", { hint: "Shown in bold under your contact details. After a level such as SC or DV, \"Cleared\" is added for you. Leave it empty if you have none." }),
      el("fieldset", {},
        el("legend", {}, "Section headings"),
        el("p", { className: "hint" }, "Leave a box empty to keep the usual heading."),
        ...HEADINGS.map(([key, title]) => field(`section_titles.${key}`, `Heading for ${key}`, { placeholder: title })))),
  );
  changed();
}

// What follows from the form's content, once Python is there to work it out.
function changed() {
  if (!bridge) return;
  showNotes();
  clearTimeout(previewTimer);
  previewTimer = setTimeout(showPreview, PREVIEW_DELAY_MS);
}

// What the downloads change from what the form shows.
function showNotes() {
  let notes = [];
  try {
    notes = JSON.parse(bridge.notes(cvData()));
  } catch (error) {
    console.error(error);
  }
  const box = $("#notes");
  const text = notes.join(" ");
  if (box.textContent !== text) box.textContent = text; // unchanged text is not announced again
  box.hidden = !text;
}

// ---------- tags and variants ----------

// A job's bullets while its box is being edited: as they were before, and which of those
// each line now stands for.
const bulletEdits = new WeakMap();

// The lines of a job as bullets. One keeps its tags and other keys when its text is unchanged,
// or, with the number of lines unchanged, by its position. Both are judged against the last
// keystroke and against the start of the edit, so that undoing a step brings the tags back.
function rebullet(job, lines) {
  const { base, from } = bulletEdits.get(job) ?? { base: job.bullets, from: job.bullets };
  const now = job.bullets;
  const found = [];
  const free = new Set(base);
  const match = (candidate) => lines.forEach((text, i) => {
    const origin = found[i] ? undefined : candidate(text, i);
    if (free.delete(origin)) found[i] = origin;
  });
  match((text, i) => (base[i]?.text === text ? base[i] : undefined));
  match((text) => [...free].find((b) => b.text === text));
  match((text) => from[now.findIndex((b, j) => b.text === text && free.has(from[j]))]);
  if (lines.length === now.length) match((_, i) => from[i]);
  if (lines.length === base.length) match((_, i) => base[i]);
  bulletEdits.set(job, { base, from: lines.map((_, i) => found[i]) });
  return lines.map((text, i) => ({ ...found[i], text }));
}

// A group being renamed, against the name the variants still know it by.
const namedInVariants = new Map();

const skillOrders = () => Object.values(state.variants ?? {}).filter((v) => Array.isArray(v?.skill_order));
const knownAs = (group) => (namedInVariants.get(group) ?? group.group).trim();
const othersKnownAs = (name, group) => state.skills.some((g) => g !== group && knownAs(g) === name);

// Gives the variants the new names. An empty name, or one that would mix up two groups'
// places in the variants, waits. All at once, so that two groups can swap names.
function renameGroups() {
  const ready = new Set(state.skills.filter((group) => {
    const name = group.group.trim();
    return namedInVariants.has(group) && name && !state.skills.some((g) => g !== group && g.group.trim() === name);
  }));
  const taken = (group) => state.skills.some((g) => !ready.has(g) && knownAs(g) === group.group.trim());
  for (let blocked; (blocked = [...ready].find(taken));) ready.delete(blocked);

  const names = new Map([...ready]
    .filter((group) => !othersKnownAs(knownAs(group), group))
    .map((group) => [knownAs(group), group.group.trim()]));
  for (const variant of skillOrders()) {
    variant.skill_order = variant.skill_order.map((n) => names.get(n) ?? n);
  }
  for (const group of ready) namedInVariants.delete(group);
}

function removeGroup(index) {
  const [group] = state.skills.splice(index, 1);
  const name = knownAs(group);
  namedInVariants.delete(group);
  if (!othersKnownAs(name)) {
    for (const variant of skillOrders()) {
      variant.skill_order = variant.skill_order.filter((n) => n !== name);
    }
  }
  renameGroups(); // the name one was waiting for may now be free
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
  if (kind === "bullets") value = rebullet(parent, value);
  if (path.startsWith("skills.") && key === "group" && !namedInVariants.has(parent)) {
    namedInVariants.set(parent, parent.group);
  }
  parent[key] = value;
  unmark(event.target);
  const section = event.target.closest("[data-missing]");
  if (section) {
    section.removeAttribute("data-missing");
    unmark(section);
  }
  saveDraft();
});

// The end of an edit. The variants follow a group's new name now, not letter by letter.
form.addEventListener("change", (event) => {
  const { field: path = "", kind } = event.target.dataset;
  if (kind === "bullets") bulletEdits.delete(at(path.slice(0, -".bullets".length)));
  if (!/^skills\.\d+\.group$/.test(path)) return;
  renameGroups();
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
  else if (action === "remove" && name === "skills") removeGroup(index);
  else if (action === "remove") items.splice(index, 1);
  else [items[index], items[other]] = [items[other], items[index]];

  // The red marks outlast the form being redrawn, apart from on a card that was only just added.
  const marked = form.querySelector("[data-missing], [aria-invalid]");
  clearErrors();
  render();
  saveDraft();
  if (marked) {
    const added = add ? `${LISTS[name].path}.${items.length - 1}.` : null;
    for (const { path } of JSON.parse(bridge.validate(cvData()))) {
      if (!added || !path.startsWith(added)) markMissing(path);
    }
  }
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
  for (const node of form.querySelectorAll("[data-missing]")) node.removeAttribute("data-missing");
}

// Turns red what an error is about, and returns where to take the reader for it. An error about a
// whole list, such as no skills at all, marks its section and the required boxes of its first card.
function markMissing(path) {
  const input = document.getElementById(idFor("f", path));
  if (input) {
    input.setAttribute("aria-invalid", "true");
    return input;
  }
  const section = document.getElementById(idFor("s", path));
  if (!section) return form;
  section.setAttribute("data-missing", "");
  for (const node of section.querySelectorAll(`[data-field^="${path}.0."][aria-required="true"]`)) {
    node.setAttribute("aria-invalid", "true");
  }
  return section;
}

// "Job 2: " for a problem in the second job, so that repeated messages can be told apart.
function where(path) {
  const list = Object.values(LISTS).find((l) => path.startsWith(`${l.path}.`));
  return list ? `${list.title} ${Number(path.slice(list.path.length + 1).split(".")[0]) + 1}: ` : "";
}

function showErrors(errors, doing) {
  const links = errors.map(({ path, message }, i) => {
    const target = markMissing(path);
    const link = el("a", { href: `#${target.id}`, id: `error-${i}` }, where(path) + message);
    if (target !== form) describe(target, link.id);
    if (target.hasAttribute("data-missing")) {
      for (const node of target.querySelectorAll("[aria-invalid]")) describe(node, link.id);
    }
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
  box.replaceChildren(el("p", {}, `Please fix these before ${doing}:`), el("ul", {}, ...links));
  box.hidden = false;
  box.focus();
}

// ---------- preview ----------

// The paper on screen: build.py's @page margins only take effect in print, so they are padding here.
const MARGIN_Y_IN = 0.62;
const PAGE_GAP = 24; // px between two pages in the preview
const PAPER_CSS = `html { background: #fff; } body { width: 210mm; padding: ${MARGIN_Y_IN}in 0.7in; }
.page-gap, .page-cut, .page-over { position: absolute; left: 0; width: 210mm; pointer-events: none; }
.page-gap { height: ${PAGE_GAP}px; background: #6b7078; color: #fff; text-align: center;
  font: bold 14px/${PAGE_GAP}px system-ui, sans-serif; }
.page-cut { border-top: 2px dashed #6b7078; }
.page-over { background: rgba(200, 16, 46, 0.14); }`;
const PX_PER_MM = 96 / 25.4;
const PAGE = { width: 210 * PX_PER_MM, height: 297 * PX_PER_MM, margin: MARGIN_Y_IN * 96 };
const LINE_PX = 10.5 * 1.2 * 96 / 72; // one line of body text, as build.py sets it
let linesOver = 0; // how much of the CV is past page two
const PREVIEW_DELAY_MS = 300; // after the last keystroke

const previewFrame = $("#preview-frame");
let previewTimer = 0;

// Lays the CV out in pages, much as printing does: a bullet or a job's heading is not split, a
// paragraph is split between its lines, and a heading stays with what follows it. An estimate, as the printing browser has the last word.
function paginate() {
  const page = previewFrame.contentDocument;
  const body = page.body;
  for (const node of body.querySelectorAll(".page-space, .page-gap, .page-cut, .page-over")) node.remove();
  body.style.minHeight = "";
  linesOver = 0;
  const units = [...body.children].flatMap((node) =>
    (node.tagName === "UL" && node.children.length ? [...node.children] : [node])); // a job may have no bullets
  const content = PAGE.height - 2 * PAGE.margin;
  const add = (parent, before, className, top, height, text = "") => {
    const node = page.createElement("div");
    node.className = className;
    node.setAttribute("aria-hidden", "true");
    node.textContent = text;
    if (top !== null) node.style.top = `${top}px`;
    if (height !== null) node.style.height = `${height}px`;
    parent.insertBefore(node, before);
  };

  let number = 1;
  let end = PAGE.margin + content; // where the text of this page must stop
  let overFrom = null; // the top of page three
  let lastBottom = 0;
  for (let i = 0; i < units.length;) {
    const group = [units[i++]];
    while (i < units.length && group.at(-1).matches("h2, .role, .meta")) group.push(units[i++]);
    const first = group[0];
    const top = first.getBoundingClientRect().top;
    let bottom = group.at(-1).getBoundingClientRect().bottom;
    // Where a paragraph can be split, leaving two lines or more on each side.
    const last = group.at(-1);
    let cut = null;
    if (bottom > end && last.matches("p:not([class])")) {
      const start = last.getBoundingClientRect().top;
      const line = parseFloat(page.defaultView.getComputedStyle(last).lineHeight) || LINE_PX;
      const fit = Math.min(Math.floor((end - start) / line), Math.round((bottom - start) / line) - 2);
      if (fit >= 2) cut = start + fit * line;
    }
    if (cut !== null) {
      number += 1;
      add(body, null, "page-cut", cut, null);
      if (number === 3) overFrom = cut;
      end = cut + content;
    } else if (bottom > end && bottom - top <= content) {
      number += 1;
      const gap = end + PAGE.margin;
      const next = gap + PAGE_GAP + PAGE.margin;
      add(first.parentNode, first, "page-space", null, next - top);
      add(body, null, "page-gap", gap, null, `Page ${number}`);
      if (number === 3) overFrom = gap + PAGE_GAP;
      end = next + content;
      bottom = group.at(-1).getBoundingClientRect().bottom;
    }
    while (bottom > end) { // taller than a page, so it is split
      number += 1;
      add(body, null, "page-cut", end, null);
      if (number === 3) overFrom = end;
      end += content;
    }
    lastBottom = bottom;
  }

  const height = end + PAGE.margin;
  body.style.minHeight = `${height}px`;
  if (overFrom === null) return;
  add(body, null, "page-over", overFrom, height - overFrom);
  const lastPageUsed = lastBottom - (end - content);
  linesOver = Math.max(1, Math.ceil(((number - 3) * content + lastPageUsed) / LINE_PX));
}

// Scales the paper to the width there is, and says how much is past two pages.
function fitPreview() {
  const sheet = $("#sheet");
  const body = previewFrame.contentDocument.querySelector("#paper") && previewFrame.contentDocument.body;
  const laidOut = body ? body.offsetHeight : 0;
  const height = Math.max(laidOut, PAGE.height);
  const scale = Math.min(1, sheet.clientWidth / PAGE.width);
  previewFrame.style.height = `${height}px`;
  previewFrame.style.transform = `scale(${scale})`;
  sheet.style.height = `${height * scale}px`;

  const warning = $("#long-warning");
  const title = linesOver ? `Too long: cut about ${linesOver} ${linesOver === 1 ? "line" : "lines"}` : "";
  const why = linesOver ? "A CV should be two pages at most. The part shaded red is over." : "";
  // Unchanged text is left alone, so that it is not announced again.
  if ((warning.firstElementChild?.textContent ?? "") !== title) {
    warning.replaceChildren(...(title ? [el("strong", {}, title), why] : []));
  }
  warning.hidden = !linesOver;
}

async function settlePreview() {
  const page = previewFrame.contentDocument;
  if (!page.querySelector("#paper")) return;
  // A link clicked here would load another page into the frame.
  for (const link of page.querySelectorAll("a[href]")) link.removeAttribute("href");
  void page.body.offsetHeight; // lay the page out, so that the fonts it needs start loading
  await page.fonts.ready;
  paginate();
  fitPreview();
}

function showPreview() {
  let html;
  try {
    html = bridge.preview(cvData());
  } catch (error) {
    console.error(error);
    return;
  }
  const page = previewFrame.contentDocument;
  if (!page.querySelector("#paper")) {
    // The frame's source holds the styles only: a CV in it would still be there after "Clear everything".
    const empty = html.replace(/<title>[\s\S]*<\/title>/, "").replace(/<body>[\s\S]*<\/body>/, "<body></body>");
    previewFrame.srcdoc = withStyle(empty, ' id="paper"', `${fontFaces()} ${PAPER_CSS}`);
    return; // its load event fills it
  }
  // Only the body changes, so that the paper does not blink on each pause in typing.
  page.body.replaceWith(page.adoptNode(new DOMParser().parseFromString(html, "text/html").body));
  settlePreview();
}

previewFrame.addEventListener("load", () => {
  if (previewFrame.contentDocument.querySelector("#paper")) showPreview();
});
window.addEventListener("resize", fitPreview);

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

const withStyle = (html, attributes, css) =>
  // build.py escapes all text, so the only "</head>" is the real one.
  html.replace("</head>", () => `<style${attributes}>${css}</style></head>`);

async function printCv(html, stem) {
  const frame = $("#print-frame");
  const loaded = new Promise((resolve) => frame.addEventListener("load", resolve, { once: true }));
  frame.srcdoc = withStyle(html, "", fontFaces());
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
  if (errors.length) return showErrors(errors, format === "yaml" ? "saving" : "downloading");
  const name = bridge.filename(data, format);
  if (format === "yaml") return save(bridge.save_yaml(data), MIME.yaml, name);
  const bytes = decode(bridge.make(data, format === "pdf" ? "html" : format));
  if (format === "pdf") await printCv(new TextDecoder().decode(bytes), name.slice(0, -".pdf".length));
  else save(bytes, MIME[format], name);
}

for (const [id, format] of [["dl-pdf", "pdf"], ["dl-docx", "docx"], ["dl-txt", "txt"], ["dl-md", "md"], ["save", "yaml"]]) {
  $(`#${id}`).addEventListener("click", async (event) => {
    const button = event.currentTarget;
    button.disabled = true; // a double-click must not open two print windows
    $("#status").textContent = "";
    try {
      await download(format);
    } catch (error) {
      if (String(error.message).includes(BAD_DEFAULT)) {
        console.warn(error); // the file's fault, and trying again will not help
        $("#status").textContent = BAD_DEFAULT;
      } else {
        console.error(error);
        $("#status").replaceChildren("Sorry, that file could not be made. Please try again.",
          kept(" Your details are still here, so you can also reload the page first."));
      }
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
  namedInVariants.clear();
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

// ---------- start again and open ----------

// Puts another CV, or a blank one, in the form.
function replaceForm(next) {
  state = next;
  namedInVariants.clear();
  $("#print-frame").removeAttribute("srcdoc");
  $("#open-message").textContent = "";
  clearErrors();
  form.querySelector("details").open = false;
  render();
}

function startBlank() {
  replaceForm(blankState());
  store(DRAFT_KEY, null);
  form.querySelector("input").focus();
}

// Whether there is anything to lose. The heading a blank form starts with is not.
function typed() {
  const titles = { ...state.section_titles };
  if (titles.projects === blankState().section_titles.projects) delete titles.projects;
  return hasText({ ...state, section_titles: titles });
}

const mayReplace = () => !typed() || confirm("Replace what is in the form? This cannot be undone.");

$("#clear").addEventListener("click", () => {
  if (confirm("Clear everything you have typed? This cannot be undone.")) startBlank();
});

$("#blank").addEventListener("click", () => {
  if (mayReplace()) startBlank();
});

function parseYaml(text) {
  const result = JSON.parse(bridge.open_yaml(text));
  // Without a heading of its own, a file's projects are headed as the command line heads them.
  if (result.data) result.data.section_titles = { projects: BUILD_PROJECTS_HEADING, ...result.data.section_titles };
  return result;
}

const parseLinkedIn = (bytes) => JSON.parse(bridge.open_linkedin(bytes));

// Fills the form from a file that `read` returns. A file that cannot be read changes nothing.
async function openSaved(read, done, failed, parse = parseYaml) {
  const buttons = [$("#example"), $("#open"), $("#linkedin")];
  const message = $("#open-message");
  for (const button of buttons) button.disabled = true;
  message.textContent = "";
  try {
    const { data, error } = parse(await read());
    if (error) {
      message.textContent = error;
      return;
    }
    const next = toState(data);
    if (!mayReplace()) return;
    replaceForm(next);
    saveDraft();
    message.textContent = done;
    return true;
  } catch (error) {
    console.warn(error); // not a fault in the page: a file that is not UTF-8 text, or no connection
    message.textContent = failed;
  } finally {
    for (const button of buttons) button.disabled = false;
  }
}

$("#example").addEventListener("click", () => openSaved(
  async () => (await fetchFile("example.yaml")).text(), "The example is in the form. It is made up.", NO_EXAMPLE));

$("#open").addEventListener("click", () => $("#file").click());

$("#file").addEventListener("change", (event) => {
  const file = event.target.files[0];
  event.target.value = ""; // so that the same file can be chosen again
  if (!file) return;
  openSaved(async () => {
    // One byte over the limit is enough to be refused, however big the file is.
    const bytes = await file.slice(0, FILE_LIMIT + 1).arrayBuffer();
    return new TextDecoder("utf-8", { fatal: file.size <= FILE_LIMIT }).decode(bytes);
  }, "Your saved file is in the form.", UNREADABLE);
});

$("#linkedin").addEventListener("click", () => $("#linkedin-file").click());

$("#linkedin-file").addEventListener("change", async (event) => {
  const file = event.target.files[0];
  event.target.value = "";
  if (!file) return;
  const filled = await openSaved(async () => new Uint8Array(await file.slice(0, PDF_LIMIT + 1).arrayBuffer()),
    "Your LinkedIn profile is in the form. Check every field. The PDF holds only your top skills, " +
    "so add the others. Any box in red still needs filling in.",
    UNREADABLE_PDF, parseLinkedIn);
  if (filled) for (const { path } of JSON.parse(bridge.validate(cvData()))) markMissing(path);
});

// ---------- theme ----------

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
    for (const file of ["build.py", "linkedin.py", "bridge.py"]) {
      python.FS.writeFile(file, await (await fetchFile(file)).text());
    }
    // loadPackage only logs a failure, and build.py imports docx when first used.
    python.runPython("import docx, lxml, pypdf, yaml");
    bridge = python.pyimport("bridge");
    for (const button of document.querySelectorAll(".needs-python")) button.disabled = false;
    changed();
    $("#loading").hidden = true;
    $("#status").textContent = "Ready.";
    document.body.dataset.ready = "true";
  } catch (error) {
    console.error(error);
    $("#loading").classList.add("failed");
    // Said by the first buttons it stops, and again by the downloads.
    for (const place of [$("#loading"), $("#status")]) {
      place.replaceChildren("The part that opens and downloads files could not load. Check your connection and reload the page.",
        kept(" What you have typed is kept."));
    }
  }
}

let theme = null;
try {
  theme = localStorage.getItem(THEME_KEY);
} catch { /* storage is blocked */ }
setTheme(theme === "light" ? "light" : "dark");
render();
fitPreview();
setDraftFails(!store(PROBE_KEY, "1"));
store(PROBE_KEY, null);
$("#loading").hidden = false;
startPython();
