# Ticket: chat UI layout polish (clear button, facet buttons, price-list article on cards)

Status: DRAFT (2026-10-13) — future, UI only (no agent / API contract logic change). Origin: user HITL after fix_008.

## 1. «Очистить диалог» button

- Remove the button from the header (`chat.html` block `header_actions` → `components/new_dialog.html`).
- Keep the one under the input, but place it on the same row as «Отправить», aligned right («Отправить» left, «Очистить» right). It stays a separate POST form (`/session/reset`) — must not submit the chat form or the `remove_filter` toggles; without JS works as now.
- Files: `src/web/templates/pages/chat.html`, `components/new_dialog.html`, `src/web/static/css/chat.css`.

## 2. Clarify facet buttons

- Facet value buttons (`components/clarify_buttons.html`) half as wide as now, laid out in **two rows** (grid / flex-wrap; long values truncated with ellipsis + full text in `title`).
- Behaviour unchanged: JS appends `Label: value` into the textarea; without JS — submit buttons.
- Files: `components/clarify_buttons.html`, `chat.css`.

## 3. Price-list article instead of the internal DB id on cards

- Product cards show the article from the price list (`source_id`, 6 digits with leading zeros, e.g. `068336` from `<068336>`) instead of `id {{ card.id }}` (internal DB id).
- Data is already there: `catalog.cards` supports `source_id` via `config/cards.yaml` → `defaults.fields` (add `source_id`); template `components/product_cards.html` renders «Арт. 068336». Placeholder cards (fix_005: `not_found` / `unavailable`) have no `source_id` — keep a neutral text there (no internal id shown to the user if possible).
- Results table (`pages/results.html`): replace the `id` column with «Артикул» as well (snapshot rows need `source_id`: `rows_from_cards` in `src/api/chat_view.py`).
- Internal `id` stays in JSON API / traces (agent and eval use it); only the user-visible text changes. Update `agent_docs/contracts/chat_api.md` (card / snapshot row fields) if `source_id` becomes part of the response.

## 4. Input label

- Label above the textarea: «Сообщение» → «Какие комплектующие ищем?» (`chat.html`, `<label class="chat-form__label" for="chat-text">`). Keep it a real `<label for>` (a11y).

## Tests

`tests/web`: header has no clear button; the clear form is in the input row; facet markup unchanged in behaviour; cards and results table show `source_id`, not `id N`; placeholders render without crash; input label text is «Какие комплектующие ищем?».
