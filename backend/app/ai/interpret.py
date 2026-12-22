"""Template interpretation: runs once per uploaded template, before the manager's review."""

from __future__ import annotations

from dataclasses import dataclass, field

from pydantic import ValidationError

from ..docx_engine import (
    TemplateSpec,
    describe_for_model,
    read_paragraphs,
    unbound_placeholder_warnings,
    validate_spec,
    weak_points,
)
from ..docx_engine.spec import normalise_spec
from ..llm.client import StructuredLlm, text_part
from ..llm.schema import drop_nulls, to_strict
from .prompts import INTERPRET_TEMPLATE

SPEC_SCHEMA = to_strict(TemplateSpec.model_json_schema())


class InterpretationFailed(Exception):
    def __init__(self, problems: list[str]):
        super().__init__("The template could not be interpreted: " + "; ".join(problems[:5]))
        self.problems = problems


@dataclass
class Interpretation:
    spec: TemplateSpec
    warnings: list[str] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0


def interpret_template(
    docx_bytes: bytes, llm: StructuredLlm, *, max_output_tokens: int, repairs: int = 1
) -> Interpretation:
    paragraphs = read_paragraphs(docx_bytes)
    content = [text_part("Template paragraphs:\n" + describe_for_model(paragraphs))]
    used_in = used_out = 0
    problems: list[str] = []
    usable: Interpretation | None = None  # valid, but asked to be improved
    for attempt in range(repairs + 1):
        result = llm.complete_json(
            name="template_spec",
            schema=SPEC_SCHEMA,
            instructions=INTERPRET_TEMPLATE,
            content=content,
            max_output_tokens=max_output_tokens,
        )
        used_in += result.input_tokens
        used_out += result.output_tokens
        try:
            spec = normalise_spec(TemplateSpec.model_validate(drop_nulls(result.data)), paragraphs)
            problems = validate_spec(spec, paragraphs)
        except ValidationError as exc:
            problems = [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()]
        if not problems:
            usable = Interpretation(
                spec=spec,
                warnings=unbound_placeholder_warnings(spec, paragraphs),
                input_tokens=used_in,
                output_tokens=used_out,
            )
            problems = weak_points(spec, paragraphs)
            if not problems or attempt == repairs:
                return usable
        # Ask again, listing exactly what was wrong. The previous answer is not sent back:
        # with a 10,000 tokens-per-minute quota it would not leave room for a new answer.
        content = [
            content[0],
            text_part("A previous attempt was not good enough for this template because:\n- "
                      + "\n- ".join(problems[:30])
                      + "\nAvoid these mistakes and return the complete specification."),
        ]
    if usable is not None:
        return usable
    raise InterpretationFailed(problems)
