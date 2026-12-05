
const form = document.querySelector(".reference-filters");
const query = document.getElementById("guideline-query");
const scope = document.getElementById("guideline-scope");
const results = document.getElementById("guideline-results");
const status = document.getElementById("reference-status");
const pagination = document.querySelector(".reference-pagination");
const chapters = document.getElementById("icd-chapters");
const chapterResults = document.getElementById("icd-results");
const pageSize = 25;
const ageLabels = {1:"Взрослые", 2:"Дети", 3:"Взрослые и дети"};
let operation = 0;
let offset = 0;
let browseQuery = "";
let browseScope = "active";
let lastSnapshot;

function element(tag, text = "", className = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = className;
  return node;
}

function link(text, href) {
  const anchor = element("a", text);
  anchor.href = href;
  return anchor;
}

function row(item) {
  const block = element("article", "", "reference-item");
  const heading = element("h2", item.title);
  const added = new Date(item.published.slice(0, 10) + "T12:00:00");
  const date = Number.isNaN(added.getTime()) ? item.published : added.toLocaleDateString("ru-RU");
  const meta = [item.revision, date, ageLabels[item.age], item.status === 4 ? "Архивная редакция" : null];
  block.append(heading, element("p", meta.filter(Boolean).join(" · "), "notes"));
  if (item.analysis_coverage) block.append(element("p", "Автопроверка доступна по отдельным тезисам", "notes"));
  const actions = element("div", "", "reference-links");
  const revision = encodeURIComponent(item.revision);
  if (item.offline) actions.append(link("Читать в ВЕРДИКТе", "/guidelines/" + revision));
  else if (!item.offline_pdf) actions.append(element("span", "Локальный документ пока недоступен", "notes"));
  if (item.offline_pdf) actions.append(link("PDF", "/api/v1/reference/guidelines/" + revision + "/pdf"));
  actions.append(link("На сайте Минздрава", "https://cr.minzdrav.gov.ru/view-cr/" + revision));
  block.append(actions);
  if (item.icd10.length) {
    const details = element("details");
    details.append(element("summary", "Коды МКБ-10"), element("p", item.icd10.join(", ")));
    block.append(details);
  }
  return block;
}

async function search(nextOffset = 0, focus = false) {
  const current = ++operation;
  status.textContent = "Ищем рекомендации…";
  results.hidden = true;
  pagination.hidden = true;
  const params = new URLSearchParams({query:browseQuery, scope:browseScope, offset:nextOffset, limit:pageSize});
  try {
    const response = await fetch("/api/v1/reference/guidelines?" + params);
    if (!response.ok) throw new Error();
    const data = await response.json();
    if (current !== operation) return;
    offset = nextOffset;
    results.replaceChildren(...data.items.map(row));
    status.textContent = data.total ? "Найдено редакций: " + data.total : "По этому запросу рекомендации не найдены.";
    results.hidden = !data.items.length;
    pagination.hidden = data.total <= pageSize;
    document.getElementById("reference-page").textContent =
      "Страница " + (offset / pageSize + 1) + " из " + Math.ceil(data.total / pageSize);
    document.getElementById("reference-prev").disabled = offset === 0;
    document.getElementById("reference-next").disabled = offset + pageSize >= data.total;
  } catch {
    if (current !== operation) return;
    status.textContent = "Не удалось открыть список. Повторите поиск.";
  }
  if (focus) {
    status.tabIndex = -1;
    status.focus();
  }
}

async function readSummary() {
  const target = document.getElementById("reference-summary");
  try {
    const response = await fetch("/api/v1/reference/summary");
    if (!response.ok) throw new Error();
    const data = await response.json();
    const snapshot = [data.updated_at, data.active_texts, data.archive_texts, data.active_pdfs, data.archive_pdfs].join("|");
    if (lastSnapshot !== undefined && lastSnapshot !== snapshot) {
      search();
      delete chapterResults.dataset.loaded;
      if (chapters.open) loadCodes(chapterResults);
    }
    lastSnapshot = snapshot;
    const sync = data.sync;
    const phases = {index:"Проверяем список КР и МКБ-10.", documents:"Загружаем тексты КР.",
      original_pdfs:"Загружаем PDF.", publishing:"Сохраняем обновление.", ready:"Обновление завершено.",
      partial_pdf:"Тексты КР загружены.",
      failed:"Обновление прервано. Сервис повторит попытку."};
    const progress = sync?.total ? " Обработано " + sync.done + " из " + sync.total + "." : "";
    const completeAt = data.last_complete_at || (sync?.phase === "ready" ? sync.at : null);
    const success = completeAt ? " Последняя полная загрузка: " + new Date(completeAt).toLocaleString("ru-RU") + "." : "";
    const message = sync ? " " + phases[sync.phase] + progress + " Последняя попытка: " +
      new Date(sync.at).toLocaleString("ru-RU") + "." : "";
    if (!data.updated_at) {
      target.textContent = "Локальный справочник пока не загружен." + message;
      return;
    }
    const unavailable = Object.keys(JSON.parse(data.unavailable_pdfs_json || "{}"));
    const missing = unavailable.length ? " Оригинал PDF недоступен в Рубрикаторе для редакций " +
      unavailable.join(", ") + ". Откройте локальный текст КР." : "";
    const published = data.active + data.archive;
    const texts = data.active_texts + data.archive_texts;
    const pdfs = data.active_pdfs + data.archive_pdfs;
    target.textContent = "Действующие редакции — " + data.active + ", архивные — " + data.archive +
      ". Офлайн-текст: " + texts + " из " + published + ". PDF: " + pdfs + " из " + published + ". Список от " +
      new Date(data.updated_at).toLocaleString("ru-RU") + "." + success + message + missing;
  } catch {
    target.textContent = "Состояние локального справочника недоступно.";
  }
}

function applySearch(updateUrl = true) {
  browseQuery = query.value.trim();
  browseScope = scope.value;
  if (updateUrl) {
    const params = new URLSearchParams();
    if (browseQuery) params.set("query", browseQuery);
    if (browseScope !== "active") params.set("scope", browseScope);
    history.replaceState(null, "", "/guidelines" + (params.size ? "?" + params : ""));
  }
  search();
  readSummary();
}

function codeRow(item) {
  const block = element("div", "", "reference-code");
  const button = element("button", item.code + " · " + item.name, "quiet");
  button.type = "button";
  button.addEventListener("click", () => {
    query.value = item.code;
    chapters.open = false;
    query.focus();
    applySearch();
  });
  block.append(button);
  if (item.has_children) {
    const details = element("details");
    const list = element("div", "", "reference-icd-level");
    details.append(element("summary", "Вложенные коды"), list);
    details.addEventListener("toggle", () => {
      if (details.open && !list.dataset.loaded) loadCodes(list, item.id);
    });
    block.append(details);
  }
  return block;
}

async function loadCodes(target, parent = null) {
  target.textContent = "Загружаем коды МКБ-10…";
  try {
    const params = parent === null ? "" : "?parent_id=" + parent;
    const response = await fetch("/api/v1/reference/icd" + params);
    if (!response.ok) throw new Error();
    const data = await response.json();
    if (!data.length) {
      target.textContent = "Коды пока недоступны.";
      return;
    }
    target.dataset.loaded = "1";
    target.replaceChildren(...data.map(codeRow));
  } catch {
    target.textContent = "Классификатор недоступен. Попробуйте открыть раздел ещё раз.";
  }
}

chapters.addEventListener("toggle", () => {
  if (chapters.open && !chapterResults.dataset.loaded) loadCodes(chapterResults);
});

form.addEventListener("submit", event => { event.preventDefault(); applySearch(); });
document.getElementById("reference-prev").addEventListener("click", () => search(offset - pageSize, true));
document.getElementById("reference-next").addEventListener("click", () => search(offset + pageSize, true));

const params = new URLSearchParams(location.search);
query.value = params.get("query") ?? "";
scope.value = ["archive", "all"].includes(params.get("scope")) ? params.get("scope") : "active";
applySearch(false);

setInterval(readSummary, 30000);
