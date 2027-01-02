# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""The Rust engine (``fair-bioheaders-tools``) behind the toolkit.

The engine reads, validates, verifies, combines, strips and converts; this module
calls it and turns its diagnostics into the toolkit's exceptions. Its rejection is
final. A missing or incompatible engine raises :class:`EngineRequiredError` when
``bioheaders`` is imported.

Two reports still have a Python version for the cases the engine does not cover:
``gff3.header_report`` and the experimental FHGM model checks. Each such run is a
``fallback`` event in the file that ``BIOHEADERS_ENGINE_TRACE`` names.
"""

import itertools
import json
import os
import re
import stat
import sys
import warnings
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager

import yaml

from . import _integers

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
#: The engine takes at most this many parents in one call.
LINKS_PARENT_LIMIT = 4096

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
            "bioheaders needs the fair-bioheaders-tools engine "
            f"(ABI {REQUIRED_ABI}); {install_hint()}"
        ) from error
    if fair_bioheaders_tools.ABI_VERSION != REQUIRED_ABI:
        raise EngineRequiredError(
            f"fair-bioheaders-tools {fair_bioheaders_tools.__version__} has engine ABI "
            f"{fair_bioheaders_tools.ABI_VERSION}; this toolkit needs ABI {REQUIRED_ABI}; "
            f"{install_hint()}"
        )
    return fair_bioheaders_tools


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


def start():
    """Check the engine when ``bioheaders`` is imported."""
    _check_installed()
    if os.environ.get("BIOHEADERS_ENGINE", "").strip().lower() == "python":
        print(
            "bioheaders: warning: BIOHEADERS_ENGINE=python has no effect: the Python "
            "reader was removed. fair-bioheaders 0.14.1 is the last release with it",
            file=sys.stderr,
        )


# ----------------------------------------------------------------- input


def _run(stream, operation, container):
    """The engine's report on bytes, text, a readable stream or an iterator of bytes.

    The engine decompresses what starts with the gzip magic. The toolkit has
    already decompressed a file by then (``cli.open_input``), and its library
    readers take plain data, so such input is refused here."""
    from . import read_chunks
    from .faidx import GZIP_MAGIC

    fht = _native_engine()
    readable = hasattr(stream, "read")  # a file is an iterator too, of its lines
    pieces = not readable and isinstance(stream, Iterator)
    chunks = stream if pieces else read_chunks(stream)
    head = b""
    for chunk in chunks:
        head += chunk
        if len(head) >= len(GZIP_MAGIC):
            break
    if head.startswith(GZIP_MAGIC):
        raise StillCompressed("the data is still gzip-compressed; decompress it first")
    if not readable and not pieces:
        return fht._run(operation, b"".join([head, *chunks]), container)
    with fht.stream(operation, container=container) as feed:
        for chunk in itertools.chain((head,) if head else (), chunks):
            feed.feed(chunk)
        return feed.finish()


def _errors(report, layers):
    return [
        d for d in report.diagnostics if d.severity == "error" and d.layer in layers
    ]


class StillCompressed(ValueError):
    """Data that still starts with the gzip signature after decompression."""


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


def _raise_engine(diagnostic, record=None, text=None, numbered=True):
    """Raise the engine's ``diagnostic`` as the exception class of its layer.
    ``record`` is the metadata it is about, when it could be read, and ``text``
    the JSON that could not. ``numbered`` is false when the line numbers are not
    those of the input."""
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
    plain = message = diagnostic.message.replace(
        "PyYAML refuses this flow collection",
        "a YAML [...] or {...} collection is nested too deeply or not written correctly",
    )
    if message.endswith("found invalid Unicode character escape code"):
        message += " (write the character itself, not as \\ud800-style escapes)"
        plain = message
    if diagnostic.layer == "yaml" and diagnostic.header_line is not None:
        if numbered and " line " not in message:
            message += f" (line {diagnostic.header_line})"
    if diagnostic.code == "JSON.syntax" and text is not None:
        error = _json_error(message, text)
    else:
        error = (MetadataYAMLError if diagnostic.layer == "yaml" else ValueError)(
            message
        )
    error.layer, error.code = diagnostic.layer, diagnostic.code
    error.plain = plain  # the message without a line number, as in the engine's reports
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


#: Why a report (see the module's docstring) was made in Python.
FALLBACK_REASONS = (
    "stdin",  # standard input
    "non-regular",  # an input that is not a regular file
    "unreadable",  # an input the engine could not read (OSError)
    "size-limit",  # more than HEADER_REPORT_BUFFER_LIMIT bytes
    "engine-limit",  # an engine limit refused what the Python report accepts
    "inexact-message",  # a message that is the engine's text
    "python-raises",  # the Python report raises
    "argument-type",  # an argument the Python report refuses with its own error
    "divergence",  # an FHGM run touching a pinned divergence (decision 9, K3)
    "bundle-mismatch",  # the engine's FHGM contract is not the bundled one
    "integer-limit",  # an integer the engine read by Python's conversion limit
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
    """Whether ``value``, an engine ``gff3_header_report`` (its ``yaml`` layer
    failed) or a ``verify-links`` parent's ``unread`` reason, is exactly Python's
    message for an integer over its default int/str conversion limit. Those two
    engine readings apply that limit; the toolkit reads integers exactly up to
    ``MAX_INTEGER_DIGITS`` digits (R13), so it reads such a file itself."""
    if isinstance(value, dict):
        layer = value.get("yaml")
        if not isinstance(layer, dict) or layer.get("ok") is not False:
            return False
        value = layer.get("message")
    return isinstance(value, str) and PY_INT_LIMIT_TEXT.fullmatch(value) is not None


def check_values(data):
    """Raise for a value in ``data`` (a record) that the toolkit does not judge or
    cannot write: an integer over its limits (``IntegerLimitError``, R13), which the
    engine keeps exactly, or a string with half of a UTF-16 surrogate pair."""
    from . import header_type

    kind = header_type(data) if isinstance(data, dict) else "FHR"
    _integers.check_limits(data, kind)
    place = _surrogate(data)
    if place is not None:
        raise ValueError(
            f"{kind}: {place} holds half of a Unicode surrogate pair, "
            "which is not a character"
        )


def trace_fallback(command, reason):
    """Record that ``command`` made its report in Python (event ``fallback``, one of
    FALLBACK_REASONS)."""
    assert reason in FALLBACK_REASONS, reason
    _write_trace({"event": "fallback", "command": command, "reason": reason})


# --------------------------------------------------------- the read hooks


def _read(stream, operation, container, json_text=False, numbered=True):
    """The metadata of ``stream``, from framing and YAML or JSON only."""
    if json_text:
        from . import _read as read_bounded

        stream = read_bounded(stream)
    report = _run(stream, operation, container)
    errors = _errors(report, ("framing", "yaml"))
    if errors:
        # json.JSONDecodeError holds its document.
        text = stream if json_text else None
        if isinstance(text, (bytes, bytearray)):
            text = text.decode("utf-8", "replace")
        _raise_engine(errors[0], text=text, numbered=numbered)
    metadata = report.metadata
    if not isinstance(metadata, dict):
        raise ValueError("FHR metadata must be an object with string keys")
    check_values(metadata)
    # The engine's integers are exact at any length; make them print so.
    return _integers.settle(metadata)


def _install(record, metadata):
    record.__dict__.clear()
    record.__dict__.update(metadata)


def input_header(record, stream, prefix, gff3):
    """``fhr._input_header``: the header's framing and YAML, and the framing of the
    whole input, where a late FHR line is an error (R10)."""
    container = "fasta" if prefix == ";~" else ("gff3" if gff3 else "gfa")
    _install(record, _read(stream, "validate-whole", container))


def input_metadata(record, stream, json_input):
    """``fhr.input_yaml`` and ``fhr.input_json``."""
    container = "metadata-json" if json_input else "metadata-yaml"
    _install(record, _read(stream, "validate", container, json_text=json_input))


def load_yaml(text, numbered=True):
    """The mapping in YAML ``text`` (FORMAT.md R8, R12 and R13)."""
    return _read(text, "validate", "metadata-yaml", numbered=numbered)


#: A UTF-16 surrogate code point: Python strings may hold one alone (a
#: ``"\ud800"`` YAML escape), engine strings never.
_SURROGATE = re.compile("[\ud800-\udfff]")


def _surrogate(value):
    """The dotted path of a string or key in ``value`` (a record) that holds a
    surrogate, or None."""
    stack = [("", value)]
    seen = set()
    while stack:
        path, item = stack.pop()
        if isinstance(item, (dict, list, tuple)):
            if id(item) in seen:
                continue
            seen.add(id(item))
        if isinstance(item, dict):
            for key, child in item.items():
                here = f"{path}.{key}" if path else str(key)
                if isinstance(key, str) and _SURROGATE.search(key):
                    return ascii(here)[1:-1]
                stack.append((here, child))
        elif isinstance(item, (list, tuple)):
            stack.extend((f"{path}[{i}]", child) for i, child in enumerate(item))
        elif isinstance(item, str) and _SURROGATE.search(item):
            return path
    return None


def validate(record):
    """``fhr.fhr_validate`` through the engine (selection, schema, R4, C1).

    Success needs the engine's ``valid`` outcome: every required layer passed.
    Any other outcome (an error in any layer, including a framing-layer limit
    such as ``metadata_bytes`` on the serialised record, or a required layer
    that did not run) raises the engine's first error."""
    from . import check_finite

    data = record.__dict__
    check_finite(data)
    check_values(data)
    # Integers of any length are written exactly; the engine reads them so.
    text = _integers.dumps(data, allow_nan=False)
    report = _native_engine()._run("validate", text.encode("utf-8"), "metadata-json")
    if report.valid:
        return
    error = _first_error(report)
    if error is None:  # not reachable: a non-valid outcome carries an error
        raise ValueError(f"metadata validation outcome: {report.outcome}")
    _raise_engine(error, data)


class Scan:
    """What the engine reads in sequence bytes, in one pass: the FHR header and its
    checksum. ``chunks`` is an iterable of bytes. A misplaced header line (R10, G1) is
    an error at once; the rest is checked by ``record`` and ``checksum``, apart."""

    def __init__(self, chunks, kind):
        self._report = report = _run(iter(chunks), "verify", kind)
        errors = [d for d in report.diagnostics if d.severity == "error"]
        self._framing = [d for d in errors if d.layer == "framing"]
        self._yaml = [d for d in errors if d.layer == "yaml"]
        self._checksum = [d for d in errors if d.layer == "checksum"]
        self.has_header = not any(d.code == "INPUT.no-header" for d in self._framing)
        if self._framing and self.has_header:
            _raise_engine(self._framing[0])
        #: FHGFF3: native directives that disagree with the header (docs/FHGFF3.md).
        self.warnings = [
            d.message
            for d in report.warnings()
            if d.code == "FHGFF3.directive-mismatch"
        ]

    def metadata(self):
        """The header's metadata. It is not validated."""
        for diagnostic in self._framing + self._yaml:
            _raise_engine(diagnostic)
        check_values(self._report.metadata)
        return _integers.settle(self._report.metadata)

    def checksum(self):
        """The FHR checksum of the bytes, after checking the checksum header line."""
        count = [d for d in self._checksum if d.code == "R2.checksum-line-count"]
        if count or not self.has_header:
            raise ValueError("Expected exactly one scalar checksum header line")
        self.metadata()
        for diagnostic in self._checksum:
            if diagnostic.code != "R3.checksum-mismatch":
                _raise_engine(diagnostic)
        return self._report.checksum.computed

    def check_record_markers(self):
        """Raise for a raw ``>`` or ``@`` on a header line, where that is an error
        (R11)."""
        for diagnostic in self._report.diagnostics:
            if diagnostic.code == "R11.raw-record-marker":
                _raise_engine(diagnostic)


def verify(path, kind, open_input, announce, observe=None):
    """The ``verify`` command's scan, parse, validation and checksum through the
    engine. Returns ``(metadata, warnings)`` for the CLI's output, where
    ``warnings`` are the engine's R11 and FHGFF3 directive warnings in order. A
    rejection raises the engine's error, after ``announce(metadata)``. ``observe``,
    when given, is called with every chunk of the (decompressed) file."""
    if observe is None and path != "-" and os.path.isfile(path):
        # The engine reads (and decompresses) the file itself: no Python loop.
        report = _native_engine().verify(path, container=kind)
    else:
        from . import read_chunks

        def chunks():
            for chunk in read_chunks(stream):
                if observe is not None:
                    observe(chunk)
                yield chunk

        with open_input(path) as stream:
            report = _run(chunks(), "verify", kind)
    _check_report(report, announce)
    warnings = [
        d.message
        for d in report.warnings()
        if d.code in ("R11.record-marker", "FHGFF3.directive-mismatch")
    ]
    return report.metadata, warnings


def _check_report(report, announce):
    """Raise the first error of a verification ``report``, if it has one."""
    metadata = report.metadata
    if isinstance(metadata, dict) and not _errors(report, ("framing", "yaml")):
        check_values(metadata)
    if report.valid:
        return
    error = _first_error(report)
    if isinstance(metadata, dict) and error.layer not in ("framing", "yaml"):
        announce(metadata)
    if error.layer == "checksum" and error.code == "R3.checksum-mismatch":
        raise ValueError("Checksum verification failed")
    _raise_engine(error, metadata)


def strip(path, kind, output):
    """``strip`` of a file (a path, or a binary stream) through the engine (framing
    only), writing the plain payload to ``output`` (a binary file object, or a path
    such as the null device). Payload bytes already written before a late rejection
    stay in ``output``, so the caller's writer must discard it (``write_output``
    does)."""
    result = _native_engine().strip(path, container=kind, output=output)
    if not result.stripped:
        _raise_engine(result.diagnostic)
    return result


def verify_parent_links(target, kind, parents, require_all, announce):
    """``verify-links`` through the engine: its target report and the parents' rows.

    ``target`` is the target file's path and ``parents`` holds ``(path, container)``
    pairs, each path a regular file, which the engine reads in chunks. Raises the
    target's first error, after ``announce(metadata)``. A header type that does not
    belong in the target's format (R17) is not an error here; ``verify`` reports
    it."""
    rows = []
    # In groups, for the engine's limit on the number of parents. The labels are
    # not shown.
    for start in range(0, max(len(parents), 1), LINKS_PARENT_LIMIT):
        group = [
            (str(index), path, container)
            for index, (path, container) in enumerate(
                parents[start : start + LINKS_PARENT_LIMIT]
            )
        ]
        report = _native_engine().verify_parent_links(
            target, group, require_all=require_all, target_container=kind
        )
        errors = [d for d in report.target.diagnostics if d.severity == "error"]
        family = [
            d
            for d in errors
            if d.layer == "family" and d.code != "R11.raw-record-marker"
        ]
        if not family or len(family) < len(errors):
            _check_report(report.target, announce)
        check_values(report.target.metadata)
        rows.extend(report.parents)
    return report.target, rows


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
    (``python-number``). The engine marks an integer over Python's default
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
    stamped header, which is where ``combine`` prints its
    required-value warnings."""

    def __init__(self, stream, announce):
        self.stream = stream
        self.announce = announce

    def write(self, data):
        if self.announce is not None:
            announce, self.announce = self.announce, None
            announce()
        return self.stream.write(data)


def combine(metadata, metadata_format, sequence, kind, output, announce, record):
    """``combine`` of a regular-file sequence through the engine (ABI 0.3): the
    engine reads ``metadata`` (a path in ``metadata_format``, or the record as JSON
    bytes), strips and hashes ``sequence`` once, validates the stamped record and
    then writes the combined file into ``output`` (a binary file object), calling
    ``announce`` just before the first byte. A rejection raises its error."""
    result = _native_engine().combine(
        metadata,
        sequence,
        metadata_container=FORMS[metadata_format],
        container=kind,
        output=_Announced(output, announce),
    )
    if not result.written:
        _raise_engine(result.diagnostic, record)


def convert(record, output_format):
    """``convert``'s output text through the engine (ABI 0.3): it writes the
    ``record`` (an ``fhr``), already read and validated, in ``output_format``. The
    record goes as JSON, so its source (a file, a pipe, JSON-LD) does not matter."""
    source = _integers.dumps(record.__dict__).encode("utf-8")
    result = _native_engine().convert(
        source, from_container="metadata-json", to=FORMS[output_format]
    )
    if not result.written:
        # A line would be one of the output, which is not written.
        _raise_engine(result.diagnostic, record.__dict__, numbered=False)
    return result.output.decode("utf-8")


def vital_stats(source):
    """``metadata --stats-from`` statistics through the engine (ABI 0.3):
    ``(vitalStats, warnings)``, the FASTA (a path or a binary stream) read streaming."""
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


start()
