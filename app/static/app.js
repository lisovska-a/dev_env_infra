"use strict";

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const views = new Set(["day", "week", "month", "notes"]);
const state = { view: views.has(location.hash.slice(1)) ? location.hash.slice(1) : "day", category: "all", search: "", anchor: null, tasks: [], notes: [], today: null };
let toastTimer;
let loadSequence = 0;
const parseDate = value => new Date(`${value}T12:00:00`);
const iso = day => `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}-${String(day.getDate()).padStart(2, "0")}`;
const addDays = (day, amount) => { const result = new Date(day); result.setDate(result.getDate() + amount); return result; };
const formatDate = (value, options = { month: "short", day: "numeric" }) => new Intl.DateTimeFormat("en-GB", options).format(parseDate(value));
const capitalize = value => value[0].toUpperCase() + value.slice(1);

function periodRange(view, anchor = state.anchor) {
  const day = parseDate(anchor);
  if (view === "week") {
    const start = addDays(day, -((day.getDay() + 6) % 7));
    return [iso(start), iso(addDays(start, 6))];
  }
  if (view === "month") return [iso(new Date(day.getFullYear(), day.getMonth(), 1, 12)), iso(new Date(day.getFullYear(), day.getMonth() + 1, 0, 12))];
  return [anchor, anchor];
}

function periodTasks(view = state.view) {
  const [start, end] = periodRange(view === "notes" ? "day" : view);
  return state.tasks.filter(task => task.due_date >= start && task.due_date <= end);
}

async function api(url, options = {}) {
  const response = await fetch(url, { ...options, credentials: "same-origin", headers: { "Content-Type": "application/json", ...options.headers } });
  const data = response.status === 204 ? null : await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || "That didn't save. Please try again.");
  return data;
}

async function loadWorkspace() {
  const sequence = ++loadSequence;
  try {
    const data = await api("/api/workspace");
    if (sequence !== loadSequence) return;
    state.tasks = data.tasks;
    state.notes = data.notes;
    state.today = data.today;
    state.anchor ||= data.today;
    $("#error-banner").hidden = true;
    render();
  } catch (error) {
    $("#error-banner").hidden = false;
    if (!state.anchor) $("#task-list").replaceChildren(emptyState("A little pause", "Your workspace will be here when the connection is back."));
    throw error;
  }
}

function toast(message) {
  clearTimeout(toastTimer);
  $("#toast").textContent = message;
  $("#toast").hidden = false;
  toastTimer = setTimeout(() => { $("#toast").hidden = true; }, 3500);
}

function emptyState(title, detail) {
  const element = document.createElement("div");
  element.className = "empty-state";
  element.innerHTML = '<svg class="icon" aria-hidden="true"><use href="#i-leaf"/></svg><strong></strong><span></span>';
  $("strong", element).textContent = title;
  $("span", element).textContent = detail;
  return element;
}

function changeView(view) {
  if (!views.has(view)) return;
  state.view = view;
  history.replaceState(null, "", `#${view}`);
  if (state.anchor) render();
}

function render() {
  const notesView = state.view === "notes";
  $("#planner-page").hidden = notesView;
  $("#notes-page").hidden = !notesView;
  const names = { day: "My day", week: "This week", month: "This month", notes: "My notes" };
  $("#breadcrumb").textContent = names[state.view];
  document.title = `${names[state.view]} · Daylight`;
  $("#display-date").textContent = formatDate(state.today, { weekday: "long", day: "numeric", month: "long", year: "numeric" }).toUpperCase();
  $$('[data-nav-view]').forEach(button => {
    const active = button.dataset.navView === state.view;
    button.classList.toggle("active", active);
    if (active) button.setAttribute("aria-current", "page"); else button.removeAttribute("aria-current");
  });
  $$('[data-view]').forEach(button => {
    const active = button.dataset.view === state.view;
    button.classList.toggle("selected", active);
    button.setAttribute("aria-pressed", String(active));
  });
  $$('[data-category]').forEach(button => {
    const active = button.dataset.category === state.category;
    button.classList.toggle("selected", active);
    button.setAttribute("aria-pressed", String(active));
  });
  for (const view of ["day", "week", "month"]) $("#count-" + view).textContent = periodTasks(view).filter(task => !task.completed).length;
  $("#count-notes").textContent = state.notes.length;
  const tasks = periodTasks(notesView ? "month" : state.view);
  $("#stat-active").textContent = tasks.filter(task => !task.completed).length;
  $("#stat-done").textContent = tasks.filter(task => task.completed).length;
  $("#stat-notes").textContent = state.notes.length;
  renderTasks();
  renderCalendar();
  renderNotes();
}

function renderTasks() {
  const [start, end] = periodRange(state.view === "notes" ? "day" : state.view);
  const names = { day: "My day", week: "A week of possibilities", month: "The bigger picture", notes: "My day" };
  $("#period-label").textContent = names[state.view];
  $("#period-detail").textContent = state.view === "month" ? formatDate(start, { month: "long", year: "numeric" }) : start === end ? formatDate(start) : `${formatDate(start)} – ${formatDate(end)}`;
  const tasks = periodTasks().filter(task => (state.category === "all" || task.category === state.category) && `${task.title} ${task.description}`.toLowerCase().includes(state.search));
  const order = { high: 0, medium: 1, low: 2 };
  tasks.sort((a, b) => a.due_date.localeCompare(b.due_date) || order[a.priority] - order[b.priority] || a.id - b.id);
  const pending = tasks.filter(task => !task.completed);
  const completed = tasks.filter(task => task.completed);
  $("#task-list").replaceChildren(...pending.map(taskCard));
  if (!pending.length) $("#task-list").append(emptyState(state.search || state.category !== "all" ? "A little too quiet?" : "A little room to breathe.", state.search || state.category !== "all" ? "Try a different search or category." : "Add a plan, or simply enjoy a lighter day."));
  $("#completed-list").replaceChildren(...completed.map(taskCard));
  $("#completed-section").hidden = completed.length === 0;
  $("#pending-count").textContent = pending.length;
  $("#completed-count").textContent = completed.length;
  const progress = tasks.length ? Math.round(completed.length / tasks.length * 100) : 0;
  $("#task-progress").value = progress;
  $("#progress-percent").textContent = `${progress}%`;
  $("#progress-caption").textContent = tasks.length ? `${completed.length} of ${tasks.length} little steps, done.` : "Your progress, at your pace";
}

function taskCard(task) {
  const row = $("#task-template").content.firstElementChild.cloneNode(true);
  row.classList.toggle("completed", task.completed);
  const checkbox = $("input", row);
  checkbox.checked = task.completed;
  checkbox.setAttribute("aria-label", `${task.completed ? "Reopen" : "Complete"} ${task.title}`);
  checkbox.addEventListener("change", async () => {
    checkbox.disabled = true;
    try {
      await api(`/api/tasks/${task.id}`, { method: "PATCH", body: JSON.stringify({ completed: checkbox.checked }) });
      await loadWorkspace();
      toast(checkbox.checked ? "One little step, done. Nicely done." : "Task added back to your plans.");
    } catch (error) { checkbox.checked = task.completed; checkbox.disabled = false; toast(error.message); }
  });
  $(".task-title", row).textContent = task.title;
  $(".task-title", row).addEventListener("click", () => openTask(task));
  $(".task-description", row).textContent = task.description;
  $(".task-description", row).hidden = !task.description;
  $(".task-category", row).textContent = capitalize(task.category);
  $(".task-category", row).classList.add(task.category);
  const due = $(".task-date", row);
  due.textContent = task.due_date === state.today ? "Today" : formatDate(task.due_date);
  due.classList.toggle("overdue", task.due_date < state.today && !task.completed);
  $(".priority-badge", row).textContent = `${task.priority === "high" ? "↗ " : ""}${capitalize(task.priority)}`;
  $(".priority-badge", row).classList.add(task.priority);
  $(".task-edit", row).addEventListener("click", () => openTask(task));
  $(".task-delete", row).addEventListener("click", () => removeItem("tasks", task.id, "Remove this task from your plans?"));
  return row;
}

function renderCalendar() {
  const anchor = parseDate(state.anchor);
  const first = new Date(anchor.getFullYear(), anchor.getMonth(), 1, 12);
  $("#calendar-title").textContent = formatDate(iso(first), { month: "long", year: "numeric" });
  const start = addDays(first, -((first.getDay() + 6) % 7));
  const days = [];
  for (let offset = 0; offset < 42; offset++) {
    const day = addDays(start, offset);
    const value = iso(day);
    const count = state.tasks.filter(task => task.due_date === value).length;
    const button = document.createElement("button");
    button.className = "calendar-day";
    button.textContent = day.getDate();
    button.classList.toggle("outside", day.getMonth() !== anchor.getMonth());
    button.classList.toggle("selected", value === state.anchor);
    button.classList.toggle("is-today", value === state.today);
    button.dataset.hasTasks = String(count > 0);
    button.setAttribute("aria-label", `${formatDate(value, { weekday: "long", day: "numeric", month: "long" })}, ${count} tasks`);
    button.setAttribute("aria-pressed", String(value === state.anchor));
    button.addEventListener("click", () => { state.anchor = value; changeView("day"); });
    days.push(button);
  }
  $("#calendar-days").replaceChildren(...days);
}

function renderNotes() {
  const notes = state.notes.filter(note => `${note.title} ${note.body}`.toLowerCase().includes(state.search));
  $("#aside-notes").replaceChildren(...notes.slice(0, 2).map(noteCard));
  $("#notes-grid").replaceChildren(...notes.map(noteCard));
  if (!notes.length) {
    $("#aside-notes").append(emptyState("A blank page, just for you.", "Add a little thought to keep."));
    $("#notes-grid").append(emptyState("Room for a new thought.", state.search ? "Try a different search." : "Your ideas can land right here."));
  }
}

function noteCard(note) {
  const card = $("#note-template").content.firstElementChild.cloneNode(true);
  card.classList.add(note.color);
  $("h3", card).textContent = note.title;
  $("p", card).textContent = note.body;
  $(".note-open", card).setAttribute("aria-label", `Edit note: ${note.title}`);
  $(".note-open", card).addEventListener("click", () => openNote(note));
  $(".note-footer > span", card).textContent = `Kept ${new Intl.DateTimeFormat("en-GB", { month: "short", day: "numeric" }).format(new Date(note.updated_at))}`;
  $(".note-delete", card).addEventListener("click", () => removeItem("notes", note.id, "Remove this note from your workspace?"));
  return card;
}

function openTask(task = {}) {
  const form = $("#task-form");
  form.reset();
  form.elements.id.value = task.id || "";
  for (const field of ["title", "description", "category", "priority"]) if (task[field]) form.elements[field].value = task[field];
  form.elements.due_date.value = task.due_date || state.anchor || iso(new Date());
  $("#task-dialog-title").textContent = task.id ? "A little change of plan." : "One thing at a time.";
  $(".form-error", form).hidden = true;
  $("#task-dialog").showModal();
}

function openNote(note = {}) {
  const form = $("#note-form");
  form.reset();
  form.elements.id.value = note.id || "";
  for (const field of ["title", "body", "color"]) if (note[field]) form.elements[field].value = note[field];
  $(".form-error", form).hidden = true;
  $("#note-dialog").showModal();
}

async function saveForm(event, kind, fields) {
  event.preventDefault();
  const form = event.currentTarget;
  const button = $('[type="submit"]', form);
  if (button.disabled) return;
  const original = button.innerHTML;
  button.disabled = true;
  button.textContent = "Saving…";
  $(".form-error", form).hidden = true;
  const data = new FormData(form);
  const values = Object.fromEntries(fields.map(field => [field, data.get(field)]));
  try {
    const id = data.get("id");
    await api(`/api/${kind}${id ? `/${id}` : ""}`, { method: id ? "PATCH" : "POST", body: JSON.stringify(values) });
    form.closest("dialog").close();
    await loadWorkspace();
    toast(kind === "notes" ? "A little thought, safely kept." : "A little plan, made.");
  } catch (error) {
    $(".form-error", form).textContent = error.message;
    $(".form-error", form).hidden = false;
    if (!form.closest("dialog").open) toast(error.message);
  } finally { button.disabled = false; button.innerHTML = original; }
}

async function removeItem(kind, id, message) {
  if (!window.confirm(message)) return;
  try {
    await api(`/api/${kind}/${id}`, { method: "DELETE" });
    await loadWorkspace();
    toast(kind === "notes" ? "Note removed." : "A little more space in your plans.");
  } catch (error) { toast(error.message); }
}

$$('[data-nav-view]').forEach(button => button.addEventListener("click", () => changeView(button.dataset.navView)));
$$('[data-view]').forEach(button => button.addEventListener("click", () => changeView(button.dataset.view)));
$$('[data-category]').forEach(button => button.addEventListener("click", () => { state.category = button.dataset.category; if (state.anchor) render(); }));
$("#add-task").addEventListener("click", () => openTask());
$("#add-note").addEventListener("click", () => openNote());
$("#add-note-page").addEventListener("click", () => openNote());
$("#show-notes").addEventListener("click", () => changeView("notes"));
$("#task-form").addEventListener("submit", event => saveForm(event, "tasks", ["title", "description", "due_date", "category", "priority"]));
$("#note-form").addEventListener("submit", event => saveForm(event, "notes", ["title", "body", "color"]));
$$('[data-close]').forEach(button => button.addEventListener("click", () => document.getElementById(button.dataset.close).close()));
$$('dialog').forEach(dialog => dialog.addEventListener("click", event => {
  const bounds = dialog.getBoundingClientRect();
  if (event.target === dialog && (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom)) dialog.close();
}));
$("#search").addEventListener("input", event => { state.search = event.target.value.trim().toLowerCase(); if (state.anchor) render(); });
$("#retry").addEventListener("click", () => loadWorkspace().catch(error => toast(error.message)));
$("#date-today").addEventListener("click", () => { state.anchor = state.today; render(); });
for (const [id, amount] of [["date-prev", -1], ["date-next", 1]]) document.getElementById(id).addEventListener("click", () => {
  if (!state.anchor) return;
  const day = parseDate(state.anchor);
  if (state.view === "month") { day.setDate(1); day.setMonth(day.getMonth() + amount); }
  else day.setDate(day.getDate() + amount * (state.view === "week" ? 7 : 1));
  state.anchor = iso(day);
  render();
});
$("#quick-add").addEventListener("submit", async event => {
  event.preventDefault();
  const input = event.currentTarget.elements.title;
  const title = input.value.trim();
  if (!title || input.disabled) return;
  input.disabled = true;
  try {
    await api("/api/tasks", { method: "POST", body: JSON.stringify({ title, due_date: state.anchor || iso(new Date()), category: state.category === "all" ? "work" : state.category }) });
    input.value = "";
    await loadWorkspace();
    toast("A little plan, made.");
  } catch (error) { toast(error.message); }
  finally { input.disabled = false; input.focus(); }
});
document.addEventListener("keydown", event => {
  if (event.key === "/" && !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName) && !$("dialog[open]")) { event.preventDefault(); $("#search").focus(); }
});
loadWorkspace().catch(() => {});
