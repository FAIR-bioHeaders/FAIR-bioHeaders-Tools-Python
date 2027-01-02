# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Build FHR metadata from typed values and compute ``vitalStats`` from FASTA.

``bioheaders metadata`` (FAIR-bioHeaders-Tools#171, specs/004-bioheaders-metadata).
Nothing here invents a required value: what the schema requires and only the
user can know must be supplied. The record carries no ``checksum``; a checksum
covers file bytes, and ``bioheaders combine`` computes and writes it.

Statistics (plan.md, "Statistics definitions"): every FASTA record with at least
one base is a scaffold; contigs are the maximal runs of non-``N`` bases inside a
scaffold, split at every run of one or more ``N``/``n``; leading and trailing
``N`` runs belong to no contig. This matches the specification's definitions,
FAIR-bioHeaders-Specification FORMAT.md rule R16 (#253).
"""

import difflib
import json
import re
import unicodedata

from . import (
    MAX_HEADER_BYTES,
    MAX_HEADER_LINES,
    SCHEMA,
    _integers,
    fhr,
    link_scheme_warnings,
    schema_validator,
    selection,
)
from .extensions import is_extension_key

# Header types the command line names. Only FHR is implemented; the others are
# recognized so that adding them later does not change the option.
TYPES = ("fhr", "fhp", "fhgff3")
SUPPORTED_TYPES = ("fhr",)

# A syntactic stand-in used only to validate the record in memory, as combine does
# before it hashes; it is never written.
_STAND_IN_CHECKSUM = "A" * 43 + "="

MASKING = tuple(
    SCHEMA["properties"]["masking"]["pattern"].strip("^$()").split("|")
)  # not-masked, hard-masked, soft-masked, repeat-masked, unknown
VITAL_STATS = SCHEMA["properties"]["vitalStats"]["properties"]

ORCID = re.compile(r"^https://orcid\.org/(\d{4}-){3}\d{3}[\dX]$", re.ASCII)
_AUTHOR = re.compile(r"(?P<name>.*?)\s*<(?P<uri>[^<>]*)>\s*")
# NCBI taxonomy ids are positive and, today, at most 7 digits; 18 keeps every id
# well inside 64 bits.
_TAXON_ID = re.compile(r"[1-9][0-9]{0,17}")
_INTEGER = re.compile(r"[0-9]+")
_MAX_INTEGER = 2**63 - 1  # what 64-bit JSON and YAML readers hold exactly
_NUMBER = re.compile(r"[0-9]+(?:\.[0-9]+)?")
# vitalStats fields --stats-from can compute: --stat may not give them with it.
COMPUTED_STATS = (
    "totalBasePairs",
    "numberContigs",
    "numberScaffolds",
    "N50",
    "L50",
    "N90",
    "L90",
    "scaffoldN50",
    "scaffoldL50",
    "scaffoldN90",
    "scaffoldL90",
    "gcContent",
)
_ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
# Unicode line breaks that are not category Cc (FORMAT.md R6).
_LINE_BREAKS = "  "
# Invisible characters that reorder or hide text: bidirectional embeddings,
# overrides and isolates, the directional marks, zero-width space and the byte
# order mark. ZWNJ and ZWJ (U+200C, U+200D) are allowed: Persian, Indic scripts
# and emoji sequences need them in ordinary text.
_INVISIBLE = frozenset(
    "\u200b\u200e\u200f\u202a\u202b\u202c\u202d\u202e" "\u2066\u2067\u2068\u2069\ufeff"
)


def current_fhr():
    """``(schema URL, schemaVersion)`` of the toolkit's current FHR release.

    The URL is the w3id alias of the bundled current release; the version is the
    highest ``schemaVersion`` that release's schema accepts."""
    url = selection.current_fhr_url()
    if url is None:  # main ahead of every release: nothing citable to write
        raise ValueError("the bundled FHR schema belongs to no release")
    versions = SCHEMA["properties"]["schemaVersion"]["enum"]
    version = max(versions, key=lambda text: tuple(int(p) for p in text.split(".")))
    return url, version


class MetadataError(ValueError):
    """A supplied value that cannot be written; the message names the option."""


def text(value, option):
    """``value`` as metadata text: non-empty, without line breaks or other control
    characters except tab, and without bidirectional controls, zero-width space or
    a byte order mark. YAML would escape them, but in a genome name or an author
    they are almost always a pasting mistake (or a way to make text read
    differently than it is), so they are refused."""
    if value is None:
        return None
    if not value.strip():
        raise MetadataError(f"{option}: the value is empty")
    for char in value:
        category = unicodedata.category(char)
        if category == "Cs":
            # A command-line byte that is not UTF-8 arrives as a lone surrogate,
            # which no UTF-8 writer (JSON, JSON-LD, HTML) can encode.
            raise MetadataError(f"{option}: the value is not valid UTF-8")
        if (category == "Cc" and char != "\t") or char in _LINE_BREAKS:
            raise MetadataError(
                f"{option}: control or line-break character {char!r} is not allowed"
            )
        if char in _INVISIBLE:
            raise MetadataError(
                f"{option}: invisible character U+{ord(char):04X} "
                f"({unicodedata.name(char, 'format character').lower()}) is not "
                "allowed: it reorders or hides the text around it"
            )
    return value


def gc_percent(gc, acgt):
    """``100 * gc / acgt`` rounded to 2 decimals, halves rounded up (away from
    zero), computed exactly in integers: 1 G/C in 32 bases is 3.125 %, written
    3.13. Python's ``round`` rounds halves to even, and on the float quotient
    also misrounds ties that binary floats cannot represent exactly."""
    hundredths = (20000 * gc + acgt) // (2 * acgt)
    return hundredths / 100


def shown(value, limit=40):
    """``value`` for an error message, shortened."""
    return repr(value if len(value) <= limit else value[:limit] + "...")


def orcid_check_digit(digits):
    """The ISO 7064 11,2 check character of the first 15 ORCID digits."""
    total = 0
    for digit in digits:
        total = (total + int(digit)) * 2
    result = (12 - total % 11) % 11
    return "X" if result == 10 else str(result)


def author(value, option):
    """``Name`` or ``Name <https://orcid.org/XXXX-XXXX-XXXX-XXXX>``."""
    value = text(value, option)
    match = _AUTHOR.fullmatch(value)
    if match is None:
        if "<" in value:
            raise MetadataError(
                f"{option}: {value!r} is neither 'Name' nor "
                "'Name <https://orcid.org/XXXX-XXXX-XXXX-XXXX>'"
            )
        return {"name": value}
    name, uri = match.group("name").strip(), match.group("uri").strip()
    if not name:
        raise MetadataError(f"{option}: {value!r} has no name before <...>")
    if not ORCID.fullmatch(uri):
        raise MetadataError(
            f"{option}: {uri!r} is not an ORCID URI; write "
            "'Name <https://orcid.org/0000-0000-0000-0000>'"
        )
    digits = uri.rsplit("/", 1)[1].replace("-", "")
    if orcid_check_digit(digits[:15]) != digits[15]:
        raise MetadataError(
            f"{option}: {uri} fails the ORCID check digit; check for a typo"
        )
    return {"name": name, "uri": uri}


def taxon_uri(value):
    if not _TAXON_ID.fullmatch(value):
        raise MetadataError(
            f"--taxon-id: {shown(value)} is not an NCBI taxonomy id (digits only, "
            "no leading zero, e.g. 9606)"
        )
    return f"https://identifiers.org/taxonomy:{value}"


def iso_date(value):
    if not _ISO_DATE.fullmatch(value):
        raise MetadataError(
            f"--date-created: {value!r} is not an ISO date (YYYY-MM-DD)"
        )
    # RFC 3339 full-date, as the schema's format: date; Python's date has no
    # year 0, which RFC 3339 allows.
    if not schema_validator.is_full_date(value):
        raise MetadataError(
            f"--date-created: {value!r} is not a date (no such calendar day)"
        )
    return value


def software(value):
    """``NAME``, ``NAME=VERSION`` or ``NAME=VERSION=URI`` (``NAME==URI`` without a
    version); the URI may itself hold ``=``. Only the name is required."""
    parts = value.split("=", 2)
    if not parts[0].strip() or (len(parts) == 2 and not parts[1].strip()):
        raise MetadataError(
            f"--assembly-software: {value!r} is not NAME, NAME=VERSION or "
            "NAME=VERSION=URI"
        )
    item = {"name": text(parts[0], "--assembly-software")}
    if len(parts) > 1 and parts[1]:
        item["version"] = text(parts[1], "--assembly-software")
    if len(parts) == 3:
        item["uri"] = text(parts[2], "--assembly-software")
    return item


def extra(value):
    """``x-key=value`` (FORMAT.md R15); the value is a string."""
    key, sep, item = value.partition("=")
    if not sep:
        raise MetadataError(f"--extra: {value!r} is not x-KEY=VALUE")
    if not is_extension_key(key):
        raise MetadataError(
            f"--extra: {key!r} is not an extension key: x- followed by an ASCII "
            "letter or digit, then letters, digits, '_', '.' or '-' "
            "(docs/FORMAT.md R15)"
        )
    return key, text(item, f"--extra {key}")


def stat(value):
    """``KEY=VALUE`` for one ``vitalStats`` field, typed by the schema."""
    key, sep, item = value.partition("=")
    if not sep or key not in VITAL_STATS:
        raise MetadataError(
            f"--stat: {value!r} is not KEY=VALUE with KEY one of "
            f"{', '.join(VITAL_STATS)}"
        )
    kind = VITAL_STATS[key]["type"]
    if kind == "string":
        return key, text(item, f"--stat {key}")
    pattern = _INTEGER if kind == "integer" else _NUMBER
    if len(item) > 30 or not pattern.fullmatch(item):
        raise MetadataError(
            f"--stat {key}: {shown(item)} is not a non-negative {kind} in decimal "
            "digits (at most 30 characters)"
        )
    number = int(item) if kind == "integer" else float(item)
    if kind == "integer" and number > _MAX_INTEGER:
        raise MetadataError(f"--stat {key}: {item} is larger than 2^63 - 1")
    return key, number


# The options for the values the schema requires and only the user can know, with
# their argparse attribute names (schema, schemaVersion: the command; checksum:
# combine).
REQUIRED = (
    ("--genome", "genome"),
    ("--taxon-name", "taxon_name"),
    ("--taxon-id", "taxon_id"),
    ("--version", "assembly_version"),
    ("--metadata-author", "metadata_author"),
    ("--assembly-author", "assembly_author"),
    ("--date-created", "date_created"),
    ("--masking", "masking"),
)


# ---------------------------------------------------------------------------
# --json: the same options as a JSON document (FAIR-bioHeaders-Tools#197,
# specs/005-metadata-json-options/contracts/metadata-options.md)

# Key (the option without its dashes) -> (argparse attribute, kind). Each value
# becomes the text its command-line option would receive, so the flags' parsing
# and checks apply unchanged and the output is the same as with the flags.
JSON_OPTIONS = {
    "type": ("header_type", "text"),
    "genome": ("genome", "text"),
    "genome-synonym": ("genome_synonym", "texts"),
    "taxon-name": ("taxon_name", "text"),
    "taxon-id": ("taxon_id", "taxon"),
    "version": ("assembly_version", "text"),
    "metadata-author": ("metadata_author", "authors"),
    "assembly-author": ("assembly_author", "authors"),
    "date-created": ("date_created", "text"),
    "masking": ("masking", "text"),
    "voucher-specimen": ("voucher_specimen", "text"),
    "accession": ("accession", "text"),
    "accession-url": ("accession_url", "text"),
    "instrument": ("instrument", "texts"),
    "scholarly-article": ("scholarly_article", "text"),
    "documentation": ("documentation", "text"),
    "identifier": ("identifier", "texts"),
    "related-link": ("related_link", "texts"),
    "funding": ("funding", "text"),
    "reuse-conditions": ("reuse_conditions", "text"),
    "assembly-software": ("assembly_software", "software"),
    "assembly-protocol": ("assembly_protocol", "text"),
    "seqcol-id": ("seqcol_id", "text"),
    "stats-from": ("stats_from", "text"),
    "stat": ("stat", "stats"),
    "extra": ("extra", "pairs"),
}
# The members of each kind of object in a list.
_JSON_MEMBERS = {
    "authors": (("name",), ("orcid",)),
    "software": (("name",), ("version", "uri")),
    "stats": (("key", "value"), ()),
    "pairs": (("key", "value"), ()),
}
MAX_JSON_BYTES = MAX_HEADER_BYTES  # 1 MiB, the metadata limit readers may enforce


def _metadata_int(text):
    value = _integers.parse(text)
    if not isinstance(value, int):
        # No option takes so long a number (--stat takes 30 characters).
        if value.total:
            raise MetadataError(
                f"the numbers total {value.digits} digits, more than the limit of "
                f"{_integers.MAX_INTEGER_DIGITS_TOTAL} digits in one document"
            )
        raise MetadataError(
            f"a number of {value.digits} digits is longer than the integer limit "
            f"of {_integers.MAX_INTEGER_DIGITS} digits"
        )
    return value


def _json_type(value):
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "a boolean"
    if isinstance(value, (int, float)):
        return "a number"
    return {str: "text", list: "a list", dict: "an object"}.get(
        type(value), type(value).__name__
    )


def _unique_object(pairs):
    seen = {}
    for key, value in pairs:
        if key in seen:
            raise MetadataError(f"key {key!r} appears twice in one object")
        seen[key] = value
    return seen


def _refuse_constant(name):
    raise MetadataError(f"{name} is not a JSON number")


def _json_text(value, where):
    if not isinstance(value, str):
        raise MetadataError(f"{where}: expected text, found {_json_type(value)}")
    return value


def _json_entries(value, where, kind):
    if not isinstance(value, list):
        raise MetadataError(f"{where}: expected a list, found {_json_type(value)}")
    if kind == "texts":
        return [_json_text(item, f"{where}[{i}]") for i, item in enumerate(value)]
    required, optional = _JSON_MEMBERS[kind]
    entries = []
    for i, item in enumerate(value):
        place = f"{where}[{i}]"
        if not isinstance(item, dict):
            raise MetadataError(
                f"{place}: expected an object, found {_json_type(item)}"
            )
        unknown = [key for key in item if key not in required + optional]
        if unknown:
            raise MetadataError(
                f"{place}: unknown key {unknown[0]!r}; the keys are "
                f"{', '.join(required + optional)}"
            )
        for key in required:
            if key not in item or item[key] is None:
                raise MetadataError(f"{place}: {key!r} is required")
        entries.append(_json_entry(kind, item, place))
    return entries


def _json_entry(kind, item, place):
    """One list object as the text of its command-line option."""
    if kind in ("stats", "pairs"):
        key = _json_text(item["key"], f"{place}.key")
        value = item["value"]
        if kind == "stats" and type(value) in (int, float, _integers.ExactInt):
            # A vitalStats number; its decimal text is checked as --stat checks it.
            value = str(value)
        return f"{key}={_json_text(value, f'{place}.value')}"
    given = {
        key: _json_text(value, f"{place}.{key}")
        for key, value in item.items()
        if value is not None
    }
    if kind == "authors":
        name = given["name"]
        if "<" in name or ">" in name:
            # The command-line form would read <...> as the ORCID.
            raise MetadataError(f"{place}.name: '<' and '>' are not allowed in a name")
        if "orcid" not in given:
            return name
        return f"{name} <{given['orcid']}>"
    # software: NAME[=VERSION[=URI]]; the name and version cannot hold "=", which
    # the command-line form uses as its separator.
    name, version = given["name"], given.get("version")
    for key, value in (("name", name), ("version", version)):
        if value is not None and "=" in value:
            raise MetadataError(f"{place}.{key}: '=' is not allowed in the {key}")
    if version == "":
        raise MetadataError(f"{place}.version: the value is empty")
    text = name
    if version is not None or "uri" in given:
        text += "=" + (version or "")
    if "uri" in given:
        text += "=" + given["uri"]
    return text


def options_from_json(content, source="--json"):
    """The metadata options of a JSON options document (``bytes``), as a mapping
    from argparse attribute to the value its command-line option would give.

    Raises ``MetadataError`` for anything the documented format does not define:
    invalid JSON or UTF-8, a byte order mark, duplicate keys, NaN or Infinity,
    unknown keys, values of the wrong JSON type, or more than 1 MiB."""
    if len(content) > MAX_JSON_BYTES:
        raise MetadataError(f"{source}: the document is larger than 1 MiB")
    if content.startswith(b"\xef\xbb\xbf"):
        raise MetadataError(f"{source}: the document starts with a byte order mark")
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError as error:
        raise MetadataError(
            f"{source}: the document is not UTF-8 (byte {error.start})"
        ) from None
    try:
        with _integers.budget():
            document = json.loads(
                text,
                object_pairs_hook=_unique_object,
                parse_constant=_refuse_constant,
                # Exact at any length, so a long number gets the option
                # checks' own message.
                parse_int=_metadata_int,
            )
    except MetadataError as error:
        raise MetadataError(f"{source}: {error}") from None
    except json.JSONDecodeError as error:
        raise MetadataError(
            f"{source}: not JSON: {error.msg} (line {error.lineno}, column "
            f"{error.colno})"
        ) from None
    except RecursionError:
        raise MetadataError(f"{source}: the document is nested too deeply") from None
    if not isinstance(document, dict):
        raise MetadataError(
            f"{source}: expected a JSON object of options, found "
            f"{_json_type(document)}"
        )
    options = {}
    for key, value in document.items():
        if key not in JSON_OPTIONS:
            close = difflib.get_close_matches(
                key.replace("_", "-").lower(), JSON_OPTIONS, n=1
            )
            hint = f" (did you mean {close[0]!r}?)" if close else ""
            raise MetadataError(f"{source}: unknown key {key!r}{hint}")
        name, kind = JSON_OPTIONS[key]
        if value is None or value == []:
            continue  # not given
        where = f"{source}: {key}"
        if kind == "text":
            options[name] = _json_text(value, where)
        elif kind == "taxon":
            if isinstance(value, int) and not isinstance(value, bool):
                value = str(value)
            options[name] = _json_text(value, where)
        else:
            options[name] = _json_entries(value, where, kind)
    return options


def missing_required(args):
    return [option for option, name in REQUIRED if not getattr(args, name)]


def require(args):
    """Raise ``MetadataError`` listing every missing required option."""
    missing = missing_required(args)
    if missing:
        raise MetadataError(
            f"missing required value{'s' if len(missing) > 1 else ''}: "
            f"{', '.join(missing)} (FHR metadata never invents them)"
        )


def build_record(args, vital_stats=None):
    """The FHR record for parsed ``args`` (an ``argparse.Namespace``).

    ``vital_stats`` holds statistics computed from a FASTA. Raises
    ``MetadataError`` for a missing or malformed value."""
    require(args)
    url, version = current_fhr()
    record = {"schema": url, "schemaVersion": version}
    record["genome"] = text(args.genome, "--genome")
    if args.genome_synonym:
        record["genomeSynonym"] = [
            text(item, "--genome-synonym") for item in args.genome_synonym
        ]
    record["taxon"] = {
        "name": text(args.taxon_name, "--taxon-name"),
        "uri": taxon_uri(args.taxon_id),
    }
    record["version"] = text(args.assembly_version, "--version")
    record["metadataAuthor"] = [
        author(item, "--metadata-author") for item in args.metadata_author
    ]
    record["assemblyAuthor"] = [
        author(item, "--assembly-author") for item in args.assembly_author
    ]
    record["dateCreated"] = iso_date(args.date_created)
    if args.voucher_specimen is not None:
        record["voucherSpecimen"] = text(args.voucher_specimen, "--voucher-specimen")
    if args.accession is not None:
        record["accessionID"] = {"name": text(args.accession, "--accession")}
        if args.accession_url is not None:
            record["accessionID"]["url"] = text(args.accession_url, "--accession-url")
    elif args.accession_url is not None:
        raise MetadataError("--accession-url needs --accession")
    if args.instrument:
        record["instrument"] = [text(item, "--instrument") for item in args.instrument]
    if args.scholarly_article is not None:
        record["scholarlyArticle"] = text(args.scholarly_article, "--scholarly-article")
    if args.documentation is not None:
        record["documentation"] = text(args.documentation, "--documentation")
    if args.identifier:
        record["identifier"] = [text(item, "--identifier") for item in args.identifier]
    if args.related_link:
        record["relatedLink"] = [
            text(item, "--related-link") for item in args.related_link
        ]
    if args.funding is not None:
        record["funding"] = text(args.funding, "--funding")
    if args.reuse_conditions is not None:
        record["reuseConditions"] = text(args.reuse_conditions, "--reuse-conditions")
    if args.masking not in MASKING:
        raise MetadataError(
            f"--masking: {args.masking!r} is not one of {', '.join(MASKING)}"
        )
    record["masking"] = args.masking
    stats = dict(vital_stats or {})
    for key, value in (stat(item) for item in args.stat or ()):
        if getattr(args, "stats_from", None) is not None and key in COMPUTED_STATS:
            raise MetadataError(
                f"--stat {key}: --stats-from computes this value; give one or the "
                "other"
            )
        if key in stats:
            raise MetadataError(f"--stat {key}: given more than once")
        stats[key] = value
    if stats:
        record["vitalStats"] = {key: stats[key] for key in VITAL_STATS if key in stats}
    if args.assembly_software:
        record["assemblySoftware"] = [software(item) for item in args.assembly_software]
    if args.assembly_protocol is not None:
        record["assemblyProtocol"] = text(args.assembly_protocol, "--assembly-protocol")
    if args.seqcol_id is not None:
        record["seqcol_id"] = text(args.seqcol_id, "--seqcol-id")
    for key, value in (extra(item) for item in args.extra or ()):
        if key in record:
            raise MetadataError(f"--extra: {key} given more than once")
        record[key] = value
    return record


def check_record(record):
    """Validate ``record`` (no checksum) against its bundled schema.

    The checksum requirement is set aside by validating a copy with a stand-in
    value; R14 link schemes, which the schema only warns about, are refused, and
    the FASTA header rendering must stay within the reader limits."""
    if "checksum" in record:
        raise ValueError("metadata written by this command carries no checksum")
    data = fhr(**record, checksum=_STAND_IN_CHECKSUM)
    data.fhr_validate()
    problems = link_scheme_warnings(data.__dict__)
    if problems:
        raise MetadataError("; ".join(problems))
    # Measured with the checksum line combine adds, so combine cannot fail later.
    header = data.output_fasta().encode("utf-8")
    if len(header) > MAX_HEADER_BYTES or header.count(b"\n") > MAX_HEADER_LINES:
        raise MetadataError(
            "the metadata exceeds the header limits readers may enforce (1 MiB, "
            "10,000 lines; docs/FORMAT.md)"
        )


def render(record, format_name):
    """YAML (R11, R12, R13: safe to embed as header lines) or JSON text."""
    data = fhr(**record)
    if format_name == "json":
        return data.output_json()
    # The FASTA rendering is R12 YAML with R11 escapes; drop its ";~" prefix.
    return "".join(line[2:] + "\n" for line in data.output_fasta().splitlines() if line)
