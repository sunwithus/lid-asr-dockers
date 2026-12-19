================================================================
  Shield LID API — facebook/mms-lid-126 (ONNX Runtime)
================================================================

[BACKEND]
  ONNX Runtime (Dockerfile.onnx) — mms-lid-shield-onnx:local
  Порты: 8011 (FP32, переменная PORT) / 8012 (FP16, run_container_onnx_fp16.cmd)
  Модели: models\mms-lid-126-onnx\ или models\mms-lid-126-onnx-fp16\

[МОДЕЛИ]
  models\mms-lid-126-onnx\        ← scripts\export_onnx_model.cmd (FP32 ~3.6 GB)
  models\mms-lid-126-onnx-fp16\   ← scripts\export_onnx_model_fp16.cmd (FP16 ~1.8 GB)

[СБОРКА]
  scripts\build_image_onnx_online.cmd   # онлайн сборка ONNX
  scripts\build_image_onnx.cmd          # офлайн (с локальными whl/архивами в контексте)
  scripts\export_image_onnx.cmd         # сохранить .tar
  scripts\import_offline.cmd            # загрузить .tar офлайн

[ЭКСПОРТ МОДЕЛИ]
  scripts\export_onnx_model.cmd         # FP32 из torch
  scripts\export_onnx_model_fp16.cmd    # FP16 из FP32
  scripts\convert_onnx_model_fp16.cmd   # прямой конверт FP16
  scripts\consolidate_onnx_model.cmd    # собрать модель после разбиения

[ЗАПУСК]
  scripts\run_container_onnx.cmd        # :8011 ONNX FP32
  scripts\run_container_onnx_fp16.cmd       # :8012 ONNX FP16 CUDA
  scripts\run_container_onnx_fp16_cpu.cmd   # :8012 ONNX FP16 CPU (аварийно, медленно)

[ПРОЧЕЕ]
  scripts\compare_onnx_fp32_fp16.py / benchmark_torch_onnx.py — сравнение качества/скорости

Контракт: D:\_Install\_Api-shield-asr\SHIELD-LID-API.md

[АУДИТ 2026-11-17 — РЕКОМЕНДОВАН КАК ОСНОВНОЙ LID]
  Тест на 12 сэмплах (ru/kk/ky/uz×7 вкл. телефонный 8 кГц G.711/tg/кантонский),
  fp16 ONNX, RTX 3070 Laptop: 12/12 верно.
    - ky ✓ 0.9999 (у FireRedLID киргизского нет в словаре — даёт kk);
    - кантонский разговор ✓ -> yue 0.9999 (FireRedLID ошибся -> vi);
    - uz на телефонной симуляции ✓ 0.9999;
    - скорость: 0.07-0.2 с на файл (первый запрос ~1.3 с — прогрев).
  Покрытие: все 16 языков нашей маршрутизации (ru/uk/be/en/kk/ky/uz/tg/
  zh/yue/ko/ja/th/vi/id/hi) — у MMS-LID-126 есть все, включая ky/tg.
  Ресурсы: fp16 ~1.9 ГБ диск, ~2 ГБ VRAM, RAM при загрузке ~3 ГБ
  (против FireRedLID 3.55 ГБ / ~3 ГБ / ~7 ГБ пик RAM).
  Вывод: оставить lid-mms :8012 основным определителем языка;
  FireRedLID (langid-firered2-install) — опционально второй opinion.
  Квантованный int8-вариант (Xenova/mms-lid-126, ~970 МБ) существует,
  но при приоритете качества не рекомендуется: fp16 уже лёгкий и быстрый,
  int8 на CUDA EP выигрыша по скорости почти не даёт, риск потери точности.
