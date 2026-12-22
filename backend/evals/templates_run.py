"""Live check of unseen templates: the model interprets each invented template, then a CV is
extracted against it and the report rendered.

    python -m evals.templates_run [table|bullets] [--cv path.pdf]

Writes evals/out/template-<name>.spec.json and evals/out/report-<name>.docx.
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import date
from pathlib import Path

from app.ai.cv_file import load_cv
from app.ai.extract import extract_cv, report_data
from app.ai.interpret import InterpretationFailed, interpret_template
from app.config import get_settings
from app.docx_engine import render
from app.llm.client import ResponsesLlm
from app.llm.ratelimit import TokenBudget

from .template_factory import TEMPLATES

OUT = Path(__file__).parent / "out"
DEFAULT_CV = Path(__file__).resolve().parents[2] / "examples" / "cvs" / "01-marta-kowalczyk.pdf"


def describe(spec) -> None:
    def fields(fs, indent=""):
        for f in fs:
            extra = f" date_format={f.date_format}" if f.date_format else ""
            print(f"{indent}- {f.key} [{f.kind}, {f.source}, {f.missing}]{extra}")
            fields(f.fields, indent + "    ")

    fields(spec.fields)
    for rb in spec.repeats:
        print(f"  repeat {rb.field} ({rb.unit}) region {rb.region[0]}..{rb.region[-1]}, "
              f"{len(rb.variants)} variant(s)")
    print(f"  fills {len(spec.fills)}, removed {spec.remove}")
    for n in spec.notes:
        print(f"  note: {n}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("names", nargs="*", default=list(TEMPLATES))
    parser.add_argument("--cv", type=Path, default=DEFAULT_CV)
    args = parser.parse_args()
    settings = get_settings()
    llm = ResponsesLlm(settings, TokenBudget(settings.llm_tokens_per_minute))
    OUT.mkdir(exist_ok=True)
    cv = load_cv(args.cv.read_bytes())
    for name in args.names:
        template = TEMPLATES[name]()
        print(f"===== {name}")
        started = time.monotonic()
        try:
            result = interpret_template(template, llm,
                                        max_output_tokens=settings.interpretation_max_output_tokens)
        except InterpretationFailed as exc:
            print("INTERPRETATION FAILED:", *exc.problems, sep="\n  ")
            continue
        print(f"interpreted in {time.monotonic() - started:.0f}s; warnings: {result.warnings}")
        describe(result.spec)
        (OUT / f"template-{name}.spec.json").write_text(
            result.spec.model_dump_json(indent=1), encoding="utf-8")
        extraction = extract_cv(cv, result.spec, llm, mode=settings.extraction_input,
                                max_output_tokens=settings.extraction_max_output_tokens)
        data = report_data(result.spec, extraction.data,
                           position_title="Chief Operating Officer",
                           hiring_company="Norvane Trading",
                           prepared_by="reviewer@example.com", today=date.today())
        (OUT / f"report-{name}.docx").write_bytes(render(template, result.spec, data))
        (OUT / f"template-{name}.docx").write_bytes(template)
        print(f"report written: evals/out/report-{name}.docx")


if __name__ == "__main__":
    main()
