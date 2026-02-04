"""Phase 1: 원티드(OFF 요청) 반영.

skeleton 완성 후, Phase 2(D/E 배정) 전에 원티드를 수집.
원티드는 CP-SAT solver에 soft constraint로 전달됨.

원티드 우선순위 (7단계):
  6: 필수 (경조사 등) — hard constraint에 가까움
  5: 매우 높음 (병원 예약 등)
  4: 높음
  3: 보통 (기본값)
  2: 낮음
  1: 매우 낮음
  0: 희망 (반영 안 돼도 무방)

용량 기반 필터링:
  skeleton 완성 후 각 날짜의 여유 capacity 계산.
  capacity가 부족한 날짜의 원티드는 낮은 우선순위부터 거부.
"""

from __future__ import annotations

from datetime import date, timedelta

from .config import REQ_D, REQ_E
from .models import Nurse, Schedule, ShiftCode, Wanted


def load_wanted_dummy(nurses: list[Nurse], days: int = 28) -> list[Wanted]:
    """더미 원티드 생성 (테스트용).

    각 간호사에게 1~2개 랜덤 원티드 부여.
    """
    import random
    rng = random.Random(123)
    wanted: list[Wanted] = []
    for n in nurses:
        if n.absent:
            continue
        # 1~2개 원티드
        count = rng.randint(1, 2)
        days_chosen = rng.sample(range(1, days + 1), min(count, days))
        for d in days_chosen:
            priority = rng.randint(1, 5)
            wanted.append(Wanted(
                nurse_id=n.id,
                day=d,
                priority=priority,
                reason="더미",
            ))
    return wanted


def infer_wanted(
    prev_sched: Schedule,
    nurses: list[Nurse],
    target_days: int = 28,
    target_start: date | None = None,
) -> list[Wanted]:
    """이전 번표에서 OFF 요청 패턴 자동 추론.

    추론 규칙:
      1. 이전 주기에서 주휴요일 외에 OFF가 자주 나오는 요일 패턴 감지
      2. 특정 날짜에 연차/특별휴가 등이 있으면 다음 달에도 비슷한 위치에 반영
      3. 우선순위: 패턴 빈도에 따라 1~4 (추론이므로 높은 우선순위는 안 줌)

    Args:
        prev_sched: 이전 주기 스케줄 (2월)
        nurses: 간호사 목록
        target_days: 다음 주기 일수
        target_start: 다음 주기 시작일

    Returns:
        추론된 원티드 목록
    """
    wanted: list[Wanted] = []
    active = [n for n in nurses if not n.absent]

    for nurse in active:
        # 이전 주기에서 요일별 OFF 빈도 계산 (주휴요일 제외)
        weekday_off_count: dict[int, int] = {}  # weekday → OFF count
        special_leave_days: list[int] = []  # 특별휴가가 있던 날짜

        for d in range(1, prev_sched.days + 1):
            code = prev_sched.get(nurse.id, d)
            if code is None:
                continue

            # 요일 계산
            if prev_sched.start_date:
                actual = prev_sched.start_date + timedelta(days=d - 1)
                wd = actual.weekday()
            else:
                wd = d % 7

            # 주휴요일 OFF는 제외 (이미 고정)
            if wd == nurse.weekly_off_day:
                continue

            if code.is_off:
                weekday_off_count[wd] = weekday_off_count.get(wd, 0) + 1

            # 특별휴가 감지 (연차, 경가, 공가 등)
            if code in (ShiftCode.ANNUAL, ShiftCode.FAMILY, ShiftCode.OFFICIAL,
                        ShiftCode.SPECIAL1, ShiftCode.SPECIAL2):
                special_leave_days.append(d)

        # 패턴 1: 요일별 OFF 빈도 ≥ 2회 → 다음 달에도 같은 요일 원티드
        for wd, count in weekday_off_count.items():
            if count < 2:
                continue
            priority = min(count, 4)  # 최대 4 (추론이므로)

            # 다음 주기에서 해당 요일인 날짜 찾기
            if target_start:
                for d in range(1, target_days + 1):
                    actual = target_start + timedelta(days=d - 1)
                    if actual.weekday() == wd:
                        wanted.append(Wanted(
                            nurse_id=nurse.id,
                            day=d,
                            priority=priority,
                            reason=f"패턴추론: 요일{wd} OFF {count}회",
                        ))

        # 패턴 2: 특별휴가 위치 → 비슷한 위치에 원티드
        for prev_d in special_leave_days:
            # 이전 주기에서의 상대 위치를 다음 주기에 매핑
            if prev_d <= target_days:
                wanted.append(Wanted(
                    nurse_id=nurse.id,
                    day=prev_d,
                    priority=2,  # 낮은 우선순위 (추론)
                    reason="패턴추론: 이전 특별휴가 위치",
                ))

    return wanted


def filter_wanted_by_capacity(
    wanted: list[Wanted],
    sched: Schedule,
) -> list[Wanted]:
    """용량 기반 원티드 필터링.

    skeleton 완성 후 각 날짜의 여유 capacity를 계산하고,
    capacity가 부족한 날짜는 낮은 우선순위부터 제거.

    Returns:
        필터링된 원티드 목록 (우선순위 높은 것 우선 유지)
    """
    active = sched.active_nurses()
    days = sched.days
    active_count = len(active)

    # 날짜별 capacity: 빈 셀 수 - D/E 필요 인원
    day_capacity: dict[int, int] = {}
    for d in range(1, days + 1):
        assigned = sum(1 for n in active if not sched.is_empty(n.id, d))
        free = active_count - assigned
        cap = max(0, free - (REQ_D + REQ_E))
        day_capacity[d] = cap

    # 날짜별 원티드 그룹화
    by_day: dict[int, list[Wanted]] = {}
    for w in wanted:
        by_day.setdefault(w.day, []).append(w)

    filtered: list[Wanted] = []
    for d, ws in by_day.items():
        cap = day_capacity.get(d, 0)
        # 우선순위 높은 순 정렬
        ws.sort(key=lambda w: -w.priority)
        # capacity만큼만 유지
        filtered.extend(ws[:cap])

    return filtered
