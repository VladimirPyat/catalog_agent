# Ticket: motherboard `integrated_graphics` (or video-out) attribute

Status: WONTFIX (2026-10-11, user decision after re-check). Re-check of `data/catalog_ready/motherboard.csv` (202 rows): 197 list video outputs (HDMI/DP/VGA/DVI), 0 mention integrated graphics explicitly. The 5 without listed outputs are X299 / X99 (HEDT CPUs have no iGPU anyway) and 3 × Z890 with Thunderbolt USB-C (carries video). A filter that is true for almost every board is useless; integrated graphics is a CPU property and is already covered by `cpu.integrated_graphics` (reliable: 40 true / 22 false, F/KF and AM4 non-G correctly false). No motherboard attribute added.

Original status: DRAFT (2026-10-11) — catalog config + extract + taxonomy. Origin: S4 dataset review (user asked for MB scenarios with integrated GPU).
Consumer: `dev/catalog_build` extract → `data/catalog_ready/motherboard.csv` → taxonomy; agent filters; S4 eval cases.
Run mode: offline extract on existing price-list CSV; no new deps.

## Why

Users ask for boards “with integrated graphics” / for office CPUs with iGPU. The attribute is **missing** from `config/categories/motherboard.yaml` and from the CSV (`wifi` exists but is `agent_filterable: false`; no `integrated_graphics` column).

Spot-check (2026-10-11) of `data/catalog_ready/motherboard.csv` (202 rows):

- ~197/202 names mention **HDMI / DP / VGA / DVI** — video **outputs**, not a reliable “has iGPU” flag (most modern boards list ports even when the CPU may lack graphics).
- Tight wording (`интегр`, `iGPU`, `onboard graphics`, `без видео`, `iG41`) hits **~1** row (legacy Esonic G41).
- So: signal in the price-list text is mostly **ports**, not an explicit iGPU boolean. Need a deliberate extraction rule + product rule (e.g. chipset families, or “no video outs” ⇒ discrete-only), not a blind “HDMI ⇒ integrated_graphics=true”.

## Scope

1. Decide the attribute semantics (recommend one):
   - A) `video_outputs: bool` — any HDMI/DP/VGA/DVI in the name (easy, honest);
   - B) `integrated_graphics: bool` — only when extractable with high precision (may stay sparse);
   - C) both: ports for UX + sparse iGPU when known.
2. Add attribute(s) to `config/categories/motherboard.yaml` with rules; set `agent_filterable` after coverage looks usable.
3. Re-run extract / import / taxonomy for motherboard; report coverage %.
4. Optional S4 eval row once filterable and counts fit results/too_many bands.

## Out of scope

- Scraping external specs databases.
- Changing unrelated categories.

## Acceptance

- Column present in `motherboard.csv` with documented meaning and coverage report.
- Taxonomy + offline filter test on a known anchor row.
- Progress note; no agent prompt change required unless examples mention the new key.
