# Junior's Locks v0.21.24: a tidier top bar

Date: 2026-12-21.

## What changed
- The top right now holds just **Data**, **Model performance** and the Dark mode button (it had five links before).
- **Data** has two sub-tabs: **Data status** (the default) and **Reference data**.
- **Model performance** sub-tabs: **Performance**, **Pick tracker**, **Models**, **Player history**. The Pick tracker moved here because it shows how the picks did.
- Old bookmarks still work: `#/tracker` opens Model performance · Pick tracker, `#/references` opens Data · Reference data, and `#/data` opens Data status. Links inside pages to tracker.html, references.html and overview.html land on the same sub-tabs.

## Verification
- `python -m pytest tests`: all pass, including two new shell tests for the top bar layout and the old links.
- Served the site with serve.command and loaded it in headless Chrome (desktop, phone width, light and dark): every top bar and sub-tab click, every old hash and in-page link opened the right page with the right tab highlighted. No page script errors. The only console errors were ESPN being blocked in the cloud and data files that are made by the local refresh scripts.
