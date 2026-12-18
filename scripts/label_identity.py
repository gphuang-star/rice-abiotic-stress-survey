"""Parse label identities without deriving pot identity from picture position.

``load_mapping`` reads a per-batch CSV. ``parse_labels`` accepts OCR text boxes
whose coordinates have already been converted to original-image pixels. Every
returned row is a candidate for operator review, never permission to copy files.
No OCR score is interpreted as an empirical recognition accuracy.
"""

from __future__ import annotations

import csv
import math
import re
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Dict, List


MAPPING_FIELDS = ("handwritten_code", "plot_id", "treatment_name", "is_ck")
_DASHES = str.maketrans({char: "-" for char in "‐‑‒–—―−﹘﹣－"})
_NUMERALS = "零〇一二三四五六七八九十百千万两壹贰叁肆伍陆柒捌玖拾佰仟"
_WORD = r"A-Z0-9\u3400-\u9fff"
_LEFT = r"(?<![" + _WORD + r"])"
_RIGHT = r"(?![" + _WORD + r"])"
_CODE = r"(?:[" + _NUMERALS + r"]+|[A-Z0-9]+)"
_POT = r"[LMR][1-9]?"
_SEPARATED_PAIR = re.compile(
    _LEFT + r"(?P<code>" + _CODE + r")\s*[-_:]\s*(?P<pot>" + _POT + r")" + _RIGHT
)
_CHINESE_PAIR = re.compile(
    _LEFT + r"(?P<code>[" + _NUMERALS + r"]+)\s*(?P<pot>" + _POT + r")" + _RIGHT
)
_NUMBERED_ASCII_PAIR = re.compile(
    _LEFT + r"(?P<code>[A-Z0-9]*?[0-9][A-Z0-9]*?)\s*(?P<pot>" + _POT + r")" + _RIGHT
)
_BARE_TOKEN = re.compile(_LEFT + r"[" + _WORD + r"]+" + _RIGHT)


def normalize_label(value: str) -> str:
    """Normalize character width/case and common handwritten dash variants."""
    return unicodedata.normalize("NFKC", str(value)).translate(_DASHES).upper().strip()


def load_mapping(path: Path) -> List[Dict[str, str]]:
    """Load an explicit mapping; a header-only template is intentionally invalid.

    Codes are matched as complete tokens, not substrings. Multiple codes may
    identify one treatment only when its name and CK flag agree.
    """
    mapping = []
    seen_codes = set()
    plots = {}
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = set(MAPPING_FIELDS) - set(reader.fieldnames or [])
        if missing:
            raise ValueError("Mapping CSV is missing columns: " + ", ".join(sorted(missing)))
        for line_number, raw in enumerate(reader, start=2):
            if not any(str(raw.get(key) or "").strip() for key in MAPPING_FIELDS):
                continue
            row = {key: str(raw.get(key) or "").strip() for key in MAPPING_FIELDS}
            row["handwritten_code"] = normalize_label(row["handwritten_code"])
            if not all(row.values()):
                raise ValueError("Mapping row {} has an empty required value.".format(line_number))
            code = row["handwritten_code"]
            if not re.fullmatch(r"[A-Z0-9\u3400-\u9fff]+", code):
                raise ValueError("Mapping code {!r} must be a single code without separators.".format(code))
            if code in seen_codes:
                raise ValueError("Duplicate mapping code: " + code)
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", row["plot_id"]):
                raise ValueError("Mapping plot_id must be a filename-safe ID: " + row["plot_id"])
            if row["is_ck"] not in ("0", "1"):
                raise ValueError("Mapping is_ck must be 0 or 1 at row {}.".format(line_number))
            metadata = (row["treatment_name"], row["is_ck"])
            if row["plot_id"] in plots and plots[row["plot_id"]] != metadata:
                raise ValueError("Conflicting name/CK values for plot_id: " + row["plot_id"])
            seen_codes.add(code)
            plots[row["plot_id"]] = metadata
            mapping.append(row)
    if not mapping:
        raise ValueError("Mapping is empty. Fill the per-batch handwritten mapping before recognition.")
    return mapping


def parse_labels(texts: List[Dict[str, object]], mapping: List[Dict[str, str]],
                 batch_id: str) -> List[Dict[str, object]]:
    """Return every complete label and unresolved numbered/pot token.

    The list order follows OCR input and text order, and has no spatial meaning.
    Missing pieces are not combined between boxes or inferred from their order.
    ``ambiguous_plot`` is attached to every candidate when a photograph contains
    multiple mapped treatments. Duplicate complete pot IDs remain visible.
    """
    by_code = {}
    for entry in mapping:
        code = normalize_label(entry["handwritten_code"])
        if code in by_code:
            raise ValueError("Duplicate mapping code: " + code)
        by_code[code] = entry

    # Mapped codes can include a short printed ID such as CK or D35. Longest
    # alternatives first avoid prefix preference, and word boundaries prevent
    # 一 from swallowing 十一. Unknown numbered labels are retained separately.
    known_pair = None
    if by_code:
        choices = "|".join(re.escape(code) for code in sorted(by_code, key=lambda c: (-len(c), c)))
        known_pair = re.compile(_LEFT + r"(?P<code>" + choices + r")\s*[-_:]?\s*(?P<pot>" + _POT + r")" + _RIGHT)
    candidates = []
    batch_id = str(batch_id).strip()

    def add_candidate(code, pot, item, score, reason=""):
        entry = by_code.get(code)
        reasons = [reason] if reason else []
        if not code:
            reasons.append("missing_code")
        elif not entry:
            reasons.append("unknown_code")
        if not pot:
            reasons.append("missing_pot_code")
        if not batch_id:
            reasons.append("missing_batch_id")
        if score is None:
            reasons.append("invalid_label_score")
        plot_id = str(entry.get("plot_id") or "") if entry else ""
        candidates.append({
            "handwritten_code": code,
            "plot_id": plot_id,
            "treatment_name": str(entry.get("treatment_name") or "") if entry else "",
            "is_ck": str(entry.get("is_ck") or "0") if entry else "",
            "pot_code": pot,
            "pot_id": "{}_{}_{}".format(batch_id, plot_id, pot) if batch_id and plot_id and pot else "",
            "label_score": score if score is not None else "",
            "label_text": str(item.get("text") or ""),
            "label_box": item.get("box") or [],
            "identity_status": "needs_review" if reasons else "candidate",
            "identity_reason": ";".join(reasons),
        })

    for item in texts:
        normalized = normalize_label(str(item.get("text") or ""))
        if not normalized:
            continue
        try:
            score = float(item.get("score"))
            if not math.isfinite(score) or not 0.0 <= score <= 1.0:
                score = None
        except (TypeError, ValueError):
            score = None
        matches = []
        occupied = []
        patterns = [_SEPARATED_PAIR, known_pair, _CHINESE_PAIR, _NUMBERED_ASCII_PAIR]
        for pattern in patterns:
            if pattern is None:
                continue
            for match in pattern.finditer(normalized):
                span = match.span()
                if any(span[0] < end and span[1] > start for start, end in occupied):
                    continue
                matches.append((span[0], match.group("code"), match.group("pot"), ""))
                occupied.append(span)
        for token in _BARE_TOKEN.finditer(normalized):
            start, end = token.span()
            if any(start < used_end and end > used_start for used_start, used_end in occupied):
                continue
            value = token.group()
            if value in by_code:
                matches.append((start, value, "", ""))
            elif re.fullmatch(_POT, value):
                matches.append((start, "", value, ""))
            elif re.fullmatch(r"[" + _NUMERALS + r"]+|[0-9]+", value):
                matches.append((start, value, "", ""))
        for _, code, pot, reason in sorted(matches, key=lambda value: value[0]):
            add_candidate(code, pot, item, score, reason)

    plots = {row["plot_id"] for row in candidates if row["plot_id"]}
    duplicates = Counter(row["pot_id"] for row in candidates if row["pot_id"])
    for row in candidates:
        reasons = [value for value in str(row["identity_reason"]).split(";") if value]
        if len(plots) > 1:
            row["identity_status"] = "ambiguous_plot"
            reasons.append("multiple_treatments_in_image")
        if row["pot_id"] and duplicates[row["pot_id"]] > 1:
            if row["identity_status"] != "ambiguous_plot":
                row["identity_status"] = "needs_review"
            reasons.append("duplicate_pot_id")
        row["identity_reason"] = ";".join(dict.fromkeys(reasons))
    return candidates
