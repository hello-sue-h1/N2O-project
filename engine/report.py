"""검증 레포트 생성."""

from __future__ import annotations

from collections import Counter

from .models import Schedule, ShiftCode, Violation


def generate_report(
    sched: Schedule,
    violations: list[Violation],
) -> str:
    """텍스트 검증 레포트 생성."""
    lines: list[str] = []
    active = sched.active_nurses()
    days = sched.days

    lines.append("=" * 60)
    lines.append("번표 검증 레포트")
    lines.append("=" * 60)
    lines.append("")

    # 기본 정보
    lines.append(f"간호사 수: {len(active)}")
    lines.append(f"주기 일수: {days}")
    if sched.start_date:
        lines.append(f"시작일: {sched.start_date}")
    lines.append("")

    # 위반 요약
    hc = [v for v in violations if v.severity == "HC"]
    sc = [v for v in violations if v.severity == "SC"]
    lines.append(f"HC 위반: {len(hc)}건")
    lines.append(f"SC 위반: {len(sc)}건")
    lines.append("")

    # 규칙별 집계
    rule_counts = Counter(v.rule for v in violations)
    lines.append("규칙별 위반 건수:")
    for rule, cnt in sorted(rule_counts.items()):
        status = "PASS" if cnt == 0 else f"FAIL ({cnt}건)"
        lines.append(f"  {rule:8s}: {status}")
    lines.append("")

    # HC PASS 목록
    all_rules = ["HC-1a", "HC-1b", "HC-2", "HC-3a", "HC-3b", "HC-3c",
                  "HC-4a", "HC-4b", "HC-5", "HC-6", "HC-7a", "HC-7b",
                  "HC-7c", "HC-8a", "HC-8b", "HC-8c", "SC-2"]
    lines.append("전체 규칙 판정:")
    for rule in all_rules:
        cnt = rule_counts.get(rule, 0)
        mark = "PASS" if cnt == 0 else f"FAIL ({cnt}건)"
        lines.append(f"  {rule:8s}: {mark}")
    lines.append("")

    # 일별 인원 통계
    lines.append("일별 근무 인원:")
    lines.append(f"  {'Day':>4s}  {'D':>3s}  {'E':>3s}  {'N':>3s}  {'OFF':>4s}  {'주':>3s}  {'합계':>4s}  상태")
    for d in range(1, days + 1):
        dc = sum(1 for n in active if sched.get(n.id, d) in (ShiftCode.D, ShiftCode.D1))
        ec = sum(1 for n in active if sched.get(n.id, d) in (ShiftCode.E, ShiftCode.E1))
        nc = sum(1 for n in active if sched.get(n.id, d) in (ShiftCode.N, ShiftCode.N1))
        oc = sum(1 for n in active if sched.get(n.id, d) is not None and sched.get(n.id, d).is_off)
        jc = sum(1 for n in active if sched.get(n.id, d) == ShiftCode.JUHU)
        total = dc + ec + nc
        status = "OK" if total == 30 else f"!{total}"
        lines.append(f"  {d:4d}  {dc:3d}  {ec:3d}  {nc:3d}  {oc:4d}  {jc:3d}  {total:4d}  {status}")
    lines.append("")

    # 간호사별 근무 통계
    lines.append("간호사별 근무 통계:")
    lines.append(f"  {'ID':>3s}  {'이름':6s}  {'역할':6s}  {'총근무':>4s}  {'총OFF':>4s}  {'N':>3s}  {'주':>3s}")
    works = []
    for n in active:
        work = sched.nurse_total_work(n.id)
        off = sched.nurse_total_off(n.id)
        nc = sum(1 for d in range(1, days + 1)
                 if sched.get(n.id, d) is not None and sched.get(n.id, d).is_night_shift)
        jc = sum(1 for d in range(1, days + 1)
                 if sched.get(n.id, d) == ShiftCode.JUHU)
        works.append(work)
        lines.append(f"  {n.id:3d}  {n.name:6s}  {n.role.value:6s}  {work:4d}  {off:4d}  {nc:3d}  {jc:3d}")

    lines.append("")
    lines.append(f"총근무 범위: {min(works)}~{max(works)} (편차 {max(works)-min(works)}일)")
    lines.append(f"SC-2 기준: {'PASS' if max(works)-min(works) <= 3 else 'FAIL'} (허용 3일)")
    lines.append("")

    # 위반 상세
    if violations:
        lines.append("위반 상세:")
        for v in violations:
            lines.append(f"  [{v.severity}] {v.rule}: {v.detail}")
    else:
        lines.append("위반 없음 -- 완벽한 번표입니다!")

    lines.append("")
    lines.append("=" * 60)
    return "\n".join(lines)
