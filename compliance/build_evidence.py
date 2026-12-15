"""Turn one CI run's scanner outputs into an audit-ready evidence summary.

Reads whatever artifacts the CI jobs produced (JUnit, coverage, bandit, pip-audit,
trivy, checkov, gitleaks, SBOM), extracts pass/fail facts, maps each to NIST SP
800-53 Rev. 5 controls, and writes evidence/summary.json + evidence/SUMMARY.md
with SHA-256 hashes of every artifact so the bundle is tamper-evident.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import xml.etree.ElementTree as ET  # noqa: S405 - parsing our own CI output, not untrusted XML
from datetime import UTC, datetime
from pathlib import Path


def _load(p: Path):
    try:
        return json.loads(p.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def facts(d: Path) -> list[dict]:
    out = []

    if (j := d / "junit.xml").exists():
        root = ET.parse(j).getroot()  # noqa: S314
        suite = root if root.tag == "testsuite" else root.find("testsuite")
        failed = int(suite.get("failures", 0)) + int(suite.get("errors", 0))
        out.append({"check": "Unit and integration tests", "controls": ["SA-11", "SI-6"],
                    "result": f"{suite.get('tests')} tests, {failed} failed", "pass": failed == 0, "artifact": j.name})

    if (c := d / "coverage.xml").exists():
        rate = float(ET.parse(c).getroot().get("line-rate", 0)) * 100  # noqa: S314
        out.append({"check": "Line coverage", "controls": ["SA-11"], "result": f"{rate:.0f}%",
                    "pass": rate >= 80, "artifact": c.name})

    if (b := _load(d / "bandit.json")) is not None:
        n = len(b.get("results", []))
        out.append({"check": "SAST (bandit, medium+)", "controls": ["SA-11(1)", "RA-5"],
                    "result": f"{n} findings", "pass": n == 0, "artifact": "bandit.json"})

    if (a := _load(d / "pip-audit.json")) is not None:
        vulns = sum(len(dep.get("vulns", [])) for dep in a.get("dependencies", []))
        out.append({"check": "Python dependency CVEs (pip-audit)", "controls": ["RA-5", "SI-2", "SR-3"],
                    "result": f"{vulns} known vulnerabilities", "pass": vulns == 0, "artifact": "pip-audit.json"})

    if (t := _load(d / "trivy-image.json")) is not None:
        sev = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0}
        fixable = 0
        for res in t.get("Results", []):
            for v in res.get("Vulnerabilities") or []:
                sev[v.get("Severity", "LOW")] = sev.get(v.get("Severity", "LOW"), 0) + 1
                if v.get("Severity") in ("HIGH", "CRITICAL") and v.get("FixedVersion"):
                    fixable += 1
        out.append({"check": "Container image CVEs (Trivy)", "controls": ["RA-5", "SI-2", "CM-6"],
                    "result": f"{sev} ; fixable HIGH/CRITICAL: {fixable}", "pass": fixable == 0,
                    "artifact": "trivy-image.json"})

    if (s := _load(d / "sbom.spdx.json")) is not None:
        out.append({"check": "Software bill of materials (SPDX)", "controls": ["CM-8", "SR-4"],
                    "result": f"{len(s.get('packages', []))} packages inventoried", "pass": True,
                    "artifact": "sbom.spdx.json"})

    reports = []
    for f in sorted(d.glob("checkov-*.json")):
        k = _load(f)
        if k is not None:
            reports += k if isinstance(k, list) else [k]
    if reports:
        passed = sum(r.get("summary", {}).get("passed", 0) for r in reports)
        failed = sum(r.get("summary", {}).get("failed", 0) for r in reports)
        skipped = sum(r.get("summary", {}).get("skipped", 0) for r in reports)
        out.append({"check": "IaC / K8s / Dockerfile policy (Checkov)", "controls": ["CM-2", "CM-6", "CM-7", "SC-7"],
                    "result": f"{passed} passed, {failed} failed, {skipped} risk-accepted (see poam.md)",
                    "pass": failed == 0, "artifact": "checkov-*.json"})

    if (g := d / "gitleaks.json").exists():
        n = len(_load(g) or [])
        out.append({"check": "Secrets in git history (gitleaks)", "controls": ["IA-5(7)", "SC-28"],
                    "result": f"{n} leaks", "pass": n == 0, "artifact": g.name})
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("--commit", default="local")
    ap.add_argument("--run", default="local")
    a = ap.parse_args()
    d = Path(a.dir)
    d.mkdir(parents=True, exist_ok=True)
    found = facts(d)
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
              for p in sorted(d.iterdir()) if p.is_file() and p.name not in ("summary.json", "SUMMARY.md")}
    summary = {"generated_at": datetime.now(UTC).isoformat(), "commit": a.commit, "ci_run": a.run,
               "all_passed": all(f["pass"] for f in found), "checks": found, "artifact_sha256": hashes}
    (d / "summary.json").write_text(json.dumps(summary, indent=2))

    lines = ["# Compliance evidence", "", f"- Commit: `{a.commit}`", f"- CI run: {a.run}",
             f"- Generated: {summary['generated_at']}", "",
             "| Check | NIST 800-53 | Result | Status | Artifact |", "|---|---|---|---|---|"]
    for f in found:
        lines.append(f"| {f['check']} | {', '.join(f['controls'])} | {f['result']} | "
                     f"{'PASS' if f['pass'] else 'FAIL'} | `{f['artifact']}` |")
    lines += ["", "## Artifact integrity (SHA-256)", ""] + [f"- `{n}` {h}" for n, h in hashes.items()]
    (d / "SUMMARY.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0 if summary["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
