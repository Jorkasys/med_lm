"""
Пошаговая диагностика окружения для дообучения.
Запускать ПЕРЕД train_qlora.py, если обучение «молча» падает.

Запуск:
    python finetune/diagnose.py

Каждый шаг печатается СРАЗУ (flush=True), поэтому видно, на каком именно
этапе процесс останавливается, даже если дальше он тихо умирает.
"""
import os
import sys

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
os.environ.setdefault("TF_ENABLE_ONEDNN_OPTS", "0")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

def step(msg):
    print(msg, flush=True)

step("=" * 60)
step("ШАГ 0: Python и платформа")
step(f"  Python: {sys.version}")
step(f"  Platform: {sys.platform}")

step("\nШАГ 1: импорт torch")
try:
    import torch
    step(f"  torch {torch.__version__}")
    step(f"  CUDA доступен: {torch.cuda.is_available()}")
    if torch.cuda.is_available():
        step(f"  GPU: {torch.cuda.get_device_name(0)}")
        props = torch.cuda.get_device_properties(0)
        step(f"  VRAM всего: {props.total_memory / 1e9:.2f} ГБ")
        free, total = torch.cuda.mem_get_info()
        step(f"  VRAM свободно сейчас: {free / 1e9:.2f} ГБ из {total / 1e9:.2f} ГБ")
        step(f"  CUDA версия (сборка torch): {torch.version.cuda}")
    else:
        step("  [СТОП] CUDA недоступна — обучение невозможно.")
        step("  Установите torch с CUDA: см. finetune/README.md")
        sys.exit(1)
except Exception as e:
    step(f"  [ОШИБКА] не удалось импортировать torch: {e}")
    sys.exit(1)

step("\nШАГ 2: системная RAM")
try:
    import psutil
    vm = psutil.virtual_memory()
    step(f"  RAM всего: {vm.total / 1e9:.1f} ГБ, свободно: {vm.available / 1e9:.1f} ГБ")
    if vm.available < 16e9:
        step("  [ВНИМАНИЕ] Меньше 16 ГБ свободной RAM. Загрузка и квантизация")
        step("  8B-модели требует МНОГО оперативной памяти (не только VRAM!).")
        step("  Это частая причина тихого вылета процесса на этапе загрузки.")
except ImportError:
    step("  psutil не установлен (pip install psutil) — пропускаю проверку RAM.")
    step("  ВАЖНО: для загрузки 8B-модели нужно ~16+ ГБ свободной RAM.")

step("\nШАГ 3: импорт библиотек обучения")
for lib in ["transformers", "peft", "bitsandbytes", "trl", "datasets", "accelerate"]:
    try:
        mod = __import__(lib)
        ver = getattr(mod, "__version__", "?")
        step(f"  OK {lib} {ver}")
    except Exception as e:
        step(f"  [ОШИБКА] {lib}: {e}")

step("\nШАГ 4: проверка bitsandbytes 4-bit (КРИТИЧНО для QLoRA)")
step("  Если процесс умрёт здесь с кодом 0xC0000005 — bitsandbytes")
step("  не работает на этой системе. Решение — режим без квантизации,")
step("  см. train_qlora.py --no-quant (ниже в выводе будет инструкция).")
try:
    import bitsandbytes as bnb
    step(f"  bitsandbytes {bnb.__version__}", )
    import torch
    # Реальный тест 4-битного линейного слоя — именно он крашится при 0xC0000005
    from bitsandbytes.nn import Linear4bit
    layer = Linear4bit(64, 64, bias=False).cuda()
    x = torch.randn(2, 64, dtype=torch.float16).cuda()
    _ = layer(x)
    step("  OK: 4-битный слой отработал. bitsandbytes исправен.")
    del layer, x
    torch.cuda.empty_cache()
except Exception as e:
    step(f"  [ОШИБКА] bitsandbytes 4-bit: {e}")
    step("  Используйте обучение БЕЗ квантизации: см. инструкцию в конце.")

step("\nШАГ 5: проверка датасета")
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
for name in ["train.jsonl", "val.jsonl"]:
    p = ROOT / "finetune" / "dataset" / name
    if p.exists():
        n = sum(1 for _ in open(p, encoding="utf-8"))
        step(f"  OK {name}: {n} строк")
    else:
        step(f"  [ОШИБКА] нет файла {p}")

step("\nШАГ 6: пробная загрузка ТОКЕНИЗАТОРА (быстро, без весов)")
try:
    from transformers import AutoTokenizer
    model_id = "Qwen/Qwen2.5-3B-Instruct"
    step(f"  Загружаю токенизатор {model_id}...")
    tok = AutoTokenizer.from_pretrained(model_id)
    step(f"  OK токенизатор загружен (vocab={tok.vocab_size})")
except Exception as e:
    step(f"  [ОШИБКА] токенизатор: {e}")
    step("  Возможно, нет интернета или не пройден huggingface-cli login.")

step("\n" + "=" * 60)
step("Диагностика завершена.")
step("")
step("Если процесс умер на ШАГЕ 4 (код 0xC0000005) — проблема в bitsandbytes.")
step("РЕШЕНИЕ: обучение без квантизации на модели 3B:")
step("  python finetune/train_qlora.py --model Qwen/Qwen2.5-3B-Instruct --no-quant")
step("")
step("Если все шаги OK — обучение должно пойти. Для надёжности на 8 ГБ:")
step("  python finetune/train_qlora.py --model Qwen/Qwen2.5-3B-Instruct --no-quant")
