# Seedance Gen — генерация видео (Seedance 2.0 / jimeng)

Прямой движок: Seedance 2.0 (`seedance-2.0-fast/pro`, `jimeng-video-3.0`). Эти скиллы созданы ровно под него.

## Skills (установлены в ~/.claude/skills, триггерятся автоматом)

**Стиль/жанр промтов:** `seedance-cinematic`, `seedance-3d-cgi`, `seedance-cartoon`, `seedance-comic-to-video`, `seedance-fight-scenes`, `seedance-motion-design-ad`, `seedance-ecommerce-ad`, `seedance-anime-action`, `seedance-product-360`, `seedance-music-video`, `seedance-social-hook`, `seedance-brand-story`, `seedance-fashion-lookbook`, `seedance-food-beverage`, `seedance-real-estate`

**Борды/референс-листы:** `seedance-storyboard-to-video` (2-stage pipeline), `seedance-shot-board`, `seedance-camera-board`, `seedance-character-board`, `seedance-object-board`, `seedance-vehicle-board`, `seedance-vfx-board`, `seedance-weapon-board`, `seedance-pose-board`, `seedance-creature-board`

## Применение
- Составляя промт под задачу — сначала определи жанр, подними соответствующий style-скилл, бери из него framework хука/камеры/света/тайминга.
- Для image→video или серии кадров — `seedance-storyboard-to-video` / `seedance-shot-board`.
- `prompt_engine.py:SHOT_CONTRACT_SYSTEM` — РАБОЧИЙ anti-artifact промт (no shimmer/flicker, ≤8s). Не переписывать без явного запроса; скиллы используем как источник идей и шаблонов поверх него.
