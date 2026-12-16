# 채널 레이더 (youtube-trend-scout)

[English](README.md)

**주제 × 크리에이터 조건**(예: 「요즘 뜨는 긴 영상 중심 등산 유튜버」)으로 뜨는 유튜브 채널을 찾고, 같은 자료로 **「TOP10」 순위 영상**과 **근거 사이트**를 만든다.

> 상태: M1~M4 완료, M5(사이트) 진행 중. 사이트는 지금 **「수락 전 모드」** 로 돈다 — YouTube API 서비스의 *파생 지표* 정책 신청이 수락될 때까지 순위 · 평균 같은 파생 지표는 숨긴다.

![홈](docs/images/readme-home.png)

## 기능

- **주제 × 조건** — 7개 분야(아웃도어 · 운동 · 음식 · 여행 · 테크/AI · 일상 · 돈) 28개 주제. 구독자 규모 · 신생 채널 · 긴 영상 중심 · 크리에이터 속성으로 좁힌다.
- **본인이 밝힌 속성만** — 성별 · 연령대 · 구성 표식은 크리에이터가 직접 밝힌 경우에만, 그 문구를 근거로 붙인다. AI 추정은 하지 않는다.
- **편 화면** — TOP10 편마다 채널 목록(수락 전에는 가나다순), 미리보기 그림은 유튜브 서버에서 불러온다.
- **채널 화면** — 공개 구독자 · 조회수, 30일 구독자 추이, 최근 영상 조회수(Chart.js + 같은 숫자의 표), 인기 영상.
- **주제 요청 폼**과 제외 요청 창구.

![편 화면](docs/images/readme-episode.png)

## 동작 방식

```
주 1회 (브라우저 화면 읽기, 사람 속도)      매일 (YouTube Data API)
  주제 검색 → 후보 채널                       channels.list / videos.list 스냅샷
  채널 소개 글 → 본인 표현 표식                → 지표 (최근 10편)
              └──────────── 저장소 밖 SQLite ────────────┘
                        → python -m pipeline.export_site (검사)
                        → 저장소 밖 정적 JSON
                        → Next.js 정적 내보내기 (web/)
```

- 원본 응답 · 스냅샷 · 확인 전 후보 목록은 저장소 밖(`~/.cache/youtube-trend-scout/`)에만 둔다. API 자료는 30일 롤링 삭제.
- `pipeline/publish_check.py` 가 파생 지표 · 비공개 키 · 목록에 없는 채널 · 연락처가 나가려 하면 내보내기를 막는다.
- 사이트는 YouTube API를 부르지 않는다. 미리보기 그림은 저장하지 않고, 재생은 유튜브로 보낸다.

## 기술 스택

| 부분 | 스택 |
|------|------|
| 파이프라인 | Python 3.11+ (표준 라이브러리만), SQLite, YouTube Data API v3, ego lite 화면 읽기 |
| 웹 | Next.js 16 정적 내보내기, React 19, TypeScript, Tailwind CSS 4, Chart.js |
| 테스트 | pytest, Vitest + Testing Library |

## 시작하기

```bash
# 파이프라인
python3 -m venv venv && source venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env            # YOUTUBE_API_KEY=...
python -m pipeline.snapshot --topic hiking
python -m pipeline.export_site  # ~/.cache/youtube-trend-scout/site/ 에 쓴다

# 웹
cd web && npm ci
SITE_DATA=fixture npm run dev   # 가짜 고정 자료
npm run build                   # 내보내기 폴더의 실제 자료 → web/out/
```

검사 한 번에:

```bash
bash scripts/verify.sh   # ruff · mypy · pytest · 누출 · 웹 lint/test/build
```

## 구조

```
pipeline/     수집 · 지표 · 편 자료 묶음 · 사이트 내보내기와 검사
config/       주제 · 주제 목록 · 편 · 사이트 모드
tests/        pytest
web/          Next.js 사이트 (src/app 화면, src/components, fixtures/ 가짜 자료)
scripts/      verify.sh, check_leaks.py
docs/         SPEC · PLAN · DESIGN · TASKS · MEASURE
```

## 알림

- 숫자는 유튜브 공개 수치를 이 프로젝트가 직접 모은 것이다 — 동영상 플랫폼의 공식 순위가 아니다.
- 이 문서의 화면 캡처는 가짜 고정 자료로 찍었다.
