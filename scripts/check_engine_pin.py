#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Check the installed toolkit and engine against .github/engine-pin.json.

    python scripts/check_engine_pin.py --pin PIN.json --checkout DIR

Run it with the test environment's interpreter from a directory outside the
checkout (pytest.yaml). It fails unless:

- ``bioheaders`` and ``fair_bioheaders_tools`` are imported from installed
  files, not from the checkout DIR (review finding on #14: running through
  ``poetry -C DIR run`` puts the working directory back in the checkout, so the
  source tree, not the installed toolkit, was checked);
- the engine's package version and ABI equal the pin;
- the installed toolkit's required ABI equals the pin.
"""

import argparse
import json
import sys
from pathlib import Path


class PinError(Exception):
    """The installed packages do not match the pin."""


def inside(path, checkout):
    """Whether PATH lies in the CHECKOUT directory tree."""
    path, checkout = Path(path).resolve(), Path(checkout).resolve()
    return path == checkout or checkout in path.parents


def check(pin, checkout):
    import bioheaders

    if inside(bioheaders.__file__, checkout):
        raise PinError(
            f"bioheaders was imported from the checkout ({bioheaders.__file__}), "
            "not the installed toolkit; run from outside the checkout"
        )
    import fair_bioheaders_tools as fht

    from bioheaders import _engine

    if inside(fht.__file__, checkout):
        raise PinError(
            f"fair_bioheaders_tools was imported from the checkout ({fht.__file__})"
        )
    problems = []
    if fht.__version__ != pin["version"]:
        problems.append(f"engine version {fht.__version__} != pin {pin['version']}")
    if fht.ABI_VERSION != pin["abi"]:
        problems.append(f"engine ABI {fht.ABI_VERSION} != pin {pin['abi']}")
    if _engine.REQUIRED_ABI != pin["abi"]:
        problems.append(f"toolkit needs ABI {_engine.REQUIRED_ABI} != pin {pin['abi']}")
    if problems:
        raise PinError("; ".join(problems))
    return (
        f"bioheaders {bioheaders.__file__}; fair-bioheaders-tools {fht.__version__} "
        f"(engine {fht.ENGINE_VERSION}, ABI {fht.ABI_VERSION}) from {fht.__file__}; "
        f"toolkit needs ABI {_engine.REQUIRED_ABI}"
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pin", type=Path, required=True)
    parser.add_argument("--checkout", type=Path, required=True)
    args = parser.parse_args(argv)
    pin = json.loads(args.pin.read_text(encoding="utf-8"))
    try:
        print(check(pin, args.checkout))
    except PinError as error:
        print(f"check_engine_pin.py: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
