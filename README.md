# 🐵 노영상 비서실

피클이 챙겨주는 것들을 한 화면에서 보는 인터랙티브 대시보드. 아이폰 홈 화면에 앱처럼 깔아 쓰고, 매일 아침 브리핑이 `data.json` 을 갱신합니다.

## 구성

| 파일 | 역할 |
|---|---|
| `index.html` | 앱 전체 (HTML·CSS·JS 한 파일). `./data.json` 을 먼저 읽고, 실패하면 파일 안에 내장된 fallback 데이터로 그립니다. |
| `data.json` | **아침 브리핑이 매일 갱신하는 파일.** 인사말, D-Day, 오늘 브리핑(날씨·옷차림·포인트), 방 그림 핫스팟 문구, 챙김 목록. |
| `manifest.json` | PWA 매니페스트 (이름 `노영상 비서실`, short_name `비서실`, 테마 `#FAF7F2`). |
| `sw.js` | 서비스 워커. 네트워크 우선이라 갱신이 바로 보이고, 끊긴 곳에서는 마지막 화면을 캐시에서 보여줍니다. (https 에서만 등록) |
| `assets/office-room.jpg` | 여의도 오피스 아이소메트릭 일러스트 (핫스팟 배경). |
| `assets/icon-192.png`, `icon-512.png`, `apple-touch-icon.png` | 홈 화면 아이콘. |
| `assets/icon-face.png` | 헤더 좌측 상단 배지용 원숭이 얼굴 프로필(`office-room.jpg` 에서 잘라낸 512×512). |
| `tools/sync_fallback.py` | `data.json` 내용을 `index.html` 의 내장 fallback 블록에 복사. |
| `tools/verify_pins.py` | 핀 5개·시트·이동 버튼·fallback, 헤더 타이틀(`노영상 비서실`)·얼굴 아이콘·하단 `To-do list` 탭(390·320px 한 줄)을 헤드리스 크롬으로 검증하고 미리보기 PNG 를 저장. |
| `tools/verify_hantu.py` | 한투 탭 루틴 체크스트·행사 탬플릿 5종 생성/체크/저장/복원·핀 시트 연계를 검증하고 스크린샷을 저장. |

## GitHub Pages 로 올리기

1. 이 폴더를 저장소 루트(또는 `docs/`)에 푸시합니다.
2. 저장소 **Settings → Pages** 에서 Branch 를 `main`, 폴더를 `/ (root)` 또는 `/docs` 로 지정합니다.
3. 잠시 뒤 `https://<아이디>.github.io/<저장소>/` 가 열립니다. (`pickle-office/` 를 그대로 루트에 두면 `.../pickle-office/`)
4. 아이폰 Safari 에서 주소를 열고 **공유 → 홈 화면에 추가**.
   - `apple-mobile-web-app-capable` 과 `manifest.json` 이 있어서 주소창 없이 전체 화면으로 열립니다.
   - 테마 색이 크림색(`#FAF7F2`)이라 상태바도 배경에 맞춰집니다.

## 매일 아침 갱신 (브리핑 → data.json → 푸시)

아침 브리핑 스케줄에서 아래 순서로 실행하면 됩니다.

```bash
# 1) data.json 갱신 (greeting, updated, briefing, pins, chae …)
# 2) 내장 fallback 동기화
python3 pickle-office/tools/sync_fallback.py
# 3) 푸시
git add pickle-office/data.json pickle-office/index.html
git commit -m "chore: 아침 브리핑 $(date +%F)"
git push
```

- `data.json` 만 바꾸고 `sync_fallback.py` 를 건너뛰면, 인터넷이 되는 환경(홈 화면 앱)에서는 새 내용이 보이지만 오프라인·`file://` 로 열 때는 예전 내용이 보입니다. 같이 돌리는 걸 권장합니다.
- `python3 tools/sync_fallback.py --check` 로 어긋났는지 확인할 수 있습니다.
- `updated` 는 ISO 8601 로 넣어주세요. 예: `"2026-12-01T06:50:00+09:00"` → 헤더에 `12/1 06:50 업데이트 · 서버` 로 표시됩니다.

### data.json 에서 자주 바뀌는 곳

```jsonc
{
  "greeting": "말풍선 한두 문장",
  "dday": { "label": "한국투자증권 기관영업부 입사", "date": "2026-12-21" },  // D-day 자동 계산
  "briefing": {
    "dateLabel": "12월 1일 화요일",
    "schedule": [{ "time": "14:00", "title": "학과 사무실", "place": "동국대" }],  // 오늘 일정. 비우면 scheduleNote 표시
    "weather": { "rangeText": "3~11℃", "condition": "맑음", "outfit": "…", "outfitBand": "9~11℃ 구간 · 초겨울" },
    "points": ["오늘 챙길 것 한 줄씩"]
  },
  "pins": [ { "x": 44, "y": 53, "emoji": "💻", "label": "오늘 브리핑", "title": "…", "text": "…", "go": "home" } ],
  "chae": [ { "category": "긴급 · D-Day", "icon": "⏰", "items": [ { "id": "고유id", "title": "…", "detail": "…", "tag": "D-2", "high": true } ] } ]
}
```

- `chae.items[].id` 는 **바꾸지 마세요.** 체크·메모가 이 id 로 저장됩니다. 새 항목은 새 id, 끝난 항목은 목록에서 빼면 됩니다.
- `pins[].x / y` 는 그림 안의 백분율 좌표(0~100)입니다.
- 홈 핫스팟은 **5개**로 고정입니다: `오늘 브리핑`(노트북) · `개인 일정`(창문) · `회사·업무 일정`(황소상·회의 테이블) · `체험단·블로그`(책장) · `증시 요약`(오른쪽 벽 액자).
- 핀 시트는 `title` · `text` 위에 아래 필드를 선택적으로 그립니다.
  - `kicker`: 시트 제목 아래 작은 라벨(예: `개인 일정`).
  - `items`: `[{ "when": "12/2 (수)", "title": "외국어 패스 확인 · 수술", "note": "병원·시간 미입력", "hot": true }]` — 일정 목록. `hot` 은 강조색.
  - `cta`: 시트 아래 버튼 문구(기본은 `해당 화면 열기`). `go` 는 이동할 탭(`home`·`chae`·`hantu`·`blog`·`health`).
  - `live: "work"`: 회사·업무 핀 전용. 한투 탭에 쌓인 **운용사 약속·업무 할 일**과 입사 D-day 를 시트 안에 실시간으로 요약합니다(샘플이 섞여 있으면 `(샘플 포함)` 표시).
  - `live: "market"`: 증시 요약 핀 전용. 아래 `market` 객체를 카드로 그립니다.
- `market` — 증시 요약 핀의 데이터. `items[]` 에 `{ "name": "KOSPI", "value": "", "change": "+12.4 (+0.4%)", "unit": "pt", "note": "국내 · 코스피 지수" }` 를 넣으면 시트에 카드로 그려집니다. `value` 가 비어 있으면 `—` 자리표시자로 보이고, `change` 는 `+`/`-` 로 색이 갈립니다. `status`·`note`·`hint` 는 시트 상단·하단 문구입니다.
- `briefing.schedule` 이 채워지면 홈의 "오늘 일정" 숫자와 목록이 함께 바뀝니다.
- `hantu.routine` · `hantu.types` 는 한투 탭의 루틴·행사 탬플릿 정의입니다.
  - `routine`: `[{ "group": "아침 07:25~08:30", "emoji": "🌅", "items": [{ "title": "…", "hint": "…", "period": "day|week" }] }]` — **처음 한 번만** 체크리스트로 복사되고, 이후는 사용자가 고친 내용이 남습니다.
  - `types`: `[{ "key": "ndr", "label": "국내 NDR", "fields": [...], "lists": [{ "key": "slots", "label": "타임테이블", "fields": [...] }], "checks": ["…"] }]` — 행사 만들기 폼·표 구성·기본 체크항목.
  - 여기에는 **실제 이름·연락처를 넣지 마세요.** `[기업명]` 같은 대괄호 자리표시자만 씨고, 실제 값은 각 기기 localStorage 에 들어갑니다(this 저장소는 공개 페이지).

## 앱에서 직접 쓰는 것 (localStorage)

| 탭 | 저장 내용 |
|---|---|
| 챙김 | 항목별 완료 체크, 메모 |
| 한투 | **루틴** 체크리스트(날짜별 체크, 주간 항목은 주 단위, 사용자 추가/삭제) · **행사·미팅 템플릿**(국내 NDR·스파콜·Preview 세미나·전문가 세미나·Corp Day: 체크리스트·타임테이블·명단·메모·상태) · 운용사별 약속(운용사·매니저·직급·일시·장소·안건·상태) · 업무·할 일(카테고리·마감일·메모·완료) |
| 블로그 | 플랫폼·매장/체험명·상태(신청→선정→방문완료→포스팅완료)·방문일·포스팅 마감·제공 내역·링크·메모 |
| 헬스 | 날짜·부위·종목·무게·세트·횟수·컨디션·메모 |

- 저장 키: `pickleOffice.v1`
- 헤더의 **⤓ 백업** 은 전체 기록을 JSON 파일로 내려받고, **⤒ 복원** 은 그 파일로 되돌립니다. 기기를 바꾸거나 사파리 데이터를 지우기 전에 백업하세요.
- 처음 열면 한투·블로그·헬스에 `[샘플]` 표시가 붙은 예시가 들어 있습니다. 헬스 탭의 **샘플 지우기** 로 한 번에 지울 수 있습니다.

## 참고

- 외부 라이브러리·웹폰트를 쓰지 않습니다. 데이터 요청이 실패해도(오프라인·`file://`) 내장 데이터로 화면이 뜨고, 홈 화면 앱은 `sw.js` 캐시 덕분에 끊긴 곳에서도 열립니다.
- 화면 폭 820px 이상에서는 2단 레이아웃으로 바뀌고 하단 탭은 떠 있는 알약 모양이 됩니다.
- 날씨 표시에는 Apple Weather·AirKorea 출처 표기가 함께 나옵니다.
