#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Exercise the installed NPP CLI/API outside the toolkit checkout.

    python scripts/check_npp_installed.py \
        --checkout TOOLKIT_CHECKOUT --engine-checkout ENGINE_CHECKOUT \
        --pin .github/engine-pin.json \
        --toolkit-wheel DIST/fair_bioheaders-...whl \
        --engine-wheel DIST/fair_bioheaders_tools-...whl \
        --fixtures TESTS/data/npp --output-dir OUTSIDE_CHECKOUT

The checker imports only installed ``bioheaders`` and ``fair_bioheaders_tools``
packages, refuses imports from either source checkout, verifies the installed
wheel identities, and runs the existing NPP fixtures through the installed CLI
and provisional path-based Python API. It writes a JSON receipt and generated
artifacts only beneath ``--output-dir``.
"""

import argparse
import hashlib
import importlib.metadata
import importlib.resources
import json
import os
import runpy
import shlex
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlparse


class CheckError(RuntimeError):
    """An installed-package acceptance check failed."""


def inside(path, checkout):
    """Whether PATH is CHECKOUT or lies beneath it."""
    path, checkout = Path(path).resolve(), Path(checkout).resolve()
    return path == checkout or checkout in path.parents


def sha256(path):
    """Return a file's SHA-256 without loading it all into memory."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def wheel_identity(path):
    """Return the reproducible identity fields for a local wheel."""
    path = Path(path).resolve()
    if not path.is_file():
        raise CheckError(f"wheel not found: {path}")
    return {"path": str(path), "bytes": path.stat().st_size, "sha256": sha256(path)}


def installed_identity(distribution):
    """Return installed version/import origin/direct-url evidence."""
    dist = importlib.metadata.distribution(distribution)
    direct = json.loads(dist.read_text("direct_url.json") or "{}")
    return {
        "version": dist.version,
        "direct_url": direct,
        "distribution_root": str(dist.locate_file("")),
    }


def verify_wheel_install(distribution, wheel, checkout):
    """Verify the installed distribution came from the named local wheel."""
    wheel = Path(wheel).resolve()
    record = installed_identity(distribution)
    direct = record["direct_url"]
    url = direct.get("url")
    if not url or urlparse(url).scheme != "file":
        raise CheckError(f"{distribution} has no file:// direct_url record: {direct}")
    installed_from = Path(unquote(urlparse(url).path)).resolve()
    if installed_from != wheel:
        raise CheckError(
            f"{distribution} was installed from {installed_from}, not the recorded wheel {wheel}"
        )
    expected = wheel_identity(wheel)
    archive = direct.get("archive_info", {})
    if archive.get("hashes", {}).get("sha256") != expected["sha256"]:
        raise CheckError(f"{distribution} direct_url SHA-256 does not match {wheel}")
    record["wheel"] = expected
    return record


def read_json(path):
    """Read one UTF-8 JSON file."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def run_cli(command, cwd, expected_exit):
    """Run one installed CLI command and return its parsed JSON report."""
    env = os.environ.copy()
    env.update({"BIOHEADERS_ENGINE": "rust", "FHR_REQUIRE_ENGINE": "1"})
    result = subprocess.run(
        command,
        cwd=cwd,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=300,
        check=False,
    )
    if result.returncode != expected_exit:
        raise CheckError(
            f"exit {result.returncode} != {expected_exit}: {shlex.join(command)}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    try:
        report = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise CheckError(
            f"CLI did not emit JSON: {error}\nstdout:\n{result.stdout}"
        ) from error
    return report, result


def run_text_cli(command, cwd, expected_exit):
    """Run one installed CLI command and return its text report."""
    env = os.environ.copy()
    env.update({"BIOHEADERS_ENGINE": "rust", "FHR_REQUIRE_ENGINE": "1"})
    result = subprocess.run(
        command,
        cwd=cwd,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=300,
        check=False,
    )
    if result.returncode != expected_exit:
        raise CheckError(
            f"exit {result.returncode} != {expected_exit}: {shlex.join(command)}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def require(condition, message):
    """Fail with a stable acceptance message."""
    if not condition:
        raise CheckError(message)


def check_report(report, fixture, profile):
    """Check the provenance and independent layers shared by the cases."""
    require(
        report["tool"]
        == {
            "name": "fair-bioheaders",
            "version": installed_identity("fair-bioheaders")["version"],
        },
        "tool identity",
    )
    require(report["profile"]["profile_version"] == "0.1.1", "profile version")
    require(report["profile"]["accepted_commit"] == profile["commit"], "profile commit")
    require(
        report["profile"]["adoption_decision"] is None, "adoption must remain pending"
    )
    require(report["input"]["sha256_physical"] == sha256(fixture), "input SHA-256")
    require(report["input"]["stable_during_report"] is True, "input stability")
    require(
        report["schema_provenance"]["resolved"]["release"] == "v0.8.0", "schema release"
    )
    require(
        report["schema_provenance"]["bundled_registry_sha256"]
        == hashlib.sha256(
            importlib.resources.files("bioheaders")
            .joinpath("schemas", "bundled.json")
            .read_bytes()
        ).hexdigest(),
        "bundled registry digest",
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--checkout", type=Path, required=True)
    parser.add_argument("--engine-checkout", type=Path, required=True)
    parser.add_argument("--pin", type=Path, required=True)
    parser.add_argument("--toolkit-wheel", type=Path, required=True)
    parser.add_argument("--engine-wheel", type=Path, required=True)
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)

    checkout = args.checkout.resolve()
    engine_checkout = args.engine_checkout.resolve()
    output = args.output_dir.resolve()
    if inside(output, checkout) or inside(output, engine_checkout):
        raise CheckError("--output-dir must be outside both source checkouts")
    output.mkdir(parents=True, exist_ok=True)

    os.environ["BIOHEADERS_ENGINE"] = "rust"
    os.environ["FHR_REQUIRE_ENGINE"] = "1"

    receipt = {
        "kind": "npp-installed-integration-v1",
        "python": sys.version,
        "executable": sys.executable,
        "checkout": str(checkout),
        "engine_checkout": str(engine_checkout),
        "output_dir": str(output),
        "cases": {},
    }
    try:
        import fair_bioheaders_tools as fht

        import bioheaders
        from bioheaders import _engine

        if inside(bioheaders.__file__, checkout):
            raise CheckError(
                f"bioheaders imported from checkout: {bioheaders.__file__}"
            )
        if inside(fht.__file__, checkout) or inside(fht.__file__, engine_checkout):
            raise CheckError(f"engine imported from a checkout: {fht.__file__}")
        require(_engine.active(), "BIOHEADERS_ENGINE=rust did not select the engine")

        pin = read_json(args.pin)
        pin_check = runpy.run_path(str(Path(__file__).with_name("check_engine_pin.py")))
        pin_message = pin_check["check"](pin, checkout)
        engine_head_result = subprocess.run(
            ["git", "-C", str(engine_checkout), "rev-parse", "HEAD"],
            check=False,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
        )
        if engine_head_result.returncode != 0:
            raise CheckError(
                f"git rev-parse HEAD failed for engine checkout {engine_checkout}: "
                f"{engine_head_result.stderr.strip()}"
            )
        engine_head = engine_head_result.stdout.strip()
        require(
            engine_head == pin["commit"],
            f"engine checkout HEAD {engine_head} != pin commit {pin['commit']}",
        )
        receipt["origins"] = {
            "bioheaders": bioheaders.__file__,
            "fair_bioheaders_tools": fht.__file__,
            "engine": _engine.engine(),
            "pin_check": pin_message,
            "engine_checkout_head": engine_head,
        }
        receipt["artifacts"] = {
            "toolkit": verify_wheel_install(
                "fair-bioheaders", args.toolkit_wheel, checkout
            ),
            "engine": verify_wheel_install(
                "fair-bioheaders-tools", args.engine_wheel, engine_checkout
            ),
        }

        profile_path = importlib.resources.files("bioheaders").joinpath(
            "npp_profile", "provenance.json"
        )
        profile_raw = profile_path.read_bytes()
        profile = json.loads(profile_raw)
        receipt["profile"] = {
            "path": str(profile_path),
            "sha256": hashlib.sha256(profile_raw).hexdigest(),
            "profile_version": profile["profile_version"],
            "commit": profile["commit"],
            "status": profile["status"],
            "official": profile["official"],
            "adoption_decision": profile["adoption_decision"],
        }
        require(profile["profile_version"] == "0.1.1", "vendored profile version")
        require(
            profile["commit"] == "f958516ab1d41f74f1976e6e599cccdd84707cc8",
            "profile authority",
        )
        require(profile["status"] == "adoption-pending", "profile status")
        require(profile["official"] is False, "profile official flag")
        require(profile["adoption_decision"] is None, "profile adoption decision")

        fixtures = args.fixtures.resolve()
        valid = fixtures / "spikeset.fhr.fasta"
        journal = fixtures / "context.yaml"
        preprint = fixtures / "preprint" / "context-preprint.yaml"
        omission = fixtures / "failures" / "omission-agency" / "context.yaml"
        collision = fixtures / "failures" / "identity-doi-collision" / "context.yaml"
        corrupted = fixtures / "failures" / "corrupted-bytes" / "corrupted.fhr.fasta"
        for fixture in (valid, journal, preprint, omission, collision, corrupted):
            require(fixture.is_file(), f"missing fixture: {fixture}")
            key = "tests/data/npp/" + str(fixture.relative_to(fixtures))
            require(key in profile["files"], f"fixture absent from provenance: {key}")
            require(
                sha256(fixture) == profile["files"][key]["sha256"],
                f"fixture digest: {key}",
            )
        receipt["fixtures"] = {
            str(path.relative_to(fixtures)): sha256(path)
            for path in (valid, journal, preprint, omission, collision, corrupted)
        }

        cli = Path(sys.executable).with_name("bioheaders")
        require(cli.is_file(), f"installed bioheaders entry point not found: {cli}")

        journal_xml = output / "journal.xml"
        report, result = run_cli(
            [
                str(cli),
                "npp",
                str(valid),
                "--context",
                str(journal),
                "--jats-out",
                str(journal_xml),
            ],
            output,
            0,
        )
        check_report(report, valid, profile)
        require(report["layers"]["schema"]["outcome"] == "valid", "journal schema")
        require(report["layers"]["integrity"]["outcome"] == "pass", "journal integrity")
        require(
            report["layers"]["projection"]["outcome"] == "pass", "journal projection"
        )
        require(journal_xml.is_file(), "journal artifact missing")
        require(
            sha256(journal_xml) == report["layers"]["projection"]["artifact_sha256"],
            "journal artifact digest",
        )
        receipt["cases"]["journal"] = {
            "command": shlex.join(result.args),
            "exit": result.returncode,
            "artifact_sha256": sha256(journal_xml),
            "outcome": report["outcome"],
        }

        preprint_xml = output / "preprint.xml"
        report, result = run_cli(
            [
                str(cli),
                "npp",
                str(valid),
                "--context",
                str(preprint),
                "--jats-out",
                str(preprint_xml),
            ],
            output,
            0,
        )
        check_report(report, valid, profile)
        require(
            report["layers"]["projection"]["outcome"] == "pass", "preprint projection"
        )
        require(
            preprint_xml.read_bytes() == journal_xml.read_bytes(),
            "journal/preprint parity",
        )
        receipt["cases"]["preprint"] = {
            "command": shlex.join(result.args),
            "exit": result.returncode,
            "artifact_sha256": sha256(preprint_xml),
            "byte_identical_to_journal": True,
            "outcome": report["outcome"],
        }

        preview = output / "preview.html"
        report, result = run_cli(
            [str(cli), "npp", str(valid), "--html-out", str(preview)], output, 0
        )
        check_report(report, valid, profile)
        require(report["layers"]["html_preview"]["outcome"] == "pass", "HTML preview")
        require(preview.is_file(), "HTML artifact missing")
        require(
            "jats_projection" in report["not_run"], "unrequested JATS must stay not-run"
        )
        receipt["cases"]["html"] = {
            "command": shlex.join(result.args),
            "exit": result.returncode,
            "artifact_sha256": sha256(preview),
            "outcome": report["outcome"],
        }

        for name, context, issue in (
            ("blocked_agency", omission, "AGENCY_UNPINNED"),
            ("blocked_identity", collision, "IDENTITY_MIXUP"),
        ):
            artifact = output / f"{name}.xml"
            report, result = run_cli(
                [
                    str(cli),
                    "npp",
                    str(valid),
                    "--context",
                    str(context),
                    "--jats-out",
                    str(artifact),
                ],
                output,
                1,
            )
            check_report(report, valid, profile)
            require(report["outcome"] == "fail", f"{name} overall outcome")
            require(
                report["layers"]["projection"]["outcome"] == "blocked",
                f"{name} projection",
            )
            require(not artifact.exists(), f"{name} wrote a blocked artifact")
            require(
                any(issue in row for row in report["layers"]["projection"]["issues"]),
                f"{name} missing {issue}",
            )
            receipt["cases"][name] = {
                "command": shlex.join(result.args),
                "exit": result.returncode,
                "artifact_written": False,
                "issues": report["layers"]["projection"]["issues"],
                "outcome": report["outcome"],
            }

        report, result = run_cli([str(cli), "npp", str(corrupted)], output, 1)
        check_report(report, corrupted, profile)
        require(report["layers"]["integrity"]["outcome"] == "fail", "tamper integrity")
        require(report["outcome"] == "fail", "tamper outcome")
        receipt["cases"]["tampered"] = {
            "command": shlex.join(result.args),
            "exit": result.returncode,
            "integrity": report["layers"]["integrity"]["outcome"],
            "outcome": report["outcome"],
        }

        unsupported = output / "unsupported.fhr.fasta"
        unsupported.write_bytes(
            valid.read_bytes().replace(b"/fhr/v0.8.0", b"/fhr/v99.0.0", 1)
        )
        report, result = run_cli([str(cli), "npp", str(unsupported)], output, 1)
        require(
            report["layers"]["schema"]["outcome"] == "refused-unsupported-schema",
            "unsupported schema refusal",
        )
        require(report["outcome"] == "fail", "unsupported schema outcome")
        receipt["cases"]["unsupported"] = {
            "command": shlex.join(result.args),
            "exit": result.returncode,
            "derived_from_sha256": sha256(valid),
            "derived_sha256": sha256(unsupported),
            "schema": report["layers"]["schema"]["outcome"],
            "outcome": report["outcome"],
        }

        text_result = run_text_cli([str(cli), "npp", str(valid), "--text"], output, 0)
        require(
            "outcome: pass-unchecked-parents" in text_result.stdout, "CLI text outcome"
        )
        require(
            "profile: npp-fhr-publication 0.1.1" in text_result.stdout,
            "CLI text profile",
        )
        receipt["cases"]["text"] = {
            "command": shlex.join(text_result.args),
            "exit": text_result.returncode,
            "contains_outcome": True,
            "contains_profile": True,
        }

        from bioheaders.npp_report import build_report, outcome_exit_code, render_text

        api_report = build_report(str(valid))
        check_report(api_report, valid, profile)
        require(outcome_exit_code(api_report) == 0, "API exit mapping")
        require(
            "pass-unchecked-parents" in render_text(api_report), "API text renderer"
        )
        receipt["cases"]["api"] = {
            "call": "bioheaders.npp_report.build_report(path)",
            "exit": outcome_exit_code(api_report),
            "outcome": api_report["outcome"],
            "text_contains_outcome": True,
        }
        receipt["status"] = "pass"
    except Exception as error:
        receipt["status"] = "fail"
        receipt["error"] = f"{type(error).__name__}: {error}"
        (output / "npp-installed-receipt.json").write_text(
            json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        print(f"check_npp_installed.py: {receipt['error']}", file=sys.stderr)
        return 1

    (output / "npp-installed-receipt.json").write_text(
        json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(receipt, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
