// Framework article (VAK): open-world verification of LLM claims about drug interactions.
// Build:  node build_article.js   ->  VAK_article_VERDICT.docx
// This is the "umbrella" paper of the publication series (see PUBLICATION_PLAN.md):
// it owns the problem statement, the formal model, its theoretical properties, the
// evaluation methodology and the system-level results. Component results (graph
// completion, free-text/LLM verification, Russian name linking) are deliberately left
// out and reserved for follow-up papers. The full v1 text is in archive/.
// All numbers are read from ../artifacts/tables; figures from figures_article/
// (python make_article_figures.py). No backslashes are used in this file on purpose.
const fs = require('fs');
const path = require('path');
const JSZip = require('jszip');
const {
  Document, Packer, Paragraph, TextRun, AlignmentType, Table, TableRow, TableCell,
  WidthType, ShadingType, BorderStyle, ImageRun, TabStopType, LevelFormat, Footer, PageNumber,
  LevelSuffix, VerticalAlign, TableLayoutType, TableBorders,
  convertMillimetersToTwip, Math: OMath, MathRun, MathFraction, MathSubScript, MathSuperScript,
  MathSum, MathIntegral, MathLimitLower, MathFunction,
} = require('docx');

const TAB_DIR = path.join(__dirname, '..', '..', 'artifacts', 'tables');
const FIG_DIR = path.join(__dirname, '..', 'figures_article');
const OUT = path.join(__dirname, 'VAK_article_VERDICT_v2_rewrite.docx');
const TABCH = String.fromCharCode(9);
const NBSP = String.fromCharCode(160);

// ---------------------------------------------------------------------------- data
function readCSV(name) {
  const lines = fs.readFileSync(path.join(TAB_DIR, name), 'utf8').trim().split(/[\r\n]+/);
  const head = lines[0].split(',');
  return lines.slice(1).map((l) => {
    const cells = l.split(',');
    const row = {};
    head.forEach((h, i) => { const v = cells[i]; row[h] = (v !== '' && !isNaN(+v)) ? +v : v; });
    return row;
  });
}
const readJSON = (name) => JSON.parse(fs.readFileSync(path.join(TAB_DIR, name), 'utf8'));

const gs = readJSON('graph_stats.json');
const extr = readJSON('extraction_coverage.json');
const cal = readJSON('calibration.json');
const bsep = readJSON('belief_separation.json');
const epi = readJSON('epistemic_negatives_check.json');
const hard = readJSON('hard_negative_difficulty.json');
const ms = Object.fromEntries(readCSV('multiseed_verification.csv').map((r) => [r.metric, r]));
const op = readCSV('operating_points.csv');
const abl = readCSV('ablation.csv');
const cost = readCSV('cost_sensitivity.csv');

const num = (x, d = 3) => x.toFixed(d).replace('.', ',');
const pct = (x, d = 1) => (100 * x).toFixed(d).replace('.', ',') + NBSP + '%';
const int = (x) => Math.round(x).toLocaleString('ru-RU');
const pm = (k, d = 3) => `${num(ms[k].method_mean, d)} ± ${num(ms[k].method_std, d)}`;
const pmPct = (k, d = 1) => `${(100 * ms[k].method_mean).toFixed(d).replace('.', ',')} ± ${(100 * ms[k].method_std).toFixed(d).replace('.', ',')}${NBSP}%`;
const bl = (k, d = 3) => num(ms[k].baseline_mean, d);
const blpm = (k, d = 3) => (ms[k].baseline_std > 0.0005 ? `${bl(k, d)} ± ${num(ms[k].baseline_std, d)}` : bl(k, d));
const opCov = (variant, t) => op.find((r) => r.variant === variant && Math.abs(r.target_risk - t) < 1e-9).dev_coverage;
const ablAt = (f) => abl.find((r) => Math.abs(r.remove_frac - f) < 1e-9);

const N = {
  V: gs.V, E: gs.E_unique_pairs, rows: gs.E_typed_statements, pairs: gs.possible_pairs,
  covered: gs.covered_pct / 100, uncovered: gs.uncovered_pct / 100,
  triples: gs.triples_possible, quint: gs.quintuples_possible,
  noNode: gs.medicine_reference_coverage.fraction_without_node,
  extr: extr.coverage, band: cal.operating_band, ece: cal.ece_completion_only, auroc: bsep.belief_auroc,
  riskU: 1 - ms.selective_accuracy_U.method_mean, riskUsd: ms.selective_accuracy_U.method_std,
  phiU: ms.coverage_answered_U.method_mean,
  cnHeld: hard.heldout_true_edges.common_neighbours_quantiles.q50,
  cnHard: hard.hard_negatives_eval.common_neighbours_quantiles.q50,
  cnRand: hard.degree_matched_negatives_reference.common_neighbours_quantiles.q50,
  costMin: Math.min(...cost.map((r) => r.ratio)), costMax: Math.max(...cost.map((r) => r.ratio)),
  costAlways: cost.every((r) => r.method < r.baseline),
};
N.aurcRatio = ms.aurc_U.baseline_mean / ms.aurc_U.method_mean;
N.bound = Math.max(N.band[0], 1 - N.band[1]) + N.ece / N.phiU;
const ablLevels = [0.0, 0.1, 0.3, 0.5, 0.7];
N.faMax = Math.max(...abl.filter((r) => r.remove_frac > 0).map((r) => r.method_falsealarm_heldout));
N.faMin = Math.min(...abl.filter((r) => r.remove_frac > 0).map((r) => r.method_falsealarm_heldout));
if (!N.costAlways) console.warn('WARNING: method is not cheaper at every cost ratio; text must be revised');

// ---------------------------------------------------------------------------- typography
const FONT = 'Times New Roman';
const SZ = 28;            // 14 pt
const SZ_SMALL = 24;      // 12 pt (tables, captions, references)
const LINE = 360;         // 1.5 spacing
const CM = (n) => Math.round(n * 566.93);
const PAGE_W = convertMillimetersToTwip(210) - CM(3) - CM(1.5);

// non-breaking spaces (Russian typography): before %, after one-letter words, around ±,
// before binary operators and dashes, inside "(0, 1)", after reference abbreviations
function nb(t) {
  let s = t.replace(/([0-9]) %/g, '$1' + NBSP + '%');
  for (let k = 0; k < 2; k += 1) s = s.replace(/(^|[ («])([вксоуиаВКСОУИА]) /g, '$1$2' + NBSP);
  s = s.split(' ± ').join(NBSP + '±' + NBSP);
  s = s.replace(/ ([−+×]) /g, NBSP + '$1' + NBSP);
  s = s.replace(/ ([—=≤≥<>≠∈∉⊂]) /g, NBSP + '$1 ');
  s = s.replace(/([0-9]), ([0-9])/g, '$1,' + NBSP + '$2');
  s = s.replace(/т[.] е[.]/g, 'т.' + NBSP + 'е.');
  s = s.replace(/(разд[.]|пп[.]|п[.]|рис[.]|Рис[.]|табл[.]|Таблица|утверждени[еяю]|Утверждение) ([0-9])/g, '$1' + NBSP + '$2');
  if (s === ', ') s = ',' + NBSP;
  return s;
}
const run = (text, o = {}) => new TextRun({
  text: nb(text), font: FONT, size: o.size || SZ, bold: !!o.bold, italics: !!o.italics,
  subScript: !!o.subScript, superScript: !!o.superScript,
});

// citations: numbered in order of first appearance; checked against REFS at the end
const citeNum = new Map();
function compress(nums) {
  const s = [...new Set(nums)].sort((a, b) => a - b);
  const out = [];
  for (let i = 0; i < s.length;) {
    let j = i;
    while (j + 1 < s.length && s[j + 1] === s[j] + 1) j += 1;
    if (j - i >= 2) out.push(`${s[i]}–${s[j]}`);
    else for (let k = i; k <= j; k += 1) out.push(String(s[k]));
    i = j + 1;
  }
  return out.join(', ');
}
function cite(keys) {
  const nums = keys.map((k) => {
    if (!citeNum.has(k)) citeNum.set(k, citeNum.size + 1);
    return citeNum.get(k);
  });
  return '[' + compress(nums) + ']';
}

// inline markup: {x} italic variable, {x_lo} subscript, {x^-} superscript, [[a,b]] citation
function varRuns(src, base) {
  let main = src;
  let sub = null;
  let sup = null;
  const ci = main.indexOf('^');
  if (ci >= 0) { sup = main.slice(ci + 1); main = main.slice(0, ci); }
  const ui = main.indexOf('_');
  if (ui >= 0) { sub = main.slice(ui + 1); main = main.slice(0, ui); }
  const out = [run(main, Object.assign({}, base, { italics: true }))];
  if (sub) out.push(run(sub, Object.assign({}, base, { subScript: true }, ['i', 'j', 'k', 'n'].includes(sub) ? { italics: true } : {})));
  if (sup) out.push(run(sup, Object.assign({}, base, { superScript: true })));
  return out;
}
function T(str, base = {}) {
  const out = [];
  let buf = '';
  const flush = () => { if (buf) { out.push(run(buf, base)); buf = ''; } };
  for (let i = 0; i < str.length;) {
    if (str.startsWith('[[', i)) {
      const j = str.indexOf(']]', i);
      flush();
      out.push(run(cite(str.slice(i + 2, j).split(',').map((x) => x.trim())), base));
      i = j + 2;
    } else if (str[i] === '{') {
      const j = str.indexOf('}', i);
      flush();
      out.push(...varRuns(str.slice(i + 1, j), base));
      i = j + 1;
    } else { buf += str[i]; i += 1; }
  }
  flush();
  return out;
}

const P = (content, o = {}) => new Paragraph({
  alignment: o.align || AlignmentType.JUSTIFIED,
  spacing: { line: o.line || LINE, lineRule: 'auto', before: o.before || 0, after: o.after || 0 },
  indent: o.noIndent ? undefined : { firstLine: CM(1.25) },
  keepNext: !!o.keepNext,
  children: typeof content === 'string' ? T(content, o) : content,
});
const C = (content, o = {}) => new Paragraph({
  alignment: AlignmentType.CENTER,
  spacing: { line: LINE, lineRule: 'auto', before: o.before || 0, after: o.after || 0 },
  children: typeof content === 'string' ? [run(content, o)] : content,
});
const H = (text) => new Paragraph({
  alignment: AlignmentType.LEFT,
  spacing: { line: LINE, lineRule: 'auto', before: 240, after: 120 },
  indent: { firstLine: CM(1.25) }, keepNext: true,
  children: [run(text, { bold: true })],
});
const lead = (label, text) => P([...T(label, { bold: true }), ...T(text)]);
const leadI = (label, text) => P([run(label, { italics: true }), ...T(text)]);
const EMPTY = () => new Paragraph({ children: [run('')], spacing: { line: LINE, lineRule: 'auto' } });

let listInst = 0;
const NUMLIST = (items) => {
  listInst += 1;
  const inst = listInst;
  return items.map((t) => new Paragraph({
    numbering: { reference: 'num', level: 0, instance: inst },
    alignment: AlignmentType.JUSTIFIED, spacing: { line: LINE, lineRule: 'auto' },
    children: typeof t === 'string' ? T(t) : t,
  }));
};
const BULLETS = (items) => items.map((t) => new Paragraph({
  numbering: { reference: 'bul', level: 0 },
  alignment: AlignmentType.JUSTIFIED, spacing: { line: LINE, lineRule: 'auto' },
  children: typeof t === 'string' ? T(t) : t,
}));

// ---------------------------------------------------------------------------- math
const EMSP = String.fromCharCode(0x2003);
const THSP = String.fromCharCode(0x2004);   // 1/3 em, after commas inside formulas
const mr = (t) => new MathRun(t.replace(/  +/g, EMSP));
const msub = (b, s) => new MathSubScript({ children: [mr(b)], subScript: [mr(s)] });
const msup = (b, s) => new MathSuperScript({ children: [mr(b)], superScript: [mr(s)] });
const mfrac = (n, d) => new MathFraction({ numerator: n, denominator: d });
const msum = (sub, sup, body) => new MathSum(Object.assign({ children: body, subScript: sub }, sup ? { superScript: sup } : {}));
const mint = (sub, sup, body) => new MathIntegral({ children: body, subScript: sub, superScript: sup });
const mlim = (name, lim) => new MathLimitLower({ children: [mr(name)], limit: lim });
const mfun = (name, args) => new MathFunction({ name: [mr(name)], children: args });
// Display equation: a borderless 3-column table [ | formula | (n) ], so that the formula is
// alone in its paragraph and Word sets it in display style (full-size fractions, limits
// under operators). parts: strings (text; Cyrillic is set as normal text afterwards) or
// arrays of math nodes. EQCASES sets a system with a left brace; '&' aligns its rows.
const EQ_SIDE = CM(1.0);
const noLine = { style: BorderStyle.NONE, size: 0, color: 'FFFFFF' };
const noLines = { top: noLine, bottom: noLine, left: noLine, right: noLine };
const mathOf = (parts) => parts.flatMap((x) => (typeof x === 'string' ? [mr(x)] : x));
function eqTable(mathNodes, number) {
  const par = (align, kids) => new Paragraph({
    alignment: align, spacing: { line: LINE, lineRule: 'auto', before: 40, after: 40 }, children: kids,
  });
  const cell = (w, kids) => new TableCell({
    width: { size: w, type: WidthType.DXA }, borders: noLines, verticalAlign: VerticalAlign.CENTER, children: kids,
  });
  return new Table({
    width: { size: PAGE_W, type: WidthType.DXA }, columnWidths: [EQ_SIDE, PAGE_W - 2 * EQ_SIDE, EQ_SIDE],
    layout: TableLayoutType.FIXED, borders: TableBorders.NONE,
    rows: [new TableRow({
      cantSplit: true,
      children: [
        cell(EQ_SIDE, [par(AlignmentType.LEFT, [])]),
        cell(PAGE_W - 2 * EQ_SIDE, [par(AlignmentType.CENTER, [new OMath({ children: mathNodes })])]),
        cell(EQ_SIDE, [par(AlignmentType.RIGHT, number ? [run(`(${number})`)] : [])]),
      ],
    })],
  });
}
const EQ = (parts, number) => eqTable(mathOf(parts), number);
function EQCASES(lhs, rows, number) {
  const body = [...lhs, mr('§CASES§')];
  rows.forEach((r, i) => { if (i) body.push(mr('§ROW§')); body.push(...mathOf(r)); });
  body.push(mr('§ENDCASES§'));
  return eqTable(body, number);
}

// ============================================================================ content
const TITLE_RU = 'Верификация утверждений языковых моделей о лекарственных взаимодействиях при неполном источнике знаний: модель открытого мира с калиброванным воздержанием';
const TITLE_EN = 'Verification of language model claims about drug interactions under an incomplete knowledge source: an open-world model with calibrated abstention';
const children = [];

children.push(new Paragraph({ alignment: AlignmentType.LEFT, spacing: { line: LINE, after: 240 }, children: [run('УДК 004.89:615.03')] }));
children.push(C(TITLE_RU.toUpperCase(), { bold: true, after: 240 }));
children.push(C([run('© 2026 г.   '), run('И. О. Фамилия', { bold: true })]));
children.push(C('Наименование организации, город, страна', { italics: true }));
children.push(C('e-mail: artemmatrosov1716@gmail.com', { italics: true, after: 240 }));
children.push(P([run('Для цитирования: ', { italics: true, size: SZ_SMALL }),
  run(`Фамилия И. О. ${TITLE_RU} // Название журнала. 2026. Т. __, № __. С. __–__.`, { size: SZ_SMALL })], { after: 240, noIndent: true }));

const ABSTRACT_RU = 'Методы выявления галлюцинаций больших языковых моделей, основанные на сверке ответа с источником знаний, неявно предполагают полноту источника: утверждение, не найденное в источнике, признаётся ложным. Для лекарственных взаимодействий это допущение замкнутого мира не выполняется, поскольку справочники фиксируют обнаруженные взаимодействия, а не их отсутствие. В работе предложена модель верификации утверждений в предположении открытого мира. Источник представляется явно неполным типизированным графом, каждому утверждению сопоставляется калиброванная вера в существование взаимодействия, а вердикт принимает одно из трёх значений: «подтверждено», «противоречит», «неизвестно». Показано, что правило вердикта минимизирует ожидаемую асимметричную цену ошибки при возможности воздержания, верификатор закрытого мира является вырожденным частным случаем модели, а ошибка калибровки веры определяет верхнюю границу селективного риска. Предложена методика оценки верификаторов при контролируемой неполноте источника. '
  + `В эксперименте на графе из ${int(N.V)} вещества и ${int(N.E)} пар верификатор закрытого мира объявил ложными все истинные, но не зафиксированные в источнике взаимодействия, предложенная модель — ${pmPct('miss_rate_heldout')}; на утверждениях о парах вне источника селективная точность составила ${pm('selective_accuracy_U')} против ${bl('selective_accuracy_U')}, площадь под кривой «риск—покрытие» — ${num(ms.aurc_U.method_mean)} против ${num(ms.aurc_U.baseline_mean)}. `
  + `При удалении 70 % записей источника доля пропущенных взаимодействий не превысила ${num(ablAt(0.7).method_miss)} против ${num(ablAt(0.7).baseline_miss)}. Модель не зависит от конкретного источника, генератора ответов и модели оценки веры.`;
children.push(P([run('Аннотация. ', { bold: true }), ...T(ABSTRACT_RU)]));
children.push(P([run('Ключевые слова: ', { bold: true }), run('большие языковые модели, галлюцинации, верификация фактов, лекарственные взаимодействия, предположение открытого мира, граф знаний, селективное предсказание, калибровка, воздержание от ответа.')]));
children.push(EMPTY());

children.push(C(TITLE_EN.toUpperCase(), { bold: true, after: 180 }));
children.push(C([run('© 2026   '), run('I. O. Surname', { bold: true })]));
children.push(C('Affiliation, city, country', { italics: true }));
children.push(C('e-mail: artemmatrosov1716@gmail.com', { italics: true, after: 240 }));
const en = (x, d = 3) => x.toFixed(d);
const ABSTRACT_EN = 'Hallucination detection methods for large language models that check an answer against a knowledge source implicitly assume that the source is complete: a claim not found in the source is deemed false. For drug–drug interactions this closed-world assumption does not hold, because compendia record discovered interactions rather than their absence. We propose an open-world model for verifying such claims. The source is represented as an explicitly incomplete typed graph, each claim is mapped to a calibrated belief that the interaction exists, and the verdict takes one of three values: confirmed, refuted or unknown. We show that the verdict rule minimises the expected asymmetric cost of errors with a reject option, that the closed-world verifier is a degenerate special case of the model, and that the calibration error of the belief bounds the selective risk from above. We also propose a methodology for evaluating verifiers under controlled source incompleteness. '
  + `On a graph of ${N.V} substances and ${N.E.toLocaleString('en-US')} interacting pairs, the closed-world verifier refutes all true but unrecorded interactions, whereas the proposed model refutes ${(100 * ms.miss_rate_heldout.method_mean).toFixed(1)} ± ${(100 * ms.miss_rate_heldout.method_std).toFixed(1)}%; on claims about pairs outside the source it attains a selective accuracy of ${en(ms.selective_accuracy_U.method_mean)} ± ${en(ms.selective_accuracy_U.method_std)} versus ${en(ms.selective_accuracy_U.baseline_mean)} and an area under the risk–coverage curve of ${en(ms.aurc_U.method_mean)} versus ${en(ms.aurc_U.baseline_mean)}. `
  + `With 70% of source records removed, the share of missed interactions stays at ${en(ablAt(0.7).method_miss)} versus ${en(ablAt(0.7).baseline_miss)}. The model does not depend on the particular source, answer generator or belief estimator.`;
children.push(P([run('Abstract. ', { bold: true }), run(ABSTRACT_EN)]));
children.push(P([run('Keywords: ', { bold: true }), run('large language models, hallucinations, fact verification, drug–drug interactions, open-world assumption, knowledge graph, selective prediction, calibration, abstention.')]));
children.push(EMPTY());

// ---------------------------------------------------------------------------- Введение
children.push(H('Введение'));
children.push(P('Полипрагмазия — одновременный приём нескольких лекарственных средств — широко распространена у пожилых и коморбидных пациентов, и значимая доля нежелательных реакций связана с сочетаниями препаратов [[masnoon]]. Большие языковые модели (БЯМ) делают доступной консультационную поддержку на естественном языке, однако порождают правдоподобный, но не проверенный текст — галлюцинации [[ji, huang]]. В задаче лекарственной безопасности цена ошибок асимметрична: отрицание реального взаимодействия опаснее указания на несуществующее, а уверенный ответ без признака неопределённости опаснее честного отказа от ответа.'));
children.push(P('Методы выявления галлюцинаций либо оценивают согласованность нескольких ответов модели [[selfcheck]], либо сверяют атомарные утверждения ответа с внешним источником [[refchecker, factscore]], в том числе найденным поиском [[rag]]; для медицины предложены соответствующие бенчмарки [[xiong, medhalt]]. Методы второй группы объединяет общее допущение: утверждение, не подтверждённое источником, считается ложным. Это допущение замкнутого мира приемлемо для энциклопедических знаний, но не для лекарственных взаимодействий: справочники фиксируют обнаруженные взаимодействия, а не их отсутствие, и заметно расходятся между собой [[vitry, abarca]], а источники, построенные по данным фармаконадзора, дают иные перечни пар [[tatonetti]].'));
children.push(P('Смежные направления решают иные задачи. Методы предсказания взаимодействий по графовым и молекулярным данным [[zitnik, ryu]] и достройки графов знаний в открытом мире [[shi]] восполняют источник, но не определяют, как поступать с утверждением, которое источник не подтверждает и не опровергает. Теория селективного предсказания [[elyaniv, geifman, kamath]] и калибровки вероятностных оценок [[guo, zadrozny, niculescu]] даёт аппарат воздержания от ответа, однако к верификации утверждений против неполного источника он не применялся; оценки уверенности самой языковой модели [[kadavath]] не опираются на внешний источник и не исключают фабрикаций.'));
children.push(P('Цель работы — построить модель верификации утверждений БЯМ о лекарственных взаимодействиях, которая не трактует отсутствие записи в источнике как ложность утверждения, позволяет заранее ограничить риск ошибочного вердикта и не зависит от конкретного источника и генератора ответов. Вклад работы состоит в следующем:'));
children.push(...NUMLIST([
  'предложена формальная модель верификации в предположении открытого мира, в которой вердикт принимает три значения и определяется калиброванной верой в существование взаимодействия;',
  'дано теоретическое обоснование модели: правило вердикта минимизирует ожидаемую асимметричную цену ошибки при возможности воздержания, верификатор закрытого мира является вырожденным частным случаем модели, а ошибка калибровки определяет верхнюю границу селективного риска;',
  'предложена методика оценки верификаторов при контролируемой неполноте источника;',
  'получено экспериментальное подтверждение на графе лекарственных взаимодействий, включая устойчивость модели к снижению полноты источника.',
]));
children.push(P('Модель задаёт общую рамку, в которой источник знаний, модель оценки веры, извлечение утверждений из ответа и нормализация наименований препаратов являются взаимозаменяемыми компонентами. Сравнительное исследование их реализаций выходит за рамки настоящей работы.'));

// ---------------------------------------------------------------------------- tables / figures
const cellBorder = { style: BorderStyle.SINGLE, size: 4, color: '000000' };
const cellBorders = { top: cellBorder, bottom: cellBorder, left: cellBorder, right: cellBorder };
function makeTable(widthsCm, rows) {
  const widths = widthsCm.map(CM);
  const total = widths.reduce((a, b) => a + b, 0);
  return new Table({
    columnWidths: widths,
    width: { size: total, type: WidthType.DXA },
    rows: rows.map((r, ri) => new TableRow({
      tableHeader: ri === 0, cantSplit: true,
      children: r.map((txt, ci) => new TableCell({
        width: { size: widths[ci], type: WidthType.DXA }, borders: cellBorders,
        shading: ri === 0 ? { type: ShadingType.CLEAR, fill: 'EDEDED', color: 'auto' } : undefined,
        margins: { top: 50, bottom: 50, left: 90, right: 90 },
        children: [new Paragraph({
          alignment: ci === 0 ? AlignmentType.LEFT : AlignmentType.CENTER,
          spacing: { line: 240, lineRule: 'auto' }, keepNext: ri < rows.length - 1,
          children: T(String(txt), { size: SZ_SMALL, bold: ri === 0 }),
        })],
      })),
    })),
  });
}
const tableCaption = (t) => new Paragraph({
  alignment: AlignmentType.LEFT, keepNext: true,
  spacing: { before: 180, after: 60, line: 240, lineRule: 'auto' },
  children: [run(t, { size: SZ_SMALL })],
});
const afterTable = () => new Paragraph({ children: [run('', { size: SZ_SMALL })], spacing: { after: 120 } });
function figure(file, widthCm, caption) {
  const data = fs.readFileSync(path.join(FIG_DIR, file));
  const pxW = data.readUInt32BE(16);
  const pxH = data.readUInt32BE(20);
  const w = Math.round(widthCm / 2.54 * 96);
  return [
    new Paragraph({
      alignment: AlignmentType.CENTER, keepNext: true,
      spacing: { before: 180, after: 60, line: 240, lineRule: 'auto' },
      children: [new ImageRun({ data, type: 'png', transformation: { width: w, height: Math.round(w * pxH / pxW) } })],
    }),
    new Paragraph({
      alignment: AlignmentType.CENTER,
      spacing: { after: 180, line: 240, lineRule: 'auto' },
      children: T(caption, { size: SZ_SMALL }),
    }),
  ];
}

// ---------------------------------------------------------------------------- 1
children.push(H('1. Неполнота источника знаний о лекарственных взаимодействиях'));
children.push(P(`Рассмотрим открытый набор данных о лекарственных взаимодействиях, производный от DrugBank [[wishart]]: число веществ — ${int(N.V)}, записей о взаимодействиях — ${int(N.rows)}, неупорядоченных пар с записью — ${int(N.E)} (табл. 1). Из ${int(N.pairs)} возможных пар запись имеется лишь для ${pct(N.covered)}; для остальных ${pct(N.uncovered)} пар оба вещества известны источнику, но сведения о взаимодействии отсутствуют. Для сочетаний высших порядков пространство многократно больше: число возможных троек веществ составляет ${int(N.triples)}, пятёрок — около 1,2·10¹⁴.`));
children.push(tableCaption('Таблица 1. Характеристики источника знаний'));
children.push(makeTable([10.5, 5.0], [
  ['Показатель', 'Значение'],
  ['Число веществ |{V}|', int(N.V)],
  ['Число записей о взаимодействиях', int(N.rows)],
  ['Число неупорядоченных пар с записью |{E}|', int(N.E)],
  ['Доля пар с записью', pct(N.covered)],
  ['Доля пар без записи', pct(N.uncovered)],
  ['Число возможных троек веществ', int(N.triples)],
]));
children.push(afterTable());
children.push(P(`Сведения о взаимодействиях нового препарата накапливаются в ходе постмаркетингового наблюдения и на момент его одобрения отсутствуют. Кроме того, в использованном справочнике лекарственных средств (11${NBSP}826 препаратов) ${pct(N.noNode)} действующих веществ не представлены в графе вовсе. Следовательно, неполнота источника структурна и не устраняется выбором более полной базы: отсутствие записи означает отсутствие знания, а не знание об отсутствии взаимодействия. Это положение лежит в основе предлагаемой модели.`));

// ---------------------------------------------------------------------------- 2.1
children.push(H('2. Модель верификации в предположении открытого мира'));
children.push(P('Общая схема модели приведена на рис. 1: ответ языковой модели разбирается на атомарные утверждения, каждому утверждению сопоставляется вера в существование взаимодействия, вычисляемая по источнику или по модели оценки, а вердикт определяется положением веры относительно полосы воздержания. Ниже даны формальные определения (пп. 2.1–2.2), свойства модели (п. 2.3) и правила выбора полосы и метрики качества (п. 2.4).'));
children.push(...figure('fig1_scheme.png', 14.5, 'Рис. 1. Модель верификации: а — схема вычисления вердикта; б — области вердиктов на оси веры при полосе воздержания, выбранной в эксперименте (п. 4.1), и пороги правила (6) при {c_m} = 5, {c_fp} = 2, {c_a} = 0,5'));

children.push(lead('2.1. Источник и классы пар. ', 'Источник представляется типизированным графом'));
children.push(EQ([[mr('G=(V,E,τ,δ),  E⊆V×V,  τ:E→T,  δ:E→{↑,↓}')], ','], 1));
children.push(P('где {V} — множество веществ, {E} — множество наблюдаемых взаимодействий, {τ} сопоставляет ребру тип эффекта из конечного словаря {T} (фармакодинамический эффект, фармакокинетический механизм или риск нежелательных явлений), {δ} — направление изменения эффекта. Тип и направление извлекаются из текстовых описаний взаимодействий; паре может соответствовать несколько типизированных записей. Множество пар различных веществ разбивается на три непересекающихся класса:', { noIndent: true }));
children.push(EQ([[mr('{(a,b): a≠b}=E∪'), msup('E', '−'), mr('∪U')], ','], 2));
children.push(P('где {E^−} — пары, для которых имеется обоснованное предположение об отсутствии взаимодействия, {U} — пары, о которых источник сведений не содержит. В предположении открытого мира из ({a}, {b}) ∉ {E} не следует отсутствие взаимодействия. Для открытого справочника эталонного перечня «проверенного отсутствия» не существует, поэтому класс {E^−} может быть лишь эвристическим (его критерии и проверка приведены в разд. 5), а класс {U} составляет подавляющее большинство пар.', { noIndent: true }));

// ---------------------------------------------------------------------------- 2.2
children.push(lead('2.2. Утверждение, вера и вердикт. ', 'Ответ БЯМ разбирается на атомарные утверждения'));
children.push(EQ([[mr('c=(a,b,t,d,π),  π∈{0,1}')], ','], 3));
children.push(P('где {a}, {b} ∈ {V} — вещества, {t} ∈ {T} и {d} — заявленные тип и направление эффекта (могут отсутствовать), {π} = 1 для утверждения «взаимодействие есть» и {π} = 0 для утверждения «взаимодействия нет». Каждой паре сопоставляется вера — оценка вероятности существования взаимодействия:', { noIndent: true }));
children.push(EQCASES([mr('p(a,b)=')], [
  [[mr('&'), msub('p', 'E'), mr(','), mr('&'), mr('&')], '  если ', [mr('(a,b)∈E;')]],
  [[mr('&'), mr('κ(g(s(a,b))),'), mr('&'), mr('&')], '  если ', [mr('(a,b)∉E,')]],
], 4));
children.push(P('где {s} — модель оценки (достройки графа), ранжирующая пары по правдоподобию взаимодействия, {g} — монотонное калибрующее отображение, {κ} — усечение значений отрезком [{p_min}, {p_max}], {p_max} < {p_E}; усечение исключает ранжирование предсказанного взаимодействия выше наблюдаемого. От модели оценки требуется лишь возможность калибровки её выхода на данных источника.', { noIndent: true }));
children.push(P('Пусть Λ = ({λ_lo}, {λ_hi}) — полоса воздержания, а {σ}({c}) = 0, если пара наблюдается в источнике, но заявленные в утверждении тип или направление эффекта не совпадают ни с одной её записью, и {σ}({c}) = 1 в остальных случаях. Вердикт определяется положением веры {p} = {p}({a}, {b}) относительно полосы:'));
children.push(EQCASES([mr('v(c)=')], [
  [[mr('&')], '«противоречит»,', [mr('&'), mr('&')], '  если ', [mr('p∉Λ,' + THSP + '𝟙[p≥1/2]≠π;')]],
  [[mr('&')], '«подтверждено»,', [mr('&'), mr('&')], '  если ', [mr('p∉Λ,' + THSP + '𝟙[p≥1/2]=π,' + THSP + 'σ(c)=1;')]],
  [[mr('&')], '«неизвестно»', [mr('&'), mr('&')], '  в остальных случаях.'],
], 5));
children.push(P('Внутри полосы воздержания модель выносит вердикт «неизвестно»; вне её вердикт определяется сравнением решения о существовании взаимодействия ({p} ≥ 1/2) с полярностью утверждения. При несогласованности типа или направления вердикт «подтверждено» понижается до «неизвестно»: взаимодействие существует, но не в заявленной форме. Каждый вердикт сопровождается объяснением — записями источника для наблюдаемой пары либо признаками, на которых основана оценка {s}, для пары вне источника.'));


// ---------------------------------------------------------------------------- 2.3
const STMT = (label, title, text) => P([run(label + ' ', { bold: true }), run('(' + title + '). '), ...T(text, { italics: true })]);
const PROOF = (text) => P([run('Доказательство. ', { italics: true }), ...T(text), run(' ∎')]);
children.push(lead('2.3. Свойства модели. ', 'Пусть {y} = 1, если взаимодействие в паре утверждения существует, и {y} = 0 в противном случае, а {q}({p}) = P({y} = 1 | {p}) — условная вероятность взаимодействия при вере {p}; вера калибрована, если {q}({p}) = {p} [[guo]]. Вердикт (5) вместе с полярностью {π} однозначно задаёт решение о существовании взаимодействия: «есть», «нет» или воздержание (вердикт «неизвестно»). Цена ошибочного решения «нет» (пропуск реального взаимодействия) равна {c_m}, ошибочного решения «есть» — {c_fp}, воздержания — {c_a}, верного решения — нулю; в задаче лекарственной безопасности {c_m} > {c_fp}.'));
children.push(STMT('Утверждение 1', 'верификатор закрытого мира как вырожденный случай', 'Пусть {p_E} = 1 и {κ} ≡ 0, т. е. вера равна 1 для пар из {E} и 0 для остальных пар. Тогда при любой полосе Λ ⊂ (0, 1) правило (5) не выносит вердикт «неизвестно» ни по одному утверждению о паре вне {E} и признаёт ложным любое такое утверждение «взаимодействие есть», т. е. на парах вне источника совпадает с верификатором закрытого мира. Как следствие, на выборке из |{H}| истинных и |{N}| ложных утверждений «взаимодействие есть» о парах вне источника: а) все истинные утверждения объявляются ложными; б) покрытие равно 1, а селективная точность — |{N}| / (|{H}| + |{N}|); в) риск не зависит от покрытия, и площадь под кривой «риск—покрытие» равна |{H}| / (|{H}| + |{N}|); г) средняя цена ошибки равна {c_m}|{H}| / (|{H}| + |{N}|).'));
children.push(PROOF('Значения веры 0 и 1 не принадлежат интервалу Λ ⊂ (0, 1), а для пар вне {E} по определению {σ}({c}) = 1, поэтому воздержание по таким утверждениям невозможно, а решение о существовании взаимодействия совпадает с принадлежностью пары множеству {E}. Для пар вне {E} решение всегда «нет»: оно ошибочно ровно для |{H}| истинных утверждений, откуда следуют а), б) и г). Уверенность max({p}, 1 − {p}) = 1 одинакова для всех утверждений, поэтому упорядочение по уверенности не отделяет верные решения от ошибочных, и при любом покрытии ожидаемый риск равен доле ошибок |{H}| / (|{H}| + |{N}|), откуда следует в).'));
children.push(P('Таким образом, верификатор закрытого мира отличается от предлагаемой модели двумя компонентами — верой для пар вне источника и полосой воздержания. При пустой полосе ({λ_lo} = {λ_hi} = 1/2) модель вырождается в бинарный классификатор пар, т. е. в предсказатель взаимодействий без контроля риска. Модель обобщает оба подхода, а значения метрик закрытого мира на парах вне источника (разд. 4) являются следствием утверждения 1, а не особенностью данных.'));
children.push(STMT('Утверждение 2', 'оптимальность правила вердикта', 'Пусть вера калибрована, {c_a} < {c_m}{c_fp} / ({c_m} + {c_fp}) и {c_a} ≤ min({c_m}, {c_fp}) / 2. Тогда среди всех правил, зависящих от утверждения через {p} и {π}, условную ожидаемую цену решения для каждого утверждения с {σ}({c}) = 1 минимизирует правило (5) с полосой'));
children.push(EQ([[msub('λ', 'lo'), mr('='), mfrac([msub('c', 'a')], [msub('c', 'm')]), mr(',   '), msub('λ', 'hi'), mr('=1−'), mfrac([msub('c', 'a')], [msub('c', 'fp')])], '.'], 6));
children.push(P('Если же {c_a} ≥ {c_m}{c_fp} / ({c_m} + {c_fp}), воздержание не бывает оптимальным, и оптимальное правило сводится к порогу {c_fp} / ({c_m} + {c_fp}) [[elkan]].', { noIndent: true, italics: true }));
children.push(PROOF('При калиброванной вере ожидаемые цены решений «нет», «есть» и воздержания равны {c_m}{p}, {c_fp}(1 − {p}) и {c_a} соответственно. Решение «нет» оптимально, если {c_m}{p} ≤ {c_a} и {c_m}{p} ≤ {c_fp}(1 − {p}); решение «есть» — если {c_fp}(1 − {p}) ≤ {c_a} и {c_fp}(1 − {p}) ≤ {c_m}{p}. Первые неравенства этих пар равносильны {p} ≤ {λ_lo} и {p} ≥ {λ_hi}. Первое условие на цены равносильно {λ_lo} < {c_fp} / ({c_m} + {c_fp}) < {λ_hi}, поэтому вторые неравенства следуют из первых, а между порогами строго выгоднее воздержание. Второе условие на цены означает {λ_lo} ≤ 1/2 ≤ {λ_hi}, т. е. вне полосы решение совпадает с решением {p} ≥ 1/2 правила (5). Вердикт однозначно определяется решением и полярностью {π}, поэтому его цена равна цене решения. Наконец, min({c_m}{p}, {c_fp}(1 − {p})) ≤ {c_m}{c_fp} / ({c_m} + {c_fp}) при всех {p}, откуда следует последняя часть утверждения.'));
children.push(P('Утверждение 2 переносит правило оптимального отказа от решения [[chow, herbei]] на трёхзначный вердикт по утверждениям разной полярности с асимметричными ценами ошибок. При {c_m} = 5, {c_fp} = 2, {c_a} = 0,5 полоса (6) равна (0,10; 0,75) (рис. 1, б): из-за асимметрии цен для решения «нет» требуется более сильное свидетельство, чем для решения «есть». Утверждение 2 определяет выбор полосы, когда цены ошибок заданы, например регламентом медицинской организации. Если вместо цен задан допустимый уровень риска, полоса выбирается по критерию (9) (п. 2.4); связь ширины полосы, калибровки веры и достижимого риска устанавливает утверждение 3.'));
children.push(STMT('Утверждение 3', 'граница селективного риска', 'Пусть {λ_lo} ≤ 1/2 ≤ {λ_hi}, {φ}({λ}) — доля утверждений, по которым вынесен вердикт, отличный от «неизвестно» (покрытие), {R}({λ}) — вероятность ошибочного решения о существовании взаимодействия среди этих утверждений (селективный риск), {ε} = E|{p} − {q}({p})| — ожидаемая ошибка калибровки веры. Тогда для утверждений, вердикт по которым не понижается по условию {σ}({c}) = 0 (в частности, для всех утверждений о парах вне источника),'));
children.push(EQ([[mr('R(λ)≤'), mfun('max', [mr('('), msub('λ', 'lo'), mr(', 1−'), msub('λ', 'hi'), mr(')')]), mr('+'), mfrac([mr('ε')], [mr('φ(λ)')])], '.'], 7));
children.push(PROOF('При {p} ≥ {λ_hi} решение — «есть», и условная вероятность ошибки равна 1 − {q}({p}) ≤ (1 − {p}) + |{p} − {q}({p})| ≤ (1 − {λ_hi}) + |{p} − {q}({p})|. При {p} ≤ {λ_lo} решение — «нет», и условная вероятность ошибки равна {q}({p}) ≤ {λ_lo} + |{p} − {q}({p})|. Усредняя по утверждениям вне полосы, получаем {R}({λ}){φ}({λ}) ≤ max({λ_lo}, 1 − {λ_hi}){φ}({λ}) + E[|{p} − {q}({p})|; {p} ∉ Λ] ≤ max({λ_lo}, 1 − {λ_hi}){φ}({λ}) + {ε}, что равносильно (7).'));
children.push(P('Граница (7) разделяет вклад полосы и вклад калибровки: при идеальной калибровке риск не превосходит вероятности ошибки на границе полосы, а ошибка калибровки увеличивает границу обратно пропорционально покрытию. Поэтому сужение полосы повышает покрытие, но ослабляет гарантию, а контроль риска невозможен без контроля калибровки; по этой причине в модели вера калибруется отдельным отображением {g}, а не берётся непосредственно из модели оценки. Граница не требует предположений о модели оценки и о распределении пар; её эмпирическая проверка приведена в п. 4.3.'));

// ---------------------------------------------------------------------------- 2.4
children.push(lead('2.4. Выбор полосы и метрики качества. ', 'На выборке из {n} утверждений с истинными значениями {y_i} покрытие и селективный риск оцениваются величинами'));
children.push(EQ([[mr('φ(λ)='), mfrac([mr('|A(λ)|')], [mr('n')]), mr(',   R(λ)='), mfrac([mr('1')], [mr('|A(λ)|')]), msum([mr('i∈A(λ)')], null, [mr('𝟙['), msub('ŷ', 'i'), mr('≠'), msub('y', 'i'), mr(']')])], ','], 8));
children.push(P('где {A}({λ}) — множество утверждений с вердиктом, отличным от «неизвестно», {ŷ_i} — решение о существовании взаимодействия по {i}-му утверждению ({ŷ_i} = 1 при {p_i} ≥ 1/2). Если задан допустимый уровень риска {ρ}, полоса выбирается на отдельной валидационной выборке как полоса наибольшего покрытия при ограничении на риск:', { noIndent: true }));
children.push(EQ([[msup('λ', 'ρ'), mr('='), mlim('arg max', [mr('λ')]), mr(' φ(λ)')], '   при   ', [mr('R(λ)≤ρ')], '.'], 9));
children.push(P('Критерий (9) соответствует постановке селективной классификации с ограничением риска [[elyaniv, geifman]], полоса (6) — минимизации ожидаемой цены. Качество модели характеризуется площадью под кривой «риск—покрытие» (AURC), получаемой упорядочением утверждений по уверенности max({p}, 1 − {p}) [[elyaniv, geifman]], и средней ценой ошибки:'));
children.push(EQ([[mr('AURC='), mint([mr('0')], [mr('1')], [mr('R(φ) dφ')]), mr(',   C='), mfrac([mr('1')], [mr('n')]), msum([mr('i=1')], [mr('n')], [msub('L', 'i')])], ','], 10));
children.push(P('где {L_i} — цена решения по {i}-му утверждению (равна {c_m}, {c_fp}, {c_a} или нулю). Калибровка веры оценивается ожидаемой ошибкой калибровки ECE с 15 интервалами равной ширины [[guo]], которая служит выборочной оценкой величины {ε} в (7). AURC не зависит от выбора полосы и характеризует способность веры упорядочивать утверждения по надёжности; покрытие, селективная точность 1 − {R} и цена {C} характеризуют конкретную рабочую точку.', { noIndent: true }));

// ---------------------------------------------------------------------------- 3
children.push(H('3. Методика оценки при контролируемой неполноте источника'));
children.push(P('Для реального источника неизвестно, какие из пар без записи являются незафиксированными взаимодействиями, поэтому долю истинных утверждений, ошибочно объявленных ложными, непосредственно измерить нельзя. Предлагаемая методика моделирует неполноту контролируемо: из графа {G} удаляется случайное подмножество из {m} наблюдаемых пар вместе со всеми их записями, и полученный рабочий источник {G′} — единственное, что доступно верификатору. Удалённые пары являются истинными, но не зафиксированными в рабочем источнике взаимодействиями и служат эталоном для пар класса {U}. Оцениваемая выборка состоит из утверждений «взаимодействие есть» трёх классов равного объёма:'));
children.push(...BULLETS([
  'класс К (известные) — пары из рабочего источника {G′}; позволяет убедиться, что модель не теряет зафиксированных знаний;',
  'класс И (истинные незафиксированные) — удалённые пары; вердикт «противоречит» на этом классе является ложным обвинением, т. е. пропуском реального взаимодействия;',
  'класс О (ложные) — пары без записи в полном графе {G}, отобранные как трудные отрицательные примеры; вердикт «подтверждено» на этом классе является подтверждением выдуманного взаимодействия.',
]));
children.push(P('Поскольку полный граф {G} также неполон, часть пар класса О может оказаться незафиксированными взаимодействиями, и измеряемая доля ложных подтверждений является оценкой сверху. Случайные пары без записи, как правило, структурно далеки от пар с записью и легко отличимы от них, что завышает показатели методов предсказания связей [[lichtenwalter, yang]]. Поэтому пары класса О выбираются случайно среди 50 ближайших к вершине кандидатов по числу общих соседей. В эксперименте медиана числа общих соседей составила ' + int(N.cnHard) + ' для класса О и ' + int(N.cnHeld) + ' для класса И против ' + int(N.cnRand) + ' для случайных пар с тем же распределением степеней, т. е. по структурной близости классы И и О сопоставимы.'));
children.push(P('Различие закрытого и открытого мира проявляется только на парах вне рабочего источника: для пар класса К вердикт обеих моделей определяется записью. Поэтому основные метрики вычисляются на подмножестве утверждений о парах классов И и О (далее — подмножество {U}); дополнительно для класса И вычисляются доли ложных обвинений и подтверждённых утверждений, для класса О — доля ложных подтверждений. Чтобы оценка не была завышена утечкой сведений об оцениваемых парах, протокол должен удовлетворять следующим требованиям:'));
children.push(P('а) модель оценки и калибрующее отображение обучаются заново для каждого разбиения и только по рабочему источнику {G′};'));
children.push(P('б) пары оцениваемой выборки исключаются из обучающих и калибровочных выборок модели оценки, включая выборки отрицательных примеров;'));
children.push(P('в) полоса воздержания выбирается на отдельной валидационной выборке, не пересекающейся с оцениваемой;'));
children.push(P('г) основные метрики вычисляются на подмножестве {U}, поскольку утверждения о парах из источника тривиальны для обеих моделей и завышают совокупные показатели;'));
children.push(P('д) результаты усредняются по нескольким случайным разбиениям с повторным обучением модели оценки и приводятся со стандартным отклонением.'));
children.push(P('Методика не зависит от источника, модели оценки и способа извлечения утверждений и применима к любому верификатору, выносящему вердикт по паре веществ.'));

// ---------------------------------------------------------------------------- 4.1
children.push(H('4. Экспериментальное исследование'));
children.push(lead('4.1. Условия эксперимента. ', `Источником служил граф из разд. 1. Тип и направление эффекта извлекались из текстовых описаний взаимодействий правилами по словарю эффектов; доля записей с извлечённым типом составила ${pct(N.extr, 2)}. В качестве модели оценки {s} использован градиентный бустинг решающих деревьев [[friedman]] над топологическими признаками пары — числом общих соседей, индексами Жаккара и Адамик—Адара [[adamic, liben]] — и мерами пересечения профилей типов эффектов двух веществ. Калибрующее отображение {g} — изотоническая регрессия [[zadrozny, niculescu]], обученная на взаимодействиях, дополнительно удалённых из обучающего графа, т. е. в том же режиме, в котором находятся незафиксированные пары при оценке. Выбор модели оценки не является предметом работы: модель (4) допускает любую модель оценки, выход которой поддаётся калибровке.`));
children.push(P(`Вера наблюдаемых пар принята равной {p_E} = 0,97, вера остальных пар усекалась отрезком [0,02; 0,95]. Цены ошибок: {c_m} = 5, {c_fp} = 2, {c_a} = 0,5; устойчивость выводов к их соотношению проверена отдельно. Из графа удалялось {m} = 3000 пар; объём каждого класса — 2500 утверждений. Полоса воздержания выбрана по критерию (9) при {ρ} = 5 % на валидационном подмножестве {U} и составила (${num(N.band[0])}; ${num(N.band[1])}). Эксперимент повторён на пяти случайных разбиениях. Утверждения формировались по шаблонам и разбирались на атомарные утверждения (3) тем же разборщиком, который применяется к ответам БЯМ; извлечение утверждений из свободного текста ответов в работе не исследуется.`));
children.push(P('Базовым методом служил верификатор закрытого мира — та же система с верой, равной 1 для пар из {G′} и 0 для остальных пар (утверждение 1). Он воспроизводит решающее правило методов сверки с источником [[refchecker, factscore, rag]] для случая, когда источником служит граф, и изолирует влияние допущения о полноте источника: все прочие компоненты двух систем совпадают.'));

children.push(tableCaption('Таблица 2. Результаты верификации (пять разбиений, среднее ± стандартное отклонение)'));
children.push(makeTable([8.0, 3.3, 4.2], [
  ['Показатель', 'Закрытый мир', 'Предлагаемая модель'],
  ['Покрытие на {U}', bl('coverage_answered_U'), pm('coverage_answered_U')],
  ['Селективная точность на {U}', bl('selective_accuracy_U'), pm('selective_accuracy_U')],
  ['AURC на {U}', blpm('aurc_U'), pm('aurc_U')],
  ['Доля ложных обвинений на классе И', bl('miss_rate_heldout'), pm('miss_rate_heldout')],
  ['Доля подтверждённых утверждений класса И', bl('recovered_heldout'), pm('recovered_heldout')],
  ['Доля ложных подтверждений на классе О', bl('false_positive_rate'), pm('false_positive_rate')],
  ['Селективная точность (все утверждения)', bl('selective_accuracy'), pm('selective_accuracy')],
  ['AURC (все утверждения)', blpm('aurc'), pm('aurc')],
  ['Средняя цена ошибки {C}', bl('mean_safety_cost'), pm('mean_safety_cost')],
]));
children.push(afterTable());
children.push(...figure('fig2_verdicts.png', 15.0, 'Рис. 2. Распределение вердиктов по классам утверждений (одно разбиение): К — известные взаимодействия, И — истинные незафиксированные, О — ложные'));

// ---------------------------------------------------------------------------- 4.2
children.push(lead('4.2. Основные результаты. ', `Верификатор закрытого мира объявил ложными все утверждения класса И; его селективная точность на подмножестве {U} равна ${bl('selective_accuracy_U')}, а AURC — ${blpm('aurc_U')}, что совпадает с предсказанием утверждения 1 при |{H}| = |{N}| (отклонение AURC от 0,5 обусловлено порядком перебора утверждений с равной уверенностью). Предлагаемая модель объявила ложными ${pmPct('miss_rate_heldout')} утверждений класса И, подтвердила ${pmPct('recovered_heldout')} и воздержалась по остальным (табл. 2, рис. 2). Доля ложных подтверждений на классе О составила ${pmPct('false_positive_rate')}. На подмножестве {U} модель вынесла вердикт по ${pmPct('coverage_answered_U')} утверждений с селективной точностью ${pm('selective_accuracy_U')}; AURC на {U} снизилась с ${num(ms.aurc_U.baseline_mean)} до ${num(ms.aurc_U.method_mean)}, т. е. в ${num(N.aurcRatio, 1)} раза (рис. 3).`));

const cm = cost.map((r) => r.method);
const cbl = cost.map((r) => r.baseline);
children.push(P(`Средняя цена ошибки по всем утверждениям составила ${pm('mean_safety_cost')} против ${bl('mean_safety_cost')} у верификатора закрытого мира. Преимущество сохраняется при всех рассмотренных отношениях {c_m}/{c_fp} от ${num(N.costMin, 1)} до ${num(N.costMax, 0)} при неизменных {c_fp} и {c_a}: цена модели составила от ${num(Math.min(...cm))} до ${num(Math.max(...cm))}, цена закрытого мира — от ${num(Math.min(...cbl))} до ${num(Math.max(...cbl))}. Слабая зависимость цены модели от {c_m} объясняется тем, что пропуски у неё редки и основной вклад в цену вносит воздержание.`));
children.push(...figure('fig3_risk_coverage.png', 14.5, 'Рис. 3. Кривые «риск—покрытие» (одно разбиение); точкой отмечена рабочая точка модели на подмножестве утверждений о парах вне источника'));

// ---------------------------------------------------------------------------- 4.3
const cb = readJSON('cost_band_check.json');
const pct0 = (x) => (x === 0 ? '0' + NBSP + '%' : pct(x));
const cbRel = cb.cost_optimal_band_prop2.mean_cost / cb.grid_minimum.mean_cost - 1;
children.push(lead('4.3. Калибровка и проверка свойств модели. ', `Ошибка калибровки веры на подмножестве {U} составила ECE = ${num(N.ece)}, площадь под ROC-кривой веры при разделении классов И и О — ${num(N.auroc)}. Подстановка в (7) выбранной полосы, ECE в качестве оценки {ε} и среднего покрытия ${num(N.phiU, 2)} даёт верхнюю границу риска на {U}, равную ${num(N.bound, 2)}; наблюдаемый риск составил ${num(N.riskU)} ± ${num(N.riskUsd)}, т. е. граница выполняется с запасом, а сам риск в среднем не превышает бюджета {ρ} = 5 %, заданного при выборе полосы на валидационной выборке. Запас объясняется тем, что вера большинства утверждений вне полосы далека от её границ, тогда как (7) рассчитана на наихудший случай.`));
children.push(P(`Для проверки утверждения 2 на одном разбиении сопоставлены средние цены ошибки при разных полосах. Полоса (6), вычисленная только по ценам ошибок, дала среднюю цену ${num(cb.cost_optimal_band_prop2.mean_cost)}, полоса, выбранная по критерию (9), — ${num(cb.risk_budget_band.mean_cost)}. Минимум цены по сетке полос с шагом 0,01 равен ${num(cb.grid_minimum.mean_cost)} и достигается при полосе (${num(cb.grid_minimum.band[0], 2)}; ${num(cb.grid_minimum.band[1], 2)}), близкой к теоретической (0,10; 0,75); полоса (6) превышает минимум на ${pct(cbRel)}, что согласуется с ненулевой ошибкой калибровки. При этом риск на {U} при полосе (6) равен ${pct(cb.cost_optimal_band_prop2.risk_U)} при покрытии ${pct(cb.cost_optimal_band_prop2.coverage_U)}, а при полосе (9) — ${pct(cb.risk_budget_band.risk_U)} при покрытии ${pct(cb.risk_budget_band.coverage_U)}: выбор между критериями (6) и (9) есть выбор между минимизацией ожидаемой цены и гарантией уровня риска.`));
children.push(P(`Критерий (9) позволяет управлять соотношением риска и покрытия. Для бюджетов риска 1, 5 и 10 % покрытие на валидационной выборке составило ${pct(opCov('all_claims', 0.01))}, ${pct(opCov('all_claims', 0.05))} и ${pct(opCov('all_claims', 0.1))} по всем утверждениям и ${pct0(opCov('U_only', 0.01))}, ${pct(opCov('U_only', 0.05))} и ${pct(opCov('U_only', 0.1))} на подмножестве {U}. При бюджете 1 % модель воздерживается по всем утверждениям о парах вне источника: имеющихся сведений недостаточно, чтобы гарантировать столь малый риск, и вердикт без оснований не выносится.`));

// ---------------------------------------------------------------------------- 4.4
children.push(lead('4.4. Устойчивость к снижению полноты источника. ', 'Чтобы проверить, сохраняются ли выводы при меньшей полноте источника, фиксированный набор из 2000 истинных и 2000 ложных утверждений «взаимодействие есть» оценивался при удалении из источника от 0 до 70 % записей; модель оценки обучалась заново на каждом уровне, полоса воздержания не менялась (табл. 3, рис. 4).'));
children.push(tableCaption('Таблица 3. Показатели верификации при снижении полноты источника'));
children.push(makeTable([2.6, 2.6, 2.6, 2.9, 2.4, 2.4], [
  ['Полнота источника', 'Доля пропусков, закрытый мир', 'Доля пропусков, модель', 'Ложные обвинения, модель', 'Цена {C}, закрытый мир', 'Цена {C}, модель'],
  ...ablLevels.map((f) => {
    const r = ablAt(f);
    return [`${Math.round(100 * r.completeness)} %`, num(r.baseline_miss), num(r.method_miss),
      f > 0 ? num(r.method_falsealarm_heldout) : '—', num(r.baseline_cost), num(r.method_cost)];
  }),
]));
children.push(P('Примечание. Доля пропусков вычислена по всем истинным утверждениям, доля ложных обвинений — по истинным утверждениям, пары которых отсутствуют в источнике.', { size: SZ_SMALL, noIndent: true, line: 240, before: 60 }));
children.push(afterTable());
children.push(...figure('fig4_completeness.png', 16.0, 'Рис. 4. Зависимость показателей от полноты источника: а — доля пропусков; б — средняя цена ошибки'));
const ablMissMax = Math.max(...ablLevels.map((f) => ablAt(f).method_miss));
children.push(P(`Доля пропусков у верификатора закрытого мира растёт пропорционально доле удалённых записей и достигает ${num(ablAt(0.7).baseline_miss)}; у предлагаемой модели она не превышает ${num(ablMissMax)}, а доля ложных обвинений среди истинных утверждений, отсутствующих в источнике, остаётся в пределах ${pct(N.faMin)}–${pct(N.faMax)}. При полном источнике верификатор закрытого мира безошибочен и его средняя цена равна нулю, тогда как модель платит ${num(ablAt(0).method_cost)} за воздержание по части трудных отрицательных примеров: допущение замкнутого мира оптимально, когда оно выполняется. Уже при полноте 90 % цены сравниваются (${num(ablAt(0.1).baseline_cost)} и ${num(ablAt(0.1).method_cost)}), а при меньшей полноте преимущество модели растёт: при полноте 30 % её цена равна ${num(ablAt(0.7).method_cost)} против ${num(ablAt(0.7).baseline_cost)}. Поскольку реальные источники заведомо неполны (разд. 1), на практике реализуется именно второй режим.`));


// ---------------------------------------------------------------------------- 5
children.push(H('5. Обсуждение'));
children.push(P('Результаты показывают, что безопасность верификации определяется не столько полнотой источника, сколько тем, как модель обращается с его неполнотой. Верификатор закрытого мира превращает каждый пробел источника в ложное обвинение, причём это следствие самого допущения (утверждение 1), а не качества данных. Предлагаемая модель переводит пробел в одно из трёх состояний — подтверждение по вере, опровержение по вере или воздержание, — а утверждения 2 и 3 связывают выбор между ними с ценами ошибок и с калибровкой веры. Вердикт «неизвестно» при этом является не отказом системы, а информативным ответом, который передаётся пользователю вместе с объяснением.'));
children.push(lead('Критерии формирования класса {E^−}. ', `Для открытого справочника эталонного перечня пар с подтверждённым отсутствием взаимодействия не существует, поэтому класс {E^−} может формироваться только эвристически. В работе проверен следующий критерий: пара не имеет записи, а оба вещества хорошо изучены — степень каждого не ниже верхнего квартиля распределения степеней (${int(epi.degree_threshold)} взаимодействий); из таких пар случайно отбирались ${int(epi.size)}, которым приписывалась фиксированная вера 0,30. Критерий отвергнут по двум причинам. Во-первых, ${pct(epi.fraction_that_are_heldout_TRUE_edges)} отобранных пар (${epi.n_heldout_true_among_E_minus} из ${int(epi.size)}) оказались удалёнными истинными взаимодействиями, т. е. эвристика смешивает отсутствие взаимодействия с его незафиксированностью. Во-вторых, средняя вера модели оценки на этих парах составила ${num(epi.belief_mean_on_E_minus, 2)}, что противоречит предположению об отсутствии взаимодействия, а фиксированная вера 0,30 лежит внутри выбранной полосы и не влияет на вердикты. Поэтому в основном эксперименте класс {E^−} пуст. Он сохранён в модели (2) для источников, содержащих проверенные сведения об отсутствии взаимодействия, например результаты целенаправленных клинико-фармакологических исследований; критерием включения пары в {E^−} должно служить наличие такого свидетельства, а не отсутствие записи.`));
children.push(lead('Компоненты модели. ', 'Модель разделяет верификацию на взаимозаменяемые компоненты, каждый из которых может совершенствоваться без изменения правила вердикта и его гарантий: а) модель оценки веры для пар вне источника, включая пары с новыми препаратами, для которых записи о взаимодействиях ещё отсутствуют; б) извлечение атомарных утверждений из свободного текста ответа, включая отрицания и указания на тип и направление эффекта; в) нормализация наименований препаратов, в том числе торговых наименований на русском языке, к веществам источника. Требования к компонентам формулируются в терминах модели: для (а) — калибруемость выхода, поскольку от ошибки калибровки зависит граница (7); для (б) — точность разбора на утверждения вида (3); для (в) — доля верно сопоставленных наименований, поскольку ошибка сопоставления подменяет пару утверждения. Исследование реализаций этих компонентов составляет предмет отдельных работ.'));
children.push(lead('Валидация на ответах языковых моделей. ', 'Представленный эксперимент оценивает верификатор на утверждениях с известной истинностью, построенных по методике разд. 3; это позволяет измерить ошибки обоих типов, но не воспроизводит распределение утверждений в реальных ответах. Следующий этап — валидация на ответах современных БЯМ: формирование набора клинически значимых вопросов о сочетаниях препаратов, получение ответов нескольких моделей, независимая разметка утверждений экспертами-фармакологами и сопоставление вердиктов модели с экспертными при раздельном учёте ошибок извлечения утверждений и ошибок вердикта.'));
children.push(lead('Ограничения. ', 'Эталоном в эксперименте служит тот же неполный источник: удалённые пары заведомо истинны, но ложность пар класса О не гарантирована, поэтому доля ложных подтверждений оценена сверху. Модель оценивает пары веществ и не учитывает дозы, длительность приёма, лекарственные формы и сочетания трёх и более препаратов. Тип и направление эффекта извлекаются из текстовых описаний источника автоматически и могут содержать ошибки. Вера в существование взаимодействия не равна его клинической значимости: подтверждённое взаимодействие может не требовать изменения терапии. Система является средством информационной поддержки и не заменяет решения врача.'));

// ---------------------------------------------------------------------------- Заключение
children.push(H('Заключение'));
children.push(P('В работе предложена модель верификации утверждений больших языковых моделей о лекарственных взаимодействиях, не использующая допущение о полноте источника знаний. Источник представляется явно неполным типизированным графом, каждому утверждению сопоставляется калиброванная вера в существование взаимодействия, а вердикт принимает три значения. Доказано, что верификатор закрытого мира является вырожденным частным случаем модели, правило вердикта минимизирует ожидаемую асимметричную цену ошибки при возможности воздержания, а селективный риск ограничен сверху суммой слагаемого, определяемого полосой воздержания, и ошибки калибровки, делённой на покрытие. Предложена методика оценки верификаторов при контролируемой неполноте источника с требованиями, исключающими утечку сведений об оцениваемых парах.'));
children.push(P(`Экспериментально показано, что на утверждениях о парах вне источника модель снижает долю ложных обвинений истинных взаимодействий с ${bl('miss_rate_heldout')} до ${pm('miss_rate_heldout')} и площадь под кривой «риск—покрытие» — с ${num(ms.aurc_U.baseline_mean)} до ${num(ms.aurc_U.method_mean)}; теоретические свойства модели подтверждены эмпирически, а при удалении 70 % записей источника доля пропусков не превышает ${num(ablAt(0.7).method_miss)}. Модель не зависит от конкретного источника, генератора ответов и модели оценки веры, что позволяет совершенствовать эти компоненты независимо при сохранении гарантий правила вердикта.`));
children.push(P('Программная реализация модели и сценарии воспроизведения экспериментов доступны по запросу у автора; повторный запуск воспроизводит приведённые результаты в пределах указанных стандартных отклонений.'));

children.push(H('Финансирование'));
children.push(P('Исследование выполнено без внешнего финансирования.'));
children.push(H('Конфликт интересов'));
children.push(P('Автор заявляет об отсутствии конфликта интересов. / The author declares no conflict of interest.'));
children.push(H('Соответствие принципам этики'));
children.push(P('Работа выполнена на открытых обезличенных справочных данных о лекарственных средствах; исследования с участием людей или животных не проводились. Система является средством информационной поддержки и не предназначена для принятия клинических решений без участия врача.'));

// ---------------------------------------------------------------------------- references
const REFS = {
  masnoon: 'Masnoon N., Shakib S., Kalisch-Ellett L., Caughey G. E. What is polypharmacy? A systematic review of definitions // BMC Geriatrics. 2017. Vol. 17, No. 1. Art. 230.',
  ji: 'Ji Z., Lee N., Frieske R. et al. Survey of hallucination in natural language generation // ACM Computing Surveys. 2023. Vol. 55, No. 12. P. 1–38.',
  huang: 'Huang L., Yu W., Ma W. et al. A survey on hallucination in large language models: principles, taxonomy, challenges, and open questions // arXiv preprint arXiv:2311.05232. 2023.',
  selfcheck: 'Manakul P., Liusie A., Gales M. J. F. SelfCheckGPT: zero-resource black-box hallucination detection for generative large language models // Proc. EMNLP. 2023. P. 9004–9017.',
  refchecker: 'Hu X., Ru D., Qiu L. et al. RefChecker: reference-based fine-grained hallucination checker and benchmark for large language models // arXiv preprint arXiv:2405.14486. 2024.',
  factscore: 'Min S., Krishna K., Lyu X. et al. FActScore: fine-grained atomic evaluation of factual precision in long form text generation // Proc. EMNLP. 2023. P. 12076–12100.',
  rag: 'Lewis P., Perez E., Piktus A. et al. Retrieval-augmented generation for knowledge-intensive NLP tasks // Advances in Neural Information Processing Systems. 2020. Vol. 33. P. 9459–9474.',
  xiong: 'Xiong G., Jin Q., Lu Z., Zhang A. Benchmarking retrieval-augmented generation for medicine // Findings of the Association for Computational Linguistics: ACL 2024. 2024. P. 6233–6251.',
  medhalt: 'Pal A., Umapathi L. K., Sankarasubbu M. Med-HALT: medical domain hallucination test for large language models // Proc. 27th Conference on Computational Natural Language Learning (CoNLL). 2023. P. 314–334.',
  vitry: 'Vitry A. I. Comparative assessment of four drug interaction compendia // British Journal of Clinical Pharmacology. 2007. Vol. 63, No. 6. P. 709–714.',
  abarca: 'Abarca J., Malone D. C., Armstrong E. P. et al. Concordance of severity ratings provided in four drug interaction compendia // Journal of the American Pharmacists Association. 2004. Vol. 44, No. 2. P. 136–141.',
  tatonetti: 'Tatonetti N. P., Ye P. P., Daneshjou R., Altman R. B. Data-driven prediction of drug effects and interactions // Science Translational Medicine. 2012. Vol. 4, No. 125. Art. 125ra31.',
  zitnik: 'Zitnik M., Agrawal M., Leskovec J. Modeling polypharmacy side effects with graph convolutional networks // Bioinformatics. 2018. Vol. 34, No. 13. P. i457–i466.',
  ryu: 'Ryu J. Y., Kim H. U., Lee S. Y. Deep learning improves prediction of drug–drug and drug–food interactions // Proceedings of the National Academy of Sciences. 2018. Vol. 115, No. 18. P. E4304–E4311.',
  shi: 'Shi B., Weninger T. Open-world knowledge graph completion // Proc. 32nd AAAI Conference on Artificial Intelligence. 2018. P. 1957–1964.',
  elyaniv: 'El-Yaniv R., Wiener Y. On the foundations of noise-free selective classification // Journal of Machine Learning Research. 2010. Vol. 11. P. 1605–1641.',
};
Object.assign(REFS, {
  geifman: 'Geifman Y., El-Yaniv R. Selective classification for deep neural networks // Advances in Neural Information Processing Systems. 2017. Vol. 30. P. 4878–4887.',
  kamath: 'Kamath A., Jia R., Liang P. Selective question answering under domain shift // Proc. 58th Annual Meeting of the Association for Computational Linguistics. 2020. P. 5684–5696.',
  guo: 'Guo C., Pleiss G., Sun Y., Weinberger K. Q. On calibration of modern neural networks // Proc. ICML. 2017. P. 1321–1330.',
  zadrozny: 'Zadrozny B., Elkan C. Transforming classifier scores into accurate multiclass probability estimates // Proc. 8th ACM SIGKDD International Conference on Knowledge Discovery and Data Mining. 2002. P. 694–699.',
  niculescu: 'Niculescu-Mizil A., Caruana R. Predicting good probabilities with supervised learning // Proc. 22nd International Conference on Machine Learning. 2005. P. 625–632.',
  kadavath: 'Kadavath S., Conerly T., Askell A. et al. Language models (mostly) know what they know // arXiv preprint arXiv:2207.05221. 2022.',
  wishart: 'Wishart D. S., Feunang Y. D., Guo A. C. et al. DrugBank 5.0: a major update to the DrugBank database for 2018 // Nucleic Acids Research. 2018. Vol. 46, No. D1. P. D1074–D1082.',
  elkan: 'Elkan C. The foundations of cost-sensitive learning // Proc. 17th International Joint Conference on Artificial Intelligence (IJCAI). 2001. P. 973–978.',
  chow: 'Chow C. K. On optimum recognition error and reject tradeoff // IEEE Transactions on Information Theory. 1970. Vol. 16, No. 1. P. 41–46.',
  herbei: 'Herbei R., Wegkamp M. H. Classification with reject option // The Canadian Journal of Statistics. 2006. Vol. 34, No. 4. P. 709–721.',
  lichtenwalter: 'Lichtenwalter R. N., Lussier J. T., Chawla N. V. New perspectives and methods in link prediction // Proc. 16th ACM SIGKDD International Conference on Knowledge Discovery and Data Mining. 2010. P. 243–252.',
  yang: 'Yang Y., Lichtenwalter R. N., Chawla N. V. Evaluating link prediction methods // Knowledge and Information Systems. 2015. Vol. 45, No. 3. P. 751–782.',
  friedman: 'Friedman J. H. Greedy function approximation: a gradient boosting machine // The Annals of Statistics. 2001. Vol. 29, No. 5. P. 1189–1232.',
  adamic: 'Adamic L. A., Adar E. Friends and neighbors on the Web // Social Networks. 2003. Vol. 25, No. 3. P. 211–230.',
  liben: 'Liben-Nowell D., Kleinberg J. The link-prediction problem for social networks // Journal of the American Society for Information Science and Technology. 2007. Vol. 58, No. 7. P. 1019–1031.',
});
children.push(H('Список литературы'));
const usedRefs = [...citeNum.entries()].sort((x, y) => x[1] - y[1]);
const unknownRefs = usedRefs.filter(([k]) => !REFS[k]).map(([k]) => k);
if (unknownRefs.length) throw new Error('unknown citation keys: ' + unknownRefs.join(', '));
const unusedRefs = Object.keys(REFS).filter((k) => !citeNum.has(k));
if (unusedRefs.length) console.warn('WARNING: references never cited: ' + unusedRefs.join(', '));
usedRefs.forEach(([k, n]) => children.push(new Paragraph({
  alignment: AlignmentType.JUSTIFIED,
  spacing: { line: LINE, lineRule: 'auto' },
  indent: { left: CM(0.75), hanging: CM(0.75) },
  children: [run(`${n}. ${REFS[k]}`, { size: SZ_SMALL })],
})));

// ---------------------------------------------------------------------------- author, dates
children.push(EMPTY());
children.push(H('Сведения об авторе'));
children.push(P([run('Фамилия Имя Отчество', { bold: true }), run(' — студент / аспирант, Наименование организации, город, страна; ORCID: 0000-0000-0000-0000; e-mail: artemmatrosov1716@gmail.com.')]));
children.push(H('Information about the author'));
children.push(P([run('Surname Name Patronymic', { bold: true }), run(' — student / postgraduate, Affiliation, city, country; ORCID: 0000-0000-0000-0000; e-mail: artemmatrosov1716@gmail.com.')]));
children.push(EMPTY());
children.push(P('Статья поступила в редакцию __.__.2026; одобрена после рецензирования __.__.2026; принята к публикации __.__.2026.', { size: SZ_SMALL, noIndent: true }));
children.push(P('The article was submitted __.__.2026; approved after reviewing __.__.2026; accepted for publication __.__.2026.', { size: SZ_SMALL, noIndent: true }));

// ---------------------------------------------------------------------------- document
const listLevel = (format, text) => ({
  level: 0, format, text, alignment: AlignmentType.LEFT, suffix: LevelSuffix.SPACE,
  style: { paragraph: { indent: { left: 0, firstLine: CM(1.25) } } },
});
const doc = new Document({
  creator: 'VERDICT project',
  title: TITLE_RU,
  styles: {
    default: { document: { run: { font: FONT, size: SZ }, paragraph: { spacing: { line: LINE, lineRule: 'auto' } } } },
  },
  numbering: {
    config: [
      { reference: 'num', levels: [listLevel(LevelFormat.DECIMAL, '%1)')] },
      { reference: 'bul', levels: [listLevel(LevelFormat.BULLET, '–')] },
    ],
  },
  sections: [{
    properties: {
      page: {
        size: { width: convertMillimetersToTwip(210), height: convertMillimetersToTwip(297) },
        margin: { top: CM(2), bottom: CM(2), left: CM(3), right: CM(1.5) },
      },
    },
    footers: {
      default: new Footer({
        children: [new Paragraph({
          alignment: AlignmentType.CENTER,
          children: [new TextRun({ children: [PageNumber.CURRENT], font: FONT, size: SZ_SMALL })],
        })],
      }),
    },
    children,
  }],
});

// Upright (non-italic) math text for function names, abbreviations and descriptive
// subscripts: docx has no option for m:sty, so it is inserted into the OMML afterwards.
const UPRIGHT = '<m:rPr><m:sty m:val="p"/></m:rPr>';
function uprightMath(xml) {
  let out = xml;
  ['max', 'arg max', 'AURC='].forEach((t) => {
    out = out.split(`<m:r><m:t>${t}</m:t></m:r>`).join(`<m:r>${UPRIGHT}<m:t>${t}</m:t></m:r>`);
  });
  ['lo', 'hi', 'fp', 'm', 'a'].forEach((t) => {
    out = out.split(`<m:sub><m:r><m:t>${t}</m:t></m:r></m:sub>`).join(`<m:sub><m:r>${UPRIGHT}<m:t>${t}</m:t></m:r></m:sub>`);
  });
  // an n-ary operator without an upper limit still needs an (empty) m:sup by the schema
  const HIDE = '<m:supHide m:val="1"/></m:naryPr><m:sub>';
  for (let i = out.indexOf(HIDE); i >= 0; i = out.indexOf(HIDE, i + 1)) {
    const j = out.indexOf('</m:sub>', i + HIDE.length);
    if (out.startsWith('<m:sup', j + 8)) continue;
    out = out.slice(0, j + 8) + '<m:sup/>' + out.slice(j + 8);
  }
  // systems with a left brace (EQCASES markers)
  out = out.split('<m:r><m:t>§CASES§</m:t></m:r>').join('<m:d><m:dPr><m:begChr m:val="{"/><m:endChr m:val=""/></m:dPr><m:e><m:eqArr><m:e>');
  out = out.split('<m:r><m:t>§ROW§</m:t></m:r>').join('</m:e><m:e>');
  out = out.split('<m:r><m:t>§ENDCASES§</m:t></m:r>').join('</m:e></m:eqArr></m:e></m:d>');
  // Cyrillic words inside formulas are normal text in the body font
  const NOR = '<m:rPr><m:nor/></m:rPr><w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman"/></w:rPr>';
  const pieces = out.split('<m:r><m:t>');
  out = pieces[0] + pieces.slice(1).map((pc) => {
    const txt = pc.slice(0, pc.indexOf('</m:t>'));
    return '<m:r>' + (/[а-яА-ЯёЁ«»]/.test(txt) ? NOR : '') + '<m:t>' + pc;
  }).join('');
  out = out.split('<m:t>').join('<m:t xml:space="preserve">');
  return out;
}

Packer.toBuffer(doc)
  .then((buf) => JSZip.loadAsync(buf))
  .then(async (zip) => {
    const xml = await zip.file('word/document.xml').async('string');
    zip.file('word/document.xml', uprightMath(xml));
    return zip.generateAsync({ type: 'nodebuffer', compression: 'DEFLATE' });
  })
  .then((buf) => {
    fs.writeFileSync(OUT, buf);
    console.log('wrote', OUT, buf.length, 'bytes;', usedRefs.length, 'references');
  });
