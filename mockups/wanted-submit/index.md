# wanted-submit (원티드 제출)

간호사가 월별 OFF 희망일을 선택하고 사유를 등록하는 시스템.

## 화면 구성

| Screen | 파일 | 설명 |
|--------|------|------|
| 1 | `screen1-empty-calendar.html` | **빈 캘린더** - 초기 상태. 간호사 선택, 인포박스, 나이트 교환 버튼, 캘린더. |
| 2 | `screen2-bottomsheet-new.html` | **사유 선택 바텀시트 (신규)** - 빈 날짜 탭 시 올라옴. 9개 사유 중 선택 후 "확인". |
| 3 | `screen3-register-alert.html` | **등록 확인 알럿** - "원티드가 등록되었습니다" + 등록 내용 요약. |
| 4 | `screen4-filled-calendar.html` | **선택된 캘린더** - OFF가 등록된 상태. 하단 목록에서 수정/삭제 가능. |
| 5 | `screen5-bottomsheet-edit.html` | **사유 수정 바텀시트** - 기존 등록 항목의 사유를 변경. "취소" / "수정하기". |
| 6 | `screen6-edit-alert.html` | **수정 확인 알럿** - "원티드가 수정되었습니다" + 수정 내용 요약. |
| 7 | `screen7-delete-confirm.html` | **삭제 확인 다이얼로그** - "정말 삭제하시겠습니까?" + 취소/삭제 버튼. |
| 8 | `screen8-delete-done.html` | **삭제 완료 알럿** - "삭제가 완료되었습니다" + 삭제 내용 요약. |
| 9 | `screen9-night-exchange.html` | **나이트 교환 바텀시트** - 빠지는N/새N/교환상대 선택. "취소" / "등록". |
| 10 | `screen10-night-exchange-done.html` | **교환 완료 알럿** - "나이트 교환이 등록되었습니다" + 교환 내용 요약. |

## 사용자 흐름

```
Screen 1 (빈 캘린더)
  │
  ├─ 빈 날짜 탭 ──→ Screen 2 (신규 바텀시트)
  │                    │
  │                    ├─ "확인" ──→ Screen 3 (등록 알럿) ──→ Screen 4 (선택된 캘린더)
  │                    └─ "취소" ──→ Screen 1
  │
  ├─ "나이트 교환했어요" 버튼 ──→ Screen 9 (나이트 교환 바텀시트)
  │                                │
  │                                ├─ "등록" ──→ Screen 10 (교환 완료 알럿) ──→ Screen 1 (캘린더 갱신)
  │                                └─ "취소" ──→ Screen 1
  │
Screen 4 (선택된 캘린더)
  │
  ├─ 빈 날짜 탭 ──→ Screen 2 (신규 바텀시트) ──→ Screen 3 ──→ Screen 4
  │
  ├─ OFF 셀 탭 또는 수정 아이콘 ──→ Screen 5 (수정 바텀시트)
  │                                    │
  │                                    ├─ "수정하기" ──→ Screen 6 (수정 알럿) ──→ Screen 4 (반영)
  │                                    └─ "취소" ──→ Screen 4
  │
  ├─ 삭제(X) 아이콘 ──→ Screen 7 (삭제 확인)
  │                       │
  │                       ├─ "삭제" ──→ Screen 8 (삭제 완료) ──→ Screen 4 (또는 전부 삭제 시 Screen 1)
  │                       └─ "취소" ──→ Screen 4
  │
  └─ "나이트 교환했어요" 버튼 ──→ Screen 9 ──→ Screen 10 ──→ Screen 4
```

## 디자인 시스템

- Primary: `#137fec`
- Font: Inter + Noto Sans KR
- Width: 390px
- 캘린더 잠김 셀: `bg-gray-100 opacity-70` — N(고정나이트), 주(주휴)
- OFF 선택 셀: `bg-primary/10 border-2 border-primary/30`
- 바텀시트: `rounded-t-[20px]`, dark overlay `bg-black/40`
- 알럿 다이얼로그: `rounded-2xl`, center overlay, max-w-[300px]
- 사유 9개: 공가, 경가, 생휴, 수면OFF, 특휴, 여행, 연차, 개인일정, 기타
