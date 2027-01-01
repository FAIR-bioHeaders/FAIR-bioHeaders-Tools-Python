# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""The Rust engine backend, the default (Project 14).

The engine (the ``fair-bioheaders-tools`` package) reads, validates and verifies
FASTA, GFA, FHP-FASTA and FHGFF3 headers and YAML and JSON metadata, and does
the work of ``strip``, ``verify-links``, ``combine``, ``convert``,
``metadata --stats-from``, ``gff3.header_report`` and the FHGM model checks.
JSON-LD, HTML microdata, assessment, the BGZF writer and the all-or-nothing file
writer are the toolkit's own.

**The engine's answer stands.** When it rejects an input, its error is raised,
with its text and as the exception class of its layer (``_raise_engine``); the
Python reader does not run. ``_hint`` replaces the few messages that only show a
schema pattern.

The Python path still decides in the cases of ``FALLBACK_REASONS``, mostly
numbers, integers and characters the engine reads otherwise. Each one is
recorded as a ``fallback`` event in ``BIOHEADERS_ENGINE_TRACE``.

``set_engine("python")`` or ``BIOHEADERS_ENGINE=python`` (read once, at import)
selects the pure-Python reader instead, until it is removed. An engine that is
not installed, or is an incompatible version, raises ``EngineRequiredError`` (an
``ImportError``), also on ``import bioheaders``.
"""

import io
import itertools
import json
import os
import re
import stat
import sys
import warnings
from collections import deque
from contextlib import contextmanager, redirect_stderr, redirect_stdout

import yaml

from . import _integers
from ._integers import IntegerLimitError

#: The engine ABI this toolkit release was built against (exact match while 0.x).
REQUIRED_ABI = "0.8"

#: The engine support profile the toolkit reads with: ``family-1``, the
#: released contracts v0.3.0-v1.0.0 that ``bioheaders/schemas`` carries. Named
#: explicitly so a change of the binding's default cannot change what the
#: toolkit reads.
PROFILE = "family-1"

#: The FAIR-bioHeaders-Tools commit the engine is built from
#: (``.github/engine-pin.json``), named in the install hint.
ENGINE_COMMIT = "5520b3ed59087d26d45127b74e3854150a3ba73e"
#: Whether a published ``fair-bioheaders-tools`` release has ``REQUIRED_ABI``
#: (0.11.0 has). If not, the hint says to build the engine from ``ENGINE_COMMIT``.
ENGINE_RELEASED = True
#: The released versions with ``REQUIRED_ABI``, as in ``pyproject.toml``.
ENGINE_VERSIONS = ">=0.11.0,<0.12"
#: Bytes of a non-seekable input kept for replaying a failure's message.
REPLAY_LIMIT = 64 * 2**20
BACKENDS = ("python", "rust")


def _environment_bytes(name, default):
    """A byte count from environment variable ``name`` (a non-negative
    integer), else ``default``."""
    value = os.environ.get(name, "").strip()
    if not value:
        return default
    if not value.isdigit():
        raise ValueError(f"{name} must be a whole number of bytes, not {value!r}")
    return int(value)


#: Largest file ``gff3.header_report`` hands to the engine, for the GFF3 and
#: for the genome alike: each is read into memory whole (the Python path
#: streams them), and a genome path costs a second scan of the GFF3, the
#: first deciding whether the genome is read. A larger file, or a genome that
#: is not a regular file, takes the Python path (``size-limit``,
#: ``non-regular``). ``BIOHEADERS_ENGINE_HEADER_REPORT_LIMIT`` (bytes, read at
#: import) overrides the default of 256 MiB.
HEADER_REPORT_BUFFER_LIMIT = _environment_bytes(
    "BIOHEADERS_ENGINE_HEADER_REPORT_LIMIT", 256 * 2**20
)
#: The toolkit formats the engine writers read and write, and their engine
#: containers. JSON-LD and HTML microdata stay in Python.
FORMS = {
    "yaml": "metadata-yaml",
    "json": "metadata-json",
    "fasta": "fasta",
    "gfa": "gfa",
    "gff3": "gff3",
}
#: The engine's parent-set limits: at most this many parents, and labels (file
#: names) of at most this many UTF-8 bytes. Larger runs stay on the Python path.
LINKS_PARENT_LIMIT = 4096
LINKS_LABEL_LIMIT = 4096

_backend = "python"
_engines: dict = {}


def install_hint():
    """How to install an engine with ``REQUIRED_ABI``."""
    if ENGINE_RELEASED:
        return f"install it with: pip install 'fair-bioheaders-tools{ENGINE_VERSIONS}'"
    return (
        f"no fair-bioheaders-tools release has ABI {REQUIRED_ABI} yet, "
        f"so build it from FAIR-bioHeaders-Tools commit {ENGINE_COMMIT} (a Rust "
        "toolchain is needed): pip install 'fair-bioheaders-tools @ "
        "git+https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Tools"
        f"@{ENGINE_COMMIT}#subdirectory=crates/fair-bioheaders-tools-python'"
    )


class EngineRequiredError(ImportError):
    """The Rust engine is missing, or is not the version this toolkit needs."""


def _check_installed():
    try:
        import fair_bioheaders_tools
    except ImportError as error:
        raise EngineRequiredError(
            "the rust backend needs the fair-bioheaders-tools engine "
            f"(ABI {REQUIRED_ABI}); {install_hint()}"
        ) from error
    if fair_bioheaders_tools.ABI_VERSION != REQUIRED_ABI:
        raise EngineRequiredError(
            f"fair-bioheaders-tools {fair_bioheaders_tools.__version__} has engine ABI "
            f"{fair_bioheaders_tools.ABI_VERSION}; this toolkit needs ABI {REQUIRED_ABI}; "
            f"{install_hint()}"
        )
    return fair_bioheaders_tools


def set_engine(name):
    """Select the backend: ``"rust"`` or ``"python"``."""
    global _backend
    if name not in BACKENDS:
        raise ValueError(f"unknown engine {name!r}; use one of {', '.join(BACKENDS)}")
    if name == "rust":
        _check_installed()
    _backend = name


def engine():
    """The selected backend: ``"rust"`` (default) or ``"python"``."""
    return _backend


def active():
    return _backend == "rust"


#: Toolkit limit constants and the engine limits they set (FORMAT.md defaults).
_LIMITS = {
    "MAX_HEADER_BYTES": ("header_bytes", 2**20),
    "MAX_HEADER_LINES": ("header_lines", 10_000),
    "MAX_YAML_NODES": ("yaml_nodes", 20_000),
    "MAX_YAML_DEPTH": ("yaml_depth", 64),
    "MAX_METADATA_BYTES": ("metadata_bytes", 64 * 2**20),
}


def _native_engine(raised=()):
    """The engine for the current draft lane and toolkit limits (cached), with
    ``raised``, ``(engine limit, value)`` pairs, above them (``migrate
    --raise-limits``)."""
    import bioheaders

    from . import selection

    lanes = ("fht",) if selection.draft_support_enabled() else ()
    limits = tuple(
        (name, getattr(bioheaders, constant)) for constant, (name, _) in _LIMITS.items()
    )
    key = (lanes, limits, raised)
    if key not in _engines:
        defaults = {name: value for name, value in _LIMITS.values()}
        lower = {name: value for name, value in limits if value <= defaults[name]}
        higher = {name: value for name, value in limits if value > defaults[name]}
        for name, value in raised:
            lower.pop(name, None)
            higher[name] = value
        _engines[key] = _check_installed().Engine(
            PROFILE, draft_lanes=lanes, limits=lower, raise_limits=higher
        )
    return _engines[key]


def _initial():
    set_engine(os.environ.get("BIOHEADERS_ENGINE", "").strip().lower() or "rust")


# ----------------------------------------------------------------- input


class _Tee:
    """Read ``stream`` in chunks while keeping up to REPLAY_LIMIT bytes, and
    always its first ``head`` bytes (``_head_limit``: enough for the leading
    header block, which ``_header_block`` finds in them)."""

    def __init__(self, head=0):
        self.kept = bytearray()
        self.complete = True
        self.head = bytearray()
        self.head_size = head

    def keep(self, chunk):
        if len(self.head) < self.head_size:
            self.head += chunk[: self.head_size - len(self.head)]
        if self.complete:
            if len(self.kept) + len(chunk) > REPLAY_LIMIT:
                self.complete = False
                self.kept = bytearray()
            else:
                self.kept += chunk


class _GzipMagic(Exception):
    """A hook's input starts with the gzip magic. The Python readers take a
    hook's input as it is: the toolkit decompresses a file before the hook
    (``cli.open_input``), and never again. The engine sniffs the transport
    of whatever it is given, so it would decompress that input (again, for
    a gzip member inside a gzip file) and read what the Python reader does
    not. The Python reader reads it instead (``replay``: the whole input,
    nothing consumed from it lost)."""

    def __init__(self, replay):
        super().__init__("gzip magic")
        self.replay = replay


def _run(stream, operation, container, tee=None):
    """Run the engine on bytes, text or a readable stream.

    Returns ``(report, replay)`` where ``replay`` is the input bytes when they
    could be kept for replaying a failure, else None. ``tee`` (a ``_Tee``)
    keeps a stream's bytes; give one with a ``head`` to keep the leading
    header block of a stream over REPLAY_LIMIT. Raises ``_GzipMagic``, before
    the engine runs, for an input that starts with the gzip magic."""
    from . import read_chunks
    from .cli import _PrefixedStream
    from .faidx import GZIP_MAGIC

    fht = _native_engine()
    if isinstance(stream, (bytes, bytearray, memoryview)):
        data = bytes(stream)
        if data.startswith(GZIP_MAGIC):
            raise _GzipMagic(stream)
        return fht._run(operation, data, container), data
    if isinstance(stream, str):
        # Text cannot start with the magic: U+008B is two bytes in UTF-8.
        data = stream.encode("utf-8")
        return fht._run(operation, data, container), data
    tee = _Tee() if tee is None else tee
    chunks = read_chunks(stream)
    head = b""
    for chunk in chunks:
        head += chunk
        if len(head) >= len(GZIP_MAGIC):
            break
    if head.startswith(GZIP_MAGIC):
        raise _GzipMagic(_PrefixedStream(head, stream))
    with fht.stream(operation, container=container) as feed:
        for chunk in itertools.chain((head,) if head else (), chunks):
            tee.keep(chunk)
            feed.feed(chunk)
        report = feed.finish()
    # Replay a stream as a stream: the Python reader size-checks streams only.
    return report, (io.BytesIO(bytes(tee.kept)) if tee.complete else None)


def _head_limit():
    """Bytes of a stream ``_Tee`` keeps for its leading header block: the
    header lines' limit (``MAX_HEADER_BYTES``) plus 1 MiB of the comment,
    directive and blank lines that may be mixed in."""
    import bioheaders

    return bioheaders.MAX_HEADER_BYTES + 2**20


class _HeadEnd(Exception):
    """The kept head ran out before the header block ended."""


def _header_block(head, container):
    """The leading header block of a stream (its bytes before the first
    record) from ``head``, its first bytes: what the Python reader reads of
    it, apart from the late FHR lines it rejects (framing errors, which the
    engine reports too) and the checksum's digest. None when the block does
    not end within ``head``. A framing error the Python reader raises within
    the block is raised, as reading the whole stream raises it."""
    from . import END, sequence_parts

    marker = b";~" if container == "fasta" else b"#~"

    def chunks():
        yield bytes(head)
        raise _HeadEnd  # never the end of the input: the stream went on

    size = 0
    try:
        for kind, part in sequence_parts(chunks(), marker, container == "gff3"):
            if kind == END:
                return bytes(head[:size])
            size += len(part)
    except _HeadEnd:
        return None
    return None  # not reached: the input never ends within the head


class _Recorded:
    """A Python path run whose output (``print`` to standard output and
    error) was recorded, not written: its ``result``, and ``emit`` to write
    the output when the Python path's verdict stands."""

    def __init__(self, result, log):
        self.result = result
        self.log = log

    def emit(self):
        for name, text in self.log:
            getattr(sys, name).write(text)


class _Recorder(io.TextIOBase):
    def __init__(self, log, name):
        self.log = log
        self.name = name

    def writable(self):
        return True

    def write(self, text):
        self.log.append((self.name, text))
        return len(text)


def _recorded(run):
    """Call ``run`` with its output recorded (``_Recorded``). If it raises,
    the output is written first, as the Python path writes it before its
    error."""
    log = []  # (stream name, text) in order
    try:
        with (
            redirect_stdout(_Recorder(log, "stdout")),
            redirect_stderr(_Recorder(log, "stderr")),
        ):
            result = run()
    except BaseException:
        _Recorded(None, log).emit()
        raise
    return _Recorded(result, log)


def _errors(report, layers):
    return [
        d for d in report.diagnostics if d.severity == "error" and d.layer in layers
    ]


class MetadataYAMLError(yaml.YAMLError, ValueError):
    """A YAML (or JSON) rejection: both a ``yaml.YAMLError`` and a ``ValueError``,
    so a caller that catches either one catches it."""


def _json_error(message, text):
    """The ``json.JSONDecodeError`` of a JSON syntax error in ``text``."""
    place = re.search(r": line [0-9]+ column [0-9]+ \(char ([0-9]+)\)$", message)
    if place is None:
        return MetadataYAMLError(message)
    return json.JSONDecodeError(message[: place.start()], text, int(place.group(1)))


def _first_error(report):
    """The error of a rejected ``report`` to raise: the engine's first, but of
    several schema errors one about the record's own ``schema`` or
    ``schemaVersion``, which explains the others (a record that cites another
    header type's schema lacks that type's fields)."""
    first = report.first_error()
    if first is not None and first.layer == "schema":
        for diagnostic in _errors(report, ("schema",)):
            if diagnostic.json_pointer in ("/schema", "/schemaVersion"):
                return diagnostic
    return first


def _raise_engine(diagnostic, record=None, text=None):
    """Raise the engine's ``diagnostic`` as the exception class of its layer.
    ``record`` is the metadata it is about, when it could be read, and ``text``
    the JSON that could not."""
    from . import NonFiniteValueError, selection

    record = record if isinstance(record, dict) else {}
    if diagnostic.code == "V4.unsupported-version":
        schema = record.get("schema")
        parsed = selection.parse(schema)
        raise selection.UnsupportedSchemaVersion(schema, parsed[0] if parsed else "FHR")
    if diagnostic.rule == "R13":
        raise NonFiniteValueError(diagnostic.message)
    if diagnostic.layer == "schema":
        raise _validation_error(diagnostic, record)
    message = diagnostic.message.replace(
        "PyYAML refuses this flow collection",
        "a YAML [...] or {...} collection is nested too deeply or not written correctly",
    )
    if diagnostic.layer == "yaml" and diagnostic.header_line is not None:
        if " line " not in message:
            message += f" (line {diagnostic.header_line})"
    if diagnostic.code == "JSON.syntax" and text is not None:
        error = _json_error(message, text)
    else:
        error = (MetadataYAMLError if diagnostic.layer == "yaml" else ValueError)(
            message
        )
    error.layer = diagnostic.layer
    raise error


@contextmanager
def gzip_errors(path, source=None):
    """Report damaged gzip data of the input ``path`` as ``cli.open_input`` does:
    with the input's name, and before any other framing or YAML error, which the
    damaged data may have caused. ``source`` is the file the engine reads, when it
    is a copy of ``path``."""
    try:
        yield
    except ValueError as error:
        message, unnamed = str(error), "Invalid gzip input: "
        name = "<stdin>" if path == "-" else os.fspath(path)
        copied = f"Invalid gzip input {path if source is None else source}: "
        for start in (unnamed, copied):
            if message.startswith(start):
                reason = message[len(start) :]
                raise ValueError(f"Invalid gzip input {name}: {reason}") from None
        if getattr(error, "layer", None) in ("framing", "yaml"):
            _check_gzip(path if source is None else source, name)
        raise


def _check_gzip(source, name):
    """Raise the error of a damaged gzip file ``source``, if it is one."""
    from . import read_chunks
    from .cli import open_input

    if not os.path.isfile(source):
        return
    try:
        with open_input(source) as stream:
            for _ in read_chunks(stream):
                pass
    except ValueError as error:
        reason = str(error).replace(os.fspath(source), name, 1)
        raise ValueError(reason) from None


#: The engine's message for an older record with an extension field, which shows
#: the schema's own rule: ``{"pattern":"^x-"} is not allowed for "x-note"``.
_OLD_EXTENSION = re.compile(r'\{"pattern":"\^x-"\} is not allowed for (".*")$', re.S)
#: How the engine's message shows the rules against a line break in a value and
#: against a blank value.
_NO_LINE_BREAK = "should not be valid under {'pattern': '\\n'}"
_NOT_BLANK = r"does not match '[^\\t-\\r \\x1c-\\x1f"
#: How the engine's message shows the link rule of the v1.0.0 schemas (R14).
_LINK_PATTERN = "[Hh][Tt][Tt][Pp][Ss]?|[Ff][Tt][Pp]"


def _hint(diagnostic, path, record):
    """The toolkit's message where the engine's only shows a schema pattern or
    lacks the usual fix, else the engine's message."""
    from . import line_feed_message, old_extension_message, quoted_number_message
    from .jsonld import link_problem_message

    message = diagnostic.message
    value = record
    try:
        for part in path:
            value = value[part]
    except (KeyError, IndexError, TypeError):
        value = None
    if isinstance(value, str) and "does not match" in message:
        if _LINK_PATTERN in message:
            return link_problem_message(value) or message
    if isinstance(value, str) and message.endswith(_NO_LINE_BREAK):
        return f"{value!r} must not contain a line break"
    if isinstance(value, str) and _NOT_BLANK in message and not value.strip():
        return f"{value!r} must not be blank"
    if diagnostic.code == "R15.unknown-field" and isinstance(value, dict):
        for key in value:
            if "\n" in str(key) and message.startswith(f"unknown field {key!r}"):
                return line_feed_message(key)
    old = _OLD_EXTENSION.fullmatch(message)
    if old:
        return old_extension_message(json.loads(old.group(1)))
    number = isinstance(value, (int, float)) and not isinstance(value, bool)
    if number and message.endswith("is not of type 'string'"):
        if path and isinstance(path[-1], str) and path[-1] != "schemaVersion":
            return quoted_number_message(message)
    return message


def _validation_error(diagnostic, record):
    from jsonschema.exceptions import ValidationError

    path = deque()
    value = record
    for part in (diagnostic.json_pointer or "").split("/")[1:]:
        part = part.replace("~1", "/").replace("~0", "~")
        index = isinstance(value, list) or (value is None and part.isdigit())
        path.append(int(part) if index and part.isdigit() else part)
        try:
            value = value[path[-1]]
        except (KeyError, IndexError, TypeError):
            value = None
    validator = diagnostic.rule if diagnostic.rule in ("R4", "C1") else "pattern"
    message = _hint(diagnostic, path, record)
    if diagnostic.rule == "R4" and not message.startswith("R4:"):
        message = f"R4: {message}"
    return ValidationError(
        message, validator=validator, validator_value=True, path=path
    )


def _write_trace(record):
    """Append ``record`` to ``BIOHEADERS_ENGINE_TRACE`` when it names a file."""
    target = os.environ.get("BIOHEADERS_ENGINE_TRACE")
    if target:
        with open(target, "a", encoding="utf-8") as stream:
            stream.write(json.dumps(record) + "\n")


#: Why a command run with the engine selected took the Python path instead.
FALLBACK_REASONS = (
    "stdin",  # standard input
    "non-regular",  # an input that is not a regular file
    "unreadable",  # an input the toolkit could not read (OSError)
    "changed",  # an input that changed after the toolkit checked it (ValueError)
    "size-limit",  # more than HEADER_REPORT_BUFFER_LIMIT bytes
    "parent-limit",  # more than LINKS_PARENT_LIMIT parents
    "label-limit",  # a file name over LINKS_LABEL_LIMIT bytes, or undecodable
    "r17-only",  # a target whose only engine errors are header-family (R17)
    "engine-limit",  # an engine limit refused what the Python path accepts
    "inexact-message",  # a message (or parent reason) that is the engine's text
    "python-raises",  # the Python path raises (an unreadable parent)
    "argument-type",  # an argument the Python path refuses with its own error
    "divergence",  # an FHGM run touching a pinned divergence (decision 9, K3)
    "bundle-mismatch",  # the engine's FHGM contract is not the bundled one
    "integer-limit",  # an integer over Python's conversion limit, or a changed limit
    "python-number",  # an engine rejection only of numbers Python reads otherwise
    "missing-feature",  # an engine build without the ABI 0.5 W6 follow-up
    "surrogate",  # a string with a lone UTF-16 surrogate, which the engine cannot hold
    "gzip-magic",  # a hook input, verify stream or convert header block decoded to the gzip magic
    "not-json",  # a record that is not JSON data (a NaN or infinity, a non-string key)
)

#: The reference text for the ``not``/``contains`` "at most one annotates"
#: rule. The engine's port also emits it for a non-sequence ``derivedFrom``,
#: where the bundled contract's ``contains`` does not constrain the value.
VACUOUS_ANNOTATES_MESSAGE = (
    "more than one derivedFrom item has the relationship annotates"
)


def _vacuous_annotates_report(report):
    """Whether ``report`` carries the engine port's vacuous ``derivedFrom``
    cardinality finding for a non-sequence value (Tools-Python#31).

    The bundled FHGFF3 contract types ``derivedFrom`` as an array, so
    ``contains`` does not constrain a scalar and the enclosing ``not`` reports
    a second annotates item that is not there. The engine can call that report
    exact; the Python path reports the schema type finding instead and keeps an
    independent ``genomeReference`` link or no link form, so this report is
    the engine's text, not the reference's (``inexact-message``).
    """
    schema = report.get("schema") or {}
    link = report.get("genome_link") or {}
    message = schema.get("message") or ""
    return (
        schema.get("ok") is False
        and "derivedFrom" in message
        and "is not of type 'array'" in message
        and link.get("ok") is False
        and link.get("message") == VACUOUS_ANNOTATES_MESSAGE
    )


#: Python's whole message for an integer over its int/str conversion limit
#: (reading text, with the length; or writing an int), exactly as the engine
#: reports it. Matched in full, so that no other text (a genome name in a
#: message) can match it.
PY_INT_LIMIT_TEXT = re.compile(
    r"Exceeds the limit \([0-9]+ digits\) for integer string conversion"
    r"(?:: value has [0-9]+ digits)?"
    r"; use sys\.set_int_max_str_digits\(\) to increase the limit"
)


def stale_int_limit(value):
    """Whether ``value``, an engine ``gff3_header_report`` (its ``yaml``
    layer failed) or a ``verify-links`` parent's ``unread`` reason, is
    exactly Python's message for an integer over its default int/str
    conversion limit. Those engine readings model the toolkit's reader as
    bound by that limit, which it no longer is (it reads integers exactly up
    to ``MAX_INTEGER_DIGITS`` digits, R13), so such a result is not the
    Python path's and that path runs instead (a traced ``integer-limit``
    fallback)."""
    if isinstance(value, dict):
        layer = value.get("yaml")
        if not isinstance(layer, dict) or layer.get("ok") is not False:
            return False
        value = layer.get("message")
    return isinstance(value, str) and PY_INT_LIMIT_TEXT.fullmatch(value) is not None


def has_feature(name):
    """Whether the installed engine has a feature added without an ABI change:
    the ABI 0.5 W6 follow-ups ``"fhgm_bundle"`` and ``"parent_reference"``
    (``ParentRow.reference``), or ``"validate_whole"``, the
    ``"validate-whole"`` operation (FAIR-bioHeaders-Tools specs/018). An
    engine built before them reports the same ABI and version, so the pinned
    commit is not proof. Without the first two the Python path runs (a traced
    ``missing-feature`` fallback); without ``validate_whole`` the read hooks
    use the engine's ``verify`` as before."""
    fht = _check_installed()
    if name == "validate_whole":
        return "validate-whole" in getattr(fht, "OPERATIONS", ())
    if name == "fhgm_bundle":
        return callable(getattr(fht, "fhgm_bundle", None))
    if name == "parent_reference":
        row = getattr(fht, "ParentRow", None)
        return "reference" in getattr(row, "__dataclass_fields__", {})
    raise ValueError(f"unknown engine feature {name!r}")


def python_int_limit(value):
    """Whether ``value`` (engine metadata) holds what the toolkit's readers
    report as R13's limit outcome: an integer over ``MAX_INTEGER_DIGITS``
    digits, or long integers over ``MAX_INTEGER_DIGITS_TOTAL`` digits in
    total (``_integers.exceeds_limits``). The engine keeps such integers
    exactly; the Python reader raises ``IntegerLimitError``, so the Python
    path runs instead (a traced ``integer-limit`` fallback). Shorter
    integers, also those over Python's own int/str conversion limit, are
    read and printed exactly by both paths (``bioheaders._integers``), so the
    engine's reading stands."""
    return _integers.exceeds_limits(value)


def trace_fallback(command, reason):
    """Record that ``command`` took the Python path (event ``fallback``, one
    of FALLBACK_REASONS). Not a divergence: the result is the Python path's."""
    assert reason in FALLBACK_REASONS, reason
    _write_trace({"event": "fallback", "command": command, "reason": reason})


def _unchecked(command, diagnostic=None):
    """Record that the engine's result stood without the Python reader's
    check because the input could not be read again (a stream over
    REPLAY_LIMIT whose header block did not fit the kept head, or whose
    engine errors are framing errors outside it): event ``unchecked``."""
    _write_trace(
        {
            "event": "unchecked",
            "command": command,
            "code": diagnostic.code if diagnostic is not None else None,
            "message": diagnostic.message if diagnostic is not None else None,
        }
    )


#: The engine's YAML diagnostics for scalars the Python reader reads: a
#: number with an exponent beyond 64 bits (``1.0e-9223372036854775808``,
#: which Python reads as ``0.0``) and a quoted escape of a UTF-16 surrogate
#: (``"\ud800"``, or a surrogate pair), which Python keeps as lone
#: surrogates and which no engine string can hold. With each, the fallback
#: reason the Python path's run gets when its verdict stands.
_PYTHON_READS = (
    (re.compile(r"cannot read the number '"), "python-number"),
    (
        re.compile(
            r"while parsing a quoted scalar, found invalid Unicode character "
            r"escape code$"
        ),
        "surrogate",
    ),
)


def python_reads(errors):
    """The fallback reason when every one of ``errors`` is the engine
    failing to read a scalar the Python reader reads (``_PYTHON_READS``),
    else None. The Python path's run then decides: its validation goes
    through the engine on its own reading (``validate``), so a decision-9
    difference still stands."""
    reasons = set()
    for diagnostic in errors:
        if diagnostic.layer != "yaml" or diagnostic.code != "YAML.syntax":
            return None
        for pattern, reason in _PYTHON_READS:
            if pattern.match(diagnostic.message):
                reasons.add(reason)
                break
        else:
            return None
    if not reasons:
        return None
    return "surrogate" if "surrogate" in reasons else "python-number"


def _read_failed(record, python_reader, replay, errors, command):
    """A read hook's engine rejection (``errors``, framing or YAML): the
    engine's error, unless it failed only to read scalars the Python reader
    reads (``python_reads``), whose reading is then installed in ``record``."""
    reason = python_reads(errors)
    if reason is not None and replay is not None:
        trace_fallback(command, reason)
        return _install(record, python_reader(replay).__dict__)
    if reason is not None:
        _unchecked(command, errors[0])
    text = b"" if replay is None else replay
    text = text.getvalue() if isinstance(text, io.BytesIO) else text
    _raise_engine(errors[0], text=text.decode("utf-8", "replace"))


def _metadata(report):
    """Engine metadata as the Python reader returns it."""
    return report.metadata


# --------------------------------------------------------- the read hooks


def input_header(record, stream, prefix, gff3, python_reader):
    """``fhr._input_header`` through the engine (framing and YAML only).
    ``python_reader`` reads bytes into a new record and returns it."""
    container = "fasta" if prefix == ";~" else ("gff3" if gff3 else "gfa")
    # The engine's validate is header-only (decision of 2026-11-28); the Python
    # reader frames the whole input and rejects a late FHR line (R10). The
    # engine's validate-whole frames and decodes the whole input as verify
    # does, without its digest (FAIR-bioHeaders-Tools specs/018); an engine
    # without it reads with verify, whose checksum result is ignored. Either
    # way only the framing and YAML errors are used here, as the Python reader
    # does.
    operation = "validate-whole" if has_feature("validate_whole") else "verify"
    tee = _Tee(_head_limit())
    try:
        report, replay = _run(stream, operation, container, tee)
    except _GzipMagic as plain:
        trace_fallback("input-header", "gzip-magic")
        return _install(record, python_reader(plain.replay).__dict__)
    if replay is None and not _errors(report, ("framing",)) and tee.head:
        # A stream over REPLAY_LIMIT: without framing errors (such as a late
        # FHR line), the Python reader reads its header block as the whole.
        block = _header_block(tee.head, container)
        replay = None if block is None else io.BytesIO(block)
    errors = _errors(report, ("framing", "yaml"))
    if errors:
        return _read_failed(record, python_reader, replay, errors, "input-header")
    return _install_read(record, report, replay, python_reader, "input-header")


def input_metadata(record, stream, json_input, python_reader):
    """``fhr.input_yaml`` / ``fhr.input_json`` through the engine.
    ``python_reader`` reads bytes into a new record and returns it."""
    container = "metadata-json" if json_input else "metadata-yaml"
    try:
        report, replay = _run(stream, "validate", container)
    except _GzipMagic as plain:
        trace_fallback("input-metadata", "gzip-magic")
        return _install(record, python_reader(plain.replay).__dict__)
    errors = _errors(report, ("framing", "yaml"))
    if errors:
        return _read_failed(record, python_reader, replay, errors, "input-metadata")
    return _install_read(record, report, replay, python_reader, "input-metadata")


def _install_read(record, report, replay, python_reader, command):
    """Install the engine's metadata, or, for an integer over Python's limit,
    the Python reader's own reading of the bytes (which raises for a
    decimal literal). With the bytes gone the engine's reading stands
    (traced ``unchecked``)."""
    metadata = _metadata(report)
    if python_int_limit(metadata):
        if replay is None:
            _unchecked(command)
        else:
            trace_fallback(command, "integer-limit")
            return _install(record, python_reader(replay).__dict__)
    return _install(record, metadata)


def _install(record, metadata):
    if not isinstance(metadata, dict):
        raise ValueError("FHR metadata must be an object with string keys")
    # The engine's integers are exact at any length; make them print so.
    _integers.settle(metadata)
    record.__dict__.clear()
    record.__dict__.update(metadata)


#: A UTF-16 surrogate code point: Python strings may hold one alone (a
#: ``"\ud800"`` YAML escape), engine strings never.
_SURROGATE = re.compile("[\ud800-\udfff]")


def _has_surrogate(value):
    """Whether ``value`` (a record) holds a string or key with a surrogate."""
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            stack.extend(item.keys())
            stack.extend(item.values())
        elif isinstance(item, (list, tuple)):
            stack.extend(item)
        elif isinstance(item, str) and _SURROGATE.search(item):
            return True
    return False


def validate(record, python_validate):
    """``fhr.fhr_validate`` through the engine (selection, schema, R4, C1).

    Success needs the engine's ``valid`` outcome: every required layer passed.
    Any other outcome (an error in any layer, including a framing-layer limit
    such as ``metadata_bytes`` on the serialised record, or a required layer
    that did not run) raises the engine's first error."""
    data = record.__dict__
    if _has_surrogate(data):
        # Read from a "\ud800" escape: no engine string can hold it.
        trace_fallback("validate", "surrogate")
        return python_validate()
    if python_int_limit(data):
        # Over the toolkit's R13 integer limit: the Python path's limit outcome.
        trace_fallback("validate", "integer-limit")
        return python_validate()
    try:
        # Integers of any length are written exactly; the engine reads them so.
        text = _integers.dumps(data, allow_nan=False)
    except IntegerLimitError:
        raise  # a limit outcome, never a not-json fallback
    except (TypeError, ValueError):
        # Not JSON data (a NaN or infinity, a non-string key): the Python
        # checks report it.
        trace_fallback("validate", "not-json")
        return python_validate()
    report = _native_engine()._run("validate", text.encode("utf-8"), "metadata-json")
    if report.valid:
        return None
    error = _first_error(report)
    if error is None:  # not reachable: a non-valid outcome carries an error
        raise ValueError(f"metadata validation outcome: {report.outcome}")
    _raise_engine(error, data)


def python_reading_passes(report):
    """Whether the engine passes, as Python reads it, the record it rejected:
    every error of ``report`` is in a layer ``validate`` judges, and the
    engine's ``validate`` of the report's metadata (whose decimals are
    already Python's floats) as JSON is valid. The rejection
    then came only from header numbers Python reads as other values
    (``0.99999999999999999999`` is ``1.0``, an integer; ``1.0e-400`` is
    ``0.0``), not from a deliberate decision-9 difference, so the Python
    path's acceptance stands (a traced ``python-number`` fallback)."""
    record = report.metadata
    if not isinstance(record, dict) or python_int_limit(record):
        return False
    try:
        text = _integers.dumps(record, allow_nan=False)
    except IntegerLimitError:
        raise  # a limit outcome, never the engine's verdict
    except (TypeError, ValueError):
        return False
    again = _native_engine()._run("validate", text.encode("utf-8"), "metadata-json")
    if not again.valid:
        return False
    judged = {name for name, layer in again.layers.items() if layer.status == "pass"}
    errors = [d for d in report.diagnostics if d.severity == "error"]
    return bool(errors) and all(d.layer in judged for d in errors)


def _python_verdict(report):
    """The fallback reason when the Python path's acceptance of a record the
    engine rejected (``report``) stands, else None: ``python_reads`` when
    the engine only failed to read scalars Python reads, else
    ``python-number`` when ``python_reading_passes``."""
    reason = python_reads([d for d in report.diagnostics if d.severity == "error"])
    if reason is not None:
        return reason
    return "python-number" if python_reading_passes(report) else None


def _verify_failed(report, python_verify, announce):
    """Raise the engine's first error for a report that is not ``valid``, after
    ``announce`` has seen the record. Returns ``(reason, run)`` instead when the
    Python path must decide: the record holds an integer over the toolkit's
    limit, or the engine only failed to read scalars Python reads
    (``_python_verdict``). ``run`` is then the Python path's ``_Recorded`` run,
    whose output the caller emits."""
    metadata = report.metadata
    if isinstance(metadata, dict) and python_int_limit(metadata):
        reason = "integer-limit"
    else:
        reason = _python_verdict(report)
    if reason is None:
        _verify_engine_error(report, announce)
    if python_verify is None:
        _unchecked("verify", report.first_error())
        _verify_engine_error(report, announce)
    return reason, _recorded(python_verify)


def _python_verify_run(report, replay, tee, container, python_verify):
    """How to run the Python path's ``verify`` again on a stream the engine
    read: on the kept bytes (``replay``), else, for a stream over
    REPLAY_LIMIT, on its header block from the kept head, with the engine's
    digest of the whole for the checksum check. None when neither can
    stand for the whole input: the head did not hold the block, the engine
    has no digest, or a framing error (such as a late FHR line) lies
    outside the block. Reading the block raises the Python reader's own
    framing error in it."""
    if replay is not None:
        return lambda: python_verify(replay)
    checksum = report.checksum
    computed = None if checksum is None else checksum.computed
    if computed is None or _errors(report, ("framing",)) or not tee.head:
        return None
    block = _header_block(tee.head, container)
    if block is None:
        return None
    return lambda: python_verify(io.BytesIO(block), computed)


def verify(path, kind, open_input, python_verify, announce):
    """The ``verify`` command's scan, parse, validation and checksum through the
    engine. Returns ``(metadata, warnings)`` for the CLI's output, where
    ``warnings`` are the engine's R11 and FHGFF3 directive warnings in order.

    ``python_verify(replay=None, computed=None)`` is the Python path's
    ``verify`` with its output: it reads ``replay`` (a stream) or else
    ``path``, compares the checksum with ``computed`` when given (the
    engine's digest, for a stream's header block), and returns the record.
    It runs only for a record with an integer over Python's limit
    (``integer-limit``) or with scalars the engine cannot read that Python
    reads (``python-number``, ``surrogate``; see ``_python_verdict``); its
    output is then written and None returned. Any other rejection raises the
    engine's error, after ``announce(metadata)``."""
    container = {"fasta": "fasta", "gfa": "gfa", "gff3": "gff3"}[kind]
    if path != "-" and os.path.isfile(path):
        # The engine reads (and decompresses) the file itself: no Python loop.
        report = _native_engine().verify(path, container=container)
        over = report.valid and python_int_limit(report.metadata)
        python = python_verify
    else:
        tee = _Tee(_head_limit())
        with open_input(path) as stream:
            try:
                report, replay = _run(stream, "verify", container, tee)
            except _GzipMagic as plain:
                # open_input has decompressed the input already: a gzip
                # member inside it is data to the Python reader.
                replay = plain.replay
                trace_fallback("verify", "gzip-magic")
                _recorded(lambda: python_verify(replay)).emit()
                return None
        over = report.valid and python_int_limit(report.metadata)
        python = None
        if not report.valid or over:
            python = _python_verify_run(report, replay, tee, container, python_verify)
    if over:
        if python is None:
            _unchecked("verify")
        else:
            trace_fallback("verify", "integer-limit")
            _recorded(python).emit()  # raises the Python reader's error
            return None
    if not report.valid:
        reason, run = _verify_failed(report, python, announce)
        trace_fallback("verify", reason)
        run.emit()
        return None
    warnings = [
        d.message
        for d in report.warnings()
        if d.code in ("R11.record-marker", "FHGFF3.directive-mismatch")
    ]
    return report.metadata, warnings


def _verify_engine_error(report, announce):
    """Raise the engine's first error of a report that is not ``valid``."""
    error = _first_error(report)
    metadata = report.metadata
    if isinstance(metadata, dict) and error.layer not in ("framing", "yaml"):
        announce(metadata)
    if error.layer == "checksum" and error.code == "R3.checksum-mismatch":
        raise ValueError("Checksum verification failed")
    _raise_engine(error, metadata)


def strip(path, kind, output):
    """``strip`` of a file (a path, or a binary stream) through the engine (framing only), writing
    the plain payload to ``output`` (a binary file object, or a path such as
    the null device). Payload bytes already written before a late rejection
    stay in ``output``, so the caller's writer must discard it
    (``write_output`` does)."""
    result = _native_engine().strip(path, container=kind, output=output)
    if not result.stripped:
        _raise_engine(result.diagnostic)
    return result


class Fallback:
    """``verify_parent_links``'s answer when the Python path must decide:
    its ``reason`` (one of FALLBACK_REASONS) and, when the Python target
    checks already ran and their verdict stands, ``run`` (``_Recorded``:
    their ``(data, scan)`` and output), for the caller to go on from."""

    def __init__(self, reason, run=None):
        self.reason = reason
        self.run = run


def verify_parent_links(target, kind, parents, require_all, python_target, announce):
    """``verify-links`` verdicts through the engine.

    ``target`` is the target file's path and ``parents`` holds ``(label,
    path, container)`` tuples, each path a regular file the engine reads in
    chunks (ABI 0.6), never whole. A file the engine cannot open or read is
    ``Fallback("unreadable")`` (the Python path then fails with its own
    text). One the engine refuses (``ValueError``: no longer a regular
    file, or replaced by another file during the call) changed after the
    caller checked it and is ``Fallback("changed")``. Nothing has been
    printed then. Returns the engine's ``ParentLinkReport`` when the target
    is valid. When it is not, raises the engine's first target error, after
    ``announce(metadata)``. Returns a
    ``Fallback`` instead, for the caller to keep the Python path:
    ``r17-only`` when the target's only errors are header-family errors
    (R17, ``family`` layer), which ``verify-links`` has never applied
    (``verify`` does), ``integer-limit`` for a target holding an integer
    over Python's limit, and, with the Python target checks' run,
    ``python-number`` or ``surrogate`` for a target the Python reader
    accepts whose rejection came only from scalars Python reads otherwise
    (``_python_verdict``)."""
    try:
        report = _native_engine().verify_parent_links(
            target, parents, require_all=require_all, target_container=kind
        )
    except OSError:
        return Fallback("unreadable")
    except ValueError:
        # The caller passed only regular files, so the engine's ValueError
        # means one changed since: it is now a directory, FIFO or device, or
        # it was replaced (another file at the path) during the call.
        return Fallback("changed")
    if not report.target.valid:
        errors = [d for d in report.target.diagnostics if d.severity == "error"]
        if errors and all(
            d.layer == "family" and d.code != "R11.raw-record-marker" for d in errors
        ):
            return Fallback("r17-only")
        reason, run = _verify_failed(report.target, python_target, announce)
        return Fallback(reason, run)
    if python_int_limit(report.target.metadata):
        return Fallback("integer-limit")
    return report


#: ``FHGMReport`` attributes the engine's FHGM report carries, as the same values.
FHGM_LAYERS = (
    "model",
    "header",
    "checksum",
    "feature",
    "feature_reason",
    "rule",
    "reason",
    "base",
    "base_sha256",
    "records",
    "pointers",
    "history",
    "rules",
    "snapshots",
)


def _same_fhgm_bundle(entry, contract):
    """Whether the engine's FHGM bundle for ``contract`` is the one the Python
    path would judge with: the same registry entry, the same base registry
    (every row's ref, schema URLs and digest) and, file by file, the same
    artifact and base bytes (their SHA-256)."""
    import hashlib

    from . import fhgm  # local: fhgm imports this module

    def digest(raw):
        return hashlib.sha256(raw).hexdigest()

    try:
        engine = _check_installed().fhgm_bundle(contract)
        if engine["entry"] != entry:
            return False
        shipped = engine["sha256"]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            artifacts = engine["entry"].get("files") or {}
            for kind, row in artifacts.items():
                name, raw, _ = fhgm.pinned(kind)
                if name != row.get("file") or digest(raw) != shipped.get(name):
                    return False
            rows = fhgm.base_registry()
            if rows != (engine["entry"].get("bases") or []):
                return False
            for row in rows:
                raw, _ = fhgm.base_bytes(row)
                if digest(raw) != shipped.get(row["file"]):
                    return False
    except (
        fhgm.FHGMLaneError,
        AttributeError,
        KeyError,
        TypeError,
        ValueError,
        OSError,
    ):
        return False
    return True


def fhgm_check_models(data, predecessors, report, entry):
    r"""``fhgm.check_models`` through the engine (ABI 0.5): ``report`` (the
    Python path's fresh ``FHGMReport``, its label, contract and disclosure
    set) filled with the engine's layers, or None, with a traced
    ``fallback``, when the Python path must run instead.

    It is called after the Python path's own gate, contract selection,
    historical-replay warning and digest checks, so those stay the Python
    path's; the engine runs with the lane open and the selected contract
    (``entry``). The fallbacks are ``argument-type`` (a carrier or a
    predecessor that is not ``bytes`` or ``bytearray``, or predecessors that
    are not a list or tuple, which the Python path reads in its own way),
    ``bundle-mismatch`` (the engine's FHGM bundle is not this package's: its
    registry entry, any artifact or base file's bytes, or the label,
    contract or disclosure it reports),
    ``python-raises`` (the Python path raises),
    ``engine-limit``, ``inexact-message`` (a message that is the engine's
    text) and ``divergence``. A ``divergence`` is a run touching a pinned
    divergence: decision 9's ECMA-262 ``\s`` or ``.``, K3's Unicode data,
    a ``repr`` judged on another Unicode version than this interpreter's, or
    a header number whose exact value is not the one Python reads
    (``python-number``). An engine without ``fhgm_bundle`` falls back as
    ``missing-feature``. The engine marks an integer over Python's default
    4,300-digit limit as ``python-number``, a divergence, so such a run takes
    the Python path, whose reader keeps it exactly (R13)."""
    command = "fhgm-check-models"
    blobs = (bytes, bytearray)
    if (
        not isinstance(data, blobs)
        or not isinstance(predecessors, (list, tuple))
        or not all(isinstance(prior, blobs) for prior in predecessors)
    ):
        trace_fallback(command, "argument-type")
        return None
    if not has_feature("fhgm_bundle"):
        trace_fallback(command, "missing-feature")
        return None
    native = _native_engine()
    contract = "native" if entry.get("status") == "released" else "draft"
    # The engine carries its own copy of the registry and of every file it
    # names; any difference from this package's (a changed or extra row, a
    # drifted base or schema, a missing file) is the Python path's to report.
    if not _same_fhgm_bundle(entry, contract):
        trace_fallback(command, "bundle-mismatch")
        return None
    result = native.fhgm_check_models(
        data, list(predecessors), enabled=True, contract=contract
    )
    if result.status != "report":
        # Every raise falls back, marked or not: the Python path raises its
        # own exception (or, after a marked divergence, reports).
        reason = {"limit": "engine-limit"}.get(result.status, "python-raises")
        trace_fallback(command, reason)
        return None
    layers = result.report
    if (
        layers["label"] != report.label
        or layers["contract"] != report.contract
        or layers["disclosure"] != report.disclosure
    ):
        trace_fallback(command, "bundle-mismatch")
        return None
    if result.effective_divergences:
        # A pinned divergence touched (decision 9's `\s` or `.`, K3's
        # Unicode data, or a `repr` on another Unicode version): the
        # reference may decide otherwise.
        trace_fallback(command, "divergence")
        return None
    for name in FHGM_LAYERS:
        setattr(report, name, layers[name])
    return report


# ---------------------------------------------------------------- writers


class _Announced:
    """A binary output that calls ``announce`` once, before its first write.

    The engine writes nothing until it has computed and validated the
    stamped header, which is where the Python path prints its
    required-value warnings, so they come at the same point."""

    def __init__(self, stream, announce):
        self.stream = stream
        self.announce = announce

    def write(self, data):
        if self.announce is not None:
            announce, self.announce = self.announce, None
            announce()
        return self.stream.write(data)


def _limit(diagnostic):
    return diagnostic.code.startswith("LIMIT.")


def combine(
    metadata, metadata_format, sequence, kind, output, announce, python, record
):
    """``combine`` of a regular-file sequence through the engine (ABI 0.3): the
    engine reads ``metadata`` (a path in ``metadata_format``), strips and
    hashes ``sequence`` once, validates the stamped record and then writes
    the combined file into ``output`` (a binary file object), calling
    ``announce`` just before the first byte.

    Returns None when the engine wrote the file. For an engine limit, or a
    scalar the engine cannot read that Python reads (``python_reads``), it
    returns ``python()``, the Python path's ``(lead, header)``, for the caller
    to write the Python way (a traced ``engine-limit``, ``python-number`` or
    ``surrogate`` fallback). Any other rejection raises the engine's error.

    ``metadata`` may also be the record as JSON bytes, which cannot hold a lone
    surrogate of ``record``: that too is the Python path's (``surrogate``)."""
    if isinstance(metadata, bytes) and _has_surrogate(record):
        trace_fallback("combine", "surrogate")
        return python()
    stream = _Announced(output, announce)
    result = _native_engine().combine(
        metadata,
        sequence,
        metadata_container=FORMS[metadata_format],
        container=kind,
        output=stream,
    )
    if result.written:
        return None
    diagnostic = result.diagnostic
    reason = "engine-limit" if _limit(diagnostic) else python_reads([diagnostic])
    if reason is not None:
        trace_fallback("combine", reason)
        return python()
    _raise_engine(diagnostic, record)


def convert(record, output_format, python):
    """``convert``'s output text through the engine (ABI 0.3): it writes the
    ``record`` (an ``fhr``), already read and validated, in ``output_format``.
    The record goes as JSON, so its source (a file, a pipe, JSON-LD) does not
    matter. ``python`` (the Python writer) gives the text for an engine limit or
    a lone surrogate, which no engine string holds (traced fallbacks)."""
    if _has_surrogate(record.__dict__):
        trace_fallback("convert", "surrogate")
        return python()
    source = _integers.dumps(record.__dict__).encode("utf-8")
    result = _native_engine().convert(
        source, from_container="metadata-json", to=FORMS[output_format]
    )
    if result.written:
        return result.output.decode("utf-8")
    if _limit(result.diagnostic):
        trace_fallback("convert", "engine-limit")
        return python()
    _raise_engine(result.diagnostic, record.__dict__)


def vital_stats(source):
    """``metadata --stats-from`` statistics through the engine (ABI 0.3):
    ``(vitalStats, warnings)`` as ``metadata.fasta_stats`` returns them, the
    FASTA (a path or a binary stream) read streaming."""
    result = _native_engine().vital_stats(source)
    if result.status == "computed":
        warnings = [f"--stats-from: {w}" for w in result.warnings]
        return result.values, warnings
    if result.diagnostic is not None:
        _raise_engine(result.diagnostic)
    raise ValueError(f"--stats-from: {result.message}")


def header_report(path, genome, python):
    """``gff3.header_report(path, genome)`` through the engine (ABI 0.4): the
    reference's dict, or ``python()`` (the Python report) with a traced
    ``fallback`` where the engine's result would not be the reference's in
    full: an argument the Python path refuses (``argument-type``: a bytes
    path or a tuple genome), standard input (``stdin``), a non-regular or
    unreadable GFF3 or genome (``non-regular``, ``unreadable``; the Python
    path then raises its own error or reads the stream itself), a GFF3 or
    genome over ``HEADER_REPORT_BUFFER_LIMIT`` (``size-limit``), a
    message that is the engine's text (``inexact-message``: a PyYAML syntax
    error, a deflate-data failure, the port's vacuous ``derivedFrom``
    cardinality finding for a non-sequence value — see
    ``_vacuous_annotates_report``), an input the Python path raises on
    (``python-raises``, so the caller gets Python's exception: an unreadable
    genome), a report the engine marks ``reference_raises`` (the same
    ``python-raises`` trace, but the Python path's own outcome is returned,
    which may be its exception or, since Tools-Python#31, the structured
    report for a malformed ``derivedFrom``), and an engine limit
    (``engine-limit``), and a report holding Python's message for an
    integer over its default conversion limit, by which the engine reads
    (``integer-limit``, ``stale_int_limit``)."""
    command = "gff3-header-report"

    def text_path(value):
        try:
            return isinstance(os.fspath(value), str)
        except TypeError:
            return False

    # Arguments the Python path refuses (a bytes path, a tuple genome)
    # keep its own error.
    if not text_path(path) or (genome is not None and not text_path(genome)):
        trace_fallback(command, "argument-type")
        return python()
    # The GFF3, then the genome: each must be a regular file the engine can
    # read whole. A FIFO or standard input could be read only once, and the
    # Python path must still be able to read it.
    # A genome whose name the reference does not read ("unsupported file
    # type") is never opened by either path, so it needs no check.
    genome_read = genome is not None and (
        _check_installed().container_for_name(genome) is not None
    )
    for value in (path, genome if genome_read else None):
        if value is None:
            continue
        if os.fspath(value) == "-":
            trace_fallback(command, "stdin")
            return python()
        try:
            info = os.stat(value)
        except OSError:
            trace_fallback(command, "unreadable")
            return python()
        if not stat.S_ISREG(info.st_mode):
            trace_fallback(command, "non-regular")
            return python()
        if info.st_size > HEADER_REPORT_BUFFER_LIMIT:
            trace_fallback(command, "size-limit")
            return python()
    try:
        result = _native_engine().gff3_header_report(path, genome)
    except OSError:
        # The genome could not be read: the Python path raises its own error.
        trace_fallback(command, "unreadable")
        return python()
    if result.status == "report" and stale_int_limit(result.report):
        # The engine read an integer by Python's default limit.
        trace_fallback(command, "integer-limit")
        return python()
    if result.status == "report" and not _vacuous_annotates_report(result.report):
        return result.report
    if result.reference_raises is not None:
        # The pinned engine marks where its reference model raises (a truthy
        # non-iterable derivedFrom). The Python path is authoritative and may
        # now report instead; either way its outcome is returned.
        reason = "python-raises"
    else:
        reason = {
            "report": "inexact-message",
            "raised": "python-raises",
            "limit": "engine-limit",
        }[result.status]
    trace_fallback(command, reason)
    return python()


_initial()
