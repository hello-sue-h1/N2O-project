"""데이터 모델 정의."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from typing import Optional


class ShiftCode(Enum):
    """근무 코드 (14종+)."""
    # 근무
    D = "D"
    D1 = "D1"       # 헬퍼/번표위원회
    E = "E"
    E1 = "E1"       # 저녁 변형
    N = "N"
    N1 = "N1"       # 밤 변형

    # 비근무
    OFF = "OFF"
    JUHU = "주"      # 주휴

    # 휴가 (전부 OFF 취급)
    MENSTRUAL = "생"       # 생리
    FAMILY = "경"          # 경가
    OFFICIAL = "공"        # 공가
    SPECIAL1 = "특1"       # 특별휴가1
    SPECIAL2 = "특2"       # 특별휴가2
    PRENATAL = "산"        # 산전
    SLEEP1 = "수1"         # 수면1
    SLEEP2 = "수2"         # 수면2
    HOLIDAY = "법"         # 법정공휴일
    ANNUAL = "연"          # 연차
    P_OFF = "임산"         # 임산부 3근무-1OFF

    @property
    def is_work(self) -> bool:
        """D, D1, E, E1, N, N1, 주휴 = 근무(주휴 포함)."""
        return self in _WORK_CODES

    @property
    def is_day_shift(self) -> bool:
        return self in (ShiftCode.D, ShiftCode.D1)

    @property
    def is_evening_shift(self) -> bool:
        return self in (ShiftCode.E, ShiftCode.E1)

    @property
    def is_night_shift(self) -> bool:
        return self in (ShiftCode.N, ShiftCode.N1)

    @property
    def is_off(self) -> bool:
        """실질적 OFF (주휴 제외)."""
        return self in _OFF_CODES

    @property
    def is_juhu(self) -> bool:
        return self == ShiftCode.JUHU

    @property
    def is_de(self) -> bool:
        """D 또는 E 계열."""
        return self.is_day_shift or self.is_evening_shift


# 근무 코드 집합 (주휴 포함)
_WORK_CODES = {
    ShiftCode.D, ShiftCode.D1, ShiftCode.E, ShiftCode.E1,
    ShiftCode.N, ShiftCode.N1, ShiftCode.JUHU,
}

# OFF 코드 집합 (주휴 제외)
_OFF_CODES = {
    ShiftCode.OFF, ShiftCode.MENSTRUAL, ShiftCode.FAMILY,
    ShiftCode.OFFICIAL, ShiftCode.SPECIAL1, ShiftCode.SPECIAL2,
    ShiftCode.PRENATAL, ShiftCode.SLEEP1, ShiftCode.SLEEP2,
    ShiftCode.HOLIDAY, ShiftCode.ANNUAL, ShiftCode.P_OFF,
}


class Role(Enum):
    """간호사 역할."""
    TOP_SENIOR = "탑시니어"
    SENIOR = "시니어"
    REGULAR = "일반"
    NEW = "신규"
    NEW_NO_NIGHT = "생신규"
    PREGNANT = "임산부"

    @property
    def is_senior_class(self) -> bool:
        return self in (Role.TOP_SENIOR, Role.SENIOR)

    @property
    def is_new_class(self) -> bool:
        return self in (Role.NEW, Role.NEW_NO_NIGHT)

    @property
    def no_night(self) -> bool:
        return self in (Role.NEW_NO_NIGHT, Role.PREGNANT)

    @property
    def seniority_rank(self) -> int:
        """높을수록 시니어. 타이브레이크용."""
        return {
            Role.TOP_SENIOR: 4,
            Role.SENIOR: 3,
            Role.REGULAR: 2,
            Role.NEW: 1,
            Role.NEW_NO_NIGHT: 0,
            Role.PREGNANT: 2,  # 경력은 일반급
        }[self]


@dataclass
class Nurse:
    """간호사 데이터."""
    id: int                          # 순번 (1-based)
    name: str
    role: Role
    weekly_off_day: int              # 0=월 ~ 6=일
    fixed_night: list[int] = field(default_factory=list)   # 나이트 날짜 (1-based)
    prev_6_days: list[ShiftCode] = field(default_factory=list)  # 이전 주기 마지막 6일
    gender: str = "F"                # M/F
    absent: bool = False             # 부재 여부
    code: str = ""                   # 간호사코드 (예: N754)


@dataclass
class Schedule:
    """번표."""
    nurses: list[Nurse]
    days: int                        # 주기 일수 (28)
    grid: dict[tuple[int, int], ShiftCode] = field(default_factory=dict)
    # grid key: (nurse_id, day) where day is 1-based
    start_date: Optional[date] = None

    def get(self, nurse_id: int, day: int) -> Optional[ShiftCode]:
        return self.grid.get((nurse_id, day))

    def set(self, nurse_id: int, day: int, code: ShiftCode) -> None:
        self.grid[(nurse_id, day)] = code

    def is_empty(self, nurse_id: int, day: int) -> bool:
        return (nurse_id, day) not in self.grid

    def get_day_nurses(self, day: int, code: ShiftCode) -> list[Nurse]:
        """특정 날짜에 특정 코드가 배정된 간호사 목록."""
        nurse_map = {n.id: n for n in self.nurses}
        result = []
        for n in self.nurses:
            c = self.grid.get((n.id, day))
            if c == code:
                result.append(n)
        return result

    def count_shift(self, day: int, code: ShiftCode) -> int:
        """특정 날짜의 특정 코드 인원 수."""
        count = 0
        for n in self.nurses:
            if self.grid.get((n.id, day)) == code:
                count += 1
        return count

    def count_d(self, day: int) -> int:
        return sum(1 for n in self.nurses
                   if self.grid.get((n.id, day)) in (ShiftCode.D, ShiftCode.D1))

    def count_e(self, day: int) -> int:
        return sum(1 for n in self.nurses
                   if self.grid.get((n.id, day)) in (ShiftCode.E, ShiftCode.E1))

    def count_n(self, day: int) -> int:
        return sum(1 for n in self.nurses
                   if self.grid.get((n.id, day)) in (ShiftCode.N, ShiftCode.N1))

    def nurse_total_work(self, nurse_id: int) -> int:
        """총 근무일 (D+E+N+주휴)."""
        return sum(1 for d in range(1, self.days + 1)
                   if self.grid.get((nurse_id, d)) and self.grid[(nurse_id, d)].is_work)

    def nurse_total_off(self, nurse_id: int) -> int:
        """실질적 OFF 일수 (주휴 제외)."""
        return sum(1 for d in range(1, self.days + 1)
                   if self.grid.get((nurse_id, d)) and self.grid[(nurse_id, d)].is_off)

    def nurse_shift_on_day(self, nurse_id: int, day: int) -> Optional[ShiftCode]:
        """이전 주기 포함 조회. day <= 0이면 prev_6_days에서.

        day=0 → prev_6_days[-1] (이전 주기 마지막 날)
        day=-1 → prev_6_days[-2]
        day=-5 → prev_6_days[0] (6일 경계 첫 날)
        """
        if day >= 1:
            return self.grid.get((nurse_id, day))
        nurse = next((n for n in self.nurses if n.id == nurse_id), None)
        if nurse and nurse.prev_6_days:
            idx = len(nurse.prev_6_days) - 1 + day  # day=0→last, day=-5→first
            if 0 <= idx < len(nurse.prev_6_days):
                return nurse.prev_6_days[idx]
        return None

    def active_nurses(self) -> list[Nurse]:
        """부재자 제외 간호사 목록."""
        return [n for n in self.nurses if not n.absent]


@dataclass
class Wanted:
    """원티드(OFF 요청) 데이터."""
    nurse_id: int
    day: int              # 1-based
    priority: int = 3     # 0=최저 ~ 6=최고
    reason: str = ""


@dataclass
class Violation:
    """규칙 위반 기록."""
    rule: str             # e.g. "HC-1a", "HC-2", "SC-2"
    nurse_id: int         # 0 = 전체 (날짜 수준 위반)
    day: int              # 0 = 전체 (간호사 수준 위반)
    detail: str
    severity: str = "HC"  # "HC" or "SC"
