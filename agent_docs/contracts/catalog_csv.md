# Contract: catalog_csv

Status: DRAFT (Architect v3)

- Purpose: stable hand-off from a price list to the rest of the pipeline; attribute extraction can be re-run without the price list.
- Input: price-list file + layout profile (`config/price_lists/<profile>.yaml`).
- Output: `data/catalog_ready/<category>.csv`, UTF-8, header row, one file per category slug, rows sorted by `source_id`. Candidate fields: `source`, `source_id`, `price_list_date`, `category`, `section_path`, `name_raw`, `name`, `model_code`, `price`, `availability`, `warranty_months`.
- Errors: unmapped section / row without a clear price → not written, listed in the prep report with a reason.
- Success check: per-section counts = price list; re-run is byte-identical.
- Open points (S0): final column list; availability values; drop rules.
