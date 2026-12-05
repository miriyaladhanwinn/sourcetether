# SourceTether

**Catch stale Markdown examples before merging a pull request.** Pin an existing fenced code block to a file, a named region, or a line range. SourceTether checks that the displayed example still matches the implementation. It does not rewrite files or execute the snippets.

- **Keep your Markdown:** annotations are HTML comments, so the snippets render normally on GitHub.
- **Adopt one page at a time:** unannotated examples are skipped.
- **Run offline:** Python 3.10+, with zero runtime dependencies or AI credentials.
- **Audit the result:** machine-readable JSON, opt-in unified diffs, and a nonzero exit on drift.

## Try it

From a checkout, run this without installing anything:

```sh
python3 -m src.sourcetether --require-snippets
python3 -m unittest discover -s tests -v
```

On Windows, use `py -3` in place of `python3`. If installed from the checkout using `python3 -m pip install .`, the ordinary entry point is `sourcetether`.

## Annotate a snippet

Put a directive immediately before an existing fenced block. The next example is live: the checker validates this README against the sample implementation.

<!-- sourcetether: {"file":"examples/greetings.py","region":"greeting"} -->
```python
def greeting(name: str) -> str:
    return f"Hello, {name}!"
```

The named region is delimited by single-line `# tether:start greeting` and `# tether:end greeting` comments in the source. The markers are not included. The same markers work with common comment prefixes such as `//` and `--`.

To pin lines 4 through 7, use the following comment with your own filename:

```text
<!-- sourcetether: {"file":"some/file.py","lines":[4,7],"dedent":true} -->
```

Omit both `region` and `lines` to compare the entire file. Spaces at the end of lines and newline encoding are normalized. Set `dedent` to normalize common leading indentation. Paths are repository-relative; files outside the root and symlinks are not read.

## CI and review

The included [CI workflow](.github/workflows/check.yml) runs the tests and checks the project's documented example. Call the CLI with `README.md docs/setup.md` to check only specific Markdown files, or pass `--json` for automation. `--diff` includes snippet contents; leave it off for logs that should only show locations and error summaries.

SourceTether checks agreement with the source you chose. It does not prove that the source is correct, that the snippet runs, or that a CI contributor picked the right source. Its focused Markdown parser recognizes top-level backtick and tilde fences, rather than nested list or blockquote fences.

## License

MIT. See [LICENSE](LICENSE). Contributions are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md).
