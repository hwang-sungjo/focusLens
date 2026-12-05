# FocusLens AI

Python과 MediaPipe Face Landmarker로 웹캠 프레임에서 집중도 산정용 feature를 추출하는 독립 실행 프로그램입니다.

## 현재 구현 범위

- OpenCV 웹캠 시작 및 종료
- MediaPipe Face Landmarker 모델 자동 다운로드와 초기화
- 10 FPS frame sampling
- 얼굴 검출 여부
- 눈의 기울기를 보정한 양쪽 홍채의 눈 내부 상대 위치(`gaze_x`, `gaze_y`)
- 양쪽 눈 blink blendshape와 단일 프레임 눈 감김 판정
- 얼굴 변환 행렬의 `yaw`, `pitch`, `roll` 변환
- 백엔드와 동일한 total 점수 계산 함수
- 집중도 로그 API 클라이언트
- 얼굴 윤곽·눈·홍채 landmark, gaze/head 방향선, 수치 bar를 표시하는 실시간 디버그 화면
- 프레임별 JSON 출력

시선 좌표는 실제 추론 프레임의 가로·세로 비율을 반영한 뒤, 각 눈의 눈꼬리를 잇는
가로축과 그에 수직인 세로축에 홍채 위치를 투영해 계산합니다. 눈꺼풀의 위·아래 위치로
세로축 방향과 높이를 정하고 양쪽 눈의 상대 좌표를 평균합니다. 이 방식은 고개를 좌우로
기울이는 회전(roll)에 따른 좌표 변화를 보정합니다. 정면의 눈 중심은 기존처럼 약
`(0.5, 0.5)`이며, 실제 화면에서 바라보는 픽셀 좌표를 추정하는 기능은 아닙니다.
머리를 좌우로 돌리는 yaw나 위아래로 움직이는 pitch의 원근 변화는 보정 범위에 포함하지 않습니다.
눈꼬리 간 거리나 투영된 눈 높이가 거의 0이거나 좌표가 유효하지 않으면 시선만 `None`으로
반환하고, 눈 감김 계수와 머리 각도는 계속 추출합니다.

## 설치

실행 환경은 64비트 Python 3.11입니다.

macOS:

```bash
cd ai
python3 -m venv .venv
source .venv/bin/activate
python --version  # Python 3.11.x인지 확인
python -m pip install -e '.[dev]'
```

Windows PowerShell에서는 활성화 스크립트 없이 가상환경의 Python을 직접 실행할 수 있습니다.

```powershell
cd ai
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m focuslens_ai.main --list-cameras
.\.venv\Scripts\python.exe -m focuslens_ai.main
```

Windows ARM64는 현재 고정된 MediaPipe의 Windows x64 배포 파일 기준 검증 범위에 포함하지 않습니다.

## 실행

```bash
focuslens-ai
```

첫 실행 때 `models/face_landmarker.task`를 자동으로 내려받습니다. 카메라 화면에서 `q` 또는 `ESC`를 누르면 종료됩니다.

디버그 화면에서는 노란색 화살표가 gaze 방향, 초록색 화살표가 head pose 방향입니다. 오른쪽 패널에서 양쪽 blink 값과 yaw/pitch/roll을 실시간으로 확인할 수 있습니다.

프레임별 측정값을 터미널에서도 확인하려면:

```bash
focuslens-ai --print-values
```

macOS에서는 기본으로 내장 카메라를 자동 선택합니다. 아이폰 연속성 카메라나 USB 카메라가
0번이어도 내장 카메라의 장치 종류와 고유 ID를 확인해 현재 OpenCV 번호를 찾습니다.
내장 카메라를 찾지 못하거나 후보가 여러 개면 오류를 표시하며 다른 장치로 자동 전환하지 않습니다.
장치 목록이 카메라를 여는 동안 바뀌면 중단하고 다시 실행하도록 안내합니다.

자동 탐색은 PyObjC의 AVFoundation 바인딩을 사용합니다. OpenCV의 장치 나열 순서와
일치하도록 `opencv-contrib-python==4.11.0.86`을 사용하며, macOS 의존성은 위 설치 명령으로
함께 설치됩니다. 기존 환경도 `python -m pip install -e '.[dev]'`로 갱신하세요.

Windows AI 단독 실행은 Media Foundation(`CAP_MSMF`)을 사용합니다. WinRT의 장치 위치 정보로
내장 카메라를 찾고, 같은 장치 경로에 대응하는 OpenCV 번호와 연결 방식을 함께 사용합니다.
장치 이름에 `Integrated` 같은 단어가 있다는 이유만으로 내장 카메라라고 판단하지 않습니다.
드라이버가 내장 여부를 알려주지 않거나 내장 후보가 여러 개면 임의로 0번을 열지 않습니다.
이때 목록을 확인한 뒤 번호를 지정합니다. 명시적 번호 선택은 WinRT 위치 조회 없이도 사용할 수 있습니다.

```powershell
.\.venv\Scripts\python.exe -m focuslens_ai.main --list-cameras
.\.venv\Scripts\python.exe -m focuslens_ai.main --camera 0 --print-values
```

`--list-cameras`는 모델 다운로드·추론·촬영 없이 장치 이름, 번호와 내장 판별 결과를 표시합니다.
Windows 탐색 의존성은 Windows에서 설치할 때만 추가되며 macOS에는 설치하지 않습니다.

Windows x64에서 전체 프로그램을 사용하려면 저장소 루트에서 `npm.cmd start`를 실행합니다.
브라우저가 인증을 담당하며 측정값은 로컬 SQLite 큐를 거쳐 백엔드에 저장됩니다. 별도 터미널에서 로그인하는 `local:ai -- login`은 macOS 키체인을 사용합니다.

다른 장치를 수동으로 선택하려면 기존처럼 번호를 지정합니다. 이 경우 내장 카메라로 제한하지 않습니다.

```bash
focuslens-ai --camera 1
```

웹 연동(`npm run local:ai:web`)과 macOS CLI 측정(`npm run local:ai -- measure`)도 기본은
내장 카메라 자동 선택입니다. 측정 시작·이어하기마다 현재 장치 목록을 다시 확인합니다.
명시적인 수동 선택은 `npm run local:ai:web -- --camera 1`처럼 지정합니다.

모듈 명령으로도 실행할 수 있습니다.

```bash
python -m focuslens_ai.main
```

## 테스트

```bash
pytest
```

Windows Server 2025 x64에서 실행기 재기동과 고정 입력 2분의 저장·리포트 검증을 마쳤습니다. Windows 웹캠의 자동 선택, 접근 권한과 미리보기는 실제 장치에서 확인할 항목입니다. [Windows 검증 실행 기록](https://github.com/hwang-sungjo/focusLens/actions/runs/46412844173) · [실측 절차](../docs/frontend-handoff.md#51-windows-x64에서-통합-실행-확인)

## 환경변수

- `FOCUSLENS_MODEL_PATH`: Face Landmarker 모델 경로
- `FOCUSLENS_API_BASE_URL`: 추후 API 파이프라인 연결에 사용할 백엔드 주소
- `FOCUSLENS_ACCESS_TOKEN`: 추후 API 파이프라인 연결에 사용할 JWT

토큰이나 실제 환경변수 파일은 Git에 커밋하지 않습니다.
