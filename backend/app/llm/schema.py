"""JSON Schema helpers for structured outputs in strict mode.

Strict mode requires every object to list all its properties as required and to
forbid additional ones. Optional properties are therefore made nullable, and nulls
are dropped from the answer before validation so that Pydantic defaults apply.
"""

from __future__ import annotations

import copy
from typing import Any

_DROP_KEYS = ("title", "default", "examples")


def to_strict(schema: dict[str, Any]) -> dict[str, Any]:
    schema = copy.deepcopy(schema)

    def visit(node: Any) -> Any:
        if isinstance(node, dict):
            for key in _DROP_KEYS:
                node.pop(key, None)
            if "const" in node:
                node["enum"] = [node.pop("const")]
            if node.get("type") == "object" or "properties" in node:
                props = node.setdefault("properties", {})
                required = set(node.get("required", []))
                for name, prop in props.items():
                    if name not in required and name != "type":
                        props[name] = _nullable(prop)
                node["required"] = list(props)
                node["additionalProperties"] = False
            for value in node.values():
                visit(value)
        elif isinstance(node, list):
            for value in node:
                visit(value)
        return node

    return visit(schema)


def _nullable(prop: dict[str, Any]) -> dict[str, Any]:
    if "anyOf" in prop:
        if not any(p.get("type") == "null" for p in prop["anyOf"]):
            prop["anyOf"].append({"type": "null"})
        return prop
    description = prop.pop("description", None)
    out: dict[str, Any] = {"anyOf": [prop, {"type": "null"}]}
    if description:
        out["description"] = description
    return out


def drop_nulls(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: drop_nulls(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [drop_nulls(v) for v in value]
    return value
