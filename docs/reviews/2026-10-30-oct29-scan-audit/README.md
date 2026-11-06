# Oct 29 Scan Audit (2026-10-30)

- Published page (private until shared from the page's Share menu): https://claude.ai/artifact/3fezSxcmTgtBq9pkQYCbHm
- Local copy: `index.html` (self-contained; open in a browser)
- Plain text of the findings: `REPORT-TEXT.md`
- Since v7 (2026-10-30), `index.html` is the outsider overview built by
  `analysis/oct29/build_overview.py` (template `overview_template.py`; inputs in out/: audit.json,
  catchup_uncertainty.json, morph_layers.json, same_spot_xy.json, line_profile.json).
  `build_report.py` built v1-v6 (the technical audit) and would overwrite it: do not rerun it here.
- Original technical build: `software/pc/qtpanda/analysis/oct29/build_report.py` from `out/audit.json`, which
  `scan_audit.py` writes (outputs are gitignored; rerun both to regenerate). Follow-up checks:
  `audit_events.py` (long lines, lost lines, CFG at RUN), `show_audit.py` (prints the results).
