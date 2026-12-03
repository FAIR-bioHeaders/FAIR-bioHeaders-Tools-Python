#!/usr/bin/env python3
"""Offline JATS 1.4 Archiving XSD validation for the NPP projection fragment.

Purpose (FAIR-bioHeaders-Tools#169 line, review follow-up):
validate the ELEMENTS emitted by the accepted NPP slice's projection - in
their intended document contexts - against the NLM JATS **Archiving and
Publishing 1.4** schema set, fully offline from the vendored closure in
``tests/data/jats14/xsd/`` (sha256 manifest + scoped license notice beside it;
35 vendored files, 34 in the active import closure - ``mathml2/common/xlink-href.xsd``
is retained upstream material not transitively referenced).

Why Archiving 1.4: it is the tag set the ACCEPTED crosswalk itself pins
(``targets.jats.reference = jats.nlm.nih.gov/archiving/tag-library/1.4``,
NISO Z39.96-2024 per the recorded Q3 decision). Conclusions here are about
that pinned target ONLY: passing wrapped fragments is NOT validity against
other JATS packages or versions (Publishing-only content models differ), is
NOT full-article validity (the wrapper shells are deliberately minimal and
fictitious), and is NOT production venue or Janeway compatibility (Q3b,
open - specification #292).

The corrected 0.1.1 fragment (specification #308/#309, reconciled by #310)
carries legal kwd markup and JATS day/month/year date order, so every context
case below must PASS and ``EXPECTED_CURRENT_DEFECTS`` is retired (empty). The
draft.2 defects and their reproductions remain historical in #308/#309 and the
merged draft.3 bytes; do not reintroduce a defect allowance here. Misuse
negatives (elements in forbidden contexts) still must be rejected.

Usage:  python3 scripts/check_jats_1_4.py [accepted-fragment.xml]
Exit:   0 when observed results equal the registered expectations table.
"""

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "tests" / "data" / "jats14"
XSD = DATA / "xsd" / "JATS-archivearticle1-4.xsd"
FRAGMENT = DATA / "accepted-fragment.xml"

FRONT_SHELL = (
    '<article xmlns:xlink="http://www.w3.org/1999/xlink" dtd-version="1.4">'
    "<front><journal-meta><journal-title-group><journal-title>J</journal-title></journal-title-group>"
    "<issn>0000-0000</issn><publisher><publisher-name>New Prairie Press</publisher-name></publisher>"
    "</journal-meta><article-meta><title-group><article-title>T</article-title></title-group>"
    "<pub-date><year>2026</year></pub-date><volume>1</volume>"
    "{payload}</article-meta></front><body><sec><title>t</title><p>x</p></sec></body></article>"
)
BODY_SHELL = (
    '<article xmlns:xlink="http://www.w3.org/1999/xlink" dtd-version="1.4">'
    "<front><journal-meta><journal-title-group><journal-title>J</journal-title></journal-title-group>"
    "<issn>0000-0000</issn><publisher><publisher-name>New Prairie Press</publisher-name></publisher>"
    "</journal-meta><article-meta><title-group><article-title>T</article-title></title-group>"
    "<pub-date><year>2026</year></pub-date><volume>1</volume></article-meta></front>"
    "<body><sec>{payload}</sec></body></article>"
)
BODY_TOP_SHELL = (
    '<article xmlns:xlink="http://www.w3.org/1999/xlink" dtd-version="1.4">'
    "<front><journal-meta><journal-title-group><journal-title>J</journal-title></journal-title-group>"
    "<issn>0000-0000</issn><publisher><publisher-name>New Prairie Press</publisher-name></publisher>"
    "</journal-meta><article-meta><title-group><article-title>T</article-title></title-group>"
    "<pub-date><year>2026</year></pub-date><volume>1</volume></article-meta></front>"
    "<body><sec><p>x</p></sec>{payload}</body></article>"
)
PARA_SHELL = BODY_SHELL.replace("<sec>{payload}</sec>", "<sec><p>{payload}</p></sec>")
BACK_SHELL = (
    '<article xmlns:xlink="http://www.w3.org/1999/xlink" dtd-version="1.4">'
    "<front><journal-meta><journal-title-group><journal-title>J</journal-title></journal-title-group>"
    "<issn>0000-0000</issn><publisher><publisher-name>New Prairie Press</publisher-name></publisher>"
    "</journal-meta><article-meta><title-group><article-title>T</article-title></title-group>"
    "<pub-date><year>2026</year></pub-date><volume>1</volume></article-meta></front>"
    "<body><sec><p>x</p></sec></body><back>{payload}</back></article>"
)

HISTORY_SHELL = FRONT_SHELL.replace(
    "<pub-date><year>2026</year></pub-date><volume>1</volume>{payload}",
    "<pub-date><year>2026</year></pub-date><volume>1</volume><history>{payload}</history>",
)
SUPP_SHELL = BACK_SHELL.replace(
    "<back>{payload}</back>",
    "<back><supplementary-materials>{payload}</supplementary-materials></back>",
)

# element -> (context shell, expected against the corrected 0.1.1 bytes)
# "pass" = must validate. The draft.2 kwd/@specific-use and date-child-order
# defects were corrected in specification #309 and reconciled to 0.1.1 (#310);
# both cases now PASS and EXPECTED_CURRENT_DEFECTS is retired (empty).
CASES = {
    "table-wrap": (BODY_SHELL, "pass"),
    "kwd-group": (FRONT_SHELL, "pass"),  # 0.1.1: bare kwd text, no specific-use
    "funding-group": (FRONT_SHELL, "pass"),
    "date": (
        HISTORY_SHELL,
        "pass",
    ),  # 0.1.1: JATS date-model child order day, month, year
    "related-object": (BODY_SHELL, "pass"),  # legal in body/sec content
    "supplementary-material": (PARA_SHELL, "pass"),  # para-level position inside sec/p
}
# CONTROL: the corrected kwd-group (attribute stripped) and date (children in
# JATS order) MUST pass. Against the corrected 0.1.1 fragment these transforms
# are no-ops, retained as explicit positives that the legal forms validate.
CORRECTED_CONTROLS = {
    "kwd-group (corrected copy)": ("kwd-group", FRONT_SHELL),
    "date (corrected copy)": ("date", HISTORY_SHELL),
}
# Retired: the draft.2 accepted-golden defects (kwd/@specific-use, date child
# order) are corrected in 0.1.1; no current defect allowances remain. Historical
# reproductions live in specification #308/#309 and the merged draft.3 bytes.
EXPECTED_CURRENT_DEFECTS = {}
# extra negatives: elements in contexts JATS forbids (schema must reject)
MISUSE_CASES = {
    "kwd-group in body": (BODY_SHELL, "kwd-group"),
    "table-wrap in front": (FRONT_SHELL, "table-wrap"),
}


def extract(frag: str, tag: str) -> str:
    m = re.search(rf"<{tag}\b.*?</{tag}>", frag, re.S)
    if not m:
        raise SystemExit(f"fragment does not contain <{tag}>")
    return m.group(0)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    fragment_path = Path(argv[0]) if argv else FRAGMENT
    frag = fragment_path.read_text(encoding="utf-8")
    manifest = json.loads((DATA / "schema-manifest.json").read_text(encoding="utf-8"))
    for rel, pin in manifest["files"].items():
        actual = hashlib.sha256((DATA / "xsd" / rel).read_bytes()).hexdigest()
        if actual != pin["sha256"]:
            raise SystemExit(f"SCHEMA DRIFT: {rel}")
    import xmlschema  # dev dependency; module-level import kept lazy for stdlib-only checkouts

    xs = xmlschema.XMLSchema(str(XSD), base_url=str(XSD.parent))
    results, failures = {}, []
    for tag, (shell, expect) in CASES.items():
        payload = extract(frag, tag)
        doc = shell.format(payload=payload, payload_h="")
        ok = not list(xs.iter_errors(doc))
        results[tag] = "pass" if ok else "defect"
        if ok != (expect == "pass"):
            failures.append(f"{tag}: expected {expect}, validated={ok}")
    for name, (tag, shell) in CORRECTED_CONTROLS.items():
        payload = extract(frag, tag).replace(' specific-use="uri"', "")
        if tag == "date":  # reorder children to the JATS date-model: day, month, year

            def child(tag_name, text=payload):
                return re.search(rf"<{tag_name}>(\d+)</{tag_name}>", text)

            payload = (
                '<date date-type="data-creation">'
                + "".join(
                    f"<{c}>{child(c).group(1)}</{c}>"
                    for c in ("day", "month", "year")
                    if child(c)
                )
                + "</date>"
            )
        if list(xs.iter_errors(shell.format(payload=payload))):
            failures.append(
                f"control {name}: corrected copy still fails - "
                "the registered defect is not localized to the noted attribute/order"
            )
        results[name] = "pass(ok)"
    for name, (shell, tag) in MISUSE_CASES.items():
        payload = extract(frag, tag)
        if tag == "kwd-group":
            payload = payload.replace(' specific-use="uri"', "")
        doc = shell.format(payload=payload)
        if not list(xs.iter_errors(doc)):
            failures.append(f"negative '{name}' unexpectedly validated")
        results[name] = "rejected(ok)"
    for line in failures:
        print("MISMATCH:", line)
    status = "OK" if not failures else "FAILED"
    print(
        f"{status}: JATS 1.4 Archiving offline validation "
        f"({len(CASES)} context cases, {len(MISUSE_CASES)} misuse negatives)"
    )
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
