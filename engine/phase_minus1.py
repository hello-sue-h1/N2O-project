"""Phase -1: N표준 회전 → 3월 고정 나이트 생성.

입력: 1월(현재) 나이트 표준 + 간호사 목록
출력: 3월 고정 나이트 {이름: [날짜]}
"""

from __future__ import annotations

from collections import Counter

from .config import (
    MAX_CONSECUTIVE_N,
    RECOVERY_DAYS,
    REQ_N,
    ROTATION_BLOCKS,
    SENIOR_MIN_PER_SHIFT,
    NEW_MAX_PER_SHIFT,
    weekday_of,
)
from .models import Nurse, Role


def rotate_night_standard(
    night_patterns: dict[str, list[int]],
    nurses: list[Nurse],
    target_days: int = 28,
) -> dict[str, list[int]]:
    """나이트 표준 회전 → 새 주기 고정 나이트.

    Steps:
    1. 블록 회전 (이름 1칸 내림)
    2. N 금지자 제거
    3. 일일 N=10 재균형
    4. → fixed_night 확정

    Args:
        night_patterns: 현재 주기 나이트 패턴 {이름: [날짜]}
        nurses: 간호사 목록 (역할 정보 포함)
        target_days: 새 주기 일수

    Returns:
        {이름: [날짜]} 새 주기 고정 나이트
    """
    # 이름 목록 (나이트 표준 순서, 실제 간호사만)
    nurse_names = {n.name for n in nurses}
    names_ordered = [name for name in night_patterns.keys() if name in nurse_names]

    # Step 1: 블록 회전
    # ROTATION_BLOCKS = [8, 7, 7, 7, 7, 7, 7] (49명 기준)
    # 실제 인원에 맞게 블록 조정: 마지막 블록 크기 축소
    actual_blocks = list(ROTATION_BLOCKS)
    total_in_blocks = sum(actual_blocks)
    actual_count = len(names_ordered)
    if actual_count < total_in_blocks:
        # 마지막 블록부터 축소
        diff = total_in_blocks - actual_count
        for i in range(len(actual_blocks) - 1, -1, -1):
            if diff <= 0:
                break
            reduce = min(diff, actual_blocks[i])
            actual_blocks[i] -= reduce
            diff -= reduce
        actual_blocks = [b for b in actual_blocks if b > 0]

    # 각 블록 내: 맨 아래 → 맨 위, 나머지 1칸 아래
    rotated_names: list[str] = []
    idx = 0
    for block_size in actual_blocks:
        block = names_ordered[idx:idx + block_size]
        if block:
            rotated_block = [block[-1]] + block[:-1]
            rotated_names.extend(rotated_block)
        idx += block_size

    # 남은 인원 (블록 밖)
    rotated_names.extend(names_ordered[idx:])

    # 이전 표준의 행(row) 패턴 추출 (순서대로)
    row_patterns: list[list[int]] = []
    for name in names_ordered:
        row_patterns.append(night_patterns[name])

    # 원본 날짜 오프셋 감지: 4~31이면 offset=3으로 1~28에 매핑
    all_source_days = set()
    for ns in night_patterns.values():
        all_source_days.update(ns)
    if all_source_days:
        source_min = min(all_source_days)
        offset = source_min - 1  # e.g. 4→3, 1→0
    else:
        offset = 0

    # 회전 후: 새 이름이 이전 위치의 패턴을 받음
    new_patterns: dict[str, list[int]] = {}
    for i, name in enumerate(rotated_names):
        if i < len(row_patterns):
            pattern = row_patterns[i]
            # 날짜 리매핑: source range → 1-based target range
            remapped = [d - offset for d in pattern]
            clamped = [d for d in remapped if 1 <= d <= target_days]
            new_patterns[name] = sorted(clamped)
        else:
            new_patterns[name] = []

    # Step 2: N 금지자 제거
    nurse_map = {n.name: n for n in nurses}

    for name in list(new_patterns.keys()):
        nurse = nurse_map.get(name)
        if nurse and nurse.role.no_night:
            new_patterns[name] = []

    # Step 2b: 주휴요일에 N이 있으면 제거 (HC-8b 보장)
    # 주휴요일은 이미 1일 전진된 값을 nurses에서 사용
    for name in list(new_patterns.keys()):
        nurse = nurse_map.get(name)
        if not nurse:
            continue
        conflicts = []
        for d in new_patterns[name]:
            wd = weekday_of(d)
            if wd == nurse.weekly_off_day:
                conflicts.append(d)
        for d in conflicts:
            new_patterns[name].remove(d)

    # Step 3: 일일 N=10 재균형
    _rebalance_daily(new_patterns, nurses, target_days, REQ_N)

    # Step 4: HC-7c 탑시니어 분산 — 같은 날 N에 탑시니어 2명 이상이면 1명 이동
    _disperse_top_seniors(new_patterns, nurses, target_days)

    return new_patterns


def _disperse_top_seniors(
    patterns: dict[str, list[int]],
    nurses: list[Nurse],
    days: int,
) -> None:
    """HC-7c: 같은 날 N에 탑시니어 2명 이상이면 1명을 다른 날로 이동."""
    nurse_map = {n.name: n for n in nurses}
    top_names = [n.name for n in nurses if n.role == Role.TOP_SENIOR and n.name in patterns]

    if len(top_names) < 2:
        return

    for d in range(1, days + 1):
        tops_on_day = [name for name in top_names if d in patterns[name]]
        while len(tops_on_day) > 1:
            # 이동할 탑시니어 선택 (N이 많은 쪽)
            tops_on_day.sort(key=lambda nm: -len(patterns[nm]))
            mover = tops_on_day[0]

            # d에서 제거
            patterns[mover].remove(d)
            tops_on_day.remove(mover)

            # 대체 날짜 찾기: 탑시니어 0명인 날 중 mover가 N 가능한 날
            placed = False
            for alt_d in range(1, days + 1):
                if alt_d == d:
                    continue
                if alt_d in patterns[mover]:
                    continue
                # 탑시니어 중복 없는 날
                alt_tops = sum(1 for tn in top_names if alt_d in patterns[tn])
                if alt_tops > 0:
                    continue
                # N 인원이 target 미만인 날 선호
                n_count = sum(1 for ns in patterns.values() if alt_d in ns)
                if n_count >= REQ_N:
                    continue
                # HC 체크
                nurse = nurse_map.get(mover)
                wd = nurse.weekly_off_day if nurse else -1
                if _can_add_night(patterns[mover], alt_d, days, weekly_off_day=wd):
                    patterns[mover].append(alt_d)
                    patterns[mover].sort()
                    placed = True
                    break

            if not placed:
                # N이 초과인 날에서도 허용 (일단 분산이 우선)
                for alt_d in range(1, days + 1):
                    if alt_d == d or alt_d in patterns[mover]:
                        continue
                    alt_tops = sum(1 for tn in top_names if alt_d in patterns[tn])
                    if alt_tops > 0:
                        continue
                    nurse = nurse_map.get(mover)
                    wd = nurse.weekly_off_day if nurse else -1
                    if _can_add_night(patterns[mover], alt_d, days, weekly_off_day=wd):
                        patterns[mover].append(alt_d)
                        patterns[mover].sort()
                        placed = True
                        break

            if not placed:
                # 이동 불가 → 원복
                patterns[mover].append(d)
                patterns[mover].sort()
                break  # 이 날은 해결 불가

    # 재균형 (이동으로 인원 어긋남 보정)
    _rebalance_daily(patterns, nurses, days, REQ_N)


def _rebalance_daily(
    patterns: dict[str, list[int]],
    nurses: list[Nurse],
    days: int,
    target: int,
) -> None:
    """일별 N 인원을 target명으로 조정 (in-place)."""
    nurse_map = {n.name: n for n in nurses}

    for d in range(1, days + 1):
        today = [name for name, ns in patterns.items() if d in ns]
        count = len(today)

        if count > target:
            # 초과: N 많은 간호사부터 제거
            today.sort(key=lambda nm: -len(patterns[nm]))
            for name in today[target:]:
                patterns[name].remove(d)

        elif count < target:
            # 부족: N 적은 N가능 간호사 추가
            need = target - count
            available = []
            for name, ns in patterns.items():
                nurse = nurse_map.get(name)
                if nurse and nurse.role.no_night:
                    continue
                if d in ns:
                    continue
                available.append(name)

            # N 적은 순서
            available.sort(key=lambda nm: len(patterns[nm]))

            for name in available:
                if need <= 0:
                    break
                nurse = nurse_map.get(name)
                wd = nurse.weekly_off_day if nurse else -1
                if _can_add_night(patterns[name], d, days, weekly_off_day=wd):
                    patterns[name].append(d)
                    patterns[name].sort()
                    need -= 1


def _can_add_night(existing_nights: list[int], day: int, max_day: int,
                   weekly_off_day: int = -1) -> bool:
    """이 간호사에게 day에 N을 추가해도 HC를 만족하는지."""
    # 주휴요일 확인
    if weekly_off_day >= 0:
        wd = weekday_of(day)
        if wd == weekly_off_day:
            return False

    test = sorted(existing_nights + [day])

    # HC-3a: 연속 N <= 3
    consec = 1
    for i in range(1, len(test)):
        if test[i] == test[i - 1] + 1:
            consec += 1
            if consec > MAX_CONSECUTIVE_N:
                return False
        else:
            consec = 1

    # HC-3b: N 블록 종료 후 RECOVERY_DAYS 이내에 다른 N 없는지
    # (회복 기간에 N이 오면 안 됨)
    blocks = _get_blocks(test)
    for block in blocks:
        last = block[-1]
        for r in range(1, RECOVERY_DAYS + 1):
            recovery_day = last + r
            if recovery_day in test and recovery_day not in block:
                return False

    return True


def _get_blocks(nights: list[int]) -> list[list[int]]:
    """N 날짜 목록 → 연속 블록 분리."""
    if not nights:
        return []
    blocks: list[list[int]] = [[nights[0]]]
    for i in range(1, len(nights)):
        if nights[i] == nights[i - 1] + 1:
            blocks[-1].append(nights[i])
        else:
            blocks.append([nights[i]])
    return blocks


def compute_recovery_off(fixed_night: list[int], max_day: int) -> list[int]:
    """고정 나이트에서 회복OFF 날짜 계산.

    N 블록 종료 후 +1, +2일 = 회복OFF (주기 범위 내).
    """
    if not fixed_night:
        return []

    blocks = _get_blocks(sorted(fixed_night))
    recovery: set[int] = set()

    for block in blocks:
        last = block[-1]
        for r in range(1, RECOVERY_DAYS + 1):
            rd = last + r
            if 1 <= rd <= max_day and rd not in set(fixed_night):
                recovery.add(rd)

    return sorted(recovery)


def compute_new_weekly_off(current_wd: int) -> int:
    """주휴요일 1일 전진.

    금(4) → 목(3) → 수(2) → 화(1) → 월(0) → 일(6) → 토(5)
    """
    return (current_wd - 1) % 7
