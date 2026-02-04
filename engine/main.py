"""CLI 엔트리포인트.

Usage:
    python -m engine.main \
        --feb "reference/data/2월 번표_named.xlsx" \
        --night "reference/data/나이트 표준.xlsx" \
        --jan "reference/data/1월 번표.xlsx" \
        --output "output/3월_번표.xlsx" \
        --report "output/3월_검증.txt" \
        --solver cpsat
"""

from __future__ import annotations

import argparse
import os
import sys

from .config import MAR_START
from .encoder import (
    apply_prev_boundaries,
    extract_all_prev_boundaries,
    validate_prev_boundary,
)
from .phase0 import build_skeleton
from .phase1 import filter_wanted_by_capacity, infer_wanted, load_wanted_dummy
from .phase3 import validate_and_retry
from .phase_minus1 import compute_new_weekly_off, rotate_night_standard
from .reader import load_all
from .report import generate_report
from .rules import summarize_violations
from .writer import write_schedule


def main() -> None:
    parser = argparse.ArgumentParser(description="번표 생성 엔진 v2 (CP-SAT)")
    parser.add_argument("--feb", required=True, help="2월 번표 Excel 경로")
    parser.add_argument("--night", required=True, help="나이트 표준 Excel 경로")
    parser.add_argument("--jan", required=True, help="1월 번표 Excel 경로 (이름 매핑용)")
    parser.add_argument("--output", default="output/3월_번표.xlsx", help="출력 Excel 경로")
    parser.add_argument("--report", default="output/3월_검증.txt", help="검증 레포트 경로")
    parser.add_argument("--retries", type=int, default=5, help="재시도 횟수 (cpsat은 1~3이면 충분)")
    parser.add_argument("--solver", choices=["cpsat", "greedy"], default="cpsat",
                        help="solver 선택 (기본: cpsat)")
    parser.add_argument("--wanted", action="store_true", help="더미 원티드 생성 (테스트용)")
    parser.add_argument("--infer-wanted", action="store_true",
                        help="이전 번표에서 원티드 패턴 자동 추론")
    parser.add_argument("--validate-boundary", action="store_true",
                        help="prev_6_days 경계 검증 출력")
    parser.add_argument("--quiet", action="store_true", help="상세 출력 억제")
    args = parser.parse_args()

    verbose = not args.quiet

    # ── 데이터 로드 ──
    if verbose:
        print("데이터 로드 중...")
    nurses, feb_sched, night_pats = load_all(args.feb, args.night, args.jan)
    if verbose:
        print(f"  간호사: {len(nurses)}명")
        print(f"  나이트 표준: {len(night_pats)}명")

    # ── prev_6_days 경계 검증 ──
    if args.validate_boundary:
        if verbose:
            print("\nprev_6_days 경계 검증...")
        boundaries = extract_all_prev_boundaries(feb_sched, nurses)
        apply_prev_boundaries(nurses, boundaries)
        all_warnings: list[str] = []
        for n in nurses:
            if n.absent:
                continue
            ws = validate_prev_boundary(n, feb_sched)
            all_warnings.extend(ws)
        if all_warnings:
            for w in all_warnings:
                print(f"  ⚠ {w}")
        elif verbose:
            active_cnt = sum(1 for n in nurses if not n.absent)
            print(f"  {active_cnt}명 전원 이상 없음")

    # ── Phase -1: N표준 회전 ──
    if verbose:
        print("\nPhase -1: N표준 회전...")

    # 주휴요일 1일 전진 (3월용)
    for n in nurses:
        n.weekly_off_day = compute_new_weekly_off(n.weekly_off_day)

    mar_nights = rotate_night_standard(night_pats, nurses, target_days=28)
    for n in nurses:
        n.fixed_night = mar_nights.get(n.name, [])

    if verbose:
        n_per_day = [sum(1 for ns in mar_nights.values() if d in ns) for d in range(1, 29)]
        all_ten = all(c == 10 for c in n_per_day)
        print(f"  일별 N=10: {'OK' if all_ten else 'FAIL ' + str(n_per_day)}")

    # ── Phase 0: 뼈대 ──
    if verbose:
        print("\nPhase 0: 뼈대 생성...")
    skeleton = build_skeleton(nurses, days=28, start_date=MAR_START)
    if verbose:
        assigned = sum(1 for n in nurses for d in range(1, 29) if not skeleton.is_empty(n.id, d))
        print(f"  스켈레톤 셀: {assigned}/{len(nurses)*28}")

    # ── Phase 1: 원티드 (옵션) ──
    wanted = None
    if args.infer_wanted:
        if verbose:
            print("\nPhase 1: 원티드 추론 (이전 번표 패턴)...")
        raw_wanted = infer_wanted(feb_sched, nurses, target_days=28,
                                  target_start=MAR_START)
        wanted = filter_wanted_by_capacity(raw_wanted, skeleton)
        if verbose:
            print(f"  추론된 원티드: {len(raw_wanted)}건 → 필터링 후: {len(wanted)}건")
    elif args.wanted:
        if verbose:
            print("\nPhase 1: 원티드 생성 (더미)...")
        raw_wanted = load_wanted_dummy(nurses, days=28)
        wanted = filter_wanted_by_capacity(raw_wanted, skeleton)
        if verbose:
            print(f"  원티드 요청: {len(raw_wanted)}건 → 필터링 후: {len(wanted)}건")

    # ── Phase 2+3: D/E 채우기 + 검증 ──
    if verbose:
        solver_name = "CP-SAT" if args.solver == "cpsat" else "Greedy"
        print(f"\nPhase 2+3: D/E 배정 ({solver_name}) + 검증 (최대 {args.retries}회)...")
    best, violations = validate_and_retry(
        skeleton, max_retries=args.retries, verbose=verbose,
        solver=args.solver, wanted=wanted,
    )

    # ── 결과 요약 ──
    hc = [v for v in violations if v.severity == "HC"]
    sc = [v for v in violations if v.severity == "SC"]
    info = [v for v in violations if v.severity == "INFO"]
    hc_sc = [v for v in violations if v.severity in ("HC", "SC")]
    summary = summarize_violations(hc_sc)

    print(f"\n{'='*50}")
    print(f"결과: HC={len(hc)}건, SC={len(sc)}건")
    for rule, cnt in sorted(summary.items()):
        print(f"  {rule}: {cnt}건")
    if info:
        print(f"참고: 월경계 상속 {len(info)}건 (개선 불가)")
    print(f"{'='*50}")

    # ── 출력 ──
    os.makedirs(os.path.dirname(args.output) or ".", exist_ok=True)
    write_schedule(best, args.output, violations)
    print(f"\n번표 저장: {args.output}")

    report_text = generate_report(best, violations)
    os.makedirs(os.path.dirname(args.report) or ".", exist_ok=True)
    with open(args.report, "w", encoding="utf-8") as f:
        f.write(report_text)
    print(f"검증 레포트: {args.report}")


if __name__ == "__main__":
    main()
