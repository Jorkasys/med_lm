// ВАК-formatted research article (RU). Build:  node build_article.js
// Draft generator only: the final article (paper/VAK_article_VERDICT.docx) was edited further in
// Word (restored tables, related-work review, author fields), so this script writes to a separate
// file and must not overwrite it.
const fs = require('fs');
const path = require('path');
const {
  Document, Packer, Paragraph, TextRun, HeadingLevel, AlignmentType,
  Table, TableRow, TableCell, WidthType, ShadingType, BorderStyle,
  ImageRun, PageOrientation, LevelFormat, convertMillimetersToTwip,
} = require('docx');

const FIG = path.join(__dirname, '..', 'artifacts', 'figures');
const CM = (n) => Math.round(n * 566.93);      // cm -> DXA
const FONT = 'Times New Roman';
const SZ = 28;            // 14 pt (half-points)
const SZ_SMALL = 24;      // 12 pt for tables/captions
const LINE = 360;         // 1.5 spacing
const INDENT = CM(1.25);

// ---------- helpers ---------------------------------------------------------
const run = (text, opts = {}) => new TextRun({
  text, font: FONT, size: opts.size || SZ, bold: !!opts.bold,
  italics: !!opts.italics, superScript: !!opts.sup,
});

// body paragraph: justified, first-line indent, 1.5 spacing
const P = (text, opts = {}) => new Paragraph({
  alignment: opts.align || AlignmentType.JUSTIFIED,
  spacing: { line: opts.line || LINE, lineRule: 'auto', before: opts.before || 0, after: opts.after || 0 },
  indent: opts.noIndent ? undefined : { firstLine: INDENT },
  children: Array.isArray(text) ? text : [run(text, opts)],
});

// centered line, no indent
const C = (text, opts = {}) => new Paragraph({
  alignment: AlignmentType.CENTER,
  spacing: { line: opts.line || LINE, lineRule: 'auto', before: opts.before || 0, after: opts.after || 0 },
  children: Array.isArray(text) ? text : [run(text, opts)],
});

const H = (text, opts = {}) => new Paragraph({
  alignment: AlignmentType.LEFT,
  spacing: { line: LINE, lineRule: 'auto', before: 240, after: 120 },
  indent: { firstLine: INDENT },
  children: [run(text, { bold: true })],
  keepNext: true,
});

const EMPTY = () => new Paragraph({ children: [run('')], spacing: { line: LINE, lineRule: 'auto' } });

// table cell
const cell = (text, opts = {}) => new TableCell({
  width: { size: opts.w, type: WidthType.DXA },
  shading: opts.head ? { type: ShadingType.CLEAR, fill: 'EDEDED' } : undefined,
  margins: { top: 60, bottom: 60, left: 90, right: 90 },
  verticalAlign: 'center',
  children: [new Paragraph({
    alignment: opts.align || (opts.head ? AlignmentType.CENTER : AlignmentType.LEFT),
    spacing: { line: 240, lineRule: 'auto' },
    children: [run(text, { size: SZ_SMALL, bold: !!opts.head || !!opts.bold })],
  })],
});

function makeTable(widths, rows) {
  const total = widths.reduce((a, b) => a + b, 0);
  return new Table({
    columnWidths: widths,
    width: { size: total, type: WidthType.DXA },
    rows: rows.map((r, ri) => new TableRow({
      tableHeader: ri === 0,
      children: r.map((txt, ci) => cell(String(txt), {
        w: widths[ci], head: ri === 0,
        align: ci === 0 ? AlignmentType.LEFT : AlignmentType.CENTER,
      })),
    })),
  });
}

function figure(file, widthPx, ratio, caption) {
  const data = fs.readFileSync(path.join(FIG, file));
  return [
    new Paragraph({
      alignment: AlignmentType.CENTER,
      spacing: { before: 180, after: 60, line: 240, lineRule: 'auto' },
      children: [new ImageRun({
        data, type: 'png',
        transformation: { width: widthPx, height: Math.round(widthPx / ratio) },
      })],
    }),
    new Paragraph({
      alignment: AlignmentType.CENTER,
      spacing: { after: 180, line: 240, lineRule: 'auto' },
      children: [run(caption, { size: SZ_SMALL })],
    }),
  ];
}

const tableCaption = (t) => new Paragraph({
  alignment: AlignmentType.LEFT,
  spacing: { before: 180, after: 60, line: 240, lineRule: 'auto' },
  children: [run(t, { size: SZ_SMALL })],
});
const afterTable = () => new Paragraph({ children: [run('', { size: SZ_SMALL })], spacing: { after: 120 } });

// ---------- content ---------------------------------------------------------
const children = [];

// УДК
children.push(new Paragraph({
  alignment: AlignmentType.LEFT, spacing: { line: LINE, lineRule: 'auto', after: 240 },
  children: [run('УДК 004.89:615.03')],
}));

// Title RU
children.push(C('ВЕРИФИКАЦИЯ УТВЕРЖДЕНИЙ ЯЗЫКОВОЙ МОДЕЛИ О ЛЕКАРСТВЕННЫХ ВЗАИМОДЕЙСТВИЯХ ПРОТИВ ЯВНО НЕПОЛНОГО ТИПИЗИРОВАННОГО ГРАФА: ТРЁХЗНАЧНЫЙ ВЕРДИКТ И КАЛИБРОВАННОЕ ВОЗДЕРЖАНИЕ',
  { bold: true, after: 240 }));

// Authors RU
children.push(C([run('© 2026 г.   ', {}), run('И. О. Фамилия', { bold: true })], { after: 0 }));
children.push(C('Наименование организации, город, страна', { italics: true, after: 0 }));
children.push(C('e-mail: artemmatrosov1716@gmail.com', { italics: true, after: 240 }));
children.push(P([run('Для цитирования: ', { italics: true, size: SZ_SMALL }), run('Фамилия И. О. Верификация утверждений языковой модели о лекарственных взаимодействиях против явно неполного типизированного графа: трёхзначный вердикт и калиброванное воздержание // Название журнала. 2026. Т. __, № __. С. __–__.', { size: SZ_SMALL })], { after: 240 }));

// Abstract RU
children.push(P([run('Аннотация. ', { bold: true }), run(
  'Языковые модели при ответах о лекарственной безопасности склонны к галлюцинациям — уверенным утверждениям о несуществующих взаимодействиях либо пропуску реально опасных сочетаний. Существующие методы детекции галлюцинаций верифицируют ответ против источника истины, молча предполагая его полноту. В медицине это предположение ложно структурно: комбинаторика сочетаний, дефицит данных для новых препаратов и расхождение справочников делают полный источник недостижимым в принципе. В работе предложен метод верификации, который (1) моделирует источник как явно неполный типизированный граф, (2) частично достраивает недостающие рёбра калиброванной моделью предсказания связей и (3) выносит по каждому утверждению трёхзначный вердикт (подтверждено / противоречит / неизвестно) с калиброванной уверенностью и явным воздержанием. Эмпирическая база — граф из 1701 вещества и 191 541 взаимодействия (плотность 0,132). На контролируемом наборе утверждений closed-world-базлайн объявляет галлюцинацией 100 % истинных, но не зафиксированных источником взаимодействий; предложенный метод ошибочно отвергает лишь 2,4 % из них, уверенно восстанавливает 51 % достройкой, а на нетривиальных утверждениях даёт селективную точность 0,956 ± 0,017 против 0,500 и площадь под кривой «риск—покрытие» 0,066 ± 0,004 против 0,496 (среднее ± σ по пяти разбиениям с переобучением модели). Абляция по полноте источника показывает, что доля пропусков базлайна растёт до 0,697 при удалении 70 % рёбер, тогда как у метода не превышает 0,026. Метод параметризован источником: при повышении полноты он усиливается, а не обесценивается.'
)], { align: AlignmentType.JUSTIFIED }));

children.push(P([run('Ключевые слова: ', { bold: true }), run(
  'лекарственные взаимодействия, большие языковые модели, детекция галлюцинаций, граф знаний, предсказание связей, открытый мир, калибровка уверенности, селективное предсказание, безопасность пациента.'
)]));

children.push(EMPTY());

// Title EN
children.push(C('VERIFICATION OF LANGUAGE MODEL CLAIMS ABOUT DRUG INTERACTIONS AGAINST AN EXPLICITLY INCOMPLETE TYPED GRAPH: A THREE-VALUED VERDICT AND CALIBRATED ABSTENTION',
  { bold: true, after: 180 }));
children.push(C([run('© 2026   ', {}), run('I. O. Surname', { bold: true })], { after: 0 }));
children.push(C('Affiliation, city, country', { italics: true, after: 0 }));
children.push(C('e-mail: artemmatrosov1716@gmail.com', { italics: true, after: 240 }));

children.push(P([run('Abstract. ', { bold: true }), run(
  'Large language models answering drug-safety questions are prone to hallucination — confident assertions of non-existent interactions, or silence about genuinely dangerous ones. Existing hallucination detectors verify an answer against a source of truth while tacitly assuming that source is complete. In medicine this assumption is structurally false: the combinatorics of drug combinations, the data scarcity for newly approved substances, and the disagreement between compendia make a complete source unattainable in principle. This paper proposes a verification method that (1) models the source as an explicitly incomplete typed graph, (2) partially completes the missing edges by calibrated link prediction, and (3) issues a three-valued verdict for every claim (confirmed / refuted / unknown) with calibrated confidence and explicit abstention. The empirical basis is a graph of 1701 substances and 191 541 interactions (density 0.132). On a controlled claim set the closed-world baseline flags 100 % of true-but-unrecorded interactions as hallucinations, whereas the proposed method wrongly refutes only 2.4 % of them, confidently recovers 51 % through completion, and on the non-trivial claims attains a selective accuracy of 0.956 ± 0.017 versus 0.500 and an area under the risk–coverage curve of 0.066 ± 0.004 versus 0.496 (mean ± SD over five splits with model retraining). A source-completeness ablation shows the baseline miss rate rising to 0.697 when 70 % of edges are removed while the method stays below 0.026. The method is parameterised by its source: a more complete source strengthens it rather than making it redundant.'
)]));

children.push(P([run('Keywords: ', { bold: true }), run(
  'drug–drug interactions, large language models, hallucination detection, knowledge graph, link prediction, open-world assumption, confidence calibration, selective prediction, patient safety.'
)]));

children.push(EMPTY());

// ---- Введение --------------------------------------------------------------
children.push(H('Введение'));
children.push(P('Полипрагмазия — одновременный приём нескольких лекарственных средств — является массовым явлением у пожилых и коморбидных пациентов, и значимая доля нежелательных реакций связана с непроверенными сочетаниями препаратов [1]. Появление больших языковых моделей (БЯМ) сделало технически доступной консультационную поддержку пациента на естественном языке, однако породило новую проблему: модель порождает правдоподобный, но не проверенный текст [2]. Цена ошибки в лекарственной безопасности асимметрична — пропуск реального взаимодействия опаснее ложной тревоги, — и без внешнего заземления БЯМ допускает оба типа ошибок неконтролируемо и без сигнала о неуверенности.'));
children.push(P('Ответом на это стало семейство методов детекции галлюцинаций, верифицирующих утверждения модели против внешнего источника: SelfCheckGPT [3], RefChecker [4], подходы на основе поиска с дополненной генерацией [5] и атомарной проверки фактов [6]; их систематизация дана в обзорах [2, 27], а специфика медицинских галлюцинаций — в профильных бенчмарках [25, 28]. Все они, независимо от реализации, разделяют одно допущение: если утверждение не подтверждено источником, оно считается галлюцинацией. Это допущение замкнутого мира (closed-world assumption). Для энциклопедических доменов оно приемлемо, для лекарственной безопасности — нет.'));
children.push(P('Настоящая работа исходит из того, что неполнота медицинского источника является структурной и неустранимой, а не следствием бедности конкретной выборки. Отсюда центральная научная задача: как верифицировать утверждения языковой модели против источника, который сам неполон, не превращая пробелы источника ни в ложные опровержения, ни в молчаливое согласие.'));

children.push(H('1. Структурная неполнота источника'));
children.push(P('Обоснование неполноты не опирается на объём конкретного файла. Приведём четыре аргумента, не устраняемых никакими данными.'));
children.push(P([run('Аргумент 1 (комбинаторный). ', { italics: true }), run('Используемый граф содержит 1701 вещество, что даёт 1 445 850 возможных неупорядоченных пар. Наблюдается 191 135 уникальных пар, то есть покрыто лишь 13,2 % пространства; 86,8 % пар (1 254 715) не имеют записи при том, что оба вещества базе известны. Эти пары не означают отсутствия взаимодействия: справочники фиксируют обнаруженное, а не отсутствующее. Для сочетаний высших порядков предел абсолютен: троек препаратов — 818 833 050, пятёрок (типичная полипрагмазия) — около 1,18·10¹⁴. Соответствующих исследований физически не проводилось.')]));
children.push(P([run('Аргумент 2 (дефицит данных о новых препаратах). ', { italics: true }), run('Препарат, одобренный сегодня, почти не имеет данных о взаимодействиях; они накапливаются годами постмаркетингового наблюдения. Любая база максимально пуста именно там, где риск наиболее высок. Полноту нельзя приобрести — она ещё не существует.')]));
children.push(P([run('Аргумент 3 (расхождение источников). ', { italics: true }), run('Согласованность между компендиумами лекарственных взаимодействий низка: они расходятся в оценке тяжести и порой в самом наличии взаимодействия [7, 8]. Даже источники, построенные по данным фармаконадзора [26], дают иной перечень пар, чем справочники. Единой авторитетной истины не существует, поэтому верификатор, считающий один источник эталоном, неверен вдвойне.')]));
children.push(P([run('Аргумент 4 (иллюстрация на выборке). ', { italics: true }), run('В использованном справочнике из 11 826 препаратов 48,2 % уникальных действующих веществ (550 из 1141) вообще не имеют узла в графе взаимодействий. Это наглядная демонстрация того, что даже собранные вместе открытые источники оставляют существенные пробелы.')]));
children.push(P('Отсюда следует, что предположение открытого мира является не методологическим удобством, а обязательным требованием: отсутствие ребра есть отсутствие знания, а не знание об отсутствии.'));

children.push(H('2. Метод'));
children.push(P([run('2.1. Модель источника. ', { bold: true }), run('Источник моделируется как типизированный граф G = (V, E, τ, δ), где V — вещества, E ⊆ V × V — наблюдаемые взаимодействия, τ : E → T — тип эффекта, δ : E → {увеличение, уменьшение} — направление модуляции. Пары разделяются на три класса: E (известно, что взаимодействие есть), E⁻ (имеется основание предполагать отсутствие) и U (неизвестно, по построению большинство) [18]. В открытом источнике эталонного перечня проверенного отсутствия не существует, поэтому класс E⁻ может быть только эвристическим; критерии его формирования задаются явно и проверяются экспериментально (раздел 3). Задача метода — сократить U и корректно обращаться с остатком.')]));
children.push(P([run('2.2. Извлечение типов. ', { bold: true }), run('Тип эффекта и направление извлекаются из текстовых описаний взаимодействий автоматически, без обращения к языковой модели. Используется двухуровневая таксономия «категория — тип эффекта», охватывающая не только фармакодинамические эффекты, но и фармакокинетические механизмы, которыми описывается значительная часть записей. Извлечение покрывает практически все записи источника (табл. 1).')]));
children.push(P([run('2.3. Достройка графа. ', { bold: true }), run('Часть пар из U переводится в предсказанные рёбра Ê с вероятностью p(u, v), которую оценивает модель предсказания связей. Модель учитывает структуру графа [9, 10], типы эффектов веществ и графовые нейросетевые представления [11]; в отличие от методов предсказания лекарственных взаимодействий [16, 17] её задача — не наилучшее ранжирование пар, а калиброванная вера, пригодная для вынесения вердикта. Предсказанные рёбра всегда помечены и не смешиваются с наблюдаемыми.')]));
children.push(P([run('2.4. Трёхзначная верификация. ', { bold: true }), run('Ответ модели разбирается на атомарные утверждения вида «между A и B есть (нет) взаимодействие типа t». Каждое утверждение сводится к калиброванной вере p = P(взаимодействие существует), которая сопоставляется с полярностью утверждения. Вердикт выносится по правилу: наблюдаемое ребро — подтверждено; уверенно предсказанное отсутствие — противоречит; вера в полосе неопределённости — неизвестно. Утверждение о типе эффекта или направлении модуляции, не совпадающих с типизированными записями наблюдаемого ребра, не считается полным подтверждением и понижается до «неизвестно». Каждый вердикт сопровождается объяснением: для наблюдаемого ребра — типами и направлениями эффектов из источника, для достроенного — калиброванной верой, числом общих соседей и общими фармакологическими классами концов.')]));
children.push(P([run('2.5. Калиброванное воздержание. ', { bold: true }), run('Вера рекалибруется изотонической регрессией [21, 22]; качество оценивается ожидаемой ошибкой калибровки (ECE) [12] и кривой «риск—покрытие» в рамках селективного предсказания [13, 14, 23]; в отличие от подходов, опирающихся на самооценку уверенности языковой модели [24], уверенность здесь исходит из источника, а не из генератора. Полоса воздержания выбирается не произвольно, а под заданный клиницистом бюджет риска на отложенной выборке. Применяется асимметричная функция потерь: пропуск реального взаимодействия штрафуется сильнее ложной тревоги, а честное «недостаточно данных» — минимально.')]));

children.push(H('3. Данные и протокол оценки'));
children.push(P('Использованы два открытых набора: справочник Medicine_Details (11 826 препаратов) и производный от DrugBank [15] набор взаимодействий db_drug_interactions (191 541 запись). Характеристики построенного графа приведены в табл. 1.'));

children.push(tableCaption('Таблица 1. Характеристики типизированного графа взаимодействий'));
children.push(makeTable([CM(10.5), CM(5.0)], [
  ['Показатель', 'Значение'],
  ['Число веществ |V|', '1 701'],
  ['Уникальных наблюдаемых пар |E|', '191 135'],
  ['Типизированных утверждений', '191 541'],
  ['Возможных пар C(|V|, 2)', '1 445 850'],
  ['Плотность графа', '0,132'],
  ['Доля пар без записи', '86,8 %'],
  ['Средняя степень вершины', '224,7'],
  ['Возможных троек препаратов', '818 833 050'],
  ['Покрытие извлечения τ, δ', '99,98 %'],
]));
children.push(afterTable());

children.push(P('Оценочный набор строится полуавтоматически из наблюдаемых рёбер и содержит три класса утверждений с известной истиной: (а) истинные взаимодействия, присутствующие в рабочем источнике; (б) истинные взаимодействия, изъятые из рабочего источника, — контролируемая модель структурного пробела; (в) правдоподобные, но несуществующие взаимодействия. Такой набор измеряет качество компонента верификации, не требуя запуска конкретной языковой модели.'));
children.push(P([run('Существенное методическое замечание. ', { italics: true }), run('Оценка предсказания связей против случайных отрицательных пар на плотном графе обманчиво благоприятна: число общих соседей почти идеально разделяет классы, и вклад остальных признаков оказывается неразличим. Честная оценка требует топологически согласованных «трудных» отрицательных пар [19, 20] — несмежных пар с большим числом общих соседей, то есть именно эпистемически интересных пар из U. Все приводимые ниже результаты по достройке получены в этом режиме. Дополнительно исключена утечка сведений об изъятых рёбрах через признаки вершин.')]));
children.push(P([run('Критерии формирования класса E⁻. ', { italics: true }), run('В класс E⁻ включались несмежные пары, у которых оба вещества относятся к хорошо изученным: число зафиксированных взаимодействий каждого не ниже 75-го перцентиля распределения степеней (не менее 345 записей); отбиралось не более 4000 таких пар, и каждой присваивалась фиксированная вера p = 0,30. Основание эвристики: если бы два интенсивно изучаемых препарата взаимодействовали, запись с высокой вероятностью уже существовала бы. Эвристика проверялась двумя способами: (а) какая доля пар E⁻ совпадает с изъятыми из рабочего источника истинными рёбрами и (б) согласуется ли с ней вера, обученная предсказателем связей. Результат: 2,5 % (100 из 4000) пар E⁻ являются реальными взаимодействиями, средняя обученная вера на E⁻ равна 0,56, а фиксированное значение 0,30 лежит внутри всех выбранных полос воздержания. Поэтому класс E⁻ в заголовочных экспериментах не используется и описывается как проверенная и отвергнутая гипотеза; вердикт «противоречит» выносится только по калиброванной вере достройки.')]));
children.push(P([run('Протокол против утечки между обучением и оценкой. ', { italics: true }), run('Модель достройки и её калибратор обучаются заново для каждого рабочего разбиения и только по рабочему графу; все оцениваемые пары исключаются из обучения и калибровки, что проверяется автоматически. Калибратор обучается на рёбрах, изъятых из подгоночного графа, то есть в том же режиме, в каком оценивается изъятое ребро. Трудные отрицательные пары выбираются случайно среди кандидатов с большим числом общих соседей, а обучающий, калибровочный и оценочный пулы не пересекаются. Вера достройки ограничена сверху значением, меньшим веры наблюдаемого ребра, поэтому предсказанное ребро никогда не ранжируется выше наблюдаемого. Поскольку утверждения о наблюдаемых рёбрах обе системы подтверждают верно по построению, все показатели приводятся также на нетривиальном подмножестве (изъятые истинные рёбра и отрицательные пары), а полоса воздержания выбирается на отдельной отладочной выборке под бюджет риска именно на нетривиальных утверждениях. Разброс оценивается по пяти разбиениям с переобучением модели на каждом (выборочное стандартное отклонение и 95 %-й доверительный интервал).')]));

children.push(H('4. Результаты'));

children.push(P([run('4.1. Достройка графа. ', { bold: true }), run('Модель достройки является сменным компонентом метода; использованная в работе модель разделяет истинные и ложные взаимодействия на трудных отрицательных парах с AUROC порядка 0,9.')]));

children.push(P([run('4.2. Основное сравнение с closed-world. ', { bold: true }), run('Базлайн изолирует и воспроизводит само допущение замкнутого мира («нет в источнике — значит галлюцинация») на том же источнике и том же оценочном наборе, что исключает смешение эффекта допущения с деталями реализации конкретного детектора. Сводные результаты (среднее ± выборочное стандартное отклонение по пяти случайным разбиениям с переобучением модели достройки на каждом) приведены в табл. 2; поскольку утверждения о наблюдаемых рёбрах обе системы подтверждают верно по построению, показатели приведены также на нетривиальных утверждениях (изъятые истинные рёбра и отрицательные пары).')]));

children.push(tableCaption('Таблица 2. Сравнение предложенного метода с closed-world-базлайном'));
children.push(makeTable([CM(7.6), CM(4.0), CM(3.9)], [
  ['Метрика', 'Метод (open-world)', 'Базлайн (closed-world)'],
  ['Селективная точность, все утверждения', '0,979 ± 0,009', '0,667'],
  ['Селективная точность, нетривиальные утверждения', '0,956 ± 0,017', '0,500'],
  ['Ложные тревоги на изъятых истинных рёбрах', '0,024 ± 0,009', '1,000'],
  ['Доля пробела, восстановленная достройкой', '0,509 ± 0,064', '0,000'],
  ['Средняя цена ошибки', '0,228 ± 0,004', '1,667'],
  ['Площадь под кривой «риск—покрытие», все / нетривиальные', '0,028 ± 0,002 / 0,066 ± 0,004', '0,331 ± 0,010 / 0,496 ± 0,012'],
  ['Покрытие при риске ≤ 5 %, все / нетривиальные', '0,779 ± 0,013 / 0,513 ± 0,036', '0,000'],
]));
children.push(afterTable());

children.push(P('Ключевое различие сосредоточено в классе изъятых истинных взаимодействий: closed-world-базлайн объявляет галлюцинацией 100 % из них, тогда как предложенный метод относит их в категорию «неизвестно» либо восстанавливает достройкой (рис. 1). На известных фактах поведение систем совпадает; на нетривиальных утверждениях различие в площади под кривой «риск—покрытие» составляет 7-кратную величину, а на всех утверждениях — более порядка.'));
children.push(...figure('fig_verdict_contrast.png', 500, 1.95, 'Рис. 1. Распределение вердиктов по классам утверждений: предложенный метод (слева) и closed-world-базлайн (справа)'));
children.push(...figure('fig_risk_coverage.png', 400, 1.39, 'Рис. 2. Кривая «риск—покрытие»; отмечены рабочие точки при бюджетах риска 1, 5 и 10 %'));

children.push(P('Воздержание представляет собой настраиваемый бюджет риска: на отладочной выборке по всем утверждениям система отвечает на 56 % при риске не более 1 %, на 78 % — при 5 % и на 95 % — при 10 %; на нетривиальных утверждениях — на 47 % при 5 % и на 73 % при 10 % (бюджет 1 % на них недостижим без наблюдаемых рёбер). Рабочая полоса воздержания [0,116; 0,884] соответствует бюджету 5 % на нетривиальных утверждениях. Ожидаемая ошибка калибровки веры на парах вне источника составляет 0,022. Преимущество метода сохраняется при любом отношении цен «пропуск : ложная тревога» и увеличивается с ростом штрафа за пропуск.'));

children.push(P([run('4.3. Абляция по полноте источника. ', { bold: true }), run('Возражение о существовании более полных источников превращено в ось эксперимента. При фиксированном наборе запросов источник искусственно деградировался удалением 10—70 % рёбер. Результаты приведены в табл. 3 и на рис. 3.')]));

children.push(tableCaption('Таблица 3. Устойчивость к неполноте источника'));
children.push(makeTable([CM(3.6), CM(3.0), CM(3.0), CM(2.9), CM(2.9)], [
  ['Полнота', 'Пропуски (базлайн)', 'Пропуски (метод)', 'Цена (базлайн)', 'Цена (метод)'],
  ['100 %', '0,000', '0,000', '0,000', '0,165'],
  ['90 %', '0,087', '0,003', '0,217', '0,208'],
  ['70 %', '0,303', '0,007', '0,757', '0,468'],
  ['50 %', '0,490', '0,009', '1,225', '0,631'],
  ['30 %', '0,697', '0,026', '1,742', '0,812'],
]));
children.push(afterTable());

children.push(P('Базлайн деградирует монотонно: чем неполнее источник, тем большую долю реальных взаимодействий он клеймит галлюцинациями (доля ложных тревог на изъятых истинных рёбрах равна 1,000 на всех уровнях деградации против 0,019—0,037 у метода). Метод остаётся устойчивым, а прочтение кривой в сторону большей полноты показывает его улучшение. Тем самым метод является source-agnostic: более полные данные его усиливают, а не обесценивают.'));
children.push(...figure('fig_ablation.png', 520, 2.26, 'Рис. 3. Деградация систем при снижении полноты источника: цена ошибки (слева) и доля реальных взаимодействий, объявленных галлюцинациями (справа)'));

children.push(P([run('4.4. Проверка на свободном тексте. ', { bold: true }), run('Для приближения к реальному выходу языковой модели верификатор оценивался также на связных ответах-абзацах с внесёнными галлюцинациями. Метод выявляет подавляющее большинство выдуманных взаимодействий и опасных отрицаний реального взаимодействия, сохраняя почти все истинные, но не зафиксированные источником взаимодействия, тогда как closed-world-базлайн выявляет выдумки ценой отказа от всех таких фактов. Этот компромисс и составляет содержательное различие подходов.')]));

children.push(P([run('4.5. Связывание русскоязычных наименований. ', { bold: true }), run('Прикладным условием применимости системы является сопоставление русской формы наименования (ввод пациента или результат оптического распознавания упаковки) вершине графа: ошибка сопоставления подменяет пару, о которой выносится вердикт. Поэтому нормализация русскоязычных наименований к веществам источника является необходимым компонентом системы при работе с русскоязычным вводом.')]));

children.push(H('5. Обсуждение'));
children.push(P('Полученные результаты позволяют уточнить расстановку вкладов. Поскольку надёжная достройка зоны неизвестного фундаментально ограничена (разделяющая способность калиброванной веры на парах, не участвовавших в обучении и калибровке, составляет 0,878 AUROC, что позволяет уверенно восстановить около половины моделируемого пробела при 2,4 % ложных тревог), безопасность системы обеспечивается в первую очередь не достройкой, а трёхзначным вердиктом и калиброванным воздержанием. Это не ослабляет, а усиливает основной тезис работы: раз граф нельзя достроить полностью, честное «неизвестно» является не опцией, а необходимостью.'));
children.push(P('Границы применимости очерчены явно. Оценочный набор измеряет качество компонента верификации; внешняя валидность на ответах живой языковой модели с экспертной разметкой остаётся предметом дальнейшей работы. Класс отрицательных примеров формируется из правдоподобных несмежных пар, которые в силу самого тезиса работы могут оказаться истинными незафиксированными взаимодействиями, поэтому измеренная доля выявленных галлюцинаций является консервативной нижней оценкой. Класс E⁻ представляет собой явно обозначенную эвристику, а не эталонный перечень проверенного отсутствия, поскольку в открытом источнике такого перечня не существует. Система является инструментом информационной поддержки и не заменяет решение лечащего врача; неоднозначные случаи архитектурно направляются к специалисту политикой воздержания.'));
children.push(P('План валидации на ответах живых языковых моделей. Оценочный набор данной работы контролируем по построению и измеряет компонент верификации; следующий шаг — внешняя валидация по следующему протоколу. (1) Генераторы: локально дообученная модель и модели общего назначения; конвейер и верификатор при смене генератора не меняются. (2) Запросы: вопросы пациентского типа о парах препаратов, стратифицированные по состоянию источника (наблюдаемое ребро, изъятое истинное ребро, пара без записи), а также вопросы о сочетаниях высших порядков. (3) Разметка: независимые эксперты-фармакологи помечают каждое извлечённое утверждение как истинное, ложное или непроверяемое; согласованность экспертов оценивается статистически, а полнота разбора ответа на утверждения — относительно ручной сегментации. (4) Показатели: доля выявленных галлюцинаций, доля ложных тревог на истинных, но не зафиксированных фактах, покрытие при заданном бюджете риска и доля пропущенных опасных отрицаний; результаты сравниваются с синтетической оценкой раздела 4.4 и с closed-world-базлайном на тех же ответах.'));
children.push(P('Дополнительные ограничения, выявленные при аудите протокола. Разбор ответа на утверждения выполняется правилами с полярностью на уровне предложения: на контрольном наборе формулировок он в большинстве случаев верен, но конструкции с разной полярностью для разных пар в одном предложении («A взаимодействует с B, но не с C») не различает. Эвристический класс E⁻ (пары хорошо изученных препаратов без записи) проверен на данных и отвергнут: обученная вера не считает такие пары отсутствующими, а часть из них оказывается изъятыми истинными рёбрами; в заголовочных экспериментах он не используется. Извлечение типов эффектов проверено автоматически против независимых колонок источника; ручная экспертная проверка выборки записей остаётся предметом дальнейшей работы.'));

children.push(H('Заключение'));
children.push(P('Предложен и экспериментально обоснован метод верификации утверждений языковой модели о лекарственных взаимодействиях против явно неполного типизированного графа. Научная новизна состоит в следующем: (1) задача проверки достоверности медицинской языковой модели впервые формализована как верификация в предположении открытого мира с трёхзначным исходом вместо бинарного; (2) введена метрика безопасности на основе асимметричной цены ошибки и калиброванного воздержания, а рабочая точка выбирается под заданный бюджет риска; (3) экспериментально подтверждена устойчивость метода к полноте источника.'));
children.push(P('Дальнейшая работа предполагает валидацию на ответах живой языковой модели с экспертной разметкой, расширение оценки на сочетания высших порядков и интеграцию нескольких расходящихся справочников как источников с различной надёжностью.'));
children.push(P('Программная реализация, включая полный конвейер экспериментов и автоматические проверки корректности, воспроизводит все приведённые числовые результаты.'));

children.push(H('Финансирование'));
children.push(P('Исследование выполнено без внешнего финансирования. / The study received no external funding.'));
children.push(H('Конфликт интересов'));
children.push(P('Автор заявляет об отсутствии конфликта интересов. / The author declares no conflict of interest.'));
children.push(H('Соответствие принципам этики'));
children.push(P('Работа выполнена на открытых обезличенных справочных данных о лекарственных средствах; исследования с участием людей или животных не проводились. Система является инструментом информационной поддержки и не предназначена для принятия клинических решений без участия врача.'));

// ---- References ------------------------------------------------------------
children.push(H('Список литературы'));
const refs = [
  'Masnoon N., Shakib S., Kalisch-Ellett L., Caughey G. E. What is polypharmacy? A systematic review of definitions // BMC Geriatrics. 2017. Vol. 17, No. 1. Art. 230.',
  'Ji Z., Lee N., Frieske R. et al. Survey of hallucination in natural language generation // ACM Computing Surveys. 2023. Vol. 55, No. 12. P. 1–38.',
  'Manakul P., Liusie A., Gales M. J. F. SelfCheckGPT: zero-resource black-box hallucination detection for generative large language models // Proc. EMNLP. 2023. P. 9004–9017.',
  'Hu X., Ru D., Qiu L. et al. RefChecker: reference-based fine-grained hallucination checker and benchmark for large language models // arXiv preprint arXiv:2405.14486. 2024.',
  'Lewis P., Perez E., Piktus A. et al. Retrieval-augmented generation for knowledge-intensive NLP tasks // Advances in Neural Information Processing Systems. 2020. Vol. 33. P. 9459–9474.',
  'Min S., Krishna K., Lyu X. et al. FActScore: fine-grained atomic evaluation of factual precision in long form text generation // Proc. EMNLP. 2023. P. 12076–12100.',
  'Vitry A. I. Comparative assessment of four drug interaction compendia // British Journal of Clinical Pharmacology. 2007. Vol. 63, No. 6. P. 709–714.',
  'Abarca J., Malone D. C., Armstrong E. P. et al. Concordance of severity ratings provided in four drug interaction compendia // Journal of the American Pharmacists Association. 2004. Vol. 44, No. 2. P. 136–141.',
  'Adamic L. A., Adar E. Friends and neighbors on the Web // Social Networks. 2003. Vol. 25, No. 3. P. 211–230.',
  'Liben-Nowell D., Kleinberg J. The link-prediction problem for social networks // Journal of the American Society for Information Science and Technology. 2007. Vol. 58, No. 7. P. 1019–1031.',
  'Hamilton W. L., Ying R., Leskovec J. Inductive representation learning on large graphs // Advances in Neural Information Processing Systems. 2017. Vol. 30. P. 1024–1034.',
  'Guo C., Pleiss G., Sun Y., Weinberger K. Q. On calibration of modern neural networks // Proc. ICML. 2017. P. 1321–1330.',
  'El-Yaniv R., Wiener Y. On the foundations of noise-free selective classification // Journal of Machine Learning Research. 2010. Vol. 11. P. 1605–1641.',
  'Geifman Y., El-Yaniv R. Selective classification for deep neural networks // Advances in Neural Information Processing Systems. 2017. Vol. 30. P. 4878–4887.',
  'Wishart D. S., Feunang Y. D., Guo A. C. et al. DrugBank 5.0: a major update to the DrugBank database for 2018 // Nucleic Acids Research. 2018. Vol. 46, No. D1. P. D1074–D1082.',
  'Zitnik M., Agrawal M., Leskovec J. Modeling polypharmacy side effects with graph convolutional networks // Bioinformatics. 2018. Vol. 34, No. 13. P. i457–i466.',
  'Ryu J. Y., Kim H. U., Lee S. Y. Deep learning improves prediction of drug–drug and drug–food interactions // Proceedings of the National Academy of Sciences. 2018. Vol. 115, No. 18. P. E4304–E4311.',  'Shi B., Weninger T. Open-world knowledge graph completion // Proc. 32nd AAAI Conference on Artificial Intelligence. 2018. P. 1957–1964.',
  'Lichtenwalter R. N., Lussier J. T., Chawla N. V. New perspectives and methods in link prediction // Proc. 16th ACM SIGKDD International Conference on Knowledge Discovery and Data Mining. 2010. P. 243–252.',
  'Yang Y., Lichtenwalter R. N., Chawla N. V. Evaluating link prediction methods // Knowledge and Information Systems. 2015. Vol. 45, No. 3. P. 751–782.',
  'Zadrozny B., Elkan C. Transforming classifier scores into accurate multiclass probability estimates // Proc. 8th ACM SIGKDD International Conference on Knowledge Discovery and Data Mining. 2002. P. 694–699.',
  'Niculescu-Mizil A., Caruana R. Predicting good probabilities with supervised learning // Proc. 22nd International Conference on Machine Learning. 2005. P. 625–632.',
  'Kamath A., Jia R., Liang P. Selective question answering under domain shift // Proc. 58th Annual Meeting of the Association for Computational Linguistics. 2020. P. 5684–5696.',
  'Kadavath S., Conerly T., Askell A. et al. Language models (mostly) know what they know // arXiv preprint arXiv:2207.05221. 2022.',
  'Pal A., Umapathi L. K., Sankarasubbu M. Med-HALT: medical domain hallucination test for large language models // Proc. 27th Conference on Computational Natural Language Learning (CoNLL). 2023. P. 314–334.',
  'Tatonetti N. P., Ye P. P., Daneshjou R., Altman R. B. Data-driven prediction of drug effects and interactions // Science Translational Medicine. 2012. Vol. 4, No. 125. Art. 125ra31.',
  'Huang L., Yu W., Ma W. et al. A survey on hallucination in large language models: principles, taxonomy, challenges, and open questions // arXiv preprint arXiv:2311.05232. 2023.',
  'Xiong G., Jin Q., Lu Z., Zhang A. Benchmarking retrieval-augmented generation for medicine // Findings of the Association for Computational Linguistics: ACL 2024. 2024. P. 6233–6251.',
];
refs.forEach((r, i) => {
  children.push(new Paragraph({
    alignment: AlignmentType.JUSTIFIED,
    spacing: { line: LINE, lineRule: 'auto' },
    indent: { left: CM(0.75), hanging: CM(0.75) },
    children: [run(`${i + 1}. ${r}`, { size: SZ_SMALL })],
  }));
});

children.push(EMPTY());
children.push(H('Сведения об авторе'));
children.push(P([run('Фамилия Имя Отчество', { bold: true }), run(' — студент / аспирант, Наименование организации, город, страна; ORCID: 0000-0000-0000-0000; e-mail: artemmatrosov1716@gmail.com.')]));
children.push(H('Information about the author'));
children.push(P([run('Surname Name Patronymic', { bold: true }), run(' — student / postgraduate, Affiliation, city, country; ORCID: 0000-0000-0000-0000; e-mail: artemmatrosov1716@gmail.com.')]));
children.push(EMPTY());
children.push(P('Статья поступила в редакцию __.__.2026; одобрена после рецензирования __.__.2026; принята к публикации __.__.2026.', { size: SZ_SMALL }));
children.push(P('The article was submitted __.__.2026; approved after reviewing __.__.2026; accepted for publication __.__.2026.', { size: SZ_SMALL }));

// ---------- document --------------------------------------------------------
const doc = new Document({
  creator: 'VERDICT project',
  title: 'Верификация утверждений языковой модели о лекарственных взаимодействиях',
  styles: {
    default: {
      document: { run: { font: FONT, size: SZ }, paragraph: { spacing: { line: LINE, lineRule: 'auto' } } },
    },
  },
  sections: [{
    properties: {
      page: {
        size: { width: convertMillimetersToTwip(210), height: convertMillimetersToTwip(297) },
        margin: { top: CM(2), bottom: CM(2), left: CM(3), right: CM(1.5) },
      },
    },
    children,
  }],
});

Packer.toBuffer(doc).then((buf) => {
  const out = path.join(__dirname, 'VAK_article_VERDICT_generated.docx');
  fs.writeFileSync(out, buf);
  console.log('wrote', out, buf.length, 'bytes');
});
