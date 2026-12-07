본 프로젝트는 건국대학교 컴퓨터공학부 졸업프로젝트1 결과물임

# FocusLens

FocusLens는 사용자의 집중 세션과 집중도 데이터를 기록·분석하고, 리포트·소셜·그룹 관리 기능을 제공하는 프로젝트다. 프런트엔드, AI, 백엔드를 하나의 저장소에서 관리하는 모노레포 구조를 사용한다.

## 로컬에서 실행

Node.js 22.x(22.13 이상), Docker Desktop, Python 3.11을 준비한다. Windows x64에서는 x64 Python과 Docker의 Linux 컨테이너를 사용한다. VS Code로 `focusLens` 폴더를 열고 **터미널 → 새 터미널**에서 실행한다.

```sh
npm start
```

실행기가 웹·백엔드·로컬 AI를 준비한다. 첫 실행은 필요한 의존성을 설치하므로 시간이 걸릴 수 있다. 준비 완료 안내가 나오면 [로그인 화면](http://localhost:5173/login)을 열고 **학습 세션 → 세션 시작**으로 카메라 측정을 시작한다. 세션을 마친 뒤 같은 터미널에서 `Ctrl+C`를 누르면 이번에 시작한 서비스를 종료한다. 계정과 학습 기록은 다음 실행에도 유지된다. [Windows 검증 순서와 카메라 사용법](docs/frontend-handoff.md#51-windows-x64에서-통합-실행-확인)

## 프로젝트 진행 현황

| 영역 | 상태 | 확인한 내용 |
| --- | --- | --- |
| 백엔드 | Phase 1~4 완료 | API 38개를 OpenAPI 명세와 대조했다. 로그 v2의 중복 저장 방지, Refresh Token 갱신, 장기 리포트 집계와 보안·성능을 검증했다. |
| 로컬 실행 | LBE-1~5 완료 | 재시작 후 계정·학습 기록 보존, 백업 복원, DB·Redis 연결 복구를 확인했다. |
| 카메라 AI | AI-1~3 완료 | 시선·눈 감김·고개 자세를 1분 단위로 집계한다. 연결이 끊겨도 로컬 큐에 기록이 남고, 복구 후 원래 측정 시각으로 저장된다. |
| 프런트엔드 | FE-1~4 완료 | 로그인·세션·리포트·소셜·그룹을 포함한 11개 화면을 실제 API에 연결해 검증했다. 세션 화면에서 카메라로 2분간 측정한 점수가 종료 리포트와 일치했다. |
| macOS 시연 | 시연-1~4 완료 | `npm start`로 웹·백엔드·AI를 함께 기동했다. 웹캠 실측 리허설을 마치고 촬영용 로그인 화면을 열었다. |
| Windows x64 | 자동 검증 통과 · 웹캠 실측 대기 | 실행기를 두 차례 기동·종료했다. 고정 입력 70점과 0점이 전송 복구 후 각각 한 번씩 저장됐고, 리포트 평균은 35점이었다. |

다음 단계는 Windows PC에서의 웹캠 실측이다. 장치 선택과 보정, 2분 측정, 종료 시 카메라 해제, 재실행 후 리포트 조회와 새 세션 시작을 확인한다. [Windows 웹캠 실측 절차](docs/frontend-handoff.md#51-windows-x64에서-통합-실행-확인)

Phase 5의 클라우드 배포·운영은 이번 로컬 프로젝트 범위 밖이다. [마일스톤별 완료 기준과 검증 기록](docs/backend-plan.md#1-마일스톤)

## 전체 프로젝트 아키텍처

### 런타임 구성

```mermaid
flowchart LR
    U[사용자] --> FE["Frontend<br/>React · Vite"]
    FE -->|HTTP · JSON · JWT| API["Backend API<br/>Node.js · Express"]
    FE -->|세션 제어| AI["로컬 AI<br/>카메라 측정 · 1분 집계"]
    AI -->|집중도 로그| API

    API --> ORM[Prisma ORM]
    ORM -->|읽기 · 쓰기| TABLES
    ORM -->|집계 조회| VIEW
    subgraph DB[PostgreSQL]
        TABLES[(기본 테이블)] --> VIEW["통계 View<br/>리포트 · 랭킹 · 그룹 집계"]
    end
    API --> CACHE[("Redis<br/>토큰 블랙리스트")]
    SPEC["OpenAPI<br/>docs/swagger.yaml"] --> SWAGGER[Swagger UI]
    API -->|제공| SWAGGER
```

백엔드는 Phase 1~4를 완료했다. 클라이언트는 JWT 기반 HTTP API를 통해 데이터에 접근한다. 카메라 측정 로그는 백엔드에 저장되고, 프런트엔드는 세션 리포트와 주간·월간 집중도를 조회한다. 평균 집중도, 학습 시간, 반응 수, 랭킹과 같은 파생 값은 PostgreSQL View에서 계산한다.

### 저장소 구조

```text
focusLens/
├── frontend/                        # React·Vite 프런트엔드
├── ai/                              # 웹캠 특징 추출과 점수 계산
├── backend/                         # Express API 애플리케이션
│   ├── app.js                       # 미들웨어, 라우터, Health Check, Swagger UI
│   ├── server.js                    # HTTP 서버 진입점
│   ├── Dockerfile
│   ├── package.json                 # 백엔드 런타임·Prisma 의존성
│   └── src/
│       ├── routes/                  # API 경로·입력 검증·JWT 적용
│       ├── controllers/             # 도메인별 요청 처리와 비즈니스 로직
│       ├── middleware/              # 인증, 검증 결과, 전역 오류 처리
│       ├── models/prismaClient.js   # Prisma Client 싱글턴
│       ├── services/redis.js        # 토큰 블랙리스트와 Redis 연결
│       └── utils/focusScore.js      # 집중도 계산·평균·상태 판정
├── prisma/
│   ├── schema.prisma                # 도메인 16개와 Roll-up 3개 모델
│   ├── migrations/                  # DB 스키마·제약·View 마이그레이션
│   ├── views.sql                    # 통계 View 재적용 스크립트
│   └── seed.js                      # 개발용 시드 데이터
├── src/                             # Jest 테스트
│   ├── controllers/                 # 컨트롤러 단위 테스트
│   └── utils/                       # 실제 백엔드 유틸 단위 테스트
├── docs/                            # 기획, ERD, API, 보안, 운영 문서
│   └── swagger.yaml                 # Swagger UI가 사용하는 OpenAPI 단일 원본
├── .agents/                         # 개발 에이전트용 규칙과 워크플로
├── AGENTS.md                        # 프로젝트 공통 개발 규칙
├── docker-compose.yml               # API·PostgreSQL·Redis 실행 구성
├── package.json                     # 테스트와 DB 작업용 루트 명령
└── README.md
```

백엔드 요청은 `route → middleware → controller → Prisma/Redis` 순서로 처리된다. `prisma/`는 백엔드와 분리된 공용 데이터 계층이며 스키마, 마이그레이션, 통계 View, 개발용 시드를 관리한다. 루트 `src/`는 애플리케이션 소스가 아니라 백엔드 Jest 테스트 모음이다.

## API 문서

- Swagger UI: `http://localhost:3000/api-docs/`
- OpenAPI JSON: `http://localhost:3000/api-docs/openapi.json`
- Health check: `http://localhost:3000/health`

Swagger UI의 `Authorize` 버튼에 로그인 응답의 `access_token`을 입력하면 보호된 API를 브라우저에서 직접 호출할 수 있다.
