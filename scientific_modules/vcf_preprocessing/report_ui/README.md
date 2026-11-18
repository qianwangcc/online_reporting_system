# Result display for this module (optional)

**Owner:** a different person from the pipeline author is fine (see `module.yaml → report_ui`).

## How it links to the portal

1. Pipeline finishes and writes `output/manifest.json`.
2. Bridge publishes every artifact with `display: true` (and optionally intermediates when enabled).
3. Portal job page lists those artifacts by `id` / `label`.
4. Default viewer: HTML iframe + PDF download (already in the portal).
5. If this module needs a custom view (tables, plots, step list), add notes or assets here and ask the frontend lead to register a fragment keyed by `service_code`.

## Do

- Document which `manifest` artifact ids the custom UI needs.
- Keep mockups or static HTML samples in this folder for review.
- Prefer reading published artifact URLs from the portal API—do not scrape `work/`.

## Do not

- Call the scientific entrypoint from the browser.
- Bypass `task_id` (= job id) when deep-linking.
- Assume every intermediate is visible; honor `display` in the manifest / `module.yaml`.
