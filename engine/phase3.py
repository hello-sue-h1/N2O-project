"""Phase 3: HC 전수 검증 + 재시도.

CP-SAT solver 사용 시 한 번으로 충분하지만,
greedy fallback 시 여러 시드로 재시도.
"""

from __future__ import annotations

import copy

from .models import Schedule, Violation, Wanted
from .rules import validate_all, summarize_violations


def validate_and_retry(
    skeleton: Schedule,
    max_retries: int = 10,
    verbose: bool = True,
    solver: str = "cpsat",
    wanted: list[Wanted] | None = None,
) -> tuple[Schedule, list[Violation]]:
    """Phase 3: 전수 검증 + 재시도.

    Args:
        skeleton: Phase 0 완료된 스케줄 (뼈대만, D/E 미배정)
        max_retries: 최대 재시도 횟수
        verbose: 진행 상황 출력
        solver: "cpsat" 또는 "greedy"
        wanted: 원티드 목록 (Phase 1)

    Returns:
        (best_schedule, violations)
    """
    if solver == "cpsat":
        return _solve_cpsat(skeleton, max_retries, verbose, wanted)
    elif solver == "greedy":
        return _solve_greedy(skeleton, max_retries, verbose)
    else:
        raise ValueError(f"Unknown solver: {solver}")


def _solve_cpsat(
    skeleton: Schedule,
    max_retries: int,
    verbose: bool,
    wanted: list[Wanted] | None,
) -> tuple[Schedule, list[Violation]]:
    """CP-SAT solver로 풀기. 실패 시 다른 seed로 재시도."""
    from .phase2 import fill_de

    best_sched: Schedule | None = None
    best_violations: list[Violation] = []
    best_hc_count = float("inf")

    for attempt in range(max_retries):
        trial = _copy_schedule(skeleton)
        seed = 42 + attempt * 13

        success = fill_de(trial, seed=seed, wanted=wanted)

        if not success:
            if verbose:
                print(f"  Attempt {attempt + 1}: CP-SAT INFEASIBLE (seed={seed})")
            continue

        violations = validate_all(trial)
        hc_violations = [v for v in violations if v.severity == "HC"]
        hc_count = len(hc_violations)

        if verbose:
            sc_count = sum(1 for v in violations if v.severity == "SC")
            hc_sc = [v for v in violations if v.severity in ("HC", "SC")]
            summary = summarize_violations(hc_sc)
            print(f"  Attempt {attempt + 1}: HC={hc_count}, SC={sc_count} | {summary}")

        if hc_count == 0:
            if verbose:
                print(f"  HC 위반 0건 달성!")
            return trial, violations

        if hc_count < best_hc_count:
            best_hc_count = hc_count
            best_sched = trial
            best_violations = violations

    if best_sched is None:
        # CP-SAT 실패 → greedy fallback
        if verbose:
            print("  CP-SAT 실패 → greedy fallback...")
        return _solve_greedy(skeleton, max_retries, verbose)

    if verbose:
        print(f"  최선: HC={best_hc_count}건 ({max_retries}회 시도)")

    return best_sched, best_violations


def _solve_greedy(
    skeleton: Schedule,
    max_retries: int,
    verbose: bool,
) -> tuple[Schedule, list[Violation]]:
    """Greedy solver (v1 fallback)."""
    from .phase2_greedy import fill_de

    best_sched: Schedule | None = None
    best_violations: list[Violation] = []
    best_hc_count = float("inf")

    for attempt in range(max_retries):
        trial = _copy_schedule(skeleton)
        seed = 42 + attempt * 13
        fill_de(trial, seed=seed)

        violations = validate_all(trial)
        hc_violations = [v for v in violations if v.severity == "HC"]
        hc_count = len(hc_violations)

        if verbose:
            sc_count = sum(1 for v in violations if v.severity == "SC")
            hc_sc = [v for v in violations if v.severity in ("HC", "SC")]
            summary = summarize_violations(hc_sc)
            print(f"  [greedy] Attempt {attempt + 1}: HC={hc_count}, SC={sc_count} | {summary}")

        if hc_count == 0:
            if verbose:
                print(f"  HC 위반 0건 달성!")
            return trial, violations

        if hc_count < best_hc_count:
            best_hc_count = hc_count
            best_sched = trial
            best_violations = violations

    if verbose:
        print(f"  최선: HC={best_hc_count}건 ({max_retries}회 시도)")

    return best_sched, best_violations  # type: ignore


def _copy_schedule(sched: Schedule) -> Schedule:
    """Schedule 딥 카피 (nurses는 참조 공유, grid만 복사)."""
    new_grid = dict(sched.grid)
    new_sched = Schedule(
        nurses=sched.nurses,
        days=sched.days,
        grid=new_grid,
        start_date=sched.start_date,
    )
    return new_sched
