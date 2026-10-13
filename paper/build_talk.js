// Conference talk for the VERDICT paper (≈5 min, formal scientific style).
// Build:  node build_talk.js   →  VERDICT_conference_talk.pptx
// Structure: 1 — problem statement; 2 — solution plan; 3 — implementation (LLM architecture,
// belief model, mathematical justification of the metric); 4 — results and their validity.
// All experimental numbers are read from ../artifacts/tables; speaker script is in the notes.
const fs = require('fs');
const path = require('path');
const pptxgen = require('pptxgenjs');

const TAB = path.join(__dirname, '..', 'artifacts', 'tables');
const OUT = path.join(__dirname, 'VERDICT_conference_talk.pptx');

// --------------------------------------------------------------------------- data
function readCSV(name) {
  const lines = fs.readFileSync(path.join(TAB, name), 'utf8').trim().split(/\r?\n/);
  const head = lines[0].split(',');
  return lines.slice(1).map((l) => {
    const cells = l.split(',');
    const row = {};
    head.forEach((h, i) => { const v = cells[i]; row[h] = (v !== '' && !isNaN(+v)) ? +v : v; });
    return row;
  });
}
const readJSON = (name) => JSON.parse(fs.readFileSync(path.join(TAB, name), 'utf8'));

const gs = readJSON('graph_stats.json');
const cal = readJSON('calibration.json');
const epi = readJSON('epistemic_negatives_check.json');
const bsep = readJSON('belief_separation.json');
const hard = readJSON('hard_negative_difficulty.json');
const exv = readJSON('extraction_validation.json');
const rob = readJSON('extraction_robustness_summary.json');
const ms = Object.fromEntries(readCSV('multiseed_verification.csv').map((r) => [r.metric, r]));
const pk = readCSV('per_kind_verdicts.csv');
const cold = readCSV('coldstart.csv');
const abl = readCSV('ablation.csv');
const cost = readCSV('cost_sensitivity.csv');
const lad = Object.fromEntries(readCSV('stage3_ladder.csv').map((r) => [r.rung, r]));
const llm = Object.fromEntries(readCSV('llm_free_text_eval.csv').map((r) => [r.metric, r]));
const ru = readCSV('ru_linking_ablation.csv');

const num = (x, d = 3) => x.toFixed(d).replace('.', ',');
const pct = (x, d = 1) => (100 * x).toFixed(d).replace('.', ',') + ' %';
const int = (x) => Math.round(x).toLocaleString('ru-RU');
const pm = (k, d = 3) => `${num(ms[k].method_mean, d)} ± ${num(ms[k].method_std, d)}`;
const bl = (k, d = 3) => num(ms[k].baseline_mean, d);
const coldAt = (k, prof = 'label') => cold.find((r) => r.budget_k === k && r.profile === prof);
const ablAt = (f) => abl.find((r) => Math.abs(r.remove_frac - f) < 1e-9);
const kind = (sys, k) => pk.find((r) => r.system === sys && r.item_kind === k);

const N = {
  V: gs.V, E: gs.E_unique_pairs, rows: gs.E_typed_statements, pairs: gs.possible_pairs,
  covered: gs.covered_pct / 100, uncovered: gs.uncovered_pct / 100, triples: gs.triples_possible,
  noNode: gs.medicine_reference_coverage.fraction_without_node,
  band: cal.operating_band, ece: cal.ece_completion_only, beliefAuroc: bsep.belief_auroc,
  c0: coldAt(0), cctl: coldAt(0, 'no_label'),
  costMin: Math.min(...cost.map((r) => r.ratio)), costMax: Math.max(...cost.map((r) => r.ratio)),
  costAlways: cost.every((r) => r.method < r.baseline),
};
// constants measured once by the protocol audit (AUDIT_2026-09.md, §2.1) and by tests.py
const AUDIT = { seenBelief: 0.22, unseenBelief: 0.48, tests: 65, gradErr: '6,5·10⁻¹¹' };
const LLMCFG = { base: 'Qwen2.5-3B-Instruct', layers: 36, d: 2048, r: 16, alpha: 32, params: 29933568,
  train: 1800, val: 200, epochs: 3, lr: '2·10⁻⁴' };

// --------------------------------------------------------------------------- style
const NAVY = '1F3A5F', STEEL = '4A6583', TEXT = '1F2933', MUTED = '5F6B7A', FAINT = 'A3ADB8';
const PANEL = 'F4F6F8', RULE = 'D3DAE3', HEAD = 'E8EDF3', LIGHT = 'B8C4D2', BRICK = '8C3B32';
const HF = 'Cambria', BF = 'Calibri', MF = 'Cambria Math';
const W = 13.333, H = 7.5, M = 0.6, CW = W - 2 * M;
const SECTIONS = ['Проблема', 'План', 'Решение', 'Итоги'];

const pres = new pptxgen();
pres.layout = 'LAYOUT_WIDE';
pres.title = 'ВЕРДИКТ — доклад';
pres.subject = 'Верификация утверждений языковой модели о лекарственных взаимодействиях против явно неполного графа';

let slideNo = 0;
const nb = (t) => t.replace(/(\d) %/g, '$1 %').replace(/ = /g, ' = ');
function text(s, t, o) {
  const v = typeof t === 'string' ? nb(t) : t.map((r) => Object.assign({}, r, { text: nb(r.text) }));
  s.addText(v, Object.assign({ fontFace: BF, fontSize: 15, color: TEXT, margin: 0, valign: 'top', isTextBox: true }, o));
}
// mini-markup for formulas: x_{sub}, x^{sup}
function fx(src, base) {
  const runs = [];
  let buf = '';
  const flush = () => { if (buf) runs.push({ text: buf, options: Object.assign({}, base) }); buf = ''; };
  for (let i = 0; i < src.length; i += 1) {
    const c = src[i];
    if ((c === '_' || c === '^') && src[i + 1] === '{') {
      flush();
      let depth = 1, j = i + 2;
      while (j < src.length && depth) { if (src[j] === '{') depth += 1; if (src[j] === '}') depth -= 1; j += 1; }
      runs.push({ text: src.slice(i + 2, j - 1), options: Object.assign({}, base, c === '_' ? { subscript: true } : { superscript: true }) });
      i = j - 1;
    } else buf += c;
  }
  flush();
  return runs;
}
function formula(s, lines, x, y, w, tag, desc, size = 15) {
  const runs = [];
  lines.forEach((ln, i) => {
    const r = fx(ln, { fontFace: MF, fontSize: size, color: TEXT });
    if (i < lines.length - 1) r[r.length - 1].options.breakLine = true;
    runs.push(...r);
  });
  const lh = size / 72 * 1.3;
  s.addText(runs, { x, y, w: w - 0.55, h: lh * lines.length, margin: 0, valign: 'top', isTextBox: true, paraSpaceAfter: 2 });
  text(s, `(${tag})`, { x: x + w - 0.5, y, w: 0.5, h: lh, fontSize: 13, color: MUTED, align: 'right', fontFace: HF });
  let yy = y + lh * lines.length + 0.02;
  if (desc) {
    const lines = Math.max(1, Math.ceil(desc.length * 0.078 / (w - 0.55)));
    const dh = 0.2 * lines + 0.06;
    text(s, desc, { x, y: yy, w: w - 0.55, h: dh, fontSize: 11.5, italic: true, color: MUTED });
    yy += dh + 0.02;
  }
  return yy;
}
function header(s, sec, title) {
  text(s, sec, { x: M, y: 0.36, w: 7.5, h: 0.3, fontSize: 11, bold: true, color: STEEL, charSpacing: 1.5 });
  const cur = parseInt(sec, 10) - 1;          // NaN for appendix slides → no navigator
  const runs = [];
  SECTIONS.forEach((n, i) => {
    runs.push({ text: `${i + 1}. ${n}`, options: { bold: i === cur, color: i === cur ? NAVY : FAINT } });
    if (i < SECTIONS.length - 1) runs.push({ text: '     ', options: { color: FAINT } });
  });
  if (!Number.isNaN(cur)) text(s, runs, { x: W - M - 5.6, y: 0.36, w: 5.6, h: 0.3, fontSize: 10.5, align: 'right' });
  text(s, title, { x: M, y: 0.7, w: CW, h: 0.72, fontFace: HF, fontSize: 26, bold: true, color: NAVY });
}
function footer(s, refs) {
  slideNo += 1;
  if (refs) text(s, refs, { x: M, y: 6.78, w: CW - 0.8, h: 0.26, fontSize: 9.5, italic: true, color: MUTED });
  text(s, 'ВЕРДИКТ: трёхзначная верификация утверждений языковой модели · Графикон-2026', { x: M, y: 7.08, w: 9, h: 0.25, fontSize: 9.5, color: FAINT });
  text(s, String(slideNo), { x: W - M - 0.6, y: 7.08, w: 0.6, h: 0.25, fontSize: 10, color: MUTED, align: 'right' });
}
function slide(sec, title) {
  const s = pres.addSlide();
  s.background = { color: 'FFFFFF' };
  header(s, sec, title);
  return s;
}
function box(s, x, y, w, h, o = {}) {
  s.addShape(pres.shapes.RECTANGLE, { x, y, w, h, fill: { color: o.fill || PANEL }, line: { color: o.line || RULE, width: o.lw || 0.75 } });
}
function badge(s, x, y, d, label, fill = NAVY) {
  s.addShape(pres.shapes.OVAL, { x, y, w: d, h: d, fill: { color: fill }, line: { color: fill, width: 0.5 } });
  text(s, label, { x, y, w: d, h: d, fontSize: Math.round(d * 28), bold: true, color: 'FFFFFF', align: 'center', valign: 'middle', fontFace: HF });
}
function arrow(s, x1, y1, x2, y2, color = STEEL) {
  s.addShape(pres.shapes.LINE, {
    x: Math.min(x1, x2), y: Math.min(y1, y2), w: Math.abs(x2 - x1) || 0.001, h: Math.abs(y2 - y1) || 0.001,
    flipH: x2 < x1, flipV: y2 < y1, line: { color, width: 1.25, endArrowType: 'triangle' },
  });
}
function heading(s, t, x, y, w) {
  text(s, t, { x, y, w, h: 0.34, fontSize: 15, bold: true, color: NAVY, fontFace: HF });
}
function bullets(s, items, x, y, w, h, size = 13.5, after = 6) {
  text(s, items.map((b, i) => (typeof b === 'string'
    ? { text: b, options: { bullet: { indent: 14 }, breakLine: i < items.length - 1 } }
    : { text: b.text, options: Object.assign({ bullet: { indent: 14 }, breakLine: i < items.length - 1 }, b.options) })),
  { x, y, w, h, fontSize: size, paraSpaceAfter: after });
}
function table(s, rows, o) {
  const border = { type: 'solid', pt: 0.75, color: RULE };
  const data = rows.map((r, ri) => r.map((c) => {
    const cell = typeof c === 'object' && c !== null && c.text !== undefined ? c : { text: String(c) };
    const base = ri === 0 && o.header !== false
      ? { bold: true, color: NAVY, fill: { color: HEAD } }
      : { color: TEXT };
    return { text: nb(cell.text), options: Object.assign({ border, valign: 'middle', margin: [3, 6, 3, 6] }, base, cell.options || {}) };
  }));
  s.addTable(data, Object.assign({ fontFace: BF, fontSize: 13, color: TEXT }, o));
}
const quietAxes = () => ({ catGridLine: { style: 'none' }, valGridLine: { style: 'none' } });

// =========================================================================== 1 · Title
{
  const s = pres.addSlide();
  s.background = { color: 'FFFFFF' };
  slideNo += 1;
  text(s, 'Графикон-2026', { x: M, y: 0.6, w: 6, h: 0.35, fontSize: 13, bold: true, color: STEEL, charSpacing: 1.5 });
  text(s, 'Верификация утверждений языковой модели о лекарственных взаимодействиях против явно неполного типизированного графа',
    { x: M, y: 1.35, w: 11.8, h: 1.65, fontFace: HF, fontSize: 30, bold: true, color: NAVY });
  text(s, 'Трёхзначный вердикт и калиброванное воздержание', { x: M, y: 3.1, w: 11, h: 0.5, fontSize: 20, color: STEEL });
  text(s, 'Фамилия И. О.', { x: M, y: 4.45, w: 6.5, h: 0.4, fontSize: 18, bold: true, color: TEXT });
  text(s, 'Наименование организации, город', { x: M, y: 4.9, w: 6.5, h: 0.35, fontSize: 14, color: TEXT });
  text(s, 'artemmatrosov1716@gmail.com', { x: M, y: 5.27, w: 6.5, h: 0.35, fontSize: 14, color: MUTED });
  box(s, 7.9, 4.3, W - M - 7.9, 2.35);
  text(s, 'Структура доклада', { x: 8.15, y: 4.45, w: 4.3, h: 0.35, fontSize: 14, bold: true, color: NAVY, fontFace: HF });
  text(s, ['Постановка проблемы', 'План решения', 'Реализация: архитектура и метрика', 'Итоги и обоснование результатов']
    .map((t, i, a) => ({ text: t, options: { bullet: { type: 'number' }, breakLine: i < a.length - 1 } })),
  { x: 8.15, y: 4.9, w: 4.4, h: 1.6, fontSize: 14, paraSpaceAfter: 4 });
  s.addNotes(
    '[0:00–0:10]  Добрый день. Доклад посвящён проверке ответов языковых моделей о лекарственных взаимодействиях ' +
    'в условиях, когда справочник заведомо неполон. Структура: проблема, план решения, реализация и итоги.');
}

// =========================================================================== 2 · Section 1a
{
  const s = slide('1. ПОСТАНОВКА ПРОБЛЕМЫ', 'Галлюцинации LLM и ограничения метрик их выявления');
  const LW = 5.75;
  heading(s, 'Два типа ошибок в ответе о взаимодействиях', M, 1.6, LW);
  table(s, [
    ['Тип ошибки', 'Пример', 'Последствие'],
    [{ text: 'Фабрикация', options: { bold: true } }, 'утверждение о несуществующем взаимодействии', 'ложная тревога, отказ от нужной терапии'],
    [{ text: 'Опасное отрицание', options: { bold: true } }, '«варфарин и ибупрофен не взаимодействуют»', 'пропуск реального риска кровотечения'],
  ], { x: M, y: 2.05, w: LW, colW: [1.55, 2.25, LW - 3.8], fontSize: 12.5, rowH: [0.36, 0.62, 0.62] });
  text(s, 'Цена ошибок асимметрична: пропуск реального взаимодействия опаснее ложной тревоги. ' +
    'Метрика качества должна это учитывать и допускать честный ответ «неизвестно».',
  { x: M, y: 3.85, w: LW, h: 1.0, fontSize: 13.5 });
  box(s, M, 4.95, LW, 1.55);
  text(s, 'Допущение замкнутого мира', { x: M + 0.2, y: 5.05, w: LW - 0.4, h: 0.3, fontSize: 13, bold: true, color: NAVY });
  formula(s, ['v_{CW}(c) = подтверждено,   если (a, b) ∈ E;', 'v_{CW}(c) = галлюцинация   иначе'], M + 0.2, 5.4, LW - 0.2, '1',
    'отсутствие записи трактуется как ложность утверждения', 14);

  const X = 6.75, RW = W - M - X;
  heading(s, 'Существующие подходы к выявлению', X, 1.6, RW);
  table(s, [
    ['Метод', 'Принцип оценки', 'Неявное допущение'],
    ['SelfCheckGPT [1]', 'согласованность нескольких ответов модели', 'истина не проверяется внешним источником'],
    ['RefChecker [2], FActScore [3]', 'доля утверждений, подтверждённых источником', 'источник полон'],
    ['Верификация с поиском (RAG) [4]', 'сверка с найденными документами', '«не найдено» означает «ложно»'],
  ], { x: X, y: 2.05, w: RW, colW: [1.85, 2.0, RW - 3.85], fontSize: 12, rowH: [0.36, 0.62, 0.62, 0.62] });
  box(s, X, 4.5, RW, 0.75);
  formula(s, ['FActScore = |{c ∈ C : c подтверждено}| / |C|'], X + 0.2, 4.68, RW - 0.2, '2', null, 14);
  text(s, [
    { text: 'Проблема. ', options: { bold: true, color: NAVY } },
    { text: 'Метрики бинарны, не имеют исхода «неизвестно», не калиброваны и штрафуют истинные, но не зафиксированные в источнике факты.' },
  ], { x: X, y: 5.45, w: RW, h: 1.1, fontSize: 13.5 });
  footer(s, '[1] Manakul et al., EMNLP 2023;  [2] Hu et al., arXiv:2405.14486, 2024;  [3] Min et al., EMNLP 2023;  [4] Lewis et al., NeurIPS 2020');
  s.addNotes(
    '[0:10–0:38]  Языковые модели допускают две ошибки: выдумывают взаимодействие или отрицают реальное; второе опаснее. ' +
    'Существующие подходы либо проверяют согласованность ответов самой модели, либо сверяют ответ с источником и считают ' +
    'долю подтверждённых утверждений. Во втором случае всё, чего нет в источнике, считается ложью (формула 1). Такие ' +
    'метрики бинарны, не имеют исхода «неизвестно» и штрафуют истинные, но не записанные факты.');
}

// =========================================================================== 3 · Section 1b
{
  const s = slide('1. ПОСТАНОВКА ПРОБЛЕМЫ', 'Неполнота источника и формальная постановка задачи');
  const LW = 5.75;
  heading(s, 'Характеристики источника', M, 1.6, LW);
  table(s, [
    ['Показатель', 'Значение'],
    ['Веществ |V|', int(N.V)],
    ['Возможных пар C(|V|, 2)', int(N.pairs)],
    ['Пар с записью |E|', `${int(N.E)}  (${pct(N.covered)})`],
    ['Пар без записи', pct(N.uncovered)],
    ['Возможных троек препаратов', int(N.triples)],
    ['Веществ справочника без узла в графе', pct(N.noNode)],
  ], { x: M, y: 2.05, w: LW, colW: [3.65, LW - 3.65], fontSize: 13, rowH: 0.4 });
  text(s, 'Неполнота структурна: сочетания высших порядков не исследованы, у нового препарата нет записей, ' +
    'справочники расходятся между собой. Отсутствие записи — отсутствие знания, а не знание об отсутствии.',
  { x: M, y: 5.05, w: LW, h: 1.5, fontSize: 13.5 });

  const X = 6.75, RW = W - M - X;
  box(s, X, 1.6, RW, 4.5);
  text(s, 'Постановка задачи', { x: X + 0.25, y: 1.75, w: RW - 0.5, h: 0.35, fontSize: 15, bold: true, color: NAVY, fontFace: HF });
  let y = 2.25;
  y = formula(s, ['G = (V, E, τ, δ),   E ⊂ V × V,   τ : E → T,   δ : E → {↑, ↓}'], X + 0.25, y, RW - 0.4, '3',
    'вещества, взаимодействия, тип и направление эффекта', 14);
  y = formula(s, ['c = (a, b, t, d, π),   π ∈ {есть, нет}'], X + 0.25, y + 0.12, RW - 0.4, '4',
    'атомарное утверждение ответа модели', 14);
  y = formula(s, ['v(c) ∈ {подтверждено, противоречит, неизвестно}'], X + 0.25, y + 0.12, RW - 0.4, '5',
    'трёхзначный вердикт вместо бинарного', 14);
  text(s, 'Требуется: построить правило v, которое', { x: X + 0.25, y: y + 0.15, w: RW - 0.5, h: 0.3, fontSize: 13.5, bold: true });
  bullets(s, [
    'не трактует (a, b) ∉ E как ложность утверждения;',
    'минимизирует ожидаемую асимметричную цену ошибки;',
    'обеспечивает заданный селективный риск R ≤ ρ.',
  ], X + 0.25, y + 0.5, RW - 0.5, 1.2, 13.5, 3);
  footer(s);
  s.addNotes(
    `[0:38–1:05]  Граф из ${int(N.V)} вещества покрывает записями лишь ${pct(N.covered)} возможных пар; остальные ` +
    'не «без взаимодействия», а «не изучены». Это структурно: тройки не исследованы, у новых препаратов записей нет. ' +
    'Поэтому задача: для утверждения c вынести один из трёх вердиктов так, чтобы отсутствие записи не считалось ложью, ' +
    'ожидаемая цена ошибки была минимальной, а селективный риск — не выше заданного.');
}

// =========================================================================== 4 · Section 2
{
  const s = slide('2. ПЛАН РЕШЕНИЯ', 'План решения: шесть этапов');
  const steps = [
    ['Типизированный граф', `Извлечение τ и δ из ${int(N.rows)} текстовых описаний правилами-шаблонами; покрытие 99,98 %`, 'G = (V, E, τ, δ)'],
    ['Достройка графа', 'Предсказание связей: структурные и типовые признаки, градиентный бустинг, GraphSAGE; обучение на трудных отрицательных парах', 'оценка s(a, b) для пар вне E'],
    ['Калибровка', 'Изотоническая регрессия на рёбрах, изъятых из подгоночного графа', 'вера p = P(взаимодействие)'],
    ['Разбор ответа LLM', 'Связывание названий с МНН (RU → EN), выделение атомарных утверждений', 'утверждения c = (a, b, t, d, π)'],
    ['Трёхзначный вердикт', 'Сравнение p с полярностью утверждения; полоса воздержания из бюджета риска ρ = 5 %', 'v(c) и объяснение'],
    ['Оценка', 'Контролируемый набор 3 × 2 500, 5 разбиений, базлайн closed-world, абляции', 'метрики с 95 % ДИ'],
  ];
  const gap = 0.4, bw = (CW - 2 * gap) / 3, bh = 2.2;
  steps.forEach(([t, d, out], i) => {
    const col = i % 3, row = Math.floor(i / 3);
    const x = M + col * (bw + gap), y = 1.6 + row * (bh + 0.28);
    box(s, x, y, bw, bh, i === 5 ? { fill: 'FFFFFF', line: NAVY } : {});
    badge(s, x + 0.2, y + 0.2, 0.42, String(i + 1));
    text(s, t, { x: x + 0.78, y: y + 0.2, w: bw - 0.95, h: 0.42, fontSize: 15, bold: true, color: NAVY, valign: 'middle', fontFace: HF });
    text(s, d, { x: x + 0.2, y: y + 0.74, w: bw - 0.4, h: 1.0, fontSize: 12.5 });
    text(s, [{ text: 'Результат: ', options: { bold: true } }, { text: out }], { x: x + 0.2, y: y + bh - 0.38, w: bw - 0.4, h: 0.3, fontSize: 12, color: STEEL });
    if (col < 2) arrow(s, x + bw + 0.05, y + bh / 2, x + bw + gap - 0.05, y + bh / 2);
  });
  text(s, 'Этапы 1–5 составляют метод (раздел 3); этап 6 — протокол оценки (раздел 4). Реализация — пакет verdict/ (Python), без обращения к LLM на этапах 1–3 и 5.',
    { x: M, y: 6.42, w: CW, h: 0.35, fontSize: 12.5, italic: true, color: MUTED });
  footer(s);
  s.addNotes(
    '[1:05–1:32]  План из шести этапов: строим типизированный граф; достраиваем недостающие рёбра; калибруем оценку, ' +
    'чтобы она была вероятностью; разбираем ответ модели на утверждения; выносим трёхзначный вердикт с полосой ' +
    'воздержания, выбранной под бюджет риска; и оцениваем по строгому протоколу. Первые пять этапов — метод, шестой — ' +
    'проверка.');
}

// =========================================================================== 5 · Section 3a — architecture
{
  const s = slide('3. РЕШЕНИЕ', 'Архитектура: языковая модель под надзором верификатора');
  const flow = [
    ['Связывание', 'названий с МНН: морфология, транслитерация'],
    ['Извлечение фактов', 'детерминированно из G'],
    ['LLM-генератор', LLMCFG.base + ' + LoRA'],
    ['Разбор ответа', 'утверждения c = (a, b, t, d, π)'],
    ['Верификатор', 'вера p, вердикт, объяснение'],
    ['Воздержание', 'ответ с картой достоверности'],
  ];
  const gap = 0.3, bw = (CW - 5 * gap) / 6, y0 = 1.65, bh = 1.15;
  flow.forEach(([t, d], i) => {
    const x = M + i * (bw + gap);
    const hl = i === 2, ver = i === 4;
    box(s, x, y0, bw, bh, hl ? { fill: NAVY, line: NAVY } : (ver ? { fill: 'FFFFFF', line: NAVY, lw: 1.75 } : {}));
    text(s, t, { x: x + 0.1, y: y0 + 0.12, w: bw - 0.2, h: 0.36, fontSize: 13, bold: true, color: hl ? 'FFFFFF' : NAVY, align: 'center' });
    text(s, d, { x: x + 0.1, y: y0 + 0.5, w: bw - 0.2, h: 0.6, fontSize: 11, color: hl ? 'D5DEE9' : MUTED, align: 'center' });
    if (i < flow.length - 1) arrow(s, x + bw + 0.03, y0 + bh / 2, x + bw + gap - 0.03, y0 + bh / 2);
  });
  // offline resources feeding facts (box 2) and verifier (box 5)
  const ox = M + 1 * (bw + gap), ow = 4 * (bw + gap) - gap, oy = 3.2;
  box(s, ox, oy, ow, 0.5, { fill: 'FFFFFF', line: FAINT });
  text(s, `Офлайн: граф G (${int(N.V)} вещество, ${int(N.E)} пар) · модель достройки · калибратор g`, { x: ox, y: oy, w: ow, h: 0.5, fontSize: 12, color: STEEL, align: 'center', valign: 'middle' });
  arrow(s, ox + bw / 2, oy, ox + bw / 2, y0 + bh + 0.03);
  arrow(s, M + 4 * (bw + gap) + bw / 2, oy, M + 4 * (bw + gap) + bw / 2, y0 + bh + 0.03);

  heading(s, 'Генератор ответа', M, 3.95, 7.0);
  table(s, [
    [{ text: 'Базовая модель', options: { bold: true } }, `${LLMCFG.base}: декодерный трансформер, ${LLMCFG.layers} слоёв, d = ${int(LLMCFG.d)}`],
    [{ text: 'Дообучение', options: { bold: true } }, `QLoRA: база в 4 бит (NF4); LoRA r = ${LLMCFG.r}, α = ${LLMCFG.alpha} на q, k, v, o, gate, up, down`],
    [{ text: 'Обучаемые параметры', options: { bold: true } }, `${num(LLMCFG.params / 1e6, 1)} млн (≈ 1 % весов модели)`],
    [{ text: 'Данные и режим', options: { bold: true } }, `${int(LLMCFG.train)} / ${LLMCFG.val} примеров «отчёт → эталонный ответ»; ${LLMCFG.epochs} эпохи, lr = ${LLMCFG.lr}`],
    [{ text: 'Назначение', options: { bold: true } }, 'язык и формат ответа; факты передаются из графа, а не генерируются'],
  ], { x: M, y: 4.35, w: 7.0, colW: [2.0, 5.0], fontSize: 12, rowH: 0.43, header: false });

  const X = 8.0, RW = W - M - X;
  box(s, X, 3.95, RW, 2.6);
  text(s, 'Принцип надзора', { x: X + 0.2, y: 4.05, w: RW - 0.4, h: 0.32, fontSize: 14, bold: true, color: NAVY, fontFace: HF });
  bullets(s, [
    'факты извлекаются из графа, модель лишь формулирует ответ;',
    'каждое утверждение ответа проверяется верификатором;',
    'неподтверждённое не выдаётся как факт — помечается «неизвестно» или «противоречит»;',
    'верификатор не зависит от генератора (сменные бэкенды: Transformers, Ollama).',
  ], X + 0.2, 4.45, RW - 0.4, 2.05, 12.5, 4);
  footer(s);
  s.addNotes(
    '[1:32–2:00]  Архитектура. Языковая модель находится между детерминированными блоками: названия связываются с ' +
    'узлами графа, факты извлекаются из графа. Генератор — Qwen2.5-3B, дообученный методом QLoRA: около 30 миллионов ' +
    'обучаемых параметров, они отвечают за язык и формат, а не за факты. Каждое утверждение ответа проходит через ' +
    'верификатор, который от генератора не зависит, поэтому его можно оценивать без LLM.');
}

// =========================================================================== 6 · Section 3b — belief model
{
  const s = slide('3. РЕШЕНИЕ', 'Модель веры: достройка графа и калибровка');
  const LW = 7.45;
  box(s, M, 1.6, LW, 5.0);
  let y = 1.8;
  y = formula(s, ['p(a, b) = 0,97,   если (a, b) ∈ E;', 'p(a, b) = clip_{[0,02; 0,95]} g(s(a, b)),   если (a, b) ∉ E'], M + 0.25, y, LW - 0.4, '6',
    'вера: наблюдаемое ребро или калиброванная оценка достройки');
  y = formula(s, ['s(a, b) = F_{GBDT}(x_{стр}(a, b) ⊕ x_{тип}(a, b) ⊕ s_{GNN}(a, b))'], M + 0.25, y + 0.12, LW - 0.4, '7',
    'бустинг над структурными, типовыми признаками и оценкой GNN');
  y = formula(s, ['AA(a, b) = Σ_{w ∈ N(a) ∩ N(b)} 1 / log |N(w)|,', 'J(a, b) = |N(a) ∩ N(b)| / |N(a) ∪ N(b)|'], M + 0.25, y + 0.12, LW - 0.4, '8',
    'структурные признаки; типовые — те же меры на профилях эффектов');
  y = formula(s, ['h_{v}^{(l+1)} = ReLU(W_{s} h_{v}^{(l)} + W_{n} Σ_{u} Â_{vu} h_{u}^{(l)}),', 's_{GNN}(a, b) = σ(w^{⊤} [h_{a} ⊙ h_{b} ; |h_{a} − h_{b}|])'], M + 0.25, y + 0.12, LW - 0.4, '9',
    'GraphSAGE; признак узла — профиль эффектов (вывод и для нового препарата)');
  formula(s, ['g = arg min_{g↑} Σ_{i} (y_{i} − g(s_{i}))^{2}'], M + 0.25, y + 0.12, LW - 0.4, '10',
    'изотоническая регрессия на изъятых рёбрах против трудных отрицательных пар');

  const X = M + LW + 0.35, RW = W - M - X;
  heading(s, 'Обоснование решений', X, 1.6, RW);
  bullets(s, [
    'Трудные отрицательные пары (много общих соседей): на случайных парах AUROC ≈ 0,99 и не отражает реальную трудность.',
    `Калибровка в том же режиме, что и оценка: ECE = ${num(N.ece)}.`,
    'Ограничение p ≤ 0,95 < 0,97: предсказание не ранжируется выше наблюдения.',
  ], X, 2.0, RW, 2.4, 12.5, 5);
  text(s, 'Иерархия представлений (трудные пары, AUROC)', { x: X, y: 4.45, w: RW, h: 0.3, fontSize: 12.5, bold: true, color: NAVY });
  table(s, [
    ['Представление', 'AUROC'],
    ['Структурные признаки', num(lad['1_structural'].auroc)],
    ['+ типы эффектов', num(lad['2_structural+typed'].auroc)],
    ['GNN', num(lad['3_gnn'].auroc)],
    [{ text: 'Гибрид (признаки + GNN)', options: { bold: true } }, { text: num(lad['4_hybrid'].auroc), options: { bold: true } }],
  ], { x: X, y: 4.8, w: RW, colW: [RW - 1.1, 1.1], fontSize: 12, rowH: 0.34 });
  footer(s, 'Adamic & Adar, 2003;  Hamilton et al. (GraphSAGE), NeurIPS 2017;  Zadrozny & Elkan, KDD 2002');
  s.addNotes(
    '[2:00–2:28]  Модель веры. Для наблюдаемого ребра вера фиксирована, 0,97. Для пары без записи — калиброванная ' +
    'оценка модели достройки: градиентный бустинг над структурными признаками, признаками типов эффектов и оценкой ' +
    'GraphSAGE. Обучение идёт на трудных отрицательных парах. Изотоническая калибровка делает оценку вероятностью, ' +
    'ограничение 0,95 не даёт предсказанию перевесить наблюдение.');
}

// =========================================================================== 7 · Section 3c — metric
{
  const s = slide('3. РЕШЕНИЕ', 'Метрика: трёхзначный вердикт и оценка «риск—покрытие»');
  const LW = 7.45;
  box(s, M, 1.6, LW, 5.0);
  let y = 1.75;
  y = formula(s, [
    'v(c) = неизвестно,          если λ_{lo} < p < λ_{hi};',
    'v(c) = подтверждено,     если 𝟙[p ≥ ½] = π, а t, d согласуются с E;',
    'v(c) = противоречит       в остальных случаях',
  ], M + 0.25, y, LW - 0.4, '11', 'π = 1 для утверждения «взаимодействие есть», π = 0 — «нет»', 14.5);
  y = formula(s, [
    '«нет»: p ≤ c_{a} / c_{m};    «есть»: p ≥ 1 − c_{a} / c_{fp};    иначе — воздержание',
    'c_{m} = 5,  c_{fp} = 2,  c_{a} = 0,5   ⇒   байесовская полоса [0,10; 0,75]',
  ], M + 0.25, y + 0.1, LW - 0.4, '12', 'правило Чоу: при калиброванной p пороговое решение минимизирует ожидаемую цену', 14.5);
  y = formula(s, ['φ(λ) = (1/N) Σ_{i} 𝟙[i отвечено],', 'R(λ) = Σ_{i} 𝟙[i отвечено ∧ ошибка] / Σ_{i} 𝟙[i отвечено]'],
    M + 0.25, y + 0.1, LW - 0.4, '13', 'покрытие и селективный риск', 14.5);
  y = formula(s, [`λ* = arg max_{λ} φ(λ)   при   R(λ) ≤ ρ,   ρ = 0,05   ⇒   [${num(N.band[0])}; ${num(N.band[1])}]`],
    M + 0.25, y + 0.1, LW - 0.4, '14', 'рабочая точка из бюджета риска; выбирается на отдельной выборке', 14.5);
  formula(s, ['AURC = ∫_{0}^{1} R(φ) dφ,       ECE = Σ_{b} (|B_{b}| / N) · |acc(B_{b}) − conf(B_{b})|'],
    M + 0.25, y + 0.1, LW - 0.4, '15', 'ранжирование по уверенности max(p, 1 − p); меньше — лучше', 14.5);

  const X = M + LW + 0.35, RW = W - M - X;
  heading(s, 'Свойства метрики', X, 1.6, RW);
  bullets(s, [
    'Закрытый мир — частный случай: p ∈ {0, 1}, полосы нет ⇒ R(φ) = const, AURC равна доле ошибок.',
    'Асимметрия цены: пропуск (5) > ложное подтверждение (2) > воздержание (0,5).',
    'Воздержание не бесплатно (цена > 0): стратегия «всегда неизвестно» не оптимальна; покрытие φ отчитывается всегда.',
    'Рабочая точка задаётся бюджетом риска ρ, а не подбирается вручную.',
    'Все метрики считаются также на подмножестве U — пары вне источника, где решение нетривиально.',
  ], X, 2.0, RW, 4.6, 12.5, 6);
  footer(s, 'Chow C. K. IEEE Trans. Inf. Theory, 1970;  Geifman & El-Yaniv, NeurIPS 2017;  Guo et al., ICML 2017');
  s.addNotes(
    `[2:28–2:56]  Метрика. Внутри полосы воздержания вердикт — «неизвестно», вне её — сравнение с полярностью ` +
    'утверждения с проверкой типа и направления эффекта. Обоснование — правило Чоу: при калиброванной вероятности и ' +
    'асимметричных ценах ошибок оптимально пороговое решение. Рабочая точка — максимум покрытия при селективном риске ' +
    `не выше 5 %, это полоса от ${num(N.band[0], 2)} до ${num(N.band[1], 2)}. Закрытый мир — частный случай метрики, поэтому сравнение корректно.`);
}

// =========================================================================== 8 · Section 4a — protocol
{
  const s = slide('4. ИТОГИ', 'Протокол эксперимента');
  const LW = 6.9;
  heading(s, 'Построение оценочного набора', M, 1.6, LW);
  const fb = [['Граф G', `${int(N.E)} пар`], ['Изъятие', '3 000 истинных рёбер'], ['Рабочий источник', 'G′ = G без изъятых']];
  const gw = 2.0, gg = (LW - 3 * gw) / 2;
  fb.forEach(([t, d], i) => {
    const x = M + i * (gw + gg);
    box(s, x, 2.0, gw, 0.75, i === 2 ? { fill: 'FFFFFF', line: NAVY } : {});
    text(s, t, { x, y: 2.05, w: gw, h: 0.32, fontSize: 13, bold: true, color: NAVY, align: 'center' });
    text(s, d, { x, y: 2.38, w: gw, h: 0.3, fontSize: 11.5, color: MUTED, align: 'center' });
    if (i < 2) arrow(s, x + gw + 0.04, 2.375, x + gw + gg - 0.04, 2.375);
  });
  table(s, [
    ['Класс утверждений', 'n', 'Ожидаемый вердикт'],
    ['Истинные, присутствуют в G′', '2 500', 'подтверждено'],
    ['Истинные, изъятые из G′ (модель пробела)', '2 500', 'неизвестно или подтверждено'],
    ['Трудные отрицательные пары', '2 500', 'противоречит'],
  ], { x: M, y: 3.0, w: LW, colW: [3.6, 0.8, LW - 4.4], fontSize: 12.5, rowH: 0.36 });
  text(s, 'Трудность отрицательных пар: медиана числа общих соседей в G′', { x: M, y: 4.62, w: LW, h: 0.3, fontSize: 12.5, bold: true, color: NAVY });
  s.addChart(pres.charts.BAR, [{
    name: 'Медиана общих соседей',
    labels: ['Изъятые истинные рёбра', 'Трудные отрицательные пары', 'Случайные пары той же степени'],
    values: [hard.heldout_true_edges.common_neighbours_quantiles.q50, hard.hard_negatives_eval.common_neighbours_quantiles.q50,
      hard.degree_matched_negatives_reference.common_neighbours_quantiles.q50],
  }], Object.assign({
    x: M, y: 4.9, w: LW, h: 1.75, barDir: 'bar', chartColors: [NAVY, STEEL, LIGHT],
    showValue: true, dataLabelPosition: 'outEnd', dataLabelFormatCode: '0', dataLabelColor: TEXT, dataLabelFontSize: 12, dataLabelFontFace: BF,
    valAxisHidden: true, valAxisMinVal: 0, valAxisMaxVal: 215, catAxisOrientation: 'maxMin',
    catAxisLabelFontSize: 11.5, catAxisLabelColor: TEXT, catAxisLabelFontFace: BF, catAxisLineShow: false, showLegend: false, barGapWidthPct: 40,
  }, quietAxes()));

  const X = M + LW + 0.4, RW = W - M - X;
  heading(s, 'Процедура', X, 1.6, RW);
  text(s, [
    'Модель достройки и калибратор обучаются только на G′, отдельно для каждого разбиения; оцениваемые пары исключены (проверяется автоматически).',
    'Полоса воздержания выбирается на отдельной выборке (иное разбиение) под риск ρ = 5 %.',
    'Базлайн — допущение закрытого мира на тех же G′ и наборе.',
    '5 случайных разбиений; среднее ± σ (ddof = 1), 95 % доверительный интервал по t-распределению.',
    'Метрики — на всех утверждениях и на подмножестве U (пары вне источника).',
  ].map((t, i, a) => ({ text: t, options: { bullet: { type: 'number' }, breakLine: i < a.length - 1 } })),
  { x: X, y: 2.0, w: RW, h: 4.6, fontSize: 13, paraSpaceAfter: 7 });
  footer(s);
  s.addNotes(
    '[2:56–3:20]  Испытания. Из графа изымаются 3 000 истинных рёбер — модель пробела. Набор — три класса по 2 500: ' +
    'истинные в источнике, изъятые истинные и трудные отрицательные пары, по числу общих соседей близкие к истинным. ' +
    'Модель достройки обучается только на рабочем графе; пять разбиений; базлайн — закрытый мир на тех же данных.');
}

// =========================================================================== 9 · Section 4b — results
{
  const s = slide('4. ИТОГИ', 'Результаты: сравнение с допущением закрытого мира');
  const LW = 7.35;
  heading(s, 'Среднее ± σ по 5 разбиениям', M, 1.6, LW);
  table(s, [
    ['Метрика', 'ВЕРДИКТ', 'Закрытый мир'],
    ['Селективная точность, все утверждения', pm('selective_accuracy'), bl('selective_accuracy')],
    ['Селективная точность, подмножество U', pm('selective_accuracy_U'), bl('selective_accuracy_U')],
    ['Ложные тревоги на изъятых истинных ↓', pm('miss_rate_heldout'), bl('miss_rate_heldout')],
    ['Восстановлено изъятых истинных ↑', pm('recovered_heldout'), bl('recovered_heldout')],
    ['Ложные подтверждения трудных отриц. ↓', pm('false_positive_rate'), bl('false_positive_rate')],
    ['Средняя цена ошибки ↓', pm('mean_safety_cost'), bl('mean_safety_cost')],
    ['AURC, все утверждения ↓', pm('aurc'), bl('aurc')],
    ['AURC, подмножество U ↓', pm('aurc_U'), bl('aurc_U')],
    ['Покрытие при R ≤ 5 %, все / U ↑', `${num(ms.coverage_at_risk05.method_mean)} / ${num(ms.coverage_at_risk05_U.method_mean)}`, bl('coverage_at_risk05')],
  ].map((r, i) => (i === 0 ? r : [r[0], { text: r[1], options: { bold: true, color: NAVY, align: 'center' } }, { text: r[2], options: { align: 'center', color: MUTED } }])),
  { x: M, y: 2.0, w: LW, colW: [3.85, 1.95, LW - 5.8], fontSize: 12.5, rowH: 0.4 });

  const X = M + LW + 0.4, RW = W - M - X;
  heading(s, 'Распределение вердиктов, %', X, 1.6, RW);
  const cats = ['Изъятые истинные:\nзакрытый мир', 'Изъятые истинные:\nВЕРДИКТ', 'Трудные отриц.:\nзакрытый мир', 'Трудные отриц.:\nВЕРДИКТ'];
  const share = (r, k) => 100 * r[k] / (r.confirmed + r.refuted + r.unknown);
  const rowsK = [kind('baseline', 'heldout_true'), kind('VERDICT', 'heldout_true'), kind('baseline', 'negative'), kind('VERDICT', 'negative')];
  s.addChart(pres.charts.BAR, [
    { name: 'подтверждено', labels: cats, values: rowsK.map((r) => share(r, 'confirmed')) },
    { name: 'неизвестно', labels: cats, values: rowsK.map((r) => share(r, 'unknown')) },
    { name: 'противоречит', labels: cats, values: rowsK.map((r) => share(r, 'refuted')) },
  ], Object.assign({
    x: X, y: 1.95, w: RW, h: 3.75, barDir: 'bar', barGrouping: 'stacked', chartColors: [NAVY, LIGHT, BRICK],
    showValue: true, dataLabelPosition: 'ctr', dataLabelFormatCode: '[<6]"";0', dataLabelColor: 'FFFFFF', dataLabelFontSize: 11, dataLabelFontBold: true,
    valAxisHidden: true, valAxisMinVal: 0, valAxisMaxVal: 100, catAxisOrientation: 'maxMin',
    catAxisLabelFontSize: 10.5, catAxisLabelColor: TEXT, catAxisLabelFontFace: BF, catAxisLineShow: false,
    showLegend: true, legendPos: 'b', legendFontSize: 11, legendFontFace: BF, legendColor: TEXT, barGapWidthPct: 45,
  }, quietAxes()));
  text(s, 'Одно разбиение, 2 500 утверждений в классе. Для изъятых истинных «противоречит» — ошибка; для трудных отрицательных — верный ответ.',
    { x: X, y: 5.75, w: RW, h: 0.85, fontSize: 11, italic: true, color: MUTED });
  footer(s);
  s.addNotes(
    `[3:20–3:47]  Результаты. Закрытый мир объявляет ложью все изъятые истинные взаимодействия; метод — ` +
    `${pct(ms.miss_rate_heldout.method_mean)}, около половины восстанавливает достройкой, остальное относит к «неизвестно». ` +
    'Выдумки ложно подтверждаются менее чем в 2 % случаев. Там, где источник молчит, селективная точность ' +
    `${num(ms.selective_accuracy_U.method_mean, 2)} против ${num(ms.selective_accuracy_U.baseline_mean, 2)}, AURC ` +
    `${num(ms.aurc_U.method_mean)} против ${num(ms.aurc_U.baseline_mean)}.`);
}

// =========================================================================== 10 · Section 4c — validity
{
  const s = slide('4. ИТОГИ', 'Обоснование объективности, эффективности и корректности');
  const asp = (t, n) => ({ text: t, options: { rowspan: n, bold: true, color: NAVY, valign: 'middle', fill: { color: PANEL } } });
  table(s, [
    ['Аспект', 'Проверка', 'Результат', 'Что это доказывает'],
    [asp('Объектив-\nность', 3), 'Исключение утечки между обучением и оценкой',
      `пересечение обучающих и оцениваемых пар = 0 (assert, тесты); до исправления вера на виденных / невиденных отрицательных парах ${num(AUDIT.seenBelief, 2)} / ${num(AUDIT.unseenBelief, 2)}`,
      'числа не завышены запоминанием пар'],
    ['Статистическая устойчивость', `5 разбиений с переобучением модели; σ(AURC на U) = ${num(ms.aurc_U.method_std)}`, 'результат не зависит от разбиения'],
    ['Чувствительность к весам цены', `метод дешевле при отношении «пропуск : ложная тревога» от ${num(N.costMin, 1)} до ${num(N.costMax, 1)}${N.costAlways ? '' : ' (не везде)'}`, 'вывод не зависит от выбора c'],
    [asp('Эффектив-\nность', 2), 'Абляция полноты источника (удалено до 70 % рёбер)',
      `доля пропусков: закрытый мир ${num(ablAt(0.7).baseline_miss)}, метод ${num(ablAt(0.7).method_miss)}`, 'устойчивость к неполноте'],
    ['Новый препарат (0 записей) и контроль',
      `AUROC ${num(N.c0.structural_auroc)} → ${num(N.c0.typed_auroc)} (типы) / ${num(N.c0.gnn_auroc)} (GNN); без знания фармкласса ${num(N.cctl.typed_auroc)}`,
      'выигрыш объясняется фармакологией'],
    [asp('Коррект-\nность', 2), 'Калибровка и разделимость веры',
      `ECE = ${num(N.ece)}; AUROC веры на невиденных парах ${num(N.beliefAuroc)}`, 'p интерпретируема как вероятность'],
    ['Корректность реализации',
      `${AUDIT.tests} инвариантных тестов; градиенты GNN сверены с конечными разностями (${AUDIT.gradErr}); извлечение τ/δ сверено с колонками источника (${pct(exv.roles_match_drug_columns, 0)})`,
      'код соответствует методу'],
  ], { x: M, y: 1.6, w: CW, colW: [1.45, 3.05, 4.95, CW - 9.45], fontSize: 12, rowH: [0.36, 0.78, 0.6, 0.6, 0.6, 0.66, 0.6, 0.78] });
  footer(s);
  s.addNotes(
    '[3:47–4:15]  Почему результатам можно доверять. Оцениваемые пары исключены из обучения, это проверяется ' +
    'автоматически; утечку первой версии мы нашли и устранили. Результаты устойчивы по разбиениям и к весам цены. ' +
    'При удалении 70 % справочника закрытый мир пропускает 70 % взаимодействий, метод — менее 3 %. Для нового ' +
    'препарата выигрыш даёт именно фармакология: без неё качество падает до уровня структуры.');
}

// =========================================================================== 11 · Conclusions
{
  const s = slide('4. ИТОГИ', 'Выводы');
  const LW = 7.55;
  const items = [
    'Сформулирована задача верификации утверждений языковой модели против явно неполного источника с трёхзначным исходом; допущение закрытого мира — её частный случай.',
    'Предложена метрика на основе калиброванной веры, асимметричной цены ошибки и кривой «риск—покрытие» с рабочей точкой, задаваемой бюджетом риска.',
    `Доля истинных, но не зафиксированных фактов, ошибочно названных ложью, снижена со 100 % до ${pct(ms.miss_rate_heldout.method_mean)}; AURC на нетривиальных утверждениях — с ${num(ms.aurc_U.baseline_mean)} до ${num(ms.aurc_U.method_mean)}.`,
    `Типизированная достройка графа обеспечивает предсказание для нового препарата: AUROC ${num(N.c0.structural_auroc, 2)} → ${num(N.c0.typed_auroc, 2)}–${num(N.c0.gnn_auroc, 2)}.`,
  ];
  items.forEach((t, i) => {
    const y = 1.65 + i * 1.2;
    badge(s, M, y + 0.02, 0.44, String(i + 1));
    text(s, t, { x: M + 0.65, y, w: LW - 0.65, h: 1.1, fontSize: 14 });
  });
  const X = M + LW + 0.4, RW = W - M - X;
  box(s, X, 1.6, RW, 4.35);
  text(s, 'Ограничения и дальнейшая работа', { x: X + 0.2, y: 1.72, w: RW - 0.4, h: 0.35, fontSize: 14, bold: true, color: NAVY, fontFace: HF });
  bullets(s, [
    'Оценочный набор контролируем по построению → валидация на ответах живых моделей с разметкой двух фармакологов (каппа Коэна).',
    `Разбор утверждений правилами (${pct(rob.accuracy, 0)} на 38 формулировках) → малая инструктивная модель.`,
    'Один источник и только парные взаимодействия → несколько справочников, сочетания высших порядков.',
  ], X + 0.2, 2.15, RW - 0.4, 3.7, 12.5, 7);
  text(s, 'Спасибо за внимание!', { x: M, y: 6.25, w: 6, h: 0.45, fontSize: 20, bold: true, color: NAVY, fontFace: HF });
  text(s, 'artemmatrosov1716@gmail.com', { x: W - M - 5, y: 6.32, w: 5, h: 0.35, fontSize: 13, color: MUTED, align: 'right' });
  footer(s);
  s.addNotes(
    `[4:15–4:40]  Выводы. Задача верификации против неполного источника сформулирована с трёхзначным исходом; ` +
    'предложена метрика на основе калиброванной веры и кривой «риск—покрытие»; доля истинных фактов, ошибочно ' +
    `названных ложью, снижена со 100 до ${pct(ms.miss_rate_heldout.method_mean)}. Следующий шаг — валидация на ответах живых моделей. ` +
    'Спасибо за внимание.\n\nОбщая длительность — около 4 минут 40 секунд. При нехватке времени сократите слайды 6 и 10 до одной фразы.');
}

// =========================================================================== appendix divider
{
  const s = pres.addSlide();
  s.background = { color: 'FFFFFF' };
  text(s, 'Приложение', { x: M, y: 2.9, w: CW, h: 0.8, fontFace: HF, fontSize: 36, bold: true, color: NAVY });
  text(s, 'Материалы для ответов на вопросы', { x: M, y: 3.7, w: CW, h: 0.45, fontSize: 18, color: STEEL });
  footer(s);
  s.addNotes('Основной доклад закончился на предыдущем слайде.');
}

// =========================================================================== A · cold start
{
  const s = slide('ПРИЛОЖЕНИЕ А', 'Новый препарат: зависимость качества от числа записей k');
  const ks = [0, 1, 3, 10];
  s.addChart(pres.charts.BAR, [
    { name: 'Структурные признаки', labels: ks.map((k) => `k = ${k}`), values: ks.map((k) => coldAt(k).structural_auroc) },
    { name: '+ типы эффектов', labels: ks.map((k) => `k = ${k}`), values: ks.map((k) => coldAt(k).typed_auroc) },
    { name: 'GNN', labels: ks.map((k) => `k = ${k}`), values: ks.map((k) => coldAt(k).gnn_auroc) },
  ], Object.assign({
    x: M, y: 1.6, w: 7.6, h: 4.9, barDir: 'col', barGrouping: 'clustered', chartColors: [LIGHT, STEEL, NAVY],
    showValue: true, dataLabelPosition: 'outEnd', dataLabelFormatCode: '0.00', dataLabelColor: TEXT, dataLabelFontSize: 11,
    valAxisMinVal: 0.5, valAxisMaxVal: 0.9, valAxisMajorUnit: 0.1, valAxisLabelFormatCode: '0.0', valAxisLabelFontSize: 11, valAxisLabelColor: MUTED,
    catAxisLabelFontSize: 13, catAxisLabelColor: TEXT, catAxisLabelFontFace: BF, valAxisLabelFontFace: BF, dataLabelFontFace: BF,
    showLegend: true, legendPos: 'b', legendFontSize: 12, legendColor: TEXT, legendFontFace: BF, barGapWidthPct: 60,
    showValAxisTitle: true, valAxisTitle: 'AUROC (0,5 — угадывание)', valAxisTitleFontSize: 11, valAxisTitleColor: MUTED, valAxisTitleFontFace: BF,
  }, { catGridLine: { style: 'none' }, valGridLine: { color: 'E5E9EE', size: 0.75 } }));
  const X = 8.65, RW = W - M - X;
  heading(s, 'Протокол', X, 1.6, RW);
  bullets(s, [
    'У 300 препаратов удаляются все записи, кроме k; подгоночная и оценочная половины не пересекаются и обе замаскированы.',
    'Фармакологический класс препарата считается известным из инструкции.',
    `Контроль без знания класса при k = 0: типы ${num(N.cctl.typed_auroc)}, структура ${num(N.cctl.structural_auroc)}.`,
    'Вывод: выигрыш максимален при k = 0 и объясняется фармакологией; GNN оправдан именно в этом режиме.',
  ], X, 2.0, RW, 4.5, 12.5, 7);
  footer(s);
  s.addNotes('Вопрос о новых препаратах и о роли графовой нейросети.');
}

// =========================================================================== Б · E-
{
  const s = slide('ПРИЛОЖЕНИЕ Б', 'Класс E⁻: критерии формирования и проверка');
  table(s, [
    ['Критерий формирования', 'Проверка на данных', 'Решение'],
    [
      `оба вещества хорошо изучены: число записей не ниже 75-го перцентиля (≥ ${Math.round(epi.degree_threshold)}); пара несмежна; до ${int(epi.size)} пар; фиксированная вера p = 0,30`,
      `${pct(epi.fraction_that_are_heldout_TRUE_edges)} пар E⁻ — изъятые истинные взаимодействия (${epi.n_heldout_true_among_E_minus} из ${int(epi.size)}); средняя обученная вера на E⁻ — ${num(epi.belief_mean_on_E_minus, 2)}; p = 0,30 лежит внутри полосы воздержания`,
      'гипотеза отвергнута: E⁻ не используется в основных экспериментах; вердикт «противоречит» выносится только по калиброванной вере',
    ],
  ], { x: M, y: 1.7, w: CW, colW: [4.1, 4.4, CW - 8.5], fontSize: 13.5, rowH: [0.4, 1.35] });
  text(s, 'Основание эвристики: если бы два интенсивно изучаемых препарата взаимодействовали, запись, вероятно, уже существовала бы. ' +
    'В открытом источнике перечня «проверенного отсутствия» нет, поэтому E⁻ может быть только эвристикой и должен проверяться.',
  { x: M, y: 3.75, w: CW, h: 1.0, fontSize: 13.5, italic: true, color: MUTED });
  footer(s);
  s.addNotes('Замечание рецензента о критериях класса E⁻.');
}

// =========================================================================== В · validation plan
{
  const s = slide('ПРИЛОЖЕНИЕ В', 'План валидации на ответах живых языковых моделей');
  table(s, [
    ['Этап', 'Содержание'],
    ['Генераторы', `${LLMCFG.base} + LoRA (локальный бэкенд) и модель общего назначения через Ollama; верификатор не меняется`],
    ['Запросы', 'не менее 100 вопросов пациентского типа, стратифицированных по состоянию источника (наблюдаемое ребро, изъятое ребро, пара без записи); отдельно — тройки'],
    ['Разметка', 'два независимых эксперта-фармаколога: «истинно / ложно / непроверяемо»; согласованность — каппа Коэна; полнота разбора на утверждения'],
    ['Показатели', 'доля выявленных галлюцинаций; ложные тревоги на незаписанных фактах; покрытие при бюджете риска; пропущенные опасные отрицания; сравнение с закрытым миром'],
  ], { x: M, y: 1.7, w: CW, colW: [2.2, CW - 2.2], fontSize: 13.5, rowH: [0.4, 0.62, 0.8, 0.8, 0.8] });
  footer(s);
  s.addNotes('Вопрос о проверке на реальных моделях.');
}

// =========================================================================== Г · practice
{
  const s = slide('ПРИЛОЖЕНИЕ Г', 'Прикладные результаты: русские названия и свободный текст');
  s.addChart(pres.charts.BAR, [{
    name: 'Точность', labels: ['Текущее\nрешение', 'Словарь', '+ морфология', '+ трансли-\nтерация', '+ нечёткий\nпоиск'],
    values: ru.map((r) => r.accuracy_all),
  }], Object.assign({
    x: M, y: 1.95, w: 6.9, h: 4.2, barDir: 'col', chartColors: [LIGHT, LIGHT, LIGHT, STEEL, NAVY],
    showValue: true, dataLabelPosition: 'outEnd', dataLabelFormatCode: '0.00', dataLabelColor: TEXT, dataLabelFontSize: 12,
    valAxisHidden: true, valAxisMinVal: 0, valAxisMaxVal: 1, catAxisLabelFontSize: 11.5, catAxisLabelColor: TEXT, catAxisLabelFontFace: BF,
    dataLabelFontFace: BF, showLegend: false, barGapWidthPct: 45,
  }, quietAxes()));
  heading(s, 'Связывание русских названий с МНН (точность)', M, 1.6, 6.9);
  text(s, `Бенчмарк из 2 848 элементов (падежи, OCR-шум); точность ответов ${num(ru[ru.length - 1].precision_all)}.`,
    { x: M, y: 6.2, w: 6.9, h: 0.4, fontSize: 11.5, italic: true, color: MUTED });
  const X = 7.9, RW = W - M - X;
  heading(s, 'Надзор над ответом-абзацем', X, 1.6, RW);
  table(s, [
    ['Показатель', 'ВЕРДИКТ', 'Закр. мир'],
    ['Выявлено выдуманных взаимодействий', pct(llm.hallucination_catch_rate.VERDICT), pct(llm.hallucination_catch_rate.closed_world, 0)],
    ['Выявлено опасных отрицаний', pct(llm.dangerous_denial_catch_rate.VERDICT, 0), pct(llm.dangerous_denial_catch_rate.closed_world, 0)],
    ['Сохранено незаписанных истинных', pct(llm.heldout_no_false_alarm_rate.VERDICT), pct(llm.heldout_no_false_alarm_rate.closed_world, 0)],
  ], { x: X, y: 2.0, w: RW, colW: [2.55, 1.15, RW - 3.7], fontSize: 12.5, rowH: [0.38, 0.6, 0.6, 0.6] });
  text(s, 'Ответы-абзацы с внесёнными ошибками; генератор — сменный компонент.', { x: X, y: 4.35, w: RW, h: 0.5, fontSize: 11.5, italic: true, color: MUTED });
  footer(s);
  s.addNotes('Прикладная часть: связывание русских названий и надзор над свободным текстом.');
}

pres.writeFile({ fileName: OUT }).then(() => console.log('wrote', OUT, `(${slideNo} slides)`));
