"""Phase 0: 뼈대 채우기.

고정 나이트 → N
주휴요일 → 주
회복OFF → 주+OFF 패턴
임산부 → 3근무-1OFF
결과: capacity 테이블 확정
"""

from __future__ import annotations

from datetime import date, timedelta

from .config import CYCLE_DAYS, MAX_CONSECUTIVE_WORK, REQ_D, REQ_E, weekday_of as _config_weekday_of
from .models import Nurse, Role, Schedule, ShiftCode
from .phase_minus1 import compute_recovery_off


def build_skeleton(
    nurses: list[Nurse],
    days: int = CYCLE_DAYS,
    start_date: date | None = None,
) -> Schedule:
    """Phase 0: 뼈대 스케줄 생성.

    배정 순서:
    1. 고정 나이트 → N
    2. 주휴요일 → 주
    3. 회복OFF → 주+OFF 패턴 (N블록 직후 첫날=주, 둘째날=OFF)
       단, 주휴요일과 겹치면 이미 주로 채워져 있으므로 OFF만 추가
    4. 이전 주기 월경계: prev_6_days 마지막이 N이면 day1,2를 회복OFF
    5. 임산부 → 3근무-1OFF 패턴 예약

    Args:
        nurses: 간호사 목록 (fixed_night, weekly_off_day 설정 완료)
        days: 주기 일수
        start_date: 주기 시작일

    Returns:
        Schedule with skeleton filled.
    """
    sched = Schedule(nurses=nurses, days=days, start_date=start_date)

    active = sched.active_nurses()

    # ── 1. 고정 나이트 ──
    for nurse in active:
        for d in nurse.fixed_night:
            if 1 <= d <= days:
                sched.set(nurse.id, d, ShiftCode.N)

    # ── 2. 주휴요일 ──
    for nurse in active:
        for d in range(1, days + 1):
            if not sched.is_empty(nurse.id, d):
                continue
            wd = _weekday_of(d, start_date)
            if wd == nurse.weekly_off_day:
                sched.set(nurse.id, d, ShiftCode.JUHU)

    # ── 3. 회복OFF (047 발견: 실제 패턴 주+OFF, 하지만 주는 weekly off에서만) ──
    # 주휴요일이 회복일과 겹치면 자연스럽게 주+OFF가 됨.
    # 겹치지 않으면 OFF+OFF.
    for nurse in active:
        blocks = _get_night_blocks(nurse.fixed_night, days)
        for block in blocks:
            last_n = block[-1]
            r1 = last_n + 1  # 첫째 회복일
            r2 = last_n + 2  # 둘째 회복일

            # 첫째 회복일: 이미 주휴면 그대로, 아니면 OFF
            if 1 <= r1 <= days and sched.is_empty(nurse.id, r1):
                sched.set(nurse.id, r1, ShiftCode.OFF)
            # 이미 주휴인 경우 그대로 둠 (주휴도 회복으로 인정)

            # 둘째 회복일: OFF
            if 1 <= r2 <= days and sched.is_empty(nurse.id, r2):
                sched.set(nurse.id, r2, ShiftCode.OFF)

    # ── 4. 이전 주기 월경계 회복 ──
    for nurse in active:
        if not nurse.prev_6_days:
            continue
        last_code = nurse.prev_6_days[-1]
        if last_code.is_night_shift:
            # 이전 주기 마지막이 N → day 1,2 회복
            # 이전 주기 마지막 몇일이 N인지 확인
            n_tail = 0
            for code in reversed(nurse.prev_6_days):
                if code.is_night_shift:
                    n_tail += 1
                else:
                    break

            # N 블록이 이전 주기에서 끝났으면 회복 필요
            # 이전 주기 마지막 2일이 회복인지 확인
            if len(nurse.prev_6_days) >= 2:
                second_last = nurse.prev_6_days[-2]
                if second_last.is_night_shift:
                    # NN으로 끝남 → day1,2 회복 (OFF)
                    if sched.is_empty(nurse.id, 1):
                        sched.set(nurse.id, 1, ShiftCode.OFF)
                    if sched.is_empty(nurse.id, 2):
                        sched.set(nurse.id, 2, ShiftCode.OFF)
                else:
                    # xN으로 끝남 (N 1일만) → day1만 회복
                    # 이전 주기에서 이미 1일 회복했을 수 있음
                    if sched.is_empty(nurse.id, 1):
                        sched.set(nurse.id, 1, ShiftCode.OFF)

    # ── 5. 월경계 연속근무 보호 ──
    # prev_6_days 끝 근무 + skeleton 초반 근무가 >6 연속이면 OFF 삽입
    for nurse in active:
        if not nurse.prev_6_days:
            continue
        # 이전 주기 마지막 연속 근무 일수
        prev_trail = 0
        for code in reversed(nurse.prev_6_days):
            if code.is_work:
                prev_trail += 1
            else:
                break
        if prev_trail == 0:
            continue

        # skeleton 초반 연속 근무 일수
        skel_lead = 0
        for d in range(1, days + 1):
            c = sched.get(nurse.id, d)
            if c is not None and c.is_work:
                skel_lead += 1
            else:
                break

        total = prev_trail + skel_lead
        if total <= MAX_CONSECUTIVE_WORK:
            continue

        # 연속 초과 → 첫 번째 빈 셀에 OFF 삽입
        for d in range(1, min(skel_lead + 2, days + 1)):
            if sched.is_empty(nurse.id, d):
                sched.set(nurse.id, d, ShiftCode.OFF)
                break

    # ── 6. 주휴 보정: 전원 4주 보장 ──
    # 주휴요일이 N과 겹치면 해당 주의 주가 빠짐 → 인접 빈칸에 보정
    target_juhu = days // 7  # 28일 → 4회
    for nurse in active:
        juhu_count = sum(1 for d in range(1, days + 1)
                         if sched.get(nurse.id, d) == ShiftCode.JUHU)
        if juhu_count >= target_juhu:
            continue

        need = target_juhu - juhu_count
        # 주휴가 빠진 주(week) 찾기
        for week_idx in range(days // 7):
            ws = week_idx * 7 + 1
            we = ws + 6
            has_juhu = any(sched.get(nurse.id, d) == ShiftCode.JUHU
                          for d in range(ws, we + 1))
            if has_juhu:
                continue
            # 이 주에 주휴 없음 → 빈 셀에 주 삽입
            # 주휴요일에 가장 가까운 빈 셀 찾기
            target_wd = nurse.weekly_off_day
            candidates = []
            for d in range(ws, we + 1):
                if sched.is_empty(nurse.id, d):
                    wd = _weekday_of(d, start_date)
                    dist = abs(wd - target_wd)
                    dist = min(dist, 7 - dist)
                    candidates.append((dist, d))
            if candidates:
                candidates.sort()
                _, best_d = candidates[0]
                sched.set(nurse.id, best_d, ShiftCode.JUHU)
                need -= 1
                if need <= 0:
                    break

    # ── 7. 임산부 OFF 보정 ──
    # Phase 2에서 D/E 배정 시 동적으로 3근무-1OFF 삽입

    return sched


def compute_capacity(sched: Schedule) -> list[int]:
    """날짜별 여유 용량 계산.

    capacity[d] = 총 인원 - 이미 배정된 인원 - D/E 필요 인원(20)
    = "원티드로 줄 수 있는 OFF 자리 수"

    Returns:
        capacity[0..days-1] (0-indexed)
    """
    active_count = len(sched.active_nurses())
    capacity = []
    for d in range(1, sched.days + 1):
        assigned = sum(1 for n in sched.active_nurses()
                       if not sched.is_empty(n.id, d))
        free = active_count - assigned
        cap = max(0, free - (REQ_D + REQ_E))
        capacity.append(cap)
    return capacity


# ─── 유틸리티 ───

def _weekday_of(day: int, start_date: date | None) -> int:
    """날짜 → 요일 (0=월~6=일)."""
    if start_date:
        actual = start_date + timedelta(days=day - 1)
        return actual.weekday()
    # fallback: 3월 1일 = 일요일 (2026)
    return (6 + day - 1) % 7  # day 1 = 일(6)


def _get_night_blocks(fixed_night: list[int], max_day: int) -> list[list[int]]:
    """고정 나이트 → 연속 블록 분리."""
    nights = sorted(d for d in fixed_night if 1 <= d <= max_day)
    if not nights:
        return []
    blocks: list[list[int]] = [[nights[0]]]
    for i in range(1, len(nights)):
        if nights[i] == nights[i - 1] + 1:
            blocks[-1].append(nights[i])
        else:
            blocks.append([nights[i]])
    return blocks
