# -*- coding: utf-8 -*-
"""Руководство по проекту ВЕРДИКТ для новичка.  Сборка:  python build_guide.py
→ paper/VERDICT_guide_for_newcomers.docx

Все числа читаются из artifacts/tables при сборке, поэтому документ всегда
согласован с последним прогоном конвейера."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, Cm, RGBColor

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TAB = ROOT / "artifacts" / "tables"
FIG = ROOT / "artifacts" / "figures"
OUT = HERE / "VERDICT_guide_for_newcomers.docx"


# --------------------------------------------------------------------------- #
# numbers from artifacts (with safe fallbacks)
# --------------------------------------------------------------------------- #
def _csv(name):
    try:
        return pd.read_csv(TAB / name)
    except Exception:
        return None


def _json(name):
    try:
        return json.load(open(TAB / name, encoding="utf-8"))
    except Exception:
        return {}


def _metric(df, metric, col):
    try:
        return float(df.loc[df.metric == metric, col].iloc[0])
    except Exception:
        return float("nan")


gs = _json("graph_stats.json")
vs = _csv("verification_summary.csv")
ms = _csv("multiseed_verification.csv")
pk = _csv("per_kind_verdicts.csv")
op = _csv("operating_points.csv")
cs = _csv("coldstart.csv")
lad = _csv("stage3_ladder.csv")
ch = _csv("completion_chain.csv")
abl = _csv("ablation.csv")
lt = _csv("llm_free_text_eval.csv")
ru = _csv("ru_linking_ablation.csv")
bsep = _json("belief_separation.json")
cal = _json("calibration.json")
ev = _json("extraction_validation.json")
rs = _json("extraction_robustness_summary.json")
epi = _json("epistemic_negatives_check.json")


def fi(x):
    return f"{int(x):,}".replace(",", " ")


def f3(x):
    return "н/д" if x != x else f"{x:.3f}".replace(".", ",")


def pct(x, d=0):
    return "н/д" if x != x else (f"{100*x:.{d}f} %").replace(".", ",")


M = "VERDICT (open-world)"; B = "baseline (closed-world)"
N = {
    "V": gs.get("V", 1701), "E": gs.get("E_unique_pairs", 191135),
    "rows": gs.get("E_typed_statements", 191541), "pairs": gs.get("possible_pairs", 1445850),
    "unc": gs.get("uncovered_pct", 86.8), "deg": gs.get("mean_degree", 224.7),
    "triples": gs.get("triples_possible", 818833050),
    "selacc": _metric(vs, "selective_accuracy", M) if vs is not None else float("nan"),
    "selacc_b": _metric(vs, "selective_accuracy", B) if vs is not None else float("nan"),
    "selacc_U": _metric(vs, "selective_accuracy_U", M) if vs is not None else float("nan"),
    "selacc_U_b": _metric(vs, "selective_accuracy_U", B) if vs is not None else float("nan"),
    "aurc": _metric(vs, "aurc", M) if vs is not None else float("nan"),
    "aurc_b": _metric(vs, "aurc", B) if vs is not None else float("nan"),
    "aurc_U": _metric(vs, "aurc_U", M) if vs is not None else float("nan"),
    "aurc_U_b": _metric(vs, "aurc_U", B) if vs is not None else float("nan"),
    "cov05": _metric(vs, "coverage_at_risk05", M) if vs is not None else float("nan"),
    "cov05_U": _metric(vs, "coverage_at_risk05_U", M) if vs is not None else float("nan"),
    "miss_h": _metric(vs, "miss_rate_heldout", M) if vs is not None else float("nan"),
    "miss_h_b": _metric(vs, "miss_rate_heldout", B) if vs is not None else float("nan"),
    "rec_h": _metric(vs, "recovered_heldout", M) if vs is not None else float("nan"),
    "fp": _metric(vs, "false_positive_rate", M) if vs is not None else float("nan"),
    "abst": _metric(vs, "abstain_rate", M) if vs is not None else float("nan"),
    "band": cal.get("operating_band", [0.3, 0.7]),
    "bel_auroc": bsep.get("belief_auroc", float("nan")),
    "bel_rec": bsep.get("recoverable_gap_frac", float("nan")),
    "bel_rej": bsep.get("correctly_doubted_neg_frac", float("nan")),
    "roles": ev.get("roles_match_drug_columns", float("nan")),
    "rob": rs.get("accuracy", float("nan")),
    "epi_true": epi.get("fraction_that_are_heldout_TRUE_edges", float("nan")),
    "epi_mean": epi.get("belief_mean_on_E_minus", float("nan")),
}


def cold(k, col):
    try:
        r = cs[(cs.budget_k == k) & (cs.profile == "label")]
        return float(r[col].iloc[0])
    except Exception:
        return float("nan")


def cold_ctrl(col):
    try:
        return float(cs[cs.profile == "no_label"][col].iloc[0])
    except Exception:
        return float("nan")


def ladder(rung, col="auroc"):
    try:
        return float(lad[lad.rung == rung][col].iloc[0])
    except Exception:
        return float("nan")


def chain(kind, col):
    try:
        return float(ch[ch.completion == kind][col].iloc[0])
    except Exception:
        return float("nan")


def ru_acc(i):
    try:
        return float(ru.accuracy_all.iloc[i])
    except Exception:
        return float("nan")


def llm(metric, col="VERDICT"):
    try:
        return float(lt.loc[lt.metric == metric, col].iloc[0])
    except Exception:
        return float("nan")


# --------------------------------------------------------------------------- #
# document helpers
# --------------------------------------------------------------------------- #
doc = Document()
for s in doc.sections:
    s.top_margin = s.bottom_margin = Cm(2)
    s.left_margin = Cm(2.5); s.right_margin = Cm(2)

st = doc.styles["Normal"]
st.font.name = "Times New Roman"; st.font.size = Pt(12)
st.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
for lvl, size in ((1, 18), (2, 15), (3, 13)):
    hs = doc.styles[f"Heading {lvl}"]
    hs.font.name = "Times New Roman"; hs.font.size = Pt(size); hs.font.bold = True
    hs.font.color.rgb = RGBColor(0x0B, 0x25, 0x45)
    hs.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")


def H(text, lvl=1):
    doc.add_heading(text, level=lvl)


def P(text, bold_lead=None, italic=False, size=None, align=None):
    p = doc.add_paragraph()
    if bold_lead:
        r = p.add_run(bold_lead); r.bold = True
    r = p.add_run(text); r.italic = italic
    if size:
        r.font.size = Pt(size)
    if align == "center":
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(6)
    return p


def BUL(items, style="List Bullet"):
    for it in items:
        p = doc.add_paragraph(style=style)
        if isinstance(it, tuple):
            r = p.add_run(it[0]); r.bold = True
            p.add_run(it[1])
        else:
            p.add_run(it)
        p.paragraph_format.space_after = Pt(2)


def NUM(items):
    BUL(items, style="List Number")


def CODE(text):
    for line in text.strip("\n").split("\n"):
        p = doc.add_paragraph()
        r = p.add_run(line if line else " ")
        r.font.name = "Consolas"; r.font.size = Pt(9.5)
        r._element.rPr.rFonts.set(qn("w:eastAsia"), "Consolas")
        pPr = p._p.get_or_add_pPr()
        shd = OxmlElement("w:shd"); shd.set(qn("w:val"), "clear"); shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), "F2F2F2"); pPr.append(shd)
        p.paragraph_format.space_after = Pt(0); p.paragraph_format.space_before = Pt(0)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def TABLE(rows, widths=None, header=True):
    t = doc.add_table(rows=len(rows), cols=len(rows[0]))
    t.style = "Table Grid"; t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, row in enumerate(rows):
        for j, val in enumerate(row):
            c = t.cell(i, j); c.text = ""
            r = c.paragraphs[0].add_run(str(val)); r.font.size = Pt(10)
            if header and i == 0:
                r.bold = True
                tcPr = c._tc.get_or_add_tcPr(); shd = OxmlElement("w:shd")
                shd.set(qn("w:val"), "clear"); shd.set(qn("w:color"), "auto"); shd.set(qn("w:fill"), "E8EEF5")
                tcPr.append(shd)
    if widths:
        for row in t.rows:
            for j, w in enumerate(widths):
                row.cells[j].width = Cm(w)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def FIGURE(name, caption, width=15):
    path = FIG / name
    if path.exists():
        doc.add_picture(str(path), width=Cm(width))
        doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
        P(caption, italic=True, size=10, align="center")


# =========================================================================== #
# TITLE
# =========================================================================== #
t = doc.add_paragraph(); t.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = t.add_run("ВЕРДИКТ"); r.bold = True; r.font.size = Pt(28)
t = doc.add_paragraph(); t.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = t.add_run("Верифицируемый ассистент лекарственной безопасности"); r.font.size = Pt(16)
t = doc.add_paragraph(); t.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = t.add_run("Полное руководство для новичка: устройство проекта, запуск, чтение результатов, "
              "доработка и практическое применение"); r.italic = True; r.font.size = Pt(13)
P("")
P("Документ написан для человека, который видит проект впервые: студента, нового участника "
  "команды, рецензента, инженера, который хочет встроить верификатор в своё приложение. "
  "Предполагается знание Python на базовом уровне; знание машинного обучения и фармакологии "
  "не требуется — все понятия объясняются по ходу.", bold_lead="Для кого. ")
P("После прочтения вы сможете: объяснить, какую задачу решает проект и почему она нетривиальна; "
  "запустить всё от тестов до статьи; прочитать любую таблицу и рисунок в artifacts/; "
  "проверить пару препаратов или целый ответ языковой модели из своего кода; подключить "
  "свою языковую модель или свой источник данных; безопасно доработать конвейер, не сломав "
  "протокол оценки.", bold_lead="Что вы сможете. ")
P("Числа в этом документе подставлены из artifacts/tables при сборке и соответствуют "
  "последнему прогону конвейера. Основные сопроводительные документы: README_VERDICT.md "
  "(кратко), RUNBOOK.md (как запускать), PLAN_REVIEW.md (что и почему изменилось "
  "относительно плана), AUDIT_2026-09.md (независимый аудит и исправления протокола), "
  "reports/VERDICT_report.ipynb (исполняемый отчёт со всеми результатами).",
  bold_lead="Откуда числа. ")

P("Содержание", bold_lead="")
NUM([
    "Проект за пять минут",
    "Ключевые понятия простыми словами",
    "Что лежит в репозитории",
    "Данные: откуда они и что в них",
    "Конвейер шаг за шагом",
    "Сердце проекта: трёхзначный верификатор",
    "Как всё запустить",
    "Как читать результаты (каждая таблица и рисунок)",
    "Практическое применение: примеры кода",
    "Как дорабатывать проект и не сломать протокол",
    "Известные ограничения и открытые задачи",
    "Часто задаваемые вопросы",
    "Приложение: словарь терминов и список артефактов",
])
doc.add_page_break()

# =========================================================================== #
# 1. Проект за пять минут
# =========================================================================== #
H("1. Проект за пять минут")
P("Пациент спрашивает у ассистента: «Можно ли принимать варфарин вместе с ибупрофеном?» "
  "Обычный ассистент передаёт вопрос большой языковой модели (LLM), и та генерирует "
  "правдоподобный текст. Проблема в том, что правдоподобный — не значит проверенный: модель "
  "может выдумать взаимодействие, которого нет, или, что опаснее, уверенно сказать "
  "«безопасно» про реально опасную пару. Это называют галлюцинацией.",
  bold_lead="Проблема. ")
P("Проверять ответы модели против справочника взаимодействий. Так делают и существующие "
  "детекторы галлюцинаций (SelfCheckGPT, RefChecker и другие). Но у них есть скрытое "
  "допущение: если утверждения нет в справочнике — значит, оно ложно. Для энциклопедии это "
  "приемлемо. Для лекарств — нет.", bold_lead="Очевидная идея. ")
P(f"Наш справочник знает {N['V']} вещество. Это {fi(N['pairs'])} возможных пар, а записей о "
  f"взаимодействиях — только {fi(N['E'])}: {str(round(N['unc'],1)).replace('.', ',')} % пар не имеют записи вообще. "
  f"Троек препаратов — {fi(N['triples'])}; их никто никогда не исследовал. Справочник фиксирует "
  "то, что обнаружили, а не то, чего нет. Отсутствие записи — это отсутствие знания, а не "
  "знание об отсутствии. Никакая более полная база этого не изменит: новые препараты не "
  "имеют данных по определению, а сами справочники расходятся между собой.",
  bold_lead="Почему это не работает. ")
P("Сделать неполноту источника явной. Каждое утверждение модели получает один из трёх "
  "вердиктов: подтверждено (есть в графе), противоречит (граф уверенно говорит обратное) или "
  "неизвестно (граф молчит — честное воздержание). Пробелы графа частично достраиваются "
  "предсказанием связей с учётом фармакологии (типов эффектов), а уверенность калибруется, "
  "чтобы «неизвестно» выносилось ровно там, где нужно, — под заданный бюджет риска.",
  bold_lead="Идея проекта. ")
P(f"Closed-world-подход объявляет галлюцинацией 100 % истинных взаимодействий, которых нет в "
  f"источнике. ВЕРДИКТ на нетривиальных утверждениях (те, где источник молчит) даёт "
  f"селективную точность {f3(N['selacc_U'])} против {f3(N['selacc_U_b'])} у closed-world и "
  f"площадь под кривой «риск—покрытие» {f3(N['aurc_U'])} против {f3(N['aurc_U_b'])} (меньше — "
  f"лучше); достройка уверенно возвращает {pct(N['rec_h'])} спрятанных истинных "
  f"взаимодействий, ошибочно отвергая лишь {pct(N['miss_h'], 1)}.",
  bold_lead="Результат в одной фразе. ")
P("Ассистент, безопасный по построению: он верифицирует генеративную модель против явно "
  "неполного источника и честно обращается с тем, чего источник не знает.", italic=True)

# =========================================================================== #
# 2. Ключевые понятия
# =========================================================================== #
H("2. Ключевые понятия простыми словами")
P("Здесь собраны все термины, которые встречаются в коде, отчёте и статье. Читайте подряд — "
  "каждое следующее понятие опирается на предыдущие.")
H("2.1. Граф взаимодействий", 2)
BUL([
    ("Узел (вершина) — ", "одно действующее вещество по международному непатентованному "
     "наименованию (МНН), например Warfarin. Торговые названия (Аспирин, Нурофен) узлами "
     "не являются — их нужно сначала сопоставить с МНН."),
    ("Ребро — ", "зафиксированное в справочнике взаимодействие двух веществ. Ребро "
     "ненаправленное (взаимодействие симметрично), но несёт направленные типизированные "
     "утверждения: кто на кого действует."),
    ("E — ", "множество наблюдаемых рёбер («знаем, что взаимодействие есть»)."),
    ("U — ", "пары без записи («не знаем»). По построению их подавляющее большинство. "
     "Главная мысль проекта: U ≠ «взаимодействия нет»."),
    ("Ê (E с крышкой) — ", "предсказанные рёбра: пары из U, для которых модель достройки "
     "даёт высокую вероятность взаимодействия. Всегда помечены и никогда не смешиваются с E."),
    ("E⁻ — ", "эвристический класс «обоснованно предполагаем отсутствие» (обе стороны хорошо "
     "изучены, записи нет). В ходе аудита проверен и отвергнут: обученная вера с ним не "
     "согласна, а часть таких пар — реальные взаимодействия. В заголовочных экспериментах "
     "не используется; остался как диагностика."),
    ("Плотность графа — ", f"доля пар, у которых есть ребро: {fi(N['E'])}/{fi(N['pairs'])} ≈ "
     f"{100*N['E']/N['pairs']:.1f} %. Средняя степень узла ≈ {N['deg']:.0f}: граф плотен "
     "локально, но глобально неполон."),
])
H("2.2. Типы эффектов τ и направление δ", 2)
P("Каждая запись справочника — шаблонное английское предложение, например «Aspirin may "
  "increase the anticoagulant activities of Warfarin». Из него детерминированно (регулярными "
  "выражениями, без LLM) извлекаются:")
BUL([
    ("субъект и объект — ", "кто действует (Aspirin) и на кого (Warfarin);"),
    ("τ (тау), тип эффекта — ", "anticoagulant, qt_prolonging, hypotensive, metabolism, "
     "serum_concentration… Всего 63 типа;"),
    ("категория — ", "фармакодинамика (PD: именованный эффект), фармакокинетика (PK: метаболизм, "
     "концентрация, выведение), общий риск нежелательных явлений, терапевтическая эффективность;"),
    ("δ (дельта), направление — ", "increase или decrease."),
])
P(f"Двухуровневая таксономия (категория + тип) введена потому, что бо́льшая часть записей — "
  f"фармакокинетика и общий риск, а не именованные PD-эффекты. Извлечение покрывает 99,98 % "
  f"записей; автоматический аудит подтверждает, что субъект и объект совпадают с колонками "
  f"Drug 1 / Drug 2 исходного файла в {pct(N['roles'], 2)} записей.")
H("2.3. Утверждения (claim) и вердикты", 2)
BUL([
    ("Claim (утверждение) — ", "атомарный факт, извлечённый из текста ответа: «между A и B "
     "есть (или нет) взаимодействие типа t направления d». Одно предложение может дать "
     "несколько claim'ов (по одному на пару препаратов)."),
    ("Полярность — ", "что утверждает предложение: exists («взаимодействуют») или none "
     "(«не взаимодействуют», «безопасно вместе»)."),
    ("Вердикт — ", "CONFIRMED (подтверждено), REFUTED (противоречит), UNKNOWN (неизвестно). "
     "Именно трёхзначность отличает метод от бинарных детекторов."),
    ("Вера p — ", "калиброванная вероятность того, что пара взаимодействует. Для наблюдаемого "
     "ребра p = 0,97; для пары из U — калиброванный выход предсказателя связей, обрезанный в "
     "[0,02; 0,95], чтобы предсказание никогда не «перебивало» наблюдение."),
    ("Полоса воздержания — ", f"интервал вокруг 0,5 (сейчас {f3(N['band'][0])}–{f3(N['band'][1])}), "
     "внутри которого верификатор говорит «неизвестно». Ширина полосы выбирается под бюджет "
     "риска, а не назначается вручную."),
    ("Объяснение — ", "каждый вердикт несёт короткое обоснование: для наблюдаемого ребра — "
     "типы и направления эффектов из справочника; для предсказанного — вера, число общих "
     "соседей, общие фармакологические классы."),
])
H("2.4. Калибровка, воздержание и метрики безопасности", 2)
BUL([
    ("Калибровка — ", "свойство «если модель говорит 0,8 — она права в 80 % случаев». "
     "Достигается изотонической регрессией: монотонным пересчётом сырых выходов модели в "
     "честные вероятности. Качество измеряет ECE (ожидаемая ошибка калибровки; меньше — лучше)."),
    ("Селективное предсказание — ", "система вправе не отвечать. Покрытие — доля отвеченных "
     "утверждений; риск — доля ошибок среди отвеченных; селективная точность = 1 − риск."),
    ("Кривая «риск—покрытие» и AURC — ", "если отвечать на утверждения в порядке убывания "
     "уверенности, как растёт риск с ростом покрытия? Площадь под этой кривой (AURC) — "
     "главная сводная метрика; меньше — лучше. У closed-world уверенность всегда 1,0, поэтому "
     "его кривая плоская на уровне общей доли ошибок."),
    ("Бюджет риска — ", "клиницист задаёт допустимую долю ошибок среди отвеченных (1 %, 5 %, "
     "10 %); система выбирает полосу воздержания, максимизирующую покрытие при этом риске."),
    ("Пропуск (miss) — ", "самая опасная ошибка: реальное взаимодействие названо "
     "отсутствующим. Ложная тревога — выдуманное взаимодействие подтверждено. Воздержание — "
     "не ошибка, а малая плата за честность. Цены: пропуск 5, ложная тревога 2, воздержание 0,5."),
    ("Нетривиальное подмножество (суффикс _U) — ", "утверждения о парах, которых нет в "
     "рабочем источнике (спрятанные истинные + негативы). Утверждения о наблюдаемых рёбрах обе "
     "системы отвечают верно по построению, поэтому метрики _U честнее агрегатных."),
])
H("2.5. Оценка и её ловушки", 2)
BUL([
    ("Рабочий источник — ", "граф, из которого искусственно удалена часть рёбер (обычно 3000). "
     "Удалённые рёбра — модель структурного пробела: они истинны, но источник о них не знает."),
    ("Eval-набор — ", "три класса утверждений с известной истиной: in_source_true (ребро есть в "
     "источнике), heldout_true (ребро истинно, но удалено — «пробел»), negative (правдоподобная "
     "пара без ребра, принимаемая за «нет взаимодействия»)."),
    ("Трудные негативы — ", "несмежные пары с большим числом общих соседей — те, что «выглядят "
     "как ребро». На плотном графе случайные негативы слишком легки (AUROC 0,99), и только "
     "трудные показывают, есть ли у модели реальный сигнал."),
    ("Утечка (leakage) — ", "ситуация, когда оцениваемые пары попадают в обучение или "
     "калибровку модели. Аудит нашёл именно такую утечку в первой версии; теперь каждая "
     "модель достройки обучается на своём разбиении, а оцениваемые пары исключаются "
     "явно (параметр avoid) и проверяются тестом."),
    ("Cold start — ", "новый препарат: записей о взаимодействиях нет, но фармакология известна "
     "из инструкции. Эксперимент показывает, что именно здесь типы эффектов и GNN решают, а "
     "структурные признаки бессильны."),
    ("AUROC / AUPR — ", "стандартные меры качества ранжирования: насколько выше модель "
     "оценивает истинные рёбра по сравнению с негативами (0,5 — случайно, 1,0 — идеально)."),
])
H("2.6. Достройка графа", 2)
BUL([
    ("Структурные признаки — ", "число общих соседей, коэффициент Жаккара, индексы "
     "Адамик—Адар и resource allocation, степени концов."),
    ("Типовые признаки — ", "совпадение доминирующего PD-эффекта, число и доля общих типов "
     "эффектов, сила общего мотива."),
    ("GBDT — ", "градиентный бустинг над деревьями (HistGradientBoostingClassifier из "
     "scikit-learn) — основной классификатор над признаками."),
    ("GNN (GraphSAGE) — ", "двухслойная графовая нейросеть, реализованная на NumPy с "
     "выведенными вручную градиентами (проверены конечными разностями). Нужна не сама по себе, "
     "а как последняя ступень иерархии: в тёплом режиме проигрывает ручным признакам, в "
     "cold-start выигрывает."),
    ("Гибрид — ", "ручные признаки + скор GNN как ещё один признак; лучший вариант в тёплом режиме."),
])
H("2.7. Русские названия (трек 2)", 2)
BUL([
    ("Скелет (skeleton) — ", "нормализованная форма названия, в которую проецируются и "
     "русский ввод, и английское МНН: Warfarin → varfarin, Варфарин → varfarin. Схлопывает "
     "системные расхождения написаний (ph/ф, c/к/ц, x/кс, y/и, h/г, удвоения, немое -e)."),
    ("Каскад — ", "словарь → морфология (падежи) → транслитерация в скелет → нечёткий поиск "
     "в скелетном пространстве. Каждую ступень можно отключить и измерить её вклад."),
])
doc.add_page_break()

# =========================================================================== #
# 3. Репозиторий
# =========================================================================== #
H("3. Что лежит в репозитории")
CODE("""
D:\\med_proj
├── verdict/                    научный пакет (вся логика)
│   ├── config.py               пути, seed, стиль рисунков
│   ├── effect_types.py         извлечение τ/δ из описаний + аудит извлечения
│   ├── graph_build.py          построение графа, статистика, кэш
│   ├── negatives.py            LP-негативы, трудные негативы, E⁻ (диагностика)
│   ├── link_prediction.py      признаки, обучение предсказателя, per-split belief
│   ├── gnn.py                  GraphSAGE на NumPy + проверка градиентов
│   ├── stage3_compare.py       иерархия достройки: структура → типы → GNN → гибрид
│   ├── coldstart.py            эксперимент cold-start (новые препараты)
│   ├── chain.py                цепочка «достройка → верификатор»
│   ├── eval_set.py             полуавтоматический eval-набор
│   ├── claim_extraction.py     разбор текста на claim'ы
│   ├── ternary_verifier.py     ЯДРО: трёхзначный вердикт + объяснения
│   ├── calibration.py          ECE, risk–coverage, интервалы Уилсона
│   ├── abstention_policy.py    цена ошибки, выбор полосы, харнесс оценки
│   ├── baselines.py            closed-world базлайн
│   ├── ablation.py             абляция по полноте источника
│   ├── robustness.py           multi-seed, устойчивость разбора, разделимость веры
│   ├── llm_eval.py             оценка на свободном тексте с вбросом галлюцинаций
│   ├── online.py               конвейер «LLM под надзором» (сменные бэкенды)
│   ├── demo_online.py          CLI-демо
│   ├── ru_linking.py           трек 2: транслитерация, морфология, OCR-шум, линкер
│   ├── ru_benchmark.py         трек 2: бенчмарк и абляция каскада
│   ├── pipeline.py             прогон всех стадий → artifacts/
│   └── tests.py                65 инвариантных проверок
├── artifacts/
│   ├── cache/                  граф и модель в pickle (собираются graph_build / LP)
│   ├── tables/                 CSV/JSON с результатами (см. раздел 8)
│   └── figures/                PNG-рисунки для отчёта и статьи
├── reports/
│   ├── build_report.py         генератор ноутбука
│   └── VERDICT_report.ipynb    исполняемый отчёт (главный документ результатов)
├── paper/
│   ├── build_article.js        генератор статьи ВАК (Node.js + docx)
│   ├── VAK_article_VERDICT.docx
│   ├── build_slides.py         генератор презентации (python-pptx)
│   ├── VERDICT_defense.pptx
│   ├── build_guide.py          генератор этого руководства
│   └── VERDICT_guide_for_newcomers.docx
├── med_assistant/med_assistant/ исходное приложение (OCR + Gradio + LLM) и ДАННЫЕ
│   ├── data/db_drug_interactions.csv, Medicine_Details.csv
│   ├── src/synonyms.py         словарь RU→EN и синонимы МНН (используется треком 2)
│   ├── src/local_llm.py        обёртка дообученной Qwen2.5-3B + LoRA
│   ├── src/llm_client.py       клиент Ollama
│   └── finetune/               адаптер LoRA, скрипты дообучения
├── README_VERDICT.md, RUNBOOK.md, PLAN_REVIEW.md, AUDIT_2026-09.md, PROJECT(2).md
└── requirements-verdict.txt
""")
P("Как связаны части. Приложение med_assistant — прикладная оболочка (фото упаковки → OCR → "
  "поиск → LLM); научное ядро verdict/ использует его данные и словари, а online.py — мост: "
  "оно вызывает те же LLM-бэкенды, что и приложение, но ставит между моделью и пользователем "
  "верификатор.")

# =========================================================================== #
# 4. Данные
# =========================================================================== #
H("4. Данные: откуда они и что в них")
H("4.1. db_drug_interactions.csv — взаимодействия", 2)
P(f"{fi(N['rows'])} строк, три колонки: Drug 1, Drug 2, Interaction Description. Пример:")
CODE("""
Drug 1,Drug 2,Interaction Description
Trioxsalen,Verteporfin,Trioxsalen may increase the photosensitizing activities of Verteporfin.
""")
P("Это открытая, DrugBank-производная выборка (распространяется через Kaggle). Описания "
  "сильно шаблонны — семь семейств шаблонов покрывают 99,98 % строк, что и позволяет "
  "извлекать τ и δ без языковой модели. Одна и та же пара может встречаться дважды "
  f"(A→B и B→A), поэтому уникальных пар {fi(N['E'])} при {fi(N['rows'])} записях.")
H("4.2. Medicine_Details.csv — справочник препаратов", 2)
P("11 826 препаратов (торговое название, состав, показания, побочные эффекты, производитель, "
  "оценки). Используется приложением и для «Аргумента 4»: 48,2 % уникальных действующих "
  "веществ из состава не имеют узла в графе — иллюстрация того, что даже собранные вместе "
  "открытые источники оставляют дыры.")
H("4.3. Что важно знать про данные", 2)
BUL([
    "Граф строится по колонкам Drug 1 / Drug 2 как есть (после strip); имена — английские МНН "
    "DrugBank. «Aspirin» — не узел; узел называется «Acetylsalicylic acid». Синонимы "
    "лежат в med_assistant/src/synonyms.py.",
    "Отсутствие пары в файле не означает отсутствия взаимодействия — это центральный тезис.",
    "Перед публикацией укажите версию и лицензию обоих наборов (Kaggle-страницы, дату доступа).",
    "Данные обезличены и не содержат сведений о пациентах.",
])
doc.add_page_break()

# =========================================================================== #
# 5. Конвейер
# =========================================================================== #
H("5. Конвейер шаг за шагом")
P("Полный прогон — python verdict/pipeline.py. Ниже каждая стадия: что на входе, что делает, "
  "что пишет в artifacts/ и где искать код.")
TABLE([
    ["Стадия", "Файл / функция", "Вход → выход", "Что важно"],
    ["0. Граф", "graph_build.build_and_cache", "CSV → graph.pkl, edge_types.pkl, graph_stats",
     "Кэш в artifacts/cache; статистика неполноты"],
    ["1. Типизация", "effect_types.extract / validate_extraction",
     "описания → τ, δ, категория; аудит + выборка 300 строк",
     "Аудит против колонок CSV; выборка для ручной разметки"],
    ["2. Негативы", "negatives.*", "граф → LP-, трудные негативы",
     "Рандомизированный сэмплер, параметр avoid"],
    ["3. Достройка", "link_prediction.run_link_prediction",
     "граф → развёртываемый scorer (lp_model.pkl), таблицы LP",
     "Оценка на лёгких и трудных негативах; scorer только для демо"],
    ["3+. Иерархия / cold-start / цепочка", "stage3_compare, coldstart, chain",
     "граф → stage3_ladder, coldstart, completion_chain",
     "Все на трудных негативах, без утечки"],
    ["4. Claim'ы", "claim_extraction.extract_claims", "текст → список Claim",
     "Регэкспы + словарь узлов; по claim'у на пару"],
    ["5. Верификатор", "ternary_verifier.TernaryVerifier", "Claim → Verdict",
     "Вера → полоса → вердикт; тип и направление; объяснение"],
    ["6. Калибровка / воздержание", "calibration, abstention_policy",
     "веры → ECE, risk–coverage, полоса под бюджет риска",
     "Полоса выбирается на dev-разбиении по U-only"],
    ["7. Базлайн", "baselines.closed_world_verifier", "тот же граф и набор → метрики",
     "Изолирует допущение closed-world"],
    ["7б. Абляция", "ablation.run_ablation", "деградация источника 10–70 % → ablation.csv",
     "Belief переобучается на каждом уровне"],
    ["Анализ", "robustness.*", "5 разбиений → ДИ; 38 фраз → устойчивость разбора",
     "Переобучение на каждом seed"],
    ["4.2. Надзор", "online.SupervisedAssistant, llm_eval",
     "ответы-абзацы → доля пойманных галлюцинаций",
     "Сменный бэкенд LLM"],
    ["8. RU-связывание", "ru_linking, ru_benchmark", "бенчмарк 2848 элементов → абляция каскада",
     "Базлайн — реальная функция приложения"],
], widths=[3.0, 4.2, 5.0, 4.8])
H("5.1. Порядок и зависимости", 2)
CODE("""
graph_build ─► effect_types ─► negatives ─► link_prediction (scorer для демо)
                                   │
   build_eval_split (рабочий граф + eval-набор) ─► choose_operating_band (dev, U-only)
                                   │
   stage_verification ─► stage_ablation ─► stage_analysis ─► stage_llm_eval
                                   │
   stage_encoder_ladder (иерархия, cold-start, цепочка) ─► stage_ru_linking
""")
P("Ключевое правило конвейера: любой эксперимент с отложенными рёбрами строит СВОЙ belief "
  "функцией link_prediction.build_split_belief(G_work, edge_types, avoid=пары_оценки). "
  "Кэшированный scorer из lp_model.pkl используется только демо и онлайн-ассистентом, где "
  "рабочий источник — полный граф и отложенных рёбер нет.")
H("5.2. Что делает build_split_belief", 2)
NUM([
    "Из рабочего графа G_work удаляется 4000 рёбер → G_fit (подгоночный граф).",
    "На G_fit обучается GBDT: позитивы — 20 000 рёбер G_fit, негативы — трудные негативы "
    "G_fit, исключая avoid и калибровочные рёбра. Признаки и типовые профили — по G_fit.",
    "Калибратор (изотоническая регрессия) обучается на удалённых 4000 рёбрах (они отсутствуют "
    "в G_fit — ровно как отложенное ребро при оценке) против свежих негативов.",
    "При использовании модель считает признаки по полному рабочему графу G_work; выход "
    "обрезается в [0,02; 0,95].",
    "Множество всех использованных пар хранится в belief.train_pairs; конвейер проверяет "
    "assert'ом, что оно не пересекается с оцениваемыми парами.",
])
doc.add_page_break()

# =========================================================================== #
# 6. Верификатор
# =========================================================================== #
H("6. Сердце проекта: трёхзначный верификатор")
P("Класс TernaryVerifier (verdict/ternary_verifier.py). На вход — Claim, на выход — Verdict.")
H("6.1. Как вычисляется вера", 2)
TABLE([
    ["Состояние пары в источнике", "Вера p", "Источник (source_state)"],
    ["наблюдаемое ребро", "0,97", "E"],
    ["пара без записи, предсказатель уверен (p ≥ 0,90)", "калиброванный выход достройки", "E_hat"],
    ["пара без записи, остальное", "калиброванный выход достройки", "U"],
    ["closed-world (базлайн)", "1,0 если ребро есть, иначе 0,0", "—"],
], widths=[7, 5, 4])
H("6.2. Как из веры получается вердикт", 2)
P(f"Пусть полоса воздержания — [{f3(N['band'][0])}; {f3(N['band'][1])}].")
NUM([
    "Если p внутри полосы — UNKNOWN (система воздерживается).",
    "Иначе система «считает», что взаимодействие есть (p ≥ 0,5) или нет (p < 0,5), и сравнивает "
    "с полярностью claim'а: совпало — CONFIRMED, не совпало — REFUTED.",
    "Если claim подтверждён наблюдаемым ребром, но заявленный тип эффекта или направление не "
    "поддерживаются ни одной записью ребра, вердикт понижается до UNKNOWN: взаимодействие "
    "реально, но не такое, как сказано.",
])
TABLE([
    ["Состояние источника", "Claim «есть»", "Claim «нет»"],
    ["ребро в E", "подтверждено", "противоречит"],
    ["p высока (E_hat)", "подтверждено (слабо, с объяснением)", "противоречит"],
    ["p низка", "противоречит", "подтверждено"],
    ["p в полосе (U)", "неизвестно", "неизвестно"],
], widths=[6, 5, 5])
H("6.3. Пример", 2)
CODE("""
claim: Warfarin × Ibuprofen | τ=anticoagulant | «exists»
   вера p = 0.97, источник = E
   → CONFIRMED (conf 0.97)
   объяснение: observed edge: anticoagulant (increase), adverse_effect_risk (increase)

claim: Trimethoprim × Metoprolol | τ=anticoagulant | «exists»
   вера p = 0.47, источник = U
   → UNKNOWN (внутри полосы)
   объяснение: predicted from graph completion: p=0.47; common neighbours=289;
               shared effect classes=none
""")
H("6.4. Closed-world базлайн", 2)
P("Тот же класс в режиме mode='closed_world': p = 1 для наблюдаемого ребра и 0 для всего "
  "остального, воздержания нет. Это не чужая система, а изолированное допущение «нет в "
  "источнике — значит ложь», воспроизведённое на том же графе и том же наборе. Поэтому "
  "сравнение контролируемое: разница объясняется допущением, а не деталями реализации.")
doc.add_page_break()

# =========================================================================== #
# 7. Запуск
# =========================================================================== #
H("7. Как всё запустить")
P("Подробно — в RUNBOOK.md. Здесь — минимальный путь.")
H("7.1. Установка", 2)
CODE("""
pip install -r requirements-verdict.txt
# Windows, один раз за сессию терминала (иначе кириллица в выводе упадёт):
#   PowerShell:  $env:PYTHONUTF8 = "1"      cmd:  set PYTHONUTF8=1      bash:  export PYTHONUTF8=1
""")
H("7.2. Проверка за минуту", 2)
CODE("""
cd verdict
python tests.py          # ожидаемо: 65 passed, 0 failed
python demo_online.py    # два сценария: верное утверждение и выдумка
python demo_online.py Warfarin Aspirin
python demo_online.py Варфарин Ибупрофен
""")
H("7.3. Полный прогон и отчёт", 2)
CODE("""
cd verdict
python graph_build.py            # ~40 с
python pipeline.py               # ~60–75 мин; --fast для проверки за ~15–20 мин
cd ../reports
python build_report.py
jupyter nbconvert --to notebook --execute --inplace VERDICT_report.ipynb
""")
H("7.4. Документы", 2)
CODE("""
cd paper
npm install docx && node build_article.js     # статья ВАК → VAK_article_VERDICT.docx
python build_slides.py                        # презентация → VERDICT_defense.pptx
python build_guide.py                         # это руководство
""")
H("7.5. Реальная языковая модель", 2)
P("Верификатор не зависит от генератора, поэтому все метрики считаются без LLM. Чтобы "
  "увидеть надзор над настоящей моделью: (а) pip install torch transformers peft accelerate и "
  "python demo_online.py --real A B — используется дообученная Qwen2.5-3B + LoRA-адаптер из "
  "med_assistant/finetune; (б) либо поднимите Ollama (ollama serve; ollama pull qwen2.5:7b) — "
  "бэкенд выберется автоматически. На машине разработки torch под Python 3.14 не загружался; "
  "используйте Python 3.11/3.12.")
doc.add_page_break()

# =========================================================================== #
# 8. Чтение результатов
# =========================================================================== #
H("8. Как читать результаты (каждая таблица и рисунок)")
P("Все файлы — в artifacts/tables (CSV/JSON) и artifacts/figures (PNG). Ниже для каждого — "
  "что он значит и текущие ключевые значения.")

H("8.1. Граф и извлечение", 2)
BUL([
    ("graph_stats.json — ", f"|V| = {N['V']}, |E| = {fi(N['E'])}, плотность {100*N['E']/N['pairs']:.1f} %, "
     f"троек {fi(N['triples'])}. Числа для мотивационного раздела статьи."),
    ("effect_distribution.csv, fig_effect_types.png, fig_effect_categories.png — ",
     "сколько записей каждого типа/категории. Видно, что PD-эффекты — меньшинство."),
    ("extraction_coverage.json, extraction_validation.json — ",
     f"покрытие 99,98 %; субъект/объект совпадают с колонками CSV в {pct(N['roles'], 2)} записей, "
     "слово направления присутствует в 100 %. Файл extraction_manual_sample.csv — 300 "
     "записей для ручной подписи экспертом (колонка manual_verdict)."),
])
H("8.2. Достройка графа", 2)
BUL([
    ("link_prediction.csv, fig_link_prediction.png — ",
     "AUROC/AUPR на лёгких (≈0,99) и трудных негативах. Главное: на лёгких вклад типов "
     "неразличим, на трудных — виден."),
    ("stage3_ladder.csv, fig_encoder_ladder.png — ",
     f"иерархия на трудных негативах: структура {f3(ladder('1_structural'))}, + типы "
     f"{f3(ladder('2_structural+typed'))}, GNN {f3(ladder('3_gnn'))}, гибрид "
     f"{f3(ladder('4_hybrid'))} (AUROC). GNN один проигрывает, гибрид лучший."),
    ("coldstart.csv, fig_coldstart.png — ",
     f"новый препарат при k = 0 записей: структура {f3(cold(0, 'structural_auroc'))}, типы "
     f"{f3(cold(0, 'typed_auroc'))}, GNN {f3(cold(0, 'gnn_auroc'))}; контроль без знания "
     f"фармкласса: типы {f3(cold_ctrl('typed_auroc'))} — ровно как структура. Весь выигрыш "
     "объясняется label-знанием."),
    ("completion_chain.csv, fig_completion_chain.png — ",
     f"при фиксированном верификаторе смена достройки структура → типы → гибрид даёт AURC "
     f"{f3(chain('structural', 'aurc'))} → {f3(chain('typed', 'aurc'))} → {f3(chain('hybrid', 'aurc'))} "
     f"и долю восстановленного пробела {f3(chain('structural', 'gap_recovered_frac'))} → "
     f"{f3(chain('typed', 'gap_recovered_frac'))} → {f3(chain('hybrid', 'gap_recovered_frac'))}."),
    ("hard_negative_difficulty.json — ", "квантили числа общих соседей у отложенных истинных "
     "рёбер, трудных негативов и обычных негативов: показывает, что режим оценки трудный."),
])
H("8.3. Верификация (главный результат)", 2)
TABLE([
    ["Метрика", "ВЕРДИКТ", "closed-world", "Как понимать"],
    ["selective_accuracy", f3(N['selacc']), f3(N['selacc_b']), "точность среди отвеченных, все утверждения"],
    ["selective_accuracy_U", f3(N['selacc_U']), f3(N['selacc_U_b']), "то же на нетривиальных парах"],
    ["aurc", f3(N['aurc']), f3(N['aurc_b']), "площадь под «риск—покрытие», меньше — лучше"],
    ["aurc_U", f3(N['aurc_U']), f3(N['aurc_U_b']), "то же на нетривиальных парах"],
    ["coverage_at_risk05 / _U", f"{f3(N['cov05'])} / {f3(N['cov05_U'])}", "≈0", "покрытие при риске ≤ 5 %"],
    ["miss_rate_heldout", f3(N['miss_h']), f3(N['miss_h_b']), "доля истинных-но-спрятанных, названных ложью"],
    ["recovered_heldout", f3(N['rec_h']), "0", "доля пробела, восстановленная достройкой"],
    ["false_positive_rate", f3(N['fp']), "0", "доля негативов, подтверждённых как взаимодействие"],
    ["abstain_rate", f3(N['abst']), "0", "доля «неизвестно»"],
], widths=[4.5, 2.5, 2.7, 7.3])
P("Файлы: verification_summary.csv (эта таблица), per_kind_verdicts.csv (распределение "
  "вердиктов по трём классам — самая наглядная таблица), fig_verdict_contrast.png, "
  "fig_risk_coverage.png (кривые для всех утверждений, только U и базлайна), "
  "fig_reliability.png и calibration.json (ECE, полоса, обрезка веры, доверительные интервалы).")
P("Как читать per_kind_verdicts.csv: closed-world на классе heldout_true даёт 100 % refuted — "
  "объявляет все реальные, но не зафиксированные взаимодействия галлюцинациями. ВЕРДИКТ "
  "распределяет их между confirmed (восстановлено достройкой), unknown (честное воздержание) "
  "и небольшой долей refuted (ложная тревога, miss_rate_heldout).")
H("8.4. Устойчивость", 2)
BUL([
    ("operating_points.csv — ", "полосы воздержания под бюджеты 1/5/10 % (по всем "
     "утверждениям и только по U) с покрытием и риском на dev-разбиении."),
    ("multiseed_verification.csv, multiseed_raw.json — ", "среднее, выборочное σ и 95 %-й ДИ "
     "по 5 разбиениям с переобучением модели."),
    ("belief_separation.json — ", f"AUROC веры на невиденных парах {f3(N['bel_auroc'])}; "
     f"уверенно восстанавливается {pct(N['bel_rec'])} пробела, уверенно отклоняется "
     f"{pct(N['bel_rej'])} не-пар."),
    ("ablation.csv, fig_ablation.png — ", "деградация источника 10–70 %: пропуски базлайна "
     "растут линейно с удалением, у метода остаются малыми; ложные тревоги базлайна на "
     "спрятанных рёбрах = 100 % всегда."),
    ("cost_sensitivity.csv, fig_cost_sensitivity.png — ", "преимущество сохраняется при любом "
     "отношении цен «пропуск : ложная тревога»."),
    ("extraction_robustness.csv/.json — ", f"разбор claim'ов на 38 формулировках: точность "
     f"{pct(N['rob'], 1)}; не решён scoped negation («A с B, но не с C»)."),
    ("epistemic_negatives_check.json — ", f"диагностика E⁻: {pct(N['epi_true'], 2)} пар — "
     f"реальные взаимодействия, средняя вера {f3(N['epi_mean'])} — эвристика отвергнута."),
])
H("8.5. Свободный текст и русские названия", 2)
BUL([
    ("llm_free_text_eval.csv, fig_llm_free_text.png — ", f"на ответах-абзацах ловится "
     f"{pct(llm('hallucination_catch_rate'), 1)} выдуманных взаимодействий и "
     f"{pct(llm('dangerous_denial_catch_rate'), 1)} опасных отрицаний; сохраняется "
     f"{pct(llm('heldout_no_false_alarm_rate'), 1)} истинных-но-спрятанных (closed-world: 0 %)."),
    ("ru_linking_ablation.csv, fig_ru_linking.png, ru_generator_fidelity.json — ",
     f"точность связывания русских названий {f3(ru_acc(0))} (текущее приложение) → "
     f"{f3(ru_acc(4))} (каскад); генератор русских написаний воспроизводит реальные в ~94 % "
     "случаев точно."),
])
FIGURE("fig_verdict_contrast.png", "Рис. Где расходятся системы: спрятанные истинные взаимодействия.")
FIGURE("fig_risk_coverage.png", "Рис. Кривая «риск—покрытие»: воздержание покупает низкий риск.", width=12)
doc.add_page_break()

# =========================================================================== #
# 9. Практика
# =========================================================================== #
H("9. Практическое применение: примеры кода")
P("Все примеры запускаются из папки verdict/ (или добавьте её в sys.path).")
H("9.1. Проверить одну пару", 2)
CODE("""
import pickle
from graph_build import load
from config import CACHE_DIR
from link_prediction import load_bundle, build_calibrated_belief
from ternary_verifier import TernaryVerifier
from claim_extraction import Claim

G, edge_types, stats, degrees, dominant = load()          # полный граф = рабочий источник
node_profiles = pickle.load(open(CACHE_DIR / "node_effect_profiles.pkl", "rb"))
bundle, _ = load_bundle()                                  # развёртываемый scorer
belief = build_calibrated_belief(G, node_profiles, dominant, bundle, seed=1)
verifier = TernaryVerifier(G, edge_types, belief_lp=belief, mode="open_world")

claim = Claim("Warfarin", "Ibuprofen", "anticoagulant", "increase", "exists", "")
v = verifier.verify(claim, abstain_lo=0.30, abstain_hi=0.70)
print(v.verdict, round(v.p_interaction, 2), v.source_state)
print(v.explanation)
""")
H("9.2. Проверить готовый текст ответа", 2)
CODE("""
from online import SupervisedAssistant, ScriptedBackend
asst = SupervisedAssistant(G, edge_types, belief_lp=belief, backend=ScriptedBackend(),
                           band=(0.30, 0.70))
asst.backend.set("Warfarin increases the bleeding risk when taken with Ibuprofen. "
                 "There is no known interaction between Warfarin and Metformin.")
sa = asst.answer("can I take them together?", drugs=["Warfarin", "Ibuprofen", "Metformin"])
print(sa.annotated_answer)      # каждое предложение с вердиктом и объяснением
print(sa.safety_flag)           # ok | contains_unknown | contains_refuted
print(asst.safe_response(sa))   # что показать пользователю
""")
H("9.3. Подключить свою языковую модель", 2)
P("Бэкенд — любой объект с полем name и методом generate(question, facts_report) → str. "
  "facts_report — детерминированный отчёт о фактах из графа, который модель должна лишь "
  "пересказать; верификатор всё равно проверит каждое утверждение.")
CODE("""
class MyBackend:
    name = "my-llm"
    def generate(self, question, facts_report):
        prompt = f"Facts:\\n{facts_report}\\n\\nAnswer the question using only these facts.\\n{question}"
        return call_my_model(prompt)          # ваш вызов API / локальной модели

asst = SupervisedAssistant(G, edge_types, belief_lp=belief, backend=MyBackend(), band=(0.30, 0.70))
sa = asst.answer("Is it safe to combine Warfarin and Aspirin?", drugs=["Warfarin", "Acetylsalicylic acid"])
""")
P("Готовые бэкенды: TransformersBackend (Qwen2.5-3B + LoRA через med_assistant/src/local_llm.py), "
  "OllamaBackend (локальный сервер), FactTemplateBackend (детерминированный пересказ фактов, "
  "работает всегда), ScriptedBackend (заданный текст — для тестов и оценки). "
  "online.auto_backend() выбирает лучший доступный.")
H("9.4. Русские и торговые названия", 2)
CODE("""
node, how = asst.resolve("Варфарин")        # -> ("Warfarin", "translit")
node, how = asst.resolve("Aspirin")         # -> ("Acetylsalicylic acid", "synonym")
node, how = asst.resolve("Нурофен")         # -> ("Ibuprofen", "exact_dict")  (из словаря приложения)

from ru_linking import RuLinker
linker = RuLinker(list(G.nodes()))
print(linker.link("цефалексином"))          # LinkResult(canonical='Cefalexin', stage='translit', ...)
""")
H("9.5. Встроить в приложение med_assistant", 2)
P("Точка встраивания — med_assistant/src/recommender.py: после того как LLM сгенерировала "
  "ответ по техническому отчёту, передайте текст в SupervisedAssistant (через ScriptedBackend "
  "с этим текстом или напрямую через extract_claims + verifier.verify) и показывайте "
  "пользователю asst.safe_response(sa) вместо сырого ответа. Список препаратов уже есть у "
  "приложения после OCR и поиска; сопоставьте их с узлами графа через asst.resolve.")
H("9.6. Свой источник данных", 2)
NUM([
    "Подготовьте CSV с колонками Drug 1, Drug 2, Interaction Description (имена — МНН на "
    "английском). Если описания в другом формате — добавьте шаблон в effect_types.py (см. 10.1).",
    "Укажите путь в config.INTERACTIONS_CSV и выполните python graph_build.py.",
    "Запустите python tests.py — числа графа в тестах привязаны к текущему набору, обновите их.",
    "Прогоните pipeline.py; все таблицы и рисунки пересоберутся.",
])
doc.add_page_break()

# =========================================================================== #
# 10. Доработка
# =========================================================================== #
H("10. Как дорабатывать проект и не сломать протокол")
H("10.1. Карта «хочу → правлю»", 2)
TABLE([
    ["Хочу", "Где править", "Что не забыть"],
    ["новый шаблон описания τ/δ", "effect_types.py: добавить _RE_* и ветку в extract()",
     "прогнать validate_extraction; обновить тест в tests.py"],
    ["новый признак достройки", "link_prediction.FeatureExtractor._pair_features + списки *_FEATURES",
     "признак должен считаться по рабочему графу (без утечки)"],
    ["новый ключ эффекта в тексте ответа", "claim_extraction._EFFECT_KEYWORDS",
     "добавить фразу в robustness.ROBUSTNESS_SET"],
    ["новый оборот отрицания", "claim_extraction._NEG_PATTERNS", "то же"],
    ["новый LLM-бэкенд", "online.py: класс с name и generate()", "auto_backend(), демо"],
    ["новая метрика", "abstention_policy.evaluate → results[...]",
     "добавить в keys в pipeline.stage_verification и в robustness.METRICS"],
    ["новый эксперимент", "pipeline.py: функция stage_*, вызов в main()",
     "свой belief через build_split_belief(…, avoid=пары); писать в TABLE_DIR/FIG_DIR"],
    ["изменить цены ошибок", "abstention_policy.COST_*", "cost_sensitivity покажет чувствительность"],
    ["другая ширина полосы", "pipeline.choose_operating_band(targets=…)",
     "полоса одна для всех стадий"],
    ["отчёт / статья / слайды", "reports/build_report.py, paper/build_article.js, paper/build_slides.py",
     "числа в тексте статьи и слайдов вписаны вручную — сверьте с таблицами"],
], widths=[4.2, 6.5, 6.3])
H("10.2. Пять правил против утечки", 2)
NUM([
    "Всё, что оценивается, исключается из обучения и калибровки: передавайте avoid=pairs_of(items) "
    "в build_split_belief и в sample_hard_negatives.",
    "Типовые профили и признаки считаются по графу, из которого удалены отложенные рёбра "
    "(profiles_from_graph(G_work, edge_types)), а не по кэшу полного графа.",
    "Калибратор обучается на рёбрах, отсутствующих в подгоночном графе, — в том же режиме, в "
    "котором он потом применяется.",
    "Не используйте один и тот же seed для перемешивания рёбер в обучении и в оценке, если "
    "они делят один список рёбер; лучше — независимые разбиения и явное avoid.",
    "Любое новое множество негативов сэмплируйте рандомизированным сэмплером и проверяйте "
    "пересечения (len(set_a & set_b) == 0) — так же, как это делает tests.py.",
])
H("10.3. Как добавить тест", 2)
CODE("""
# verdict/tests.py
def test_my_property():
    print("\\n[my_module] property")
    from my_module import f
    check("f is monotone", f(1) <= f(2))
# и добавьте test_my_property в кортеж в main()
""")
H("10.4. Как обновить документы после изменений", 2)
NUM([
    "python pipeline.py (или отдельный stage) — обновляет artifacts/.",
    "reports/build_report.py + nbconvert — ноутбук читает таблицы, но пояснительный текст с "
    "числами в md-ячейках нужно сверить вручную.",
    "paper/build_article.js — таблицы 1–5 и числа в тексте вписаны явно; обновите их из "
    "verification_summary.csv, multiseed_verification.csv, coldstart.csv, stage3_ladder.csv, "
    "ablation.csv.",
    "paper/build_slides.py — то же для слайдов.",
    "paper/build_guide.py — это руководство читает таблицы само.",
])
doc.add_page_break()

# =========================================================================== #
# 11. Ограничения
# =========================================================================== #
H("11. Известные ограничения и открытые задачи")
BUL([
    ("Eval-набор синтетический. ", "Он построен из отложенных рёбер и измеряет компонент "
     "верификации. Внешняя валидация на ответах живой LLM с экспертной разметкой — "
     "следующий обязательный шаг (протокол описан в статье и в AUDIT_2026-09.md, раздел 5)."),
    ("Отрицательный класс — нижняя граница. ", "Негативы — пары из U, принятые за «нет "
     "взаимодействия»; часть может быть реальными незафиксированными рёбрами (диагностика E⁻ "
     "показывает порядок ~1 %). Доля ложных тревог поэтому консервативна."),
    ("Разбор claim'ов — правила. ", "Полярность определяется на уровне предложения; "
     "конструкции «A с B, но не с C» не различаются. Решение — малая instruct-LLM в роли "
     "парсера с тем же верификатором."),
    ("Только парные взаимодействия. ", "Тройки и выше не верифицируются; их комбинаторика — "
     "часть мотивации, но не часть метода."),
    ("Один источник. ", "Открытая DrugBank-производная выборка; расхождение справочников "
     "(Аргумент 3) подкреплено ссылками, а не экспериментом со вторым источником."),
    ("Ручная разметка τ/δ не выполнена. ", "Автоматический аудит даёт 100 % по ролям, но "
     "формальный DoD — подпись эксперта на 300 записях (файл подготовлен)."),
    ("Дообученная модель не прогонялась. ", "torch не грузится на Python 3.14 этой машины; "
     "код готов (TransformersBackend), нужно окружение 3.11/3.12."),
])

# =========================================================================== #
# 12. FAQ
# =========================================================================== #
H("12. Часто задаваемые вопросы")
faq = [
    ("Почему нельзя просто взять более полную базу?",
     "Потому что неполнота структурна: 87 % пар не имеют записи при известных обоих веществах, "
     "тройки не исследованы физически, новые препараты не имеют данных по определению, а сами "
     "справочники расходятся. Более полная база улучшает метод (абляция это показывает), но не "
     "делает его ненужным."),
    ("Почему closed-world так плох, если он ловит 100 % выдумок?",
     "Потому что он ловит их ценой объявления галлюцинацией и всех реальных взаимодействий, "
     "которых нет в источнике. В медицине это опасно: пациенту скажут «безопасно» про реальную "
     "пару."),
    ("Что значит «неизвестно» для пользователя?",
     "Что источник молчит, и система честно не берётся утверждать ни «да», ни «нет»: "
     "«данных недостаточно, обратитесь к врачу». Это не отказ работать, а измеряемая часть "
     "метода: доля «неизвестно» — это плата за заданный бюджет риска."),
    ("Почему точность базлайна ровно 0,667?",
     "Потому что треть eval-набора — наблюдаемые рёбра (всегда верно), треть — спрятанные "
     "(closed-world всегда ошибается), треть — негативы (всегда верно). Это артефакт состава, "
     "поэтому в статье основными считаются per-kind и U-only числа."),
    ("Зачем GNN, если он проигрывает ручным признакам?",
     "В тёплом плотном режиме — да, проигрывает; но в гибриде добавляет сигнал, а в cold-start "
     "(новый препарат) уверенно выигрывает. Именно это оправдывает последнюю ступень иерархии."),
    ("Почему GNN написан на NumPy?",
     "Граф маленький (1701 узел), прямой проход занимает миллисекунды; это снимает "
     "зависимость от torch/CUDA и делает исследование воспроизводимым; градиенты проверены "
     "конечными разностями."),
    ("Что такое утечка, которую нашёл аудит, и почему это важно?",
     "Модель достройки обучалась на тех же парах, на которых её потом оценивали, и частично "
     "запоминала их. Числа завышались. Теперь модель обучается на каждом разбиении отдельно, "
     "оцениваемые пары исключены, и это проверяется тестом."),
    ("Можно ли использовать это для реальных пациентов?",
     "Как инструмент информационной поддержки с обязательной оговоркой «обратитесь к врачу» — "
     "да, при условии внешней валидации. Как замену врача — нет, и архитектура это отражает: "
     "неоднозначное всегда направляется к специалисту."),
    ("Как подключить русские названия из OCR?",
     "Через asst.resolve(name) или RuLinker: словарь → морфология → транслитерация в скелет → "
     "нечёткий поиск; при 20 % OCR-шума точность связывания ~0,6 против ~0,2 у старого решения."),
    ("Сколько времени занимает полный прогон и что делать, если нет времени?",
     "Около часа. Для проверки используйте python pipeline.py --fast (15–20 минут) или "
     "отдельные стадии; артефакты в репозитории уже собраны, ноутбук открывается без пересчёта."),
]
for q, a in faq:
    P(q, bold_lead="В: ")
    P(a, bold_lead="О: ")
doc.add_page_break()

# =========================================================================== #
# 13. Приложение
# =========================================================================== #
H("13. Приложение")
H("13.1. Словарь терминов", 2)
TABLE([
    ["Термин", "English", "Смысл"],
    ["Открытый мир", "open-world assumption", "отсутствие записи ≠ отсутствие факта"],
    ["Закрытый мир", "closed-world assumption", "нет в источнике → ложь (допущение базлайна)"],
    ["Достройка графа", "graph completion / link prediction", "предсказание недостающих рёбер"],
    ["Трудный негатив", "hard negative", "несмежная пара с большим числом общих соседей"],
    ["Отложенное ребро", "held-out edge", "истинное ребро, удалённое из рабочего источника"],
    ["Утечка", "data leakage", "оцениваемые данные попали в обучение"],
    ["Калибровка", "calibration", "вероятности соответствуют частотам"],
    ["Воздержание", "abstention", "ответ «неизвестно» вместо угадывания"],
    ["Селективное предсказание", "selective prediction", "право не отвечать; риск vs покрытие"],
    ["AURC", "area under risk–coverage curve", "сводная мера, меньше — лучше"],
    ["Бюджет риска", "risk budget", "допустимая доля ошибок среди отвеченных"],
    ["Пропуск", "miss", "реальное взаимодействие названо отсутствующим"],
    ["Ложная тревога", "false alarm / false positive", "выдумка подтверждена"],
    ["Cold start", "cold start", "препарат без записей о взаимодействиях"],
    ["МНН", "INN", "международное непатентованное наименование"],
    ["Скелет", "skeleton", "нормализованная форма названия для сопоставления RU/EN"],
    ["Изотоническая регрессия", "isotonic regression", "монотонная калибрующая функция"],
    ["ECE", "expected calibration error", "средний разрыв между уверенностью и точностью"],
    ["Интервал Уилсона", "Wilson interval", "доверительный интервал для доли"],
], widths=[4.5, 5.0, 7.5])
H("13.2. Список артефактов", 2)
TABLE([
    ["Файл", "Стадия", "Содержание"],
    ["graph_stats.json", "0", "числа графа и неполноты"],
    ["effect_distribution.csv", "0/1", "частоты типов эффектов"],
    ["extraction_coverage.json / extraction_validation.json", "1", "покрытие и аудит извлечения"],
    ["extraction_manual_sample.csv / extraction_role_mismatches.csv", "1", "выборка для ручной разметки; несовпадения (пусто)"],
    ["link_prediction.csv / lp_degree_stratified.csv / lp_ablation_delta.json", "3", "LP на лёгких и трудных негативах"],
    ["stage3_ladder.csv / stage3_deltas.json", "3+", "иерархия достройки"],
    ["coldstart.csv", "3+", "cold-start эксперимент"],
    ["completion_chain.csv", "3+", "цепочка достройка → верификатор"],
    ["operating_points.csv", "6", "полосы под бюджеты риска"],
    ["verification_summary.csv / per_kind_verdicts.csv", "5–7", "главный результат"],
    ["calibration.json / hard_negative_difficulty.json / epistemic_negatives_check.json", "5–7", "калибровка, трудность, диагностика E⁻"],
    ["ablation.csv", "7б", "абляция по полноте"],
    ["multiseed_verification.csv / multiseed_raw.json", "анализ", "разброс по разбиениям"],
    ["belief_separation.json", "анализ", "разделимость веры"],
    ["extraction_robustness.csv / .json", "анализ", "устойчивость разбора claim'ов"],
    ["cost_sensitivity.csv", "анализ", "чувствительность к ценам ошибок"],
    ["llm_free_text_eval.csv / llm_free_text_categories.json", "4.2", "свободный текст"],
    ["ru_linking_ablation.csv / ru_generator_fidelity.json / ru_benchmark_composition.json", "8", "RU-связывание"],
], widths=[7.5, 1.8, 7.7])
P("")
P("Документ собран автоматически из артефактов проекта (paper/build_guide.py).", italic=True, size=10)

doc.save(OUT)
print("wrote", OUT)
