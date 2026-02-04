"""Excel ↔ Matrix 변환 모듈.

Schedule(matrix) → Excel, Excel → Schedule(matrix) 변환을 독립적으로 처리.
알고리즘은 항상 matrix space에서만 동작.
Excel은 입출력 포맷일 뿐.

아키텍처:
  [Excel/Web UI] ←→ [Encoder/Decoder] ←→ [Matrix Space Engine] ←→ [DB]
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from .config import PREV_BOUNDARY_DAYS, weekday_of
from .models import Nurse, Schedule, ShiftCode


# ─── Matrix → flat 표현 ───

def schedule_to_matrix(sched: Schedule) -> list[list[str]]:
    """Schedule → 2D matrix (nurse × day).

    Returns:
        matrix[nurse_idx][day_idx] = ShiftCode.value (0-indexed)
    """
    active = sched.active_nurses()
    matrix = []
    for n in active:
        row = []
        for d in range(1, sched.days + 1):
            code = sched.get(n.id, d)
            row.append(code.value if code else "")
        matrix.append(row)
    return matrix


def matrix_to_schedule(
    matrix: list[list[str]],
    nurses: list[Nurse],
    days: int,
    start_date: date | None = None,
) -> Schedule:
    """2D matrix → Schedule.

    Args:
        matrix: matrix[nurse_idx][day_idx] = code string
        nurses: 간호사 목록 (순서 = matrix row 순서)
        days: 주기 일수
        start_date: 주기 시작일
    """
    from .reader import normalize_code

    sched = Schedule(nurses=nurses, days=days, start_date=start_date)
    active = [n for n in nurses if not n.absent]

    for i, n in enumerate(active):
        if i >= len(matrix):
            break
        row = matrix[i]
        for d_idx, code_str in enumerate(row):
            day = d_idx + 1
            if day > days:
                break
            code = normalize_code(code_str)
            sched.set(n.id, day, code)

    return sched


# ─── prev_6_days 추출 ───

def extract_prev_boundary(
    sched: Schedule,
    nurse: Nurse,
    boundary_days: int = PREV_BOUNDARY_DAYS,
) -> list[ShiftCode]:
    """스케줄 마지막 N일을 prev_boundary로 추출.

    Args:
        sched: 이전 주기 스케줄
        nurse: 대상 간호사
        boundary_days: 추출할 일수 (기본 6)

    Returns:
        마지막 boundary_days일의 ShiftCode 리스트
    """
    days = sched.days
    result = []
    start_day = max(1, days - boundary_days + 1)
    for d in range(start_day, days + 1):
        code = sched.get(nurse.id, d)
        result.append(code if code else ShiftCode.OFF)
    return result


def extract_all_prev_boundaries(
    prev_sched: Schedule,
    nurses: list[Nurse],
    boundary_days: int = PREV_BOUNDARY_DAYS,
) -> dict[int, list[ShiftCode]]:
    """모든 간호사의 prev_boundary 추출.

    Returns:
        {nurse_id: [ShiftCode × boundary_days]}
    """
    result = {}
    for n in nurses:
        if n.absent:
            continue
        result[n.id] = extract_prev_boundary(prev_sched, n, boundary_days)
    return result


def apply_prev_boundaries(
    nurses: list[Nurse],
    boundaries: dict[int, list[ShiftCode]],
) -> None:
    """추출된 prev_boundary를 간호사에 적용 (in-place)."""
    for n in nurses:
        if n.id in boundaries:
            n.prev_6_days = boundaries[n.id]


# ─── 통계 추출 ───

def schedule_stats(sched: Schedule) -> dict:
    """스케줄 통계 요약.

    Returns:
        {
            "nurses": int,
            "days": int,
            "daily_d": [int],
            "daily_e": [int],
            "daily_n": [int],
            "nurse_work": {id: int},
            "nurse_off": {id: int},
            "fairness_spread": int,
        }
    """
    active = sched.active_nurses()
    days = sched.days

    daily_d = []
    daily_e = []
    daily_n = []
    for d in range(1, days + 1):
        daily_d.append(sched.count_d(d))
        daily_e.append(sched.count_e(d))
        daily_n.append(sched.count_n(d))

    nurse_work = {}
    nurse_off = {}
    for n in active:
        nurse_work[n.id] = sched.nurse_total_work(n.id)
        nurse_off[n.id] = sched.nurse_total_off(n.id)

    works = list(nurse_work.values())
    spread = max(works) - min(works) if works else 0

    return {
        "nurses": len(active),
        "days": days,
        "daily_d": daily_d,
        "daily_e": daily_e,
        "daily_n": daily_n,
        "nurse_work": nurse_work,
        "nurse_off": nurse_off,
        "fairness_spread": spread,
    }


def validate_prev_boundary(
    nurse: Nurse,
    prev_sched: Schedule | None = None,
) -> list[str]:
    """prev_6_days 신뢰도 검증.

    Returns:
        경고 메시지 목록 (빈 리스트 = 이상 없음)
    """
    warnings = []

    if not nurse.prev_6_days:
        warnings.append(f"{nurse.name}: prev_6_days 비어있음")
        return warnings

    if len(nurse.prev_6_days) != PREV_BOUNDARY_DAYS:
        warnings.append(
            f"{nurse.name}: prev_6_days 길이 {len(nurse.prev_6_days)} "
            f"(기대: {PREV_BOUNDARY_DAYS})"
        )

    # N 블록 끝 + 회복 패턴 검증
    tail = nurse.prev_6_days
    if len(tail) >= 2:
        last = tail[-1]
        second = tail[-2]
        # N으로 끝나면 다음 주기 day1이 회복OFF여야 함 → 경고만
        if last.is_night_shift:
            warnings.append(
                f"{nurse.name}: 이전 주기 마지막이 N — day 1~2 회복 필요"
            )
        # NN으로 끝나면 day1,2 모두 회복
        if last.is_night_shift and second.is_night_shift:
            warnings.append(
                f"{nurse.name}: 이전 주기 NN으로 끝남 — day 1,2 회복 필요"
            )

    # prev_sched가 있으면 cross-check
    if prev_sched is not None:
        extracted = extract_prev_boundary(prev_sched, nurse)
        if extracted != nurse.prev_6_days:
            warnings.append(
                f"{nurse.name}: prev_6_days와 이전 스케줄 불일치 "
                f"(stored={[c.value for c in nurse.prev_6_days]}, "
                f"extracted={[c.value for c in extracted]})"
            )

    return warnings
