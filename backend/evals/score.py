"""Compares an extraction with the expected answer, field by field.

Severity:
* critical: invented data, a wrong identity/contact value, a wrong date, a list item
  missing or added. A reviewer would send a wrong report.
* minor: wording differences in free text, or text placed in a neighbouring field.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any

FREE_TEXT = {"description", "company_description", "interests", "languages", "location"}
CONTAINS = {"candidate_name", "company", "title", "current_company", "current_position_title"}
PHONE = {"phone"}


@dataclass
class Issue:
    path: str
    severity: str  # critical | minor
    kind: str  # invented | missed | wrong | count
    expected: Any
    got: Any


def _norm(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value)).casefold()
    text = re.sub(r"[‐‑‒–—―]", "-", text)
    text = re.sub(r"\s*-\s*", "-", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip(" .;,")


def _tokens(value: Any) -> set[str]:
    return set(re.findall(r"\w+", _norm(value)))


def _empty(v: Any) -> bool:
    return v is None or (isinstance(v, str) and not v.strip()) or v == []


def _same(key: str, expected: Any, got: Any) -> bool:
    if key in PHONE:
        return re.sub(r"\D", "", str(expected)) == re.sub(r"\D", "", str(got))
    e, g = _norm(expected), _norm(got)
    if e == g:
        return True
    if key in CONTAINS:
        return e in g or g in e
    if key in FREE_TEXT:
        exp = _tokens(expected)
        return bool(exp) and len(exp & _tokens(got)) / len(exp) >= 0.6
    return False


def _severity(key: str) -> str:
    return "minor" if key in FREE_TEXT else "critical"


def compare(expected: dict[str, Any], got: dict[str, Any], prefix: str = "") -> list[Issue]:
    issues: list[Issue] = []
    for key, exp in expected.items():
        path = prefix + key
        val = got.get(key)
        if isinstance(exp, list):
            pairs, missing, extra = _align(exp, val or [])
            order = [next(j for j, g in enumerate(val) if g is item) for _, item in pairs]
            if order != sorted(order):
                issues.append(Issue(path, "critical", "order", "the CV's order",
                                    "a different order"))
            for i, g_item in pairs:
                issues.extend(compare(exp[i], g_item or {}, f"{path}[{i}]."))
            for i in missing:
                issues.append(Issue(f"{path}[{i}]", "critical", "missed item",
                                    _label(exp[i]), None))
            for g_item in extra:
                issues.append(Issue(path, "critical", "extra item", None, _label(g_item)))
            continue
        if _empty(exp) and _empty(val):
            continue
        if _empty(exp):
            issues.append(Issue(path, "critical" if key not in {"description",
                                "company_description"} else "minor", "invented", exp, val))
        elif _empty(val):
            issues.append(Issue(path, _severity(key), "missed", exp, val))
        elif not _same(key, exp, val):
            issues.append(Issue(path, _severity(key), "wrong", exp, val))
    return issues


def _label(item: dict[str, Any]) -> str:
    return " / ".join(str(v) for k, v in item.items() if isinstance(v, str) and v)[:90]


def _similarity(a: dict[str, Any], b: dict[str, Any]) -> float:
    """Compare items by what identifies them (title, company, period...), not free text;
    lists whose items are only free text fall back to it."""
    keys = [k for k, v in a.items() if isinstance(v, str) and k not in FREE_TEXT] or \
        [k for k, v in a.items() if isinstance(v, str)]
    ta = set().union(*(_tokens(a.get(k) or "") for k in keys))
    tb = set().union(*(_tokens(b.get(k) or "") for k in keys))
    return len(ta & tb) / max(len(ta | tb), 1)


def _align(expected: list[dict], got: list[dict]):
    """Pair expected and extracted list items by content, so that one missing or extra
    item is reported once instead of shifting every item after it."""
    pairs, used = [], set()
    for i, e in enumerate(expected):
        best, score = None, 0.2
        for j, g in enumerate(got):
            if j not in used and isinstance(g, dict) and (s := _similarity(e, g)) > score:
                best, score = j, s
        if best is not None:
            used.add(best)
            pairs.append((i, got[best]))
    missing = [i for i in range(len(expected)) if i not in {p[0] for p in pairs}]
    extra = [g for j, g in enumerate(got) if j not in used]
    return pairs, missing, extra


def count_fields(expected: dict[str, Any]) -> int:
    n = 0
    for value in expected.values():
        if isinstance(value, list):
            n += 1 + sum(count_fields(v) for v in value)
        else:
            n += 1
    return n
