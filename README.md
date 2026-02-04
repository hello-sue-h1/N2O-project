# 간호사 번표 자동 생성 시스템

병동 간호사 근무표(번표) 자동 생성을 위한 프로토타입 프로젝트

## 미완성 종결 버전

폐쇄망 환경에서 핵심 `Engine` 파트까지 완벽하게 동작하는 형태로 만들기 위해 시도하였으나 실패하여 `Prototype Mockup` 버전과 `Engine`을 따로 제출합니다. (프로젝트에 포함된 데이터는 모두 가명으로 비식별화 처리되었습니다.)

## 기술 스택

- **Frontend**: HTML, Tailwind CSS, Vanilla JS
- **오프라인 지원**: 로컬 CSS/폰트 번들링

- **Backend 및 구현하지 못해 포함하지 못한 것**: Python (OR-Tools, openpyxl), NextJS, NodeJS, MongoDB, PostgreSQL, Docker

## 실행 방법

`index.html`을 브라우저에서 열면 됩니다.

```
인터넷 연결 불필요 (오프라인 동작)
```

## 프로젝트 구조

```
├── index.html                 # 메인 페이지
├── mockups/
│   ├── wanted-submit/         # 원티드(희망근무) 제출 화면
│   │   └── proto.html
│   └── period-manage/         # 주기 관리 & 번표 생성 화면
│       └── proto.html
├── engine/                    # 스케줄링 엔진 (Python)
├── data/                      # 샘플 데이터 (Excel)
├── document/                  # 알고리즘 및 규칙 문서
└── assets/                    # 로컬 CSS/폰트
```

## 주요 화면

| 화면     | 파일                                 | 설명             |
| ------ | ---------------------------------- | -------------- |
| 홈      | `index.html`                       | 메인 진입점         |
| 원티드 제출 | `mockups/wanted-submit/proto.html` | 간호사가 희망 근무일 제출 |
| 주기 관리  | `mockups/period-manage/proto.html` | 관리자가 번표 생성     |
