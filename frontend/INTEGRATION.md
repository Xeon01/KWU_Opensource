# N-Trip 프론트엔드 연동 가이드

이 프로젝트는 **하나의 React SPA**를 모든 팀원이 공유합니다. 각 기능의 담당자는
자신의 `features/` 컴포넌트와 서비스 코드를 작성한 후, 장현규가 관리하는 공통
레이아웃에 연결합니다.

## 1. 저장소 구조

```text
frontend/
├── index.html
├── package.json
├── vite.config.js
├── .env.example
├── src/
│   ├── main.jsx                      # Router / Provider
│   ├── App.jsx                       # 전체 라우트 정의
│   ├── styles.css                    # 공통 스타일 · 반응형
│   ├── routes/paths.js               # URL 경로 함수
│   ├── components/ui/                 # 공통 UI 컴포넌트
│   ├── components/layout/             # 공통 네비게이션 / 레이아웃
│   ├── contexts/DemoContext.jsx      # *실제 인증이 아닌* 데모 모드
│   ├── features/auth/                 # 로그인 / 회원가입 UI
│   ├── features/dashboard/            # 대시보드
│   ├── pages/                         # 404 및 임시 연결 화면
│   ├── data/demo.js                   # 샘플 여행 데이터
│   ├── services/                      # API 호출 경계
│   └── utils/                         # 공통 유틸
└── tests/                             # Node.js 유닛 테스트
```

## 2. 기능 담당자별 연결 지점

| 기능 | 담당 | URL | 예시 컴포넌트 위치 |
|---|---|---|---|
| 여행 목록 및 생성 | 송유홍 | `/trips` | `features/trips/MyTripsPage.jsx` (참여 목록 연결, 생성 대기) |
| 여행 상세/참가자 | 송유홍 | `/trips/:tripId` | `features/trips/TripDetailPage.jsx` |
| 일정/캘린더 | 송유홍 | `/trips/:tripId/schedule` | `features/schedule/SchedulePage.jsx` (일정 API 연결) |
| 지도/장소 | 최필립 | `/trips/:tripId/places` | `features/places/PlacesPage.jsx` |
| 지출 관리 | 양윤정 | `/trips/:tripId/expenses` | `features/expenses/ExpensesPage.jsx` |
| 자동 정산 | 양윤정 | `/trips/:tripId/settlement` | `features/settlement/SettlementPage.jsx` |
| 지출 통계 | 진미주 | `/trips/:tripId/statistics` | `features/statistics/StatisticsPage.jsx` |

링크는 `src/routes/paths.js`로 생성합니다. 로그인 계정은 세션이 확인된 뒤 `GET /api/trips`에서 자신이 참가하는 여행의 ID를 받습니다. 숫자 ID는 기존 DB 여행과 연결됩니다. `demo-jeju`는 로컬 시연용 별칭입니다.

## 3. 공통 컴포넌트 사용

```jsx
import Button from './components/ui/Button.jsx';
import Card from './components/ui/Card.jsx';

export default function Example() {
  return (
    <Card>
      <h2>여행 기능</h2>
      <Button to="/trips">내 여행으로</Button>
    </Card>
  );
}
```

공통 UI: `Button`, `Input`, `Card`, `Badge`, `EmptyState`, `PageHeader`.
기본 디자인 토큰은 `src/styles.css`의 `:root`에 정의되어 있습니다. 공통
`btn`, `card` 같은 클래스 이름을 재정의하지 말고 기능별 prefix를 붙이세요.

## 4. API 연결 시 반드시 합의할 사항

현재 계정 인증은 `src/services/authService.js`와 서버 측 세션을 사용합니다. `GET /api/trips`는 본인이 참가하는 여행만 `{ "trips": [{ "trip_id": 123, "trip_name": "여행", "settlement_currency": "KRW" }] }` 형태로 반환합니다. 데모 모드와 DB 로그인은 독립적입니다.

일정 접근 권한은 서버가 확인합니다. `scheduleService.js`에서 서버 일정 분류, 월별 캘린더와 등록·수정·삭제 경로를 사용합니다. 시간은 일정 API가 제공하는 여행 현지 날짜·시간 값으로 표시합니다.

신규 여행 생성·초대, 실제 계정의 지출·정산 및 통계는 담당자와 JSON 구조 및 권한 계약을 먼저 합의합니다. 설정은 [로컬 실행 안내](../README-LOCAL-SETUP.md)를 참고하세요.

## 5. PR / 코드 리뷰 기준

1. `feature/기능명` 브랜치에서 기능을 개발합니다.
2. 공통 레이아웃·라우터·전역 CSS를 대규모로 수정할 경우 장현규에게 먼저 알립니다.
3. 기능별 PR을 작게 만듭니다. 백엔드가 없다면 mock과 TODO를 명확히 표시합니다.
4. `cd frontend && npm test && npm run build`가 통과해야 합니다.
5. 최소 한 명이 리뷰한 후 `main`에 병합합니다.
6. 페이지가 모바일/태블릿/PC에서 깨지지 않는지 확인합니다.

## 6. 연결 대기

- 실제 여행 생성과 참가자 초대·상세
- 지도·날씨 화면과 API
- 데모를 넘어선 실계정 지출, 정산 결과와 통계
- 최종 통합 PR 팀 리뷰
