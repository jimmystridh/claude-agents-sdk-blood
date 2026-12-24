"""Compares this port with a version of the Claude Agent SDK for Python.

    uv run --no-project upstream/sync_upstream.py --check
    uv run --no-project upstream/sync_upstream.py --check --ref v0.2.206
    uv run --no-project upstream/sync_upstream.py --write --source ../claude-agent-sdk-python

`snapshot.json` records the public API, the source files and every test of the pinned version, and
for each of them the Blood name or test that covers it, or why nothing does. `--check` builds the
same record from the given version and this folder's sources, prints the difference and exits with 1
if there is one, or if a test or public name is not accounted for. `--write` saves the record.

Three files are written by hand. `not_ported.json` says what is not ported and why, `adapted.json`
which ported tests check something else than the original and what, and `api_names.json` which Blood
name stands for a Python name that is spelled differently.
"""

import argparse
import ast
import difflib
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

REPOSITORY = "https://github.com/anthropics/claude-agent-sdk-python"
HERE = Path(__file__).resolve().parent
PORT = HERE.parent
PACKAGE = Path("src/claude_agent_sdk")


def git(source: Path, *arguments: str) -> str:
    done = subprocess.run(["git", "-C", str(source), *arguments], check=True, capture_output=True, text=True)
    return done.stdout.strip()


def signature(function: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    kind = "async def" if isinstance(function, ast.AsyncFunctionDef) else "def"
    returns = f" -> {ast.unparse(function.returns)}" if function.returns else ""
    return f"{kind} {function.name}({ast.unparse(function.args)}){returns}"


def is_public(name: str) -> bool:
    return not name.startswith("_") or name in ("__init__", "__aenter__", "__aexit__")


def definitions(source: Path) -> dict[str, dict]:
    """Every public class, function and alias, by name. A name defined twice keeps its first form."""
    found: dict[str, dict] = {}
    for path in sorted((source / PACKAGE).rglob("*.py")):
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            if isinstance(node, ast.ClassDef):
                fields = [
                    f"{item.target.id}: {ast.unparse(item.annotation)}"
                    + (f" = {ast.unparse(item.value)}" if item.value else "")
                    for item in node.body
                    if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name) and is_public(item.target.id)
                ]
                methods = [
                    signature(item)
                    for item in node.body
                    if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef) and is_public(item.name)
                ]
                found.setdefault(node.name, {"kind": "class", "fields": fields, "methods": methods})
            elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                found.setdefault(node.name, {"kind": "function", "signature": signature(node)})
            elif isinstance(node, ast.Assign | ast.AnnAssign) and node.value is not None:
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for target in targets:
                    if isinstance(target, ast.Name):
                        found.setdefault(target.id, {"kind": "value", "value": ast.unparse(node.value)})
    return found


def exported_names(source: Path) -> list[str]:
    for node in ast.parse((source / PACKAGE / "__init__.py").read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__all__" for t in node.targets):
            return sorted(ast.literal_eval(node.value))
    raise SystemExit("claude_agent_sdk/__init__.py has no __all__")


def upstream_tests(source: Path) -> dict[str, list[str]]:
    """The tests of each file as `name`, or `Class.name` where the file uses a name more than once."""
    tests: dict[str, list[str]] = {}
    for path in sorted((source / "tests").rglob("test_*.py")):
        named: list[tuple[str, str]] = []
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name.startswith("test_"):
                named.append(("", node.name))
            elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
                named += [
                    (node.name, item.name)
                    for item in node.body
                    if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef) and item.name.startswith("test_")
                ]
        uses = Counter(name for _, name in named)
        tests[path.stem.removeprefix("test_")] = [f"{cls}.{name}" if uses[name] > 1 else name for cls, name in named]
    return tests


def blood_tests() -> set[str]:
    titles: list[str] = []
    for path in sorted(PORT.glob("*_tests.blood")):
        titles += re.findall(r'^test "((?:[^"\\]|\\.)*)"', path.read_text(encoding="utf-8"), re.MULTILINE)
    repeated = [title for title, uses in Counter(titles).items() if uses > 1]
    if repeated:
        raise SystemExit(f"these Blood tests share a title: {repeated}")
    return set(titles)


def reason_for(title: str, reasons: dict[str, str]) -> str | None:
    if title in reasons:
        return reasons[title]
    for pattern, reason in reasons.items():
        if pattern.endswith("*") and title.startswith(pattern[:-1]):
            return reason
    return None


def by_hand(name: str) -> dict:
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def account_for_tests(source: Path, problems: list[str]) -> dict[str, dict[str, dict[str, str]]]:
    ported = blood_tests()
    reasons = by_hand("not_ported.json")["tests"]
    adapted = by_hand("adapted.json")
    record: dict[str, dict[str, dict[str, str]]] = {}
    known: set[str] = set()
    for stem, names in upstream_tests(source).items():
        record[stem] = {}
        for name in names:
            title = f"{stem}: {name}"
            known.add(title)
            reason = reason_for(title, reasons)
            if title in ported:
                record[stem][name] = {"blood": title} | ({"adapted": adapted[title]} if title in adapted else {})
                if title in reasons:
                    problems.append(f"both ported and marked as not ported: {title}")
            elif reason:
                record[stem][name] = {"not_ported": reason}
            else:
                record[stem][name] = {"unaccounted": "no Blood test and no reason"}
                problems.append(f"no Blood test and no reason: {title}")
    stems = {title.split(":")[0] for title in known}
    for title in sorted(ported - known):
        if ":" in title and title.split(":")[0] in stems:
            problems.append(f"names an upstream test that does not exist: {title}")
    for title in reasons:
        matches = [test for test in known if test == title or (title.endswith("*") and test.startswith(title[:-1]))]
        if not matches:
            problems.append(f"a reason for an upstream test that does not exist: {title}")
    for title in adapted:
        if title not in ported & known:
            problems.append(f"marked as adapted without being a ported test: {title}")
    return record


def blood_names() -> set[str]:
    names: set[str] = set()
    pattern = re.compile(
        r"^pub (?:shareable |linear |extern )*(?:struct|enum|service|layer|fn|const|bundle) ([A-Za-z_][\w.]*)", re.MULTILINE
    )
    for path in PORT.glob("[!.]*.blood"):
        if not path.name.endswith("_tests.blood"):
            names.update(pattern.findall(path.read_text(encoding="utf-8")))
    return names


def account_for_api(source: Path, problems: list[str]) -> dict[str, dict]:
    defined = definitions(source)
    here = blood_names()
    renamed = by_hand("api_names.json")
    reasons = by_hand("not_ported.json")["api"]
    record: dict[str, dict] = {}
    for name in exported_names(source):
        entry = dict(defined.get(name, {"kind": "value"}))
        target = renamed.get(name, name)
        if name in reasons:
            entry["not_ported"] = reasons[name]
        elif target.split(" ")[0] in here:
            entry["blood"] = target
        else:
            entry["unaccounted"] = "no Blood name and no reason"
            problems.append(f"public name without a Blood name or a reason: {name}")
        record[name] = entry
    return record


def source_hashes(source: Path) -> dict[str, str]:
    return {
        str(path.relative_to(source)): hashlib.sha256(path.read_bytes()).hexdigest()
        for folder in (PACKAGE, Path("tests"))
        for path in sorted((source / folder).rglob("*.py"))
    }


def build_record(source: Path, problems: list[str]) -> dict:
    version = re.search(r'__version__ = "([^"]+)"', (source / PACKAGE / "_version.py").read_text(encoding="utf-8"))
    tests = account_for_tests(source, problems)
    every = [entry for file in tests.values() for entry in file.values()]
    return {
        "repository": REPOSITORY,
        "commit": git(source, "rev-parse", "HEAD"),
        "version": version.group(1) if version else "unknown",
        "test_counts": {
            "upstream": len(every),
            "ported": sum("blood" in entry and "adapted" not in entry for entry in every),
            "adapted": sum("adapted" in entry for entry in every),
            "not_ported": sum("not_ported" in entry for entry in every),
        },
        "tests": tests,
        "api": account_for_api(source, problems),
        "files": source_hashes(source),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--check", action="store_true", help="exit with 1 if anything differs from the snapshot")
    action.add_argument("--write", action="store_true", help="save the snapshot")
    parser.add_argument("--source", type=Path, help="an existing checkout of the Python SDK, used as it is")
    parser.add_argument("--ref", help="the tag, branch or commit to fetch; the pinned commit when left out")
    parser.add_argument("--snapshot", type=Path, default=HERE / "snapshot.json")
    options = parser.parse_args()

    saved = json.loads(options.snapshot.read_text(encoding="utf-8")) if options.snapshot.exists() else {}
    with tempfile.TemporaryDirectory(prefix="claude-agent-sdk-") as folder:
        source = options.source
        if source is None:
            source = Path(folder)
            ref = options.ref or saved.get("commit") or "main"
            git(source, "init", "--quiet")
            git(source, "fetch", "--quiet", "--depth", "1", REPOSITORY, ref)
            git(source, "checkout", "--quiet", "FETCH_HEAD")
        problems: list[str] = []
        record = build_record(source, problems)

    text = json.dumps(record, indent=2, ensure_ascii=False) + "\n"
    counts = record["test_counts"]
    print(f"Python SDK {record['version']} at {record['commit'][:7]}: {counts['upstream']} tests, of which "
          f"{counts['ported']} ported, {counts['adapted']} adapted and {counts['not_ported']} not ported with a reason")
    for problem in problems:
        print(problem)
    if options.write:
        options.snapshot.write_text(text, encoding="utf-8")
        return 1 if problems else 0
    before = json.dumps(saved, indent=2, ensure_ascii=False) + "\n"
    difference = list(difflib.unified_diff(before.splitlines(), text.splitlines(), "snapshot.json", "this version", lineterm="", n=1))
    print("\n".join(difference) if difference else "The snapshot matches.")
    return 1 if difference or problems else 0


if __name__ == "__main__":
    sys.exit(main())
