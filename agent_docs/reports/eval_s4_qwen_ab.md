# Eval S4 — local A/B (qwen × dual/single)

Date: 2026-10-11  
Dataset: `data/eval/work/dataset_v1_work.csv` (draft/work, 54 cases / 62 turns; not frozen)  
Provider: `qwen` · Models: `qwen-plus`, `qwen-flash` · Modes: `dual`, `single`  
Results: `data/eval/results/qwen/<model>/<mode>/v1/`

## 1. Coverage after paced resume

| Run | Cases OK | `run_error` left | case pass |
|---|---|---|---|
| **flash / dual** | **54/54** | — | **42/54 (77.8%)** |
| plus / dual | 52/54 | e026, e052 | 40/52 (76.9%) |
| flash / single | 53/54 | e034 | 34/53 (64.2%) |
| plus / single | 47/54 | 7 cases (below) | 36/47 (76.6%)* |

\* case-pass % for plus/single excludes `run_error` from the denominator — not comparable 1:1 with flash/dual.

### plus/single — попытка добить ошибки

- Добавлен CLI `--inter-case-delay` (`dev/eval/runner.py`).
- Resume с паузой 30 с → ожили **3/10**: e023, e027, e029.
- Второй проход с паузой 45 с → **0/7** новых успехов.

Оставшиеся ошибки plus/single (все с одинаковым корнем):

`e024`, `e025`, `e026`, `e042`, `e043`, `e052`, `e053`

Транспорт: `BadRequestError 400` —  
`The "function.arguments" parameter of the code model must be in JSON format.`  
Агент отдаёт пользователю «Сервис временно недоступен».

Это **не** типичный rate-limit (429). Паузы между кейсами чуть помогли (стохастика / нагрузка), но 7 кейсов стабильно ломают tool-call JSON у `qwen-plus` в режиме `single`. Кластер запросов: motherboard / RAM (в т.ч. multi-turn refine/switch). Клиент ретраит и `APIStatusError` (включая 400) — на free-tier это жжёт квоту впустую.

## 2. Headline metrics (completed cases)

| Metric | flash/dual | plus/dual | flash/single | plus/single |
|---|---|---|---|---|
| status accuracy | 95.2% | 96.7% | 86.9% | 88.7% |
| classifier accuracy | 96.4% | 98.1% | 85.5% | 89.6% |
| filter exact-match | 76.1% | 75.0% | 71.1% | 78.4% |
| retrieval set exact | 91.3% | 90.9% | 86.7% | 94.6% |
| case pass | **77.8%** | 76.9% | **64.2%** | 76.6%* |
| latency p50 (ms) | 3374 | 5748 | 2979 | 4544 |
| mean tokens in/case | ~19.5k | ~16.7k | ~17.2k | ~12.9k |

**Вывод по режимам:** `dual` заметно стабильнее `single` (особенно classifier / multiclass / status). Между `flash` и `plus` в dual разница мала; flash быстрее и без `run_error`. Для baseline удобнее опираться на **flash/dual**.

## 3. Падают во всех 4 прогонах

Ходы, где `turn_pass=false` (или `run_error`) во всех четырёх:

| Case | Group | Суть | Похоже на |
|---|---|---|---|
| **e018** | results | gold `vram:$gte:16`, агент `vram:$eq:16` → **SKU set exact** | gold / scoring form |
| **e023** | results | агент добавляет `platform:AMD` к B650+AM5 → **SKU exact** | gold / избыточный фильтр |
| **e024** | results | то же + price; plus/single = run_error | как e023 |
| **e029** | results | gold `capacity:$gte:1000,$lte:1024`, агент `$eq:1000` → **SKU exact** | gold / scoring |
| **e037** | empty | GT 210 + 16GB: clarify с `$eq:16` вместо `$gte:16`; flash/dual → unsupported | gold + классификация |
| **e040/t2** | refine | на refine теряется `series:Ryzen 5`, остаётся только price | **агент (refine)** |
| **e041/t2** | refine | теряется `gpu_model`, остаётся brand (или сброс категории в plus/single) | **агент (refine)** |
| **e042/t2** | refine | теряются socket/memory_type; set иногда exact | **агент (refine)** |
| **e045/t2** | second_empty | на 2-м ходу остаётся только price, модель пропадает | **агент (state/refine)** |
| **e046/t2** | second_empty | аналогично / статус не clarify | **агент (state/refine)** |

Дополнительно ≥3 режима: **e022** — агент добавляет `integrated_graphics:true` к Core i5 → set не совпадает (возможна ошибка gold или лишний фильтр).

## 4. «SKU верные, фильтр не тот» (filters_ok=false, set_ok=true)

Да — это основной класс tool↔retrieval disagreement. Во всех dual/flash-single прогонах **7** таких ходов; в plus/single **6** (часть кейсов в `run_error`).

Обратного (`filters_ok` + `set_fail`) — **0** во всех четырёх.

Типичные подклассы:

1. **Эквивалентная форма оператора**  
   - `$gte:16` vs `$eq:16` (e018, e037)  
   - `$gte/$lte` band vs `$eq` (e029)  
   На каталоге дают тот же набор SKU → scorer штрафует tool-check, retrieval зелёный.

2. **Избыточный, но совместимый фильтр**  
   - `platform:AMD` при уже заданных AM5 + B650 (e023, e024)  
   Set совпадает, filters exact — нет.

3. **Неполный applied при пустой/clarify выборке**  
   - e045: gold ждёт model+price, агент оставляет только price; count=0 → set «совпал» с пустым ожиданием, но filters_ok=false.

Для fair baseline имеет смысл решить политику:  
(a) ослабить scoring (канон `$gte:X` ≡ `$eq:X` если в данных нет значений &lt; X),  
(b) поправить gold под фактический «разумный» applied,  
(c) оставить как есть и смотреть отдельно tool vs retrieval.

## 5. Реальные дефекты агента (не scoring)

Повторяются во всех режимах:

- **Refine / second turn** (e040, e041, e042, e045, e046): код/промпт теряет часть prior filters или category; это не артефакт датасета.
- **single ≪ dual** на multiclass / classifier (flash/single case pass 64% vs dual 78%).
- **qwen-plus + single + tool loop**: систематический 400 на `function.arguments` на motherboard/RAM — ограничение модели/транспорта в этом режиме, не датасета.

## 6. Рекомендации к обсуждению

1. Зафиксировать baseline на **flash/dual** (полный прогон, лучший баланс).
2. По кластеру e018/e023/e029/e037 — решить: правка gold vs канон скорера vs оба.
3. Открыть/уточнить тикеты на refine memory (e040–e046) — это главный quality gap.
4. plus/single: не тратить квоту на бесконечный resume; либо исключить из A/B до смены модели, либо не ретраить HTTP 400 в `OpenAICompatibleClient` (сейчас `APIStatusError` в `_TRANSIENT`).
5. Freeze датасета — после решений по gold/scoring из п.2.

## 7. Артефакты

- Summaries: `data/eval/results/qwen/<model>/<mode>/v1/summary.md`
- Machine tables: `.../machine.csv` (колонки `filters_ok`, `set_ok`, `turn_pass`, `run_error`)
- Paced logs: `data/tmp/qwen_plus_single_paced.log`, `..._paced2.log`
- Harness tweak: `--inter-case-delay` on `python -m dev.eval run`
