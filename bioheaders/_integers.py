"""Exact integers of any length in metadata (FAIR-bioHeaders-Specification R13).

Integer literals are exact whatever their length (FORMAT.md R13). CPython limits
``int`` to and from decimal text to ``sys.get_int_max_str_digits()`` digits (4300
by default), process-wide. This module reads and writes longer integers without
changing that setting, so a library caller's own limit and other threads are left
alone:

* text to ``int`` goes through :class:`decimal.Decimal`, which has no such limit;
* :class:`ExactInt`, an ``int`` subclass, prints itself the same way, so
  ``str``, ``repr``, f-strings, YAML output and schema error messages are exact;
* :func:`dumps` writes JSON with such integers exact (the ``json`` encoder calls
  ``int.__repr__`` directly, so a subclass alone is not enough).

Decimal conversion takes time quadratic in the number of digits, so a literal
over :data:`MAX_INTEGER_DIGITS` digits, or long literals in one document over
:data:`MAX_INTEGER_DIGITS_TOTAL` digits together, are refused with
:class:`IntegerLimitError`: the R13 limit outcome, neither valid nor invalid.
Printf-style ``"%d" % value`` is CPython's own conversion, which an ``int``
subclass cannot change: it still applies the process's limit, so use ``str``
or :func:`format` for long integers.
"""

import contextvars
import decimal
import json
import re
import secrets
from contextlib import contextmanager

#: The toolkit's documented limit on the length of an integer literal in metadata
#: (FORMAT.md R13 allows one): a longer one is a limit outcome. Far beyond any
#: real statistic, and small enough that converting a header full of such
#: literals stays fast.
MAX_INTEGER_DIGITS = 100_000
#: The limit on the digits of long integer literals (over 600 digits each)
#: in one document: a header, metadata file or JSON-LD document. It bounds the
#: conversion time of a document to about that of ten literals at the
#: per-literal limit; past it the document is a limit outcome too.
MAX_INTEGER_DIGITS_TOTAL = 1_000_000

# An integer of at most this many bits has fewer than 640 decimal digits, the
# lowest limit sys.set_int_max_str_digits accepts, so plain int conversion is
# safe for it whatever this process's limit is.
_SAFE_BITS = 2000
_POWERS: "dict[int, int]" = {}


class IntegerLimitError(ValueError):
    """An integer literal is longer than :data:`MAX_INTEGER_DIGITS` digits.

    This is FORMAT.md R13's limit outcome: the record is neither valid nor
    invalid; this implementation does not judge it. ``location`` names the
    value (a dotted path such as ``vitalStats.totalBasePairs``), ``digits``
    its length (a lower bound for an integer that was not read from text) and
    ``limit`` the limit. A subclass of ``ValueError`` so that existing callers
    still catch it; check for this class first to tell it apart from an
    invalid record.
    """

    def __init__(self, location, digits, limit=None, kind="FHR", total=False):
        self.location = location
        self.digits = digits
        self.total = total
        if limit is None:
            limit = MAX_INTEGER_DIGITS_TOTAL if total else MAX_INTEGER_DIGITS
        self.limit = limit
        self.kind = kind
        where = location or "the metadata"
        if total:
            what = (
                f"{where} brings the long integer literals of the document to "
                f"{digits} digits, more than this implementation's limit of "
                f"{limit} digits in one document"
            )
        else:
            what = (
                f"{where} is an integer of {digits} digits, longer than this "
                f"implementation's limit of {limit} digits"
            )
        super().__init__(
            f"{kind}: {what}; not judged valid or invalid "
            "(FORMAT.md R13 limit outcome)"
        )


def _decimal_text(value, location=""):
    """The exact decimal text of the int ``value``, at any length up to
    MAX_INTEGER_DIGITS digits; over it, IntegerLimitError (checked from the
    bit length first, so no quadratic conversion runs)."""
    if value.bit_length() <= _SAFE_BITS:
        return int.__repr__(value)
    if _over_limit(value):
        raise IntegerLimitError(location, _digits_at_least(value))
    return str(decimal.Decimal(int(value)))


# A format spec for the decimal presentation: [[fill]align][sign][0][width]
# [grouping][d|n].
_DECIMAL_SPEC = re.compile(
    r"(?:(?P<fill>.)?(?P<align>[<>=^]))?(?P<sign>[-+ ]?)(?P<zero>0?)"
    r"(?P<width>[0-9]*)(?P<group>[,_]?)(?P<type>[dn]?)",
    re.S,
)


def _group(digits, separator):
    head = len(digits) % 3 or 3
    parts = [digits[:head]] + [
        digits[index : index + 3] for index in range(head, len(digits), 3)
    ]
    return separator.join(parts)


def _format_decimal(value, spec):
    """``format(value, spec)`` for a long int and a decimal spec, exactly as
    ``int.__format__`` gives it without the interpreter limit. Other
    presentations (``x``, ``b``, ``o``: power-of-two bases, which have no
    limit; ``e``, ``f``, ``%``: through float) are Python's own. The ``n``
    presentation does not apply the locale's digit grouping (it prints as
    ``d``)."""
    match = _DECIMAL_SPEC.fullmatch(spec)
    if value.bit_length() <= _SAFE_BITS or match is None:
        return int.__format__(int(value), spec)
    int.__format__(0, spec)  # Python's own errors for a bad spec
    digits = _decimal_text(abs(value))
    sign = "-" if value < 0 else {"+": "+", " ": " "}.get(match["sign"], "")
    zero = bool(match["zero"])
    fill = match["fill"] or ("0" if zero else " ")
    align = match["align"] or ("=" if zero else ">")
    width = int(match["width"] or 0)
    separator = match["group"]
    if separator and fill == "0" and align == "=":
        # Zero padding takes part in the grouping, as in CPython: enough
        # zeros to fill the width, never a separator first.
        least = width - len(sign)
        count = len(digits)
        while count + (count - 1) // 3 < least:
            count += 1
        return sign + _group(digits.rjust(count, "0"), separator)
    if separator:
        digits = _group(digits, separator)
    pad = max(0, width - len(sign) - len(digits))
    if align == "=":
        return sign + fill * pad + digits
    body = sign + digits
    if align == "<":
        return body + fill * pad
    if align == "^":
        return fill * (pad // 2) + body + fill * (pad - pad // 2)
    return fill * pad + body


class ExactInt(int):
    """An ``int`` that prints exactly at any length, without the process's
    integer string conversion limit. Arithmetic on it gives plain ints."""

    __slots__ = ()

    def __repr__(self):
        return _decimal_text(self)

    __str__ = __repr__

    def __format__(self, spec):
        return _format_decimal(self, spec)


class _Oversize:
    """A literal over the limit, kept until its location is known."""

    __slots__ = ("digits", "total")

    def __init__(self, digits, total=False):
        self.digits = digits
        self.total = total

    def __repr__(self):
        return f"<integer of {self.digits} digits>"


# Digits of long literals read so far in the current document (``budget``).
_SPENT: "contextvars.ContextVar[list[int] | None]" = contextvars.ContextVar(
    "bioheaders_integer_digits", default=None
)


@contextmanager
def budget():
    """Count the long literals read in the block against
    MAX_INTEGER_DIGITS_TOTAL (one document); nested blocks share the
    outermost count. Per context, so threads and async tasks each have their
    own count."""
    if _SPENT.get() is not None:  # already counting this document
        yield
        return
    token = _SPENT.set([0])
    try:
        yield
    finally:
        _SPENT.reset(token)


def _digits(value):
    """The exact number of decimal digits of the int ``value`` (no sign),
    without converting it to text."""
    digits = _digits_at_least(value)
    if digits not in _POWERS:
        _POWERS[digits] = 10**digits
    return digits + 1 if abs(value) >= _POWERS[digits] else digits


def _spend(digits):
    """Count ``digits`` (a long integer's length) against the document's
    total; an _Oversize placeholder when the total is over the limit."""
    spent = _SPENT.get()
    if spent is not None:
        spent[0] += digits
        if spent[0] > MAX_INTEGER_DIGITS_TOTAL:
            return _Oversize(spent[0], total=True)
    return None


def account(value):
    """``value``, an int read in another notation (a YAML hex literal), counted
    as :func:`parse` counts a decimal one: a placeholder over a limit."""
    if value.bit_length() <= _SAFE_BITS - 10:
        return value
    digits = _digits(value)
    if digits <= 600:
        return value
    if digits > MAX_INTEGER_DIGITS:
        return _Oversize(digits)
    return _spend(digits) or ExactInt(value)


def exceeds_limits(value):
    """Whether JSON-like ``value`` holds an integer over MAX_INTEGER_DIGITS
    digits, or integers of more than 600 digits that total more than
    MAX_INTEGER_DIGITS_TOTAL: what the readers report as a limit outcome. A
    container referenced more than once counts each time, as its JSON text
    would; a cycle (which has no JSON text) is not followed round."""
    total = 0
    path = set()  # ids of the containers on the way to the current item
    stack = [(False, value)]
    while stack:
        leaving, item = stack.pop()
        if leaving:
            path.discard(id(item))
            continue
        if isinstance(item, (dict, list, tuple)):
            if id(item) in path:
                continue
            path.add(id(item))
            stack.append((True, item))
            values = item.values() if isinstance(item, dict) else item
            stack.extend((False, child) for child in values)
        elif (
            isinstance(item, int)
            and not isinstance(item, bool)
            and item.bit_length() > _SAFE_BITS - 10
        ):
            if _over_limit(item):
                return True
            digits = _digits(item)
            if digits > 600:
                total += digits
                if total > MAX_INTEGER_DIGITS_TOTAL:
                    return True
    return False


def check_limits(value, kind="FHR"):
    """Raise :class:`IntegerLimitError` for the first integer in JSON-like
    ``value`` over the limits of :func:`exceeds_limits`, naming its path."""
    if not exceeds_limits(value):
        return
    with budget():
        path = set()  # ids of the containers on the way to the current item
        stack = [(False, "", value)]
        while stack:
            leaving, where, item = stack.pop()
            if leaving:
                path.discard(id(item))
            elif isinstance(item, (dict, list, tuple)):
                if id(item) in path:
                    continue
                path.add(id(item))
                stack.append((True, where, item))
                if isinstance(item, dict):
                    inner = [
                        (f"{where}.{k}" if where else str(k), v)
                        for k, v in item.items()
                    ]
                else:
                    inner = [(f"{where}[{i}]", v) for i, v in enumerate(item)]
                stack.extend((False, here, child) for here, child in reversed(inner))
            elif isinstance(item, int) and not isinstance(item, bool):
                _exact(account(item), where, kind)


def parse(text):
    """The int of a decimal literal (optional sign, digits; ``_`` allowed as
    YAML 1.1 allows it), exact at any length. A literal over the limit, or one
    that takes the document over its total (inside :func:`budget`), gives a
    placeholder that :func:`settle` reports with its location."""
    digits = len(text.lstrip("+-").replace("_", "").lstrip("0")) or 1
    if digits <= 600:
        return int(text)
    if digits > MAX_INTEGER_DIGITS:
        return _Oversize(digits)
    over = _spend(digits)
    if over is not None:
        return over
    return ExactInt(int(decimal.Decimal(text.replace("_", ""))))


def json_int(text):
    """``parse_int`` for :func:`json.loads`."""
    return parse(text)


def loads(text, location="", kind="FHR", **kwargs):
    """:func:`json.loads` with exact integers at any length; raises
    :class:`IntegerLimitError` for one over the limit, naming its path under
    ``location``."""
    with budget():
        data = json.loads(text, parse_int=json_int, **kwargs)
    return settle(data, kind, location)


def _over_limit(value):
    """Whether the int ``value`` has more than MAX_INTEGER_DIGITS digits."""
    if value.bit_length() <= MAX_INTEGER_DIGITS * 3:
        return False  # under 10**MAX_INTEGER_DIGITS
    if MAX_INTEGER_DIGITS not in _POWERS:
        _POWERS[MAX_INTEGER_DIGITS] = 10**MAX_INTEGER_DIGITS
    return abs(value) >= _POWERS[MAX_INTEGER_DIGITS]


def _digits_at_least(value):
    # bit_length * log10(2), rounded down: never more than the real length.
    return int((value.bit_length() - 1) * 0.30102999566398) + 1


def _exact(value, path, kind):
    if isinstance(value, _Oversize):
        raise IntegerLimitError(path, value.digits, kind=kind, total=value.total)
    if (
        isinstance(value, int)
        and not isinstance(value, bool)
        and value.bit_length() > _SAFE_BITS
    ):
        if _over_limit(value):
            raise IntegerLimitError(path, _digits_at_least(value), kind=kind)
        if not isinstance(value, ExactInt):
            return ExactInt(value)
    return value


def settle(value, kind="FHR", path=""):
    """Make every integer in ``value`` (JSON-like data, changed in place where
    it is a dict or list) print exactly, and return it.

    A literal read over the limit, or an int over it, raises
    :class:`IntegerLimitError` naming its dotted path. A plain int too long
    for the process's conversion limit becomes an :class:`ExactInt`."""
    stack = [(value, path)]
    value = _exact(value, path, kind)
    seen = set()  # containers already walked: a cycle is walked once
    while stack:
        item, where = stack.pop()
        if isinstance(item, (dict, list)):
            if id(item) in seen:
                continue
            seen.add(id(item))
        if isinstance(item, dict):
            for key, child in item.items():
                if isinstance(key, _Oversize):
                    raise IntegerLimitError(
                        where, key.digits, kind=kind, total=key.total
                    )
                here = f"{where}.{key}" if where else str(key)
                item[key] = _exact(child, here, kind)
                stack.append((item[key], here))
        elif isinstance(item, list):
            for index, child in enumerate(item):
                here = f"{where}[{index}]"
                item[index] = _exact(child, here, kind)
                stack.append((item[index], here))
    return value


def _needs_help(value):
    stack = [value]
    seen = set()  # a cycle is left to json.dumps, which reports it
    while stack:
        item = stack.pop()
        if isinstance(item, (dict, list, tuple)):
            if id(item) in seen:
                continue
            seen.add(id(item))
        if isinstance(item, dict):
            stack.extend(item.values())
        elif isinstance(item, (list, tuple)):
            stack.extend(item)
        elif (
            isinstance(item, int)
            and not isinstance(item, bool)
            and item.bit_length() > _SAFE_BITS
        ):
            return True
    return False


def dumps(value, **kwargs):
    """:func:`json.dumps` with integers of any length written exactly."""
    if not _needs_help(value):
        return json.dumps(value, **kwargs)
    nonce = secrets.token_hex(16)
    found = []
    active = set()  # containers on the current path

    def swap(item):
        if isinstance(item, (dict, list, tuple)):
            if id(item) in active:
                raise ValueError("Circular reference detected")
            active.add(id(item))
            try:
                if isinstance(item, dict):
                    return {key: swap(child) for key, child in item.items()}
                return [swap(child) for child in item]
            finally:
                active.discard(id(item))
        if (
            isinstance(item, int)
            and not isinstance(item, bool)
            and item.bit_length() > _SAFE_BITS
        ):
            found.append(_decimal_text(item))  # IntegerLimitError over the limit
            return f"bioheaders-exact-integer-{nonce}-{len(found) - 1}"
        return item

    text = json.dumps(swap(value), **kwargs)
    placeholder = re.compile(f'"bioheaders-exact-integer-{nonce}-([0-9]+)"')
    return placeholder.sub(lambda match: found[int(match[1])], text)


def text(value):
    """The exact decimal text of an int, at any length."""
    return _decimal_text(value)
