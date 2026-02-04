"""
샘플 엑셀 생성 -- 1월 번표 + 나이트 표준 실데이터 기반
036-excel-io-spec.md 형태대로 input.xlsx, output_schedule.xlsx를 만든다.
"""

import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
import os, random, webbrowser
from html import escape as html_escape

random.seed(42)
BASE = os.path.dirname(__file__)
REF = os.path.join(BASE, "..", "reference", "data")

# ─── 스타일 ───

HEADER_FILL = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
HEADER_FONT = Font(color="FFFFFF", bold=True, size=10)

# 스크린샷 기준 색상 체계 (KakaoTalk_20260201_195659433.png)
D_FILL = PatternFill(start_color="7B8FD9", end_color="7B8FD9", fill_type="solid")    # 데이 Periwinkle
E_FILL = PatternFill(start_color="B87FD8", end_color="B87FD8", fill_type="solid")    # 이브닝 Purple
N_FILL = PatternFill(start_color="1FD9A3", end_color="1FD9A3", fill_type="solid")    # 나이트 Teal
OFF_FILL = PatternFill(start_color="E8A876", end_color="E8A876", fill_type="solid")  # 오프 Peach
JUHU_FILL = PatternFill(start_color="A05858", end_color="A05858", fill_type="solid") # 주휴 Maroon
SAENGHYU_FILL = PatternFill(start_color="6B4A6B", end_color="6B4A6B", fill_type="solid")  # 생휴 Eggplant
BUPHYU_FILL = PatternFill(start_color="F94F5C", end_color="F94F5C", fill_type="solid")    # 법휴 Red

D_FONT = Font(color="FFFFFF", bold=True)
E_FONT = Font(color="FFFFFF", bold=True)
N_FONT = Font(color="FFFFFF", bold=True)
OFF_FONT = Font(color="FFFFFF", bold=True)
JUHU_FONT = Font(color="FFFFFF", bold=True)
SAENGHYU_FONT = Font(color="FFFFFF", bold=True)
BUPHYU_FONT = Font(color="FFFFFF", bold=True)

RECOVERY_FILL = OFF_FILL   # 회복OFF = 오프와 동일
RECOVERY_FONT = OFF_FONT
WANTED_FILL = PatternFill(start_color="FDE68A", end_color="FDE68A", fill_type="solid")  # 원티드 Amber
WANTED_FONT = Font(color="92400E", bold=True)

REJECT_FILL = PatternFill(start_color="FCE4EC", end_color="FCE4EC", fill_type="solid")
BOLD = Font(bold=True)
THIN = Border(*(Side(style="thin"),) * 4)
MEDIUM_RIGHT = Border(left=Side(style="thin"), right=Side(style="medium"),
                      top=Side(style="thin"), bottom=Side(style="thin"))
MEDIUM_BOTTOM = Border(left=Side(style="thin"), right=Side(style="thin"),
                       top=Side(style="thin"), bottom=Side(style="medium"))
MEDIUM_CORNER = Border(left=Side(style="thin"), right=Side(style="medium"),
                       top=Side(style="thin"), bottom=Side(style="medium"))
CENTER = Alignment(horizontal="center")

DAYS = 28  # 2월
WEEKDAYS = ["월", "화", "수", "목", "금", "토", "일"]
# 2025년 2월 1일 = 토요일 -> index 5
FEB1_WD = 5

# ─── 역할 매핑 (029 기준, PDF 참고) — 한국어 역할 ───

ROLE_MAP = {
    "진혜미": "시니어", "박순영": "탑시니어", "최수미": "시니어",
    "김연": "시니어", "송주희": "탑시니어", "홍예나": "시니어",
    "박유라": "시니어", "최윤정": "시니어", "서지원": "시니어",
    "최유정": "시니어", "김승혜": "시니어",
    "배효진": "임산부", "박선아": "임산부", "임지애": "임산부",
    "권형연": "신규", "남승원": "신규", "정혜인": "신규",
    "이재원": "신규",
    "김지수": "생신규", "유호성": "생신규",
    "임인혁": "생신규",
}

GENDER_M = {"김남훈", "이상우", "임인혁", "이재원"}

# 우선순위: 1=최고, 6=최저
PRIORITIES = {
    "장기휴가": 1, "공가": 2, "경가": 3, "생리": 3, "수면": 3,
    "특1": 3, "특2": 3, "산전": 3, "여행": 4, "연차": 5, "개인일정": 6,
}

# 근무코드별 Fill/Font 매핑
FILL_MAP = {
    "D": D_FILL, "E": E_FILL, "N": N_FILL,
    "OFF": OFF_FILL, "임산": OFF_FILL, "주휴": JUHU_FILL,
    "생휴": SAENGHYU_FILL, "법휴": BUPHYU_FILL,
}
FONT_MAP = {
    "D": D_FONT, "E": E_FONT, "N": N_FONT, "OFF": OFF_FONT, "임산": OFF_FONT,
    "주휴": JUHU_FONT, "생휴": SAENGHYU_FONT, "법휴": BUPHYU_FONT,
}


def style_header(ws, row, max_col):
    for c in range(1, max_col + 1):
        cell = ws.cell(row=row, column=c)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = CENTER
        cell.border = THIN


def style_range(ws, r1, r2, c1, c2):
    for r in range(r1, r2 + 1):
        for c in range(c1, c2 + 1):
            cell = ws.cell(row=r, column=c)
            cell.border = THIN
            cell.alignment = CENTER


def auto_width(ws):
    for col_cells in ws.columns:
        letter = get_column_letter(col_cells[0].column)
        widths = [len(str(c.value or "")) for c in col_cells]
        ws.column_dimensions[letter].width = max(max(widths) + 2, 4)


def _week_border_cols(day_col_start):
    """7일 간격 주간 경계 컬럼 번호 반환 (day 7, 14, 21, 28)."""
    return [day_col_start + d - 1 for d in (7, 14, 21, 28) if d <= DAYS]


def _apply_week_borders(ws, r1, r2, day_col_start, divider_cols=None):
    """주간 경계(medium right) + 구분선 적용."""
    week_cols = set(_week_border_cols(day_col_start))
    for r in range(r1, r2 + 1):
        for col in week_cols:
            cell = ws.cell(row=r, column=col)
            cell.border = MEDIUM_RIGHT
    if divider_cols:
        for r in range(r1, r2 + 1):
            for col in divider_cols:
                cell = ws.cell(row=r, column=col)
                cell.border = MEDIUM_RIGHT


def _apply_cell_style(cell, code):
    """셀에 근무코드에 맞는 fill/font 적용."""
    if code in FILL_MAP:
        cell.fill = FILL_MAP[code]
    if code in FONT_MAP:
        cell.font = FONT_MAP[code]


def _normalize_shift(raw):
    """원시 근무코드를 D/E/N/OFF/주휴/생휴/법휴 중 하나로 정규화."""
    s = str(raw or "OFF")
    if s in ("주", "주휴"):
        return "주휴"
    if s == "생":
        return "생휴"
    if s in ("특1", "특2", "V", "수1", "수12", "경가", "공", "안휴", "산검", "PO", "난휴"):
        return "OFF"
    if s in ("D", "E", "N", "OFF", "생휴", "법휴"):
        return s
    return "OFF"


# ─── 1. 1월 번표에서 실데이터 추출 ───

def load_jan():
    wb = openpyxl.load_workbook(os.path.join(REF, "1월 번표.xlsx"))
    ws = wb.active
    nurses = []
    nurse_idx = 0
    for row in range(5, 90):
        num = ws.cell(row=row, column=2).value
        name = ws.cell(row=row, column=3).value
        if not name or not isinstance(name, str) or len(name) < 2:
            continue
        if not isinstance(num, (int, float)):
            continue
        num = int(num)
        nurse_idx += 1

        # 간호사 코드: 랜덤 생성 (후처리에서 부여)
        code = None  # placeholder

        # 이전 6일: 1월 26~31일 (columns 27~32)
        prev_days = []
        for col in range(27, 33):
            prev_days.append(_normalize_shift(ws.cell(row=row, column=col).value))
        prev_last = prev_days[-1]  # backward compat

        # 주휴요일: 이번 달에 대해 수간호사가 설정하는 값.
        # 샘플 생성을 위해 1월 데이터에서 1칸 시프트하여 추정.
        juhu_days = []
        for col in range(5, 33):
            if str(ws.cell(row=row, column=col).value) == "주":
                juhu_days.append(int(ws.cell(row=3, column=col).value))
        if juhu_days:
            jan4_wd = 5  # 1/4 = 토
            wds = [(jan4_wd + (d - 4)) % 7 for d in juhu_days]
            from collections import Counter
            juhu_wd = Counter(wds).most_common(1)[0][0]
        else:
            juhu_wd = num % 7  # fallback

        # 1월 N 횟수
        n_count = 0
        for col in range(5, 33):
            v = str(ws.cell(row=row, column=col).value or "")
            if v == "N":
                n_count += 1

        role = ROLE_MAP.get(name, "일반")
        gender = "M" if name in GENDER_M else "F"
        no_night = "Y" if role in ("임산부", "생신규") else ""

        # 2월 주휴요일: 1칸 앞으로 (029 Section 2: 주기마다 한 칸씩 앞으로 순환)
        feb_juhu_wd = (juhu_wd - 1) % 7

        nurses.append({
            "code": code, "num": num, "name": name, "role": role,
            "gender": gender, "juhu_wd": feb_juhu_wd, "no_night": no_night,
            "prev_days": prev_days, "prev_last": prev_last, "jan_n": n_count,
        })

    # 간호사 코드 랜덤 부여
    code_pool = random.sample(range(100, 999), len(nurses))
    for i, n in enumerate(nurses):
        n["code"] = f"N{code_pool[i]}"

    return nurses


# ─── 2. 나이트 표준에서 고정나이트 추출 + 2월 변환 ───

def load_night_std():
    wb = openpyxl.load_workbook(os.path.join(REF, "나이트 표준.xlsx"))
    ws = wb.active
    patterns = {}
    for row in range(5, 90):
        name = ws.cell(row=row, column=3).value
        if not name or not isinstance(name, str):
            continue
        nights = []
        for col in range(5, 33):
            v = ws.cell(row=row, column=col).value
            if v and "N" in str(v):
                nights.append(int(ws.cell(row=3, column=col).value))
        patterns[name] = nights
    return patterns


def make_feb_nights(nurses, jan_patterns):
    """1월 나이트 표준 -> 2월 고정 나이트 변환.
    - 임산부/N금지 간호사는 빈칸
    - 나머지는 1월 패턴을 2~3일 앞으로 시프트 (주기 이동 시뮬레이션)
    - 매일 N=10명 되도록 조정
    """
    grid = {}
    for n in nurses:
        name = n["name"]
        if n["no_night"] == "Y":
            grid[name] = []
            continue
        jan_ns = jan_patterns.get(name, [])
        # 2~3일 앞으로 시프트, 28일 범위로 클램프
        shifted = [max(1, min(28, d - 3)) for d in jan_ns]
        # 중복 제거 + 정렬
        grid[name] = sorted(set(shifted))

    # 일별 N 인원 보정 -> 10명
    for day in range(1, DAYS + 1):
        today = [name for name, ns in grid.items() if day in ns]
        if len(today) > 10:
            # 초과: N 많은 간호사부터 빼기
            today.sort(key=lambda nm: -len(grid[nm]))
            for nm in today[10:]:
                grid[nm].remove(day)
        elif len(today) < 10:
            # 부족: N 적은 N가능 간호사 추가
            available = [n["name"] for n in nurses
                         if n["no_night"] != "Y" and day not in grid[n["name"]]]
            available.sort(key=lambda nm: len(grid[nm]))
            for nm in available:
                if len(today) >= 10:
                    break
                # 연속 3일 초과 방지
                seq = sum(1 for d in range(max(1, day - 3), day) if d in grid[nm])
                if seq >= 3:
                    continue
                grid[nm].append(day)
                grid[nm].sort()
                today.append(nm)

    return grid


# ─── 3. 원티드 생성 (현실적 패턴) ───

def make_wanted(nurses):
    wanted = []
    for n in nurses:
        name = n["name"]
        role = n["role"]
        gender = n["gender"]

        # 임산부: 산전 1건
        if role == "임산부":
            wanted.append((name, random.randint(5, 25), "산전", 3))
            continue

        items = []
        # 여성: 생리 1건
        if gender == "F":
            items.append(("생리", 3))
        # N 7일 이상이면 수면 1건
        if n["jan_n"] >= 7:
            items.append(("수면", 3))
        # 1~2건 추가 (연차, 여행, 개인일정)
        extra_pool = ["연차", "개인일정", "개인일정", "여행"]
        for reason in random.sample(extra_pool, min(2, random.randint(1, 2))):
            items.append((reason, PRIORITIES[reason]))

        used_days = set()
        for reason, pri in items:
            day = random.randint(1, 28)
            while day in used_days:
                day = random.randint(1, 28)
            used_days.add(day)
            wanted.append((name, day, reason, pri))

    # 장기휴가: 이채원 10~16일
    for d in range(10, 17):
        wanted.append(("이채원", d, "장기휴가", 1))

    # 공가: 김남훈 20일, 최승연 8일
    wanted.append(("김남훈", 20, "공가", 2))
    wanted.append(("최승연", 8, "공가", 2))

    # 오름차순 정렬: priority 1(최고) 먼저
    wanted.sort(key=lambda x: (x[3], x[1], x[0]))
    return wanted


# ─── 4. 가짜 번표 생성 (규칙 최대한 준수) ───

def make_schedule(nurses, nights, wanted):
    sched = {n["name"]: [""] * DAYS for n in nurses}

    # Phase 0: 고정 슬롯
    for n in nurses:
        name = n["name"]
        # 고정 나이트
        for d in nights.get(name, []):
            sched[name][d - 1] = "N"
        # 주휴
        for d in range(DAYS):
            wd = (FEB1_WD + d) % 7
            if wd == n["juhu_wd"] and sched[name][d] == "":
                sched[name][d] = "주휴"

    # N 회복: N 블록 끝난 후 2일 OFF
    for n in nurses:
        name = n["name"]
        for d in range(DAYS):
            if sched[name][d] == "N":
                # 블록 끝인지 확인
                if d + 1 >= DAYS or sched[name][d + 1] != "N":
                    for r in range(1, 3):
                        if d + r < DAYS and sched[name][d + r] == "":
                            sched[name][d + r] = "OFF"

    # HC-2: 월경계 전환 체크 (prev_days 마지막 = prev_last)
    for n in nurses:
        name = n["name"]
        prev_last = n["prev_last"]
        if prev_last == "N" and sched[name][0] == "":
            sched[name][0] = "OFF"
            if DAYS > 1 and sched[name][1] == "":
                sched[name][1] = "OFF"

    # 일별 용량 계산
    capacity = []
    for d in range(DAYS):
        non_empty = sum(1 for n in nurses if sched[n["name"]][d] != "")
        de_need = 20  # D10 + E10
        free = len(nurses) - non_empty
        cap = max(0, free - de_need)
        capacity.append(cap)

    # Phase 1: 원티드 반영 (오름차순 — priority 1 먼저 처리)
    wanted_results = []
    for w in wanted:
        name, day, reason, pri = w
        d = day - 1
        if d < 0 or d >= DAYS:
            wanted_results.append((*w, "탈락", "날짜 범위 초과"))
            continue
        if sched[name][d] != "":
            # 이미 채워져 있음 (N, 주휴, 회복OFF 등)
            code = sched[name][d]
            if code in ("OFF", "주휴"):
                wanted_results.append((*w, "반영", f"이미 {code} 배정"))
            else:
                wanted_results.append((*w, "탈락", f"{day}일 이미 {code} 배정"))
            continue
        if capacity[d] > 0:
            sched[name][d] = "OFF"
            capacity[d] -= 1
            wanted_results.append((*w, "반영", ""))
        else:
            wanted_results.append((*w, "탈락", f"{day}일 OFF 만석 (상위 원티드 선반영)"))

    # Phase 2: D/E 채우기 (날짜별로)
    for d in range(DAYS):
        empty = [n for n in nurses if sched[n["name"]][d] == ""]

        # 전날 E인 간호사 -> E만 가능
        e_only = []
        de_both = []
        for n in empty:
            name = n["name"]
            if d > 0 and sched[name][d - 1] == "E":
                e_only.append(n)
            else:
                de_both.append(n)

        # D 10명, E 10명 채우기
        d_count = sum(1 for n in nurses if sched[n["name"]][d] == "D")
        e_count = sum(1 for n in nurses if sched[n["name"]][d] == "E")
        d_need = 10 - d_count
        e_need = 10 - e_count

        # E-only는 E에 배정
        for n in e_only:
            if e_need > 0:
                sched[n["name"]][d] = "E"
                e_need -= 1
            else:
                sched[n["name"]][d] = "OFF"

        # 나머지는 D/E 번갈아
        random.shuffle(de_both)
        for n in de_both:
            name = n["name"]
            if d_need > 0:
                # 전날 N이면 D 불가
                if d > 0 and sched[name][d - 1] == "N":
                    if e_need > 0:
                        sched[name][d] = "E"
                        e_need -= 1
                    else:
                        sched[name][d] = "OFF"
                else:
                    sched[name][d] = "D"
                    d_need -= 1
            elif e_need > 0:
                sched[name][d] = "E"
                e_need -= 1
            else:
                sched[name][d] = "OFF"

    # 임산부 패턴: 3근무 후 임산
    for n in nurses:
        if n["role"] != "임산부":
            continue
        name = n["name"]
        work = 0
        for d in range(DAYS):
            if sched[name][d] in ("D", "E", "N", "주휴"):
                work += 1
                if work == 3 and d + 1 < DAYS:
                    sched[name][d + 1] = "임산"
                    work = 0
            else:
                work = 0

    # 생휴 처리: 생리 원티드가 반영된 OFF → 생휴
    for w in wanted_results:
        name_w, day_w, reason_w, pri_w, result_w, note_w = w
        if reason_w == "생리" and result_w == "반영":
            d_w = day_w - 1
            if 0 <= d_w < DAYS and sched[name_w][d_w] == "OFF":
                sched[name_w][d_w] = "생휴"

    return sched, wanted_results


# ─── 5. input.xlsx 생성 ───
# 2 sheets: "입력총괄" (간호사+고정N+회복OFF+원티드), "원티드"

def _compute_recovery(nurses, nights):
    """고정나이트에서 N회복OFF 날짜를 계산한다."""
    recovery = {}  # {name: set of day numbers}
    for n in nurses:
        name = n["name"]
        ns = nights.get(name, [])
        rdays = set()
        for d in ns:
            # N 블록 끝인지 확인 (다음날이 N이 아니면 블록 끝)
            if (d + 1) not in ns:
                for r in range(1, 3):
                    rd = d + r
                    if 1 <= rd <= DAYS and rd not in ns:
                        rdays.add(rd)
        recovery[name] = rdays
    return recovery


def write_input(nurses, nights, wanted):
    wb = openpyxl.Workbook()

    # 원티드를 이름+날짜로 빠르게 찾기 위한 dict
    wanted_by = {}  # {(name, day): (reason, priority)}
    for w in wanted:
        key = (w[0], w[1])
        if key not in wanted_by:
            wanted_by[key] = (w[2], w[3])

    # N회복OFF 계산
    recovery = _compute_recovery(nurses, nights)

    # Sheet 1: 입력총괄 (간호사+고정N+회복OFF+원티드)
    ws = wb.active
    ws.title = "입력총괄"

    # 헤더 columns:
    # 고정속성: 번호 | 코드 | 이름 | 역할 | 성별 | N금지 ‖
    # 기간속성: 주휴요일 | 이전-6~이전-1 ‖ 1~28
    fixed_headers = ["번호", "코드", "이름", "역할", "성별", "N금지"]
    period_headers = ["주휴요일", "이전-6", "이전-5", "이전-4", "이전-3", "이전-2", "이전-1"]
    fixed_count = len(fixed_headers)      # 6
    period_count = len(period_headers)    # 7
    day_col_start = fixed_count + period_count + 1  # column 14
    total_cols = fixed_count + period_count + DAYS   # 6 + 7 + 28 = 41

    # Row 1: headers
    for c, v in enumerate(fixed_headers, 1):
        ws.cell(1, c, v)
    for c, v in enumerate(period_headers, fixed_count + 1):
        ws.cell(1, c, v)
    for d in range(1, DAYS + 1):
        ws.cell(1, day_col_start + d - 1, d)

    style_header(ws, 1, total_cols)

    # Row 2: weekday sub-header (only for day columns 1~28)
    for d in range(1, DAYS + 1):
        c = day_col_start + d - 1
        wd = WEEKDAYS[(FEB1_WD + d - 1) % 7]
        ws.cell(2, c, wd)
        ws.cell(2, c).font = Font(size=8, color="666666")
        ws.cell(2, c).alignment = CENTER

    # Row 3+: nurse data with grid overlay (N → 회복OFF → 원티드)
    data_start_row = 3
    for i, n in enumerate(nurses):
        r = data_start_row + i
        name = n["name"]
        # 고정속성
        ws.cell(r, 1, n["num"])
        ws.cell(r, 2, n["code"])
        ws.cell(r, 3, name)
        ws.cell(r, 4, n["role"])
        ws.cell(r, 5, n["gender"])
        ws.cell(r, 6, n["no_night"])
        # 기간속성: 주휴요일 + 이전 6일
        ws.cell(r, 7, WEEKDAYS[n["juhu_wd"]])
        for pi, shift in enumerate(n["prev_days"]):
            cell = ws.cell(r, fixed_count + 2 + pi, shift)  # col 8~13
            _apply_cell_style(cell, shift)

        # 날짜 그리드: 우선순위 N > 회복OFF > 원티드
        nurse_nights = set(nights.get(name, []))
        nurse_recovery = recovery.get(name, set())
        for d in range(1, DAYS + 1):
            col = day_col_start + d - 1
            if d in nurse_nights:
                cell = ws.cell(r, col, "N")
                cell.fill = N_FILL
                cell.font = N_FONT
            elif d in nurse_recovery:
                cell = ws.cell(r, col, "O")
                cell.fill = RECOVERY_FILL
                cell.font = RECOVERY_FONT
            elif (name, d) in wanted_by:
                cell = ws.cell(r, col, "W")
                cell.fill = WANTED_FILL
                cell.font = WANTED_FONT

    data_end_row = data_start_row + len(nurses) - 1
    style_range(ws, data_start_row, data_end_row, 1, total_cols)

    # 주간 경계선 + 구분선 (고정속성 끝 col 6, 기간속성 끝 col 13)
    _apply_week_borders(ws, 1, data_end_row, day_col_start,
                        divider_cols=[fixed_count, fixed_count + period_count])

    # 일별 합계 rows: N / 회복OFF / 원티드
    sum_row = data_end_row + 2
    sum_labels = [("N", N_FILL), ("회복OFF", RECOVERY_FILL), ("원티드", WANTED_FILL)]
    for li, (label, fill) in enumerate(sum_labels):
        r = sum_row + li
        ws.cell(r, 3, f"{label} 합계")
        ws.cell(r, 3).font = BOLD
        for d in range(1, DAYS + 1):
            if label == "N":
                cnt = sum(1 for n in nurses if d in set(nights.get(n["name"], [])))
            elif label == "회복OFF":
                cnt = sum(1 for n in nurses if d in recovery.get(n["name"], set()))
            else:
                cnt = sum(1 for n in nurses if (n["name"], d) in wanted_by)
            cell = ws.cell(r, day_col_start + d - 1, cnt)
            cell.font = BOLD
            cell.border = THIN
            cell.alignment = CENTER

    # 범례
    legend_row = sum_row + len(sum_labels) + 1
    ws.cell(legend_row, 1, "범례:")
    ws.cell(legend_row, 1).font = BOLD
    legends = [("N", N_FILL, N_FONT), ("O=회복", RECOVERY_FILL, RECOVERY_FONT),
               ("W=원티드", WANTED_FILL, WANTED_FONT)]
    for lc, (txt, fill, font) in enumerate(legends):
        cell = ws.cell(legend_row, 2 + lc)
        cell.value = txt
        cell.fill = fill
        cell.font = font
        cell.alignment = CENTER
        cell.border = THIN

    auto_width(ws)

    # Sheet 2: 원티드
    ws2 = wb.create_sheet("원티드")
    h2 = ["이름", "날짜", "사유", "우선순위"]
    for c, v in enumerate(h2, 1):
        ws2.cell(1, c, v)
    style_header(ws2, 1, len(h2))

    for i, w in enumerate(wanted, 2):
        ws2.cell(i, 1, w[0])
        ws2.cell(i, 2, w[1])
        ws2.cell(i, 3, w[2])
        ws2.cell(i, 4, w[3])
    style_range(ws2, 2, len(wanted) + 1, 1, len(h2))
    auto_width(ws2)

    path = os.path.join(BASE, "input.xlsx")
    wb.save(path)
    print(f"Created: {path} ({len(nurses)}명, 원티드 {len(wanted)}건)")


# ─── 6. output_schedule.xlsx 생성 ───
# 2 sheets: "번표" (merged with 일별통계), "원티드결과"

def write_output(nurses, sched, wanted_results):
    wb = openpyxl.Workbook()

    # Sheet 1: 번표 (+ 일별통계 merged)
    ws = wb.active
    ws.title = "번표"

    # 번호 | 코드 | 이름 | 역할 | 1~28 | 총근무 | 총OFF | N횟수
    meta_cols = 4  # 번호, 코드, 이름, 역할
    day_col_start = meta_cols + 1  # column 5
    summary_start = meta_cols + DAYS + 1  # column 33
    total_cols = meta_cols + DAYS + 3  # +총근무, 총OFF, N횟수 = 35

    ws.cell(1, 1, "번호")
    ws.cell(1, 2, "코드")
    ws.cell(1, 3, "이름")
    ws.cell(1, 4, "역할")
    for d in range(1, DAYS + 1):
        c = day_col_start + d - 1
        ws.cell(1, c, d)
        wd = WEEKDAYS[(FEB1_WD + d - 1) % 7]
        ws.cell(2, c, wd)
        ws.cell(2, c).font = Font(size=8, color="666666")
        ws.cell(2, c).alignment = CENTER
    ws.cell(1, summary_start, "총근무")
    ws.cell(1, summary_start + 1, "총OFF")
    ws.cell(1, summary_start + 2, "N횟수")
    style_header(ws, 1, total_cols)

    data_start_row = 3
    for i, n in enumerate(nurses):
        r = data_start_row + i
        name = n["name"]
        ws.cell(r, 1, n["num"])
        ws.cell(r, 2, n["code"])
        ws.cell(r, 3, name)
        ws.cell(r, 4, n["role"])
        work, off, nc = 0, 0, 0
        for d in range(DAYS):
            code = sched[name][d]
            # OFF류(OFF, 임산 등)는 전부 "O"로 표시
            display = "O" if code in ("OFF", "임산") else code
            cell = ws.cell(r, day_col_start + d, display)
            _apply_cell_style(cell, code)
            if code in ("D", "E", "N", "주휴"):
                work += 1
            else:
                off += 1
            if code == "N":
                nc += 1
        ws.cell(r, summary_start, work)
        ws.cell(r, summary_start + 1, off)
        ws.cell(r, summary_start + 2, nc)

    data_end_row = data_start_row + len(nurses) - 1
    style_range(ws, data_start_row, data_end_row, 1, total_cols)

    # 주간 경계선 + 메타/데이터 구분선
    _apply_week_borders(ws, 1, data_end_row, day_col_start, divider_cols=[meta_cols])

    # ─── 일별통계 (그리드 하단, 컬럼 정렬) ───
    sr = data_end_row + 2
    labels = [("D", "D"), ("E", "E"), ("N", "N"), ("O", "OFF"),
              ("주휴", "주휴"), ("생휴", "생휴"), ("법휴", "법휴"),
              ("합계", None), ("상태", None)]
    for li, (display_label, internal) in enumerate(labels):
        r = sr + li
        ws.cell(r, 3, display_label)
        ws.cell(r, 3).font = BOLD
        for d in range(DAYS):
            codes = [sched[n["name"]][d] for n in nurses]
            col = day_col_start + d
            if internal == "OFF":
                val = codes.count("OFF") + codes.count("임산")
            elif internal is not None:
                val = codes.count(internal)
            elif display_label == "합계":
                val = codes.count("D") + codes.count("E") + codes.count("N")
            else:  # 상태
                total = codes.count("D") + codes.count("E") + codes.count("N")
                val = "OK" if total == 30 else f"!{total}"
            cell = ws.cell(r, col, val)
            cell.border = THIN
            cell.alignment = CENTER

    auto_width(ws)

    # Sheet 2: 원티드결과
    ws2 = wb.create_sheet("원티드결과")
    h2 = ["이름", "날짜", "사유", "우선순위", "결과", "탈락사유"]
    for c, v in enumerate(h2, 1):
        ws2.cell(1, c, v)
    style_header(ws2, 1, len(h2))

    fulfilled, rejected = 0, 0
    for i, w in enumerate(wanted_results, 2):
        name, day, reason, pri, result, note = w
        ws2.cell(i, 1, name)
        ws2.cell(i, 2, day)
        ws2.cell(i, 3, reason)
        ws2.cell(i, 4, pri)
        ws2.cell(i, 5, result)
        ws2.cell(i, 6, note)
        if result == "탈락":
            rejected += 1
            for c in range(1, 7):
                ws2.cell(i, c).fill = REJECT_FILL
        else:
            fulfilled += 1
    style_range(ws2, 2, len(wanted_results) + 1, 1, len(h2))

    # 요약 행
    sr2 = len(wanted_results) + 3
    ws2.cell(sr2, 1, "총계").font = BOLD
    ws2.cell(sr2, 2, f"반영 {fulfilled}건 / 탈락 {rejected}건")
    ws2.cell(sr2 + 1, 1, "반영률").font = BOLD
    rate = fulfilled / max(1, fulfilled + rejected) * 100
    ws2.cell(sr2 + 1, 2, f"{rate:.1f}%")
    auto_width(ws2)

    path = os.path.join(BASE, "output_schedule.xlsx")
    wb.save(path)
    print(f"Created: {path} (반영 {fulfilled}건, 탈락 {rejected}건, 반영률 {rate:.1f}%)")


# ─── 7. preview HTML 생성 (입력/출력 분리) ───

def write_preview_html(nurses, nights, wanted, sched, wanted_results):
    """Generate a self-contained HTML preview with Input and Output sections."""

    # ── colour constants (same hex as Excel) ──
    COLORS = {
        "D":      ("#7B8FD9", "#FFFFFF"),
        "E":      ("#B87FD8", "#FFFFFF"),
        "N":      ("#1FD9A3", "#FFFFFF"),
        "OFF":    ("#E8A876", "#FFFFFF"),
        "임산":   ("#E8A876", "#FFFFFF"),
        "주휴":   ("#A05858", "#FFFFFF"),
        "생휴":   ("#6B4A6B", "#FFFFFF"),
        "법휴":   ("#F94F5C", "#FFFFFF"),
    }
    RECOVERY_COLOR = ("#E8A876", "#FFFFFF")
    WANTED_COLOR   = ("#FDE68A", "#92400E")
    HEADER_COLOR   = ("#4472C4", "#FFFFFF")

    # ── helpers ──
    def _cell(text, bg=None, fg=None, bold=False, cls="", extra_style=""):
        """Return a <td> tag with optional inline colour."""
        parts = []
        if bg:
            parts.append(f"background:{bg}")
        if fg:
            parts.append(f"color:{fg}")
        if bold:
            parts.append("font-weight:700")
        if extra_style:
            parts.append(extra_style)
        style = f' style="{";".join(parts)}"' if parts else ""
        cls_attr = f' class="{cls}"' if cls else ""
        return f"<td{cls_attr}{style}>{html_escape(str(text))}</td>"

    def _hcell(text, cls="", extra_style=""):
        bg, fg = HEADER_COLOR
        parts = [f"background:{bg}", f"color:{fg}", "font-weight:700"]
        if extra_style:
            parts.append(extra_style)
        style = f' style="{";".join(parts)}"'
        cls_attr = f' class="{cls}"' if cls else ""
        return f"<th{cls_attr}{style}>{html_escape(str(text))}</th>"

    def _shift_cell(code, display=None):
        """Return coloured <td> for a schedule code."""
        if display is None:
            display = code
        if code in COLORS:
            bg, fg = COLORS[code]
            return _cell(display, bg=bg, fg=fg, bold=True)
        return _cell(display)

    # ── reuse same computation as Excel writer ──
    recovery = _compute_recovery(nurses, nights)
    wanted_by = {}
    for w in wanted:
        key = (w[0], w[1])
        if key not in wanted_by:
            wanted_by[key] = (w[2], w[3])

    # Determine medium-border column indices (0-based within the day grid)
    # Input: dividers after col 6 (fixed_count), col 13 (fixed+period), every 7 days
    # Output: divider after col 4 (meta_cols), every 7 days

    # ── build CSS ──
    # sticky columns: first 3 in input (번호, 코드, 이름), first 3 in output
    # We use nth-child selectors scoped per table.
    css = """
* { box-sizing: border-box; margin: 0; padding: 0; }
body { font-family: 'Malgun Gothic', 'Apple SD Gothic Neo', sans-serif;
       font-size: 12px; color: #222; background: #f8f9fa; }
nav { position: sticky; top: 0; z-index: 100; background: #4472C4;
      padding: 6px 16px; display: flex; gap: 24px; align-items: center; }
nav a { color: #fff; text-decoration: none; font-weight: 700; font-size: 14px; }
nav a:hover { text-decoration: underline; }
h2 { margin: 20px 16px 8px; font-size: 16px; }
.wrap { overflow-x: auto; margin: 0 8px 32px; }
table { border-collapse: collapse; white-space: nowrap; }
th, td { border: 1px solid #bbb; padding: 3px 5px; text-align: center;
         min-width: 28px; font-size: 11px; }
th { position: relative; }

/* sticky first 3 columns (번호, 코드, 이름) -- works per table */
td:nth-child(1), th:nth-child(1) { position: sticky; left: 0; z-index: 3; background: #fff; }
td:nth-child(2), th:nth-child(2) { position: sticky; left: 44px; z-index: 3; background: #fff; }
td:nth-child(3), th:nth-child(3) { position: sticky; left: 94px; z-index: 3; background: #fff; min-width: 52px; }
/* header row stickies need higher z */
thead th:nth-child(1), thead th:nth-child(2), thead th:nth-child(3) { z-index: 5; }

.day-col { min-width: 26px; max-width: 32px; padding: 2px 1px; }
.sub-wd { font-size: 9px; color: #666; font-weight: 400; }

/* medium border helper classes */
.bdr { border-right: 2.5px solid #333; }

/* summary rows */
.sum-row td { font-weight: 700; background: #f0f0f0; }

/* print */
@media print {
  nav { display: none; }
  .wrap { overflow: visible; }
  body { font-size: 10px; }
}
"""

    # ── INPUT section ──
    input_fixed_count = 6    # 번호, 코드, 이름, 역할, 성별, N금지
    input_period_count = 7   # 주휴요일, 이전-6 ~ 이전-1
    input_day_start_idx = input_fixed_count + input_period_count  # 0-based col 13

    # Columns that get a medium right border (0-based): col5 (N금지), col12 (이전-1),
    # then every 7 days inside day grid
    input_bdr = {input_fixed_count - 1, input_fixed_count + input_period_count - 1}
    for k in (7, 14, 21, 28):
        input_bdr.add(input_day_start_idx + k - 1)

    def _input_cls(ci):
        cls_parts = []
        if ci >= input_day_start_idx:
            cls_parts.append("day-col")
        if ci in input_bdr:
            cls_parts.append("bdr")
        return " ".join(cls_parts)

    input_headers = ["번호", "코드", "이름", "역할", "성별", "N금지",
                     "주휴요일", "이전-6", "이전-5", "이전-4", "이전-3", "이전-2", "이전-1"]
    input_total_cols = input_fixed_count + input_period_count + DAYS

    # header row 1
    h1_cells = []
    for ci, h in enumerate(input_headers):
        h1_cells.append(_hcell(h, cls=_input_cls(ci)))
    for d in range(1, DAYS + 1):
        ci = input_day_start_idx + d - 1
        h1_cells.append(_hcell(str(d), cls=_input_cls(ci)))

    # header row 2 (weekday sub-headers only for day columns)
    h2_cells = []
    for ci in range(input_day_start_idx):
        h2_cells.append(f'<th class="{_input_cls(ci)}"></th>')
    for d in range(1, DAYS + 1):
        ci = input_day_start_idx + d - 1
        wd = WEEKDAYS[(FEB1_WD + d - 1) % 7]
        h2_cells.append(f'<th class="sub-wd {_input_cls(ci)}">{wd}</th>')

    # data rows
    input_rows = []
    for n in nurses:
        name = n["name"]
        cells = []
        # fixed attrs
        vals = [n["num"], n["code"], name, n["role"], n["gender"], n["no_night"]]
        for ci, v in enumerate(vals):
            cells.append(_cell(str(v if v else ""), cls=_input_cls(ci)))
        # period attrs
        cells.append(_cell(WEEKDAYS[n["juhu_wd"]], cls=_input_cls(input_fixed_count)))
        for pi, shift in enumerate(n["prev_days"]):
            ci = input_fixed_count + 1 + pi
            if shift in COLORS:
                bg, fg = COLORS[shift]
                cells.append(_cell(shift, bg=bg, fg=fg, bold=True, cls=_input_cls(ci)))
            else:
                cells.append(_cell(shift, cls=_input_cls(ci)))
        # day grid
        nurse_nights = set(nights.get(name, []))
        nurse_recovery = recovery.get(name, set())
        for d in range(1, DAYS + 1):
            ci = input_day_start_idx + d - 1
            cls = _input_cls(ci)
            if d in nurse_nights:
                bg, fg = COLORS["N"]
                cells.append(_cell("N", bg=bg, fg=fg, bold=True, cls=cls))
            elif d in nurse_recovery:
                bg, fg = RECOVERY_COLOR
                cells.append(_cell("O", bg=bg, fg=fg, bold=True, cls=cls))
            elif (name, d) in wanted_by:
                bg, fg = WANTED_COLOR
                cells.append(_cell("W", bg=bg, fg=fg, bold=True, cls=cls))
            else:
                cells.append(f'<td class="{cls}"></td>')
        input_rows.append("<tr>" + "".join(cells) + "</tr>")

    # summary rows
    sum_defs = [
        ("N합계",     lambda d: sum(1 for n in nurses if d in set(nights.get(n["name"], [])))),
        ("회복OFF합계", lambda d: sum(1 for n in nurses if d in recovery.get(n["name"], set()))),
        ("원티드합계",  lambda d: sum(1 for n in nurses if (n["name"], d) in wanted_by)),
    ]
    input_sum_rows = []
    for label, fn in sum_defs:
        cells = []
        for ci in range(input_day_start_idx):
            if ci == 2:
                cells.append(_cell(label, bold=True, cls=_input_cls(ci)))
            else:
                cells.append(f'<td class="{_input_cls(ci)}"></td>')
        for d in range(1, DAYS + 1):
            ci = input_day_start_idx + d - 1
            cells.append(_cell(str(fn(d)), bold=True, cls=_input_cls(ci)))
        input_sum_rows.append('<tr class="sum-row">' + "".join(cells) + "</tr>")

    # ── OUTPUT section ──
    out_meta = 4  # 번호, 코드, 이름, 역할
    out_day_start = out_meta  # 0-based col index 4
    out_summary_start = out_meta + DAYS  # col 32
    out_total_cols = out_meta + DAYS + 3  # +총근무, 총OFF, N횟수

    out_bdr = {out_meta - 1}  # divider after 역할
    for k in (7, 14, 21, 28):
        out_bdr.add(out_day_start + k - 1)

    def _out_cls(ci):
        cls_parts = []
        if out_day_start <= ci < out_summary_start:
            cls_parts.append("day-col")
        if ci in out_bdr:
            cls_parts.append("bdr")
        return " ".join(cls_parts)

    # header row 1
    oh1 = []
    out_headers = ["번호", "코드", "이름", "역할"]
    for ci, h in enumerate(out_headers):
        oh1.append(_hcell(h, cls=_out_cls(ci)))
    for d in range(1, DAYS + 1):
        ci = out_day_start + d - 1
        oh1.append(_hcell(str(d), cls=_out_cls(ci)))
    for ci, h in enumerate(["총근무", "총OFF", "N횟수"], out_summary_start):
        oh1.append(_hcell(h, cls=_out_cls(ci)))

    # header row 2 (weekdays)
    oh2 = []
    for ci in range(out_meta):
        oh2.append(f'<th class="{_out_cls(ci)}"></th>')
    for d in range(1, DAYS + 1):
        ci = out_day_start + d - 1
        wd = WEEKDAYS[(FEB1_WD + d - 1) % 7]
        oh2.append(f'<th class="sub-wd {_out_cls(ci)}">{wd}</th>')
    for ci in range(out_summary_start, out_total_cols):
        oh2.append(f'<th class="{_out_cls(ci)}"></th>')

    # data rows
    out_rows = []
    for n in nurses:
        name = n["name"]
        cells = []
        vals = [n["num"], n["code"], name, n["role"]]
        for ci, v in enumerate(vals):
            cells.append(_cell(str(v if v else ""), cls=_out_cls(ci)))
        work, off, nc = 0, 0, 0
        for d in range(DAYS):
            ci = out_day_start + d
            cls = _out_cls(ci)
            code = sched[name][d]
            display = "O" if code in ("OFF", "임산") else code
            if code in COLORS:
                bg, fg = COLORS[code]
                cells.append(_cell(display, bg=bg, fg=fg, bold=True, cls=cls))
            else:
                cells.append(_cell(display, cls=cls))
            if code in ("D", "E", "N", "주휴"):
                work += 1
            else:
                off += 1
            if code == "N":
                nc += 1
        # summary cols
        for ci, v in enumerate([work, off, nc], out_summary_start):
            cells.append(_cell(str(v), bold=True, cls=_out_cls(ci)))
        out_rows.append("<tr>" + "".join(cells) + "</tr>")

    # daily summary rows
    stat_labels = [
        ("D", "D"), ("E", "E"), ("N", "N"), ("O", "OFF"),
        ("주휴", "주휴"), ("생휴", "생휴"), ("법휴", "법휴"),
        ("합계", None), ("상태", None),
    ]
    out_sum_rows = []
    for display_label, internal in stat_labels:
        cells = []
        for ci in range(out_meta):
            if ci == 2:
                cells.append(_cell(display_label, bold=True, cls=_out_cls(ci)))
            else:
                cells.append(f'<td class="{_out_cls(ci)}"></td>')
        for d in range(DAYS):
            ci = out_day_start + d
            cls = _out_cls(ci)
            codes = [sched[nn["name"]][d] for nn in nurses]
            if internal == "OFF":
                val = codes.count("OFF") + codes.count("임산")
            elif internal is not None:
                val = codes.count(internal)
            elif display_label == "합계":
                val = codes.count("D") + codes.count("E") + codes.count("N")
            else:
                total = codes.count("D") + codes.count("E") + codes.count("N")
                val = "OK" if total == 30 else f"!{total}"
            cells.append(_cell(str(val), bold=True, cls=cls))
        # blank summary cols
        for ci in range(out_summary_start, out_total_cols):
            cells.append(f'<td class="{_out_cls(ci)}"></td>')
        out_sum_rows.append('<tr class="sum-row">' + "".join(cells) + "</tr>")

    # ── assemble INPUT HTML ──
    input_html = f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>입력총괄 - Nurse Schedule</title>
<style>
{css}
</style>
</head>
<body>

<nav><span style="color:#fff;font-weight:700;font-size:14px;">입력총괄 (Input)</span></nav>

<h2>입력총괄</h2>
<div class="wrap">
<table>
<thead>
  <tr>{"".join(h1_cells)}</tr>
  <tr>{"".join(h2_cells)}</tr>
</thead>
<tbody>
{"".join(input_rows)}
</tbody>
<tfoot>
{"".join(input_sum_rows)}
</tfoot>
</table>
</div>

</body>
</html>
"""

    # ── assemble OUTPUT HTML ──
    output_html = f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>번표 - Nurse Schedule</title>
<style>
{css}
</style>
</head>
<body>

<nav><span style="color:#fff;font-weight:700;font-size:14px;">번표 (Output)</span></nav>

<h2>번표</h2>
<div class="wrap">
<table>
<thead>
  <tr>{"".join(oh1)}</tr>
  <tr>{"".join(oh2)}</tr>
</thead>
<tbody>
{"".join(out_rows)}
</tbody>
<tfoot>
{"".join(out_sum_rows)}
</tfoot>
</table>
</div>

</body>
</html>
"""

    input_path = os.path.join(BASE, "preview_input.html")
    with open(input_path, "w", encoding="utf-8") as f:
        f.write(input_html)
    print(f"Created: {input_path}")

    output_path = os.path.join(BASE, "preview_output.html")
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(output_html)
    print(f"Created: {output_path}")

    return input_path, output_path


# ─── main ───

if __name__ == "__main__":
    print("Loading 1월 번표...")
    nurses = load_jan()
    print(f"  {len(nurses)}명 추출")

    print("Loading 나이트 표준...")
    jan_nights = load_night_std()

    print("Generating 2월 고정나이트...")
    feb_nights = make_feb_nights(nurses, jan_nights)
    n_per_day = [sum(1 for ns in feb_nights.values() if d in ns) for d in range(1, DAYS + 1)]
    print(f"  일별 N: {n_per_day}")

    print("Generating 원티드...")
    wanted = make_wanted(nurses)
    print(f"  {len(wanted)}건")

    print("Generating 번표...")
    sched, wanted_results = make_schedule(nurses, feb_nights, wanted)

    print("Writing input.xlsx...")
    write_input(nurses, feb_nights, wanted)

    print("Writing output_schedule.xlsx...")
    write_output(nurses, sched, wanted_results)

    print("Writing preview HTML...")
    input_path, output_path = write_preview_html(nurses, feb_nights, wanted, sched, wanted_results)

    # WSL: Windows 경로로 변환 후 브라우저 오픈 (입력총괄)
    abs_path = os.path.abspath(input_path)
    if "/mnt/c/" in abs_path:
        win_path = abs_path.replace("/mnt/c/", "C:\\\\").replace("/", "\\\\")
        os.system(f'cmd.exe /c start "" "{win_path}"')
    else:
        webbrowser.open(f"file://{abs_path}")

    print("\nDone.")
