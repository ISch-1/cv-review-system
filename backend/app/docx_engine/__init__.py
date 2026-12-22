"""Reading, checking and filling Word templates."""

from .reader import InvalidDocx, LoadedDocx, ParagraphInfo, describe_for_model, read_paragraphs
from .renderer import RenderError, render
from .spec import (
    FieldSpec,
    TemplateSpec,
    unbound_placeholder_warnings,
    validate_spec,
    weak_points,
)

__all__ = [
    "FieldSpec",
    "InvalidDocx",
    "LoadedDocx",
    "ParagraphInfo",
    "RenderError",
    "TemplateSpec",
    "describe_for_model",
    "read_paragraphs",
    "render",
    "unbound_placeholder_warnings",
    "validate_spec",
    "weak_points",
]
