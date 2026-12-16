# Vendored files

| File | What | Version | Licence | Source | Check |
|---|---|---|---|---|---|
| `htmx.min.js` | htmx | 2.0.11 | Zero-Clause BSD (0BSD), text in `htmx.LICENSE` | npm package `htmx.org`, `dist/htmx.min.js` from https://registry.npmjs.org/htmx.org/-/htmx.org-2.0.11.tgz (downloaded 2026-12-16) | tarball integrity `sha512-Thx/WtpeOQqSrqBCw/A1cwGJGg4UrVa3+sW0GmrM3p4gJgO89ecH4qtbnyzDDWFvBTqjnIMCgELTNt636dtamA==` matched the registry's; file SHA-256 `d6fdc75f204e6bdefa99b69bf1e6d4ac69b8a364f77929f45c13476b4000f717` |

No CDN: the page loads only `/static/htmx.min.js` (ADR-151, CSP `script-src 'self'`).
Re-check the file: `shasum -a 256 web/static/htmx.min.js`.
