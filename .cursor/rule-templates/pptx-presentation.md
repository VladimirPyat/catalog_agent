---
description: PPTX deck paths + etalon; follow skill pptx-slide-editing for workflow
globs: data/presentation/**/*.{pptx,py,png,md}
alwaysApply: false
---

# PPTX PRESENTATION

**Role:** Agent editing Track 3 / project PPTX decks.

**Context:** Personal skill `pptx-slide-editing` for edit/preview loop. Outline is READ reference.

**Instruction:**
1. Follow skill `pptx-slide-editing` (python-pptx, temp PDF, Markdown preview).
2. Deck: `data/presentation/robozone_deck.pptx`. Outline: `manuals/presentation.md` (do not invent conflicting claims).
3. Style etalon: `data/presentation/style_reference/slide03_etalon.pptx` (+ `.png` frame). Previews: `data/presentation/previews/`.
4. Etalon metrics: slide 13.333"×7.500"; title ≈46pt bold white; card title ≈22pt; body ≈17–20pt; cards dark blue + light blue border; green accent only for “good path”.

**Constraints:**
1. Do not overwrite an open `robozone_deck.pdf` — use temp preview export.
2. Prune this pack via `/prune-domain-rules` if the project has no PPTX track.
