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
(``fhgm.check_models``) run in the engine. Writers (including ``strip``'s
atomic and BGZF output), exports, assessment, JSON-LD and microdata stay in
Python. So do the ``verify-links`` runs the engine does not cover, such as
runs over ``LINKS_BUFFER_LIMIT`` and parents the Python reader raises on. Since ABI 0.3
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
import json
import os
import stat
import warnings
from collections import deque

#: The engine ABI this toolkit release was built against (exact match while 0.x).
REQUIRED_ABI = "0.5"
#: The FAIR-bioHeaders-Tools commit the engine is built from
#: (``.github/engine-pin.json``), named in the install hint.
ENGINE_COMMIT = "167c040e981dc1b3fa5e9e8d80104b1f2d0b86d6"
#: Whether a published ``fair-bioheaders-tools`` release has ``REQUIRED_ABI``.
#: Until one does (PyPI's 0.4.0 has ABI 0.4), the hint says to build the
#: engine from ``ENGINE_COMMIT``.
ENGINE_RELEASED = False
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


#: Total on-disk bytes (target plus parents, compressed files at their
#: compressed size) that ``verify-links`` hands to the engine in memory. The
#: engine holds every input whole, and peak memory was measured at about four
#: times the input size, so larger runs stay on the streaming Python path until
#: the engine reads parent files itself (``fh_parent_set_add_file``,
#: Tools#214). ``BIOHEADERS_ENGINE_LINKS_LIMIT`` (bytes, read at import)
#: overrides the default of 256 MiB.
LINKS_BUFFER_LIMIT = _environment_bytes("BIOHEADERS_ENGINE_LINKS_LIMIT", 256 * 2**20)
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
        "no fair-bioheaders-tools release has it yet (0.4.0 on PyPI has ABI 0.4), "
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
    """Read ``stream`` in chunks while keeping up to REPLAY_LIMIT bytes."""

    def __init__(self):
        self.kept = bytearray()
        self.complete = True

    def keep(self, chunk):
        if self.complete:
            if len(self.kept) + len(chunk) > REPLAY_LIMIT:
                self.complete = False
                self.kept = bytearray()
            else:
                self.kept += chunk


def _run(stream, operation, container):
    """Run the engine on bytes, text or a readable stream.

    Returns ``(report, replay)`` where ``replay`` is the input bytes when they
    could be kept for replaying a failure, else None."""
    from . import read_chunks

    fht = _native_engine()
    if isinstance(stream, (bytes, bytearray, memoryview)):
        data = bytes(stream)
        return fht._run(operation, data, container), data
    if isinstance(stream, str):
        data = stream.encode("utf-8")
        return fht._run(operation, data, container), data
    tee = _Tee()
    with fht.stream(operation, container=container) as feed:
        for chunk in read_chunks(stream):
            tee.keep(chunk)
            feed.feed(chunk)
        report = feed.finish()
    # Replay a stream as a stream: the Python reader size-checks streams only.
    return report, (io.BytesIO(bytes(tee.kept)) if tee.complete else None)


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
    "size-limit",  # more than LINKS_BUFFER_LIMIT bytes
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
    "integer-limit",  # an integer over Python's 4,300-digit conversion limit
    "python-number",  # an engine rejection only of numbers Python reads otherwise
    "missing-feature",  # an engine build without the ABI 0.5 W6 follow-up
)

#: Python's default limit on integer string conversion (``sys.int_info``).
PY_INT_DIGITS = 4300
_INT_LIMIT: "list[int]" = []  # 10**PY_INT_DIGITS, built on first use


def has_feature(name):
    """Whether the installed engine has an ABI 0.5 W6 follow-up feature:
    ``"fhgm_bundle"`` or ``"parent_reference"`` (``ParentRow.reference``).
    An engine built before them reports the same ABI and version, so the
    pinned commit is not proof; without one the Python path runs (a traced
    ``missing-feature`` fallback)."""
    fht = _check_installed()
    if name == "fhgm_bundle":
        return callable(getattr(fht, "fhgm_bundle", None))
    if name == "parent_reference":
        row = getattr(fht, "ParentRow", None)
        return "reference" in getattr(row, "__dataclass_fields__", {})
    raise ValueError(f"unknown engine feature {name!r}")


def python_int_limit(value):
    """Whether ``value`` (engine metadata) holds an integer Python cannot read
    or print under its default 4,300-digit conversion limit. The engine keeps
    such integers exactly; the Python reader raises on a decimal literal while
    it builds the YAML, and on any such value when it prints one, so the
    Python path runs instead (a traced ``integer-limit`` fallback)."""
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            stack.extend(item.values())
        elif isinstance(item, (list, tuple)):
            stack.extend(item)
        elif isinstance(item, int) and not isinstance(item, bool):
            # 10**4300 has 14,285 bits: anything shorter is within the limit.
            if item.bit_length() >= 14285:
                if not _INT_LIMIT:
                    _INT_LIMIT.append(10**PY_INT_DIGITS)
                if abs(item) >= _INT_LIMIT[0]:
                    return True
    return False


def trace_fallback(command, reason):
    """Record that ``command`` took the Python path (event ``fallback``, one
    of FALLBACK_REASONS). Not a divergence: the result is the Python path's."""
    assert reason in FALLBACK_REASONS, reason
    _write_trace({"event": "fallback", "command": command, "reason": reason})


def _replay(python_reader, replay, diagnostic):
    """Replay the Python reader for its exact exception; fall back to the
    engine's diagnostic when Python accepts or the bytes are gone."""
    if replay is not None:
        python_reader(replay)  # raises the reference exception if Python agrees
        _trace("python-accepted", diagnostic)
    _raise_engine(diagnostic)


def _metadata(report):
    """Engine metadata as the Python reader returns it."""
    return report.metadata


# --------------------------------------------------------- the read hooks


def input_header(record, stream, prefix, gff3, python_reader):
    """``fhr._input_header`` through the engine (framing and YAML only)."""
    container = "fasta" if prefix == ";~" else ("gff3" if gff3 else "gfa")
    # The engine's validate is header-only (decision of 2026-11-28); the Python
    # reader frames the whole input and rejects a late FHR line (R10). A verify
    # read frames the whole input too; only its framing and YAML errors are
    # used here, so its checksum result is ignored, as the Python reader does.
    report, replay = _run(stream, "verify", container)
    errors = _errors(report, ("framing", "yaml"))
    if errors:
        _replay(python_reader, replay, errors[0])
    return _install_read(record, report, replay, python_reader, "input-header")


def input_metadata(record, stream, json_input, python_reader):
    """``fhr.input_yaml`` / ``fhr.input_json`` through the engine."""
    container = "metadata-json" if json_input else "metadata-yaml"
    report, replay = _run(stream, "validate", container)
    errors = _errors(report, ("framing", "yaml"))
    if errors:
        _replay(python_reader, replay, errors[0])
    return _install_read(record, report, replay, python_reader, "input-metadata")


def _install_read(record, report, replay, python_reader, command):
    """Install the engine's metadata, or, for an integer over Python's limit
    with the bytes kept, the Python reader's own reading of them."""
    metadata = _metadata(report)
    if replay is not None and python_int_limit(metadata):
        trace_fallback(command, "integer-limit")
        return python_reader(replay)
    return _install(record, metadata)


def _install(record, metadata):
    if not isinstance(metadata, dict):
        raise ValueError("FHR metadata must be an object with string keys")
    record.__dict__.clear()
    record.__dict__.update(metadata)


def validate(record, python_validate):
    """``fhr.fhr_validate`` through the engine (selection, schema, R4, C1).

    Success needs the engine's ``valid`` outcome: every required layer passed.
    Any other outcome (an error in any layer, including a framing-layer limit
    such as ``metadata_bytes`` on the serialised record, or a required layer
    that did not run) raises: the Python reader's exception when it rejects
    the record too, else the engine's first error."""
    data = record.__dict__
    try:
        text = json.dumps(data, allow_nan=False)
    except (TypeError, ValueError):
        return python_validate()  # not JSON data: the Python checks report it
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
        text = json.dumps(record, allow_nan=False)
    except (TypeError, ValueError):
        return False
    again = _native_engine()._run("validate", text.encode("utf-8"), "metadata-json")
    if not again.valid:
        return False
    judged = {name for name, layer in again.layers.items() if layer.status == "pass"}
    errors = [d for d in report.diagnostics if d.severity == "error"]
    return bool(errors) and all(d.layer in judged for d in errors)


def _verify_failed(report, python_verify):
    """Raise for a report that is not ``valid``: the Python reader's exception
    when ``python_verify`` rejects too, else the engine's first error. With
    no ``python_verify`` (stdin not kept) the engine's error stands. Returns
    True instead when Python accepts and the engine passes Python's reading
    of the record (``python_reading_passes``): the Python path's run stands."""
    error = report.first_error()
    if python_verify is not None:
        python_verify()  # raises the reference exception when Python agrees
        if python_reading_passes(report):
            return True
        _trace("python-accepted", error)
    if error.layer == "checksum" and error.code == "R3.checksum-mismatch":
        raise ValueError("Checksum verification failed")
    _raise_engine(error, (report.metadata or {}).get("schema"))


def verify(path, kind, open_input, python_verify):
    """The ``verify`` command's scan, parse, validation and checksum through the
    engine. Returns ``(metadata, warnings)`` for the CLI's output, where
    ``warnings`` are the engine's R11 and FHGFF3 directive warnings in order.
    Returns None when the Python path ran instead (``python_verify``, given
    the kept standard input or None to read ``path``): a record holding an
    integer over Python's limit, or a rejection only of numbers Python reads
    otherwise (``python_reading_passes``)."""
    container = {"fasta": "fasta", "gfa": "gfa", "gff3": "gff3"}[kind]
    replay = None
    regular = path != "-" and os.path.isfile(path)
    if regular:
        # The engine reads (and decompresses) the file itself: no Python loop.
        report = _native_engine().verify(path, container=container)
    else:
        with open_input(path) as stream:
            report, replay = _run(stream, "verify", container)
    # A stream that was not kept whole cannot be read again: the engine's
    # reading then stands.
    kept = regular or replay is not None
    if report.valid and kept and python_int_limit(report.metadata):
        trace_fallback("verify", "integer-limit")
        python_verify(replay)
        return None
    if not report.valid:
        python = (lambda: python_verify(replay)) if kept else None
        if _verify_failed(report, python):
            trace_fallback("verify", "python-number")
            return None
    warnings = [
        d.message
        for d in report.warnings()
        if d.code in ("R11.record-marker", "FHGFF3.directive-mismatch")
    ]
    return report.metadata, warnings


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


def verify_parent_links(target, kind, parents, require_all, python_target):
    """``verify-links`` verdicts through the engine.

    ``target`` is the target file's bytes; ``parents`` holds ``(label, data,
    container)`` tuples. Returns the engine's ``ParentLinkReport`` when the
    target is valid. When it is not, raises the Python reader's exception
    (``python_target`` repeats the Python target checks and raises it), else
    the engine's first target error. Returns a fallback reason instead, for
    the caller to keep the Python path: ``r17-only`` when the target's only
    errors are header-family errors (R17, ``family`` layer), which
    ``verify-links`` has never applied (``verify`` does), ``integer-limit``
    for a target holding an integer over Python's limit, and
    ``python-number`` for a target the Python reader accepts whose rejection
    came only from numbers Python reads otherwise."""
    report = _native_engine().verify_parent_links(
        target, parents, require_all=require_all, target_container=kind
    )
    if not report.target.valid:
        errors = [d for d in report.target.diagnostics if d.severity == "error"]
        if errors and all(d.layer == "family" for d in errors):
            return "r17-only"
        if _verify_failed(report.target, python_target):
            return "python-number"
    if python_int_limit(report.target.metadata):
        return "integer-limit"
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
    ``missing-feature``."""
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
    raises the reference exception; if it does not, an engine limit returns
    its ``(lead, header)`` for the caller to write the Python way (a traced
    ``engine-limit`` fallback), and anything else raises the engine's
    diagnostic (a ``python-accepted`` divergence). An I/O error replays
    ``python`` first, as ``strip`` does."""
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
    if _limit(diagnostic):
        trace_fallback("combine", "engine-limit")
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
    exception, or its text for an engine limit (a traced ``engine-limit``
    fallback); otherwise the engine's diagnostic is raised."""
    result = _native_engine().convert(
        data, from_container=FORMS[input_format], to=FORMS[output_format]
    )
    if result.written:
        return result.output.decode("utf-8")
    diagnostic = result.diagnostic
    content = python()  # raises the reference exception when Python agrees
    if _limit(diagnostic):
        trace_fallback("convert", "engine-limit")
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
    error, a deflate-data failure), an input the Python path raises on
    (``python-raises``, so the caller gets Python's exception: an unreadable
    genome, or a report the engine marks ``reference_raises``), and an engine
    limit (``engine-limit``)."""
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
    if result.exact:
        return result.report
    if result.reference_raises is not None:
        # The engine reports where Python raises (a truthy non-iterable
        # derivedFrom): Python's exception is the toolkit's behaviour.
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
