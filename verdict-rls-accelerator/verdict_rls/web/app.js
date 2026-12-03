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
let reportRevision = -1;
const bindings = [];
const openGroups = new Set(["Диагнозы"]);
const indicators = {
  egfr: ["рСКФ", "mL/min/1.73m2", "lab"],
  creatinine_clearance: ["Клиренс креатинина", "mL/min", "lab"],
  sbp: ["Систолическое АД", "mmHg", "clinical"],
  dbp: ["Диастолическое АД", "mmHg", "clinical"],
  lvef: ["Фракция выброса ЛЖ", "%", "instrumental"],
  hba1c: ["Гликированный гемоглобин", "%", "lab"],
  uacr: ["Альбумин / креатинин мочи", "mg/mmol", "lab"],
  potassium: ["Калий", "mmol/L", "lab"],
};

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

function setView(view, section = null) {
  document.body.dataset.view = view;
  const targetId = section ?? (view === "data" ? "case-input" : "results");
  for (const link of document.querySelectorAll("a[data-view]")) {
    const active = link.closest(".mobile-switch") ? link.dataset.view === view : link.hash === "#" + targetId;
    if (active) link.setAttribute("aria-current", "location");
    else link.removeAttribute("aria-current");
  }
  if (section) {
    const selected = byId(section);
    const target = selected?.getClientRects().length ? selected : byId(view === "data" ? "case-input" : "results");
    target.scrollIntoView({block: "start"});
    target.setAttribute("tabindex", "-1");
    target.focus({preventScroll: true});
  }
}

function reportState(state) {
  const button = byId("analyze");
  const content = {
    empty: ["Отчёт ещё не сформирован", "Заполните данные случая и запустите проверку.", "Проверить назначения"],
    stale: ["Отчёт устарел", "Данные случая изменились. Пересчитайте результат.", "Пересчитать"],
    loading: ["Выполняется проверка", "Сопоставляем данные случая с применимыми положениями КР.", "Проверяем…"],
    error: ["Анализ не завершён", "Проверьте данные случая и повторите расчёт.", "Проверить назначения"],
  };
  report.hidden = state !== "ready";
  byId("export").disabled = state !== "ready";
  byId("report-placeholder").hidden = state === "ready";
  button.disabled = state === "loading";
  if (state === "ready") {
    byId("action-status").textContent = "Отчёт готов";
    button.textContent = "Проверить назначения";
    return;
  }
  const [title, description, action] = content[state];
  byId("placeholder-title").textContent = title;
  byId("placeholder-text").textContent = description;
  byId("action-status").textContent = title;
  byId("report-status").textContent = title;
  button.textContent = action;
}

function fail(message, focus = false) {
  error.textContent = message;
  error.hidden = !message;
  if (focus && message) error.focus();
}

function clearErrors() {
  fail("");
  for (const {control} of bindings) {
    byId(control.id + "-error")?.remove();
    control.removeAttribute("aria-invalid");
    control.removeAttribute("aria-describedby");
  }
  json.removeAttribute("aria-invalid");
}

function changed() {
  editRevision += 1;
  reportState(currentReport ? "stale" : "empty");
}

function showErrors(issues) {
  const list = node("ul");
  for (const issue of issues) {
    const keys = issue.loc.slice(1);
    const key = keys.pop();
    const owner = keys.reduce((value, part) => value?.[part], request);
    const binding = mode === "form" && bindings.find(field => field.owner === owner && field.key === key);
    const description = {
      missing: "Заполните поле.", less_than_equal: "Введите значение в допустимом диапазоне.",
      greater_than_equal: "Введите значение в допустимом диапазоне.",
      string_pattern_mismatch: "Проверьте формат значения.", int_parsing: "Введите целое число.",
    }[issue.type];
    const message = binding
      ? (key === "age_years" ? "Укажите возраст от 0 до 130 лет." : description ?? "Проверьте значение.")
      : "Проверьте поле «" + labelFor([...keys.filter(part => part !== "patient"), key].join(".")) + "».";
    const pointer = node("li");
    if (binding) {
      const fieldError = node("span", message, "field-error");
      fieldError.id = binding.control.id + "-error";
      binding.control.after(fieldError);
      binding.control.setAttribute("aria-invalid", "true");
      binding.control.setAttribute("aria-describedby", fieldError.id);
      const link = node("a", binding.label + " — " + message);
      link.href = "#" + binding.control.id;
      link.addEventListener("click", event => {
        event.preventDefault();
        for (let group = binding.control.closest("details"); group; group = group.parentElement.closest("details")) group.open = true;
        binding.control.focus();
      });
      pointer.append(link);
    } else {
      pointer.append(message);
    }
    list.append(pointer);
  }
  if (mode === "json") json.setAttribute("aria-invalid", "true");
  error.replaceChildren(node("strong", "Уточните данные случая"), list);
  error.hidden = false;
  error.focus();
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
  control.id = "case-field-" + bindings.length;
  bindings.push({owner: object, key, label, control});
  control.addEventListener(type === "checkbox" || values ? "change" : "input", () => {
    object[key] = read(type, control);
    clearErrors();
    changed();
  });
  const result = node("label", "", type === "checkbox" ? "checkbox" : "");
  const caption = node("span", label);
  caption.id = control.id + "-label";
  control.setAttribute("aria-labelledby", caption.id);
  result.append(caption, control);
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
      const neighbor = owner[key][index + 1] ?? owner[key][index - 1];
      owner[key].splice(index, 1);
      changed();
      renderForm();
      (bindings.find(field => field.owner === neighbor)?.control ??
        document.querySelector('[data-add-key="' + key + '"]'))?.focus();
    });
    row.append(makeFields(item), button);
    button.setAttribute("aria-label", "Удалить строку " + (index + 1));
    result.append(row);
  }
  const add = node("button", label, "add");
  add.type = "button";
  add.dataset.addKey = key;
  add.addEventListener("click", () => {
    if (!Array.isArray(owner[key])) owner[key] = [];
    const item = makeRow();
    owner[key].push(item);
    changed();
    renderForm();
    bindings.find(field => field.owner === item)?.control.focus();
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

function measurementFields(observation) {
  const available = {"": "Выберите показатель",
    ...Object.fromEntries(Object.entries(indicators).map(([code, details]) => [code, details[0]])),
    custom: "Другой показатель"};
  const custom = Boolean(observation.code && !indicators[observation.code]);
  const selection = {indicator: custom ? "custom" : observation.code};
  const picker = field(selection, "indicator", "Показатель", "text", available);
  const code = field(observation, "code", "Код другого показателя");
  const unit = field(observation, "unit", "Единица");
  const kind = field(observation, "kind", "Тип", "text", {lab: "Лабораторный", instrumental: "Инструментальный", clinical: "Клинический"});
  code.hidden = !custom;
  picker.querySelector("select").addEventListener("change", () => {
    code.hidden = selection.indicator !== "custom";
    observation.code = code.hidden ? selection.indicator : "";
    code.querySelector("input").value = "";
    if (!code.hidden) code.querySelector("input").focus();
    if (indicators[selection.indicator]) {
      [, observation.unit, observation.kind] = indicators[selection.indicator];
      unit.querySelector("input").value = observation.unit;
      kind.querySelector("select").value = observation.kind;
    }
  });
  return grid(picker, field(observation, "value", "Значение", "number"), code, unit,
    field(observation, "measured_on", "Дата измерения", "date"), kind);
}

function renderForm() {
  const patient = request.patient;
  bindings.length = 0;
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
  measurements.append(rows(patient, "observations", "Добавить показатель",
    () => ({code: "", value: null, unit: "", kind: "lab"}), measurementFields));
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

function loadRequest(value, invalidate = true) {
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
  if (invalidate) changed();
}

function selectMode(next) {
  if (mode === next) return;
  try {
    if (next === "form") loadRequest(JSON.parse(json.value), false);
    else json.value = JSON.stringify(request, null, 2);
    mode = next;
    form.hidden = next !== "form";
    byId("json-panel").hidden = next !== "json";
    byId("form-mode").setAttribute("aria-pressed", String(next === "form"));
    byId("json-mode").setAttribute("aria-pressed", String(next === "json"));
    if (next === "form") renderForm();
    fail("");
  } catch (exception) {
    fail("Исправьте синтаксис JSON перед переключением на форму.", true);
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
      const excerpt = node("details");
      const content = node("p", "Загружается фрагмент…", "notes");
      excerpt.append(node("summary", "Контекст цитаты"), content);
      const url = "/api/v1/sources/" + encodeURIComponent(source.source_id) + "/passages/" +
        encodeURIComponent(source.passage_key) + "?version=" + encodeURIComponent(currentReport.catalog_version);
      excerpt.addEventListener("toggle", async () => {
        if (!excerpt.open || excerpt.dataset.loaded) return;
        excerpt.dataset.loaded = "true";
        try {
          const response = await fetch(url);
          if (!response.ok) throw new Error();
          content.textContent = (await response.json()).passage.text;
        } catch {
          content.textContent = "Фрагмент недоступен. Цитата и ссылка на КР указаны выше.";
        }
      });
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
  if (item.code === "regimen_deviation" && item.facts?.deviations?.includes("daily_mg")) {
    const {daily_mg_min: minimum, daily_mg_max: maximum} = item.facts.expected;
    const constraint = minimum != null && maximum != null ? minimum === maximum ? String(minimum) :
      minimum + "–" + maximum : minimum != null ? "от " + minimum : "до " + maximum;
    result.append(node("p", "В назначении " + item.facts.daily_mg + " мг/сут. По тезису КР — " +
      constraint + " мг/сут.", "notes"));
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
  const card = node("article", "", item.verdict === "deviates" ? "card med-deviation" : "card");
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
  const scope = node("details", "", "editor-group scope");
  scope.id = "sources";
  scope.append(node("summary", "Проверенные разделы КР"),
    node("p", "Диагнозы: " + (value.diagnoses.join(", ") || "сведения отсутствуют"), "scope-title"));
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
  const deviations = value.medications.filter(row => row.verdict === "deviates").length;
  const order = {deviates: 0, undetermined: 1, conforms: 2};
  const medications = [...value.medications].sort((a, b) => order[a.verdict] - order[b.verdict]);
  const attention = deviations || value.conflicts.length || value.gaps.length;
  const overview = node("section", "", "overview");
  overview.append(node("h3", attention ? "Назначения требуют внимания" :
    (value.missing_data.length || value.unconfirmed_medications?.length) ? "Есть пункты для уточнения" : "Анализ завершён"));
  overview.append(node("p", "Назначений в отчёте — " + value.medications.length +
    (value.diagnoses.length ? "  /  МКБ-10 " + value.diagnoses.join(", ") : "")));
  const stats = node("nav", "", "stats");
  stats.setAttribute("aria-label", "Перейти к разделу отчёта");
  for (const [id, label, length] of [
    ["medications", "Расхождения", deviations],
    ["conflicts", "Конфликты", value.conflicts.length],
    ["gaps", "Пропуски", value.gaps.length],
    ["missing", "Уточнения", value.missing_data.length],
  ]) {
    const item = node("a", "", "stat");
    item.href = "#" + id;
    item.append(node("strong", String(length)), document.createTextNode(label));
    stats.append(item);
  }
  overview.append(stats);
  const checklist = node("details", "", "editor-group scope");
  checklist.append(node("summary", "Все рассмотренные тезисы"));
  const states = {applicable: "Применим", not_applicable: "Неприменим", insufficient_data: "Недостаточно данных"};
  for (const check of value.checks) checklist.append(findingCard({...check, title: states[check.state] + " · " + check.title}));
  report.replaceChildren(overview,
    reportSection("Назначения", "medications", medications, medicationCard, "Назначения отсутствуют во входных данных."),
    reportSection("Противоречия между КР", "conflicts", value.conflicts),
    reportSection("Возможные пропуски в терапии", "gaps", value.gaps),
    reportSection("Данные для уточнения", "missing", value.missing_data, findingCard, "Дополнительные сведения по проверенным тезисам не запрошены."),
    reportSection("Назначения без найденного основания", "unconfirmed", value.unconfirmed_medications ?? []),
    reportSection("Немедикаментозные меры", "lifestyle", value.lifestyle),
    reportSection("Применимые положения КР", "applicable", value.applicable_recommendations ?? []),
    scope, checklist);
}

async function submit({jump = true} = {}) {
  const id = ++operation;
  const revision = editRevision;
  const region = byId("results");
  reportState("loading");
  region.setAttribute("aria-busy", "true");
  clearErrors();
  try {
    if (mode === "json") {
      let value;
      try { value = JSON.parse(json.value); }
      catch { throw new Error("Исправьте синтаксис JSON и повторите проверку."); }
      loadRequest(value, false);
    }
    const response = await fetch("/api/v1/analyses", {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(request),
    });
    const data = await response.json();
    if (id !== operation || revision !== editRevision) return;
    if (!response.ok) {
      if (Array.isArray(data.detail)) {
        reportState("error");
        setView("data");
        showErrors(data.detail);
        return;
      }
      throw new Error(typeof data.detail === "string" ? data.detail : "Сервис недоступен.");
    }
    currentReport = data;
    reportRevision = revision;
    renderReport(data);
    reportState("ready");
    if (jump) setView("report", "results");
  } catch (exception) {
    if (id !== operation || revision !== editRevision) return;
    reportState("error");
    setView("data");
    if (mode === "json") json.setAttribute("aria-invalid", "true");
    fail(exception instanceof TypeError ? "Сервис недоступен. Проверьте подключение и повторите расчёт." : exception.message, true);
  } finally {
    if (id === operation) region.setAttribute("aria-busy", "false");
  }
}

function loadCase(value, label) {
  loadRequest(value, false);
  operation += 1;
  editRevision += 1;
  currentReport = undefined;
  reportRevision = -1;
  report.replaceChildren();
  byId("results").setAttribute("aria-busy", "false");
  byId("case-badge").textContent = label;
  json.value = JSON.stringify(request, null, 2);
  renderForm();
  clearErrors();
  reportState("empty");
}

async function demo({jump = true} = {}) {
  const openingRevision = editRevision;
  try {
    const response = await fetch("/api/v1/demo");
    if (!response.ok) throw new Error("Демонстрационный случай недоступен.");
    const example = await response.json();
    if (openingRevision !== editRevision) return;
    loadCase(example, "Демонстрационный случай");
    await submit({jump});
  } catch (exception) {
    fail(exception.message);
  }
}

function download() {
  if (!currentReport || reportRevision !== editRevision) return;
  const url = URL.createObjectURL(new Blob([JSON.stringify(currentReport, null, 2)], {type: "application/json"}));
  const link = node("a");
  link.href = url;
  link.download = "verdict-report.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

byId("form-mode").addEventListener("click", () => selectMode("form"));
byId("json-mode").addEventListener("click", () => selectMode("json"));
byId("analyze").addEventListener("click", () => submit());
byId("demo").addEventListener("click", () => demo());
byId("new-case").addEventListener("click", () => {
  loadCase({patient: {}}, "Новый случай");
  selectMode("form");
  setView("data", "case-input");
  bindings[0]?.control.focus({preventScroll: true});
});
for (const link of document.querySelectorAll("a[data-view]")) {
  link.addEventListener("click", event => {
    event.preventDefault();
    const id = link.hash.slice(1);
    setView(link.dataset.view, id);
    if (id === "sources" && byId(id)) byId(id).open = true;
  });
}
byId("export").addEventListener("click", download);
json.addEventListener("input", () => {
  clearErrors();
  changed();
});
byId("import").addEventListener("change", async event => {
  const file = event.target.files[0];
  if (!file) return;
  try {
    if (file.size > 2_000_000) throw new Error("Размер файла превышает 2 МБ.");
    let value;
    try { value = JSON.parse((await file.text()).replace(/^\uFEFF/, "")); }
    catch { throw new Error("Файл содержит некорректный JSON."); }
    loadCase(value, "Импортированный случай");
    await submit();
  } catch (exception) {
    setView("data");
    fail(exception.message, true);
  } finally {
    event.target.value = "";
  }
});
renderForm();
demo({jump: false});
