# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Opt-in Rust engine backend for the Phase 1 read paths (Project 14).

The default backend is the pure-Python reader, unchanged. ``set_engine("rust")``
or ``BIOHEADERS_ENGINE=rust`` (read once, at import) routes reading, validating
and verifying FASTA, GFA, FHP-FASTA and FHGFF3 headers and YAML/JSON metadata
through the ``fair-bioheaders-tools`` engine, as are the ``strip`` and
``verify-links`` commands' framing, checksums and parent-link verdicts (ABI
0.2). Since ABI 0.5 ``verify-links`` reads every parent as the Python reader
does from the engine's single scan of it (``ParentRow.reference``), so its
``derivedFrom`` and ``genomeReference`` (D-08) comparisons are the Python
path's own over the same values, and the opt-in FHGM model checks
(``fhgm.check_models``) run in the engine. Since ABI 0.6 the engine reads
the ``verify-links`` target and parents by path, in chunks, so no run is too
large for it. Writers (including ``strip``'s
atomic and BGZF output), exports, assessment, JSON-LD and microdata stay in
Python. So do the ``verify-links`` runs the engine does not cover, such as
non-regular inputs and parents the Python reader raises on. Since ABI 0.3
the writers go through it too: ``combine``'s checksum stamping and output
bytes, ``convert``'s JSON, YAML and FASTA/GFA/GFF3 header output, and
``metadata --stats-from``'s statistics. They stay in Python for standard
input, BGZF (``.gz``/``.bgz``) output, the JSON-LD and HTML forms,
``convert`` inputs over ``CONVERT_BUFFER_LIMIT``, and inputs an engine limit
refuses that the Python path accepts. Each such fallback is recorded as a
``fallback`` event in ``BIOHEADERS_ENGINE_TRACE`` (``FALLBACK_REASONS``).

With the engine selected, verdicts, checksums and metadata values come from the
engine. When the engine reports a failure and the input can be read again, the
Python reader is replayed on the same bytes so that the exception class, its
message and a schema error's ``json_path`` stay exactly as they were; where the
Python reader accepts what the engine rejects (the deliberate decision-9
changes: ECMA-262 ``pattern`` and deterministic ``format: uri``), an
engine-derived exception of the same class is raised instead. Selecting the
engine when it is not installed, or is an incompatible version, raises
``ImportError``; there is no silent fallback.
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
from contextlib import redirect_stderr, redirect_stdout

from . import _integers

#: The engine ABI this toolkit release was built against (exact match while 0.x).
REQUIRED_ABI = "0.6"
#: The FAIR-bioHeaders-Tools commit the engine is built from
#: (``.github/engine-pin.json``), named in the install hint.
ENGINE_COMMIT = "b1f1468eee8a6594a2d699137780fcca90faa74a"
#: Whether a published ``fair-bioheaders-tools`` release has ``REQUIRED_ABI``
#: (0.6.0 on PyPI has ABI 0.6). Until one does, the hint says to build the
#: engine from ``ENGINE_COMMIT``.
ENGINE_RELEASED = True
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


#: Bytes of ``convert`` input handed to the engine in memory. A YAML or JSON
#: metadata file is passed whole (its size on disk is checked first); a
#: FASTA/GFA/GFF3 input passes only its leading header block (the bytes
#: before the first record, decompressed and read as a stream; the toolkit
#: has already read the whole file), so its size does not matter. The engine
#: holds about two to three times what it is given while converting. Larger
#: inputs stay on the Python path (``size-limit``).
#: ``BIOHEADERS_ENGINE_CONVERT_LIMIT`` (bytes, read at import) overrides the
#: default of 64 MiB, the toolkit's metadata size limit.
CONVERT_BUFFER_LIMIT = _environment_bytes("BIOHEADERS_ENGINE_CONVERT_LIMIT", 64 * 2**20)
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
        return "install it with: pip install fair-bioheaders-tools"
    return (
        f"no fair-bioheaders-tools release has ABI {REQUIRED_ABI} yet, "
        f"so build it from FAIR-bioHeaders-Tools commit {ENGINE_COMMIT} (a Rust "
        "toolchain is needed): pip install 'fair-bioheaders-tools @ "
        "git+https://github.com/FAIR-bioHeaders/FAIR-bioHeaders-Tools"
        f"@{ENGINE_COMMIT}#subdirectory=crates/fair-bioheaders-tools-python'"
    )


def _check_installed():
    try:
        import fair_bioheaders_tools
    except ImportError as error:
        raise ImportError(
            "the rust backend needs the fair-bioheaders-tools engine "
            f"(ABI {REQUIRED_ABI}); {install_hint()}"
        ) from error
    if fair_bioheaders_tools.ABI_VERSION != REQUIRED_ABI:
        raise ImportError(
            f"fair-bioheaders-tools {fair_bioheaders_tools.__version__} has engine ABI "
            f"{fair_bioheaders_tools.ABI_VERSION}; this toolkit needs ABI {REQUIRED_ABI}; "
            f"{install_hint()}"
        )
    return fair_bioheaders_tools


def set_engine(name):
    """Select the backend for the Phase 1 read paths: ``"python"`` or ``"rust"``."""
    global _backend
    if name not in BACKENDS:
        raise ValueError(f"unknown engine {name!r}; use one of {', '.join(BACKENDS)}")
    if name == "rust":
        _check_installed()
    _backend = name


def engine():
    """The selected backend: ``"python"`` (default) or ``"rust"``."""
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


def _native_engine():
    """The engine for the current draft lane and toolkit limits (cached)."""
    import bioheaders

    from . import selection

    lanes = ("fht",) if selection.draft_support_enabled() else ()
    limits = tuple(
        (name, getattr(bioheaders, constant)) for constant, (name, _) in _LIMITS.items()
    )
    key = (lanes, limits)
    if key not in _engines:
        defaults = {name: value for name, value in _LIMITS.values()}
        lower = {name: value for name, value in limits if value <= defaults[name]}
        higher = {name: value for name, value in limits if value > defaults[name]}
        _engines[key] = _check_installed().Engine(
            draft_lanes=lanes, limits=lower, raise_limits=higher
        )
    return _engines[key]


def _initial():
    value = os.environ.get("BIOHEADERS_ENGINE", "").strip().lower()
    if value:
        set_engine(value)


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


def _raise_engine(diagnostic, schema=None):
    """An exception of the class the Python reader raises for this layer."""
    from . import NonFiniteValueError, selection

    if diagnostic.code == "V4.unsupported-version":
        parsed = selection.parse(schema)
        raise selection.UnsupportedSchemaVersion(schema, parsed[0] if parsed else "FHR")
    if diagnostic.rule == "R13":
        raise NonFiniteValueError(diagnostic.message)
    if diagnostic.layer == "schema":
        raise _validation_error(diagnostic)
    raise ValueError(diagnostic.message)


def _validation_error(diagnostic):
    from jsonschema.exceptions import ValidationError

    path = deque()
    pointer = diagnostic.json_pointer or ""
    for part in pointer.split("/")[1:]:
        part = part.replace("~1", "/").replace("~0", "~")
        path.append(int(part) if part.isdigit() else part)
    validator = diagnostic.rule if diagnostic.rule in ("R4", "C1") else "pattern"
    message = diagnostic.message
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


def _trace(event, diagnostic):
    """Record a divergence (engine rejects, Python reader accepts; event
    ``python-accepted``) in the trace; evidence for Tools#208 FR-062."""
    _write_trace(
        {
            "event": event,
            "code": diagnostic.code,
            "rule": diagnostic.rule,
            "message": diagnostic.message,
        }
    )


#: Why a command run with the engine selected took the Python path instead.
FALLBACK_REASONS = (
    "stdin",  # standard input
    "non-regular",  # an input that is not a regular file
    "unreadable",  # an input the toolkit could not read (OSError)
    "changed",  # an input that changed after the toolkit checked it (ValueError)
    "size-limit",  # more than CONVERT_BUFFER_LIMIT or HEADER_REPORT_BUFFER_LIMIT bytes
    "parent-limit",  # more than LINKS_PARENT_LIMIT parents
    "label-limit",  # a file name over LINKS_LABEL_LIMIT bytes, or undecodable
    "r17-only",  # a target whose only engine errors are header-family (R17)
    "form",  # a JSON-LD or HTML microdata input or output
    "bgzf-output",  # a .gz/.bgz output (the toolkit's BGZF writer)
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


#: Python's default limit on integer string conversion
#: (``sys.get_int_max_str_digits()``), the one the engine models where it
#: reads as the Python reader does (``verify-links`` parents, FHGM number
#: marks, ``gff3.header_report``).
PY_INT_DIGITS = 4300
_INT_LIMITS: "dict[int, int]" = {}  # 10**digits, built on first use


def python_int_digits():
    """Python's current limit on integer string conversion, read at call
    time: ``sys.get_int_max_str_digits()``, 0 for no limit (also on Python
    3.10.0 to 3.10.6, which have none)."""
    limit = getattr(sys, "get_int_max_str_digits", None)
    return limit() if limit is not None else 0


def int_limit_modelled():
    """Whether the engine's model of a Python reader that is still bound by
    the interpreter's integer limit holds: the limit is the default
    ``PY_INT_DIGITS``. FHGM's reader is such a reader; the FHR, FHP, FHGFF3
    and FHT readers are not (``bioheaders._integers``). If not, the FHGM
    route takes the Python path (a traced ``integer-limit`` fallback)."""
    return python_int_digits() == PY_INT_DIGITS


#: Python's own message for an integer over its int/str conversion limit.
PY_INT_LIMIT_TEXT = "for integer string conversion"


def stale_int_limit(value):
    """Whether ``value`` (an engine report or reason) holds Python's message
    for an integer over its default int/str conversion limit. The engine's
    ``gff3_header_report`` and ``verify-links`` parent readings model the
    toolkit's reader as bound by that limit, which it no longer is (it reads
    integers exactly up to ``MAX_INTEGER_DIGITS`` digits, R13), so such a
    result is not the Python path's and that path runs instead (a traced
    ``integer-limit`` fallback)."""
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            if PY_INT_LIMIT_TEXT in item:
                return True
        elif isinstance(item, dict):
            stack.extend(item.values())
        elif isinstance(item, (list, tuple)):
            stack.extend(item)
    return False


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
    """Whether ``value`` (engine metadata) holds an integer over the toolkit's
    R13 limit, ``MAX_INTEGER_DIGITS`` digits. The engine keeps such integers
    exactly; the Python reader reports them as a limit outcome
    (``IntegerLimitError``), so the Python path runs instead (a traced
    ``integer-limit`` fallback). Shorter integers, also those over Python's
    own int/str conversion limit, are read and printed exactly by both paths
    (``bioheaders._integers``), so the engine's reading stands."""
    digits = _integers.MAX_INTEGER_DIGITS
    # 10**digits has more than digits * log2(10) bits: an integer with no
    # more bits than that is below it (3.3219 < log2(10)).
    bits = int(digits * 3.3219)
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            stack.extend(item.values())
        elif isinstance(item, (list, tuple)):
            stack.extend(item)
        elif isinstance(item, int) and not isinstance(item, bool):
            if item.bit_length() > bits:
                if digits not in _INT_LIMITS:
                    _INT_LIMITS[digits] = 10**digits
                if abs(item) >= _INT_LIMITS[digits]:
                    return True
    return False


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
    Python reader's exception when it rejects the replayed bytes too; its
    reading of them, installed in ``record``, when the engine failed only to
    read scalars Python reads (``python_reads``); else the engine's error.
    The engine's error also stands, traced ``unchecked``, when the bytes
    are gone."""
    if replay is None:
        _unchecked(command, errors[0])
        _raise_engine(errors[0])
    reading = python_reader(replay)  # raises the reference exception if Python agrees
    reason = python_reads(errors)
    if reason is not None:
        trace_fallback(command, reason)
        return _install(record, reading.__dict__)
    _trace("python-accepted", errors[0])
    _raise_engine(errors[0])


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
    that did not run) raises: the Python reader's exception when it rejects
    the record too, else the engine's first error."""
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
    except (TypeError, ValueError):
        # Not JSON data (a NaN or infinity, a non-string key): the Python
        # checks report it.
        trace_fallback("validate", "not-json")
        return python_validate()
    report = _native_engine()._run("validate", text.encode("utf-8"), "metadata-json")
    if report.valid:
        return None
    error = report.first_error()
    python_validate()  # raises the reference exception when Python agrees
    if error is None:  # not reachable: a non-valid outcome carries an error
        raise ValueError(f"metadata validation outcome: {report.outcome}")
    _trace("python-accepted", error)
    _raise_engine(error, data.get("schema"))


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


def _verify_failed(report, python_verify):
    """Raise for a report that is not ``valid``: the Python reader's exception
    when ``python_verify`` rejects too (after the output it printed), else
    the engine's first error. Returns ``(reason, run)`` instead when Python
    accepts and its verdict stands (``_python_verdict``): ``run`` is its
    ``_Recorded`` run, whose output the caller emits. Output of a Python
    run whose verdict does not stand is dropped."""
    error = report.first_error()
    run = _recorded(python_verify)  # raises the reference exception when Python agrees
    reason = _python_verdict(report)
    if reason is not None:
        return reason, run
    _trace("python-accepted", error)
    _verify_engine_error(report)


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


def verify(path, kind, open_input, python_verify):
    """The ``verify`` command's scan, parse, validation and checksum through the
    engine. Returns ``(metadata, warnings)`` for the CLI's output, where
    ``warnings`` are the engine's R11 and FHGFF3 directive warnings in order.

    ``python_verify(replay=None, computed=None)`` is the Python path's
    ``verify`` with its output: it reads ``replay`` (a stream) or else
    ``path``, compares the checksum with ``computed`` when given (the
    engine's digest, for a stream's header block), and returns the record.
    It runs again when the engine rejects the input, or the record holds an
    integer over Python's limit: its exception is raised when it rejects;
    when its verdict stands its output is written and None returned (the
    Python path ran: ``integer-limit``, or ``python-number`` and
    ``surrogate`` for scalars Python reads otherwise; see
    ``_python_verdict``). An I/O error on a regular file raises the Python
    reader's error when it fails too."""
    container = {"fasta": "fasta", "gfa": "gfa", "gff3": "gff3"}[kind]
    if path != "-" and os.path.isfile(path):
        # The engine reads (and decompresses) the file itself: no Python loop.
        try:
            report = _native_engine().verify(path, container=container)
        except OSError:
            _recorded(python_verify)  # raises the reference I/O error
            raise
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
        if python is None:
            _unchecked("verify", report.first_error())
            _verify_engine_error(report)
        reason, run = _verify_failed(report, python)
        trace_fallback("verify", reason)
        run.emit()
        return None
    warnings = [
        d.message
        for d in report.warnings()
        if d.code in ("R11.record-marker", "FHGFF3.directive-mismatch")
    ]
    return report.metadata, warnings


def _verify_engine_error(report):
    """Raise the engine's first error of a report that is not ``valid``."""
    error = report.first_error()
    if error.layer == "checksum" and error.code == "R3.checksum-mismatch":
        raise ValueError("Checksum verification failed")
    _raise_engine(error, (report.metadata or {}).get("schema"))


def strip(path, kind, output, python_strip):
    """``strip`` of a regular file through the engine (framing only), writing
    the plain payload to ``output`` (a binary file object, or a path such as
    the null device). A framing rejection raises the Python reader's
    exception (``python_strip`` reads the input again and raises it), else
    the engine's diagnostic; payload bytes already written before a late
    rejection stay in ``output``, so the caller's writer must discard it
    (``write_output`` does). An I/O error (``OSError``) replays the Python
    reader first, so an unreadable input fails with the Python reader's
    error; only if Python reads the input does the engine's error stand."""
    try:
        result = _native_engine().strip(path, container=kind, output=output)
    except OSError:
        python_strip()  # raises the reference I/O error when Python agrees
        raise
    if not result.stripped:
        python_strip()  # raises the reference exception when Python agrees
        _trace("python-accepted", result.diagnostic)
        raise ValueError(result.diagnostic.message)
    return result


class Fallback:
    """``verify_parent_links``'s answer when the Python path must decide:
    its ``reason`` (one of FALLBACK_REASONS) and, when the Python target
    checks already ran and their verdict stands, ``run`` (``_Recorded``:
    their ``(data, scan)`` and output), for the caller to go on from."""

    def __init__(self, reason, run=None):
        self.reason = reason
        self.run = run


def verify_parent_links(target, kind, parents, require_all, python_target):
    """``verify-links`` verdicts through the engine.

    ``target`` is the target file's path and ``parents`` holds ``(label,
    path, container)`` tuples, each path a regular file the engine reads in
    chunks (ABI 0.6), never whole. A file the engine cannot open or read is
    ``Fallback("unreadable")`` (the Python path then fails with its own
    text). One the engine refuses (``ValueError``: no longer a regular
    file, or replaced by another file during the call) changed after the
    caller checked it and is ``Fallback("changed")``. Nothing has been
    printed then. Returns the engine's ``ParentLinkReport`` when the target
    is valid. When it is not, raises the Python reader's exception
    (``python_target`` repeats the Python target checks and raises it,
    after its output), else the engine's first target error. Returns a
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
        if errors and all(d.layer == "family" for d in errors):
            return Fallback("r17-only")
        reason, run = _verify_failed(report.target, python_target)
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
    ``missing-feature``, and an interpreter whose integer limit is not the
    default the engine models as ``integer-limit`` (``int_limit_modelled``)."""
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
    if not int_limit_modelled():
        # The engine marks numbers by Python's default integer limit.
        trace_fallback(command, "integer-limit")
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
    if result.inexact:
        trace_fallback(command, "inexact-message")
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


def combine(metadata, metadata_format, sequence, kind, output, announce, python):
    """``combine`` of a regular-file sequence through the engine (ABI 0.3): the
    engine reads ``metadata`` (a path in ``metadata_format``), strips and
    hashes ``sequence`` once, validates the stamped record and then writes
    the combined file into ``output`` (a binary file object), calling
    ``announce`` just before the first byte.

    Returns None when the engine wrote the file. On a rejection, ``python``
    (the Python path's header computation, which reads the sequence again)
    raises the reference exception; if it does not, an engine limit, or a
    scalar the engine cannot read that Python reads (``python_reads``),
    returns its ``(lead, header)`` for the caller to write the Python way (a
    traced ``engine-limit``, ``python-number`` or ``surrogate`` fallback;
    the Python path validated its own reading through the engine), and
    anything else raises the engine's diagnostic (a ``python-accepted``
    divergence). An I/O error replays ``python`` first, as ``strip`` does."""
    stream = _Announced(output, announce)
    try:
        result = _native_engine().combine(
            metadata,
            sequence,
            metadata_container=FORMS[metadata_format],
            container=kind,
            output=stream,
        )
    except OSError:
        python()  # raises the reference I/O error when Python agrees
        raise
    if result.written:
        return None
    diagnostic = result.diagnostic
    header = python()  # raises the reference exception when Python agrees
    reason = "engine-limit" if _limit(diagnostic) else python_reads([diagnostic])
    if reason is not None:
        trace_fallback("combine", reason)
        return header
    _trace("python-accepted", diagnostic)
    _raise_engine(diagnostic)


def convert(data, input_format, output_format, python):
    """``convert``'s output text through the engine (ABI 0.3): the engine reads
    ``data`` in ``input_format`` (a metadata file's bytes, or the leading
    header block of a FASTA/GFA/GFF3 file; see ``cli._convert_input``),
    validates it and writes ``output_format``. The caller has already read and
    validated the record (through the engine hooks), so a rejection is
    unexpected: ``python`` (the Python writer) then gives the reference
    exception, or its text for an engine limit or a scalar the engine cannot
    read that Python reads (a traced ``engine-limit``, ``python-number`` or
    ``surrogate`` fallback); otherwise the engine's diagnostic is raised."""
    result = _native_engine().convert(
        data, from_container=FORMS[input_format], to=FORMS[output_format]
    )
    if result.written:
        return result.output.decode("utf-8")
    diagnostic = result.diagnostic
    content = python()  # raises the reference exception when Python agrees
    reason = "engine-limit" if _limit(diagnostic) else python_reads([diagnostic])
    if reason is not None:
        trace_fallback("convert", reason)
        return content
    _trace("python-accepted", diagnostic)
    _raise_engine(diagnostic)


def vital_stats(path, python):
    """``metadata --stats-from`` statistics through the engine (ABI 0.3):
    ``(vitalStats, warnings)`` as ``metadata.fasta_stats`` returns them, the
    FASTA read streaming by path. A framing rejection, a FASTA without
    statistics or an I/O error replays ``python`` (the Python path's
    statistics) for the reference exception; if it does not raise, the
    engine's message stands (a ``python-accepted`` divergence)."""
    try:
        result = _native_engine().vital_stats(path)
    except OSError:
        python()
        raise
    if result.status == "computed":
        warnings = [f"--stats-from: {w}" for w in result.warnings]
        return result.values, warnings
    python()  # raises the reference exception when Python agrees
    if result.diagnostic is not None:
        _trace("python-accepted", result.diagnostic)
        raise ValueError(result.diagnostic.message)
    _write_trace(
        {
            "event": "python-accepted",
            "code": None,
            "rule": None,
            "message": result.message,
        }
    )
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
    if result.exact and stale_int_limit(result.report):
        # The engine read an integer by Python's default limit.
        trace_fallback(command, "integer-limit")
        return python()
    if result.exact and not _vacuous_annotates_report(result.report):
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
