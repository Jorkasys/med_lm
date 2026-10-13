# Как запустить и проверить проект

Инструкция проверена на этой машине: Windows 11, Python 3.14. Все команды выполняются
из корня репозитория `D:\med_proj`, если не указано иное.

> **Windows: сделайте это один раз за сессию.** Иначе вывод с кириллицей падает с
> `UnicodeEncodeError: 'charmap' codec ...`
>
> PowerShell: `$env:PYTHONUTF8 = "1"`
> cmd.exe:    `set PYTHONUTF8=1`
> Git Bash:   `export PYTHONUTF8=1`

---

## 0. Установка

```bash
pip install -r requirements-verdict.txt
```

Ставит: numpy, pandas, scipy, scikit-learn, networkx, matplotlib, jupyter, rapidfuzz, pymorphy3.
Ничего тяжёлого (torch/CUDA) для научного ядра **не нужно** — GNN написан на NumPy.

Кэш в `artifacts/` уже собран в репозитории, поэтому пункты 1–2 можно пропустить и сразу
открыть отчёт или демо.

---

## 1. Быстрая проверка (~1 минута) — начните отсюда

```bash
cd verdict
python tests.py
```

Ожидаемо: `65 passed, 0 failed`.

65 инвариантных проверок: таблица истинности верификатора (включая тип **и направление**
эффекта), монотонность кривой «риск—покрытие», границы ECE, асимметрия цены ошибки,
свойства трудных негативов и соблюдение `avoid`, **отсутствие утечки в per-split belief**
(ни одна оцениваемая пара не участвует в обучении/калибровке; веры обрезаны ниже веры
наблюдаемого ребра), отсутствие утечки в типовых профилях, градиенты GNN против конечных
разностей, аудит извлечения τ/δ против колонок CSV, структурные числа графа
(|V| = 1701, |E| = 191 135, плотность 13,2 %).

Если этот пункт прошёл — весь код корректен и артефакты на месте.

---

## 2. Проверка LLM-части (то, ради чего обычно и запускают)

### 2.1. Без установки чего-либо — детерминированный бэкенд

```bash
cd verdict
python demo_online.py
```

Показывает два сценария подряд:

* **верное утверждение** о реальном взаимодействии → `[✓ подтверждено графом]`;
* **выдуманное** взаимодействие → поймано, наружу уходит честная переформулировка.

Каждый вердикт сопровождается объяснением: для наблюдаемого ребра — типы и направления
эффектов из справочника, для достроенного — калиброванная вера, число общих соседей и
общие фармакологические классы.

Конкретная пара:

```bash
python demo_online.py Warfarin Aspirin
```

```
[i] 'Aspirin' -> 'Acetylsalicylic acid' (сопоставление: synonym)
   - Warfarin × Acetylsalicylic acid: known interaction (anticoagulant).
   ... [✓ подтверждено графом] (наблюдаемое ребро; observed edge: anticoagulant (increase))
• Warfarin–Acetylsalicylic acid: взаимодействие подтверждено справочным графом.
```

Русские названия тоже работают — через транслитерацию (трек 2):

```bash
python demo_online.py Варфарин Ибупрофен
```

> Граф построен по МНН. `Aspirin` — не узел (узел `Acetylsalicylic acid`), поэтому имена
> прогоняются через цепочку: точное совпадение → синонимы МНН → транслитерация/нечёткое
> сопоставление. Скрипт печатает, во что он сопоставил.

### 2.2. С реальной дообученной моделью (Qwen2.5-3B + ваш LoRA-адаптер)

Адаптер уже лежит в `med_assistant/med_assistant/finetune/med_assistant_lora/`.

```bash
pip install torch transformers peft accelerate
cd verdict
python demo_online.py --real Warfarin Aspirin
```

При первом запуске скачается базовая модель `Qwen/Qwen2.5-3B-Instruct` (~6 ГБ).
На GPU отвечает за секунды, на CPU — заметно дольше.

⚠️ **На этой машине запустить не удалось:** torch для Python 3.14 ставится, но его
DLL не грузится (`ImportError: DLL load failed while importing _C`). Если увидите то же —
варианты: поставить Python 3.11/3.12 и torch туда, либо доустановить Microsoft Visual C++
Redistributable, либо использовать путь 2.3 ниже.

### 2.3. Через Ollama (альтернатива, без transformers)

```bash
ollama serve
ollama pull qwen2.5:7b     # или llama3:8b
cd verdict
python demo_online.py Warfarin Aspirin
```

Бэкенд выбирается автоматически и **проверяет, что сервер действительно отвечает** —
если Ollama не поднят, используется детерминированный бэкенд, а не заглушка.

### 2.4. Что именно здесь проверяется

Верификатор **модель-независим**: генеративная модель — сменный компонент. Смена бэкенда
не меняет ни верификатор, ни вердикты по фактам. Именно это и есть научный результат —
поэтому основные метрики (п. 3) считаются без запуска LLM.

---

## 3. Полный прогон экспериментов

```bash
cd verdict
python graph_build.py        # этап 0: граф + статистика         ~40 с
python pipeline.py           # этапы 3–8: всё остальное          ~60–75 мин
```

`python pipeline.py --skip-lp` переиспользует обученный развёртываемый scorer из кэша
(он нужен только демо; все эксперименты с отложенными рёбрами обучают **свой** belief на
каждом разбиении). Для быстрой проверки конвейера целиком:

```bash
python pipeline.py --fast    # уменьшенные выборки, ~15–20 мин
```

Что появится в `artifacts/`: **15 рисунков** (PNG) и **~30 таблиц** (CSV/JSON), в том числе
новые после аудита протокола:

| Файл | Что это |
|---|---|
| `tables/extraction_validation.json` | автоматический аудит извлечения τ/δ: субъект/объект против колонок CSV (100 %), слово направления (100 %) |
| `tables/extraction_manual_sample.csv` | стратифицированная выборка 300 записей для ручной проверки (колонка `manual_verdict` пуста — заполняет эксперт) |
| `tables/operating_points.csv` | полосы воздержания под бюджеты риска 1/5/10 % — по всем утверждениям и **только по нетривиальным (U)** |
| `tables/verification_summary.csv` | заголовочные метрики; строки `*_U` — на нетривиальном подмножестве |
| `tables/hard_negative_difficulty.json` | квантили общих соседей у отложенных истинных рёбер, трудных негативов и обычных негативов |
| `tables/epistemic_negatives_check.json` | диагностика эвристики E⁻ (доля пар, которые на самом деле — отложенные истинные рёбра; согласие с belief) |
| `tables/multiseed_verification.csv` | среднее, выборочное σ (ddof = 1) и 95 %-й ДИ по 5 разбиениям; scorer переобучается на каждом |
| `tables/extraction_robustness.csv` | разбор claim'ов на 38 формулировках 6 категорий, включая заведомо трудные (scoped negation) |

Отдельные эксперименты можно гонять поштучно:

```bash
python effect_types.py      # покрытие извлечения τ и δ (99,98 %)
python stage3_compare.py    # иерархия достройки: структура → типы → GNN → гибрид
python coldstart.py         # новые препараты (проверка Аргумента 2)
python chain.py             # цепочка «достройка → верификатор»
python ru_benchmark.py      # трек 2: связывание русских названий
python gnn.py               # проверка градиентов GNN конечными разностями
```

---

## 4. Отчёт-ноутбук (главный документ)

```bash
jupyter notebook reports/VERDICT_report.ipynb
```

Открывается **со всеми уже встроенными результатами** — пересчёт не нужен.

Пересобрать и выполнить заново:

```bash
cd reports
python build_report.py
jupyter nbconvert --to notebook --execute --inplace VERDICT_report.ipynb
```

---

## 5. Документы для защиты

```bash
cd paper
npm install docx             # один раз
node build_article.js        # → VAK_article_VERDICT_generated.docx (черновик; итоговая статья VAK_article_VERDICT.docx правится в Word)
python build_slides.py       # → VERDICT_defense.pptx
npm install pptxgenjs        # один раз
node build_talk.js           # → VERDICT_conference_talk.pptx (доклад ≈5 минут, 4 раздела; текст в заметках)
```

Оба файла уже собраны и лежат в `paper/`.

---

## 6. Исходное приложение (OCR + Gradio), опционально

Это прикладная оболочка, не научное ядро.

```bash
pip install easyocr gradio pillow
cd med_assistant/med_assistant
python main.py              # веб-интерфейс на http://localhost:7860
python main.py --cli        # консольный режим
```

---

## Что проверять глазами

| Что | Где | Ожидаемо |
|---|---|---|
| Код корректен | `python tests.py` | 65 passed, 0 failed |
| Нет утечки train/eval | `tests.py` → `[link_prediction] leak-free per-split belief` | PASS |
| Верификатор ловит выдумку | `python demo_online.py` | демо 2 → не «подтверждено» |
| Главный результат | `artifacts/tables/verification_summary.csv` | см. README (строки `aurc`, `aurc_U`) |
| Устойчивость | `artifacts/tables/ablation.csv` | пропуски базлайна растут с деградацией, метода — остаются малы |
| Новые препараты | `artifacts/tables/coldstart.csv` | при k=0: типы и GNN >> структура |
| Русские названия | `artifacts/tables/ru_linking_ablation.csv` | 0,117 → 0,856 |

---

## Если что-то не так

| Симптом | Причина и решение |
|---|---|
| `UnicodeEncodeError: 'charmap'` | Не задан `PYTHONUTF8=1` — см. врезку в начале |
| `ModuleNotFoundError: networkx` | `pip install -r requirements-verdict.txt` |
| `FileNotFoundError: graph.pkl` | Не собран кэш: `python graph_build.py` |
| `AssertionError: leakage ...` | Проверка протокола сработала: оцениваемая пара попала в обучение belief — так быть не должно, сообщите |
| `ImportError: DLL load failed ... _C` (torch) | Python 3.14 + torch несовместимы здесь — см. п. 2.2 |
| Препарат «не найден» | Граф по МНН и только 1701 вещество; попробуйте МНН вместо торгового названия |
| `pipeline.py` долго идёт | Так и есть, ~1 час; для проверки берите `--fast` |
