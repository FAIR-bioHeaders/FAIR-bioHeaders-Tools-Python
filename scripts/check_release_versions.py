#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Check release metadata before tagging (Python 3.11 or newer)."""

import argparse
import ast
import datetime
import io
import json
import re
import sys
import tokenize
import tomllib
from pathlib import Path

# A CHANGELOG release heading: "## X.Y.Z (date)" or "## X.Y.Z — date".
HEADING = r"^## ([0-9]+\.[0-9]+\.[0-9]+)(?![0-9.])"
ALLOW = re.compile(r"#\s*release-version:\s*allow\s*$")


def check(root: Path, tag: str | None = None) -> list[str]:
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))[
        "tool"
    ]["poetry"]
    version = project["version"]
    problems = []
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        problems.append("package version must be a stable X.Y.Z release")
    if tag is not None and tag != "v" + version:
        problems.append(f"tag {tag!r} does not match package {version!r}")
    compat = tomllib.loads(
        (root / "compat/fhr/pyproject.toml").read_text(encoding="utf-8")
    )["project"]
    if (compat["version"], compat["dependencies"]) != (
        version,
        [f"fair-bioheaders=={version}"],
    ):
        problems.append("compat/fhr version and sole exact dependency must match")
    tree = ast.parse((root / "bioheaders/__init__.py").read_text(encoding="utf-8"))
    code_versions = [
        ast.literal_eval(node.value)
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id == "__version__"
            for target in node.targets
        )
    ]
    if code_versions != [version]:
        problems.append("bioheaders.__version__ must match package")
    # The Galaxy wrappers' @TOOL_VERSION@ is not a holder here: the wrappers stay
    # in FAIR-bioHeaders-Tools (decision 29, FAIR-bioHeaders-Tools#206), which
    # bumps it in a follow-up PR after each release.
    plugin = json.loads(
        (root / "plugins/fair-bioheaders/.claude-plugin/plugin.json").read_text(
            encoding="utf-8"
        )
    )
    if plugin["version"] != version:
        problems.append("plugin version must match package")
    citation = (root / "CITATION.cff").read_text(encoding="utf-8")
    versions = re.findall(r"^version: *['\"]?([^'\"\s]+)", citation, re.M)
    if versions != [version]:
        problems.append("CITATION.cff version must match package")
    dates = re.findall(
        r"^date-released: *(['\"]?)(\d{4}-\d{2}-\d{2})\1 *$", citation, re.M
    )
    if len(dates) != 1:
        problems.append("CITATION.cff requires one explicit release date")
    else:
        try:
            datetime.date.fromisoformat(dates[0][1])
        except ValueError:
            problems.append("CITATION.cff release date is not a calendar date")
    readme = re.search(
        r"^\*\*([0-9]+\.[0-9]+\.[0-9]+)\*\*",
        (root / "README.md").read_text(encoding="utf-8"),
        re.M,
    )
    if not readme or readme.group(1) != version:
        problems.append("README current version must match package")
    matrix = re.search(
        r"^Toolkit version: `([^`]+)`",
        (root / "docs/CAPABILITY-MATRIX.md").read_text(encoding="utf-8"),
        re.M,
    )
    if not matrix or matrix.group(1) != version:
        problems.append(
            "docs/CAPABILITY-MATRIX.md toolkit version must match package "
            "(regenerate with scripts/render_capability_matrix.py)"
        )
    headings = re.findall(
        HEADING, (root / "CHANGELOG.md").read_text(encoding="utf-8"), re.M
    )
    if version not in headings:
        problems.append("CHANGELOG requires the release version heading")
    problems.extend(hardcoded_versions(root, version))
    return problems


def hardcoded_versions(root: Path, version: str) -> list[str]:
    """Refuse test or script string literals equal to the current or previous release.

    Tests and checkers must read the version from the installed package, so a
    release bump never has to find them (Tools-Python v0.14.1 missed three).
    A string that must name one of these versions (for example a fixture for an
    old release) is exempt when a ``# release-version: allow`` comment ends any
    line the string spans; the comment exempts every string on those lines.
    """
    headings = re.findall(
        HEADING, (root / "CHANGELOG.md").read_text(encoding="utf-8"), re.M
    )
    pinned = {version}
    if version in headings and headings.index(version) + 1 < len(headings):
        pinned.add(headings[headings.index(version) + 1])
    problems = []
    for folder in ("tests", "scripts"):
        for path in sorted((root / folder).rglob("*.py")):
            name = path.relative_to(root).as_posix()
            source = path.read_bytes()
            try:
                tree = ast.parse(source, name)
            except (SyntaxError, ValueError) as error:
                problems.append(f"{name}: cannot parse ({error})")
                continue
            allowed = allowed_lines(source)
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Constant)
                    and isinstance(node.value, str)
                    and node.value in pinned
                    and not allowed.intersection(
                        range(node.lineno, (node.end_lineno or node.lineno) + 1)
                    )
                ):
                    problems.append(
                        f"{name}:{node.lineno} hardcodes release version "
                        f"{node.value!r}; read it from the installed package "
                        "(or mark the line '# release-version: allow')"
                    )
    return problems


def allowed_lines(source: bytes) -> set[int]:
    """Line numbers ending in a real ``# release-version: allow`` comment."""
    tokens = tokenize.tokenize(io.BytesIO(source).readline)
    return {
        token.start[0]
        for token in tokens
        if token.type == tokenize.COMMENT and ALLOW.search(token.string)
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root", type=Path, default=Path(__file__).resolve().parents[1]
    )
    parser.add_argument("--tag", help="also require this exact vX.Y.Z tag")
    args = parser.parse_args()
    try:
        problems = check(args.root, args.tag)
    except (
        OSError,
        ValueError,
        KeyError,
        SyntaxError,
    ) as error:
        problems = [str(error)]
    if problems:
        print("release versions: " + "; ".join(problems), file=sys.stderr)
        return 1
    print(
        "release versions: package, code, compatibility, plugin, citation, README, capability matrix and changelog agree; no hardcoded versions in tests or scripts"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
