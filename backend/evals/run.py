"""Extraction evaluation against synthetic CVs with known answers.

    python -m evals.run                 # all cases (uses the real model; ~1 CV per 25 s)
    python -m evals.run c03 c08         # only these cases (prefix match)
    python -m evals.run --cached        # re-score the last answers without calling the model

Writes evals/out/report.md and evals/out/results.json. Generated PDFs and answers go to
evals/out/ (git-ignored); the cases themselves (evals/cases.py) are in the repository.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from collections import Counter
from pathlib import Path

from app.ai.cv_file import load_cv
from app.ai.extract import NotACv, extract_cv
from app.config import get_settings
from app.docx_engine import TemplateSpec
from app.llm.client import ResponsesLlm
from app.llm.ratelimit import TokenBudget

from .cases import CASES, Case
from .render import html_to_pdf, to_scan, two_column_pdf
from .score import compare, count_fields

ROOT = Path(__file__).parent
OUT = ROOT / "out"
SPEC = ROOT.parent / "tests" / "fixtures" / "spec_standard.json"


def build_pdf(case: Case) -> Path:
    OUT.mkdir(exist_ok=True)
    pdf = OUT / f"{case.id}.pdf"
    if case.sidebar:
        two_column_pdf(case.sidebar, case.html, pdf, css=case.css)
    elif case.scan:
        tmp = OUT / f"{case.id}.src.pdf"
        html_to_pdf(case.html, tmp, css=case.css, header=case.header)
        to_scan(tmp, pdf)
        tmp.unlink()
    else:
        html_to_pdf(case.html, pdf, css=case.css, header=case.header)
    return pdf


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("only", nargs="*")
    parser.add_argument("--cached", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)
    sys.stdout.reconfigure(encoding="utf-8")

    cases = [c for c in CASES if not args.only or any(c.id.startswith(o) for o in args.only)]
    spec = TemplateSpec.model_validate(json.loads(SPEC.read_text(encoding="utf-8")))
    settings = get_settings()
    llm = None if args.cached else ResponsesLlm(
        settings, TokenBudget(settings.llm_tokens_per_minute))

    results = []
    for case in cases:
        answer_file = OUT / f"{case.id}.answer.json"
        started = time.monotonic()
        if args.cached:
            answer = json.loads(answer_file.read_text(encoding="utf-8"))
        else:
            cv = load_cv(build_pdf(case).read_bytes(),
                         images=settings.extraction_input != "text")
            try:
                ex = extract_cv(cv, spec, llm, mode=settings.extraction_input,
                                max_output_tokens=settings.extraction_max_output_tokens)
                answer = {"rejected": None, "data": ex.data, "warnings": ex.warnings,
                          "tokens": ex.input_tokens + ex.output_tokens}
            except NotACv as exc:
                answer = {"rejected": str(exc), "data": None, "warnings": [], "tokens": 0}
            answer_file.write_text(json.dumps(answer, indent=1, ensure_ascii=False),
                                   encoding="utf-8")

        if case.expected is None:
            issues = [] if answer["rejected"] else [
                {"path": "document", "severity": "critical", "kind": "accepted",
                 "expected": "rejected as not a CV", "got": "extracted"}]
            total = 1
        elif answer["rejected"]:
            issues = [{"path": "document", "severity": "critical", "kind": "rejected",
                       "expected": "a CV", "got": answer["rejected"]}]
            total = count_fields(case.expected)
        else:
            issues = [i.__dict__ for i in compare(case.expected, answer["data"])]
            total = count_fields(case.expected)
        critical = sum(i["severity"] == "critical" for i in issues)
        minor = len(issues) - critical
        results.append({"id": case.id, "difficulty": case.difficulty, "fields": total,
                        "critical": critical, "minor": minor, "issues": issues,
                        "seconds": round(time.monotonic() - started, 1)})
        mark = "OK " if not critical else "XX "
        print(f"{mark}{case.id:32} critical {critical:2}  minor {minor:2}", flush=True)

    write_report(results)


def write_report(results: list[dict]) -> None:
    fields = sum(r["fields"] for r in results)
    critical = sum(r["critical"] for r in results)
    minor = sum(r["minor"] for r in results)
    kinds = Counter(i["kind"] for r in results for i in r["issues"] if i["severity"] == "critical")
    lines = [
        "# Extraction evaluation",
        "",
        f"{len(results)} synthetic CVs, {fields} checked values. "
        f"Critical issues: **{critical}**. Minor issues: {minor}.",
        f"Field accuracy (critical): **{100 * (1 - critical / max(fields, 1)):.1f}%**. "
        f"Clean CVs (no critical issue): "
        f"{sum(r['critical'] == 0 for r in results)}/{len(results)}.",
        "",
        "Critical issues by kind: " + (", ".join(f"{k} {v}" for k, v in kinds.items()) or "none"),
        "",
        "| Case | What it tests | Critical | Minor |",
        "|---|---|---|---|",
    ]
    for r in results:
        lines.append(f"| {r['id']} | {r['difficulty']} | {r['critical']} | {r['minor']} |")
    lines.append("")
    for r in results:
        if not r["issues"]:
            continue
        lines.append(f"## {r['id']}")
        for i in r["issues"]:
            lines.append(f"- **{i['severity']}** {i['kind']} `{i['path']}`: expected "
                         f"`{i['expected']}`, got `{i['got']}`")
        lines.append("")
    (OUT / "report.md").write_text("\n".join(lines), encoding="utf-8")
    (OUT / "results.json").write_text(json.dumps(results, indent=1, ensure_ascii=False),
                                      encoding="utf-8")
    print("\n" + "\n".join(lines[:7]))


if __name__ == "__main__":
    main()
