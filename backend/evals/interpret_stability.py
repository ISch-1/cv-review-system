"""How reliably are templates interpreted? Interprets each template several times.

    python -m evals.interpret_stability [runs]

Counts valid interpretations (after the automatic repair attempt) per template.
"""

from __future__ import annotations

import sys
import time

from app.ai.interpret import InterpretationFailed, interpret_template
from app.config import get_settings
from app.llm.client import ResponsesLlm
from app.llm.ratelimit import TokenBudget

from .template_factory import TEMPLATES


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    runs = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    settings = get_settings()
    llm = ResponsesLlm(settings, TokenBudget(settings.llm_tokens_per_minute))
    templates = {name: make() for name, make in TEMPLATES.items()}
    totals = {}
    for name, data in templates.items():
        ok = 0
        for i in range(runs):
            started = time.monotonic()
            try:
                result = interpret_template(
                    data, llm, max_output_tokens=settings.interpretation_max_output_tokens)
                ok += 1
                lists = ", ".join(f"{rb.field}({rb.unit})" for rb in result.spec.repeats)
                print(f"{name} run {i + 1}: OK in {time.monotonic() - started:.0f}s · {lists}",
                      flush=True)
            except InterpretationFailed as exc:
                print(f"{name} run {i + 1}: FAILED · {exc.problems[:2]}", flush=True)
        totals[name] = ok
    print("\n" + "\n".join(f"{n}: {ok}/{runs} valid" for n, ok in totals.items()))


if __name__ == "__main__":
    main()
