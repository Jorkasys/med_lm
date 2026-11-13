# Запуск и воспроизведение ВЕРДИКТа

Выполняйте команды из корня репозитория. Для разработки рекомендуется Python 3.12. На Windows команды из [быстрого запуска](README.md#быстрый-запуск) вызывают интерпретатор виртуального окружения напрямую. В примерах ниже `python` означает интерпретатор окружения проекта. В PowerShell можно заменить его на `& .\.venv\Scripts\python.exe`. Если `py -3.12` недоступен, используйте `python -m venv .venv` после проверки, что `python --version` показывает 3.12.

## Linux и macOS

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-verdict.txt
python -X utf8 verdict/tests.py
python -X utf8 verdict/demo_online.py --template Warfarin Aspirin
```

При сбое `tests.py` печатает название проверки и возвращает ненулевой код. Графовые проверки рассчитаны на версию CSV в репозитории. При намеренной замене набора данных сверяйте ожидаемые размеры с новой версией набора.

## Демонстрация верификации

```sh
python -X utf8 verdict/demo_online.py
python -X utf8 verdict/demo_online.py --template Варфарин Ибупрофен
```

Первый вызов запускает два подготовленных ответа. Один относится к наблюдаемой паре, другой — к паре без записи в графе. Второй вызов проверяет сопоставление русских названий и строит ответ по шаблону. В выводе есть выбранный генератор, исходный ответ, карта проверки и итоговое сообщение. Значения и ограничения полей описаны в [архитектуре](docs/ARCHITECTURE.md#проверка-ответа).

### Генерация с LLM

Для пары веществ без флага `--template` CLI пробует локальный Qwen с LoRA, затем работающий сервер Ollama и затем шаблон. При использовании Ollama запустите сервер и загрузите `llama3:8b`. Это имя по умолчанию в [`llm_client.py`](med_assistant/med_assistant/src/llm_client.py). Проверяйте строку `Backend:` в выводе, чтобы знать, какой генератор был выбран.

Чтобы явно запросить Qwen с LoRA, установите зависимости для вывода модели из [руководства по дообучению](med_assistant/med_assistant/finetune/README.md) и выполните:

```sh
python -X utf8 verdict/demo_online.py --real Warfarin Aspirin
```

Файл адаптера хранится по правилу Git LFS. Если в рабочей копии вместо весов находится текстовый указатель, загрузите объект командой `git lfs pull`. При первом запуске локальной модели может потребоваться скачать базовые веса.

## Кэш графа и модели

Репозиторий содержит кэш, достаточный для демо. `requirements-verdict.txt` фиксирует scikit-learn `1.9.0`, записанный в `lp_model.pkl`. При смене версии библиотеки или исходных CSV пересоберите граф и предсказатель связей. Загружайте pickle-файлы из доверенного источника. [Документация scikit-learn о сохранении моделей](https://scikit-learn.org/stable/model_persistence.html).

```sh
python -X utf8 verdict/graph_build.py
python -X utf8 verdict/link_prediction.py
```

Первая команда пишет граф, статистику и профили эффектов в `artifacts/cache/`. Вторая читает их и записывает `lp_model.pkl` и `lp_results.pkl`. Обе команды заменяют соответствующие файлы. При изменении CSV обновляйте их вместе, чтобы модель и граф относились к одному набору.

## Пересчёт экспериментов

```sh
python -X utf8 verdict/pipeline.py --help
python -X utf8 verdict/pipeline.py --fast
python -X utf8 verdict/pipeline.py
```

Для работы выберите один режим. `--fast` уменьшает размеры выборок и объём вычислений. Полный прогон использует параметры эксперимента по умолчанию. Оба режима обновляют `artifacts/cache/`, `artifacts/tables/` и `artifacts/figures/`, поэтому проводите пробный прогон в отдельной рабочей копии, если нужно сохранить результаты статьи. `--skip-lp` переиспользует кэш модели демо. Эксперименты с отложенными рёбрами всё равно обучают модели на рабочих разбиениях.

При сравнении прогонов сохраняйте версию исходных данных, версии Python и библиотек, аргументы запуска и `PYTHONHASHSEED`. Для одинакового порядка обхода хешируемых коллекций можно установить `PYTHONHASHSEED=0` до запуска. В PowerShell используйте `$env:PYTHONHASHSEED = '0'`. Это помогает сравнивать новые запуски между собой, но исходное значение для сохранённых таблиц не зафиксировано.

| Результат | Где искать |
| --- | --- |
| Сравнение верификатора и базового метода | [`verification_summary.csv`](artifacts/tables/verification_summary.csv), [`multiseed_verification.csv`](artifacts/tables/multiseed_verification.csv) |
| Выбор порогов и показатели калибровки | [`operating_points.csv`](artifacts/tables/operating_points.csv), [`calibration.json`](artifacts/tables/calibration.json) |
| Полнота графа и устойчивость результатов | [`ablation.csv`](artifacts/tables/ablation.csv), [`coldstart.csv`](artifacts/tables/coldstart.csv) |
| Разбор ответов и сопоставление названий | [`llm_free_text_eval.csv`](artifacts/tables/llm_free_text_eval.csv), [`ru_linking_ablation.csv`](artifacts/tables/ru_linking_ablation.csv) |

В эксперименте `coldstart.py` режим `label` использует профиль из полного графа как приближение к внешнему описанию препарата. Режим `no_label` позволяет оценить результат без такого профиля. Проверка свободного текста использует подготовленные ответы. Контекст и ограничения сравнения описаны в [аудите](AUDIT_2026-09.md).

## Отчёт и документы

```sh
python -m notebook reports/VERDICT_report.ipynb
```

Ноутбук читает таблицы и рисунки из `artifacts/`. Для пересборки структуры ноутбука выполните `python -X utf8 reports/build_report.py`. Затем выполните ячейки из Jupyter или командой `python -m nbconvert --to notebook --execute --inplace reports/VERDICT_report.ipynb`.

В `paper/` хранятся готовые документы и исходники генераторов. Для `build_article.js` и `build_talk.js` выполните `npm install` в `paper/`, затем запустите нужный файл через Node.js. Первый создаёт черновик `VAK_article_VERDICT_generated.docx`, второй пересобирает `VERDICT_conference_talk.pptx`. Редакция рукописи для ИИПР хранится отдельным файлом [VAK_article_VERDICT_8_IIPR.docx](paper/VAK_article_VERDICT_8_IIPR.docx). Для Python-генераторов руководства и слайдов нужны `python-docx` и `python-pptx` соответственно.

## Приложение с OCR

Для Med Assistant создайте отдельное виртуальное окружение и установите `med_assistant/med_assistant/requirements.txt`. Из корня проекта запустите `python -X utf8 med_assistant/med_assistant/main.py`. Веб-интерфейс доступен по `http://127.0.0.1:7860`. Флаг `--cli` запускает консольный режим, `--prepare` пересобирает индексы. [Документация приложения](med_assistant/med_assistant/README.md).

## Если команда завершилась ошибкой

| Симптом | Что проверить |
| --- | --- |
| `ModuleNotFoundError` | Пакеты установлены тем же интерпретатором, которым запускается скрипт. Проверьте `python -m pip --version`. |
| `UnicodeEncodeError` | Запустите Python с `-X utf8` как в примерах. |
| Отсутствуют `graph.pkl` или `lp_model.pkl` | Выполните команды из раздела [«Кэш графа и модели»](#кэш-графа-и-модели). |
| Ошибка чтения сохранённой модели | Сверьте версию scikit-learn и пересоберите кэш модели в установленном окружении. |
| Название вещества не сопоставилось | Посмотрите вывод сопоставления, попробуйте международное непатентованное наименование. |
| Ошибка импорта `torch` | Проверьте установку PyTorch для выбранной версии Python и платформы. Для проверки ядра доступен `--template`. |
