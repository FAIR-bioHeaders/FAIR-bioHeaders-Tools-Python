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
over :data:`MAX_INTEGER_DIGITS` digits is refused with :class:`IntegerLimitError`:
the R13 limit outcome, neither valid nor invalid.
"""

import decimal
import json
import secrets

#: The toolkit's documented limit on the length of an integer literal in metadata
#: (FORMAT.md R13 allows one): a longer one is a limit outcome. Far beyond any
#: real statistic, and small enough that converting a header full of such
#: literals stays fast.
MAX_INTEGER_DIGITS = 100_000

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

    def __init__(self, location, digits, limit=None, kind="FHR"):
        self.location = location
        self.digits = digits
        self.limit = MAX_INTEGER_DIGITS if limit is None else limit
        self.kind = kind
        where = location or "the metadata"
        super().__init__(
            f"{kind}: {where} is an integer of {digits} digits, longer than this "
            f"implementation's limit of {self.limit} digits; not judged valid or "
            "invalid "
            "(FORMAT.md R13 limit outcome)"
        )


def _decimal_text(value):
    """The exact decimal text of the int ``value``, at any length."""
    if value.bit_length() <= _SAFE_BITS:
        return int.__repr__(value)
    return str(decimal.Decimal(int(value)))


class ExactInt(int):
    """An ``int`` that prints exactly at any length, without the process's
    integer string conversion limit. Arithmetic on it gives plain ints."""

    __slots__ = ()

    def __repr__(self):
        return _decimal_text(self)

    __str__ = __repr__

    def __format__(self, spec):
        if spec in ("", "d"):
            return _decimal_text(self)
        return int.__format__(int(self), spec)


class _Oversize:
    """A literal over the limit, kept until its location is known."""

    __slots__ = ("digits",)

    def __init__(self, digits):
        self.digits = digits

    def __repr__(self):
        return f"<integer of {self.digits} digits>"


def parse(text):
    """The int of a decimal literal (optional sign, digits; ``_`` allowed as
    YAML 1.1 allows it), exact at any length. A literal over the limit gives a
    placeholder that :func:`settle` reports with its location."""
    digits = len(text) - (text[:1] in "+-") - text.count("_")
    if digits <= 600:
        return int(text)
    if digits > MAX_INTEGER_DIGITS:
        return _Oversize(digits)
    return ExactInt(int(decimal.Decimal(text.replace("_", ""))))


def json_int(text):
    """``parse_int`` for :func:`json.loads`."""
    return parse(text)


def loads(text, location="", kind="FHR", **kwargs):
    """:func:`json.loads` with exact integers at any length; raises
    :class:`IntegerLimitError` for one over the limit, naming its path under
    ``location``."""
    return settle(json.loads(text, parse_int=json_int, **kwargs), kind, location)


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
        raise IntegerLimitError(path, value.digits, kind=kind)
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
    while stack:
        item, where = stack.pop()
        if isinstance(item, dict):
            for key, child in item.items():
                if isinstance(key, _Oversize):
                    raise IntegerLimitError(where, key.digits, kind=kind)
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
    while stack:
        item = stack.pop()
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

    def swap(item):
        if isinstance(item, dict):
            return {key: swap(child) for key, child in item.items()}
        if isinstance(item, (list, tuple)):
            return [swap(child) for child in item]
        if (
            isinstance(item, int)
            and not isinstance(item, bool)
            and item.bit_length() > _SAFE_BITS
        ):
            found.append(_decimal_text(item))
            return f"bioheaders-exact-integer-{nonce}-{len(found) - 1}"
        return item

    text = json.dumps(swap(value), **kwargs)
    for index, digits in enumerate(found):
        text = text.replace(f'"bioheaders-exact-integer-{nonce}-{index}"', digits, 1)
    return text


def text(value):
    """The exact decimal text of an int, at any length."""
    return _decimal_text(value)
