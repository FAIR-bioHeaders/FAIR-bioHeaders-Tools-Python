"""``bioheaders migrate``: move a file to the current Specification release.

The engine does the migration (``Engine.migrate_path``) and defines the result
document, the ledger and the usage errors. This module is the command around it:
options, files, the order in which files are written, and the summary. The
contract is FAIR-bioHeaders-Tools
``specs/020-spec-v1-support/contracts/migrate.md`` (M13.3; the ``M`` numbers
below are its sections). The Python reader has no migrate, so the command uses
the engine whichever backend is selected.
"""

import argparse
import json
import os
import re
import shutil
import stat
import sys
import tempfile
from contextlib import contextmanager

from . import _engine

CONTAINERS = {
    "fasta": "fasta",
    "fhp-fasta": "fhp-fasta",
    "gfa": "gfa",
    "gff3": "gff3",
    "yaml": "metadata-yaml",
    "json": "metadata-json",
}
#: The statuses that exit 0 (M9.1).
DONE = ("migrated", "unchanged")
NEEDS_INPUT_EXIT = 3
#: Longest value shown in the summary; the report has every value in full.
SUMMARY_VALUE = 160

DESCRIPTION = (
    "Migrate a FASTA, GFA or GFF3 file, or YAML or JSON metadata, from FHR 2.x, "
    "FHP 1.x or FHGFF3 1.x to FHR 3.0, FHP 2.0 or FHGFF3 2.0 (Specification "
    "v1.0.0). migrate never replaces INPUT. Write to a new file, check it, then "
    "move it over the original."
)

EPILOG = """\
exit codes:
  0  migrated, or already current (the output is then a copy of INPUT)
  1  refused (invalid input, or a checksum that does not verify), or an I/O error
  2  usage error; the error document is on standard error
  3  the record needs values only you can give; nothing was written
  4  refused because of a limit (see --raise-limits)

parent files:
  Migrating a file changes its checksum, which files derived from it record.
  Migrate parents first and give every run the same --ledger FILE: it carries
  the new checksums to the derived files. Runs at the same time must not write
  the same ledger; give each its own, and pass them all to the later runs.

ledger conflicts:
  The message names both entries. Decide which run is right (usually the later),
  delete the other entry from its ledger, and run the command again.
"""


class _UsageError(ValueError):
    """A usage error found here, not by the engine (M6.5)."""

    def __init__(self, message, code="bad-options", pointer=None):
        super().__init__(message)
        self.code = code
        self.pointer = pointer


class _AfterCommit(Exception):
    """A failure after the output was committed (M8.3)."""


class _Edit(argparse.Action):
    """Keep --set, --set-json and --remove in one list, in command-line order."""

    def __call__(self, parser, namespace, values, option_string=None):
        edits = list(getattr(namespace, self.dest) or ())
        edits.append((self.const, values))
        setattr(namespace, self.dest, edits)


def add_arguments(args_parser):
    args_parser.add_argument(
        "input", metavar="INPUT", help="file to migrate, or - for stdin"
    )
    args_parser.add_argument(
        "-o",
        "--output",
        metavar="OUT",
        help="output file; .gz and .bgz names are written as BGZF (default: stdout)",
    )
    args_parser.add_argument(
        "--check",
        action="store_true",
        help="report what a run would do and write no output or ledger",
    )
    args_parser.add_argument(
        "--type",
        dest="container",
        choices=tuple(CONTAINERS),
        help="input type (default: from the file extension, ignoring .gz or .bgz, "
        "else from the content)",
    )
    for flag, kind, metavar, text in (
        ("--set", "set", "POINTER=VALUE", "set a field to a string"),
        ("--set-json", "set-json", "POINTER=JSON", "set a field to a JSON value"),
        ("--remove", "remove", "POINTER", "remove a field"),
    ):
        args_parser.add_argument(
            flag,
            action=_Edit,
            const=kind,
            dest="edits",
            metavar=metavar,
            help=f"{text}, named by JSON Pointer such as /taxon/uri (repeatable)",
        )
    args_parser.add_argument(
        "--patch",
        metavar="FILE",
        help="JSON Patch (RFC 6902) to apply before the options above, or - for stdin",
    )
    args_parser.add_argument(
        "--ledger",
        action="append",
        default=[],
        metavar="FILE",
        help="old and new checksums of migrated files (repeatable; all are read, "
        "and this file's entry is added to the first, created if missing)",
    )
    args_parser.add_argument(
        "--ledger-read-only",
        action="store_true",
        help="do not write the first ledger either",
    )
    args_parser.add_argument(
        "--report",
        metavar="FILE",
        help="write the JSON result document here, or - for stdout (default: stdout "
        "with --check, stderr when the output goes to stdout, else none)",
    )
    args_parser.add_argument(
        "--raise-limits",
        action="append",
        default=[],
        metavar="KIND=N",
        help="raise an engine limit, such as header_bytes=4194304 (repeatable)",
    )


# ------------------------------------------------------------------ options


def _split(option, text):
    name, equals, value = text.partition("=")
    if not equals:
        raise _UsageError(f"{option} needs POINTER=VALUE, not {text!r}")
    return name, value


def _refuse_constant(name):
    raise ValueError(f"{name} is not a JSON value")


def _edits(items):
    """The engine's ``edits`` (M6.3) as JSON text, so that --set-json numbers
    reach the engine digit for digit."""
    edits = []
    for kind, text in items or ():
        if kind == "remove":
            edits.append(f'{{"op": "remove", "path": {json.dumps(text)}}}')
            continue
        pointer, value = _split(f"--{kind}", text)
        if kind == "set":
            value = json.dumps(value)
        else:
            try:
                # Only checked here: it must be one JSON value, because the text
                # itself goes into the document.
                json.loads(
                    value,
                    parse_int=str,
                    parse_float=str,
                    parse_constant=_refuse_constant,
                )
            except (ValueError, RecursionError) as error:
                raise _UsageError(
                    f"--set-json {pointer}: the value is not JSON: {error}",
                    pointer=pointer,
                ) from None
        edits.append(
            f'{{"op": "set", "path": {json.dumps(pointer)}, "value": {value}}}'
        )
    return f"[{', '.join(edits)}]" if edits else None


def _limits(items):
    limits = {}
    for text in items:
        name, equals, number = text.partition("=")
        if not equals or not (number.isascii() and number.isdigit()):
            raise _UsageError(f"--raise-limits needs KIND=N, not {text!r}")
        try:
            limits[name] = int(number)
        except ValueError:  # Over CPython's digit limit.
            raise _UsageError(f"--raise-limits {name}: the number is too big") from None
    return tuple(sorted(limits.items()))


def _limited_engine(items):
    limits = _limits(items)
    try:
        return _engine._native_engine(limits)
    except (ValueError, OverflowError) as error:
        raise _UsageError(f"--raise-limits: {error}") from None


def _check_options(args):
    """The option errors that need no file."""
    from . import cli

    to_stdout = not args.check and args.output is None
    if args.report == cli.STANDARD_STREAM and to_stdout:
        raise _UsageError("--report - and the output cannot both be standard output")
    if args.patch == cli.STANDARD_STREAM and args.input == cli.STANDARD_STREAM:
        raise _UsageError("--patch - and INPUT - cannot both be standard input")
    if cli.STANDARD_STREAM in args.ledger:
        raise _UsageError("--ledger needs a file, not -")
    if args.container is None and _form(args.input) in ("jsonld", "microdata"):
        raise _UsageError(
            "JSON-LD and HTML microdata cannot be migrated: convert the file to "
            "YAML first (bioheaders convert), then migrate that",
            code="unsupported-container",
        )


def _form(path):
    """The toolkit format the name of ``path`` states, or None."""
    from . import cli

    try:
        return cli.file_format(path)
    except ValueError:
        return None


def _container(args):
    """The engine container: ``--type``, else the file extension as in the other
    commands, else ``auto``. The content alone is not enough: a GFA that starts
    with comments can look like YAML."""
    return CONTAINERS.get(args.container or _form(args.input), "auto")


def _read_ledgers(args):
    """The engine's ``ledger`` items. Only the first ledger may be missing, and
    only when this command may create it."""
    items = []
    for number, path in enumerate(args.ledger):
        try:
            with open(path, "rb") as stream:
                text = stream.read().decode("utf-8")
        except FileNotFoundError:
            if number or args.ledger_read_only:
                raise
            text = ""
        except UnicodeDecodeError as error:
            raise _UsageError(
                f"{path}: the ledger is not UTF-8: {error}", code="bad-ledger"
            ) from None
        items.append({"source": _text(path), "document": text})
    return items


def _text(path):
    """``path`` as text the engine can hold (a name may not be UTF-8)."""
    return os.fsencode(path).decode("utf-8", "replace")


# -------------------------------------------------------------------- files


class _Files:
    """The files one run names, and what has been done with them."""

    def __init__(self, args, native):
        self.args = args
        self.native = native
        self.input = args.input
        self.spooled = False
        self.checked = False
        self.committed = False

    def _named(self):
        dash = "-"
        args = self.args
        return {
            "output": args.output if args.output != dash else None,
            "report": args.report if args.report != dash else None,
            "ledgers": args.ledger,
            "patch": args.patch if args.patch != dash else None,
        }

    def check(self):
        """Refuse two names for one file (M13.1); run again before each commit."""
        named = self._named()
        _engine._check_installed().migrate_check_paths(
            self.input, engine=self.native, **named
        )
        if self.spooled:
            self._check_spooled(named)
        self.checked = True

    def _check_spooled(self, named):
        # The engine sees the private copy, so compare the real input here: with
        # `migrate - -o x < x` the output would replace the input.
        if self.args.input == "-":
            try:
                source = os.fstat(sys.stdin.fileno())
            except (OSError, ValueError):  # Not a real file.
                return
        else:
            source = os.stat(self.args.input)
        if not stat.S_ISREG(source.st_mode):
            return
        for path in (
            named["output"],
            named["report"],
            named["patch"],
            *named["ledgers"],
        ):
            if path is None:
                continue
            try:
                same = os.path.samestat(source, os.stat(path))
            except OSError:
                continue
            if same:
                raise _UsageError(
                    f"{path} is the same file as the input", code="same-file"
                )

    @contextmanager
    def source(self):
        """Check the paths, and make standard input or a pipe a file that can be
        read twice."""
        from . import cli

        path = self.args.input
        if path != cli.STANDARD_STREAM and not cli._stream_path(path):
            if not os.path.exists(path) or os.path.isfile(path):
                self.check()
                yield
                return
        with tempfile.TemporaryDirectory(prefix="bioheaders-") as directory:
            self.input = os.path.join(directory, "input")
            self.spooled = True
            with open(self.input, "wb") as copy:
                self.check()  # Before reading what may be a long stream.
                if path == cli.STANDARD_STREAM:
                    shutil.copyfileobj(sys.stdin.buffer, copy, 2**20)
                else:
                    with open(path, "rb") as stream:
                        shutil.copyfileobj(stream, copy, 2**20)
            yield

    def replace(self, path, write):
        """Write ``path`` through the engine's all-or-nothing output."""
        with _engine._check_installed().AtomicOutput(path, engine=self.native) as out:
            write(out)
            self.check()
            out.commit()

    def signature(self):
        status = os.stat(self.input)
        return status.st_dev, status.st_ino, status.st_size, status.st_mtime_ns


@contextmanager
def _beside(path):
    """A private directory beside ``path``, for a file that is then compressed."""
    directory, name = os.path.split(os.path.realpath(path))
    try:
        private = tempfile.TemporaryDirectory(prefix=f".{name}.", dir=directory)
    except OSError as error:
        raise type(error)(error.errno, error.strerror, os.fspath(path)) from None
    with private as made:
        yield made


def _copy(source, stream, compress):
    from . import cli

    if compress:
        stream = cli.BgzfWriter(stream)
    shutil.copyfileobj(source, stream, 2**20)
    if compress:
        stream.close()


def _write_unchanged(files, compression, output):
    """Copy an already-current input (M3.2), in the encoding of the output name."""
    from . import cli

    compress = output is not None and cli.is_compressed_path(output)
    same = compression == ("bgzf" if compress else "plain")

    def write(stream):
        before = files.signature()
        with open(files.input, "rb") if same else cli.open_input(files.input) as source:
            _copy(source, stream, compress and not same)
        if files.signature() != before:
            raise OSError(f"{files.args.input} changed while it was copied")

    if output is None:
        write(sys.stdout.buffer)
        sys.stdout.buffer.flush()
    else:
        files.replace(output, write)


# ---------------------------------------------------------------------- run


def perform(args):
    """Run ``bioheaders migrate``; return the exit status."""
    from . import cli

    if args.output == cli.STANDARD_STREAM:
        args.output = None
    try:
        module = _engine._check_installed()
    except ImportError as error:
        raise ValueError(str(error)) from None
    native = _engine._native_engine()
    files = _Files(args, native)
    try:
        native = files.native = _limited_engine(args.raise_limits)
        _check_options(args)
        edits = _edits(args.edits)
        with files.source():
            return _finish(args, files, _run(args, files, edits))
    except (_UsageError, module.MigrateUsageError) as error:
        document = _error_document(error, "usage", native)
        print(json.dumps(document, ensure_ascii=False), file=sys.stderr)
        return 2
    except (_AfterCommit, OSError, MemoryError, RuntimeError) as error:
        return _failed(args, files, error)


def _run(args, files, edits):
    """Migrate, then commit the output and the ledger. Return (document, its
    text)."""
    from . import cli

    native = files.native
    operations = None
    if args.patch == cli.STANDARD_STREAM:
        operations = sys.stdin.buffer.read()
    elif args.patch is not None:
        with open(args.patch, "rb") as stream:
            operations = stream.read()
    ledgers = _read_ledgers(args)
    named = files._named()
    options = {
        "container": _container(args),
        "report": named["report"],
        "ledgers": args.ledger,
        "patch": named["patch"],
        "operations": operations,
        "edits": edits,
        "ledger": ledgers or None,
        "label": None if args.input == cli.STANDARD_STREAM else _text(args.input),
    }
    before = files.signature()

    def after(result):
        # Merged before the output is committed: a ledger that cannot take the
        # entry is a usage error, with nothing written.
        report = result.report
        cli.note_header_type((report["source"] or {}).get("header_type"))
        return _merged_ledger(args, native, ledgers, report)

    if args.check:
        with native.migrate_path(files.input, None, check=True, **options) as result:
            after(result)
            return result.report, result.report_json

    direct = args.output is not None and not cli.is_compressed_path(args.output)
    if direct:
        with native.migrate_path(files.input, args.output, **options) as result:
            ledger = after(result)
            report, text = result.report, result.report_json
            if report["status"] == "migrated":
                result.commit()
                files.committed = True
    else:
        # The engine writes a plain file; it is then compressed or sent to stdout.
        with (
            tempfile.TemporaryDirectory(prefix="bioheaders-")
            if args.output is None
            else _beside(args.output)
        ) as directory:
            plain = os.path.join(directory, "output")
            with native.migrate_path(files.input, plain, **options) as result:
                ledger = after(result)
                report, text = result.report, result.report_json
                if report["status"] == "migrated":
                    result.commit()
            if report["status"] == "migrated":
                with open(plain, "rb") as source:
                    if args.output is None:
                        _copy(source, sys.stdout.buffer, False)
                        sys.stdout.buffer.flush()
                    else:
                        files.replace(
                            args.output, lambda stream: _copy(source, stream, True)
                        )
                        files.committed = True
    if report["status"] == "unchanged":
        if files.signature() != before:
            raise OSError(f"{args.input} changed while it was read")
        _write_unchanged(files, report["compression"], args.output)
        files.committed = args.output is not None
    if ledger is not None:
        try:
            files.replace(args.ledger[0], lambda out: out.write(ledger.encode("utf-8")))
        except (OSError, ValueError, MemoryError, RuntimeError) as error:
            raise _AfterCommit(f"the ledger was not written: {error}") from error
    return report, text


def _merged_ledger(args, native, ledgers, report):
    """The first ledger's new text, or None when it needs no change (M8.3)."""
    entry = report["ledger_entry"]
    if entry is None or not ledgers or args.ledger_read_only:
        return None
    text, source = ledgers[0]["document"], ledgers[0]["source"]
    merged = native.ledger_merge(text, entry, source=source)
    if text.strip() and merged == native.ledger_merge(text, None, source=source):
        return None
    return merged


def _finish(args, files, result):
    """Write the report (M9.3) and the summary; return the exit status."""
    report, text = result
    try:
        on_stderr = _write_report(args, files, text)
    except BrokenPipeError:
        raise
    except (OSError, ValueError, MemoryError, RuntimeError) as error:
        print(_failure_message(args, files, _report_failure(error)), file=sys.stderr)
        return 1
    if not on_stderr:
        print("\n".join(_summary(args, report)), file=sys.stderr)
    if not args.check and report["status"] in DONE:
        _warn_indexes(args, report["status"])
    if report["status"] in DONE:
        return 0
    if report["status"] == "needs-input":
        return NEEDS_INPUT_EXIT
    from . import cli

    limited = any(item["code"].startswith("LIMIT.") for item in report["diagnostics"])
    return cli.LIMIT_EXIT if limited else 1


def _write_report(args, files, text):
    """Write the document's text; return whether it went to standard error."""
    if args.report not in (None, "-"):
        data = (text + "\n").encode("utf-8") if text else b""
        files.replace(args.report, lambda out: out.write(data))
        return False
    if args.report == "-" or args.check:
        sys.stdout.buffer.write((text + "\n").encode("utf-8"))
        sys.stdout.buffer.flush()
        return False
    if args.output is None:
        print(text, file=sys.stderr)
        return True
    return False


def _report_failure(error):
    return f"the report was not written: {error}"


def _failure_message(args, files, text):
    from . import cli

    message = f"{cli.message_label()}: {_escape(text)}"
    if files.committed:
        message += (
            f"; {_escape(args.output)} was written. The input is unchanged, so run "
            "the same command again to repair this"
        )
    return message


def _failed(args, files, error):
    """Report a failed run (M9.2, M9.3): exit 1."""
    kind = {OSError: "io", _AfterCommit: "io", MemoryError: "out-of-memory"}
    kind = next((v for k, v in kind.items() if isinstance(error, k)), "internal")
    on_stderr = False
    broken = isinstance(error, BrokenPipeError)
    # Until the paths are known to differ, a report could overwrite the input.
    # A broken pipe takes no report on the closed stdout.
    if files.checked and not (broken and args.report is None and args.output is None):
        try:
            document = _error_document(error, kind, files.native)
            text = json.dumps(document, ensure_ascii=False)
        except MemoryError:
            text = ""  # No document can be made (M9.3).
        try:
            on_stderr = _write_report(args, files, text)
        except (OSError, ValueError, MemoryError, RuntimeError) as failure:
            print(
                _failure_message(args, files, _report_failure(failure)),
                file=sys.stderr,
            )
    if broken:
        raise error
    if not on_stderr:
        text = str(error) or "out of memory"
        print(_failure_message(args, files, text), file=sys.stderr)
    return 1


def _error_document(error, kind, native):
    """The engine's error document, or the same document for an error found here."""
    document = getattr(error, "document", None)
    if document is not None:
        return document
    provenance = {k: v for k, v in native.provenance.items() if k != "limits_applied"}
    return {
        "report_version": "1.0",
        "operation": "migrate",
        "status": "usage-error" if kind == "usage" else "error",
        "container": None,
        "compression": None,
        "source": None,
        "target": None,
        "checksum": {"before": None, "verified": False, "after": None},
        "changes": [],
        "operations_applied": 0,
        "needs": [],
        "source_warnings": [],
        "warnings": [],
        "diagnostics": [],
        "ledger_entry": None,
        "output_bytes": 0,
        "error": {
            "kind": kind,
            "code": getattr(error, "code", None),
            "pointer": getattr(error, "pointer", None),
            "message": str(error) or "out of memory",
        },
        "provenance": provenance,
    }


# ------------------------------------------------------------------ summary

_CONTROLS = re.compile(
    "[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028\u2029\u202a-\u202e\u2066-\u2069]"
)


def _escape(text):
    """``text`` with control characters escaped, so a record cannot move the
    cursor or hide text (M13.3)."""

    def escaped(match):
        code = ord(match.group())
        return f"\\x{code:02x}" if code < 0x100 else f"\\u{{{code:04x}}}"

    return _CONTROLS.sub(escaped, str(text))


def _value(value):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    if len(text) > SUMMARY_VALUE:
        text = text[:SUMMARY_VALUE] + "..."
    return _escape(text)


def _change(item):
    kind = item["kind"]
    parts = [kind if kind != "operation" else str(item.get("op"))]
    if item.get("pointer") is not None:
        parts.append(_escape(item["pointer"]))
    if item.get("from") is not None or item.get("to") is not None:
        old, new = item.get("from"), item.get("to")
        parts.append(
            f"{'(none)' if old is None else _value(old)} -> "
            f"{'(none)' if new is None else _value(new)}"
        )
    for key in ("count", "indicator", "line", "text"):
        if item.get(key) is not None:
            parts.append(f"{key} {_value(item[key])}")
    if item.get("lines_before") is not None:
        parts.append(f"{item['lines_before']} -> {item['lines_after']} lines")
    return "  " + "  ".join(parts)


def _message(item):
    place = item.get("json_pointer")
    if item.get("header_line") is not None:
        place = f"header line {item['header_line']}"
    where = f" at {_escape(place)}" if place else ""
    return f"{item['code']}{where}: {_escape(item['message'])}"


def _summary(args, report):
    status, needs = report["status"], report["needs"]
    source, target = report["source"] or {}, report["target"] or {}
    label = source.get("header_type") or "FHR"
    place = _escape(args.output) if args.output is not None else "standard output"
    wrote = "nothing was written (--check)" if args.check else f"wrote {place}"
    versions = (
        f"{label} {_value(source.get('schema_version') or '?')} -> "
        f"{target.get('schema_version')}"
    )
    if status == "migrated":
        lines = [f"{label}: migrated {versions}: {wrote}"]
        if args.check:
            lines = [f"{label}: would migrate {versions}: {wrote}"]
    elif status == "unchanged":
        lines = [f"{label}: unchanged, already current: {wrote}"]
    elif status == "needs-input":
        lines = [f"{label}: needs input ({len(needs)}): nothing was written"]
    else:
        lines = [f"{label}: refused: nothing was written"]
        lines += [f"  {_message(item)}" for item in report["diagnostics"]]
    if status in DONE:
        lines += [_change(item) for item in report["changes"]]
    rows = [(_escape(n["pointer"]) or "(record)", n["reason"], n["cli"]) for n in needs]
    first = max((len(row[0]) for row in rows), default=0)
    second = max((len(row[1]) for row in rows), default=0)
    for pointer, reason, options in rows:
        start = f"  {pointer:<{first}}  {reason:<{second}}"
        lines.append(f"{start}  {_escape(options[0])}" if options else start.rstrip())
        lines += [f"{'':<{first + second + 3}}or {_escape(o)}" for o in options[1:]]
    lines += [f"  warning: {_message(item)}" for item in report["warnings"]]
    return lines


def _warn_indexes(args, status):
    """Warn about .fai and .gzi files that describe other bytes (M13.3)."""
    from . import cli

    found = []
    if args.output is not None:
        found += [
            (args.output + suffix, "describes an earlier file at this path")
            for suffix in (".fai", ".gzi")
        ]
    if args.input != cli.STANDARD_STREAM and status == "migrated":
        found += [
            (args.input + suffix, "will be stale if the output replaces the input")
            for suffix in (".fai", ".gzi")
        ]
    for path, reason in found:
        if os.path.exists(path):
            print(
                f"{cli.message_label()}: warning: the index {_escape(path)} {reason}; "
                "rebuild it with samtools faidx or bgzip -r",
                file=sys.stderr,
            )
