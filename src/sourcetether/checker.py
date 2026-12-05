"""Read-only Markdown example validation, with no runtime dependencies."""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
import textwrap
from dataclasses import asdict, dataclass
from pathlib import Path, PureWindowsPath

MAX_BYTES = 1024 * 1024
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
DIRECTIVE = re.compile(r"^\s*<!--\s*sourcetether\s*:\s*(.*?)\s*-->\s*$")
DIRECTIVE_START = re.compile(r"^\s*<!--\s*sourcetether\b")
MARKER = re.compile(r"^\s*(?:\#|//|--|;|/\*|<!--)\s+tether:(start|end)\s+([\w.-]+)\s*(?:\*/|-->)?\s*$")
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "dist", "build", "__pycache__"}


@dataclass(frozen=True)
class Finding:
    file: str
    line: int
    code: str
    message: str
    diff: tuple[str, ...] = ()


def read(root: Path, target: Path) -> str:
    """Read UTF-8 text files under root only, rejecting all symlink components."""
    try:
        relative = target.absolute().relative_to(root)
    except ValueError:
        raise ValueError("path must stay inside the repository") from None
    resolved = root
    for part in relative.parts:
        if part == "..":
            raise ValueError("path must stay inside the repository")
        resolved /= part
        if resolved.is_symlink():
            raise ValueError("symlinks are not read")
    if not resolved.is_file():
        raise ValueError("file is missing or is not a regular file")
    with resolved.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("file exceeds 1 MiB")
    if b"\x00" in raw:
        raise ValueError("file is not UTF-8 text")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("file is not UTF-8 text") from None


def excerpt(source: list[str], options: dict) -> list[str]:
    if "lines" in options:
        limits = options["lines"]
        if (not isinstance(limits, list) or len(limits) != 2
                or any(type(n) is not int for n in limits)):
            raise ValueError("lines must be [first, last] using integer line numbers")
        first, last = limits
        if not 1 <= first <= last <= len(source):
            raise ValueError("line range is outside the source file")
        return source[first - 1:last]
    if "region" in options:
        name = options["region"]
        if not isinstance(name, str) or not re.fullmatch(r"[\w.-]+", name):
            raise ValueError("region must be a nonempty label")
        starts, ends = [], []
        for i, line in enumerate(source):
            match = MARKER.fullmatch(line)
            if match and match[2] == name:
                (starts if match[1] == "start" else ends).append(i)
        if len(starts) != 1 or len(ends) != 1 or starts[0] >= ends[0]:
            raise ValueError("region needs exactly one ordered start/end pair: " + name)
        return source[starts[0] + 1:ends[0]]
    return source


def read_excerpt(root: Path, directive: str) -> tuple[list[str], bool]:
    try:
        options = json.loads(directive)
    except json.JSONDecodeError:
        raise ValueError("directive is not valid JSON") from None
    if not isinstance(options, dict) or options.keys() - {"file", "lines", "region", "dedent"}:
        raise ValueError("allowed directive keys are file, lines, region, and dedent")
    name, dedent = options.get("file"), options.get("dedent", False)
    if (not isinstance(name, str) or not name or Path(name).is_absolute()
            or PureWindowsPath(name).drive or "\\" in name or ":" in name
            or "\x00" in name):
        raise ValueError("file must be a repository-relative POSIX path")
    if "lines" in options and "region" in options:
        raise ValueError("specify lines or region, not both")
    if type(dedent) is not bool:
        raise ValueError("dedent must be a boolean")
    try:
        source = read(root, root / name).splitlines()
    except ValueError as error:
        raise ValueError(f"{name}: {error}") from None
    return excerpt(source, options), dedent


def normalized(lines: list[str], dedent: bool) -> list[str]:
    result = [line.rstrip() for line in lines]
    return textwrap.dedent("\n".join(result)).split("\n") if dedent and result else result


def check_markdown(root: Path, filename: Path, include_diff: bool = False) -> tuple[int, list[Finding]]:
    label = filename.absolute().relative_to(root).as_posix()
    try:
        lines = read(root, filename).splitlines()
    except (OSError, ValueError) as error:
        return 0, [Finding(label, 1, "input", str(error) if isinstance(error, ValueError) else "cannot read Markdown file")]
    findings: list[Finding] = []
    checked = 0
    pending: tuple[int, str] | None = None
    fence: tuple[str, int] | None = None
    position = 0
    while position < len(lines):
        line = lines[position]
        if fence:
            if re.fullmatch(r" {0,3}" + re.escape(fence[0][0]) + r"{%d,}\s*" % len(fence[0]), line):
                if pending:
                    number, data = pending
                    checked += 1
                    try:
                        expected, dedent = read_excerpt(root, data)
                        wanted = normalized(expected, dedent)
                        actual = normalized(lines[fence[1] + 1:position], dedent)
                        if wanted != actual:
                            diff = tuple(difflib.unified_diff(actual, wanted, fromfile="Markdown", tofile="Source", lineterm="")) if include_diff else ()
                            if len(diff) > 100:
                                diff = diff[:100] + ("… diff truncated",)
                            findings.append(Finding(label, number, "drift", "documented snippet differs from its source", diff))
                    except (OSError, ValueError) as error:
                        message = str(error) if isinstance(error, ValueError) else "cannot read source file"
                        findings.append(Finding(label, number, "annotation", message))
                pending = fence = None
            position += 1
            continue
        directive = DIRECTIVE.fullmatch(line)
        opening = FENCE.fullmatch(line)
        if pending and not line.strip():
            position += 1
            continue
        if pending and not opening:
            findings.append(Finding(label, pending[0], "annotation", "annotation must precede a fenced code block"))
            pending = None
        if opening:
            fence = (opening[1], position)
        elif directive:
            pending = (position + 1, directive[1])
        elif DIRECTIVE_START.match(line):
            findings.append(Finding(label, position + 1, "annotation", "malformed annotation"))
        position += 1
    if pending:
        reason = "annotated code fence is unclosed" if fence else "annotation has no fenced code block"
        findings.append(Finding(label, pending[0], "annotation", reason))
    return checked, findings


def discover(root: Path) -> list[Path]:
    candidates = []
    stack = [root]
    while stack:
        for item in stack.pop().iterdir():
            if item.name.startswith(".") or item.name in SKIP_DIRS or item.is_symlink():
                continue
            if item.is_dir():
                stack.append(item)
            elif item.suffix.lower() == ".md":
                candidates.append(item)
    return sorted(candidates)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check annotated Markdown snippets against nearby source files.")
    parser.add_argument("files", nargs="*", help="Markdown paths relative to --root; default: auto-discover")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="repository directory")
    parser.add_argument("--json", action="store_true", help="emit structured diagnostics")
    parser.add_argument("--diff", action="store_true", help="include snippet text in a unified diff (off by default)")
    parser.add_argument("--require-snippets", action="store_true", help="fail if no annotated snippets were checked")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    findings: list[Finding] = []
    checked = 0
    try:
        files = [root / f for f in args.files] if args.files else discover(root)
        for filename in sorted(set(files)):
            if not filename.absolute().is_relative_to(root):
                findings.append(Finding(str(filename), 1, "input", "Markdown path must stay inside repository"))
                continue
            count, errors = check_markdown(root, filename, args.diff)
            checked += count
            findings.extend(errors)
    except OSError:
        findings.append(Finding(".", 1, "input", "could not enumerate the repository"))
    if args.require_snippets and checked == 0:
        findings.append(Finding(".", 1, "empty", "no annotated snippets were checked"))
    if args.json:
        print(json.dumps({"checked": checked, "findings": [asdict(f) for f in findings]}, ensure_ascii=False, indent=2))
    else:
        for finding in findings:
            print(f"{finding.file}:{finding.line}: {finding.code}: {finding.message}", file=sys.stderr)
            for line in finding.diff:
                print(line, file=sys.stderr)
        print(f"SourceTether: checked {checked} snippet(s), {len(findings)} finding(s).")
    return 1 if findings else 0
