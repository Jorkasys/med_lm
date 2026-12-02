const byId = id => document.getElementById(id);
const form = byId("form");
const json = byId("json");
const error = byId("error");
const report = byId("report");
let request = { patient: {} };
let currentReport;
let mode = "form";
let editRevision = 0;
let operation = 0;
const openGroups = new Set(["Диагнозы", "Назначения", "Измерения"]);

const contexts = {
  pregnant: "Беременность",
  breastfeeding: "Лактация",
  metformin_tolerated: "Переносимость метформина подтверждена",
  metformin_contraindications_reviewed_absent: "Противопоказания к метформину проверены и исключены",
  combination_strategy_applicable: "Врач подтвердил применимость стартовой комбинации при АГ",
  initiating_antihypertensive: "Начало антигипертензивной терапии",
  frailty: "Синдром старческой астении",
  initiating_glucose_lowering: "Начало сахароснижающей терапии",
  confirmed_hf: "Подтверждена ХСН",
  symptomatic_hf: "Симптомная ХСН",
  sglt2_contraindications_reviewed_absent: "Противопоказания к иНГЛТ-2 проверены и исключены",
  raas_contraindications_reviewed_absent: "Противопоказания к иАПФ и БРА проверены и исключены",
  stable_chronic_care: "Клинически стабильная ХСН",
};

const fields = {
  age_years: "Возраст",
  diagnoses: "Список диагнозов",
  medications: "Список назначений",
  "diagnosis.stage": "Стадия заболевания",
  "diagnosis.grade": "Степень заболевания",
  sex: "Пол",
  as_of: "Дата анализа",
  "observations.egfr": "рСКФ",
  "observations.lvef": "ФВ ЛЖ",
  "observations.sbp": "Систолическое АД",
  "observations.dbp": "Диастолическое АД",
  "observations.potassium": "Калий",
  "observations.hba1c": "Исходный HbA1c",
  "context.hba1c_target": "Индивидуальный целевой HbA1c",
};

function node(tag, value = "", className = "") {
  const element = document.createElement(tag);
  if (value) element.textContent = value;
  if (className) element.className = className;
  return element;
}

function fail(message) {
  error.textContent = message;
  error.hidden = !message;
}

function changed() {
  editRevision += 1;
  if (currentReport) byId("report-status").textContent = "Данные изменились. Запустите проверку повторно.";
  byId("export").disabled = true;
}

function read(type, control) {
  if (type === "checkbox") return control.checked;
  if (control.value === "") return null;
  if (type === "number") return control.valueAsNumber;
  if (type === "labels") return control.value.split(",").map(value => value.trim()).filter(Boolean);
  if (type === "tristate") return control.value === "true";
  return control.value;
}

function field(object, key, label, type = "text", values = null) {
  const control = node(values ? "select" : "input");
  if (values) {
    for (const [value, caption] of Object.entries(values)) {
      const option = node("option", caption);
      option.value = value;
      control.append(option);
    }
  } else {
    control.type = type === "labels" ? "text" : type;
    if (type === "number") control.step = "any";
  }
  if (type === "checkbox") control.checked = Boolean(object[key]);
  else control.value = type === "labels" ? (object[key] ?? []).join?.(", ") ?? "" : object[key] ?? "";
  control.addEventListener(type === "checkbox" || values ? "change" : "input", () => {
    object[key] = read(type, control);
    changed();
  });
  const result = node("label", label, type === "checkbox" ? "checkbox" : "");
  result.append(control);
  return result;
}

function group(label) {
  const result = node("details", "", "editor-group");
  result.open = openGroups.has(label);
  result.append(node("summary", label));
  result.addEventListener("toggle", () => result.open ? openGroups.add(label) : openGroups.delete(label));
  return result;
}

function grid(...children) {
  const result = node("div", "", "form-grid");
  result.append(...children);
  return result;
}

function rows(owner, key, label, makeRow, makeFields) {
  const result = node("div");
  for (const [index, item] of (owner[key] ?? []).entries()) {
    const row = node("div", "", "editor-row");
    const button = byId("row-tools").content.firstElementChild.cloneNode(true);
    button.addEventListener("click", () => {
      owner[key].splice(index, 1);
      changed();
      renderForm();
    });
    row.append(makeFields(item), button);
    result.append(row);
  }
  const add = node("button", label, "add");
  add.type = "button";
  add.addEventListener("click", () => {
    if (!Array.isArray(owner[key])) owner[key] = [];
    owner[key].push(makeRow());
    changed();
    renderForm();
  });
  result.append(add);
  return result;
}

function medicationFields(item) {
  const box = node("div");
  box.append(grid(
    field(item, "name", "Название препарата"),
    field(item, "formulation", "Высвобождение", "text", {"": "Не указано", immediate: "Обычное", extended: "Пролонгированное"}),
    field(item, "phase", "Фаза", "text", {"": "Не указана", start: "Начало", continue: "Продолжение"}),
    field(item, "rls_substance_id", "Код вещества РЛС", "number"),
  ));
  const details = node("details", "", "editor-group");
  details.append(node("summary", "Режим и коды справочников"));
  details.open = Boolean(item.regimen);
  details.append(grid(field(item, "esklp_klp", "Код КЛП"), field(item, "esklp_smnn", "Код СМНН")));
  if (item.regimen) {
    details.append(grid(
      field(item.regimen, "administrations_per_day", "Приёмов в сутки", "number"),
      field(item.regimen, "route", "Путь введения", "text", {"": "Не указан", oral: "Перорально", sc: "Подкожно", iv: "Внутривенно"}),
      field(item.regimen, "duration_days", "Длительность, дней", "number"),
    ));
    details.append(rows(item.regimen, "doses", "Добавить дозу", () => ({amount: 0, unit: "mg", basis: "per_day"}), dose => grid(
      field(dose, "amount", "Доза", "number"),
      field(dose, "unit", "Единица дозы"),
      field(dose, "basis", "Расчёт", "text", {per_dose: "Разовая", per_day: "Суточная"}),
      field(dose, "ingredient", "Код компонента"),
      field(dose, "administrations_per_day", "Частота отдельной разовой дозы", "number"),
    )));
  } else {
    const add = node("button", "Добавить режим", "add");
    add.addEventListener("click", () => {
      item.regimen = {doses: []};
      changed();
      renderForm();
    });
    details.append(add);
  }
  box.append(details);
  return box;
}

function renderForm() {
  const patient = request.patient;
  form.replaceChildren(grid(
    field(patient, "case_id", "Код случая"),
    field(patient, "as_of", "Дата анализа", "date"),
    field(patient, "age_years", "Возраст, лет", "number"),
    field(patient, "sex", "Пол", "text", {"": "Не указан", female: "Женский", male: "Мужской", other: "Другой", unknown: "Неизвестен"}),
  ));
  const diagnoses = group("Диагнозы");
  diagnoses.append(field(patient, "diagnoses_complete", "Все диагнозы указаны", "checkbox"),
    rows(patient, "diagnoses", "Добавить диагноз", () => ({icd10: ""}), diagnosis => grid(
      field(diagnosis, "icd10", "Код МКБ-10"), field(diagnosis, "stage", "Стадия"),
      field(diagnosis, "grade", "Степень"),
    )));
  const meds = group("Назначения");
  meds.append(field(patient, "medication_list_complete", "Все назначения указаны", "checkbox"),
    rows(patient, "medications", "Добавить препарат", () => ({id: medicationId(patient), name: ""}), medicationFields));
  const measurements = group("Измерения");
  measurements.append(rows(patient, "observations", "Добавить показатель", () => ({code: "", value: 0, unit: "", kind: "lab"}), observation => grid(
    field(observation, "code", "Код показателя"),
    field(observation, "value", "Значение", "number"),
    field(observation, "unit", "Единица"),
    field(observation, "measured_on", "Дата измерения", "date"),
    field(observation, "kind", "Тип", "text", {lab: "Лабораторный", instrumental: "Инструментальный", clinical: "Клинический"}),
  )));
  const context = group("Условия и уточнения");
  patient.context ??= {};
  const contextFields = Object.entries(contexts).map(([key, title]) =>
    field(patient.context, key, title, "tristate", {"": "Неизвестно", true: "Да", false: "Нет"}));
  context.append(grid(...contextFields, field(patient.context, "child_pugh", "Баллы по Чайлд–Пью", "number"),
    field(patient.context, "hba1c_target", "Индивидуальный целевой HbA1c, %", "number"),
    field(patient.context, "allergies", "Аллергии через запятую", "labels"),
    field(patient, "lifestyle_completed", "Коды выполненных мер", "labels")));
  form.append(diagnoses, meds, measurements, context);
}

function medicationId(patient) {
  const existing = new Set((patient.medications ?? []).map(item => item.id));
  let index = 1;
  while (existing.has("rx-" + index)) index += 1;
  return "rx-" + index;
}

function loadRequest(value) {
  const normalized = value?.patient ? value : {patient: value};
  const patient = normalized.patient;
  if (!patient || typeof patient !== "object" || Array.isArray(patient)) throw new Error("Запрос должен содержать объект пациента.");
  if (["diagnoses", "observations", "medications"].some(key => patient[key] != null &&
      (!Array.isArray(patient[key]) || patient[key].some(item => !item || typeof item !== "object" || Array.isArray(item))))) {
    throw new Error("Диагнозы, назначения и измерения должны быть массивами объектов.");
  }
  if (patient.context != null && (typeof patient.context !== "object" || Array.isArray(patient.context))) {
    throw new Error("Поле context должно быть объектом.");
  }
  if (patient.medications?.some(item => item.regimen != null &&
      (typeof item.regimen !== "object" || Array.isArray(item.regimen) ||
       (item.regimen.doses != null && (!Array.isArray(item.regimen.doses) ||
        item.regimen.doses.some(dose => !dose || typeof dose !== "object" || Array.isArray(dose))))))) {
    throw new Error("Режим должен быть объектом, а дозы — массивом объектов.");
  }
  request = normalized;
  changed();
}

function selectMode(next) {
  if (mode === next) return;
  try {
    if (next === "form") loadRequest(JSON.parse(json.value));
    else json.value = JSON.stringify(request, null, 2);
    mode = next;
    form.hidden = next !== "form";
    byId("json-panel").hidden = next !== "json";
    byId("form-mode").setAttribute("aria-pressed", String(next === "form"));
    byId("json-mode").setAttribute("aria-pressed", String(next === "json"));
    if (next === "form") renderForm();
    fail("");
  } catch (exception) {
    fail(exception.message);
  }
}

function evidenceControls(item) {
  if (!item.evidence?.length && !Object.keys(item.facts ?? {}).length) return null;
  const details = node("details", "", "evidence");
  const evidenceLabel = item.evidence_role === "search_scope" ? "Проверенные разделы КР" : "Обоснование и источники";
  details.append(node("summary", item.evidence?.length ? evidenceLabel : "Использованные данные"));
  for (const source of item.evidence ?? []) {
    const figure = node("figure");
    const reference = node("a", source.title + " · " + source.edition);
    reference.href = source.url;
    reference.target = "_blank";
    reference.rel = "noopener noreferrer";
    const caption = node("figcaption", [source.section, source.locator,
      source.uur ? "УУР " + source.uur + ", УДД " + source.udd : null].filter(Boolean).join(" · "));
    figure.append(reference, node("blockquote", source.quote), caption);
    if (source.passage_key && currentReport?.catalog_version) {
      const excerpt = node("a", "Сохранённый фрагмент");
      excerpt.href = "/api/v1/sources/" + encodeURIComponent(source.source_id) + "/passages/" +
        encodeURIComponent(source.passage_key) + "?version=" + encodeURIComponent(currentReport.catalog_version);
      excerpt.target = "_blank";
      excerpt.rel = "noopener noreferrer";
      figure.append(excerpt);
    }
    details.append(figure);
  }
  if (Object.keys(item.facts ?? {}).length) {
    const facts = node("details");
    facts.append(node("summary", "Данные, использованные при проверке"), node("pre", JSON.stringify(item.facts, null, 2)));
    details.append(facts);
  }
  return details;
}

function labelFor(key) {
  if (key.startsWith("context.")) return contexts[key.slice(8)] ?? key;
  return fields[key] ?? key;
}

function findingCard(item, heading = "h3") {
  const result = node("article", "", "card");
  const label = item.facts?.medication_label;
  result.append(node(heading, label ? label + " — " + item.title : item.title));
  const alternatives = item.facts?.missing_by_alternative;
  if (alternatives?.length) {
    const groups = alternatives.map(option => (option.missing_labels ?? option.missing_components).join(" + ")).filter(Boolean);
    result.append(node("p", "Отсутствующие компоненты по допустимым схемам — " + [...new Set(groups)].join(" / "), "notes"));
  }
  if (item.completed !== null && item.completed !== undefined) {
    result.append(node("p", item.completed ? "Выполнение указано" : "Сведения о выполнении отсутствуют", "notes"));
  }
  if (item.missing_fields.length) {
    result.append(node("p", "Уточнить: " + item.missing_fields.map(labelFor).join(", "), "notes"));
  }
  const evidence = evidenceControls(item);
  if (evidence) result.append(evidence);
  return result;
}

function reportSection(title, id, items, render = findingCard, empty = "Совпадений в проверенных тезисах нет") {
  const result = node("section", "", "report-section");
  result.id = id;
  result.append(node("h3", title, "section-title"));
  if (!items.length) result.append(node("p", empty, "empty"));
  for (const item of items) result.append(render(item));
  return result;
}

function medicationCard(item) {
  const card = node("article", "", "card");
  const head = node("header", "", "med-head");
  const labels = {conforms: "Соответствует", deviates: "Расходится", undetermined: "Оценить нельзя"};
  head.append(node("h3", item.label), node("span", labels[item.verdict], "pill " + item.verdict));
  card.append(head);
  const regimenLabels = {conforms: "проверенные параметры совпадают", deviates: "есть расхождения",
    insufficient_data: "требуется уточнение", not_covered: "в рассмотренных тезисах сравнение недоступно"};
  if (item.regimen_status) card.append(node("p", "Режим — " + regimenLabels[item.regimen_status], "notes"));
  if (item.candidates.length) card.append(node("p", "Варианты для уточнения: " + item.candidates.join(", "), "notes"));
  const body = node("div", "", "med-body");
  body.append(...item.findings.map(entry => findingCard(entry, "h4")));
  card.append(body);
  return card;
}

function renderReport(value) {
  byId("report-status").textContent = "База " + value.catalog_version + " · проверка по выбранным фрагментам";
  const scope = node("div", "", "scope");
  scope.append(node("p", "Диагнозы: " + (value.diagnoses.join(", ") || "сведения отсутствуют"), "scope-title"));
  if (value.unsupported_diagnoses.length) {
    scope.append(node("p", "За границами базы: " + value.unsupported_diagnoses.join(", ")));
  }
  const sources = node("ul");
  for (const entry of value.coverage) {
    const item = node("li", entry.title + ", редакция " + entry.edition);
    item.append(node("div", entry.sections.join(" · ")));
    sources.append(item);
  }
  if (value.coverage.length) scope.append(sources);
  else scope.append(node("p", "По переданным диагнозам покрываемые разделы отсутствуют."));
  const stats = node("nav", "", "stats");
  stats.setAttribute("aria-label", "Перейти к разделу отчёта");
  for (const [id, label, length] of [
    ["medications", "Назначения", value.medications.length],
    ["gaps", "Пропуски", value.gaps.length],
    ["conflicts", "Конфликты", value.conflicts.length],
    ["missing", "Уточнения", value.missing_data.length],
  ]) {
    const item = node("a", "", "stat");
    item.href = "#" + id;
    item.append(node("strong", String(length)), document.createTextNode(label));
    stats.append(item);
  }
  const checklist = node("details", "", "editor-group");
  checklist.append(node("summary", "Все рассмотренные тезисы"));
  const states = {applicable: "Применим", not_applicable: "Неприменим", insufficient_data: "Недостаточно данных"};
  for (const check of value.checks) checklist.append(findingCard({...check, title: states[check.state] + " · " + check.title}));
  report.replaceChildren(scope, stats,
    reportSection("Назначения", "medications", value.medications, medicationCard, "Назначения отсутствуют во входных данных."),
    reportSection("Назначения без найденного основания", "unconfirmed", value.unconfirmed_medications ?? []),
    reportSection("Возможные пропуски в терапии", "gaps", value.gaps),
    reportSection("Противоречия между КР", "conflicts", value.conflicts),
    reportSection("Немедикаментозные меры", "lifestyle", value.lifestyle),
    reportSection("Применимые положения КР", "applicable", value.applicable_recommendations ?? []),
    reportSection("Данные для уточнения", "missing", value.missing_data, findingCard, "Дополнительные сведения по проверенным тезисам не запрошены."),
    checklist);
}

async function submit() {
  const id = ++operation;
  const revision = editRevision;
  const button = byId("analyze");
  const region = document.querySelector(".results");
  button.disabled = true;
  byId("export").disabled = true;
  region.setAttribute("aria-busy", "true");
  byId("report-status").textContent = "Проверка по базе КР…";
  fail("");
  try {
    if (mode === "json") {
      const value = JSON.parse(json.value);
      request = value?.patient ? value : {patient: value};
    }
    const response = await fetch("/api/v1/analyses", {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(request),
    });
    const data = await response.json();
    if (!response.ok) {
      const message = Array.isArray(data.detail)
        ? data.detail.map(issue => issue.loc.slice(1).join(".") + " — " + issue.msg).join("\n")
        : data.detail;
      throw new Error(message || "Сервис недоступен.");
    }
    if (id !== operation) return;
    if (revision !== editRevision) {
      byId("report-status").textContent = "Данные изменились. Запустите проверку повторно.";
      return;
    }
    currentReport = data;
    renderReport(data);
    byId("export").disabled = false;
  } catch (exception) {
    if (id !== operation) return;
    fail(exception.message);
    byId("report-status").textContent = "Проверьте данные запроса.";
  } finally {
    if (id === operation) {
      button.disabled = false;
      region.setAttribute("aria-busy", "false");
    }
  }
}

async function demo() {
  try {
    const response = await fetch("/api/v1/demo");
    if (!response.ok) throw new Error("Демонстрационный случай недоступен.");
    loadRequest(await response.json());
    json.value = JSON.stringify(request, null, 2);
    renderForm();
    await submit();
  } catch (exception) {
    fail(exception.message);
  }
}

function download() {
  if (!currentReport) return;
  const url = URL.createObjectURL(new Blob([JSON.stringify(currentReport, null, 2)], {type: "application/json"}));
  const link = node("a");
  link.href = url;
  link.download = "verdict-report.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

byId("form-mode").addEventListener("click", () => selectMode("form"));
byId("json-mode").addEventListener("click", () => selectMode("json"));
byId("analyze").addEventListener("click", submit);
byId("demo").addEventListener("click", demo);
byId("export").addEventListener("click", download);
json.addEventListener("input", changed);
byId("import").addEventListener("change", async event => {
  const file = event.target.files[0];
  if (!file) return;
  try {
    if (file.size > 2_000_000) throw new Error("Размер файла превышает 2 МБ.");
    loadRequest(JSON.parse((await file.text()).replace(/^\uFEFF/, "")));
    json.value = JSON.stringify(request, null, 2);
    renderForm();
    await submit();
  } catch (exception) {
    fail(exception.message);
  } finally {
    event.target.value = "";
  }
});
renderForm();
demo();
