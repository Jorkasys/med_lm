"""Defense presentation for the VERDICT project.  Build:  python build_slides.py"""
from pathlib import Path

from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR, MSO_AUTO_SIZE
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION

HERE = Path(__file__).resolve().parent
FIG = HERE.parent / "artifacts" / "figures"

# ---- palette (built from the project's own verdict colours) -----------------
NAVY = RGBColor(0x0B, 0x25, 0x45)
NAVY2 = RGBColor(0x13, 0x31, 0x5C)
INK = RGBColor(0x1B, 0x2A, 0x41)
MUTED = RGBColor(0x5A, 0x6B, 0x7D)
LIGHT = RGBColor(0xF4, 0xF7, 0xFA)
BORDER = RGBColor(0xE2, 0xE8, 0xF0)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
PALE = RGBColor(0xC7, 0xD6, 0xE5)
DIM = RGBColor(0x8F, 0xA6, 0xBC)
OK = RGBColor(0x00, 0x9E, 0x73)      # подтверждено
NO = RGBColor(0xD5, 0x5E, 0x00)      # противоречит
UNK = RGBColor(0x00, 0x72, 0xB2)     # неизвестно
GOLD = RGBColor(0xE6, 0x9F, 0x00)

HF = "Cambria"      # headers
BF = "Calibri"      # body

W, H = 13.333, 7.5
M = 0.62
CW = W - 2 * M

prs = Presentation()
prs.slide_width = Inches(W)
prs.slide_height = Inches(H)
BLANK = prs.slide_layouts[6]

_state = {"n": 0}


# ---- primitives ------------------------------------------------------------
def textbox(s, x, y, w, h, lines, size=13, color=INK, bold=False, italic=False,
            font=BF, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, spacing=1.05,
            space_after=0, bullet=False):
    """lines: str or list[str]."""
    tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    if isinstance(lines, str):
        lines = [lines]
    for i, ln in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = spacing
        if space_after:
            p.space_after = Pt(space_after)
        txt = ("•  " + ln) if bullet else ln
        r = p.add_run()
        r.text = txt
        r.font.name = font
        r.font.size = Pt(size)
        r.font.bold = bold
        r.font.italic = italic
        r.font.color.rgb = color
    return tb


def shape(s, kind, x, y, w, h, fill=None, line=None, radius=None):
    sh = s.shapes.add_shape(kind, Inches(x), Inches(y), Inches(w), Inches(h))
    if radius is not None:
        try:
            sh.adjustments[0] = radius
        except Exception:
            pass
    if fill is None:
        sh.fill.background()
    else:
        sh.fill.solid()
        sh.fill.fore_color.rgb = fill
    if line is None:
        sh.line.fill.background()
    else:
        sh.line.color.rgb = line
        sh.line.width = Pt(1)
    sh.shadow.inherit = False
    if sh.has_text_frame:
        sh.text_frame.text = ""
    return sh


def rrect(s, x, y, w, h, fill=LIGHT, line=BORDER, radius=0.08):
    return shape(s, MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h, fill, line, radius)


def dot(s, x, y, d, color):
    return shape(s, MSO_SHAPE.OVAL, x, y, d, d, color, None)


def light_slide(title, kicker=None):
    s = prs.slides.add_slide(BLANK)
    s.background.fill.solid()
    s.background.fill.fore_color.rgb = WHITE
    _state["n"] += 1
    if kicker:
        textbox(s, M, 0.34, CW, 0.26, kicker.upper(), size=11, color=UNK, bold=True)
    textbox(s, M, 0.62 if kicker else 0.5, CW - 1.2, 0.78, title,
            size=29, color=NAVY, bold=True, font=HF, spacing=1.0)
    for i, c in enumerate((OK, NO, UNK)):          # recurring motif
        dot(s, W - M - 0.72 + i * 0.25, 0.42, 0.15, c)
    textbox(s, W - M - 0.6, H - 0.5, 0.6, 0.3, str(_state["n"]),
            size=10, color=MUTED, align=PP_ALIGN.RIGHT)
    return s


def dark_slide():
    s = prs.slides.add_slide(BLANK)
    s.background.fill.solid()
    s.background.fill.fore_color.rgb = NAVY
    _state["n"] += 1
    return s


def stat(s, x, y, w, value, label, color=NAVY):
    rrect(s, x, y, w, 1.3)
    textbox(s, x + 0.16, y + 0.13, w - 0.32, 0.6, value, size=27, bold=True,
            color=color, font=HF, anchor=MSO_ANCHOR.MIDDLE)
    textbox(s, x + 0.16, y + 0.76, w - 0.32, 0.46, label, size=11, color=MUTED,
            spacing=1.05)


def card(s, x, y, w, h, header, lines, accent=UNK, size=12):
    rrect(s, x, y, w, h)
    dot(s, x + 0.2, y + 0.22, 0.26, accent)
    textbox(s, x + 0.58, y + 0.17, w - 0.76, 0.36, header, size=13.5, bold=True,
            color=NAVY, anchor=MSO_ANCHOR.MIDDLE)
    textbox(s, x + 0.22, y + 0.62, w - 0.44, h - 0.76, lines, size=size,
            color=INK, spacing=1.12)


def notes(s, text):
    s.notes_slide.notes_text_frame.text = text


def table(s, x, y, w, h, rows, col_w, size=12, header_fill=NAVY):
    tbl = s.shapes.add_table(len(rows), len(rows[0]), Inches(x), Inches(y),
                             Inches(w), Inches(h)).table
    tbl.first_row = True
    for j, cw in enumerate(col_w):
        tbl.columns[j].width = Inches(cw)
    for i, row in enumerate(rows):
        tbl.rows[i].height = Inches(h / len(rows))
        for j, val in enumerate(row):
            cell = tbl.cell(i, j)
            cell.margin_left = Inches(0.08)
            cell.margin_right = Inches(0.06)
            cell.margin_top = cell.margin_bottom = Inches(0.03)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            cell.fill.fore_color.rgb = header_fill if i == 0 else WHITE
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.LEFT if j == 0 else PP_ALIGN.CENTER
            r = p.add_run()
            r.text = str(val)
            r.font.name = BF
            r.font.size = Pt(size)
            r.font.bold = (i == 0)
            r.font.color.rgb = WHITE if i == 0 else INK
    return tbl


# ============================================================ 1. TITLE =======
s = dark_slide()
textbox(s, M, 1.5, CW, 0.85, "ВЕРДИКТ", size=44, bold=True, color=WHITE, font=HF)
textbox(s, M, 2.4, CW - 1.8, 1.05,
        "Верификация утверждений языковой модели о лекарственных взаимодействиях "
        "против явно неполного типизированного графа",
        size=18.5, color=PALE, font=HF, spacing=1.15)
textbox(s, M, 3.5, CW - 1.8, 0.4, "Трёхзначный вердикт и калиброванное воздержание",
        size=15, color=GOLD, italic=True)
for i, (lbl, c) in enumerate((("подтверждено", OK), ("противоречит", NO), ("неизвестно", UNK))):
    rrect(s, M + i * 2.55, 4.2, 2.35, 0.46, fill=c, line=None, radius=0.45)
    textbox(s, M + i * 2.55, 4.2, 2.35, 0.46, lbl, size=12, bold=True, color=WHITE,
            align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
textbox(s, M, 5.35, 7.5, 0.3, "Выпускная квалификационная работа", size=12, color=DIM)
textbox(s, M, 5.72, 7.5, 0.32, "Автор: И. О. Фамилия", size=14, bold=True, color=WHITE)
textbox(s, M, 6.10, 7.5, 0.32, "Научный руководитель: И. О. Фамилия", size=13, color=PALE)
textbox(s, M, 6.48, 7.5, 0.3, "Организация, 2026", size=12, color=DIM)
notes(s, "Тема — верификация утверждений языковой модели о лекарственных взаимодействиях. "
         "Система не пересказывает модель, а выносит по каждому её утверждению один из трёх вердиктов.")

# ========================================================= 2. ПРОБЛЕМА =======
s = light_slide("Языковая модель отвечает правдоподобно, но не проверенно", "Проблема")
textbox(s, M, 1.66, 6.6, 3.3, [
    "Полипрагмазия массова у пожилых и коморбидных пациентов; значимая доля "
    "нежелательных реакций связана с непроверенными сочетаниями.",
    "Языковая модель порождает правдоподобный текст, а не проверенные факты.",
    "Цена ошибки асимметрична: пропуск реального взаимодействия опаснее ложной тревоги.",
    "Без внешнего заземления модель даёт оба типа ошибок неконтролируемо и без "
    "сигнала о неуверенности.",
], size=14, bullet=True, space_after=10, spacing=1.1)
stat(s, 7.55, 1.66, 2.45, "11 826", "препаратов в справочнике")
stat(s, 10.26, 1.66, 2.45, "1 701", "вещество в графе")
stat(s, 7.55, 3.15, 2.45, "191 541", "взаимодействие", UNK)
stat(s, 10.26, 3.15, 2.45, "224,7", "средняя степень вершины", UNK)
rrect(s, 7.55, 4.64, 5.16, 1.1, fill=NAVY, line=None)
textbox(s, 7.75, 4.74, 4.76, 0.9,
        "Нужен ответ, который либо достоверен, либо честно помечен как "
        "непроверяемый — но никогда уверенно-неверен.",
        size=12.5, color=WHITE, anchor=MSO_ANCHOR.MIDDLE, spacing=1.12)
notes(s, "Задача — не заменить врача, а обеспечить фактическую обоснованность выдачи.")

# ================================================== 3. РАЗРЫВ В МЕТОДАХ ======
s = light_slide("Существующие детекторы предполагают, что источник полон", "Разрыв в методах")
card(s, M, 1.62, 6.0, 2.05, "Как устроены методы 2023–2026", [
    "SelfCheckGPT, RefChecker, RAG-проверка фактов.",
    "Общее допущение: «не подтверждено источником — значит галлюцинация» (closed-world).",
    "Для энциклопедических доменов приемлемо.",
], NO, size=12.5)
card(s, 6.9, 1.62, 5.78, 2.05, "Что происходит в медицине", [
    "Источник неполон структурно, а не по бедности выборки.",
    "Такой верификатор массово опровергает истинные, но не зафиксированные факты —",
    "то есть опасен именно там, где он важнее всего.",
], UNK, size=12.5)
rrect(s, M, 3.95, CW, 1.55, fill=NAVY, line=None)
textbox(s, M + 0.3, 4.12, 4.0, 0.3, "НАУЧНАЯ ЗАДАЧА", size=11.5, bold=True, color=GOLD)
textbox(s, M + 0.3, 4.5, CW - 0.6, 0.9,
        "Как верифицировать утверждения языковой модели против источника, который сам "
        "неполон, — не превращая пробелы источника ни в ложные опровержения, "
        "ни в молчаливое согласие?",
        size=16.5, color=WHITE, font=HF, spacing=1.12)
textbox(s, M, 5.68, CW, 0.5,
        "Ни один известный метод не совмещает: (а) явное моделирование неполноты, "
        "(б) достройку источника, (в) калиброванное воздержание.",
        size=12.5, color=MUTED, italic=True)

# ============================================ 4. СТРУКТУРНАЯ НЕПОЛНОТА ======
s = light_slide("Неполнота источника структурна и неустранима", "Обоснование")
stat(s, M, 1.62, 2.9, "86,8 %", "пар без записи, хотя оба вещества базе известны", NO)
stat(s, M + 3.08, 1.62, 2.9, "13,2 %", "плотность графа взаимодействий")
stat(s, M + 6.16, 1.62, 2.9, "819 млн", "возможных троек препаратов", NO)
stat(s, M + 9.24, 1.62, 2.85, "1,2·10¹⁴", "пятёрок — типичная полипрагмазия", NO)
args = [
    ("1. Комбинаторика",
     "Полная лицензия сдвинет 13 % к 20–25 % и не изменит сути. Для троек и пятёрок предел абсолютен — таких исследований не проводилось.", NO),
    ("2. Новые препараты",
     "Данные копятся годами постмаркетинга. База максимально пуста ровно там, где риск выше. Полноту нельзя купить — её ещё не существует.", GOLD),
    ("3. Расхождение источников",
     "Компендиумы расходятся в оценке тяжести и порой в самом наличии взаимодействия. Единой авторитетной истины не существует.", UNK),
    ("4. Наша выборка",
     "48,2 % веществ справочника (550 из 1141) вообще не имеют узла в графе — наглядная демонстрация пробелов.", OK),
]
for i, (hd, txt, col) in enumerate(args):
    x = M + (i % 2) * 6.22
    y = 3.2 + (i // 2) * 1.66
    card(s, x, y, 5.87, 1.52, hd, [txt], col, size=12)
notes(s, "Мотивация не строится на том, что наш файл мал: четыре аргумента не устраняются никакими данными.")

# ================================================== 5. ЦЕЛЬ И ЗАДАЧИ =========
s = light_slide("Цель и задачи исследования", "Постановка")
rrect(s, M, 1.6, CW, 0.95, fill=NAVY, line=None)
textbox(s, M + 0.28, 1.68, CW - 0.56, 0.8,
        "Цель: разработать метод верификации утверждений языковой модели против явно "
        "неполного источника, корректно обращающийся с его пробелами.",
        size=16, color=WHITE, font=HF, anchor=MSO_ANCHOR.MIDDLE, spacing=1.12)
tasks = [
    ("Построить типизированный граф",
     "извлечь тип эффекта τ и направление δ из текстовых описаний взаимодействий"),
    ("Достроить недостающие рёбра",
     "предсказание связей с учётом семантики типов; оценка на трудных негативах"),
    ("Реализовать трёхзначный верификатор",
     "подтверждено / противоречит / неизвестно с учётом пары, типа и направления"),
    ("Калибровать уверенность",
     "ECE, кривая «риск—покрытие», воздержание под заданный бюджет риска"),
    ("Доказать новизну экспериментом",
     "сравнение с closed-world и абляция по полноте источника"),
]
for i, (hd, txt) in enumerate(tasks):
    y = 2.8 + i * 0.79
    dot(s, M + 0.04, y + 0.05, 0.44, UNK)
    textbox(s, M + 0.04, y + 0.05, 0.44, 0.44, str(i + 1), size=14, bold=True,
            color=WHITE, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    textbox(s, M + 0.66, y, 4.6, 0.5, hd, size=14, bold=True, color=NAVY,
            anchor=MSO_ANCHOR.MIDDLE)
    textbox(s, M + 5.34, y, CW - 5.44, 0.5, txt, size=12.5, color=MUTED,
            anchor=MSO_ANCHOR.MIDDLE)

# ================================================== 6. АРХИТЕКТУРА ==========
s = light_slide("Архитектура: языковая модель под надзором", "Метод")
steps = [("Вопрос\nи препараты", False), ("Связывание\nсущностей", False),
         ("Факты из графа\n(детерминированно)", False), ("Генерация\nответа (LLM)", False),
         ("ВЕРИФИКАТОР\n3-значный вердикт", True), ("Политика\nвоздержания", False)]
bw, gap = 1.845, 0.20
for i, (lbl, hot) in enumerate(steps):
    x = M + i * (bw + gap)
    rrect(s, x, 1.75, bw, 1.3, fill=NO if hot else LIGHT, line=None if hot else BORDER)
    textbox(s, x + 0.07, 1.75, bw - 0.14, 1.3, lbl.split("\n"),
            size=11.5, bold=hot, color=WHITE if hot else INK,
            align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, spacing=1.1)
    if i < len(steps) - 1:
        textbox(s, x + bw, 1.75, gap, 1.3, "▸", size=15, color=MUTED,
                align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
textbox(s, M, 3.3, CW, 0.34, "Принцип «языковая модель под надзором»",
        size=15, bold=True, color=NAVY)
textbox(s, M, 3.74, 7.3, 1.95, [
    "Факты извлекаются из графа детерминированно — модель лишь формулирует ответ "
    "из переданных ей фактов.",
    "Любое утверждение, не прошедшее сверку с графом, не выходит наружу как факт: "
    "оно переформулируется как неизвестное или блокируется.",
    "Генеративная модель — сменный компонент; научный объект (верификатор) "
    "модель-независим.",
], size=13, bullet=True, space_after=9, spacing=1.1)
card(s, 8.25, 3.7, 4.43, 2.0, "Безопасность по построению", [
    "а не по надежде на качество генерации.",
    "Генеративная модель зажата между детерминированным извлечением фактов "
    "и верификатором.",
], OK, size=12.5)

# ============================================== 7. ТРЁХЗНАЧНЫЙ ВЕРДИКТ ======
s = light_slide("Трёхзначный вердикт вместо бинарного «да / нет»", "Ядро новизны")
verds = [
    ("ПОДТВЕРЖДЕНО", OK, "Ребро наблюдается в графе либо уверенно предсказано достройкой; "
                         "тип и направление совпадают с утверждением."),
    ("ПРОТИВОРЕЧИТ", NO, "Калиброванная вера уверенно говорит об отсутствии взаимодействия. "
                         "Утверждение модели помечается как ненадёжное."),
    ("НЕИЗВЕСТНО", UNK, "Источник молчит. Честное «данных недостаточно, обратитесь к врачу» "
                        "вместо галлюцинации или ложной тревоги."),
]
for i, (lbl, col, txt) in enumerate(verds):
    x = M + i * 4.16
    rrect(s, x, 1.66, 3.94, 2.3, fill=LIGHT, line=col)
    rrect(s, x + 0.22, 1.88, 2.55, 0.44, fill=col, line=None, radius=0.45)
    textbox(s, x + 0.22, 1.88, 2.55, 0.44, lbl, size=11.5, bold=True, color=WHITE,
            align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    textbox(s, x + 0.22, 2.48, 3.5, 1.32, txt, size=12.5, color=INK, spacing=1.15)
textbox(s, M, 4.22, CW, 0.42,
        "Открытый мир: отсутствие ребра — это отсутствие знания, а не знание об отсутствии",
        size=17, bold=True, color=NAVY, font=HF)
textbox(s, M, 4.72, CW, 1.6, [
    "Асимметричная цена ошибки: пропуск реального взаимодействия штрафуется сильнее "
    "ложной тревоги, честное «неизвестно» — минимально.",
    "Полоса воздержания выбирается не произвольно, а под заданный клиницистом "
    "бюджет риска на отложенной выборке.",
    "Утверждение о типе эффекта, не совпадающем с типом наблюдаемого ребра, "
    "не считается полным подтверждением.",
], size=13, bullet=True, space_after=9, spacing=1.1)

# ================================================ 8. ДАННЫЕ И ПРОТОКОЛ ======
s = light_slide("Данные и протокол оценки", "Эксперимент")
table(s, M, 1.66, 6.3, 2.4, [
    ["Показатель", "Значение"],
    ["Веществ в графе |V|", "1 701"],
    ["Уникальных наблюдаемых пар |E|", "191 135"],
    ["Возможных пар C(|V|, 2)", "1 445 850"],
    ["Плотность / доля пар без записи", "0,132 / 86,8 %"],
    ["Покрытие извлечения τ и δ", "99,98 %"],
], [4.1, 2.2], size=12)
card(s, 7.1, 1.66, 5.58, 1.8, "Оценочный набор — три класса", [
    "1. Истинные рёбра, присутствующие в источнике",
    "2. Истинные рёбра, изъятые из источника — контролируемая модель структурного пробела",
    "3. Правдоподобные, но несуществующие пары",
], OK, size=12)
card(s, 7.1, 3.6, 5.58, 2.1, "Методическое замечание", [
    "Оценка достройки против случайных негативов обманчива: AUROC ≈ 0,99, "
    "вклад типизации неразличим.",
    "Честная оценка — против топологически согласованных «трудных» негативов: "
    "несмежных пар с большим числом общих соседей.",
    "Устранена утечка: типовые профили пересчитаны по редуцированному графу.",
], NO, size=12)
textbox(s, M, 4.35, 6.3, 1.3,
        "Базлайн изолирует само допущение closed-world и прогоняется на том же "
        "источнике и том же оценочном наборе — сравнение полностью контролируемое.",
        size=12.5, color=MUTED, italic=True, spacing=1.12)

# ============================================== 9. ГЛАВНЫЙ РЕЗУЛЬТАТ ========
s = light_slide("Главный результат: где системы расходятся", "Результаты")
s.shapes.add_picture(str(FIG / "fig_verdict_contrast.png"), Inches(M), Inches(1.62),
                     width=Inches(7.3))
textbox(s, M, 5.5, 7.3, 0.75,
        "Closed-world объявляет галлюцинацией 100 % изъятых истинных взаимодействий. "
        "Метод относит их в «неизвестно» либо восстанавливает достройкой.",
        size=12.5, spacing=1.12)
table(s, 8.2, 1.66, 4.48, 2.28, [
    ["Метрика", "Метод", "Базлайн"],
    ["Селективная точность (U)", "0,956", "0,500"],
    ["Ложные тревоги на пробеле", "0,024", "1,000"],
    ["Цена ошибки", "0,228", "1,667"],
    ["AURC, все / U", "0,028 / 0,066", "0,331 / 0,496"],
    ["Покрытие при риске ≤ 5 %", "0,779", "0,000"],
], [2.28, 1.1, 1.1], size=11.5)
textbox(s, 8.2, 4.02, 4.48, 0.28, "среднее ± σ по 5 случайным разбиениям",
        size=11, color=MUTED, italic=True)
rrect(s, 8.2, 4.4, 4.48, 1.85, fill=NAVY, line=None)
textbox(s, 8.42, 4.54, 4.04, 0.5, "в 12 раз", size=25, bold=True, color=GOLD,
        font=HF, anchor=MSO_ANCHOR.MIDDLE)
textbox(s, 8.42, 5.08, 4.04, 1.05,
        "меньше площадь под кривой «риск—покрытие» и в 7 раз меньше цена ошибки "
        "безопасности при сопоставимом поведении на известных фактах.",
        size=12.5, color=PALE, spacing=1.12)

# ============================================ 10. RISK–COVERAGE =============
s = light_slide("Воздержание как настраиваемый бюджет риска", "Результаты")
s.shapes.add_picture(str(FIG / "fig_risk_coverage.png"), Inches(M), Inches(1.62),
                     width=Inches(5.2))
table(s, 6.2, 1.7, 3.3, 1.6, [
    ["Бюджет риска", "Покрытие"],
    ["≤ 1 %", "56 %"],
    ["≤ 5 %", "78 %"],
    ["≤ 10 %", "95 %"],
], [1.9, 1.4], size=12.5)
card(s, 9.75, 1.7, 2.93, 1.6, "Калибровка",
     ["ECE веры = 0,022", "изотоническая рекалибровка"], OK, size=12)
textbox(s, 6.2, 3.6, 6.48, 2.6, [
    "Система вправе воздержаться: клиницист задаёт допустимый риск, метод выбирает "
    "полосу воздержания под него.",
    "Closed-world такого выбора не имеет: он всегда отвечает на 100 % утверждений "
    "и платит фиксированным высоким риском.",
    "Преимущество сохраняется при любом отношении цен «пропуск : ложная тревога» "
    "и растёт со штрафом за пропуск.",
    "На свободном тексте: выявлено 98,2 % выдуманных взаимодействий и 100 % опасных "
    "отрицаний реального взаимодействия.",
], size=12.5, bullet=True, space_after=9, spacing=1.1)

# ============================================ 11. АБЛЯЦИЯ ПО ПОЛНОТЕ ========
s = light_slide("Абляция по полноте: ответ рецензенту графиком", "Результаты")
s.shapes.add_picture(str(FIG / "fig_ablation.png"), Inches(M), Inches(1.75),
                     width=Inches(8.4))
textbox(s, M, 5.6, 8.4, 0.4,
        "Возражение «а вдруг есть данные полнее» превращено из уязвимости в ось эксперимента.",
        size=12.5, color=MUTED, italic=True)
card(s, 9.2, 1.75, 3.48, 1.5, "Базлайн деградирует",
     ["Доля пропусков растёт 0,000 → 0,697 при удалении 70 % рёбер."], NO, size=12)
card(s, 9.2, 3.4, 3.48, 1.5, "Метод устойчив",
     ["Доля пропусков остаётся 0,000 → 0,026 на тех же уровнях деградации."], OK, size=12)
card(s, 9.2, 5.05, 3.48, 1.45, "Source-agnostic",
     ["При росте полноты метод усиливается: лучшие данные — вход, а не угроза."], UNK, size=12)

# ================================================= 12. COLD START ===========
s = light_slide("Новые препараты: там, где риск выше всего", "Результаты")
s.shapes.add_picture(str(FIG / "fig_coldstart.png"), Inches(M), Inches(1.68),
                     width=Inches(5.4))
textbox(s, M, 5.55, 5.4, 0.7,
        "У 300 препаратов удалены все записи, кроме k. Подгоночная и оценочная половины "
        "не пересекаются и обе замаскированы.",
        size=11.5, color=MUTED, spacing=1.1)
table(s, 6.3, 1.7, 6.38, 2.16, [
    ["k — доступно записей", "Структура", "+ типы", "GNN"],
    ["0 — день одобрения", "0,609", "0,778", "0,832"],
    ["1", "0,670", "0,785", "0,835"],
    ["3", "0,697", "0,789", "0,836"],
    ["10", "0,739", "0,806", "0,863"],
    ["0, без знания класса", "0,609", "0,609", "0,630"],
], [2.48, 1.3, 1.3, 1.3], size=11.5)
textbox(s, 6.3, 3.98, 6.38, 2.2, [
    "Разрыв в пользу типизации максимален при k = 0 — в режиме наибольшего "
    "клинического риска.",
    "Контроль решающий: без знания фармакологического класса типовые признаки дают "
    "ровно столько же, сколько структурные (0,609 = 0,609). Эффект не артефакт.",
    "Именно здесь графовый энкодер уверенно выигрывает — это и обосновывает "
    "последнюю ступень достройки.",
], size=12.5, bullet=True, space_after=9, spacing=1.1)
notes(s, "Аргумент 2 плана переведён из риторики в измерение. Контрольная строка — ключ к доказательству.")

# ================================================= 13. RU-LINKING ===========
s = light_slide("Связывание русских наименований под шумом", "Прикладной трек")
cd = CategoryChartData()
cd.categories = ["Текущее решение", "+ морфология", "+ транслитерация", "+ нечёткое сопоставление"]
cd.add_series("Точность связывания", (0.117, 0.118, 0.652, 0.856))
gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(M), Inches(1.68),
                        Inches(6.5), Inches(3.9), cd)
ch = gf.chart
ch.has_legend = False
ch.has_title = True
ch.chart_title.text_frame.text = "Каскад нормализации: точность связывания"
tr = ch.chart_title.text_frame.paragraphs[0].runs[0]
tr.font.size, tr.font.name, tr.font.bold, tr.font.color.rgb = Pt(13), BF, True, NAVY
pl = ch.plots[0]
pl.has_data_labels = True
pl.data_labels.number_format = "0.000"
pl.data_labels.number_format_is_linked = False
pl.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
pl.data_labels.font.size = Pt(11)
pl.data_labels.font.name = BF
pl.data_labels.font.color.rgb = INK
pl.gap_width = 60
for idx, col in enumerate((NO, NO, UNK, OK)):
    pt = pl.series[0].points[idx]
    pt.format.fill.solid()
    pt.format.fill.fore_color.rgb = col
va = ch.value_axis
va.maximum_scale, va.minimum_scale = 1.0, 0.0
va.has_major_gridlines = True
va.tick_labels.font.size, va.tick_labels.font.name = Pt(10.5), BF
va.tick_labels.font.color.rgb = MUTED
ca = ch.category_axis
ca.has_major_gridlines = False
ca.tick_labels.font.size, ca.tick_labels.font.name = Pt(10.5), BF
ca.tick_labels.font.color.rgb = INK

stat(s, 7.45, 1.7, 2.55, "× 7,3", "рост точности связывания", OK)
stat(s, 10.13, 1.7, 2.55, "0,995", "точность ответов сохранена")
card(s, 7.45, 3.2, 5.23, 1.4, "Ключевая идея", [
    "Не обращать транслитерацию, а спроецировать русский ввод и английское МНН "
    "в единое нормализованное пространство, где расхождения написаний схлопываются.",
], UNK, size=12)
card(s, 7.45, 4.9, 5.23, 1.8, "Что это даёт", [
    "Снят потолок словаря (~130 записей): связывание работает на всех 1701 веществе.",
    "При 20 % OCR-шума: 0,041 → 0,607.",
    "Достоверность генератора: 93,8 % точных совпадений с реальными написаниями.",
], OK, size=11.5)

# ============================================== 14. НАУЧНАЯ НОВИЗНА =========
s = light_slide("Научная новизна", "Вклад работы")
nov = [
    ("Постановка задачи под неполнотой",
     "Проверка достоверности медицинской языковой модели впервые формализована как верификация "
     "против явно неполного графа с трёхзначным исходом вместо бинарного closed-world.", UNK),
    ("Типизированная достройка графа",
     "Недостающие рёбра предсказываются с использованием семантики типов эффектов; вклад "
     "типизации максимален в режиме дефицита данных о новом препарате.", OK),
    ("Калиброванное воздержание как метрика безопасности",
     "Асимметричная цена ошибки и выбор рабочей точки под бюджет риска; перенос селективного "
     "предсказания в клинически осмысленную метрику.", GOLD),
    ("Устойчивость к полноте источника",
     "Метод параметризован источником: абляция показывает, что при росте полноты он "
     "усиливается, а не обесценивается. Возражение снято экспериментом.", NO),
]
for i, (hd, txt, col) in enumerate(nov):
    y = 1.66 + i * 1.2
    rrect(s, M, y, CW, 1.08)
    dot(s, M + 0.2, y + 0.31, 0.46, col)
    textbox(s, M + 0.2, y + 0.31, 0.46, 0.46, str(i + 1), size=15, bold=True,
            color=WHITE, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    textbox(s, M + 0.82, y + 0.12, 4.5, 0.84, hd, size=13.5, bold=True, color=NAVY,
            anchor=MSO_ANCHOR.MIDDLE, spacing=1.05)
    textbox(s, M + 5.42, y + 0.1, CW - 5.62, 0.88, txt, size=12, color=INK,
            anchor=MSO_ANCHOR.MIDDLE, spacing=1.08)
textbox(s, M, 6.52, CW, 0.4,
        "Чем новизна не является: OCR, обёртка над языковой моделью, детерминированный "
        "поиск — это инженерная база, а не научный результат.",
        size=12, color=MUTED, italic=True)

# ================================================== 15. ЗАКЛЮЧЕНИЕ ==========
s = dark_slide()
textbox(s, M, 0.72, CW, 0.6, "Выносится на защиту", size=31, bold=True,
        color=WHITE, font=HF)
items = [
    ("Метод open-world верификации",
     "трёхзначный вердикт с калиброванным воздержанием против явно неполного типизированного графа", OK),
    ("Экспериментальное доказательство",
     "AURC 0,066 против 0,496 у closed-world на нетривиальных утверждениях; ложных тревог на пробеле 2,4 % против 100 %", UNK),
    ("Устойчивость к полноте источника",
     "абляция: базлайн деградирует до 0,697 пропусков, метод остаётся на 0,026", NO),
    ("Прикладной результат",
     "связывание русских наименований под шумом: рост точности в 7,3 раза", GOLD),
]
for i, (hd, txt, col) in enumerate(items):
    y = 1.7 + i * 1.08
    rrect(s, M, y, CW, 0.94, fill=NAVY2, line=None)
    dot(s, M + 0.24, y + 0.32, 0.3, col)
    textbox(s, M + 0.72, y + 0.06, 4.6, 0.82, hd, size=14, bold=True, color=WHITE,
            anchor=MSO_ANCHOR.MIDDLE)
    textbox(s, M + 5.42, y + 0.06, CW - 5.66, 0.82, txt, size=12.5, color=PALE,
            anchor=MSO_ANCHOR.MIDDLE, spacing=1.08)
textbox(s, M, 6.1, CW, 0.4,
        "Программная реализация воспроизводит все приведённые результаты; "
        "49 инвариантных проверок корректности проходят.",
        size=12.5, color=DIM, italic=True)
textbox(s, M, 6.6, CW, 0.5, "Благодарю за внимание", size=20, bold=True,
        color=GOLD, font=HF)
notes(s, "Готов ответить на вопросы.")

out = HERE / "VERDICT_defense.pptx"
prs.save(str(out))
print("wrote", out, f"({len(prs.slides.__iter__.__self__._sldIdLst)} slides)")
