"""Phase 2: D/E 채우기.

미배정 셀에 D 또는 E를 배정하여 매일 D=10, E=10을 맞춤.
전환 제약, 역할 배치, 공정성, HC-5(연속), HC-6(주단위) 반영.
"""

from __future__ import annotations

import random
from typing import Optional

from .config import (
    FAIRNESS_TOLERANCE,
    MAX_CONSECUTIVE_WORK,
    NEW_MAX_PER_SHIFT,
    REQ_D,
    REQ_E,
    SENIOR_MIN_PER_SHIFT,
    TOP_SENIOR_MAX_SAME,
)
from .models import Nurse, Role, Schedule, ShiftCode


def fill_de(sched: Schedule, seed: int = 42) -> bool:
    """Phase 2: 미배정 셀에 D/E 채우기.

    순서:
    1. 임산부 OFF 삽입
    2. HC-6 보장 (주별 실OFF >= 1)
    3. 날짜별 D/E 배정 (전환제약 + 역할 + 연속근무)
    4. 공정성 후처리

    Args:
        sched: Phase 0 완료 스케줄 (in-place 수정)
        seed: 랜덤 시드

    Returns:
        True if completed.
    """
    rng = random.Random(seed)
    active = sched.active_nurses()
    days = sched.days

    # ── 0. 스켈레톤 셀 보호 마킹 ──
    # hard_skeleton: Phase 0에서 온 셀 (절대 변경 불가: N, 주, 회복OFF)
    hard_skeleton: set[tuple[int, int]] = set()
    for n in active:
        for d in range(1, days + 1):
            if not sched.is_empty(n.id, d):
                hard_skeleton.add((n.id, d))

    # skeleton_cells: hard + Phase 2 전처리 추가분 (HC-1b 보정 시 일부 취소 가능)
    skeleton_cells: set[tuple[int, int]] = set(hard_skeleton)

    # ── 1. 임산부 OFF 삽입 (hard — HC-8c 보호) ──
    _insert_pregnant_off(sched, active, days, hard_skeleton)
    # P_OFF도 skeleton_cells에 반영
    skeleton_cells.update(hard_skeleton)

    # ── 2. HC-6 보장: 주별 실OFF >= 1 ──
    _ensure_weekly_off(sched, active, days, skeleton_cells)

    # ── 3. HC-5 예방: 연속근무 6일 도달 전 OFF 삽입 ──
    _prevent_long_consecutive(sched, active, days, skeleton_cells)

    # ── 4. 날짜별 D/E 배정 ──
    for d in range(1, days + 1):
        _fill_day(sched, active, d, skeleton_cells, rng)

    # ── 5. HC-5 사후 수리: 연속근무 > 6 발견 시 D/E→OFF 전환 ──
    _repair_consecutive(sched, active, skeleton_cells, rng)

    # ── 6. 공정성 후처리 ──
    _fairness_adjust(sched, active, skeleton_cells, rng)

    # ── 7. HC-1b 사후 보정: D/E 인원 부족 수리 ──
    # hard_skeleton만 보호, Phase 2 추가분은 취소 가능
    _repair_daily_counts(sched, active, hard_skeleton, rng)

    return True


def _insert_pregnant_off(
    sched: Schedule, active: list[Nurse], days: int,
    skeleton: set[tuple[int, int]],
) -> None:
    """임산부 3근무-1OFF: 3연속 근무 후 반드시 OFF 삽입.

    주(주휴)도 근무로 카운트.
    핵심: 빈 셀을 근무로 채울 때, 그 다음 날이 고정 근무(주 등)이면
    빈 셀에서 OFF를 삽입해야 4연속을 방지.
    """
    for nurse in active:
        if nurse.role != Role.PREGNANT:
            continue

        # P_OFF 삽입 위치 계산
        poff_days: set[int] = set()

        # 이전 주기 trailing work count
        consec = 0
        if nurse.prev_6_days:
            for code in reversed(nurse.prev_6_days):
                if code.is_work:
                    consec += 1
                else:
                    break

        for d in range(1, days + 1):
            code = sched.get(nurse.id, d)
            if code is not None and code.is_work:
                # 고정 근무 (주 등)
                consec += 1
            elif code is not None and code.is_off:
                consec = 0
            else:
                # 빈 셀: 근무로 채울지 OFF로 채울지 결정
                if consec >= 3:
                    # 3연속 이상 → OFF
                    poff_days.add(d)
                    consec = 0
                else:
                    # 근무로 채울 예정. 하지만 look-ahead:
                    # 이 셀을 근무로 채우면 consec+1이 됨.
                    # 다음 날이 고정 근무(주 등)이면 consec+2가 되어 4연속 위험
                    future_consec = consec + 1  # 이 셀을 근무로 가정
                    # 이 셀 이후 연속 고정 근무 카운트
                    lookahead_work = 0
                    for ld in range(d + 1, days + 1):
                        lc = sched.get(nurse.id, ld)
                        if lc is not None and lc.is_work:
                            lookahead_work += 1
                        else:
                            break  # 빈 셀이나 OFF → 멈춤

                    if future_consec + lookahead_work > 3:
                        # 이 셀을 근무로 채우면 4연속 위험 → OFF
                        poff_days.add(d)
                        consec = 0
                    else:
                        consec += 1  # 근무로 가정

        # P_OFF 실제 배정
        for d in poff_days:
            if sched.is_empty(nurse.id, d):
                sched.set(nurse.id, d, ShiftCode.P_OFF)
                skeleton.add((nurse.id, d))


def _ensure_weekly_off(
    sched: Schedule, active: list[Nurse], days: int,
    skeleton: set[tuple[int, int]],
) -> None:
    """HC-6 보장: 매주 실OFF >= 1.

    OFF 삽입 시 일별 OFF 밀도가 너무 높아지지 않도록 분산.
    """
    # 일별 비가용 인원(N+주+OFF) 추적
    day_off_count = {}
    for d in range(1, days + 1):
        cnt = sum(1 for n in active
                  if sched.get(n.id, d) is not None
                  and (sched.get(n.id, d).is_off or sched.get(n.id, d).is_juhu))
        day_off_count[d] = cnt

    active_count = len(active)
    # 일별 비가용 상한: N(10) + 주(~7) + OFF_max = 48 - 20(D+E) = 28
    # → OFF_max = 28 - N(10) - 주(~7) = 11. 여유 1칸 보존.
    # 빈 셀(D/E 후보)이 최소 22명은 남아야 전환제약 등 여유 확보
    min_empty_needed = 22  # D10 + E10 + 여유 2

    for nurse in active:
        if nurse.role == Role.PREGNANT:
            continue  # 임산부는 별도 처리됨
        for week_idx in range(days // 7):
            ws = week_idx * 7 + 1
            we = ws + 6

            has_off = any(
                sched.get(nurse.id, d) is not None and sched.get(nurse.id, d).is_off
                for d in range(ws, we + 1)
            )
            if has_off:
                continue

            # 빈 셀 중, 삽입 후에도 빈 셀이 min_empty_needed 이상 남는 날 선호
            empty_days = [d for d in range(ws, we + 1) if sched.is_empty(nurse.id, d)]
            if empty_days:
                candidates = []
                for cd in empty_days:
                    # 이 날의 현재 빈 셀 수
                    empty_on_day = sum(1 for n in active if sched.is_empty(n.id, cd))
                    # OFF 삽입 시 빈 셀이 1줄어듦
                    if empty_on_day - 1 >= min_empty_needed:
                        candidates.append((day_off_count.get(cd, 0), cd))
                if not candidates:
                    # 여유 없으면 OFF 밀도 가장 낮은 곳
                    candidates = [(day_off_count.get(d, 0), d) for d in empty_days]
                candidates.sort()
                _, best = candidates[0]
                sched.set(nurse.id, best, ShiftCode.OFF)
                skeleton.add((nurse.id, best))
                day_off_count[best] = day_off_count.get(best, 0) + 1


def _prevent_long_consecutive(
    sched: Schedule, active: list[Nurse], days: int,
    skeleton: set[tuple[int, int]],
) -> None:
    """HC-5 예방: 스켈레톤 고정 근무가 6일 연속 도달 시 OFF 삽입.

    빈 셀은 미정이므로 카운트하지 않음.
    고정 근무(N, 주 등)만으로 연속 6일이 되는 경우를 사전 방지.
    """
    for nurse in active:
        if nurse.role == Role.PREGNANT:
            continue  # 임산부는 별도 처리

        prev_work = 0
        if nurse.prev_6_days:
            for code in reversed(nurse.prev_6_days):
                if code.is_work:
                    prev_work += 1
                else:
                    break

        consec = prev_work
        for d in range(1, days + 1):
            code = sched.get(nurse.id, d)
            if code is not None and code.is_work:
                consec += 1
                if consec >= MAX_CONSECUTIVE_WORK:
                    # 다음 빈 셀을 OFF로 강제
                    nd = d + 1
                    if nd <= days and sched.is_empty(nurse.id, nd):
                        sched.set(nurse.id, nd, ShiftCode.OFF)
                        skeleton.add((nurse.id, nd))
                        consec = 0  # reset after inserting OFF
            elif code is not None and code.is_off:
                consec = 0
            else:
                # 빈 셀: 근무가 아직 미정이므로 연속 카운트 유지만 함
                # (Phase 2에서 실제 배정 시 _would_exceed_consec가 체크)
                pass  # consec 유지 — 빈 셀 너머 고정 근무 블록 감지용


def _fill_day(
    sched: Schedule, active: list[Nurse], day: int,
    skeleton: set[tuple[int, int]], rng: random.Random,
) -> None:
    """단일 날짜의 D/E 배정."""
    # 이미 배정된 D/E 수
    existing_d = sum(1 for n in active if sched.get(n.id, day) == ShiftCode.D)
    existing_e = sum(1 for n in active
                     if sched.get(n.id, day) in (ShiftCode.E, ShiftCode.E1))
    d_need = max(0, REQ_D - existing_d)
    e_need = max(0, REQ_E - existing_e)

    # 미배정 간호사
    empty = [n for n in active if sched.is_empty(n.id, day)]

    total_need = d_need + e_need
    if total_need <= 0:
        # 남은 빈 셀 → OFF
        for n in empty:
            sched.set(n.id, day, ShiftCode.OFF)
        return

    # 인원 부족 시 OFF 되돌리기 (스켈레톤 OFF 제외)
    if len(empty) < total_need:
        revocable = [
            n for n in active
            if sched.get(n.id, day) is not None
            and sched.get(n.id, day).is_off
            and (n.id, day) not in skeleton
        ]
        revocable.sort(key=lambda n: -sched.nurse_total_off(n.id))
        for n in revocable:
            if len(empty) >= total_need:
                break
            sched.grid.pop((n.id, day), None)
            empty.append(n)

    # 전환 제약 분류
    e_only: list[Nurse] = []      # 전날 E → E만
    assignable: list[Nurse] = []  # D/E 모두 가능

    for n in empty:
        prev = _get_prev(sched, n, day)
        if prev and prev.is_evening_shift:
            e_only.append(n)
        elif prev and prev.is_night_shift:
            # N 다음날이 빈 셀 = 회복 누락 → OFF
            sched.set(n.id, day, ShiftCode.OFF)
        else:
            assignable.append(n)

    # E-only → E
    e_assigned: list[Nurse] = []
    for n in e_only:
        if e_need > 0:
            if not _would_exceed_consec(sched, n, day):
                sched.set(n.id, day, ShiftCode.E)
                e_assigned.append(n)
                e_need -= 1
            else:
                sched.set(n.id, day, ShiftCode.OFF)
        else:
            sched.set(n.id, day, ShiftCode.OFF)

    # D/E 배분 (역할 + 연속 + 공정성)
    d_assigned: list[Nurse] = []
    _assign_de(
        assignable, d_need, e_need, d_assigned, e_assigned,
        sched, day, rng,
    )

    # 남은 빈 셀 → OFF
    for n in active:
        if sched.is_empty(n.id, day):
            sched.set(n.id, day, ShiftCode.OFF)


def _assign_de(
    candidates: list[Nurse],
    d_need: int, e_need: int,
    d_assigned: list[Nurse], e_assigned: list[Nurse],
    sched: Schedule, day: int, rng: random.Random,
) -> None:
    """역할 제약 고려한 D/E 배분."""

    d_seniors = sum(1 for n in d_assigned if n.role.is_senior_class)
    d_news = sum(1 for n in d_assigned if n.role.is_new_class)
    d_tops = sum(1 for n in d_assigned if n.role == Role.TOP_SENIOR)
    e_seniors = sum(1 for n in e_assigned if n.role.is_senior_class)
    e_news = sum(1 for n in e_assigned if n.role.is_new_class)
    e_tops = sum(1 for n in e_assigned if n.role == Role.TOP_SENIOR)

    # 시니어 → 비시니어 분리
    seniors = [n for n in candidates if n.role.is_senior_class]
    others = [n for n in candidates if not n.role.is_senior_class]

    # D/E 각각 시니어 최소 1명 보장
    if d_need > 0 and d_seniors < SENIOR_MIN_PER_SHIFT:
        for n in list(seniors):
            if not _would_exceed_consec(sched, n, day):
                sched.set(n.id, day, ShiftCode.D)
                d_assigned.append(n)
                seniors.remove(n)
                d_need -= 1
                d_seniors += 1
                if n.role == Role.TOP_SENIOR:
                    d_tops += 1
                break

    if e_need > 0 and e_seniors < SENIOR_MIN_PER_SHIFT:
        for n in list(seniors):
            if not _would_exceed_consec(sched, n, day):
                sched.set(n.id, day, ShiftCode.E)
                e_assigned.append(n)
                seniors.remove(n)
                e_need -= 1
                e_seniors += 1
                if n.role == Role.TOP_SENIOR:
                    e_tops += 1
                break

    # 남은 후보 합산, 공정성 순서
    remaining = seniors + others
    rng.shuffle(remaining)
    remaining.sort(key=lambda n: sched.nurse_total_work(n.id))

    for n in remaining:
        if d_need <= 0 and e_need <= 0:
            break

        # 연속 근무 체크
        if _would_exceed_consec(sched, n, day):
            continue

        can_d = d_need > 0
        can_e = e_need > 0

        # 탑시니어 분산
        if n.role == Role.TOP_SENIOR:
            if d_tops >= TOP_SENIOR_MAX_SAME:
                can_d = False
            if e_tops >= TOP_SENIOR_MAX_SAME:
                can_e = False

        # 신규 상한
        if n.role.is_new_class:
            if d_news >= NEW_MAX_PER_SHIFT:
                can_d = False
            if e_news >= NEW_MAX_PER_SHIFT:
                can_e = False

        if can_d and can_e:
            if d_need >= e_need:
                shift = ShiftCode.D
            else:
                shift = ShiftCode.E
        elif can_d:
            shift = ShiftCode.D
        elif can_e:
            shift = ShiftCode.E
        else:
            continue

        sched.set(n.id, day, shift)
        if shift == ShiftCode.D:
            d_assigned.append(n)
            d_need -= 1
            if n.role.is_new_class:
                d_news += 1
            if n.role == Role.TOP_SENIOR:
                d_tops += 1
        else:
            e_assigned.append(n)
            e_need -= 1
            if n.role.is_new_class:
                e_news += 1
            if n.role == Role.TOP_SENIOR:
                e_tops += 1

    # 부족분 강제 (역할 무시, 연속 무시)
    unassigned = [n for n in candidates if sched.is_empty(n.id, day)]
    for n in unassigned:
        if d_need > 0:
            sched.set(n.id, day, ShiftCode.D)
            d_need -= 1
        elif e_need > 0:
            sched.set(n.id, day, ShiftCode.E)
            e_need -= 1


def _get_prev(sched: Schedule, nurse: Nurse, day: int) -> Optional[ShiftCode]:
    """전날 코드."""
    if day == 1:
        return nurse.prev_6_days[-1] if nurse.prev_6_days else None
    return sched.get(nurse.id, day - 1)


def _would_exceed_consec(sched: Schedule, nurse: Nurse, day: int) -> bool:
    """이 날에 근무하면 연속 6일 초과하는지."""
    before = 0
    for d in range(day - 1, max(0, day - MAX_CONSECUTIVE_WORK) - 1, -1):
        code = sched.nurse_shift_on_day(nurse.id, d)
        if code and code.is_work:
            before += 1
        else:
            break

    after = 0
    for d in range(day + 1, min(sched.days + 1, day + MAX_CONSECUTIVE_WORK + 1)):
        code = sched.get(nurse.id, d)
        if code and code.is_work:
            after += 1
        elif code is None:
            # 빈 셀 = 아직 미정 → 보수적으로 근무 가정하지 않음
            break
        else:
            break

    return (before + 1 + after) > MAX_CONSECUTIVE_WORK


def _repair_consecutive(
    sched: Schedule, active: list[Nurse],
    skeleton: set[tuple[int, int]], rng: random.Random,
) -> None:
    """HC-5 사후 수리: 연속 7일+ 근무 발견 시 D/E→OFF 전환 (스왑 포함)."""
    days = sched.days

    for _ in range(20):  # 최대 20회 반복
        found = False
        for nurse in active:
            # 연속 근무 블록 찾기 (prev_6_days 포함)
            consec_start = None
            consec = 0
            for d in range(-5, days + 1):
                code = sched.nurse_shift_on_day(nurse.id, d)
                if code and code.is_work:
                    if consec == 0:
                        consec_start = d
                    consec += 1
                else:
                    if consec > MAX_CONSECUTIVE_WORK:
                        # 이 블록에서 비스켈레톤 D/E를 OFF로 전환
                        _break_consecutive_run(
                            sched, nurse, consec_start, d - 1,
                            active, skeleton, rng,
                        )
                        found = True
                    consec = 0
                    consec_start = None
            # 마지막 블록 체크
            if consec > MAX_CONSECUTIVE_WORK:
                _break_consecutive_run(
                    sched, nurse, consec_start, days,
                    active, skeleton, rng,
                )
                found = True
        if not found:
            break


def _break_consecutive_run(
    sched: Schedule, nurse: Nurse,
    start: int, end: int,
    active: list[Nurse],
    skeleton: set[tuple[int, int]], rng: random.Random,
) -> None:
    """연속 근무 블록 내에서 D/E를 OFF로 전환하여 블록을 끊음.

    가능하면 스왑(다른 간호사에게 근무 이전), 불가능하면 단순 OFF 전환.
    """
    from .config import WORK_MAX
    # 블록 중간부근 (6일째)에서 OFF 삽입 위치 탐색
    target_pos = start + MAX_CONSECUTIVE_WORK - 1  # 6일째
    # 블록 내에서 비스켈레톤 D/E 찾기 (target_pos 부근 우선)
    candidates = []
    for d in range(max(1, start), end + 1):
        if (nurse.id, d) in skeleton:
            continue
        code = sched.get(nurse.id, d)
        if code and code.is_de:
            dist = abs(d - target_pos)
            candidates.append((dist, d))

    if not candidates:
        return

    candidates.sort()
    for _, d in candidates:
        code = sched.get(nurse.id, d)
        # 스왑 시도: 이 날 OFF인 다른 간호사에게 근무 이전
        replaced = _try_replace_shift(sched, active, nurse, d, code, skeleton)
        if replaced:
            return
        # 스왑 불가: 단순 OFF 전환 (인원 부족 발생 가능 → 다른 날에서 보정)
        sched.set(nurse.id, d, ShiftCode.OFF)
        return


def _fairness_adjust(
    sched: Schedule, active: list[Nurse],
    skeleton: set[tuple[int, int]], rng: random.Random,
) -> None:
    """공정성: 총 근무일 편차 3일 이내로 스왑 + 절대 상한(22일) 강제."""
    days = sched.days

    # Phase A: 절대 상한 초과자 먼저 처리 (HC-4a/4b)
    from .config import WORK_MAX, REAL_OFF_MIN
    for _ in range(50):
        changed = False
        for on in active:
            work = sched.nurse_total_work(on.id)
            if work <= WORK_MAX:
                continue
            # 초과자: D/E → OFF 스왑 (스켈레톤 아닌 것)
            for d in range(1, days + 1):
                if (on.id, d) in skeleton:
                    continue
                code_o = sched.get(on.id, d)
                if code_o is None or not code_o.is_de:
                    continue
                # 이 날 D/E가 충분한지 확인 (최소 10)
                if code_o.is_day_shift:
                    cnt = sum(1 for n in active
                              if sched.get(n.id, d) in (ShiftCode.D, ShiftCode.D1))
                    if cnt <= REQ_D:
                        # D가 10이면 빼면 안 됨 → 대체자 찾기
                        replaced = _try_replace_shift(sched, active, on, d, code_o, skeleton)
                        if replaced:
                            changed = True
                            break
                        continue
                else:
                    cnt = sum(1 for n in active
                              if sched.get(n.id, d) in (ShiftCode.E, ShiftCode.E1))
                    if cnt <= REQ_E:
                        replaced = _try_replace_shift(sched, active, on, d, code_o, skeleton)
                        if replaced:
                            changed = True
                            break
                        continue
                # 여유 있음 → OFF로 전환
                sched.set(on.id, d, ShiftCode.OFF)
                changed = True
                break
        if not changed:
            break

    # Phase B: 편차 축소 스왑
    for _ in range(100):
        works = {n.id: sched.nurse_total_work(n.id) for n in active}
        min_w = min(works.values())
        max_w = max(works.values())
        if max_w - min_w <= FAIRNESS_TOLERANCE:
            break

        over = [n for n in active if works[n.id] == max_w]
        under = [n for n in active if works[n.id] == min_w]

        swapped = False
        rng.shuffle(over)
        for on in over:
            if swapped:
                break
            for d in range(1, days + 1):
                if (on.id, d) in skeleton:
                    continue
                code_o = sched.get(on.id, d)
                if code_o is None or not code_o.is_de:
                    continue

                for un in under:
                    code_u = sched.get(un.id, d)
                    if code_u is None or not code_u.is_off:
                        continue
                    if (un.id, d) in skeleton:
                        continue

                    # 전환 제약
                    prev_u = _get_prev(sched, un, d)
                    if prev_u and prev_u.is_evening_shift and code_o.is_day_shift:
                        continue
                    if prev_u and prev_u.is_night_shift:
                        continue

                    # 연속근무
                    if _would_exceed_consec(sched, un, d):
                        continue

                    # under가 WORK_MAX를 넘지 않는지 확인
                    if works[un.id] + 1 > WORK_MAX:
                        continue

                    # 스왑
                    sched.set(on.id, d, ShiftCode.OFF)
                    sched.set(un.id, d, code_o)
                    swapped = True
                    break
                if swapped:
                    break

        if not swapped:
            break


def _try_replace_shift(
    sched: Schedule, active: list[Nurse],
    over_nurse: Nurse, day: int, shift: ShiftCode,
    skeleton: set[tuple[int, int]],
) -> bool:
    """초과 간호사의 근무를 다른 간호사(OFF)와 교환."""
    from .config import WORK_MAX
    for un in active:
        if un.id == over_nurse.id:
            continue
        code_u = sched.get(un.id, day)
        if code_u is None or not code_u.is_off:
            continue
        if (un.id, day) in skeleton:
            continue
        # 전환 제약
        prev_u = _get_prev(sched, un, day)
        if prev_u and prev_u.is_evening_shift and shift.is_day_shift:
            continue
        if prev_u and prev_u.is_night_shift:
            continue
        # 연속근무 체크
        if _would_exceed_consec(sched, un, day):
            continue
        # 근무 상한 체크
        if sched.nurse_total_work(un.id) + 1 > WORK_MAX:
            continue
        # 스왑
        sched.set(over_nurse.id, day, ShiftCode.OFF)
        sched.set(un.id, day, shift)
        return True
    return False


def _repair_daily_counts(
    sched: Schedule, active: list[Nurse],
    skeleton: set[tuple[int, int]], rng: random.Random,
) -> None:
    """HC-1b 사후 보정: D/E 인원이 10 미만인 날 수리.

    Strategy 1: OFF→D/E 전환 (간단)
    Strategy 2: 다른 날의 D/E를 OFF로 바꾸고 이 날에 D/E 배정 (cross-day swap)
    """
    from .config import WORK_MAX
    days = sched.days

    for d in range(1, days + 1):
        d_count = sum(1 for n in active
                      if sched.get(n.id, d) in (ShiftCode.D, ShiftCode.D1))
        e_count = sum(1 for n in active
                      if sched.get(n.id, d) in (ShiftCode.E, ShiftCode.E1))

        d_deficit = REQ_D - d_count
        e_deficit = REQ_E - e_count

        if d_deficit <= 0 and e_deficit <= 0:
            continue

        # Strategy 1: OFF→D/E 직접 전환
        off_nurses = [
            n for n in active
            if sched.get(n.id, d) is not None
            and sched.get(n.id, d).is_off
            and (n.id, d) not in skeleton
        ]
        off_nurses.sort(key=lambda n: sched.nurse_total_work(n.id))

        for n in off_nurses:
            if d_deficit <= 0 and e_deficit <= 0:
                break

            if sched.nurse_total_work(n.id) >= WORK_MAX:
                continue
            if _would_exceed_consec(sched, n, d):
                continue

            prev = _get_prev(sched, n, d)
            can_d = d_deficit > 0
            can_e = e_deficit > 0

            if prev and prev.is_evening_shift:
                can_d = False
            if prev and prev.is_night_shift:
                can_d = False
                can_e = False

            if can_d:
                sched.set(n.id, d, ShiftCode.D)
                d_deficit -= 1
            elif can_e:
                sched.set(n.id, d, ShiftCode.E)
                e_deficit -= 1

        if d_deficit <= 0 and e_deficit <= 0:
            continue

        # Strategy 2: Cross-day swap
        # 이 날 OFF인 간호사(work=22)가, 다른 날(D/E 여유 있는 날)에서 D/E를 반납하면
        # work가 21로 줄어 이 날에 D/E를 받을 수 있음
        needed_shift = ShiftCode.D if d_deficit > 0 else ShiftCode.E
        for n in off_nurses:
            if d_deficit <= 0 and e_deficit <= 0:
                break
            if sched.nurse_total_work(n.id) < WORK_MAX:
                continue  # Strategy 1에서 이미 처리 시도
            if _would_exceed_consec(sched, n, d):
                continue

            prev = _get_prev(sched, n, d)
            can_d = d_deficit > 0
            can_e = e_deficit > 0
            if prev and prev.is_evening_shift:
                can_d = False
            if prev and prev.is_night_shift:
                can_d = False
                can_e = False
            if not can_d and not can_e:
                continue

            target_shift = ShiftCode.D if can_d else ShiftCode.E

            # 다른 날에서 이 간호사의 D/E를 OFF로 바꿀 수 있는 날 찾기
            for other_d in range(1, days + 1):
                if other_d == d:
                    continue
                if (n.id, other_d) in skeleton:
                    continue
                other_code = sched.get(n.id, other_d)
                if other_code is None or not other_code.is_de:
                    continue

                # 그 날의 D/E가 여유 있는지 확인 (>10)
                if other_code.is_day_shift:
                    other_cnt = sum(1 for nr in active
                                   if sched.get(nr.id, other_d) in (ShiftCode.D, ShiftCode.D1))
                    if other_cnt <= REQ_D:
                        continue
                else:
                    other_cnt = sum(1 for nr in active
                                   if sched.get(nr.id, other_d) in (ShiftCode.E, ShiftCode.E1))
                    if other_cnt <= REQ_E:
                        continue

                # 그 날을 OFF로 바꿈 → work 1 감소 → 이 날에 D/E 가능
                sched.set(n.id, other_d, ShiftCode.OFF)
                sched.set(n.id, d, target_shift)
                if target_shift == ShiftCode.D:
                    d_deficit -= 1
                else:
                    e_deficit -= 1
                break

        if d_deficit <= 0 and e_deficit <= 0:
            continue

        # Strategy 3: D↔E 재균형 (같은 날, D<10 & E>10 또는 반대)
        if d_deficit > 0 and e_count > REQ_E:
            # E→D 전환 가능한 간호사 찾기
            e_nurses = [
                n for n in active
                if sched.get(n.id, d) in (ShiftCode.E, ShiftCode.E1)
                and (n.id, d) not in skeleton
            ]
            for n in e_nurses:
                if d_deficit <= 0:
                    break
                prev = _get_prev(sched, n, d)
                if prev and prev.is_evening_shift:
                    continue  # E→D 불가 (전날 E)
                if prev and prev.is_night_shift:
                    continue
                sched.set(n.id, d, ShiftCode.D)
                d_deficit -= 1
                e_count -= 1
                break

        elif e_deficit > 0 and d_count > REQ_D:
            # D→E 전환
            d_nurses = [
                n for n in active
                if sched.get(n.id, d) in (ShiftCode.D, ShiftCode.D1)
                and (n.id, d) not in skeleton
            ]
            for n in d_nurses:
                if e_deficit <= 0:
                    break
                sched.set(n.id, d, ShiftCode.E)
                e_deficit -= 1
                d_count -= 1
                break

        if d_deficit <= 0 and e_deficit <= 0:
            continue

        # Strategy 4: 연속근무 차단 해제
        # 이 날에 OFF인 간호사가 consecutive work 때문에 blocked일 때,
        # 인접일의 D/E를 OFF로 바꿔 연속을 끊고, 이 날에 D/E 배정
        consec_blocked = [
            n for n in active
            if sched.get(n.id, d) is not None
            and sched.get(n.id, d).is_off
            and (n.id, d) not in skeleton
            and _would_exceed_consec(sched, n, d)
        ]
        for n in consec_blocked:
            if d_deficit <= 0 and e_deficit <= 0:
                break

            prev = _get_prev(sched, n, d)
            can_d = d_deficit > 0
            can_e = e_deficit > 0
            if prev and prev.is_evening_shift:
                can_d = False
            if prev and prev.is_night_shift:
                can_d = False
                can_e = False
            if not can_d and not can_e:
                continue

            # 인접 근무일 중 하나를 OFF로 바꿔 연속 끊기
            # before 방향에서 가장 최근 D/E 찾기 (skeleton 아닌)
            fixed = False
            for dd in range(d - 1, max(0, d - MAX_CONSECUTIVE_WORK) - 1, -1):
                if dd < 1:
                    break
                if (n.id, dd) in skeleton:
                    continue
                code_dd = sched.get(n.id, dd)
                if code_dd is None or not code_dd.is_de:
                    continue
                # 이 날의 D/E 여유 확인
                if code_dd.is_day_shift:
                    dd_cnt = sum(1 for nr in active
                                if sched.get(nr.id, dd) in (ShiftCode.D, ShiftCode.D1))
                    if dd_cnt <= REQ_D:
                        # 대체자 찾기
                        replaced = _try_replace_shift(sched, active, n, dd, code_dd, skeleton)
                        if not replaced:
                            continue
                    else:
                        sched.set(n.id, dd, ShiftCode.OFF)
                else:
                    dd_cnt = sum(1 for nr in active
                                if sched.get(nr.id, dd) in (ShiftCode.E, ShiftCode.E1))
                    if dd_cnt <= REQ_E:
                        replaced = _try_replace_shift(sched, active, n, dd, code_dd, skeleton)
                        if not replaced:
                            continue
                    else:
                        sched.set(n.id, dd, ShiftCode.OFF)

                # 연속 끊어졌는지 재확인
                if _would_exceed_consec(sched, n, d):
                    # 원복
                    sched.set(n.id, dd, code_dd)
                    continue

                # 이 날에 D/E 배정
                target = ShiftCode.D if can_d else ShiftCode.E
                sched.set(n.id, d, target)
                if target == ShiftCode.D:
                    d_deficit -= 1
                else:
                    e_deficit -= 1
                fixed = True
                break
