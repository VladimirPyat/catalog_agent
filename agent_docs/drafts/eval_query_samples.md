# Eval query samples (Russian PC-hardware selection requests)

Collected: 2026-10-07, via WebSearch/WebFetch only (a handful of individual pages, no crawling, no login).
Purpose: raw material for an eval dataset of realistic user requests to a catalog-agent
(GPU / CPU / motherboard / RAM / SSD-HDD).

Conventions:
- Query texts are Russian, verbatim or trimmed (`[...]` = text cut). Typos, slang and punctuation are kept on purpose.
- Nicknames and author names are omitted everywhere.
- "Source of text": `fetched` = page body read via WebFetch; `snippet` = text seen only in a search-engine result
  (the direct fetch was blocked), so it may be partial.
- Dates: exact if shown on the page; `~YYYY` = inferred; `?` = unknown.
- robots.txt / ToS were **not** explicitly checked for these sites; before any bulk collection check them yourself.

Summary of reachability:

| Source | Status | Samples |
|---|---|---|
| iXBT conference | OK (static HTML) | 3 (2 fetched, 1 snippet fragment) |
| forum.overclockers.ru | OK (static HTML) | 3 (2 fetched, 1 snippet, old) |
| forum.3dnews.ru | NOT accessible (HTTP 500; new domain `forum.3dnews.tech` behind JS anti-bot challenge) | 0 |
| Клуб DNS | NOT accessible directly (HTTP 401); only search snippets | 4 (snippet) |
| Pikabu | NOT accessible directly (anti-bot challenge); only search snippets | 2 (snippet) |
| qna.habr.com | OK (static HTML) | 3 (fetched; 2 of them old) |
| Яндекс Кью | Read-only mode, no questions found via search | 0 |
| VK public communities | Partly OK (single wall posts open without login) | 2 |
| Telegram | NOT accessible (chat content needs joining; web preview shows only header) | 0 |
| Bonus (outside the requested list) | OK | 5 |

---

## 1. iXBT conference (forum.ixbt.com)

**Reachability:** OK. Section «Выбор конфигурации от 600 до 1000 долларов (AMD/Intel)» in «Техническая поддержка»
is server-rendered HTML; thread pages were fetched without problems. The thread header requires
city + shop link + exact budget + purpose — so many posts follow a semi-structured template.

| id | URL | Date | Source of text |
|---|---|---|---|
| ixbt-1 | https://forum.ixbt.com/topic.cgi?id=4:146323:15482#15482 | 2025-11-13 | fetched |
| ixbt-2 | https://forum.ixbt.com/topic.cgi?id=4:146323:15492#15492 | 2025-11-15 | fetched |
| ixbt-3 | https://forum.ixbt.com/topic.cgi?id=4:140155:10016 | ~2025-11 | snippet (fragment) |

**ixbt-1**
> Здравствуйте, друзья! Прошу помощи в сборке сыну для игр на 2k. Бюджет желательно уложить в 100т.р. Магазины: маркетплейсы, сетевики Москва. Есть от прежнего: 1. Kingston KC3000 PCIE4.0 NVMe 1TB 2. DEEPCOOL PK650D 3. Powercase Mistral X4 Mesh 4x120mm CMIXB-F4

Note: full build from scratch for 1440p gaming, 100k RUB, reuses existing SSD + PSU + case (so no SSD/PSU needed), Moscow retailers.

**ixbt-2** (follow-up in the same thread, validation + timing question)
> [...] С вашими советами вырисовывается так: Процессор: CPU Ryzen 5 7600 AM5-14448 Кулер: Thermalright Phantom Spirit 120 [TRPS120]-3099 Материнская плата: MSI PRO B650-A WIFI-13890 ОЗУ: G.Skill Ripjaws S5 [F5-6000J3040F16GX2-RS5K] 32 ГБ-14899 Видеокарта: Powercolor AMD Radeon RX 9070 Reaper [RX9070 16G-A]-59999 Всего: 106335. Что имеет смысл взять уже сейчас, а на что ожидается спад цены и лучше подождать?

Note: user lists a concrete build with prices and asks which parts to buy now vs wait (price-trend question — probably out of scope for a catalog agent; good "refusal/limits" test).

**ixbt-3** (fragment)
> [...] на наш бюджет - хотелось бы без видеокарты и монитора вложиться в 50-70К. Если будет больше, но прямо стоит за них доплатить - готовы рассматривать )) Спасибо и хорошего дня! P.S. Также все еще без видеокарты на своем ПК - 4070Ti PNY exr8 так и не дождался по хорошей цене, а потом она и вовсе пропала из наличия практически везде. Может сейчас что-то есть интереснее? У меня монитор 2К - менять не планирую... 4060/4070 в прошлый раз обсуждали )) Буду признателен и за рекомендацию мне )

Note: new platform without GPU for 50–70k (soft budget), plus separate GPU question for a 1440p monitor; the beginning of the post was not visible in the snippet.

### Parsing notes — iXBT
- Static HTML, no JS needed, WebFetch returns whole page with ~20 posts; quoting is flattened (quoted text appears inline).
- URL pattern `topic.cgi?id=<forum>:<topic>:<message>`; pagination by page links in the header (`...,N|...`); built-in `search.cgi?id=4` exists.
- Best harvest: first post of each user in the «Выбор конфигурации…» threads (parts 5+ AMD, 7+ Intel) and in «Видеосистема», «Системные платы», «Магнитные и SSD накопители» sub-forums for single-part questions.
- Anti-bot: none seen. Page is heavy (big navigation block) — strip it when post-processing.
- Many replies quote DNS/market links and price lists — useful to see real catalog-like part names.

---

## 2. forum.overclockers.ru («Помощь в выборе»)

**Reachability:** OK. phpBB-style pages, fetched without problems. Used the mega-thread
«Ветка выбора компьютера до 80.000 рублей» (f=54, t=244644); sibling threads exist for other budgets and for upgrades.
The first post of this thread contains a 9-point questionnaire (budget, shops/city, what to buy, tasks, overclock, upgrade plans, existing parts, requirements, draft) — users are asked to follow it.

| id | URL | Date | Source of text |
|---|---|---|---|
| overclockers-1 | https://forums.overclockers.ru/viewtopic.php?f=54&start=16880&t=244644 | 2025-12-14 | fetched |
| overclockers-2 | https://forums.overclockers.ru/viewtopic.php?f=54&start=16880&t=244644 | 2025-12-15 | fetched |
| overclockers-3 | https://forums.overclockers.ru/viewtopic.php?f=54&start=560&t=626171 | ~2021 (older) | snippet |

**overclockers-1** (trimmed)
> Здравствуйте! Посоветуйте, пожалуйста, сборку для пк. Данные: 1) Бюджет - 45к (возможно увеличение до 65-70к, если в 45 не уложиться, но хотелось бы уложиться, если это реально) 2) Город - Тюмень. Магазины - без разницы (DNS, Ситилинк, Озон, е2е4 и т.д и т.п), главное, чтобы на новом железе (ибо переживаю, что б/у толком никак не проверить) 3) Что собираюсь брать - только сам компьютер (процессор, материнская плата, видеокарта, охлаждение, оперативная память), SSD планирую на первое время ставить свои старые. Также думал по поводу варианта не брать видеокарту, а вместо этого взять более «крутой» процессор со встроенной видеокартой, чтобы если что, потом отдельно взять карточку [...] 4) Основная задача - в 90% случаев игра в Dota2 на максимальной графике на 2к мониторе (1440p) [...] монитор 27 дюймов и 2к, с частотой кадров 120Гц или выше [...] 5) Разгон не планирую [...] 6) Не планирую обновлять ПК как минимум пол года после сборки [...] 7) Из железа имеются только какие то древние SSD 8) [...] хотелось бы красивую подсветку, остальное - не важное. Главное - бюджетно и без проблем в будущем 9) Наброски по железу отсутствуют, не разбираюсь в нем совсем

Note: long structured request; soft budget 45k→70k, no SSD, iGPU-vs-dGPU question, Dota 2 @1440p/120Hz, RGB wish.

**overclockers-2** (follow-up, narrow compatibility/part question)
> Определился с процессором: Ryzen 5 5600XT Видеокарта: RTX 5060 8gb ОЗУ: DDR4 3200 МГц 16gb Какую материнскую плату под это лучше взять? С лучшим соотношением цена - качество ценой до 13 тысяч

Note: motherboard pick for given CPU (AM4) + DDR4 + GPU, price cap 13k.

**overclockers-3** (upgrade, older thread — pre-RTX-40 era, kept for the "upgrade vs platform change" pattern)
> Помогите определиться. На данный момент обладаю ПК со следующей конфигурацией: AMD Ryzen 5 2600X, ASUS PRIME X370-PRO, Kingston HyperX Predator Black 16GB DDR4 (3200), MSI GeForce GTX 1080 Gaming X 8G. Насобирал под НГ примерно 40к руб. И встал передо мной вопрос о модернизации. А конкретнее 2 варианта: 1. Купить на эти деньги процессор AMD Ryzen 5 3600х (~20к) к нему какую-нибудь мать на чипсете B550 (~12к) ну и на остальное памяти (поскоростнее, не менее 16Gb). Видеокарту оставить туже [...] 2. Все основные потроха оставить как есть, дождаться весны, продать свою видеокарту, добавить 40k и купить новую [...] Люблю поиграть на досуге (RDR2, Cyberpunk_2077) [...] Что посоветуете, уважаемые форумчане. Или же нет особого смысла в таком апгрейде)))

Note: upgrade with existing parts listed; two options (CPU+mobo+RAM vs GPU), 40k budget.

### Parsing notes — Overclockers
- phpBB: static HTML, pagination via `&start=<offset>` (the mega-thread is ~17k+ offset deep, i.e. hundreds of pages); search via `search.php`.
- Several posts came out empty in WebFetch output (probably images/spoilers/quotes lost in conversion) — expect gaps.
- Structured first posts are the easiest to extract (numbered 1)…9)). Original authors' posts are identifiable by the quote «<nick> писал(а):» in replies — strip nicknames.
- Useful sibling threads: build-help threads for other budgets, «Помощь по апгрейду», «Рабочие станции», and per-part sub-forums.
- Anti-bot: none seen.

---

## 3. forum.3dnews.ru

**Reachability:** NOT accessible. `https://forum.3dnews.ru/` → HTTP 500. The forum now lives at `forum.3dnews.tech`
(section «Выбор конфигурации компьютера, модернизация», `forumdisplay.php?f=60`); direct fetch returned a
JS «Checking your browser…» anti-bot page. I did not try to bypass it. A web search found no readable thread bodies.

Samples: none. Leads only (thread titles seen in a cached listing, not queries):
«ПК для игр на AMD Ryzen 7 7800X3D» (2024-01-16), «Совместимость MATREXX 55 c RTX407…» (2024-01-05).

### Parsing notes — 3DNews
- vBulletin-style listing (`forumdisplay.php?f=60`, `showthread.php?t=…`), but protected by a JS browser check → needs a real browser session (manual) or a headless browser; automated scraping looks unreliable.
- Activity in the section appears low (latest visible threads from Jan 2024 in the cached listing), so the yield for 2025–26 is probably small.
- The 3DNews article series «Компьютер месяца» (e.g. https://3dnews.ru/1149440/kompyuter-mesyatsa-oktyabr-2026) is open static HTML and contains editorial build specs («бюджет не превышает 90 000 рублей… новые комплектующие… DNS, Ситилинк…») — not user questions, but a good template for "budget + usage + retailer" phrasing.

---

## 4. Клуб DNS (club.dns-shop.ru)

**Reachability:** NOT accessible directly. WebFetch of `/discussions/...` and `/discussions/` → HTTP 401 Unauthorized
(login/anti-bot gate). Texts below come **only from search-engine snippets**; the snippets had word spaces stripped,
so spaces were restored manually (words unchanged). Relative dates ("8 дней назад") were taken at indexing time, so the year is approximate.

| id | URL | Date | Source of text |
|---|---|---|---|
| dns-1 | https://club.dns-shop.ru/discussions/t-99-videokartyi/597039-5070/ | ~2026 | snippet |
| dns-2 | https://club.dns-shop.ru/discussions/t-99-videokartyi/608060-sborka-pk-tishina-sovmestimost-i-proizvoditelnost/ | ~2026 | snippet (fragments) |
| dns-3 | https://club.dns-shop.ru/discussions/t-325-sborka-computera/594703-sborka-pod-buduschii-apgreid-ramenskoe/ | ~2026 | snippet |
| dns-4 | https://club.dns-shop.ru/discussions/t-99-videokartyi/597039-5070/ (related-thread block) | ~2023 | snippet |

**dns-1** (thread title «5070»; links are dns-shop product pages)
> Привет всем. Какое исполнение 5070 более надежное и холодное. Выбор между вот этими моделями [7 ссылок на dns-shop.ru/product/…]. Какие из них более такие надежные, тихие и не горячие

Note: pick one of several RTX 5070 board-partner models by reliability/noise/temperature; the request is just links.

**dns-2** (fragments of a long post)
> Задача при ограниченном бюджете (~125.000 руб.) собрать тихий насколько это возможно, с совместимыми между собой комплектующими, и производительный ПК. Для гармоничной работы. [...] 7) Блок питания (GOLD) для ПК Corsair RM750e ATX 3.1 (CP-9020295-EU) 750W

Note: whole PC ~125k, constraints "quiet + compatible + performant", numbered list of chosen parts including PSU; target use partly video games, video editing secondary (from a related snippet).

**dns-3** (title «Сборка под будущий апгрейд (Раменское)»)
> Добрый день! Будет ли работать сборка и правильно ли подобраны комплектующие? Диски возьму из сдохшего ноута - М2 на 500Мб и SSD на 1Тб. На этой сборке планируется рисовать в Krita, например, параллельно смотреть фильмы/слушать музыку/созваниваться по видеосвязи. Возможно какие-нибудь простенькие игры, например, Zomboid, Hunt the night или Disco Elisium, если потянет. Что думаете, будет все работать или я что-то упускаю? Или в каких-то моментах я возлагаю слишком большие надежды на эту сборку? Или может, наоборот, недооцениваю её?

Note: build-validation for light creative work/casual games, reuses existing disks (typo «500Мб» kept), city mentioned; build itself was attached as links/config.

**dns-4** (older thread from the "related discussions" block, ~3 years before indexing)
> Какая карта будет в моей связке. Процессор - [ссылка: AMD A8-9600 OEM] Мать - [ссылка: ASRock A320M-HDV R4.0] Что лучше будет GT 1030 - [ссылка] Или [ссылка]

Note: GPU choice for an old low-end AM4 platform; only links; compatibility/bottleneck question.

### Parsing notes — DNS Club
- Direct requests returned 401; the site is JS-heavy with a login/anti-bot gate; only a real logged-in browser session would work (manual).
- URL structure: `/discussions/t-<section id>-<section name>/<thread id>-<slug>/` — sections seen: `t-99-videokartyi`, `t-325-sborka-computera`.
- Most posts are mainly product links (`dns-shop.ru/product/<hash>`); the question text itself is short. For an eval set, such links must be resolved to part names manually.
- No public API found; do not scrape — review manually.

---

## 5. Pikabu (pikabu.ru)

**Reachability:** NOT accessible directly. Both story URLs returned an anti-bot page
(«Checking your browser before accessing pikabu.ru»). Not bypassed. Texts below are **search snippets only**.

| id | URL | Date | Source of text |
|---|---|---|---|
| pikabu-1 | https://pikabu.ru/story/nuzhna_konsultatsiya_sborka_pk_dlya_igr_byudzhet_ne_bolee_100k_9906470 | ? (older story id, ~2022–23) | snippet |
| pikabu-2 | https://pikabu.ru/story/sovet_nuzhen_13831432 | 2026-03-29 | snippet |

**pikabu-1**
> Приветствую, уважаемые пикабушники. Попросили помочь со сборкой ПК для игр. С нуля, всё новое. Бюджет 80-100к. Т.к. в будущем тоже планирую обновляться в том же ценовом сегменте, решил тему изучить немного. Смотрел видео и читал блоги "блохеров", но судя по комментариям многие сборки получались у них кривыми. Решил с этим вопросом обратится к многочисленным пикабушникам) Итак... [далее автор перечисляет комплектующие: i5-12400F, ID-COOLING SE-225-XT, Kingston FURY Beast 2x8 DDR4-3200, Samsung 970 EVO Plus 250 ГБ, ZET GAMING Rare M2 ARGB…]

Note: build review for someone else, 80–100k, new parts; author argues each part («Оставляем»); asks for validation.

**pikabu-2** (contains profanity, kept verbatim as a slang sample)
> Ребзя, заебался я тут разбираться и считать копейки. Прямо прошу ребят которые разбираются в железе. Помогите что брать для сборки игрового пк бюджет 60к. Надо прям лучшее что за эти деньги можно взять. Я в железо не очень

Note: casual/slang tone, whole gaming PC for 60k «the best possible», no other constraints (no resolution, games, existing parts).

### Parsing notes — Pikabu
- Cloudflare-like JS challenge on direct requests → a real browser is required; automated fetch not feasible without bypass (not done).
- Stories are in communities («Сборка ПК» style communities exist; story URL has a slug + numeric id). Comments are paginated and heavily slangy; many posts are videos/ads for build channels, not real questions — filter needed.
- No public API was found/used. Search-engine snippets give only the post's beginning.

---

## 6. qna.habr.com

**Reachability:** OK. Static HTML, full question + all answers/comments readable. Tag «Железо» is curated by a moderator.
Most hardware questions are troubleshooting; build-selection questions are rare and many are old.

| id | URL | Date | Source of text |
|---|---|---|---|
| habr-1 | https://qna.habr.com/q/721053 | ~2021 («более трёх лет назад») | fetched |
| habr-2 | https://qna.habr.com/q/1214406 | ~2022 («более трёх лет назад») | fetched |
| habr-3 | https://qna.habr.com/q/1408124 | 25 янв. (year not shown; ~2026) | fetched |

**habr-1** (upgrade + compatibility)
> Параметры моего компа: материнка ASRock Z68 Extreme 4 gen3, процессор intel-core i7 2600, видеокарта AMD Radeon hp 6900 series. Хотим поменять видеокарту, смотрели по интерфейсу вроде подходит GeForse RTX 2060 super. Что скажете знатоки? Будет ли работать комп нормально после обновления видюхи?

Follow-up from the same author: «Какой блок питания подойдёт?» / «в ТТХ видюхи написано 8pin, то есть нужно будет устанавливать блок питания на 8 pin доп питания?» — GPU↔old board↔PSU connector compatibility; typos («GeForse», «видюхи»).

**habr-2** (build review; the build was an image, not in text)
> Оцените пожалуйста сборку и если желательно что-то изменить, подскажите что. 1000$ +- На базе Intel and Nvidia и компактным корпусом. Монитор 144гц 24" curved FullHD

Note: budget in USD, vendor constraints (Intel + Nvidia), compact case, monitor 144 Hz FHD; build attached as picture (without it the request is under-specified).

**habr-3** (generic, no concrete budget)
> Планирую свою первую самостоятельную сборку ПК. В первую очередь для того, чтобы он тянул современные игры с требовательной графикой. Всю жизнь работал на старом железе, но сам никогда сборку не делал. Как не потратить деньги впустую и не ошибиться с совместимостью? Также непонятно, где сейчас лучше все закупать? Интересует не конкретная сборка от вас под мой запрос, а именно общая информация: на что мне стоит обратить внимание, с чего начать? Будут полезны любые рекомендации.

Note: beginner "how to choose / compatibility" question, explicitly not a concrete build — good example of a request the agent must answer with a method, not a part list.

### Parsing notes — Habr Q&A
- Static server-rendered HTML; each question page is self-contained; tags pages (`/tag/…`) with pagination; question ids are numeric (`/q/<id>`), higher id = newer (1.4M ≈ early 2026).
- Official API not verified; HTML parsing is straightforward, but the share of build-selection questions is small — use the search/tags and filter by keywords (сборка, подскажите, бюджет, видеокарта).
- Answers often cite 3DNews «Компьютер месяца».

---

## 7. Яндекс Кью (yandex.ru/q)

**Reachability:** Effectively not accessible. `https://yandex.ru/q/` shows «Теперь Кью работает в режиме чтения»
(read-only: no new questions). Targeted web searches did not return any `yandex.ru/q/question/…` page about PC selection, so no verbatim samples were collected.

Samples: none.

Auxiliary (NOT Yandex Q, not counted): Yandex "Алиса/Поиск" auto-generated question pages (`ya.ru/neurum/…`) show the style of short search-like queries, e.g.
«Какую материнскую плату лучше выбрать для процессора Intel Core i7-13700KF?» and
«Какую материнскую плату лучше выбрать для процессора Ryzen 9?» (https://ya.ru/neurum/c/tehnologii/q/kakuyu_materinskuyu_platu_luchshe_vybrat_dlya_c4ef1260) —
useful as short single-part queries, but they are templated, not real forum questions.

### Parsing notes — Yandex Q
- Service is read-only; archive may exist but search engines surface little of it; recent (2023–2026) build questions are unlikely to exist at all.
- Not worth effort compared with VK/forums.

---

## 8. Public VK / Telegram communities

### VK
**Reachability:** Partly OK. Individual public wall posts (`vk.com/wall-<group>_<post>`) opened without login via WebFetch (post + comments).
A wall listing / group pages need JS/login for pagination (not tried further). Community seen: a public «сборка ПК» group (id 118345859). Another public group with help-in-choosing topic: `vk.com/club60424763` (page opens; mostly polls/news).

| id | URL | Date | Source of text |
|---|---|---|---|
| vk-1 | https://vk.com/wall-118345859_4782833 | 12 Jun (~2026) | fetched |
| vk-2 | https://vk.com/wall-118345859_4789080 | ~2026 | snippet |

**vk-1**
> Добрый вечер, парни не очень разбираюсь в пк, посоветуйте сборку до 120к на райзоне приоритет, ну и на интеле тоже можете написать, чтобы и игры отлично шли и поработать тоже можно было, заранее благодарен кто поможет

Note: whole PC ≤120k, AMD preferred but Intel also welcome, mixed gaming + work; no punctuation, slang («райзон»).

**vk-2**
> Всех приветствую. Хочу собрать пк под 2к гейминг на ультрах в современные игры. Собираться буду на ddr 4, ибо не готов платить за ddr 5 память. Можете подсказать, какие лучше взять комплектующие, особенно оперативку

Note: 1440p ultra gaming, DDR4 mandated by user, no budget given, extra focus on RAM.

### Telegram
**Reachability:** NOT accessible for message content. Public chat `t.me/pcsborka` («Сборка ПК чат», ~4.1k members) and `t.me/s/pcsborka` show only the chat header
(name, member count, rules) — messages in a chat are not visible without joining. Channels such as `t.me/Inter_PC`, `t.me/pcstonks` are
admin-run channels (ads/build showcases), not user questions; not fetched further. No samples.

### Parsing notes — VK / Telegram
- VK: single posts are static enough for WebFetch (author names in text → must be stripped); comments contain a lot of profanity and off-topic argument (e.g. "ask ChatGPT"). Posts in groups are often moderated suggestions with "Последние записи" side blocks — noise in the text.
- VK API `wall.get` needs an access token (not used); wall pagination in a browser is infinite scroll.
- Telegram: `t.me/s/<channel>` works for public *channels* (post feed, `?before=<id>` pagination) but not for chats; user questions live in chats/discussion groups → needs a user account (manual or Telethon with consent/ToS review).

---

## 9. Bonus: sources outside the requested list (for use-case variety, esp. work/rendering)

These were found while searching and are readable without login (search snippets or fetched).

| id | URL | Date | Source of text |
|---|---|---|---|
| bonus-tehnari-1 | https://tehnari.ru/threads/sborka-igrovogo-pk-v-byudzhete-80k-rublei.276528/ | 2025-11-30 | fetched via search |
| bonus-3ddd-1 | https://3ddd.ru/forum/thread/show/ochen_srochno_nuzhna_pomoshch_sobiraiu_komp_podkhodit_li_on_pod_3d_vizualizatsiiu | 2025-10-13 | snippet |
| bonus-3ddd-2 | https://3ddd.ru/forum/thread/show/pomoshch-v-sborke-pervogo-kompiutera-pod-3d-montazh | 2025-11-29 | snippet |
| bonus-cyberforum-1 | https://www.cyberforum.ru/config-game-pc/thread3221179.html | ? (~2024) | snippet |
| bonus-pomogli-1 | https://pomogli.ru/question/chto-luchshe-obnovit-videokartu-ili-protsessor/ | ? (2025–26) | snippet |

**bonus-tehnari-1**
> Всем привет. Можно ли собрать игровой ПК в бюджете 80 000 рублей в конце 2025. Реально или только офисная печатная машинка? Монитор у меня от сестры остался Xiaomi 2K Monitor A27Qi. Подбираю под него. Если б себе сейчас покупали с таким бюджетом, какую сборку взяли бы? Корпус тоже нужен.

Note: 80k gaming PC with known 1440p monitor, case needed.

**bonus-3ddd-1** (rendering, compatibility/adequacy of a given build)
> Добрый вечер, подскажите, пожалуйста. Мне собирают компьютер, бюджет -150-160 тыс руб. Предложили следующие комплектующие. Достаточно ли этой мощности для сложных сцен и детальных рендеров интерьеров и экстерьеров, включая не только скверы, здания, но и градостроительные проекты? Процессор AMD Ryzen 9 9900X OEM [...] MSI GeForce RTX 3060 VENTUS 2X OC (LHR) [...] Оперативная память Kingston FURY Beast Black [KF556C40BBK2-64] 64 ГБ [...] 2000 ГБ M.2 NVMe накопитель ADATA LEGEND 960 MAX [...] Материнская плата MSI B850 GAMING PLUS WIFI [...] буду очень благодарна. Я не очень еще разбираюсь в этой теме ( какой лучше комп), мне подбирал компьютерщик

Note: 3D visualisation workload, 150–160k, full list with exact catalog names; asks "is it enough".

**bonus-3ddd-2** (work: 3D + video + AI)
> Всем привет! Сижу на форуме "железо" уже несколько месяцев. И чем больше погружаюсь, тем больше знаю, что ничего не знаю. Я хочу собрать свой первый ПК с бюджетом 250+-50 тысяч рублей. Мои задачи: 3ds max, Blender, Twinmotion, Revit, Photoshop, After Effects, работа с ИИ в перспективе. Мне нужна полная оптимальная сборка с учетом оптимальной заложенной производительности на перспективу. [...] По корпусу есть предпочтение лишь по цвету: желательно белый, но это скорее как задача со звездочкой.

Note: workstation, 250k ±50k, many named applications, future-proofing, white-case preference.

**bonus-cyberforum-1** (gift, low budget for 1440p)
> добрый день, хочу зятю подарить пк для игр, бюджет 80 т.р без монитора, будет монитор 2к. Понимаю, что бедноват ценник, но хотя бы игры до 22 года осилит? Помогите составить сборку, - интел, амд не принципиально, главное максимально возможные х-ки.

Note: 80k, no monitor in budget, 1440p monitor, "games up to 2022", vendor-agnostic, "max specs".

**bonus-pomogli-1** (single-part upgrade, existing parts)
> i5-10400F, GTX 1660 Super, 16 GB DDR4 3200, SSD 500 GB [...] Бюджет около 30-35к. Что лучше обновить видеокарту или процессор? Понимаю что в идеале оба, но денег на все сразу нет.

Note: upgrade choice (CPU vs GPU) with fully listed existing config and a hard budget.

---

## Parsing notes — overall recommendations

- Easiest and richest (static HTML, no anti-bot): **iXBT**, **Overclockers**, **Habr Q&A**, single **VK** wall posts, plus non-listed **3ddd / Tehnari / Cyberforum**.
- Blocked for automation (manual browser only, do not bypass): **DNS Club** (401), **Pikabu** (JS challenge), **3DNews forum** (500 / JS challenge), **Telegram chats** (membership).
- Dead end: **Yandex Q** (read-only).
- Typical shapes seen across sources (useful for labeling the eval set):
  1. whole PC from scratch with total budget and monitor resolution (most common);
  2. «оцените мою сборку» with a part list (agent must check compatibility / balance);
  3. single-part pick for a given platform (e.g. motherboard for Ryzen 5 5600XT + DDR4, ≤13k);
  4. upgrade of one component with existing parts listed (CPU vs GPU; add RAM; SSD);
  5. beginner "how to choose" with no numbers;
  6. product-link-only questions (DNS Club) — need link→part resolution;
  7. non-gaming workloads: 3D rendering/video/AI (RAM and CPU emphasis), light creative work with reuse of old disks;
  8. out-of-scope bait: price-trend forecasts, used-market advice, "ask ChatGPT" noise.
- Features worth noting for the target catalog (mid-2020s RU retailer): prices in RUB with "к"/"т.р." shorthand, "2к" = 1440p, "ДДР4/ддр5", "райзон", «видюха», typos in model names (GeForse, Elisium), mixed Latin/Cyrillic part names, users' DNS configurator links (`dns-shop.ru/conf/…`).
- Dates: most truly recent items are Oct 2025 – Jun 2026; Habr/Overclockers-3/Pikabu-1/DNS-4 are older fall-backs.
- Before any larger collection, check each site's robots.txt and terms (not done here), keep rate low, and strip nicknames.

---

## S4 research (2026-10-11, @Planner, WebSearch only)

### Gap in the samples above

Of the 22 samples, ~17 are whole builds, build reviews, upgrades or beginner questions → useful only for `multiclass_unsupported` / `out_of_scope` cases. Single-part requests that our agent can actually search: overclockers-2 (motherboard for Ryzen 5 5600XT + DDR4, ≤ 13k), dns-4 (GT 1030), vk-2 (DDR4 RAM focus), dns-1 (pick among RTX 5070 boards). Missing: short spec-style search queries, price-capped single-part queries, refine dialogues.

### Russian single-part leads (titles / snippets)

| id | URL | Date | Text (verbatim / trimmed) | Maps to |
|---|---|---|---|---|
| cyber-mb-1 | https://www.cyberforum.ru/config-game-pc/thread3158094.html | 2024-03-07 | «Посоветуйте плату на b650 под 7600 райзен» | motherboard: chipset B650, socket AM5 |
| aisearch-mb-1 | https://aisearch.ru/shared/answer/kakuyu-materinskuyu-platu-do-15000-rublei-vybrat-dlya-ryzen-57600x_3798066_pubcache | ? | «Какую материнскую плату до 15000 рублей выбрать для ryzen 5.7600x, ддр5» | motherboard: AM5, DDR5, price ≤ 15000 (typo «5.7600x» kept) |
| ocl-ram-1 | https://forums.overclockers.ru/viewtopic.php?p=12530538 | ? | thread «Выбор оперативной памяти DDR-4» (kits 2x8 / 2x16, 3200 CL16) | ram: DDR4, 3200, modules 2 |
| dtf-ram-1 | https://dtf.ru/ask/1719043-operativnaya-pamyat-4h8-ili-2h16-resheno | ? | «Оперативная память 4х8 или 2х16» (expand to 32 GB, 3200 MHz) | ram: capacity 32, modules 2, DDR4 |
| cyber-ram-1 | https://www.cyberforum.ru/memory/thread3010924.html | 2022-07-30 | «Какую к оставшейся рабочей докупить память… DDR4-3200 16384MB (Kit of 2x8192)» | ram: DDR4 3200 kit 2x8 |
| ocl-gpu-1 | https://overclockers.ru/blog/Zystax/amp/261058/ | 2026 | «Какую видеокарту выбрать… когда GeForce RTX 5060 стоит уже 40000 рублей» | gpu: price ≤ 40000, RTX 5060 vs RX 9060 XT (RX 9060 XT absent in our catalog → empty case) |
| reddit-am5-1 | https://www.reddit.com/r/RuPC/comments/1vffaw9/ | 2026 | «Сборка на АМ5 в 2026» (B650M, DDR5-6000 32 ГБ) | multiclass; fragments → ram DDR5 32 GB |

### Open datasets (phrasing patterns, not imported)

| Dataset | Licence | What it gives us |
|---|---|---|
| Amazon Shopping Queries (ESCI), https://github.com/amazon-science/esci-data | Apache-2.0 | real short shopping queries (EN/ES/JA) incl. electronics: spec-style queries ("rtx 3060 12gb", "ddr4 16gb 3200") → translate to Russian spec queries |
| WebShop, https://github.com/princeton-nlp/webshop | MIT | crowd instructions "attribute + price lower than X" → price-capped filter queries |
| ShoppingBench, https://github.com/kejunxiao/ShoppingBench | see repo | tool-calling shopping agent tasks with budget constraints → multi-constraint patterns |
| Russian e-commerce queries | — | no open hardware-query dataset found: fkrasnov2/SBE is a model (no data), WB query base is paid, Ozon collector is a scraper — not used |

Parquet files of ESCI are large; not downloaded (would need user ✅). Patterns are adapted by hand; Russian slang («видюха», «мать», «оператива», «ссдшник», «райзен») checked by the user at review.
