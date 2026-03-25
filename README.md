# Global Shorts Studio

YouTube Shorts 자동 제작 파이프라인. 유튜브 영상을 분석하고, 대본을 생성하고, TTS 나레이션을 입히고, 자막과 함께 최종 쇼츠 영상을 렌더링합니다.

## 주요 기능

| 단계 | 기능 | 설명 |
|------|------|------|
| 1 | **저작권 판별** | YouTube Data API로 Rights Management 탐지, 황금채널(288개) 자동 SAFE 판별 |
| 2 | **콘텐츠 분석** | 영상 정보, 댓글 수집, Whisper 음성 분석, 원작자 추정 |
| 3 | **대본 생성** | GPT 연동 또는 수동 입력, 음성 분석 결과 기반 프롬프트 생성 |
| 3b | **장면 편집기** | 영상 초단위 장면 분석, 대본 자동 매핑, 세그먼트별 편집 |
| 4 | **TTS 나레이션** | Edge-TTS (무료), ElevenLabs, Gemini, Typecast 지원, 남/녀 음성 선택 |
| 5 | **렌더링** | FFmpeg 1080x1920 쇼츠 생성, 자막 오버레이, CapCut 소재 패키지 |

## 스크린샷

```
┌─────────────────────────────────────────┐
│  [사이드바]  │   메인 파이프라인    │ [미리보기] │
│  설정/진행률  │  1→2→3→3b→4→5     │  9:16 영상  │
│             │  단계별 행동 중심 UX  │            │
└─────────────────────────────────────────┘
```

## 시작하기

### 1. 필수 요구사항

- **Python** 3.10+
- **Node.js** 18+ (Remotion Studio용, 선택)
- **FFmpeg** 8.0+
- **yt-dlp** (YouTube 다운로드)

### 2. 설치

```bash
# 저장소 클론
git clone https://github.com/your-username/remotion-shorts.git
cd remotion-shorts

# Python 패키지 설치
cd shorts-auto-pipe
pip install -r requirements.txt

# Node.js 패키지 설치 (Remotion Studio 사용 시)
cd ..
npm install
```

### 3. API 키 설정

```bash
# .env 파일 생성
cp shorts-auto-pipe/.env.example shorts-auto-pipe/.env
```

`.env` 파일을 편집하여 API 키를 입력합니다:

```env
# 필수: YouTube Data API v3
YOUTUBE_API_KEY=your_youtube_api_key

# 선택: OpenAI (대본 자동 생성)
OPENAI_API_KEY=your_openai_api_key

# 선택: 추가 TTS 엔진
ELEVENLABS_API_KEY=
GEMINI_API_KEY=
TYPECAST_API_KEY=
```

**API 키 발급 방법:**
- YouTube API: [Google Cloud Console](https://console.cloud.google.com/apis/credentials) → "YouTube Data API v3" 활성화 → API 키 생성
- OpenAI API: [OpenAI Platform](https://platform.openai.com/api-keys) → API 키 생성

### 4. 서버 실행

```bash
cd shorts-auto-pipe
python3 -m uvicorn main:app --host 0.0.0.0 --port 8000
```

브라우저에서 접속: **http://localhost:8000**

## 사용 방법

### 전체 워크플로우

```
YouTube URL 입력 → 분석 시작
    ↓
[1단계] 저작권 판별 (자동)
    ↓
[2단계] "콘텐츠 분석하기" 버튼 클릭
    ↓
[3단계] GPT에서 대본 작성 → 대본 붙여넣기
    ↓
[3b단계] "장면 편집기" 버튼 → 대본 자동 매핑 → 세그먼트 수정
    ↓
[4단계] "완료→TTS" → 남자/여자 음성 선택 → "TTS 생성하기"
    ↓
[5단계] 렌더링 자동 시작 → 완료 → 다운로드 또는 CapCut 전송
```

### 단계별 상세 설명

#### 1. YouTube URL 입력
- 메인 화면 중앙에 YouTube URL을 입력하고 "분석 시작"을 클릭합니다.
- Shorts, 일반 영상 모두 지원합니다.

#### 2. 저작권 판별
- 자동으로 Rights Management, 재업로드 감지, 황금채널 여부를 확인합니다.
- **SAFE**: 사용 가능, **CAUTION**: 주의 필요, **RISKY**: 위험

#### 3. 콘텐츠 분석
- "콘텐츠 분석하기" 버튼을 클릭하면:
  - 영상 정보 (제목, 채널, 통계)
  - 인기 댓글 수집
  - Whisper 음성 분석 (영상 내 음성 전사)
  - 원작자 추정

#### 4. 대본 생성
- GPT 프롬프트가 자동 생성됩니다.
- "GPT에서 대본 작성" 링크를 클릭하여 ChatGPT에서 대본을 작성합니다.
- 작성한 대본을 텍스트 영역에 붙여넣습니다.

#### 5. 장면 편집기
- 대본이 영상 장면별로 자동 매핑됩니다.
- 각 세그먼트를 클릭하여 텍스트를 수정할 수 있습니다.
- 나레이션 시간이 장면보다 길면 경고가 표시됩니다.

#### 6. TTS 나레이션
- 남자 음성(InJoon) 또는 여자 음성(SunHi) 중 선택합니다.
- "선택한 음성으로 TTS 생성하기" 클릭 → 렌더링 자동 시작.

#### 7. 렌더링 및 다운로드
- 1080x1920 세로 쇼츠 영상이 자동 생성됩니다.
- 완료 후:
  - "완성 영상 다운로드" → mp4 파일
  - "CapCut 소재 패키지" → 영상 + 오디오 + SRT 자막 ZIP
  - "CapCut으로 바로 보내기" → CapCut 프로젝트 자동 생성

## 프로젝트 구조

```
remotion-shorts/
├── shorts-auto-pipe/           # 메인 백엔드
│   ├── main.py                 # FastAPI 서버 (모든 API 엔드포인트)
│   ├── dashboard.html          # 프론트엔드 대시보드 (SPA)
│   ├── requirements.txt        # Python 패키지 목록
│   ├── golden_channels.json    # 황금채널 288개 리스트
│   ├── .env.example            # API 키 템플릿
│   └── app/                    # 모듈화된 기능
│       ├── config.py           # 설정 관리
│       ├── models/             # 데이터 모델
│       ├── routers/            # API 라우터 (project, tts, subtitle 등)
│       └── services/           # 비즈니스 로직
│           ├── tts/            # TTS 엔진 Provider (Edge, ElevenLabs, Gemini, Typecast)
│           └── capcut_export.py
├── src/                        # Remotion 컴포넌트 (레거시)
│   ├── compositions/
│   └── components/
├── scripts/                    # 렌더링 스크립트 (레거시)
└── .gitignore
```

## API 엔드포인트

| 메서드 | 경로 | 설명 |
|--------|------|------|
| GET | `/` | 대시보드 HTML |
| GET | `/health` | 서버 상태 확인 |
| POST | `/analyze` | 영상 분석 시작 (저작권만) |
| POST | `/analyze/content` | 콘텐츠 분석 (댓글, Whisper 등) |
| GET | `/analyze/status` | 분석 진행 상황 조회 |
| POST | `/tts/convert` | TTS 나레이션 생성 |
| GET | `/tts/audio/{video_id}` | TTS mp3 다운로드 |
| POST | `/subtitle/save` | SRT 자막 저장 |
| POST | `/render` | FFmpeg 렌더링 시작 |
| GET | `/render/status` | 렌더링 진행 상황 |
| GET | `/render/download/{video_id}` | 완성 영상 다운로드 |
| GET | `/render/capcut-package/{video_id}` | CapCut 소재 패키지 다운로드 |

## 기술 스택

| 영역 | 기술 |
|------|------|
| 백엔드 | FastAPI, Python 3.10+ |
| 프론트엔드 | Vanilla JS, CSS (SPA, 토스 스타일 UI) |
| TTS | edge-tts (무료), ElevenLabs, Gemini, Typecast |
| 음성 분석 | faster-whisper (로컬, 무료) |
| 영상 처리 | FFmpeg, Pillow |
| 영상 다운로드 | yt-dlp |
| API | YouTube Data API v3, OpenAI API |

## 설정 옵션

왼쪽 사이드바에서 조정 가능:

| 옵션 | 기본값 | 설명 |
|------|--------|------|
| 댓글 수집 | ON | 인기 댓글 수집 여부 |
| 최대 댓글 | 20개 | 수집할 댓글 수 |
| TTS 성별 | Female | 기본 TTS 음성 성별 |
| TTS 배속 | 1.25x | 나레이션 속도 |
| 자막 블러 | ON | 원본 영상 하단 자막 블러 처리 |
| 텍스트 제거 | ON | OCR로 원본 텍스트 감지 후 제거 |

## 자막 시스템

장면 편집기에서 작성한 대본이 자동으로 자막으로 변환됩니다:

1. **20자 초과 문장 자동 분할**: 접속사, 쉼표, 의미 단위 기준
2. **TTS 음성과 자동 동기화**: TTS 생성 후 mp3 길이 기준으로 자막 타이밍 재계산
3. **Pillow 이미지 오버레이**: 각 자막이 PNG 이미지로 생성되어 FFmpeg에서 시간 기반 표시

```
"사람들은 급히 도망쳤지만 오토바이는 그대로 밟혀버립니다"
  ↓ 자동 분할
1. "사람들은 급히 도망쳤지만"     (0.0s ~ 2.1s)
2. "오토바이는 그대로 밟혀버립니다"  (2.1s ~ 4.3s)
```

## 다크/라이트 모드

대시보드 우측 상단의 토글로 전환 가능합니다. 설정은 브라우저에 자동 저장됩니다.

## 문제 해결

### 서버가 시작되지 않을 때
```bash
# 포트 충돌 확인
lsof -ti:8000 | xargs kill -9
# 재시작
python3 -m uvicorn main:app --host 0.0.0.0 --port 8000
```

### FFmpeg 관련 오류
```bash
# FFmpeg 설치 확인
ffmpeg -version
# Homebrew로 설치 (macOS)
brew install ffmpeg
```

### TTS 오류
- Edge-TTS는 인터넷 연결이 필요합니다.
- ElevenLabs/Gemini/Typecast는 각각 API 키가 필요합니다.

### 렌더링 실패
- `output/videos/` 폴더에 원본 영상이 있는지 확인하세요.
- `output/mp3/` 폴더에 TTS mp3가 있는지 확인하세요.
- 서버 터미널 로그에서 `[FFMPEG]` 오류 메시지를 확인하세요.

## 라이선스

MIT License
