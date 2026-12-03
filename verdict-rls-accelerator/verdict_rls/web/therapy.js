
const captions = {
  supported:"Сочетание описано в источнике", insufficient_data:"Нужно уточнить данные",
  not_applicable:"Условия источника не выполнены", not_found:"В проверенной базе сведений нет",
  conflicting_sources:"Источники расходятся",
};

const SVG = "http://www.w3.org/2000/svg";

function svgElement(tag, attributes = {}) {
  const shape = document.createElementNS(SVG, tag);
  for (const [key, value] of Object.entries(attributes)) shape.setAttribute(key, value);
  return shape;
}

function visualizeGraph(graph, pairs) {
  if (graph.medications.length > 18 || graph.ingredients.length > 24) return null;
  const height = Math.max(graph.medications.length, graph.ingredients.length) * 55 + 62;
  const graphic = svgElement("svg", {viewBox:"0 0 680 " + height, role:"img",
    "aria-label":"Граф состава назначений и связей между веществами", class:"therapy-visual"});
  const drugY = new Map(graph.medications.map((item, index) => [item.id, 59 + 55 * index]));
  const ingredientY = new Map(graph.ingredients.map((item, index) => [item.id, 59 + 55 * index]));
  const markers = svgElement("defs");
  const arrow = svgElement("marker", {id:"therapy-arrow", markerWidth:6, markerHeight:6, viewBox:"0 0 6 6",
    refX:5, refY:3, orient:"auto-start-reverse"});
  arrow.append(svgElement("path", {d:"M0 0 L6 3 L0 6 Z", class:"therapy-arrow"}));
  markers.append(arrow);
  graphic.append(markers);
  for (const drug of graph.medications) {
    for (const ingredient of drug.ingredients) {
      const start = drugY.get(drug.id), end = ingredientY.get(ingredient);
      graphic.append(svgElement("path", {class:"therapy-component-line", d:
        "M208 " + start + " C245 " + start + ",245 " + end + ",280 " + end}));
    }
  }
  for (const [index,pair] of pairs.entries()) {
    const directed = pair.findings.find(item => item.direction !== "unspecified");
    const keys = directed?.direction === "right_to_left" ? [...directed.ingredients].reverse() :
      directed?.ingredients ?? pair.ingredients;
    const start = ingredientY.get(keys[0]), end = ingredientY.get(keys[1]);
    const bend = 490 + (index % 9) * 17;
    const stroke = svgElement("path", {class:"therapy-interaction-line", d:
      "M476 " + start + " C" + bend + " " + start + "," + bend + " " + end + ",476 " + end});
    if (directed) stroke.setAttribute("marker-end", "url(#therapy-arrow)");
    if (directed?.direction === "bidirectional") stroke.setAttribute("marker-start", "url(#therapy-arrow)");
    const title = svgElement("title");
    title.textContent = pair.labels.join(" + ") + " — " + captions[pair.state];
    stroke.append(title);
    graphic.append(stroke);
  }
  for (const [label, x] of [["Назначения",16],["Действующие вещества",280],["Связи",508]]) {
    const title = svgElement("text", {x,y:22,class:"therapy-graph-label"});
    title.textContent = label;
    graphic.append(title);
  }
  const appendNodes = (items, positions, x, width) => {
    for (const item of items) {
      const y = positions.get(item.id);
      const group = svgElement("g", {class:"therapy-node"});
      group.append(svgElement("rect", {x, y:y-19, width, height:38, rx:6}));
      const label = svgElement("text", {x:x+9,y:y+5});
      label.textContent = item.label.length > 23 ? item.label.slice(0,22) + "…" : item.label;
      const title = svgElement("title");
      title.textContent = item.label;
      group.append(label, title);
      graphic.append(group);
    }
  };
  appendNodes(graph.medications, drugY, 16, 192);
  appendNodes(graph.ingredients, ingredientY, 280, 196);
  return graphic;
}

export function renderTherapy(value, helpers) {
  const {node, button, evidenceControls, jumpToMissing, scenario, original, restore} = helpers;
  const section = node("section", "", "report-section therapy-section");
  section.id = "therapy";
  section.append(node("h3", "Взаимодействия и дублирование", "section-title"));
  if (value.therapy_version) {
    section.append(node("p", "Снимок взаимодействий " + value.therapy_version + " · оценка по сохранённым фрагментам.", "notes"));
  }
  if (!value.therapy_version) section.append(node("p", "Для выбранной версии КР граф взаимодействий не установлен.", "notes"));
  if (!value.medication_list_complete || value.unresolved_medications.length) {
    section.append(node("p", "Область проверки ограничена подтверждённым составом введённых назначений.", "notes"));
  }
  if (original) {
    const comparison = node("section", "", "therapy-detail");
    const count = report => report.interactions.filter(item => item.state === "supported").length;
    comparison.append(node("h4", "Сравнение с исходной схемой"),
      node("p", "Пары с найденными сведениями — было " + count(original) + ", стало " + count(value) + ".", "notes"),
      node("p", "Повторения вещества — было " + original.duplicates.length + ", стало " + value.duplicates.length + ".", "notes"),
      node("p", "Расхождения по КР — было " + original.analysis.medications.filter(item => item.verdict === "deviates").length +
        ", стало " + value.analysis.medications.filter(item => item.verdict === "deviates").length + ".", "notes"),
      button("Вернуть исходную схему", restore, "quiet"));
    section.append(comparison);
  }
  const medications = new Map(value.graph.medications.map(item => [item.id, item.label]));
  const duplicates = value.duplicates;
  for (const duplicate of duplicates) {
    const item = node("article", "", "card");
    item.append(node("h4", "Повторяется действующее вещество — " + duplicate.label),
      node("p", duplicate.medication_labels.join(" · "), "notes"));
    const evidence = evidenceControls(duplicate);
    if (evidence) item.append(evidence);
    section.append(item);
  }
  const pairName = pair => pair.labels.join(" + ");
  const detail = pair => {
    const item = node("article", "", "card therapy-pair");
    item.append(node("h4", pairName(pair)), node("p", captions[pair.state], "notes"));
    item.append(node("p", pair.medication_ids.map(id => medications.get(id) ?? id).join(" · "), "notes"));
    if (pair.within_same_medication) item.append(node("p", "Есть в составе одной комбинации.", "notes"));
    for (const finding of pair.findings) {
      const row = node("section", "", "therapy-detail");
      const directions = {left_to_right:" → ", right_to_left:" ← ", bidirectional:" ↔ "};
      row.append(node("h4", finding.title), node("p", finding.effect +
        (directions[finding.direction] ? " · " + finding.labels.join(directions[finding.direction]) : ""), "notes"));
      if (finding.state !== "supported") row.append(node("p", captions[finding.state], "notes"));
      for (const field of finding.missing_fields) {
        row.append(button("Уточнить данные", () => jumpToMissing(field, finding), "clarify"));
      }
      const evidence = evidenceControls(finding);
      if (evidence) row.append(evidence);
      item.append(row);
    }
    return item;
  };
  const relevant = value.interactions.filter(pair => pair.findings.length);
  const uncovered = value.interactions.filter(pair => !pair.findings.length);
  for (const pair of relevant) section.append(detail(pair));
  if (!relevant.length && !duplicates.length && value.therapy_version) {
    section.append(node("p", value.pair_count ? "Для этих пар в проверенном снимке сведений нет." :
      "Для проверки взаимодействий нужны хотя бы два распознанных вещества.", "notes"));
  }
  if (uncovered.length) {
    const rest = node("details", "", "editor-group");
    rest.append(node("summary", "Пары без сведений в базе — " + (value.pair_count - relevant.length)));
    rest.addEventListener("toggle", () => {
      if (!rest.open || rest.dataset.loaded) return;
      rest.dataset.loaded = "1";
      const keys = node("ul", "", "therapy-list");
      for (const item of uncovered) keys.append(node("li", pairName(item)));
      rest.append(keys);
      if (value.pair_count > value.returned_pair_count) {
        rest.append(node("p", "Показаны первые пары без сведений. Все найденные связи включены.", "notes"));
      }
    });
    section.append(rest);
  }
  if (value.graph.medications.length) {
    const graph = node("details", "", "editor-group therapy-graph");
    graph.append(node("summary", "Показать граф назначений"));
    const graphic = visualizeGraph(value.graph, relevant);
    if (graphic) graph.append(graphic);
    const labels = new Map(value.graph.ingredients.map(entry => [entry.id, entry.label]));
    const drugs = node("ul", "", "therapy-network");
    for (const row of value.graph.medications) {
      const item = node("li");
      item.append(node("strong", row.label),
        node("span", row.ingredients.length ? "→ " + row.ingredients.map(key => labels.get(key)).join(" + ") : "Состав требует уточнения"));
      drugs.append(item);
    }
    graph.append(drugs);
    if (relevant.length) {
      const edges = node("div", "", "therapy-edges");
      const selected = node("div");
      selected.setAttribute("aria-live", "polite");
      for (const pair of relevant) {
        edges.append(button(pairName(pair), event => {
          for (const other of edges.querySelectorAll("button")) other.setAttribute("aria-pressed", "false");
          event.currentTarget.setAttribute("aria-pressed", "true");
          selected.replaceChildren(detail(pair));
        }, "quiet"));
        edges.lastElementChild.setAttribute("aria-pressed", "false");
      }
      if (graphic) {
        const paths = [...graphic.querySelectorAll(".therapy-interaction-line")];
        paths.forEach((path, index) => path.addEventListener("click", () => edges.children[index].click()));
      }
      graph.append(node("h4", "Связи между веществами"), edges, selected);
    }
    section.append(graph);
  }
  for (const row of value.medication_options) {
    const options = node("details", "", "editor-group therapy-options");
    options.append(node("summary", "Варианты для «" + row.label + "»"));
    if (!row.exact.length && !row.alternatives.length) {
      options.append(node("p", "Для этой позиции в выпуске нет подтверждённых вариантов.", "notes"));
    }
    if (row.exact.length) options.append(node("h4", "Совпадение состава, дозировки и формы"));
    for (const option of row.exact) {
      const item = node("div", "", "therapy-detail");
      item.append(node("p", option.label));
      const evidence = evidenceControls(option);
      if (evidence) item.append(evidence);
      item.append(button("Проверить вариант схемы", () => scenario(row.medication_id, option, true), "quiet"));
      options.append(item);
    }
    if (row.alternatives.length) options.append(node("h4", "Варианты из применимых КР"));
    for (const option of row.alternatives) {
      const item = node("div", "", "therapy-detail");
      item.append(node("p", option.label));
      item.append(node("p", option.kind === "consider" ? "Может рассматриваться" : "Рекомендуется в применимом тезисе", "notes"));
      const evidence = evidenceControls(option);
      if (evidence) item.append(evidence);
      if (option.product) item.append(button("Проверить вариант схемы", () => scenario(row.medication_id, option, false), "quiet"));
      options.append(item);
    }
    section.append(options);
  }
  if (value.sources.length) {
    const scope = node("details", "", "editor-group");
    scope.append(node("summary", "Область проверки взаимодействий"));
    for (const row of value.sources) {
      const link = node("a", row.title);
      link.href = row.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      const line = node("p", "", "notes");
      line.append(link);
      if (row.note) line.append(" · " + row.note);
      scope.append(line);
    }
    section.append(scope);
  }
  return section;
}
