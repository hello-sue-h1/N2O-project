"""상수 정의."""

from datetime import date, timedelta

# ─── 주기 설정 ───
CYCLE_DAYS = 28  # 기본값. cycle_days(start, end)로 가변 계산 가능
REQ_D = 10
REQ_E = 10
REQ_N = 10
TOTAL_ON_DUTY = REQ_D + REQ_E + REQ_N  # 30

# ─── 2월 주기 (입력) ───
FEB_START = date(2026, 2, 1)  # 일요일 (weekday=6)
FEB_DAYS = 28

# ─── 3월 주기 (출력) ───
MAR_START = date(2026, 3, 1)  # 일요일 (weekday=6)
MAR_DAYS = 28  # 4주 주기

# ─── 나이트 ───
ROTATION_BLOCKS = [8, 7, 7, 7, 7, 7, 7]  # 49명 7블록
MAX_CONSECUTIVE_N = 3
RECOVERY_DAYS = 2  # N 블록 후 회복OFF 일수

# ─── 근무량 ───
WORK_MIN = 18   # HC-4a
WORK_MAX = 22   # HC-4a
REAL_OFF_MIN = 6  # HC-4b
JUHU_MAX = 15   # HC-4c (사실상 도달 불가)
MAX_CONSECUTIVE_WORK = 6  # HC-5

# ─── 역할 ───
SENIOR_MIN_PER_SHIFT = 1   # HC-7a: 시니어+탑시니어 >= 1
NEW_MAX_PER_SHIFT = 3      # HC-7b: 신규+생신규 <= 3
TOP_SENIOR_MAX_SAME = 1    # HC-7c: 같은 (날짜,근무) 탑시니어 최대 1

# ─── 공정성 ───
FAIRNESS_TOLERANCE = 3  # SC-2: 총 근무일 편차 3일 이내

# ─── 요일 ───
WEEKDAY_NAMES = ["월", "화", "수", "목", "금", "토", "일"]

# ─── N표준 회전 블록 ───
# 주휴요일 전진: 금(4) → 목(3) → 수(2) → 화(1) → 월(0) → 일(6) → 토(5)
# 즉 (current - 1) % 7

# ─── CP-SAT 설정 ───
CPSAT_TIMEOUT = 60  # 초 (solver max time)

# ─── 원티드 우선순위 ───
WANTED_PRIORITY_LEVELS = 7  # 0=최저 ~ 6=최고

# ─── PREV BOUNDARY ───
PREV_BOUNDARY_DAYS = 6  # 이전 주기 참조 일수


def weekday_of(day: int, start_date: date | None = None) -> int:
    """날짜(1-based) → 요일 (0=월~6=일).

    Args:
        day: 주기 내 날짜 (1-based)
        start_date: 주기 시작일. None이면 MAR_START 가정.
    """
    if start_date is None:
        start_date = MAR_START
    actual = start_date + timedelta(days=day - 1)
    return actual.weekday()


def cycle_days(start: date, end: date) -> int:
    """두 날짜 사이의 주기 일수 계산.

    Args:
        start: 주기 시작일 (포함)
        end: 주기 종료일 (포함)

    Returns:
        일수 (end - start + 1)
    """
    return (end - start).days + 1


def work_limits(days: int) -> tuple[int, int, int]:
    """주기 일수에 따른 근무량 범위 계산.

    28일 기준: work 18~22, off >= 6.
    가변 주기: 비례 조정.

    Returns:
        (work_min, work_max, real_off_min)
    """
    if days == 28:
        return WORK_MIN, WORK_MAX, REAL_OFF_MIN
    # 비례 계산: 28일 기준 근무율 ~71% (20/28)
    ratio = days / 28
    w_min = max(1, round(WORK_MIN * ratio))
    w_max = round(WORK_MAX * ratio)
    off_min = max(1, round(REAL_OFF_MIN * ratio))
    return w_min, w_max, off_min
