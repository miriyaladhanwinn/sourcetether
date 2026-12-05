# Contributing

1. Run `python3 -m unittest discover -s tests -v`.
2. Run `python3 -m src.sourcetether --require-snippets` at the root.
3. For a behavior change, add a reproducible test with a synthetic fixture, so CI runs offline.
4. Keep runtime dependencies at zero and preserve the read-only contract.

For a bug report, include Python version, the smallest Markdown and source example that reproduces the issue, and expected output. Redact secrets and private source. Please ask before expanding the supported Markdown dialect or adding automatic rewrites.
