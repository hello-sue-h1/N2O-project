"""내부 모델 → Excel 출력."""

from __future__ import annotations

import json
import os
from datetime import timedelta

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .config import WEEKDAY_NAMES
from .models import Nurse, Schedule, ShiftCode, Violation

# ─── 공통 설정 로드 ───

_CONFIG_PATH = os.path.join(os.path.dirname(__file__), "schedule_config.json")

def _load_config() -> dict:
    with open(_CONFIG_PATH, encoding="utf-8") as f:
        return json.load(f)

_CFG = _load_config()

# ─── 스타일 (공통 JSON 참조) ───

def _hex_to_argb(hex_color: str) -> str:
    """'#RRGGBB' → 'RRGGBB' (openpyxl용)"""
    return hex_color.lstrip("#")

_header_hex = _CFG["colors"].get("header", "#4472C4")
_HEADER_FILL = PatternFill(start_color=_hex_to_argb(_header_hex), end_color=_hex_to_argb(_header_hex), fill_type="solid")
_HEADER_FONT = Font(color="FFFFFF", bold=True, size=10)

_FILLS: dict[str, PatternFill] = {}
for _code, _hex in _CFG["colors"].items():
    if _code == "header":
        continue
    _argb = _hex_to_argb(_hex)
    _FILLS[_code] = PatternFill(start_color=_argb, end_color=_argb, fill_type="solid")

_WHITE_FONT = Font(color="FFFFFF", bold=True)
_THIN = Border(*(Side(style="thin"),) * 4)
_CENTER = Alignment(horizontal="center")
_BOLD = Font(bold=True)
_MEDIUM_RIGHT = Border(
    left=Side(style="thin"), right=Side(style="medium"),
    top=Side(style="thin"), bottom=Side(style="thin"),
)


def _apply_style(cell, code_value: str) -> None:
    fill = _FILLS.get(code_value)
    if fill:
        cell.fill = fill
        cell.font = _WHITE_FONT


def write_schedule(
    sched: Schedule,
    output_path: str,
    violations: list[Violation] | None = None,
) -> None:
    """3월 번표를 Excel로 출력.

    Sheet 1: 번표 (간호사 x 28일 그리드 + 일별 통계)
    Sheet 2: 검증 (위반 목록)
    """
    wb = openpyxl.Workbook()
    active = sched.active_nurses()
    days = sched.days

    # ─── Sheet 1: 번표 ───
    ws = wb.active
    ws.title = "번표"

    meta_defs = _CFG.get("meta_columns", [
        {"key": "id", "label": "번호"},
        {"key": "name", "label": "이름"},
        {"key": "role", "label": "역할"},
        {"key": "weekly_off", "label": "주휴요일"},
    ])
    meta_cols = len(meta_defs)
    day_col_start = meta_cols + 1
    summary_start = day_col_start + days
    total_cols = summary_start + 3  # 총근무, 총OFF, N횟수

    # Header row 1
    for c, md in enumerate(meta_defs, 1):
        cell = ws.cell(1, c, md["label"])
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.alignment = _CENTER
        cell.border = _THIN

    for d in range(1, days + 1):
        c = day_col_start + d - 1
        cell = ws.cell(1, c, d)
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.alignment = _CENTER
        cell.border = _THIN

    for ci, h in enumerate(["총근무", "총OFF", "N횟수"], summary_start):
        cell = ws.cell(1, ci, h)
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.alignment = _CENTER
        cell.border = _THIN

    # Header row 2: 요일
    if sched.start_date:
        for d in range(1, days + 1):
            c = day_col_start + d - 1
            actual = sched.start_date + timedelta(days=d - 1)
            wd_name = WEEKDAY_NAMES[actual.weekday()]
            cell = ws.cell(2, c, wd_name)
            cell.font = Font(size=8, color="666666")
            cell.alignment = _CENTER

    # Data rows
    data_start = 3
    for i, nurse in enumerate(active):
        r = data_start + i
        for ci, md in enumerate(meta_defs, 1):
            key = md["key"]
            if key == "code":
                val = getattr(nurse, "code", "") or ""
            elif key == "id":
                val = nurse.id
            elif key == "name":
                val = nurse.name
            elif key == "role":
                val = nurse.role.value
            elif key == "weekly_off":
                val = WEEKDAY_NAMES[nurse.weekly_off_day]
            else:
                val = ""
            cell = ws.cell(r, ci, val)
            cell.border = _THIN
            cell.alignment = _CENTER

        work, off, nc = 0, 0, 0
        for d in range(1, days + 1):
            c = day_col_start + d - 1
            code = sched.get(nurse.id, d)
            display = code.value if code else ""
            cell = ws.cell(r, c, display)
            cell.border = _THIN
            cell.alignment = _CENTER
            if code:
                _apply_style(cell, code.value)
                if code.is_work:
                    work += 1
                if code.is_off:
                    off += 1
                if code.is_night_shift:
                    nc += 1

        # Summary
        ws.cell(r, summary_start, work).border = _THIN
        ws.cell(r, summary_start).alignment = _CENTER
        ws.cell(r, summary_start + 1, off).border = _THIN
        ws.cell(r, summary_start + 1).alignment = _CENTER
        ws.cell(r, summary_start + 2, nc).border = _THIN
        ws.cell(r, summary_start + 2).alignment = _CENTER

    data_end = data_start + len(active) - 1

    # Weekly borders
    for d in (7, 14, 21, 28):
        c = day_col_start + d - 1
        if c <= total_cols:
            for r in range(1, data_end + 1):
                ws.cell(r, c).border = _MEDIUM_RIGHT

    # ─── 일별 통계 ───
    sr = data_end + 2
    stat_labels = _CFG.get("stat_labels", ["D", "E", "N", "OFF", "주", "합계", "상태"])
    for li, label in enumerate(stat_labels):
        r = sr + li
        ws.cell(r, 2, label).font = _BOLD
        ws.cell(r, 2).alignment = _CENTER

        for d in range(1, days + 1):
            c = day_col_start + d - 1
            if label == "D":
                val = sum(1 for n in active if sched.get(n.id, d) in (ShiftCode.D, ShiftCode.D1))
            elif label == "E":
                val = sum(1 for n in active if sched.get(n.id, d) in (ShiftCode.E, ShiftCode.E1))
            elif label == "N":
                val = sum(1 for n in active if sched.get(n.id, d) in (ShiftCode.N, ShiftCode.N1))
            elif label == "OFF":
                val = sum(1 for n in active if sched.get(n.id, d) is not None and sched.get(n.id, d).is_off)
            elif label == "주":
                val = sum(1 for n in active if sched.get(n.id, d) == ShiftCode.JUHU)
            elif label == "합계":
                dc = sum(1 for n in active if sched.get(n.id, d) in (ShiftCode.D, ShiftCode.D1))
                ec = sum(1 for n in active if sched.get(n.id, d) in (ShiftCode.E, ShiftCode.E1))
                nc_ = sum(1 for n in active if sched.get(n.id, d) in (ShiftCode.N, ShiftCode.N1))
                val = dc + ec + nc_
            else:  # 상태
                dc = sum(1 for n in active if sched.get(n.id, d) in (ShiftCode.D, ShiftCode.D1))
                ec = sum(1 for n in active if sched.get(n.id, d) in (ShiftCode.E, ShiftCode.E1))
                nc_ = sum(1 for n in active if sched.get(n.id, d) in (ShiftCode.N, ShiftCode.N1))
                total = dc + ec + nc_
                val = "OK" if total == 30 else f"!{total}"

            cell = ws.cell(r, c, val)
            cell.border = _THIN
            cell.alignment = _CENTER
            cell.font = _BOLD

    # Auto width
    for col_cells in ws.columns:
        letter = get_column_letter(col_cells[0].column)
        widths = [len(str(c.value or "")) for c in col_cells]
        ws.column_dimensions[letter].width = max(max(widths) + 2, 4)

    # ─── Sheet 2: 검증 ───
    if violations:
        ws2 = wb.create_sheet("검증")
        v_headers = ["규칙", "구분", "간호사ID", "날짜", "상세"]
        for c, h in enumerate(v_headers, 1):
            cell = ws2.cell(1, c, h)
            cell.font = _HEADER_FONT
            cell.fill = _HEADER_FILL
            cell.alignment = _CENTER
            cell.border = _THIN

        for i, v in enumerate(violations, 2):
            ws2.cell(i, 1, v.rule).border = _THIN
            ws2.cell(i, 2, v.severity).border = _THIN
            ws2.cell(i, 3, v.nurse_id).border = _THIN
            ws2.cell(i, 4, v.day).border = _THIN
            ws2.cell(i, 5, v.detail).border = _THIN

        # Summary
        sr2 = len(violations) + 3
        ws2.cell(sr2, 1, "요약").font = _BOLD
        hc_count = sum(1 for v in violations if v.severity == "HC")
        sc_count = sum(1 for v in violations if v.severity == "SC")
        ws2.cell(sr2, 2, f"HC: {hc_count}건, SC: {sc_count}건")

        for col_cells in ws2.columns:
            letter = get_column_letter(col_cells[0].column)
            widths = [len(str(c.value or "")) for c in col_cells]
            ws2.column_dimensions[letter].width = max(max(widths) + 2, 4)

    wb.save(output_path)
