"""Excel → 내부 모델 변환.

2월 번표 (확정번표 시트) + 나이트 표준 → Nurse[], Schedule
"""

from __future__ import annotations

import json
import os
from datetime import date
from typing import Optional

import openpyxl

from .config import CYCLE_DAYS, WEEKDAY_NAMES
from .models import Nurse, Role, Schedule, ShiftCode

# ─── 역할 매핑 (config.json에서 로드) ───

_ROLE_VALUE_MAP: dict[str, Role] = {r.value: r for r in Role}

_CONFIG_DIR = os.path.dirname(os.path.abspath(__file__))
_CONFIG_PATH = os.path.join(_CONFIG_DIR, "config.json")


def _load_config() -> dict:
    """config.json 로드."""
    with open(_CONFIG_PATH, encoding="utf-8") as f:
        return json.load(f)


def _build_role_map(cfg: dict) -> dict[str, Role]:
    """config.json의 role_map → {이름: Role} 변환."""
    role_map: dict[str, Role] = {}
    default_role_str = cfg.get("default_role", "일반")
    for name, role_str in cfg.get("role_map", {}).items():
        role_map[name] = _ROLE_VALUE_MAP.get(role_str, Role.REGULAR)
    return role_map


def _build_gender_m(cfg: dict) -> set[str]:
    """config.json의 gender_m → set."""
    return set(cfg.get("gender_m", []))


# 모듈 로드 시 config.json 읽기
_CFG = _load_config()
ROLE_MAP: dict[str, Role] = _build_role_map(_CFG)
GENDER_M: set[str] = _build_gender_m(_CFG)


def reload_config() -> None:
    """config.json 재로드 (테스트용)."""
    global _CFG, ROLE_MAP, GENDER_M
    _CFG = _load_config()
    ROLE_MAP = _build_role_map(_CFG)
    GENDER_M = _build_gender_m(_CFG)


# ─── 코드 정규화 ───

_CODE_MAP: dict[str, ShiftCode] = {
    "D": ShiftCode.D,
    "D1": ShiftCode.D1,
    "E": ShiftCode.E,
    "E1": ShiftCode.E1,
    "N": ShiftCode.N,
    "N1": ShiftCode.N1,
    "/N": ShiftCode.N,       # 이동가능 나이트 → N으로 취급
    "OFF": ShiftCode.OFF,
    "주": ShiftCode.JUHU,
    "주휴": ShiftCode.JUHU,
    "생": ShiftCode.MENSTRUAL,
    "생리": ShiftCode.MENSTRUAL,
    "경": ShiftCode.FAMILY,
    "경가": ShiftCode.FAMILY,
    "공": ShiftCode.OFFICIAL,
    "공가": ShiftCode.OFFICIAL,
    "특1": ShiftCode.SPECIAL1,
    "특2": ShiftCode.SPECIAL2,
    "산": ShiftCode.PRENATAL,
    "산전": ShiftCode.PRENATAL,
    "산검": ShiftCode.PRENATAL,
    "수1": ShiftCode.SLEEP1,
    "수2": ShiftCode.SLEEP2,
    "수12": ShiftCode.SLEEP1,
    "수면": ShiftCode.SLEEP1,
    "법": ShiftCode.HOLIDAY,
    "법휴": ShiftCode.HOLIDAY,
    "V": ShiftCode.ANNUAL,
    "연": ShiftCode.ANNUAL,
    "연차": ShiftCode.ANNUAL,
    "안휴": ShiftCode.OFF,
    "PO": ShiftCode.P_OFF,
    "임산": ShiftCode.P_OFF,
    "난휴": ShiftCode.OFF,
}


def normalize_code(raw: object) -> ShiftCode:
    """원시 셀 값 → ShiftCode."""
    if raw is None:
        return ShiftCode.OFF
    s = str(raw).strip()
    if not s:
        return ShiftCode.OFF

    # 복합코드 분해: "D주", "E생" → 첫 근무만 취급
    # 실제 번표에서 복합코드는 드물지만 안전장치
    if len(s) >= 2 and s[0] in ("D", "E", "N") and s[1:] in _CODE_MAP:
        return _CODE_MAP[s[0]]

    if s in _CODE_MAP:
        return _CODE_MAP[s]

    # 숫자만 있으면 (가끔 잘못된 셀) → OFF
    if s.replace(".", "").isdigit():
        return ShiftCode.OFF

    # 알 수 없는 코드 → OFF (경고)
    return ShiftCode.OFF


# ─── 1월 번표에서 이름 매핑 추출 ───

def load_name_map(jan_path: str) -> dict[int, str]:
    """1월 번표에서 간호사 ID → 이름 매핑 추출."""
    wb = openpyxl.load_workbook(jan_path, data_only=True)
    ws = wb.active
    name_map: dict[int, str] = {}
    for row in range(5, 90):
        num = ws.cell(row=row, column=2).value
        name = ws.cell(row=row, column=3).value
        if not name or not isinstance(name, str) or len(name.strip()) < 2:
            continue
        if not isinstance(num, (int, float)):
            continue
        name_map[int(num)] = name.strip()
    wb.close()
    return name_map


# ─── 2월 번표 읽기 ───

def read_feb_schedule(
    feb_path: str,
    jan_path: str,
    *,
    sheet_name: str = "확정번표",
) -> tuple[list[Nurse], Schedule]:
    """2월 번표 Excel → Nurse 목록 + Schedule 객체.

    Returns:
        (nurses, schedule) where schedule contains the full 2월 grid.
    """
    name_map = load_name_map(jan_path)

    wb = openpyxl.load_workbook(feb_path, data_only=True)
    ws = wb[sheet_name] if sheet_name in wb.sheetnames else wb.active

    # 날짜 행 (row 3): columns 5~32 에 날짜 숫자
    date_cols: dict[int, int] = {}  # col_idx → day_number
    for col in range(5, 60):
        v = ws.cell(row=3, column=col).value
        if isinstance(v, (int, float)) and 1 <= int(v) <= 31:
            date_cols[col] = int(v)
    if not date_cols:
        raise ValueError("날짜 행(row 3)에서 날짜를 찾을 수 없습니다")

    day_count = max(date_cols.values())

    # 주휴요일 추출 함수
    def _detect_weekly_off(nurse_id: int, row_idx: int) -> int:
        """해당 간호사의 주휴요일 추출. 가장 빈번한 주 요일 반환."""
        from collections import Counter
        weekdays: list[int] = []
        for col, day_num in date_cols.items():
            raw = ws.cell(row=row_idx, column=col).value
            code = normalize_code(raw)
            if code == ShiftCode.JUHU:
                # day_num → 요일 계산 (2월 1일 = 일요일 = 6)
                wd = (6 + day_num - 1) % 7  # 0=월 ... 6=일
                weekdays.append(wd)
        if weekdays:
            return Counter(weekdays).most_common(1)[0][0]
        # fallback: ID 기반
        return nurse_id % 7

    # 간호사 데이터 추출
    nurses: list[Nurse] = []
    row_map: dict[int, int] = {}  # nurse_id → row_idx

    for row in range(5, 90):
        num = ws.cell(row=row, column=2).value
        if not isinstance(num, (int, float)):
            continue
        num = int(num)
        if num < 1 or num > 60:
            continue

        # 이름: column 3 또는 name_map fallback
        name_raw = ws.cell(row=row, column=3).value
        if name_raw and isinstance(name_raw, str) and len(name_raw.strip()) >= 2:
            name = name_raw.strip()
        else:
            name = name_map.get(num, f"간호사{num}")

        role = ROLE_MAP.get(name, Role.REGULAR)
        gender = "M" if name in GENDER_M else "F"

        # 주휴요일
        weekly_off = _detect_weekly_off(num, row)

        # prev_6_days: 마지막 6일 (day_count-5 ~ day_count)
        prev_6: list[ShiftCode] = []
        sorted_days = sorted(date_cols.items(), key=lambda x: x[1])
        last_6_cols = [(c, d) for c, d in sorted_days if d > day_count - 6]
        for col, day_num in last_6_cols:
            raw = ws.cell(row=row, column=col).value
            prev_6.append(normalize_code(raw))

        nurse = Nurse(
            id=num,
            name=name,
            role=role,
            weekly_off_day=weekly_off,
            prev_6_days=prev_6,
            gender=gender,
        )
        nurses.append(nurse)
        row_map[num] = row

    # Schedule 그리드 채우기
    schedule = Schedule(nurses=nurses, days=day_count)
    for nurse in nurses:
        row_idx = row_map[nurse.id]
        for col, day_num in date_cols.items():
            raw = ws.cell(row=row_idx, column=col).value
            code = normalize_code(raw)
            schedule.set(nurse.id, day_num, code)

    wb.close()
    return nurses, schedule


# ─── 나이트 표준 읽기 ───

def read_night_standard(
    night_path: str,
    *,
    sheet_name: str = "나이트표준",
) -> dict[str, list[int]]:
    """나이트 표준 Excel → {이름: [나이트 날짜]} 매핑.

    /N (이동가능 나이트)도 N으로 포함.
    """
    wb = openpyxl.load_workbook(night_path, data_only=True)
    ws = wb[sheet_name] if sheet_name in wb.sheetnames else wb.active

    # 날짜 행 (row 3)
    date_cols: dict[int, int] = {}
    for col in range(5, 60):
        v = ws.cell(row=3, column=col).value
        if isinstance(v, (int, float)) and 1 <= int(v) <= 31:
            date_cols[col] = int(v)

    patterns: dict[str, list[int]] = {}
    for row in range(5, 90):
        name = ws.cell(row=row, column=3).value
        if not name or not isinstance(name, str) or len(name.strip()) < 2:
            continue
        name = name.strip()
        nights: list[int] = []
        for col, day_num in date_cols.items():
            v = ws.cell(row=row, column=col).value
            if v is not None:
                s = str(v).strip()
                if s in ("N", "/N", "N1"):
                    nights.append(day_num)
        patterns[name] = sorted(nights)

    wb.close()
    return patterns


def read_night_standard_full(
    night_path: str,
    *,
    sheet_name: str = "나이트표준",
) -> tuple[dict[str, list[int]], dict[str, list[int]], dict[str, int]]:
    """나이트 표준 Excel → (나이트 패턴, 주휴 패턴, 주휴요일) 튜플.

    Returns:
        night_patterns: {이름: [N 날짜]}
        juhu_patterns: {이름: [주 날짜]}
        weekly_off_days: {이름: 주휴요일 int}
    """
    from collections import Counter

    wb = openpyxl.load_workbook(night_path, data_only=True)
    ws = wb[sheet_name] if sheet_name in wb.sheetnames else wb.active

    # 날짜 행 (row 3)
    date_cols: dict[int, int] = {}
    for col in range(5, 60):
        v = ws.cell(row=3, column=col).value
        if isinstance(v, (int, float)) and 1 <= int(v) <= 31:
            date_cols[col] = int(v)

    # 시작일 기준 요일 (row 1에서 추출 또는 하드코딩)
    # 나이트표준의 날짜는 1월 4일~31일 (1/4 = 토 = 5)
    first_day = min(date_cols.values())
    start_weekday = 5  # 토

    night_patterns: dict[str, list[int]] = {}
    juhu_patterns: dict[str, list[int]] = {}
    weekly_off_days: dict[str, int] = {}

    for row in range(5, 90):
        name = ws.cell(row=row, column=3).value
        if not name or not isinstance(name, str) or len(name.strip()) < 2:
            continue
        name = name.strip()

        nights: list[int] = []
        juhus: list[int] = []
        juhu_weekdays: list[int] = []

        for col, day_num in date_cols.items():
            v = ws.cell(row=row, column=col).value
            if v is None:
                continue
            s = str(v).strip()
            if s in ("N", "/N", "N1"):
                nights.append(day_num)
            elif s == "주":
                juhus.append(day_num)
                wd = (start_weekday + (day_num - first_day)) % 7
                juhu_weekdays.append(wd)

        night_patterns[name] = sorted(nights)
        juhu_patterns[name] = sorted(juhus)
        if juhu_weekdays:
            weekly_off_days[name] = Counter(juhu_weekdays).most_common(1)[0][0]

    wb.close()
    return night_patterns, juhu_patterns, weekly_off_days


# ─── 통합 로더 ───

def load_all(
    feb_path: str,
    night_path: str,
    jan_path: str,
) -> tuple[list[Nurse], Schedule, dict[str, list[int]]]:
    """전체 데이터 로드.

    Args:
        feb_path: 2월 번표 경로
        night_path: 나이트 표준 경로
        jan_path: 1월 번표 경로 (이름 매핑용)

    Returns:
        (nurses, feb_schedule, night_patterns)
    """
    nurses, feb_schedule = read_feb_schedule(feb_path, jan_path)
    night_patterns = read_night_standard(night_path)

    # 나이트 표준에서 고정나이트 매핑
    for nurse in nurses:
        nurse.fixed_night = night_patterns.get(nurse.name, [])

    return nurses, feb_schedule, night_patterns
