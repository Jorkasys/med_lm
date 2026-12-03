
const byId = id => document.getElementById(id);
const status = byId("editor-status");
const text = byId("draft-json");
let source;

function node(tag, value) {
  const item = document.createElement(tag);
  item.textContent = value;
  return item;
}

async function request(path, data) {
  const response = await fetch(path, {
    method: data === undefined ? "GET" : "POST",
    headers:{"Content-Type":"application/json","X-Editor-Key":byId("access-key").value},
    body:data === undefined ? undefined : JSON.stringify(data),
  });
  const result = await response.json();
  if (!response.ok) {
    const detail = result.detail;
    throw new Error(Array.isArray(detail) ?
      detail.map(item => item.loc.join(".") + " — " + item.msg).join("; ") : detail);
  }
  return result;
}

function read() {
  try {
    return JSON.parse(text.value);
  } catch {
    throw new Error("Проверьте синтаксис JSON черновика.");
  }
}

function show(action, run) {
  byId(action).addEventListener("click", async event => {
    const control = event.currentTarget;
    control.disabled = true;
    status.textContent = "Выполняется…";
    try {
      await run();
      status.textContent = "Готово.";
    } catch (error) {
      status.textContent = error.message || "Не удалось выполнить действие.";
    } finally {
      control.disabled = false;
    }
  });
}

function selected() {
  return {section:byId("source-section").value, locator:byId("source-locator").value.trim(),
          quote:byId("source-quote").value.trim()};
}

show("open-source", async () => {
  const id = byId("source-revision").value.trim();
  source = await request("/api/v1/editor/source/" + encodeURIComponent(id));
  byId("source-context").textContent = source.title + (source.archived ? " · Архивная редакция" : "");
  const control = byId("source-section");
  control.replaceChildren(new Option("Выберите раздел", ""), ...source.sections.map(row => new Option(row.title, row.id)));
  control.disabled = false;
  byId("source-preview").textContent = "";
});

byId("source-section").addEventListener("change", async event => {
  const section = event.currentTarget.value;
  byId("source-preview").textContent = "";
  if (!section || !source) return;
  try {
    const result = await request("/api/v1/editor/source/" + encodeURIComponent(source.revision) +
      "?section=" + encodeURIComponent(section));
    if (event.target.value === section && result.revision === source.revision) {
      byId("source-preview").textContent = result.sections.find(item => item.id === section).text;
    }
  } catch (error) {
    status.textContent = error.message;
  }
});

show("add-fragment", async () => {
  const picked = selected();
  if (!source || !picked.section || !picked.locator || !picked.quote) {
    throw new Error("Откройте редакцию и укажите раздел, локатор и цитату.");
  }
  const value = text.value.trim() ? read() : {
    revision:source.revision, source_sha256:source.sha256, fragments:[],
    rule:{id:"draft.example",title:"Название проверяемого тезиса",kind:"regimen",
      when:{field:"age_years",op:"gte",value:18},regimen:{ingredient:"metformin",daily_mg_max:1000}},
    trials:[],
  };
  if (value.revision !== source.revision || value.source_sha256 !== source.sha256) {
    throw new Error("Цитаты к одному правилу должны относиться к выбранной редакции.");
  }
  value.fragments.push(picked);
  text.value = JSON.stringify(value, null, 2);
});

show("draft-sample", async () => {
  const result = await fetch("/api/v1/demo/draft");
  if (!result.ok) throw new Error("Учебный черновик недоступен.");
  text.value = JSON.stringify(await result.json(), null, 2);
});

show("trial-run", async () => {
  const result = await request("/api/v1/editor/preview", read());
  const output = byId("draft-results");
  output.replaceChildren(node("p", result.ready_for_review ? "Учебные проверки пройдены. Черновик готов к сверке." :
    "Есть незавершённые проверки."), node("p", "Хеш черновика — " + result.draft_sha256));
  if (result.missing_trial_kinds.length) {
    output.append(node("p", "Нужны сценарии — " + result.missing_trial_kinds.join(", ")));
  }
  const list = node("ul", "");
  for (const trial of result.trials) {
    list.append(node("li", trial.name + " — " + (trial.passed ? "пройден" : "требует правки") +
      (trial.findings.length ? " · " + trial.findings.join(", ") : "")));
  }
  output.append(list);
  for (const evidence of result.evidence) {
    const link = node("a", evidence.title + " · " + evidence.locator);
    link.href = evidence.url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    const line = node("p", "");
    line.append(link);
    output.append(line, node("blockquote", evidence.quote));
  }
});

show("compare-draft", async () => {
  const id = byId("compare-id").value.trim();
  const result = await request("/api/v1/editor/compare/" + encodeURIComponent(id), read());
  const wording = {same_context:"Контекст совпадает",needs_context_review:"Нужна сверка контекста",
                   changed_or_missing:"Фрагмент изменился или отсутствует"};
  const list = node("ul", "");
  for (const item of result.fragments) list.append(node("li", item.locator + " — " + wording[item.state]));
  byId("draft-results").replaceChildren(node("h3", result.title + " · " + result.revision), list);
});

show("model-draft", async () => {
  if (!source) throw new Error("Сначала откройте редакцию.");
  const result = await request("/api/v1/editor/model-draft", {
    revision:source.revision, source_sha256:source.sha256, fragment:selected(), model:byId("model-name").value.trim(),
  });
  byId("model-result").textContent = JSON.stringify(result.draft, null, 2);
});

show("export-draft", async () => {
  const value = read();
  const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], {type:"application/json"}));
  const link = node("a", "");
  link.href = url;
  link.download = "verdict-rule-draft.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});

show("load-candidates", async () => {
  const result = await request("/api/v1/editor/candidates");
  byId("candidate-list").replaceChildren(...result.candidates.map(item => node("li",
    item.ingredients.join(" + ") + " · общие соседи — " + item.shared_neighbours.join(", "))));
  if (!result.candidates.length) byId("candidate-list").append(node("li", "В текущем снимке нет кандидатов."));
});
