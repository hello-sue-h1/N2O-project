"""HC/SC 검증 함수.

각 함수는 Schedule을 받아 Violation 목록을 반환.
"""

from __future__ import annotations

from .config import (
    FAIRNESS_TOLERANCE,
    MAX_CONSECUTIVE_N,
    MAX_CONSECUTIVE_WORK,
    NEW_MAX_PER_SHIFT,
    REAL_OFF_MIN,
    RECOVERY_DAYS,
    REQ_D,
    REQ_E,
    REQ_N,
    SENIOR_MIN_PER_SHIFT,
    TOP_SENIOR_MAX_SAME,
    WORK_MAX,
    WORK_MIN,
)
from .models import Nurse, Role, Schedule, ShiftCode, Violation


# ─── HC-1: 기본 ───

def check_hc1a(sched: Schedule) -> list[Violation]:
    """HC-1a: 1인 1근무 — 각 (i, t)에 정확히 1개 배정."""
    violations = []
    for nurse in sched.active_nurses():
        for d in range(1, sched.days + 1):
            if sched.is_empty(nurse.id, d):
                violations.append(Violation(
                    rule="HC-1a", nurse_id=nurse.id, day=d,
                    detail=f"{nurse.name} day {d}: 미배정",
                ))
    return violations


def check_hc1b(sched: Schedule) -> list[Violation]:
    """HC-1b: 일일 인원 D=10, E=10, N=10.

    D1을 D와 별도로 취급 (D만 카운트, D1 제외).
    """
    violations = []
    for d in range(1, sched.days + 1):
        # D는 순수 D만 (D1 제외)
        d_count = sum(1 for n in sched.active_nurses()
                      if sched.get(n.id, d) == ShiftCode.D)
        e_count = sum(1 for n in sched.active_nurses()
                      if sched.get(n.id, d) in (ShiftCode.E, ShiftCode.E1))
        n_count = sum(1 for n in sched.active_nurses()
                      if sched.get(n.id, d) in (ShiftCode.N, ShiftCode.N1))
        if d_count != REQ_D:
            violations.append(Violation(
                rule="HC-1b", nurse_id=0, day=d,
                detail=f"day {d}: D={d_count} (need {REQ_D})",
            ))
        if e_count != REQ_E:
            violations.append(Violation(
                rule="HC-1b", nurse_id=0, day=d,
                detail=f"day {d}: E={e_count} (need {REQ_E})",
            ))
        if n_count != REQ_N:
            violations.append(Violation(
                rule="HC-1b", nurse_id=0, day=d,
                detail=f"day {d}: N={n_count} (need {REQ_N})",
            ))
    return violations


# ─── HC-2: 전환 금지 ───

def check_hc2(sched: Schedule) -> list[Violation]:
    """HC-2: E→D, N→D, N→E 금지.

    이전 주기 마지막 날(prev_6_days[-1])에서 day 1로의 전환도 검사.
    """
    violations = []
    for nurse in sched.active_nurses():
        for d in range(1, sched.days + 1):
            curr = sched.get(nurse.id, d)
            if curr is None:
                continue

            # 전날 코드
            if d == 1:
                # 이전 주기 마지막 날
                prev = nurse.prev_6_days[-1] if nurse.prev_6_days else None
            else:
                prev = sched.get(nurse.id, d - 1)

            if prev is None:
                continue

            # 전환 검사
            if prev.is_evening_shift and curr.is_day_shift:
                violations.append(Violation(
                    rule="HC-2", nurse_id=nurse.id, day=d,
                    detail=f"{nurse.name} day {d}: E→D 역행",
                ))
            elif prev.is_night_shift and curr.is_day_shift:
                violations.append(Violation(
                    rule="HC-2", nurse_id=nurse.id, day=d,
                    detail=f"{nurse.name} day {d}: N→D 역행",
                ))
            elif prev.is_night_shift and curr.is_evening_shift:
                violations.append(Violation(
                    rule="HC-2", nurse_id=nurse.id, day=d,
                    detail=f"{nurse.name} day {d}: N→E 역행",
                ))
    return violations


# ─── HC-3: 나이트 ───

def check_hc3a(sched: Schedule) -> list[Violation]:
    """HC-3a: N 최대 3일 연속."""
    violations = []
    for nurse in sched.active_nurses():
        consec = 0
        # 이전 주기 포함
        for d in range(-5, sched.days + 1):
            code = sched.nurse_shift_on_day(nurse.id, d)
            if code and code.is_night_shift:
                consec += 1
                if consec > MAX_CONSECUTIVE_N and d >= 1:
                    violations.append(Violation(
                        rule="HC-3a", nurse_id=nurse.id, day=d,
                        detail=f"{nurse.name} day {d}: N 연속 {consec}일",
                    ))
            else:
                consec = 0
    return violations


def check_hc3b(sched: Schedule) -> list[Violation]:
    """HC-3b: N 블록 종료 후 2일 회복OFF (주휴 or OFF).

    047 발견: 실제 패턴은 '주+OFF'. 주휴도 회복으로 인정.
    """
    violations = []
    for nurse in sched.active_nurses():
        nights = []
        for d in range(1, sched.days + 1):
            code = sched.get(nurse.id, d)
            if code and code.is_night_shift:
                nights.append(d)

        # N 블록 찾기
        blocks: list[list[int]] = []
        if not nights:
            continue
        block = [nights[0]]
        for i in range(1, len(nights)):
            if nights[i] == nights[i - 1] + 1:
                block.append(nights[i])
            else:
                blocks.append(block)
                block = [nights[i]]
        blocks.append(block)

        for block in blocks:
            last_n = block[-1]
            for r in range(1, RECOVERY_DAYS + 1):
                rd = last_n + r
                if rd > sched.days:
                    continue  # 월말 → 다음 주기에서 검증
                code = sched.get(nurse.id, rd)
                if code is None:
                    violations.append(Violation(
                        rule="HC-3b", nurse_id=nurse.id, day=rd,
                        detail=f"{nurse.name} day {rd}: N블록({block[0]}-{last_n}) 후 회복일 미배정",
                    ))
                elif not (code.is_off or code.is_juhu):
                    violations.append(Violation(
                        rule="HC-3b", nurse_id=nurse.id, day=rd,
                        detail=f"{nurse.name} day {rd}: N블록({block[0]}-{last_n}) 후 회복일에 {code.value} 배정",
                    ))
    return violations


def check_hc3c(sched: Schedule) -> list[Violation]:
    """HC-3c: 임산부 + 생신규 → N 배정 불가."""
    violations = []
    for nurse in sched.active_nurses():
        if not nurse.role.no_night:
            continue
        for d in range(1, sched.days + 1):
            code = sched.get(nurse.id, d)
            if code and code.is_night_shift:
                violations.append(Violation(
                    rule="HC-3c", nurse_id=nurse.id, day=d,
                    detail=f"{nurse.name}({nurse.role.value}) day {d}: N 배정 금지 위반",
                ))
    return violations


# ─── HC-4: 근무량 ───

def check_hc4(sched: Schedule) -> list[Violation]:
    """HC-4: 총 근무 18~22, 실OFF>=6, 주휴<=15."""
    violations = []
    for nurse in sched.active_nurses():
        work = sched.nurse_total_work(nurse.id)
        off = sched.nurse_total_off(nurse.id)
        juhu_count = sum(1 for d in range(1, sched.days + 1)
                         if sched.get(nurse.id, d) == ShiftCode.JUHU)

        if not (WORK_MIN <= work <= WORK_MAX):
            violations.append(Violation(
                rule="HC-4a", nurse_id=nurse.id, day=0,
                detail=f"{nurse.name}: 총근무 {work}일 (범위 {WORK_MIN}~{WORK_MAX})",
            ))
        if off < REAL_OFF_MIN:
            violations.append(Violation(
                rule="HC-4b", nurse_id=nurse.id, day=0,
                detail=f"{nurse.name}: 실OFF {off}일 (최소 {REAL_OFF_MIN})",
            ))
        if juhu_count > 15:
            violations.append(Violation(
                rule="HC-4c", nurse_id=nurse.id, day=0,
                detail=f"{nurse.name}: 주휴 {juhu_count}일 (최대 15)",
            ))
    return violations


# ─── HC-5: 연속 근무 ───

def check_hc5(sched: Schedule) -> list[Violation]:
    """HC-5: 주휴 포함 연속 근무 <= 6일.

    이전 주기 마지막 6일 포함.
    이전 주기에서 시작된 연속근무(inherited)는 severity="INFO"로 구분.
    """
    violations = []
    for nurse in sched.active_nurses():
        consec = 0
        run_start = 0  # 연속 시작 날짜
        # 이전 주기 6일 (-5 ~ 0) + 현재 주기
        for d in range(-5, sched.days + 1):
            code = sched.nurse_shift_on_day(nurse.id, d)
            if code and code.is_work:
                if consec == 0:
                    run_start = d
                consec += 1
                if consec > MAX_CONSECUTIVE_WORK and d >= 1:
                    # 연속이 이전 주기에서 시작 = inherited
                    inherited = run_start < 1
                    violations.append(Violation(
                        rule="HC-5", nurse_id=nurse.id, day=d,
                        detail=f"{nurse.name} day {d}: 연속근무 {consec}일"
                               + (" (월경계 상속)" if inherited else ""),
                        severity="INFO" if inherited else "HC",
                    ))
            else:
                consec = 0
    return violations


# ─── HC-6: 주 단위 ───

def check_hc6(sched: Schedule) -> list[Violation]:
    """HC-6: 매 7일 블록마다 주휴>=1, 실OFF>=1."""
    violations = []
    for nurse in sched.active_nurses():
        for week_start in range(1, sched.days + 1, 7):
            week_end = min(week_start + 6, sched.days)
            juhu = 0
            real_off = 0
            for d in range(week_start, week_end + 1):
                code = sched.get(nurse.id, d)
                if code and code.is_juhu:
                    juhu += 1
                elif code and code.is_off:
                    real_off += 1

            if juhu < 1:
                violations.append(Violation(
                    rule="HC-6", nurse_id=nurse.id, day=week_start,
                    detail=f"{nurse.name} week {week_start}-{week_end}: 주휴 {juhu} (최소 1)",
                ))
            if real_off < 1:
                violations.append(Violation(
                    rule="HC-6", nurse_id=nurse.id, day=week_start,
                    detail=f"{nurse.name} week {week_start}-{week_end}: 실OFF {real_off} (최소 1)",
                ))
    return violations


# ─── HC-7: 역할 배치 ───

def check_hc7(sched: Schedule) -> list[Violation]:
    """HC-7: 시니어>=1, 신규<=3, 탑시니어 분산."""
    violations = []

    for d in range(1, sched.days + 1):
        # 각 근무 유형별 검사
        for shift_name, shift_check in [
            ("D", lambda c: c and c.is_day_shift),
            ("E", lambda c: c and c.is_evening_shift),
            ("N", lambda c: c and c.is_night_shift),
        ]:
            assigned = [n for n in sched.active_nurses()
                        if shift_check(sched.get(n.id, d))]

            senior_count = sum(1 for n in assigned if n.role.is_senior_class)
            new_count = sum(1 for n in assigned if n.role.is_new_class)
            top_senior_count = sum(1 for n in assigned if n.role == Role.TOP_SENIOR)

            # HC-7a
            if senior_count < SENIOR_MIN_PER_SHIFT:
                violations.append(Violation(
                    rule="HC-7a", nurse_id=0, day=d,
                    detail=f"day {d} {shift_name}: 시니어 {senior_count} (최소 {SENIOR_MIN_PER_SHIFT})",
                ))
            # HC-7b
            if new_count > NEW_MAX_PER_SHIFT:
                violations.append(Violation(
                    rule="HC-7b", nurse_id=0, day=d,
                    detail=f"day {d} {shift_name}: 신규 {new_count} (최대 {NEW_MAX_PER_SHIFT})",
                ))
            # HC-7c
            if top_senior_count > TOP_SENIOR_MAX_SAME:
                violations.append(Violation(
                    rule="HC-7c", nurse_id=0, day=d,
                    detail=f"day {d} {shift_name}: 탑시니어 {top_senior_count}명 동시배정",
                ))
    return violations


# ─── HC-8: 고정 입력 ───

def check_hc8a(sched: Schedule) -> list[Violation]:
    """HC-8a: 고정 나이트 → N."""
    violations = []
    for nurse in sched.active_nurses():
        for d in nurse.fixed_night:
            if d > sched.days:
                continue
            code = sched.get(nurse.id, d)
            if code is None or not code.is_night_shift:
                violations.append(Violation(
                    rule="HC-8a", nurse_id=nurse.id, day=d,
                    detail=f"{nurse.name} day {d}: 고정 나이트인데 {code.value if code else 'None'} 배정",
                ))
    return violations


def check_hc8b(sched: Schedule) -> list[Violation]:
    """HC-8b: 주휴요일 → 주휴 (매주 고정 요일).

    3월 기준: start_date의 요일로 계산.
    """
    violations = []
    if sched.start_date is None:
        return violations

    for nurse in sched.active_nurses():
        for d in range(1, sched.days + 1):
            # 해당 날짜의 요일 (0=월~6=일)
            day_date = sched.start_date.replace(day=1)  # month start
            from datetime import timedelta
            actual_date = day_date + timedelta(days=d - 1)
            wd = actual_date.weekday()  # 0=Mon ... 6=Sun
            if wd == nurse.weekly_off_day:
                code = sched.get(nurse.id, d)
                if code != ShiftCode.JUHU:
                    violations.append(Violation(
                        rule="HC-8b", nurse_id=nurse.id, day=d,
                        detail=f"{nurse.name} day {d}: 주휴요일인데 {code.value if code else 'None'} 배정",
                    ))
    return violations


def check_hc8c(sched: Schedule) -> list[Violation]:
    """HC-8c: 임산부 3근무 후 1일 OFF."""
    violations = []
    for nurse in sched.active_nurses():
        if nurse.role != Role.PREGNANT:
            continue
        consec_work = 0
        for d in range(1, sched.days + 1):
            code = sched.get(nurse.id, d)
            if code and code.is_work:
                consec_work += 1
                if consec_work > 3:
                    violations.append(Violation(
                        rule="HC-8c", nurse_id=nurse.id, day=d,
                        detail=f"{nurse.name} day {d}: 임산부 연속근무 {consec_work}일 (최대 3)",
                    ))
            else:
                consec_work = 0
    return violations


# ─── SC-2: 공정성 ───

def check_sc2(sched: Schedule) -> list[Violation]:
    """SC-2: 총 근무일 편차 3일 이내."""
    violations = []
    works = [sched.nurse_total_work(n.id) for n in sched.active_nurses()]
    if not works:
        return violations
    spread = max(works) - min(works)
    if spread > FAIRNESS_TOLERANCE:
        violations.append(Violation(
            rule="SC-2", nurse_id=0, day=0,
            detail=f"총근무일 편차 {spread}일 (최대 {FAIRNESS_TOLERANCE})",
            severity="SC",
        ))
    return violations


# ─── 전수 검증 ───

def validate_all(sched: Schedule) -> list[Violation]:
    """HC+SC 전수 검증. 모든 위반 반환."""
    violations = []
    violations.extend(check_hc1a(sched))
    violations.extend(check_hc1b(sched))
    violations.extend(check_hc2(sched))
    violations.extend(check_hc3a(sched))
    violations.extend(check_hc3b(sched))
    violations.extend(check_hc3c(sched))
    violations.extend(check_hc4(sched))
    violations.extend(check_hc5(sched))
    violations.extend(check_hc6(sched))
    violations.extend(check_hc7(sched))
    violations.extend(check_hc8a(sched))
    if sched.start_date:
        violations.extend(check_hc8b(sched))
    violations.extend(check_hc8c(sched))
    violations.extend(check_sc2(sched))
    return violations


def validate_hc_only(sched: Schedule) -> list[Violation]:
    """HC만 검증 (SC 제외)."""
    return [v for v in validate_all(sched) if v.severity == "HC"]


def summarize_violations(violations: list[Violation]) -> dict[str, int]:
    """규칙별 위반 건수 요약."""
    from collections import Counter
    return dict(Counter(v.rule for v in violations).most_common())
