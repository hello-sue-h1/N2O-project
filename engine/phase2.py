"""Phase 2: D/E 채우기 — CP-SAT Solver.

Phase 0 skeleton (N, 주, 회복OFF, 임산P_OFF)이 고정된 상태에서
미배정 셀에 D/E/OFF를 배정.

CP-SAT 모델:
  x[i,t,s] ∈ {0,1} — 간호사 i, 날짜 t, 근무유형 s 배정 여부
  s ∈ {D, E, OFF}  (N/주/회복OFF/P_OFF는 skeleton에서 고정)

Hard Constraints:
  HC-1a: 각 미배정 셀에 정확히 1개 (D, E, OFF) 배정
  HC-1b: 일일 D=10, E=10
  HC-2:  E→D, N→D, N→E 역행 금지
  HC-4:  총근무 18~22, 실OFF>=6
  HC-5:  연속근무 <=6 (sliding window)
  HC-6:  매주 실OFF>=1
  HC-7:  시니어>=1, 신규<=3, 탑시니어<=1 per shift
  HC-8c: 임산부 3근무-1OFF

Objective (minimize):
  w1 × (max_work - min_work)   # SC-2 공정성
  + w2 × Σ 원티드 미반영 페널티  # Phase 1
"""

from __future__ import annotations

import random
from typing import Optional

from ortools.sat.python import cp_model

from .config import (
    CPSAT_TIMEOUT,
    FAIRNESS_TOLERANCE,
    MAX_CONSECUTIVE_WORK,
    NEW_MAX_PER_SHIFT,
    REAL_OFF_MIN,
    REQ_D,
    REQ_E,
    SENIOR_MIN_PER_SHIFT,
    TOP_SENIOR_MAX_SAME,
    WORK_MAX,
    WORK_MIN,
    weekday_of,
)
from .models import Nurse, Role, Schedule, ShiftCode, Wanted


def fill_de(
    sched: Schedule,
    seed: int = 42,
    wanted: list[Wanted] | None = None,
    timeout: int = CPSAT_TIMEOUT,
) -> bool:
    """Phase 2: CP-SAT solver로 D/E/OFF 배정.

    Args:
        sched: Phase 0 완료 스케줄 (in-place 수정)
        seed: solver random seed
        wanted: 원티드 목록 (Phase 1)
        timeout: solver 제한 시간 (초)

    Returns:
        True if feasible solution found.
    """
    active = sched.active_nurses()
    days = sched.days
    if wanted is None:
        wanted = []

    # ── skeleton 분석: 고정 셀 vs 미배정 셀 ──
    # fixed[i][t] = ShiftCode (고정) or None (미배정)
    nurse_idx = {n.id: i for i, n in enumerate(active)}
    n_nurses = len(active)

    fixed: dict[tuple[int, int], ShiftCode] = {}  # (idx, day) → code
    free_cells: list[tuple[int, int]] = []  # (idx, day) — 배정 필요

    for i, n in enumerate(active):
        for d in range(1, days + 1):
            code = sched.get(n.id, d)
            if code is not None:
                fixed[(i, d)] = code
            else:
                free_cells.append((i, d))

    # ── 임산부 P_OFF 사전 삽입 ──
    # skeleton에 없으면 여기서 삽입 (Phase 0에서 안 했을 경우 대비)
    _insert_pregnant_off_pre(sched, active, days, fixed, free_cells)

    # ── CP-SAT 모델 생성 ──
    model = cp_model.CpModel()

    # 변수: x[i, d, s] where s in {0=D, 1=E, 2=OFF}
    S_D, S_E, S_OFF = 0, 1, 2
    SHIFT_NAMES = {S_D: "D", S_E: "E", S_OFF: "OFF"}

    x: dict[tuple[int, int, int], cp_model.IntVar] = {}
    for (i, d) in free_cells:
        for s in (S_D, S_E, S_OFF):
            x[i, d, s] = model.new_bool_var(f"x_{i}_{d}_{s}")

    # ── HC-1a: 각 미배정 셀에 정확히 1개 배정 ──
    for (i, d) in free_cells:
        model.add(x[i, d, S_D] + x[i, d, S_E] + x[i, d, S_OFF] == 1)

    # ── Helper: 특정 날짜의 전체 D/E 카운트 (고정 + 변수) ──
    def _day_shift_count(d: int, shift_type: int) -> cp_model.LinearExpr:
        """날짜 d의 특정 shift 총 인원 (고정 + 변수)."""
        terms = []
        fixed_count = 0
        for i in range(n_nurses):
            if (i, d) in fixed:
                code = fixed[(i, d)]
                if shift_type == S_D and code.is_day_shift:
                    fixed_count += 1
                elif shift_type == S_E and code.is_evening_shift:
                    fixed_count += 1
            else:
                if (i, d, shift_type) in x:
                    terms.append(x[i, d, shift_type])
        if terms:
            return sum(terms) + fixed_count
        return fixed_count

    # ── HC-1b: 일일 D=10, E=10 ──
    for d in range(1, days + 1):
        model.add(_day_shift_count(d, S_D) == REQ_D)
        model.add(_day_shift_count(d, S_E) == REQ_E)

    # ── HC-2: 전환 금지 (E→D, N→D, N→E) ──
    for i, nurse in enumerate(active):
        for d in range(1, days + 1):
            # 전날 코드
            if d == 1:
                prev_code = nurse.prev_6_days[-1] if nurse.prev_6_days else None
            else:
                if (i, d - 1) in fixed:
                    prev_code = fixed[(i, d - 1)]
                else:
                    prev_code = None  # 전날도 변수 → 아래에서 처리

            # 오늘 코드
            if (i, d) in fixed:
                today_code = fixed[(i, d)]
                today_is_d = 1 if today_code.is_day_shift else 0
                today_is_e = 1 if today_code.is_evening_shift else 0
            elif (i, d, S_D) in x:
                today_is_d = x[i, d, S_D]
                today_is_e = x[i, d, S_E]
            else:
                continue

            if prev_code is not None:
                # 전날이 고정
                if prev_code.is_evening_shift:
                    # E→D 금지: 오늘 D=0
                    if isinstance(today_is_d, int):
                        if today_is_d == 1:
                            model.add(0 == 1)  # infeasible → shouldn't happen
                    else:
                        model.add(today_is_d == 0)
                elif prev_code.is_night_shift:
                    # N→D, N→E 금지: 오늘 D=0, E=0
                    if isinstance(today_is_d, int):
                        pass  # 고정이면 skeleton이 이미 보장
                    else:
                        model.add(today_is_d == 0)
                        model.add(today_is_e == 0)
            elif d > 1 and (i, d - 1, S_E) in x:
                # 전날이 변수 — E→D 금지
                prev_is_e = x[i, d - 1, S_E]
                if not isinstance(today_is_d, int):
                    # prev_e=1 → today_d=0: prev_e + today_d <= 1
                    model.add(prev_is_e + today_is_d <= 1)
                # 전날 변수가 N일 수는 없음 (N은 고정)

    # ── HC-4: 총근무 18~22, 실OFF>=6 ──
    work_vars: dict[int, cp_model.LinearExpr] = {}
    off_vars: dict[int, cp_model.LinearExpr] = {}

    for i, nurse in enumerate(active):
        # 고정 근무/OFF 카운트
        fixed_work = sum(1 for d in range(1, days + 1)
                         if (i, d) in fixed and fixed[(i, d)].is_work)
        fixed_off = sum(1 for d in range(1, days + 1)
                        if (i, d) in fixed and fixed[(i, d)].is_off)

        # 변수 근무 (D+E)
        var_work_terms = []
        var_off_terms = []
        for d in range(1, days + 1):
            if (i, d) not in fixed and (i, d, S_D) in x:
                var_work_terms.append(x[i, d, S_D])
                var_work_terms.append(x[i, d, S_E])
                var_off_terms.append(x[i, d, S_OFF])

        total_work = sum(var_work_terms) + fixed_work if var_work_terms else fixed_work
        total_off = sum(var_off_terms) + fixed_off if var_off_terms else fixed_off

        work_vars[i] = total_work
        off_vars[i] = total_off

        model.add(total_work >= WORK_MIN)
        model.add(total_work <= WORK_MAX)
        model.add(total_off >= REAL_OFF_MIN)

    # ── HC-5: 연속근무 <= 6 (sliding window) ──
    for i, nurse in enumerate(active):
        # 7일 window: 중 최소 1일 OFF 필요
        # prev_6_days 포함하여 이전 주기와의 경계도 커버
        # window = [d-6, d-5, ..., d] 중 work <= 6
        # → 7일 window 중 최소 1일 OFF/비근무

        # 이전 주기 trailing work
        prev_work_tail = 0
        if nurse.prev_6_days:
            for code in reversed(nurse.prev_6_days):
                if code.is_work:
                    prev_work_tail += 1
                else:
                    break

        # 모든 7일 연속 window
        for start_d in range(1, days + 1):
            window_work = []

            # 이전 주기 부분 (start_d가 작을 때)
            for wd in range(start_d - 6, start_d + 1):
                if wd < 1:
                    # 이전 주기
                    prev_idx = len(nurse.prev_6_days) - 1 + wd  # wd=0→last, wd=-5→first
                    if 0 <= prev_idx < len(nurse.prev_6_days):
                        if nurse.prev_6_days[prev_idx].is_work:
                            window_work.append(1)
                        else:
                            window_work.append(0)
                    else:
                        window_work.append(0)
                elif (i, wd) in fixed:
                    window_work.append(1 if fixed[(i, wd)].is_work else 0)
                elif (i, wd, S_D) in x:
                    window_work.append(x[i, wd, S_D] + x[i, wd, S_E])
                else:
                    window_work.append(0)

            if len(window_work) == 7:
                # 고정 부분만으로 이미 초과면 inherited violation → skip
                fixed_min = sum(w for w in window_work if isinstance(w, int))
                if fixed_min > MAX_CONSECUTIVE_WORK:
                    continue  # 이전 주기 + skeleton에서 이미 위반, solver가 해결 불가
                model.add(sum(window_work) <= MAX_CONSECUTIVE_WORK)

    # ── HC-6: 매주 실OFF>=1, 주>=1 ──
    for i, nurse in enumerate(active):
        for week_start in range(1, days + 1, 7):
            week_end = min(week_start + 6, days)

            # 주 count
            juhu_count = sum(1 for d in range(week_start, week_end + 1)
                             if (i, d) in fixed and fixed[(i, d)].is_juhu)
            model.add(juhu_count >= 1)  # Phase 0에서 보장되어야 함

            # 실OFF count
            off_terms = []
            fixed_off = 0
            for d in range(week_start, week_end + 1):
                if (i, d) in fixed:
                    if fixed[(i, d)].is_off:
                        fixed_off += 1
                elif (i, d, S_OFF) in x:
                    off_terms.append(x[i, d, S_OFF])

            total_off = sum(off_terms) + fixed_off if off_terms else fixed_off
            model.add(total_off >= 1)

    # ── HC-7: 역할 배치 ──
    for d in range(1, days + 1):
        for shift_type in (S_D, S_E):
            # 시니어 (탑시니어 + 시니어) 최소 1명
            senior_terms = []
            senior_fixed = 0
            # 신규 (신규 + 생신규) 최대 3명
            new_terms = []
            new_fixed = 0
            # 탑시니어 최대 1명
            top_terms = []
            top_fixed = 0

            for i, nurse in enumerate(active):
                if (i, d) in fixed:
                    code = fixed[(i, d)]
                    is_this = (code.is_day_shift if shift_type == S_D else code.is_evening_shift)
                    if is_this:
                        if nurse.role.is_senior_class:
                            senior_fixed += 1
                        if nurse.role.is_new_class:
                            new_fixed += 1
                        if nurse.role == Role.TOP_SENIOR:
                            top_fixed += 1
                elif (i, d, shift_type) in x:
                    var = x[i, d, shift_type]
                    if nurse.role.is_senior_class:
                        senior_terms.append(var)
                    if nurse.role.is_new_class:
                        new_terms.append(var)
                    if nurse.role == Role.TOP_SENIOR:
                        top_terms.append(var)

            # HC-7a: 시니어 >= 1
            total_senior = sum(senior_terms) + senior_fixed if senior_terms else senior_fixed
            model.add(total_senior >= SENIOR_MIN_PER_SHIFT)

            # HC-7b: 신규 <= 3
            total_new = sum(new_terms) + new_fixed if new_terms else new_fixed
            model.add(total_new <= NEW_MAX_PER_SHIFT)

            # HC-7c: 탑시니어 <= 1
            total_top = sum(top_terms) + top_fixed if top_terms else top_fixed
            model.add(total_top <= TOP_SENIOR_MAX_SAME)

    # ── HC-8c: 임산부 3근무-1OFF ──
    for i, nurse in enumerate(active):
        if nurse.role != Role.PREGNANT:
            continue

        # 4일 연속 window — 근무 <= 3
        # prev_6_days 경계 포함
        for start_d in range(1, days + 1):
            window = []
            for wd in range(start_d - 3, start_d + 1):
                if wd < 1:
                    prev_idx = len(nurse.prev_6_days) + wd
                    if 0 <= prev_idx < len(nurse.prev_6_days):
                        window.append(1 if nurse.prev_6_days[prev_idx].is_work else 0)
                    else:
                        window.append(0)
                elif (i, wd) in fixed:
                    window.append(1 if fixed[(i, wd)].is_work else 0)
                elif (i, wd, S_D) in x:
                    window.append(x[i, wd, S_D] + x[i, wd, S_E])
                else:
                    window.append(0)

            if len(window) == 4:
                model.add(sum(window) <= 3)

    # ── Objective: 공정성 + 원티드 ──
    # SC-2: minimize (max_work - min_work)
    max_work = model.new_int_var(WORK_MIN, WORK_MAX, "max_work")
    min_work = model.new_int_var(WORK_MIN, WORK_MAX, "min_work")

    for i in range(n_nurses):
        model.add(max_work >= work_vars[i])
        model.add(min_work <= work_vars[i])

    fairness_penalty = max_work - min_work

    # 원티드 페널티
    wanted_penalty_terms = []
    if wanted:
        wanted_by_key = {}
        for w in wanted:
            if w.nurse_id in nurse_idx:
                idx = nurse_idx[w.nurse_id]
                wanted_by_key[(idx, w.day)] = w

        for (idx, d), w in wanted_by_key.items():
            if (idx, d) not in fixed and (idx, d, S_OFF) in x:
                # 원티드 미반영 = OFF 아닌 경우 → penalty = priority * (1 - off)
                not_off = 1 - x[idx, d, S_OFF]
                wanted_penalty_terms.append(w.priority * not_off)

    total_wanted_penalty = sum(wanted_penalty_terms) if wanted_penalty_terms else 0

    # 가중치: 공정성 10, 원티드 1
    model.minimize(10 * fairness_penalty + total_wanted_penalty)

    # ── Solve ──
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = timeout
    solver.parameters.random_seed = seed
    solver.parameters.num_workers = 4

    status = solver.solve(model)

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return False

    # ── 결과 적용 ──
    for (i, d) in free_cells:
        nurse = active[i]
        if solver.value(x[i, d, S_D]):
            sched.set(nurse.id, d, ShiftCode.D)
        elif solver.value(x[i, d, S_E]):
            sched.set(nurse.id, d, ShiftCode.E)
        else:
            sched.set(nurse.id, d, ShiftCode.OFF)

    return True


def _insert_pregnant_off_pre(
    sched: Schedule,
    active: list[Nurse],
    days: int,
    fixed: dict[tuple[int, int], ShiftCode],
    free_cells: list[tuple[int, int]],
) -> None:
    """임산부 P_OFF 사전 삽입 — skeleton에서 빠진 것 보충.

    Phase 0에서 이미 대부분 삽입하지만, 혹시 빠진 것을 보완.
    CP-SAT에 HC-8c 제약으로도 걸리지만, 명시적으로 고정하면 solver 부담 감소.
    """
    for i, nurse in enumerate(active):
        if nurse.role != Role.PREGNANT:
            continue

        consec = 0
        if nurse.prev_6_days:
            for code in reversed(nurse.prev_6_days):
                if code.is_work:
                    consec += 1
                else:
                    break

        for d in range(1, days + 1):
            if (i, d) in fixed:
                code = fixed[(i, d)]
                if code.is_work:
                    consec += 1
                else:
                    consec = 0
            else:
                if consec >= 3:
                    # 빈 셀 → P_OFF 고정
                    sched.set(nurse.id, d, ShiftCode.P_OFF)
                    fixed[(i, d)] = ShiftCode.P_OFF
                    # free_cells에서 제거
                    try:
                        free_cells.remove((i, d))
                    except ValueError:
                        pass
                    consec = 0
                else:
                    # look-ahead: 이 셀을 근무로 채우면 이후 고정 근무와 합쳐 4연속 가능?
                    future_consec = consec + 1
                    lookahead_work = 0
                    for ld in range(d + 1, days + 1):
                        if (i, ld) in fixed:
                            if fixed[(i, ld)].is_work:
                                lookahead_work += 1
                            else:
                                break
                        else:
                            break

                    if future_consec + lookahead_work > 3:
                        sched.set(nurse.id, d, ShiftCode.P_OFF)
                        fixed[(i, d)] = ShiftCode.P_OFF
                        try:
                            free_cells.remove((i, d))
                        except ValueError:
                            pass
                        consec = 0
                    else:
                        consec += 1  # 근무로 가정
