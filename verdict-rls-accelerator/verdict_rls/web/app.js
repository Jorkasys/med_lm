import {renderTherapy} from "./therapy.js";

const byId = id => document.getElementById(id);
const form = byId("form");
const json = byId("json");
const error = byId("error");
const report = byId("report");
const steps = [
  ["О пациенте", "Перенесите сведения из выписки. Если значение неизвестно, оставьте поле пустым."],
  ["Лекарства", "Перенесите текущие назначения из рецепта или списка лекарств."],
  ["Анализы и измерения", "Возьмите значение, единицу и дату из бланка анализа или заключения. Этот шаг можно пропустить."],
  ["Проверка данных", "Сверьте введённое с документами. Сервис отметит, где данных не хватает для вывода."],
];
const diagnoses = {
  I10: "Артериальная гипертензия", "E11.9": "Сахарный диабет 2 типа",
  "N18.9": "Хроническая болезнь почек", "I50.9": "Сердечная недостаточность",
  "M10.0": "Идиопатическая подагра", "I48.9": "Фибрилляция или трепетание предсердий",
  "E78.0": "Гиперхолестеринемия", "I25.1": "Стабильная ишемическая болезнь сердца", "J44.9": "ХОБЛ",
};
const indicators = {
  egfr: ["рСКФ — функция почек", "mL/min/1.73m2", "lab", "Ищите строку «рСКФ», «СКФ» или «eGFR» в анализе."],
  creatinine_clearance: ["Клиренс креатинина", "mL/min", "lab", "Перенесите указанное в документе значение клиренса."],
  sbp: ["Систолическое давление — верхнее", "mmHg", "clinical", "Первое число в записи артериального давления."],
  dbp: ["Диастолическое давление — нижнее", "mmHg", "clinical", "Второе число в записи артериального давления."],
  lvef: ["Фракция выброса ЛЖ", "%", "instrumental", "Ищите сокращение «ФВ ЛЖ» в заключении ЭхоКГ."],
  hba1c: ["Гликированный гемоглобин", "%", "lab", "Ищите строку «HbA1c» в бланке анализа."],
  uacr: ["Альбумин / креатинин мочи", "mg/mmol", "lab", "Перенесите значение вместе с единицей из бланка."],
  potassium: ["Калий", "mmol/L", "lab", "Ищите «Калий» или «K» в биохимическом анализе."],
  inr: ["МНО", "ratio", "lab", "Ищите «МНО» или «INR» в коагулограмме. Это отношение без размерности."],
  ldl_c: ["Холестерин ЛНП", "mmol/L", "lab", "Ищите «ХС ЛНП» или «LDL» в бланке липидограммы."],
};
const contexts = {
  pregnant: "Беременность", breastfeeding: "Грудное вскармливание",
  metformin_tolerated: "Переносимость метформина подтверждена",
  metformin_contraindications_reviewed_absent: "Врач исключил противопоказания к метформину",
  combination_strategy_applicable: "Врач подтвердил применимость стартовой комбинации при АГ",
  initiating_antihypertensive: "Начало лечения давления", frailty: "Синдром старческой астении",
  initiating_glucose_lowering: "Начало сахароснижающей терапии", confirmed_hf: "Подтверждена сердечная недостаточность",
  symptomatic_hf: "Сердечная недостаточность с симптомами", sglt2_contraindications_reviewed_absent: "Врач исключил противопоказания к иНГЛТ-2",
  raas_contraindications_reviewed_absent: "Врач исключил противопоказания к иАПФ и БРА",
  stable_chronic_care: "Клинически стабильная сердечная недостаточность", difficult_to_control_bp: "Трудно контролируемое давление",
};
const contextGroups = [
  {title:"Подагра", match:/^M10/, labels:{
    gout_renal_function_normal:"Подтверждена нормальная функция почек",
    gout_allopurinol_max_dose_failed:"Цель не достигнута на максимальной дозе аллопуринола",
    gout_active_flare:"Сейчас есть острый подагрический артрит",
    gout_colchicine_appropriate:"Врач подтвердил применимость колхицина при приступе",
    gout_nsaid_appropriate:"Врач подтвердил применимость НПВП при приступе",
    gout_glucocorticoid_appropriate:"Врач подтвердил применимость глюкокортикоидов при приступе",
    gout_hepatic_impairment:"Функция печени снижена",
    gout_overweight:"Избыточная масса тела или ожирение",
    gout_urate_goal_reached:"Подобрана терапия и достигнута цель по мочевой кислоте",
  }},
  {title:"Фибрилляция и трепетание предсердий", match:/^I48/, labels:{
    af_oac_indicated:"Врач подтвердил показание к пероральному антикоагулянту",
    af_oac_naive:"Ранее антикоагулянты не применялись",
    af_doac_contraindications_absent:"Врач исключил противопоказания к ПОАК",
    af_mechanical_valve:"Есть механический протез клапана",
    af_moderate_severe_mitral_stenosis:"Есть умеренный или тяжёлый митральный стеноз",
    af_antiplatelet_only_for_stroke:"Антиагрегант назначен только для профилактики инсульта при ФП",
    af_successful_catheter_ablation:"Проведена успешная катетерная аблация",
    af_stable_cad_conservative:"Стабильную ИБС ведут консервативно",
    af_high_embolic_risk:"Врач подтвердил высокий риск тромбоэмболии",
    af_vka_monotherapy:"Указана монотерапия антагонистом витамина К",
  }},
  {title:"Нарушения липидного обмена", match:/^E78/, labels:{
    lipid_statin_max_tolerated:"Пациент получает максимально переносимую дозу статина",
    lipid_ldl_goal_unmet:"Индивидуальная цель по ХС ЛНП не достигнута",
    lipid_dialysis_dependent:"Пациент получает диализ по поводу ХБП",
    lipid_ascvd:"Есть атеросклеротическое сердечно-сосудистое заболевание",
  }},
  {title:"Стабильная ИБС", match:/^(I20|I25|E78)/, labels:{
    cad_secondary_prevention_antiplatelet:"Врач подтвердил отдельное показание к антиагреганту",
    cad_aspirin_tolerated:"АСК допустима и переносится",
    cad_clopidogrel_suitable:"Клопидогрел подходит по оценке врача",
    cad_angina_relief_needed:"Нужно средство для купирования приступа стенокардии",
    cad_nitrates_suitable:"Врач исключил противопоказания к нитратам",
    cad_smoking:"Пациент курит",
    cad_rehab_appropriate:"Оценена допустимость кардиореабилитации",
  }},
  {title:"ХОБЛ", match:/^J44/, labels:{
    copd_active_exacerbation:"Врач подтвердил обострение ХОБЛ",
    copd_initial_dual_bronchodilators:"Врач выбрал стартовую комбинацию при выраженных симптомах",
    copd_rehab_appropriate:"Оценена допустимость реабилитации",
  }},
];
const contextLabels = Object.assign({}, contexts, ...contextGroups.map(group => group.labels));
const fields = {
  age_years: "Возраст, лет", sex: "Пол", as_of: "Дата анализа", diagnoses: "Диагнозы",
  medications: "Лекарства", "diagnosis.stage": "Стадия заболевания", "diagnosis.grade": "Степень заболевания",
  "context.hba1c_target": "Индивидуальный целевой HbA1c",
  ...Object.fromEntries(Object.entries(indicators).map(([code, details]) => ["observations." + code, details[0]])),
};
const labels = {"": "Не указано", true: "Да", false: "Нет"};
const bindings = [];
const pendingRegimens = new WeakMap();
const pendingContexts = new WeakMap();
const detailsOpen = new WeakSet();
const complexDoses = new WeakSet();
const draftRows = new WeakSet();
let request = {patient: {}};
let currentReport;
let currentTherapy;
let baselineScenario;
let searchMedicationTimer;
let medicationOptions = [];
let optionsOperation = 0;
let editRevision = 0;
let reportRevision = -1;
let operation = 0;
let busy = false;
let currentStep = 0;

function node(tag, value = "", className = "") {
  const element = document.createElement(tag);
  if (value) element.textContent = value;
  if (className) element.className = className;
  return element;
}

function button(text, handler, className = "") {
  const control = node("button", text, className);
  control.type = "button";
  control.addEventListener("click", handler);
  return control;
}

function grid(...items) {
  const section = node("div", "", "form-grid");
  section.append(...items);
  return section;
}

function setView(view, focus = false) {
  document.body.dataset.view = view;
  byId("welcome").hidden = view !== "home";
  byId("case-input").hidden = view !== "data";
  byId("results").hidden = view !== "report";
  byId("case-badge").hidden = view === "home";
  byId("back").parentElement.hidden = view === "home";
  for (const link of document.querySelectorAll("a[data-view]")) {
    if (link.dataset.view === (view === "home" ? "data" : view)) link.setAttribute("aria-current", "location");
    else link.removeAttribute("aria-current");
  }
  updateActions();
  if (focus) {
    const target = byId({home: "welcome-title", data: "input-title", report: "results"}[view]);
    window.scrollTo({top:0});
    target.focus({preventScroll: true});
  }
}

function updateActions() {
  const view = document.body.dataset.view;
  const action = byId("analyze");
  action.disabled = busy;
  byId("back").hidden = view !== "data" || !currentStep;
  byId("back").disabled = busy;
  byId("action-status").textContent = view === "data" ? "Шаг " + (currentStep + 1) + " из " + steps.length :
    (reportRevision === editRevision ? "Отчёт готов" : "Результат проверки");
  action.textContent = busy ? "Проверяем…" : view === "data" && currentStep !== 3 ? "Далее" :
    view === "report" && reportRevision === editRevision ? "Изменить данные" : currentReport ? "Пересчитать" : "Проверить назначения";
}

function reportState(state) {
  const content = {
    empty: ["Отчёт ещё не сформирован", "Заполните данные случая и запустите проверку."],
    stale: ["Отчёт устарел", "Данные случая изменились. Пересчитайте результат."],
    loading: ["Выполняется проверка", "Сопоставляем данные случая с применимыми положениями КР."],
    error: ["Анализ не завершён", "Вернитесь к данным случая и повторите проверку."],
  };
  report.hidden = state !== "ready";
  byId("export").disabled = state !== "ready";
  byId("export-therapy").disabled = state !== "ready" || !currentTherapy;
  byId("report-nav").hidden = state !== "ready";
  byId("report-placeholder").hidden = state === "ready";
  if (state !== "ready") {
    const [title, description] = content[state];
    byId("placeholder-title").textContent = title;
    byId("placeholder-text").textContent = description;
    byId("report-status").textContent = title;
  }
  updateActions();
}

function clearField(binding) {
  byId(binding.control.id + "-error")?.remove();
  binding.control.removeAttribute("aria-invalid");
  const help = byId(binding.control.id + "-help");
  if (help) binding.control.setAttribute("aria-describedby", help.id);
  else binding.control.removeAttribute("aria-describedby");
}

function clearErrors() {
  error.hidden = true;
  error.replaceChildren();
  bindings.forEach(clearField);
}

function changed() {
  editRevision += 1;
  reportState(currentReport ? "stale" : "empty");
  updateSummaries();
}

function field(owner, key, title, opts = {}) {
  const {type = "text", values, hint, placeholder, onChange, attach, path, inputmode} = opts;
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
    if (placeholder) control.placeholder = placeholder;
    if (inputmode) control.inputMode = inputmode;
  }
  if (type === "checkbox") control.checked = Boolean(owner[key]);
  else control.value = type === "labels" ? (owner[key] ?? []).join?.(", ") ?? "" : owner[key] ?? "";
  control.id = "case-field-" + bindings.length;
  const binding = {owner, key, control, title, path};
  bindings.push(binding);
  control.addEventListener(type === "checkbox" || values ? "change" : "input", () => {
    let value = control.value;
    if (type === "checkbox") value = control.checked;
    else if (!value) value = null;
    else if (type === "number") value = Number.isFinite(control.valueAsNumber) ? control.valueAsNumber : null;
    else if (type === "boolean") value = value === "true";
    else if (type === "labels") value = value.split(",").map(label => label.trim()).filter(Boolean);
    owner[key] = value;
    if (attach) attach();
    clearField(binding);
    error.hidden = true;
    if (onChange) onChange(value, control);
    changed();
  });
  const result = node("label", "", type === "checkbox" ? "checkbox" : "");
  const caption = node("span", title);
  caption.id = control.id + "-label";
  control.setAttribute("aria-labelledby", caption.id);
  result.append(caption, control);
  if (hint) {
    const note = node("small", hint, "field-hint");
    note.id = control.id + "-help";
    control.setAttribute("aria-describedby", note.id);
    result.append(note);
  }
  return result;
}

function detail(title, owner) {
  const element = node("details", "", "editor-group");
  element.open = detailsOpen.has(owner);
  element.append(node("summary", title));
  element.addEventListener("toggle", () => element.open ? detailsOpen.add(owner) : detailsOpen.delete(owner));
  return element;
}

function rows(owner, key, title, makeRow, makeFields) {
  const container = node("div", "", "case-rows");
  for (const [index, item] of (owner[key] ?? []).entries()) {
    const row = node("section", "", "entry");
    const header = node("header", "", "entry-head");
    const remove = byId("row-tools").content.firstElementChild.cloneNode(true);
    remove.setAttribute("aria-label", "Удалить запись " + (index + 1) + " — " + title);
    remove.addEventListener("click", () => {
      const adjacent = owner[key][index + 1] ?? owner[key][index - 1];
      owner[key].splice(index, 1);
      changed();
      renderForm();
      (bindings.find(binding => binding.owner === adjacent)?.control ??
        form.querySelector('[data-list="' + key + '"]'))?.focus();
    });
    header.append(node("h3", title + " " + (index + 1)), remove);
    row.append(header, makeFields(item));
    container.append(row);
  }
  const add = button("Добавить " + {diagnoses:"диагноз", medications:"препарат", observations:"показатель", doses:"дозу"}[key], () => {
    const item = makeRow();
    draftRows.add(item);
    (owner[key] ??= []).push(item);
    changed();
    renderForm();
    bindings.find(binding => (binding.path?.owner ?? binding.owner) === item &&
      !binding.control.closest("label")?.hidden)?.control.focus();
  }, "add");
  add.dataset.list = key;
  container.append(add);
  return container;
}

function medicationId(patient) {
  const existing = new Set((patient.medications ?? []).map(item => item.id));
  let index = 1;
  while (existing.has("rx-" + index)) index += 1;
  return "rx-" + index;
}

function diagnosisFields(item) {
  const shown = {code: item.icd10 ? (diagnoses[item.icd10] ? diagnoses[item.icd10] + " (" + item.icd10 + ")" : item.icd10) : ""};
  const extras = detail("Стадия и степень", item);
  const preferred = grid();
  const fallback = grid();
  extras.append(fallback);
  const lookup = field(shown, "code", "Диагноз или код МКБ-10", {
    path: {owner: item, key: "icd10"}, placeholder: "Артериальная гипертензия или I10",
    onChange(value) {
      const text = value?.trim() ?? "";
      const selected = text.toUpperCase().match(/\(([A-Z][0-9]{2}(?:\.[0-9A-Z]{1,4})?)\)$/)?.[1];
      const name = Object.keys(diagnoses).find(code => diagnoses[code].toLowerCase() === text.toLowerCase());
      item.icd10 = selected ?? name ?? text.toUpperCase();
      refresh();
    }
  });
  const stage = field(item, "stage", "Стадия", {hint:"Укажите как в выписке."});
  const grade = field(item, "grade", "Степень", {hint:"Укажите как в выписке, например 2."});
  function refresh() {
    const code = item.icd10 ?? "";
    const known = /^(I10|N18)/.test(code);
    (known ? preferred : fallback).append(stage, grade);
    stage.hidden = !code;
    stage.querySelector(".field-hint").textContent = code.startsWith("N18") ? "Укажите как в выписке, например G3a." : "Укажите как в выписке.";
    grade.hidden = !code || (known && !code.startsWith("I10") && item.grade == null);
    extras.hidden = !code || known;
    preferred.hidden = !known;
  }
  lookup.querySelector("input").setAttribute("list", "diagnosis-options");
  refresh();
  return append(node("div"), lookup, preferred, extras);
}

function append(element, ...children) {
  element.append(...children);
  return element;
}

function doseFields(dose, attach, first) {
  const amount = field(dose, "amount", dose.basis === "per_day" ? "Сколько за сутки?" : "Сколько за один приём?",
    {type:"number", placeholder:"Из назначения", attach});
  const basis = field(dose, "basis", "Как записана доза", {values:{per_dose:"За один приём",per_day:"За сутки"}, attach,
    onChange(value) {
      amount.firstElementChild.textContent = value === "per_day" ? "Сколько за сутки?" : "Сколько за один приём?";
      if (value === "per_day") dose.administrations_per_day = null;
      separateFrequency.hidden = value === "per_day" || first;
      if (value === "per_day") separateFrequency.querySelector("input").value = "";
    }});
  const unit = field(dose, "unit", "В каких единицах?", {placeholder:"Например, мг", attach});
  const separateFrequency = field(dose, "administrations_per_day", "Сколько раз в день — для этой дозы?", {type:"number", attach});
  separateFrequency.hidden = dose.basis === "per_day" || first;
  return grid(basis, amount, unit, ...(first ? [] : [field(dose, "ingredient", "Код компонента", {attach})]), separateFrequency);
}

function medicationFields(item) {
  const name = field(item, "name", "Название препарата", {placeholder:"Как в назначении"});
  const input = name.querySelector("input");
  input.setAttribute("list", "medication-options");
  input.addEventListener("input", () => {
    clearTimeout(searchMedicationTimer);
    const query = input.value.trim();
    if (query.length < 2) {
      writeOptions();
      return;
    }
    searchMedicationTimer = setTimeout(async () => {
      try {
        const params = new URLSearchParams({query});
        if (request.catalog_version) params.set("version", request.catalog_version);
        const response = await fetch("/api/v1/therapy/options?" + params);
        if (!response.ok || input !== document.activeElement || input.value.trim() !== query) return;
        const data = await response.json();
        if (input !== document.activeElement || input.value.trim() !== query) return;
        byId("medication-options").replaceChildren(...data.medications.map(label => {
          const option = node("option");
          option.value = label;
          return option;
        }));
      } catch {
        // The local dictionary remains available on input.
      }
    }, 140);
  });
  const existing = item.regimen;
  let regimen = existing ?? pendingRegimens.get(item);
  if (!regimen) {
    regimen = {doses: []};
    pendingRegimens.set(item, regimen);
  }
  const attach = () => { item.regimen = regimen; };
  const starter = regimen.doses?.[0] ?? {basis:"per_dose"};
  const insert = () => {
    if (!regimen.doses?.length) {
      draftRows.add(starter);
      regimen.doses = [starter];
    }
    attach();
  };
  const extras = detail("Дополнительные сведения о назначении", item);
  extras.append(grid(
    field(item, "formulation", "Код формы высвобождения", {hint:"По справочнику, например immediate или extended."}),
    field(item, "phase", "Начало или продолжение лечения", {values:{"":"Не указано",start:"Начало",continue:"Продолжение"}}),
    field(regimen, "route", "Код пути введения", {hint:"По справочнику, например oral, sc или iv.",attach}),
    field(regimen, "duration_days", "Длительность, дней", {type:"number",attach}),
    field(item, "rls_substance_id", "Код вещества РЛС", {type:"number"}),
    field(item, "rls_form_id", "Код формы РЛС", {type:"number"}),
    field(item, "esklp_klp", "Код КЛП"), field(item, "esklp_smnn", "Код СМНН"),
  ));
  const complex = complexDoses.has(item) || regimen.doses?.length > 1 || Boolean(starter.ingredient) ||
    starter.administrations_per_day != null;
  if (complex) {
    extras.append(rows(regimen, "doses", "Доза", () => ({basis:"per_dose"}), dose => doseFields(dose, attach, false)));
  } else {
    const expand = button("Ввести несколько доз или компоненты", () => {
      insert();
      complexDoses.add(item);
      detailsOpen.add(item);
      renderForm();
      bindings.find(binding => binding.owner === starter && binding.key === "ingredient")?.control.focus();
    }, "add");
    extras.append(expand);
  }
  const simpleEditor = complex ? node("p", "Дозы указаны в дополнительных сведениях.", "notes") : doseFields(starter, insert, true);
  return append(node("div"), name, simpleEditor,
    field(regimen, "administrations_per_day", "Сколько раз в день?", {type:"number",attach,hint:"Если кратность указана в назначении."}), extras);
}

function measurementFields(item) {
  const custom = Boolean(item.code && !indicators[item.code]);
  const shown = {selection: custom ? "custom" : item.code};
  const unit = field(item, "unit", "Единица из бланка", {placeholder:indicators[item.code]?.[1]});
  const unitInput = unit.querySelector("input");
  const kind = field(item, "kind", "Тип", {values:{lab:"Анализ",instrumental:"Исследование",clinical:"Измерение"}});
  const code = field(item, "code", "Код другого показателя");
  const hint = node("p", indicators[item.code]?.[3] ?? "Копируйте значение и единицу как в документе.", "field-hint");
  code.hidden = !custom;
  const picker = field(shown, "selection", "Название показателя", {path:{owner:item,key:"code"}, values:{
    "":"Выберите показатель",
    ...Object.fromEntries(Object.entries(indicators).map(([id, entry])=>[id,entry[0]])), custom:"Другой показатель",
  }, onChange(value) {
    const selected = indicators[value];
    item.code = value === "custom" ? "" : value;
    code.hidden = value !== "custom";
    code.querySelector("input").value = "";
    if (!code.hidden) code.querySelector("input").focus();
    if (selected) {
      item.kind = selected[2];
      kind.querySelector("select").value = item.kind;
    }
    unitInput.placeholder = selected?.[1] ?? "";
    hint.textContent = selected?.[3] ?? "Копируйте значение и единицу как в документе.";
  }});
  return append(node("div"), grid(picker, field(item,"value","Значение",{type:"number"}), code, unit,
    field(item,"measured_on","Дата измерения",{type:"date"}), kind), hint);
}

function writeOptions() {
  const list = (id, entries) => {
    const target = byId(id);
    if (!target) return;
    target.replaceChildren(...entries.map(([value, name]) => {
      const option = node("option");
      option.value = value;
      if (name) option.label = name;
      return option;
    }));
  };
  list("diagnosis-options", Object.entries(diagnoses).map(([code, title]) => [title + " (" + code + ")", ""]));
  const options = new Map(medicationOptions.map(item => [item.label, ""]));
  medicationOptions.forEach(item => item.aliases.forEach(alias => {
    if (!options.has(alias)) options.set(alias, "Название из справочника");
  }));
  list("medication-options", [...options]);
}

async function fetchOptions() {
  const id = ++optionsOperation;
  medicationOptions = [];
  writeOptions();
  const version = request.catalog_version;
  try {
    const response = await fetch("/api/v1/input-options" + (version ? "?version=" + encodeURIComponent(version) : ""));
    if (!response.ok) return;
    const data = await response.json();
    if (id !== optionsOperation) return;
    medicationOptions = data.medications;
    writeOptions();
  } catch {
    // Typing the recorded name remains available if suggestions are offline.
  }
}

function sections() {
  const patient = request.patient;
  const completeness = field(patient, "diagnoses_complete", "Все диагнозы из выписки перечислены", {type:"checkbox"});
  let draftContext = patient.context ?? pendingContexts.get(patient);
  if (!draftContext) {
    draftContext = {};
    pendingContexts.set(patient, draftContext);
  }
  const attach = () => { patient.context = draftContext; };
  const advanced = detail("Дополнительные сведения из выписки", patient);
  advanced.append(grid(field(patient, "case_id", "Код случая"), field(patient, "as_of", "Дата анализа", {type:"date"}),
    ...Object.entries(contexts).map(([key,title])=>field(draftContext,key,title,{type:"boolean",values:labels,attach})),
    field(draftContext,"child_pugh","Оценка по Чайлд–Пью",{type:"number",attach}),
    field(draftContext,"hba1c_target","Индивидуальный целевой HbA1c, %",{type:"number",attach}),
    field(draftContext,"allergies","Известные аллергии через запятую",{type:"labels",attach}),
    field(patient,"lifestyle_completed","Коды выполненных мер",{type:"labels"})));
  const extra = contextGroups.map(group => {
    const panel = detail(group.title, group);
    panel.dataset.contextGroup = group.title;
    panel.append(grid(...Object.entries(group.labels).map(([key,title]) =>
      field(draftContext,key,title,{type:"boolean",values:labels,attach}))));
    return panel;
  });
  const refreshGroupVisibility = () => {
    for (const [index,panel] of extra.entries()) {
      const group = contextGroups[index];
      panel.hidden = !(patient.diagnoses ?? []).some(row => group.match.test(row.icd10 ?? "")) &&
        !Object.keys(group.labels).some(key => draftContext[key] != null);
    }
  };
  const patientPanel = append(node("div"), grid(
    field(patient, "age_years", "Возраст, лет", {type:"number",placeholder:"Полных лет"}),
    field(patient, "sex", "Пол", {values:{"":"Не указан",female:"Женский",male:"Мужской",other:"Другой",unknown:"Неизвестен"}})),
    append(node("div", "", "form-section"), node("h3", "Диагнозы из выписки"),
      node("p", "Выберите предложенный диагноз или введите код из выписки. Сервис не определяет диагноз по симптомам.", "notes"),
      rows(patient,"diagnoses","Диагноз",()=>({icd10:""}),diagnosisFields), completeness), advanced, ...extra);
  refreshGroupVisibility();
  patientPanel.addEventListener("input", refreshGroupVisibility);
  const scope = {
    value: noMedications.has(patient) ? "none" :
      patient.medication_list_complete ? "complete" : patient.medications === undefined || patient.medications === null ? "" : "partial",
  };
  const medications = rows(patient, "medications", "Назначение", () => ({id:medicationId(patient)}), medicationFields);
  const selector = field(scope, "value", "Что известно о лекарствах", {values:{
    "":"Не знаю или список пока отсутствует", partial:"Список известен не полностью",
    complete:"Все назначения известны", none:"Назначений нет",
  }, onChange(value) {
    patient.medication_list_complete = value === "complete" || value === "none";
    // Preserve entries while switching choices. The report payload for “none” explicitly sends [].
    if (value === "none") noMedications.add(patient);
    else noMedications.delete(patient);
    medications.hidden = noMedications.has(patient);
  }});
  if (noMedications.has(patient)) selector.querySelector("select").value = "none";
  medications.hidden = noMedications.has(patient);
  const medicationPanel = append(node("div"), selector, medications);
  const measurements = rows(patient,"observations","Показатель",()=>({value:null,kind:"lab"}),measurementFields);
  return [patientPanel, medicationPanel, measurements];
}

const noMedications = new WeakSet();

function renderForm() {
  bindings.length = 0;
  form.replaceChildren(...sections().map((panel, index) => {
    panel.dataset.step = index;
    return panel;
  }), Object.assign(node("datalist"), {id:"diagnosis-options"}), Object.assign(node("datalist"), {id:"medication-options"}));
  writeOptions();
  updateStep();
}

function medicationDescription(item) {
  const dosing = item.regimen?.doses?.filter(dose => dose.amount != null && dose.unit).map(dose =>
    dose.amount + " " + dose.unit + (dose.basis === "per_day" ? " в сутки" : " за приём")).join(", ");
  const count = item.regimen?.administrations_per_day;
  return [item.name || "Лекарство по коду", dosing, count ? "приёмов в сутки: " + count : null].filter(Boolean).join(" · ");
}

function summaryData() {
  const patient = request.patient;
  const diagnosis = (patient.diagnoses ?? []).filter(entry=>entry.icd10)
    .map(entry=>[diagnoses[entry.icd10] ?? entry.icd10, entry.stage && "стадия " + entry.stage,
      entry.grade && "степень " + entry.grade].filter(Boolean).join(" · "));
  const drugs = (patient.medications ?? []).filter(item=>item.name || item.rls_substance_id || item.esklp_klp || item.esklp_smnn);
  const tests = (patient.observations ?? []).filter(item=>item.code && item.value != null).map(item =>
    (indicators[item.code]?.[0] ?? item.code) + " — " + item.value + (item.unit ? " " + item.unit : ""));
  return [
    {label:"О пациенте", lines:[patient.age_years == null ? "Возраст не указан" : "Возраст — " + patient.age_years + " лет",
      {female:"Женский пол",male:"Мужской пол",other:"Другой пол",unknown:"Пол неизвестен"}[patient.sex] ?? "Пол не указан",
      ...diagnosis], note: diagnosis.length ? (patient.diagnoses_complete ? "" : "Полнота списка диагнозов не подтверждена") : "Диагнозы не указаны"},
    {label:"Лекарства", lines:noMedications.has(patient) ? ["Назначений нет"] : drugs.map(medicationDescription),
      note:noMedications.has(patient) ? "" : !drugs.length ? "Список лекарств не указан" : !patient.medication_list_complete ? "Список может быть неполным" : ""},
    {label:"Анализы и измерения", lines:tests, note:tests.length ? "" : "Показатели не добавлены"},
  ];
}

function updateSummaries() {
  if (!byId("draft-summary")) return;
  const data = summaryData();
  const entry = ({label, lines, note}, index, review = false) => {
    const box = node("section", "", "summary-group");
    const header = node("div", "", "summary-head");
    header.append(node("h3", label));
    if (review || currentStep !== index) {
      const edit = button(review ? "Изменить" : "Открыть", () => goToStep(index, true), "quiet");
      edit.setAttribute("aria-label", edit.textContent + " — " + label);
      header.append(edit);
    }
    box.append(header);
    if (lines.length) {
      const list = node("ul");
      for (const line of lines) list.append(node("li", line));
      box.append(list);
    }
    if (note) box.append(node("p", note, "notes"));
    return box;
  };
  byId("draft-summary").replaceChildren(...data.map((item, index) => entry(item, index)));
  byId("review").replaceChildren(...data.map((item, index) => entry(item, index, true)));
}

function updateStep() {
  const list = byId("step-list");
  list.replaceChildren(...steps.map(([title], index) => {
    const item = node("li");
    const control = button("", () => goToStep(index, true), "step-link");
    control.append(node("span", String(index + 1), "step-number"), node("span", title));
    if (index === currentStep) control.setAttribute("aria-current", "step");
    item.append(control);
    return item;
  }));
  byId("input-title").textContent = steps[currentStep][0];
  byId("step-help").textContent = steps[currentStep][1];
  for (const panel of form.querySelectorAll("[data-step]")) panel.hidden = Number(panel.dataset.step) !== currentStep;
  byId("review").hidden = currentStep !== 3;
  updateSummaries();
  updateActions();
}

function goToStep(index, focus = false) {
  currentStep = index;
  error.hidden = true;
  updateStep();
  setView("data", focus);
}

function showError(message) {
  error.textContent = message;
  error.hidden = false;
  error.focus();
}

function controlFor(owner, key) {
  return bindings.find(binding => (binding.path ? binding.path.owner === owner && binding.path.key === key :
    binding.owner === owner && binding.key === key) && !binding.control.closest("label")?.hidden);
}

function reveal(binding) {
  const panel = binding.control.closest("[data-step]");
  if (panel) goToStep(Number(panel.dataset.step));
  for (let group = binding.control.closest("details"); group; group = group.parentElement.closest("details")) group.open = true;
  binding.control.scrollIntoView({block:"center"});
  binding.control.focus({preventScroll:true});
}

function showIssues(issues) {
  const list = node("ul");
  for (const {owner, key, message} of issues) {
    const entry = node("li");
    const binding = owner && controlFor(owner, key);
    if (!binding) entry.textContent = message;
    else {
      clearField(binding);
      const note = node("small", message, "field-error");
      note.id = binding.control.id + "-error";
      binding.control.closest("label").append(note);
      binding.control.setAttribute("aria-invalid", "true");
      const descriptions = [byId(binding.control.id+"-help")?.id, note.id].filter(Boolean);
      binding.control.setAttribute("aria-describedby", descriptions.join(" "));
      const link = node("a", binding.title + " — " + message);
      link.href = "#" + binding.control.id;
      link.addEventListener("click", event => {event.preventDefault(); reveal(binding);});
      entry.append(link);
    }
    list.append(entry);
  }
  error.replaceChildren(node("strong","Уточните данные случая"), list);
  error.hidden = false;
  const first = issues.map(({owner, key}) => owner && controlFor(owner, key)).find(Boolean);
  if (first?.control.closest("[data-step]")?.dataset.step === String(currentStep)) {
    for (let group = first.control.closest("details"); group; group = group.parentElement.closest("details")) group.open = true;
    first.control.scrollIntoView({block:"center"});
    first.control.focus({preventScroll:true});
  } else error.focus();
}

function validate(step = null) {
  const patient = request.patient;
  const issues = [];
  const add = (owner,key,message) => issues.push({owner,key,message});
  if (step === null || step === 0) {
    if (controlFor(patient, "age_years")?.control.validity.badInput) add(patient,"age_years","Укажите возраст числом.");
    if (patient.age_years != null && (!Number.isInteger(patient.age_years) || patient.age_years < 0 || patient.age_years > 130)) {
      add(patient,"age_years","Укажите возраст от 0 до 130 лет целым числом.");
    }
    for (const row of patient.diagnoses ?? []) {
      if ((row.icd10 || row.stage || row.grade) && !/^[A-Z][0-9]{2}(?:\.[0-9A-Z]{1,4})?$/.test(row.icd10 ?? "")) {
        add(row,"icd10","Выберите диагноз из списка или укажите код МКБ-10 из выписки.");
      }
    }
  }
  if ((step === null || step === 1) && !noMedications.has(patient)) {
    for (const row of patient.medications ?? []) {
      const regimen = row.regimen;
      for (const [owner,key] of [[regimen,"administrations_per_day"], [regimen,"duration_days"]]) {
        if (owner?.[key] != null && Number(owner[key]) <= 0) add(owner,key,"Укажите число больше нуля.");
      }
      const identity = (typeof row.name === "string" && row.name.trim()) || row.rls_substance_id || row.esklp_klp || row.esklp_smnn;
      if (!identity && (row.regimen || row.formulation || row.phase)) add(row,"name","Укажите название препарата или код.");
      for (const dose of row.regimen?.doses ?? []) {
        if (dose.amount != null && !(typeof dose.unit === "string" && dose.unit.trim())) add(dose,"unit","Укажите единицу из назначения.");
        if (dose.amount != null && typeof dose.amount === "number" && dose.amount <= 0) add(dose,"amount","Укажите дозу больше нуля.");
      }
    }
  }
  if (step === null || step === 2) {
    for (const row of patient.observations ?? []) {
      if (row.value != null && !row.code) add(row,"code","Выберите показатель.");
      if (row.value != null && !(typeof row.unit === "string" && row.unit.trim())) add(row,"unit","Укажите единицу из бланка.");
    }
  }
  return issues;
}

function prepared() {
  const data = structuredClone(request);
  const patient = data.patient;
  const original = request.patient;
  if (Array.isArray(patient.diagnoses)) {
    patient.diagnoses = patient.diagnoses.filter((item,index) => !draftRows.has(original.diagnoses[index]) ||
      item.icd10 || item.stage || item.grade);
    if (!patient.diagnoses.length && original.diagnoses.length && !patient.diagnoses_complete) delete patient.diagnoses;
  }
  if (noMedications.has(original)) {
    patient.medications = [];
    patient.medication_list_complete = true;
  } else if (Array.isArray(patient.medications)) {
    patient.medications = patient.medications.filter((item,index) => !draftRows.has(original.medications[index]) ||
      (typeof item.name === "string" && item.name.trim()) || item.rls_substance_id || item.esklp_klp || item.esklp_smnn);
    for (const item of patient.medications) {
      const regimen = item.regimen;
      if (!regimen) continue;
      const saved = original.medications.find(row => row.id === item.id)?.regimen;
      if (Array.isArray(regimen.doses)) {
        regimen.doses = regimen.doses.filter((dose,index)=>!draftRows.has(saved.doses[index]) || dose.amount != null);
      }
    }
    if (!patient.medications.length && (original.medications.length || patient.medication_list_complete)) {
      delete patient.medications;
      if (patient.medication_list_complete) patient.medication_list_complete = false;
    }
  } else if (patient.medication_list_complete && patient.medications == null) {
    patient.medication_list_complete = false;
  }
  if (Array.isArray(patient.observations)) {
    patient.observations = patient.observations.filter((item,index)=>!draftRows.has(original.observations[index]) || item.value != null);
  }
  return data;
}

function useData(value, label) {
  const normalized = value && typeof value === "object" && Object.hasOwn(value, "patient") ? value : {patient:value};
  const patient = normalized.patient;
  if (!patient || typeof patient !== "object" || Array.isArray(patient)) throw new Error("В JSON должен быть объект с данными случая.");
  for (const key of ["diagnoses", "observations", "medications"]) {
    if (patient[key] != null && (!Array.isArray(patient[key]) ||
        patient[key].some(row=>!row || typeof row !== "object" || Array.isArray(row)))) {
      throw new Error("Диагнозы, назначения и показатели должны быть списками записей.");
    }
  }
  if (patient.context != null && (typeof patient.context !== "object" || Array.isArray(patient.context))) {
    throw new Error("Клинические уточнения должны быть объектом JSON.");
  }
  if (patient.medications?.some(item=>item.regimen != null &&
      (typeof item.regimen !== "object" || Array.isArray(item.regimen) ||
       (item.regimen.doses != null && (!Array.isArray(item.regimen.doses) ||
        item.regimen.doses.some(dose=>!dose || typeof dose !== "object" || Array.isArray(dose))))))) {
    throw new Error("Режим должен быть объектом, а дозы — списком записей.");
  }
  if (patient.medication_list_complete === true && patient.medications?.length === 0) noMedications.add(patient);
  request = normalized;
  currentReport = undefined;
  currentTherapy = undefined;
  reportRevision = -1;
  editRevision += 1;
  operation += 1;
  busy = false;
  report.replaceChildren();
  byId("case-badge").textContent = label;
  byId("results").setAttribute("aria-busy","false");
  currentStep = 0;
  renderForm();
  reportState("empty");
  setView("data", true);
  fetchOptions();
}

function evidenceControls(item) {
  if (!item.evidence?.length && !Object.keys(item.facts ?? {}).length) return null;
  const details = node("details", "", "evidence");
  const evidenceLabel = "Показать фрагмент КР";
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
  if (fields[key]) return fields[key];
  if (key.startsWith("context.")) return contextLabels[key.slice(8)] ?? "Клинические уточнения";
  if (key.startsWith("observations.")) return fields[key.split(".").slice(0, 2).join(".")] ?? "Анализы и измерения";
  if (key.endsWith(".identity")) return "Название и форма препарата";
  if (key.endsWith(".phase")) return "Начало или продолжение лечения";
  if (key.endsWith(".administrations_per_day")) return "Кратность приёма";
  if (key.endsWith(".route")) return "Путь введения";
  if (key.endsWith(".duration_days")) return "Длительность лечения";
  if (key.includes(".regimen")) return "Доза и единицы";
  return key;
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
  if (item.code === "target_inside" || item.code === "target_outside") {
    const measured = item.facts.measurement;
    const value = Number(measured.value).toLocaleString("ru-RU");
    const bounds = item.facts.bounds.map(item => item.toLocaleString("ru-RU")).join("–");
    result.append(node("p", "Значение " + value + " · Диапазон по КР " + bounds + " · " +
      (item.facts.outside ? "вне диапазона" : "в диапазоне"), "notes"));
  }
  if (item.completed !== null && item.completed !== undefined) {
    result.append(node("p", item.completed ? "Выполнение указано" : "Сведения о выполнении отсутствуют", "notes"));
  }
  if (item.missing_fields.length) {
    const corrections = node("div", "", "corrections");
    item.missing_fields.forEach(path => {
      const label = labelFor(path);
      const action = button(item.missing_fields.length === 1 ? "Уточнить данные" : label,
        () => jumpToMissing(path, item), "clarify");
      action.setAttribute("aria-label", "Уточнить данные — " + label);
      if (item.missing_fields.length === 1) corrections.append(node("span", label));
      corrections.append(action);
    });
    result.append(corrections);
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
    node("p", value.clinical_review === "expert_reviewed" ?
      "Для этой версии зафиксирована экспертная проверка." :
      "Клиническая экспертная проверка этой версии пока не зафиксирована.", "notes"),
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
  if (value.diagnoses.length) {
    const lookup = node("div", "", "reference-shortcuts");
    lookup.append(node("p", "Найти КР по МКБ-10"));
    for (const code of value.diagnoses) {
      const anchor = node("a", code);
      anchor.href = "/guidelines?query=" + encodeURIComponent(code);
      anchor.target = "_blank";
      anchor.rel = "noopener noreferrer";
      lookup.append(anchor);
    }
    scope.append(lookup);
  }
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
    reportSection("Данные для уточнения", "missing", value.missing_data, findingCard, "Дополнительные сведения по проверенным тезисам не запрошены."),
    ...(currentTherapy ? [renderTherapy(currentTherapy, {
      node, button, evidenceControls, jumpToMissing, scenario: openScenario, original: baselineScenario?.report, restore: restoreScenario,
    })] : []),
    reportSection("Противоречия между КР", "conflicts", value.conflicts),
    reportSection("Возможные пропуски в терапии", "gaps", value.gaps),
    reportSection("Назначения без найденного основания", "unconfirmed", value.unconfirmed_medications ?? []),
    reportSection("Немедикаментозные меры", "lifestyle", value.lifestyle),
    reportSection("Применимые положения КР", "applicable", value.applicable_recommendations ?? []),
    scope, checklist);
}


function jumpToMissing(path, finding) {
  const patient = request.patient;
  const [group, key] = path.split(".");
  let binding;
  let step = 0;
  if (group === "observations") {
    step = 2;
    let item = patient.observations?.find(row => row.code === key);
    if (!item && key) {
      const expected = indicators[key];
      item = {code:key, kind:expected?.[2] ?? "lab", value:null};
      draftRows.add(item);
      (patient.observations ??= []).push(item);
      renderForm();
    }
    binding = item && controlFor(item, item.value != null && !item.unit ? "unit" : "value");
  } else if (group === "medications") {
    step = 1;
    const item = patient.medications?.find(row => path.startsWith("medications." + row.id + "."));
    const field = item && path.slice(("medications." + item.id + ".").length);
    if (item && field !== "identity") {
      const regimen = item.regimen ?? pendingRegimens.get(item);
      const parts = field.split(".");
      if (parts[0] === "regimen") {
        binding = controlFor(regimen, parts[1]) ??
          bindings.find(entry => entry.owner === regimen?.doses?.[0] && entry.key === "amount");
        if (!binding && parts[1] === "doses") {
          binding = bindings.find(entry => entry.key === "amount" && entry.control.closest(".entry")?.contains(controlFor(item,"name")?.control));
        }
      } else binding = controlFor(item, parts[0]);
    }
    binding ??= item && controlFor(item, "name");
  } else if (group === "diagnosis") {
    const code = finding.facts?.[path]?.icd10 ?? finding.facts?.icd?.[0];
    binding = controlFor(patient.diagnoses?.find(item => item.icd10 === code) ?? patient.diagnoses?.[0], key);
  } else if (group === "context") {
    binding = controlFor(patient.context ?? pendingContexts.get(patient), key);
  } else {
    binding = controlFor(patient, group);
  }
  goToStep(step, !binding);
  if (binding) reveal(binding);
  else if (group === "medications" || group === "diagnoses") {
    byId("form").querySelector('[data-list="' + group + '"]')?.focus();
  }
}

function failureMessage(issue) {
  if (issue.type === "extra_forbidden") return "Это поле не предусмотрено форматом случая.";
  if (issue.type === "missing") return "Заполните это поле.";
  if (issue.type === "literal_error") return "Выберите один из доступных вариантов.";
  if (issue.type === "greater_than") return "Укажите число больше " + issue.ctx.gt + ".";
  if (issue.type === "less_than_equal") return "Укажите число не больше " + issue.ctx.le + ".";
  if (issue.type === "too_long") return "В списке слишком много записей.";
  return "Проверьте значение и формат.";
}

function reportValidation(issues, submitted) {
  const patient = request.patient;
  const points = issues.map(issue => {
    const [body, scope, group, index, section, field, doseIndex, doseField] = issue.loc;
    let owner = patient;
    let key = group;
    if (body !== "body" || scope !== "patient") return {message: failureMessage(issue)};
    if (group === "context") {
      owner = patient.context;
      key = index;
    } else if (typeof index === "number") {
      const sent = submitted.patient[group]?.[index];
      if (group === "medications") {
        owner = patient.medications?.find(row => row.id === sent?.id);
      } else {
        const matchKey = group === "diagnoses" ? "icd10" : "code";
        owner = patient[group]?.filter(row => row[matchKey] === sent?.[matchKey])[0];
      }
      key = section;
      if (section === "regimen") {
        owner = owner?.regimen;
        key = field;
        if (field === "doses" && typeof doseIndex === "number") {
          owner = owner?.doses?.filter(dose => dose.amount != null)[doseIndex];
          key = doseField;
        }
      }
    }
    return {owner, key, message:failureMessage(issue)};
  });
  const first = points.map(point => point.owner && controlFor(point.owner, point.key)).find(Boolean);
  if (first) reveal(first);
  showIssues(points);
}

async function submit() {
  if (busy) return;
  setView("data");
  clearErrors();
  const issues = validate();
  if (issues.length) {
    const first = controlFor(issues[0].owner, issues[0].key);
    if (first) reveal(first);
    showIssues(issues);
    return;
  }
  const submitted = prepared();
  const call = ++operation;
  const revision = editRevision;
  busy = true;
  byId("results").setAttribute("aria-busy","true");
  goToStep(3);
  setView("report", true);
  reportState("loading");
  try {
    const response = await fetch("/api/v1/analyses/extended", {
      method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(submitted),
    });
    const data = await response.json();
    if (call !== operation || revision !== editRevision) return;
    if (response.status === 422 && Array.isArray(data.detail)) {
      reportState("error");
      goToStep(3);
      reportValidation(data.detail, submitted);
    } else if (!response.ok) {
      reportState("error");
      goToStep(3);
      showError(response.status === 404 ? "Выбранная версия базы недоступна." :
        "Сервис не завершил проверку. Введённые данные сохранены. Повторите проверку.");
    } else {
      currentTherapy = data;
      currentReport = data.analysis;
      reportRevision = revision;
      renderReport(currentReport);
      reportState("ready");
      setView("report", true);
    }
  } catch {
    if (call !== operation || revision !== editRevision) return;
    reportState("error");
    goToStep(3);
    showError("Не удалось получить ответ от сервиса. Введённые данные сохранены. Повторите проверку.");
  } finally {
    if (call === operation) {
      busy = false;
      byId("results").setAttribute("aria-busy","false");
      if (revision !== editRevision) reportState(currentReport ? "stale" : "empty");
      updateActions();
    }
  }
}

function closeUtilities() {
  byId("restart").closest("details").open = false;
}

function startCase(value = {patient:{}}, name = "Новый случай") {
  baselineScenario = undefined;
  byId("welcome-message").hidden = true;
  closeUtilities();
  useData(value, name);
}

function showImportError(message) {
  if (document.body.dataset.view === "home") {
    const notice = byId("welcome-message");
    notice.hidden = false;
    notice.textContent = message;
  } else {
    setView("data", true);
    showError(message);
  }
}

function parseCase(text) {
  try {
    return JSON.parse(text);
  } catch {
    throw new Error("Не удалось прочитать JSON. Проверьте кавычки, запятые и скобки.");
  }
}

function download(value, filename) {
  if (!value || reportRevision !== editRevision) return;
  const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], {type:"application/json"}));
  const link = node("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function openScenario(id, option, exact) {
  const snapshot = prepared();
  const copy = structuredClone(snapshot);
  const position = copy.patient.medications?.findIndex(row => row.id === id);
  if (position === undefined || position < 0 || !currentTherapy) return;
  baselineScenario ??= {input:snapshot, report:currentTherapy, label:byId("case-badge").textContent};
  const old = copy.patient.medications[position];
  const replacement = {id, name:option.label};
  if (exact) {
    if (old.regimen) replacement.regimen = old.regimen;
    if (old.phase) replacement.phase = old.phase;
  }
  copy.patient.medications[position] = replacement;
  if (currentTherapy.therapy_version) copy.therapy_version = currentTherapy.therapy_version;
  useData(copy, "Вариант схемы");
  goToStep(exact ? 3 : 1, true);
}

function restoreScenario() {
  const saved = baselineScenario;
  if (!saved) return;
  baselineScenario = undefined;
  useData(saved.input, saved.label);
  currentTherapy = saved.report;
  currentReport = saved.report.analysis;
  reportRevision = editRevision;
  renderReport(currentReport);
  reportState("ready");
  setView("report", true);
}

byId("new-case").addEventListener("click", () => startCase());
byId("restart").addEventListener("click", () => startCase());
async function openDemo(event) {
  const control = event.currentTarget;
  const call = ++operation;
  const notice = byId("welcome-message");
  const demoKind = {"demo-therapy": ["/therapy", "Учебный пример с взаимодействиями"],
                    "demo-gout": ["/gout", "Учебный пример с подагрой"]}[control.id] ?? ["","Учебный пример"];
  control.disabled = true;
  notice.hidden = false;
  notice.textContent = "Загружается пример…";
  try {
    const response = await fetch("/api/v1/demo" + demoKind[0]);
    if (!response.ok) throw new Error();
    const example = await response.json();
    if (call === operation) startCase(example, demoKind[1]);
  } catch {
    if (call === operation) notice.textContent = "Не удалось открыть пример. Попробуйте ещё раз.";
  } finally {
    control.disabled = false;
  }
}
byId("demo").addEventListener("click", openDemo);
byId("demo-therapy").addEventListener("click", openDemo);
byId("demo-gout").addEventListener("click", openDemo);

for (const link of document.querySelectorAll("a[data-view]")) {
  link.addEventListener("click", event => {
    event.preventDefault();
    const view = document.body.dataset.view;
    if (view === "home") {
      if (link.dataset.view === "data") startCase();
      else byId("welcome-title").focus();
      return;
    }
    closeUtilities();
    setView(link.dataset.view, true);
  });
}

byId("back").addEventListener("click", () => goToStep(currentStep - 1, true));
byId("analyze").addEventListener("click", () => {
  const view = document.body.dataset.view;
  if (view === "data" && currentStep < 3) {
    clearErrors();
    const issues = validate(currentStep);
    if (issues.length) showIssues(issues);
    else goToStep(currentStep + 1, true);
  } else if (view === "report" && reportRevision === editRevision) {
    goToStep(3, true);
  } else submit();
});

byId("import-action").addEventListener("click", () => byId("import").click());
byId("import").addEventListener("change", async event => {
  const control = event.currentTarget;
  const file = control.files?.[0];
  if (!file) return;
  const call = operation;
  closeUtilities();
  try {
    const contents = await file.text();
    if (call !== operation) return;
    startCase(parseCase(contents), "Импортированный случай");
    goToStep(3, true);
  } catch (problem) {
    showImportError(problem.message);
  } finally {
    control.value = "";
  }
});

const dialog = byId("json-dialog");
byId("json-mode").addEventListener("click", () => {
  closeUtilities();
  json.value = JSON.stringify(prepared(), null, 2);
  byId("json-error").hidden = true;
  dialog.showModal();
  json.focus();
});
byId("json-close").addEventListener("click", () => dialog.close());
dialog.addEventListener("close", () => document.querySelector(".utilities > summary").focus());
byId("json-apply").addEventListener("click", () => {
  try {
    startCase(parseCase(json.value), "Случай из JSON");
    dialog.close();
    requestAnimationFrame(() => goToStep(3, true));
  } catch (problem) {
    const notice = byId("json-error");
    notice.hidden = false;
    notice.textContent = problem.message;
    json.focus();
  }
});
byId("report-nav").querySelector('a[href="#sources"]').addEventListener("click", () => { byId("sources").open = true; });
byId("export").addEventListener("click", () => download(currentReport, "verdict-report.json"));
byId("export-therapy").addEventListener("click", () => download(currentTherapy, "verdict-therapy-report.json"));
reportState("empty");
