# 🎬 0원 쇼츠 스튜디오

**주제 한 줄 → AI 대본 → 1080×1920 세로 영상(MP4)** 까지, 서버비 0원 · 크레딧 0원으로 만드는 개인용 숏폼 자동 제작기입니다.

- 화면(스튜디오)은 **GitHub Pages**에서 무료로 뜹니다.
- 영상 렌더링은 **GitHub Actions 무료 러너**에서 `ffmpeg`로 돌아갑니다.
- 목소리는 **edge-tts**(마이크로소프트 신경망 음성) 한국어 3종 중에서 고르고, 말 속도를 조절합니다. 무료입니다.
- **대화형 다중 보이스** — 컷마다 · 대사 블록마다 화자(아빠 / 엄마 / 아이 / 속삭임 / 해설)를 지정하면 한 영상 안에서 남녀·아이 목소리가 대화하듯 오갑니다(지정이 없으면 예전처럼 한 목소리). 대화 컷은 **대사마다 자막이 차례로 교체**되고 **자막 색도 화자별**로 갈립니다(아빠 기본 · 엄마 분홍 · 아이 하늘색).
- 스킨은 **🎬 기본 쇼츠**(어두운 사진 + 노란 훅 배지 + 흰 자막)와 **🩵 커뮤니티 썰**(흰 바탕 + 하늘색 게시판 헤더 + 굵은 제목 + 형광펜 본문 + 둥근 이미지 프레임) 두 가지입니다.
- 배경은 **Pexels**(무료 키, 선택) → **Pollinations.ai**(무료 AI 이미지 flux→turbo) → **Openverse 스톡 사진** → **Picsum** → **Wikimedia Commons** → **그라데이션 카드** 순서로 자동 대체되어 **절대 실패하지 않습니다**.
- 배경음악과 컷 전환 효과음이 기본으로 깔립니다(직접 만든 로열티 프리 소리, `assets/audio/`).

---

## 1. 처음 한 번만: 3분 설정

> 아래 3개만 하면 끝입니다. 스튜디오의 **설정 가이드** 버튼에서 상태 확인도 가능합니다.

### ① GitHub Pages 켜기

저장소 `Settings → Pages` → **Source: Deploy from a branch** → Branch **`main`** / 폴더 **`/docs`** → **Save**

1~2분 뒤 아래 주소가 열립니다:

```
https://twinspapa84.github.io/shorts-maker/
```

### ② 렌더 워크플로 파일 만들기 (1분, 복사·붙여넣기)

GitHub 앱 권한으로는 `.github/workflows/`에 파일을 올릴 수 없어서, 이 파일만 웹에서 한 번 만들어 줍니다.

1. 아래 링크를 엽니다 (새 파일 화면이 바로 열립니다)
   `https://github.com/twinspapa84/shorts-maker/new/main?filename=.github/workflows/render-shorts.yml`
2. 이 저장소의 **`workflow_templates/render-shorts.yml`** 내용을 그대로 복사해 붙여넣습니다.
   (스튜디오 화면에서 **YAML 복사** 버튼을 누르면 클립보드에 들어갑니다)
3. **Commit changes** 클릭.

> Actions 탭에 `render-shorts` 워크플로가 보이면 성공입니다.

### ③ GitHub 토큰 만들기 (Fine-grained)

`https://github.com/settings/personal-access-tokens/new`

| 항목 | 값 |
|---|---|
| Token name | `shorts-maker` |
| Expiration | 90 days |
| Repository access | **Only select repositories** → `shorts-maker` |
| Permissions → Repository → **Actions** | **Read and write** |
| Permissions → Repository → **Contents** | **Read** |
| Permissions → Repository → **Metadata** | Read (자동 포함) |

만든 토큰(`github_pat_...`)을 스튜디오 **⚙ 설정 → GitHub 토큰**에 넣고 저장하면 끝입니다.

---

## 2. 사용법 (3단계)

> 스튜디오 상단 **▶ 예시 영상** 버튼을 누르면 이 도구로 만든 24초 결과물을 바로 볼 수 있습니다.

1. **주제 한 줄** 입력 → 템플릿(**🎬 기본 쇼츠** / **🩵 커뮤니티 썰**) · 톤(유머 썰 / 정보 꿀팁 / 제품 리뷰 / **🛒 쇼핑·리뷰 후킹**) · 목소리(인준·현수·선히) · 말 속도(+0% / **+5% 기본** / +12% / +20% / +30%) · 영상 배속(1.0x / **1.1x 기본** / 1.15x / 1.25x / 1.35x) 선택 → **AI 대본 생성**
   - 기본값은 템플릿을 따라갑니다: **🩵 커뮤니티 썰(트윈스파파)은 `+5%` · `1.15x`**, 기본 쇼츠는 `+5%` · `1.1x`. 직접 고른 값은 템플릿을 바꿔도 그대로 남습니다.
   - 대본이 나오면 **검수**가 한 번 돕니다: 화면 자막이 나레이션과 따로 놀거나 비어 있는 컷을 찾아 대사에 맞춰 고칩니다(무료 AI는 로컬에서 바로, Gemini 키를 넣으면 AI 감수까지 한 번 더).
   - 🩵 커뮤니티 썰을 고르면 **게시판명**(기본 `썰랄라`)과 **엔딩 자막**(예: `오늘도 생존.`)을 적을 수 있고, 오른쪽 9:16 프리뷰도 커뮤니티 스킨으로 바뀝니다.
   - Gemini 키가 없으면 **직접 쓰기**로 진행할 수 있습니다.
2. **대본 다듬기** — 컷마다 나레이션 / 화면 자막 / 비주얼 프롬프트 / **캐릭터 상태** / **화자(아빠·엄마·아이·속삭임·해설)** / **반전 연출**을 수정합니다. 오른쪽 9:16 프리뷰로 바로 확인.
3. **렌더링 시작** — GitHub Actions가 영상을 만들고, 끝나면 **Release에 MP4**가 올라옵니다.
   - 4단계 완성 화면에 영상 플레이어 · **📲 저장** · **🌐 사파리에서 열기** · **🔗 릴리즈 페이지** · **인스타/유튜브/틱톡 캡션**(1클릭 복사)이 자동으로 나옵니다.
   - 아이폰: **📲 저장**을 누르면 영상이 열립니다. 재생 화면 하단 **공유(□↑) → ‘비디오 저장’**을 누르면 사진첩에 들어갑니다.
   - 렌더를 놓쳤거나 앱을 나갔다 왔을 때는 상단 **📂 최근 완성 영상**에서 최신 3건을 바로 4단계로 다시 열 수 있습니다.

### 대본이 이미 있으면: 📋 JSON 한 번에 채우기

외부(채팅·메모·다른 AI)에서 받은 **payload JSON**을 그대로 넣으면 템플릿(`template`)·게시판명(`board_name`)·제목·톤·목소리·속도·BGM·캐릭터 시트(`character_sheet`)·숨길 요소(`character_secret`·`character_reveal`)와 컷(나레이션·자막·캐릭터 상태·비주얼·상품 이미지·컷 효과·효과음)이 한 번에 채워집니다. 1단계·2단계 화면의 **📋 JSON 한 번에 채우기** 버튼 → **클립보드에서 바로 붙여넣기**(권한이 막히면 칸에 길게 눌러 붙여넣고 **적용하기**) → 바로 2단계 대본 화면으로 이동합니다.

```json
{ "title": "제목", "tone": "쇼핑/리뷰 후킹", "voice": "ko-KR-InJoonNeural", "rate": "+5%", "speed": 1.1, "bgm": true,
  "cuts": [ { "narration": "**7천원대** 수세미 하나면 끝", "subtitle": "7천원대 수세미 하나면", "visual_query": "scouring pad", "image_url": "https://…jpg", "image_fit": "blur" } ] }
```

대화형으로 만들려면 컷에 `speaker` 를, 한 컷 안에서 주고받게 하려면 `dialog` 를 넣습니다(예시: `samples/payload_dialogue.json`). `voices`(화자별 목소리) · `voice_styles`(화자별 피치·볼륨·속도) · `ending`(마지막 컷 엔딩 자막)도 JSON 그대로 넘어갑니다.

```json
{ "title": "아내가 이긴 날", "voice": "ko-KR-InJoonNeural", "rate": "+5%", "speed": 1.1,
  "cuts": [
    { "speaker": "narrator", "narration": "주말에 마트 갔다가 웃긴 일이 있었어", "subtitle": "마트에서 웃긴 일", "visual_query": "korean couple in grocery store" },
    { "dialog": [ { "speaker": "dad", "text": "이거 3천원이면 싸지 않아?" },
                  { "speaker": "mom", "text": "옆에 2천원짜리 있는데?" } ],
      "subtitle": "3천원이면 싸지 않아?", "visual_query": "korean couple checking price tag" },
    { "speaker": "mom", "narration": "그 말 듣고 계산이 꼬였어", "subtitle": "계산이 꼬였어", "visual_query": "supermarket checkout" },
    { "narration": "계산 끝나고 아내가 꺼낸 말이 반전이었어", "subtitle": "아내가 꺼낸 말", "visual_query": "korean woman holding receipt", "zoom_punch": true }
  ] }
```

커뮤니티 썰 스킨은 `"template": "community"` 와 `"board_name"` 을 더하면 됩니다(예시: `samples/payload_community.json`).

```json
{ "template": "community", "board_name": "썰랄라", "title": "직장인 웃긴 썰들", "kicker": "점심시간에 진짜 있었던 일",
  "time": "11:15", "comments": 99, "views": 3240, "likes": 61, "voice": "ko-KR-SunHiNeural", "rate": "+5%", "speed": 1.1, "bgm": true,
  "cuts": [ { "narration": "회식 끝나고 **계산할 때** 진짜 웃긴 일이 있었어", "visual_query": "korean office dinner table" } ] }
```

```` ```json ```` 코드블록 표시는 자동으로 벗겨내고, `subtitle`이 빠진 컷은 나레이션에서 `**`를 뺀 앞부분으로 채웁니다.

### 선택: Pexels 무료 키 (화질 업)

[pexels.com/api](https://www.pexels.com/api/)에서 무료 키를 받아
저장소 `Settings → Secrets and variables → Actions → New repository secret` 에
이름 **`PEXELS_API_KEY`**, 값에 키를 넣으면 실제 영상/사진이 배경으로 쓰입니다.

---

## 3. 영상 사양

| 항목 | 값 |
|---|---|
| 해상도 | 1080×1920 (9:16) |
| 프레임 | 30fps, H.264 + AAC |
| 길이 | 컷 5~6개, 약 25~32초 (한 컷 3~5초) |
| 대본 | 컷당 나레이션 15~32자 짧은 입말 (첫 컷 후킹 · 마지막 컷 여운/댓글 유도) |
| 쇼핑 모드 | `🛒 쇼핑·리뷰 후킹` 톤이면 5컷 20~25초: 불편 공감 → 장점 → 실제 변화 → 단점 → 고정댓글 유도 |
| 상품 미디어 | 컷마다 `image_url` 에 사진(.jpg/.png/.webp)·**GIF**·**영상(.mp4/.mov/.webm)** 을 넣으면 그 미디어로 렌더. GIF·영상은 컷 길이에 맞춰 무음 반복 재생, **정지 사진도 둥근 카드 안에서 1.0→1.13배 줌·좌우 패닝**으로 움직입니다 (블러 배경 + 가운데 카드 / 화면 꽉 채움) |
| 자막 | 문장부호(쉼표·마침표·물음표·느낌표·말줄임표) 우선, 12~14자 호흡 단위(어절은 절대 안 쪼갬, **따옴표 안은 안 자름**). **음성은 나레이션 문장 단위**로 한 번에 읽고(자막 덩어리마다 쪼개 합성하지 않음 — 문장 중간 끊김 없음), edge-tts **WordBoundary 낱말 시각**으로 각 자막 덩어리의 시작·끝을 맞춥니다(빠진 구간은 글자 비율 보간). 자막은 다음 자막이 뜰 때까지 **빈틈 0초**, 마지막 자막은 컷 끝(엔딩 여운)까지 유지. 하드컷이라 겹침·깜빡임 없음. **굵은 흰 글씨 + 노란 키워드 강조**(`**단어**`, 숫자는 자동) + 두꺼운 검정 외곽선 + 반투명 다크 필 |
| 자동 품질 검사 | 렌더가 끝나면 ① 자막 빈 구간 > 0.1초 ② 자막이 조사·어미로 시작 ③ 마지막 컷 여운 ≥ 1.0초 ④ narration↔subtitle 핵심 키워드 누락·빈 값을 자동 검사해 `manifest.json` 의 **`qc_warnings`** 에 남기고, 콘솔·GitHub Actions 요약에 출력합니다(0건이면 통과) |
| 훅 제목 | 상단 **노란 둥근 배지 하나**에 1~2줄 중앙 정렬 (그림자 포함, 컷 내내 고정). 제목에 `\n` 을 넣으면 **그 자리에서 정확히 줄이 바뀝니다**(예: `"\"아빠 주식 천잰가 봐\"\n그땐 그랬지"`) |
| 캐릭터 시트 | `character_sheet`(영어 권장)를 넣으면 모든 컷의 `visual_query` 앞에 붙어 같은 인물로 고정됩니다. 웹 스튜디오는 AI 대본 생성 때 자동으로 만들거나, 직접 입력·JSON 불러오기로도 넣을 수 있습니다 |
| 🎨 시리즈 고정 그림체·캐릭터 | `template: "community"`(트윈스파파 썰)이면 **그림체와 가족 캐릭터가 자동으로 고정**됩니다 — 모든 컷 이미지 프롬프트 맨 앞에 `korean webtoon style, soft warm lighting, clean lines` + 아빠(`40s korean man, round glasses, short black hair, navy t-shirt`)·쌍둥이(`korean twin boys about 9, identical faces, gray hoodies`)가 붙고, 할머니가 나오는 컷에는 `korean grandmother in her 70s, short gray permed hair, beige cardigan` 이 더해집니다. 편마다 바꾸지 않는 채널 기본값이라 payload 의 `character_sheet` 는 무시되고(로그에 남김) 스튜디오 입력칸도 잠깁니다. 다른 채널에서 쓰려면 `"preset": "twinspapa"` 로 켜고, 기존 payload 는 `"preset": false` 로 예전처럼 쓸 수 있습니다 |
| 컷별 캐릭터 상태 | `cuts[].character_state`(영어 3~8단어, 예: `wearing dark navy cap, grey hoodie`)를 대본 JSON과 이미지 프롬프트에 자동으로 합쳐, 컷마다 옷·모자·머리 상태가 흔들리지 않게 합니다. 반전 전에 숨길 요소는 `character_secret`(예: `bald head`) + `character_reveal`(반전 컷 번호)로 적으면 그 컷 전까지 프롬프트에서 자동으로 걷어냅니다 |
| 🩵 커뮤니티 썰 스킨 | `"template": "community"` — 흰 배경, 상단 하늘색 게시판 헤더(돋보기·메뉴 아이콘), 굵은 검정 제목(자동 줄바꿈 1~3줄 · 제목의 `\n` 은 그 자리에서 줄바꿈), `익명 · 시간 · 댓글수 · 조회 · 추천` 메타바 + 얇은 구분선, 가운데 큰 본문(`**단어**`는 노란 형광펜), 아래 둥근 모서리 프레임 안에서 이미지가 줌/패닝. **본문은 TTS 타이밍에 맞춰 줄 단위로 하나씩 나타나고, 우상단 조회·추천 숫자는 영상 내내 미세하게 올라갑니다**(`"body_reveal": false` / `"count_up": false` 로 끌 수 있습니다) |
| 목소리 | `ko-KR-InJoonNeural`(남·인준, 기본) · `ko-KR-HyunsuMultilingualNeural`(남·현수) · `ko-KR-SunHiNeural`(여·선히) — edge-tts 에 실제로 있는 한국어 목소리 3종 |
| 🗣️ 대화형 다중 보이스 | 컷마다 `"speaker": "dad"` / `"mom"` / `"kid"` / `"whisper"` / `"narrator"`(한글 `아빠`·`엄마`·`아이`·`첫째`·`둘째`·`속삭임`·`해설` 도 가능) 또는 `"voice": "ko-KR-…"` 로 목소리를 바꿔 같은 영상 안에서 대화하게 합니다. 한 컷에 주고받는 대사는 `"dialog": [{"speaker":"dad","text":"…"}, {"speaker":"mom","text":"…"}]` (문자열 `"아빠: …"` 도 됨) — 화자가 바뀌는 자리는 쉼을 조금 더 둡니다. **대화 컷의 화면 자막은 대사별로 차례로 교체**되고(대사 항목 `subtitle` 우선), 그 대사가 들리는 구간에만 떠서 앞 대사 자막을 지웁니다. `"voices": {"mom": "ko-KR-SunHiNeural"}` 로 화자별 목소리를 한 번에 바꿀 수 있고, **아무 표시가 없는 컷은 예전처럼 payload의 기본 `voice` 하나로 읽습니다(완전 하위 호환)** |
| 🧒 아이·속삭임 | `"아이"`·`"첫째"`·`"둘째"`·`"아들"`·`kid`·`son`·`child` 는 모두 `kid` 로 묶여 **여성(선히) 목소리에 피치 +40Hz** 로 읽힙니다. `"속삭임"`·`whisper` 는 같은 목소리에 **볼륨 -40% · 속도 -10%** 로 작게 속삭입니다. `"voice_styles"` 로 화자마다 `voice`·`pitch`·`volume`·`rate` 를 직접 정할 수 있고, 이 값은 **문장(세그먼트) 단위**로 `_tts_async` 까지 전달됩니다(예전에는 피치가 영상 전체에 하나만 걸렸음). `voice_styles` 가 없는 payload 는 이전과 똑같이 읽힙니다 |
| 🎨 화자별 자막 색 | 화자가 2명 이상인 컷은 자막을 **지금 말하는 화자 색**으로 그립니다 — 아빠·해설은 기본색(커뮤니티는 검정 / 기본은 흰색), 엄마는 분홍 계열, 아이·속삭임은 하늘색 계열. 자막을 여러 줄로 쓰면 줄마다 그 줄을 말하는 화자 색이 들어가고, **대화 컷은 대사 세그먼트마다** 색이 정확히 바뀝니다. 한 목소리 컷은 예전처럼 기본색입니다 |
| ⏱️ 컷 길이 경고 | 배속을 걸고 나서 컷 길이가 5초를 넘으면 렌더 로그에 `⚠ 컷 N 길이 …초` 경고를 남깁니다(대사 줄이거나 `speed` 올리라는 안내). 영상은 그대로 렌더됩니다 |
| 🖍️ 엔딩 자막 | payload `"ending": "오늘도 생존."` 을 넣으면 **마지막 컷 대사가 끝난 뒤** 노란 형광펜 한 줄로 올라옵니다(커뮤니티는 사진 프레임 아래, 기본 템플릿은 자막 위). 글씨는 **최소 96px — 본문 자막 줄과 같거나 조금 크게** 키웠고(스트립 높이 150px · 프레임 하단과 22px만 겹쳐 사진을 거의 가리지 않음 · 아래 여백은 그대로 2px), 본문 자막과 겹치지 않습니다. 없거나 빈 문자열이면 나오지 않습니다 |
| 🔁 반전 연출 | 반전 컷에 `"zoom_punch": true` 를 넣으면(또는 `character_reveal` 컷 자동) **컷 앞 0.5초 정적 → 임팩트 줌인 → 낮은 “쿵” 효과음**이 들어갑니다. 정적 길이는 `"pause_before_ms": 700` 처럼 조절합니다 |
| 모션 | 컷마다 다른 Ken Burns 줌/팬 (정지 화면 없음) |
| 컷 효과·효과음 | 컷마다 `effect`(급줌인 / 펀치 줌 / 번쩍(플래시) / 흔들림)와 `sfx`(휩 / 팝 / 펀치)를 고를 수 있습니다. 효과는 사진·영상 레이어에만 걸리고 자막은 항상 선명한 하드컷으로 유지됩니다 |
| 전환 | 암전 없는 하드컷 (첫 컷 0.15초 인트로만, 마지막 컷 끝에 **1.4초 여운** — 배속을 걸어도 실제 1.4초가 남도록 보정) |
| 오디오 | 나레이션 0dB + BGM -20dB 루프 + 컷 전환 "스윽"(자동) + 컷별 지정 효과음 (전체 -14 LUFS) |
| 안전 영역 | 릴스·쇼츠 UI를 피한 상·하단 마진 (자막 하단 1450px) |

---

## 4. 로컬에서 돌려보기

```bash
pip install -r requirements.txt
# 시스템에 ffmpeg 가 없다면: pip install imageio-ffmpeg (자동 사용)
python scripts/render_shorts.py --input samples/payload_sample.json --output output/shorts_final.mp4
```

payload 형식:

```json
{
  "title": "월 30만원 부업, 3주 만에 바뀐 것",
  "template": "default",
  "voice": "ko-KR-InJoonNeural",
  "voices": {"dad": "ko-KR-InJoonNeural", "mom": "ko-KR-SunHiNeural"},
  "voice_styles": {"kid": {"pitch": "+40Hz"}, "whisper": {"pitch": "+40Hz", "volume": "-40%", "rate": "-10%"}},
  "rate": "+5%",
  "speed": 1.15,
  "ending": "오늘도 생존.",
  "bgm": true,
  "character_sheet": "30s korean woman, bob hair, navy suit",
  "cuts": [
    {"narration": "15~32자 입말 한 문장", "subtitle": "10~18자 입말", "visual_query": "english visual prompt 8~14 words", "effect": "zoom_in", "sfx": "whoosh"}
  ]
}
```

- `"rate"`: 말하기 속도(edge-tts). 생략하면 **`+5%`** — 예전 `+12%`가 너무 빠르고 기계적이라 기본을 낮춰습니다.
- `"speed"`: 0.5~2.0 재생 배속(선택). 생략하면 **`1.1`** 입니다. **웹 스튜디오의 커뮤니티 썰(트윈스파파) 프리셋 기본값은 `rate +5%` · `speed 1.15`** 이고, 기본 쇼츠 프리셋은 `1.1` 입니다. 마지막 컷 여운은 배속을 걸어도 실제 1.4초가 남도록 자동 보정됩니다.
- `"voices"`: 화자별 목소리 맵(선택). 기본은 `{"dad": "ko-KR-InJoonNeural", "mom": "ko-KR-SunHiNeural"}`. 예: `{"dad": "ko-KR-HyunsuMultilingualNeural"}`.
- `"voice_styles"`: 화자별 말투(선택) — `voice`·`pitch`·`volume`·`rate`. 기본값은 `kid`(`pitch +40Hz`, `volume +0%`) · `whisper`(`pitch +40Hz`, `volume -40%`, `rate -10%`) 이고, 적은 값만 덮어씁니다. `voices` 로 콕 집어 정한 화자 목소리가 `voice_styles.voice` 보다 우선합니다.
- `"ending"`: 마지막 컷 엔딩 자막(선택). 형광펜 한 줄로 대사 뒤에 올라옵니다.
- 컷별 `"speaker"`: `"dad"`(남·기본 voice) / `"mom"`(여·선히) / `"kid"`(여·선히·피치 높임) / `"whisper"`(아이 속삭임) / `"narrator"`(남·기본 voice). 한글 별칭(`아빠`·`엄마`·`아이`·`첫째`·`둘째`·`속삭임`·`해설`)도 같은 값으로 묶입니다.
- 컷별 `"voice"`: 특정 목소리 id 를 직접 지정(선택).
- 컷별 `"dialog"`: `[{"speaker":"dad","text":"…"}, {"speaker":"mom","text":"…"}]` 또는 `["아빠: …", "엄마: …"]`. 넣으면 `narration` 대신 이 대사들을 화자별 목소리로 읽고, **화면 자막은 대사마다 차례로 교체**됩니다(그 대사가 들리는 동안만 뜨고 다음 대사가 시작되면 바뀜 · 첫 대사는 컷 시작 0.0초부터 · 화자 색도 대사마다). 대사 항목에 `"subtitle"` 을 넣으면 화면에는 그 문장을 대신 보여 줍니다(예: `{"speaker":"dad","text":"아빠 주식 천잰가 봐!","subtitle":"아빠 주식 **천재**인가 봐"}`). 항목 `subtitle` 이 없으면 대사문 그대로 뜹니다
- 컷별 `"zoom_punch"`: `true` 면 반전 연출(앞 0.5초 정적 → 임팩트 줌 → 펀치 효과음). `"pause_before_ms"` 로 정적 길이 조절(0~2000).
- `"character_sheet"`: 영어 인물 설명(예: `30s korean woman, bob hair, navy suit`). 있으면 모든 컷 `visual_query` 앞에 붙어 같은 인물로 그려집니다.
- `"preset"`: `"twinspapa"` 면 그림체·가족 캐릭터를 고정합니다(`template: "community"` 는 생략해도 자동). `false` 면 예전처럼 payload 의 `character_sheet` 만 씁니다. 이 시리즈에서 고정값은 편마다 바꾸지 않습니다.
- 컷별 `"effect"`: `""`(기본) / `"zoom_in"`(컷 초반 강한 줌인) / `"punch"`(반전용 빠른 임팩트 줌) / `"flash"`(시작 0.18초 흰색 플래시) / `"shake"`(시작 0.25초 미세 흔들림).
- 컷별 `"sfx"`: `""`(기본) / `"whoosh"` / `"pop"` / `"punch"` — 그 컷이 시작하는 순간에 효과음이 깔립니다(자동 컷 전환 whoosh와 겹치면 자동 것은 생략).

- `"bgm": false` 를 넣으면 배경음악·효과음 없이 나레이션만 렌더합니다(`--no-bgm` 옵션과 같음).
- `"template": "community"` 면 커뮤니티 썰 스킨으로 렌더합니다(기본값 `default`). `"board_name"`(기본 `썰랄라`), `"kicker"`(헤더 아래 한 줄), `"time"`·`"comments"`·`"views"`·`"likes"`(없으면 자동)를 함께 쓸 수 있습니다.
  `"body_reveal"`(기본 `true`)은 본문을 TTS 타이밍에 맞춰 줄 단위로 보여 주고, `"count_up"`(기본 `true`)은 우상단 조회·추천 숫자를 조금씩 올립니다 — 둘 다 `false` 로 끌 수 있습니다.
- 컷에 `"image_url": "https://…"` 을 넣으면 AI 이미지 대신 **그 상품 미디어**가 배경이 됩니다.
  사진(.jpg/.png/.webp) 은 물론 **움직이는 GIF · 짧은 영상(.mp4/.mov/.webm)** 도 됩니다(원본 소리는 지우고 컷 길이만큼 반복).
  `"image_fit": "blur"`(기본 — 어두운 블러 배경 위 가운데 둥근 카드) 또는 `"fill"`(9:16 화면 꽉 채움).
  `blur` 는 사진·GIF·영상 모두 카드 안에서 움직입니다(정지 사진은 카드 내부 줌/패닝).
- 나레이션에 `**단어**` 처럼 별표 두 개를 쓰면 그 단어만 **노란색(#FFD400)** 으로 강조되고, 목소리(TTS)는 별표를 뺀 문장으로 읽습니다. 마크업이 없어도 `18,700원`·`45종` 같은 숫자+단위는 자동으로 노란색이 됩니다.
  쇼핑 예시는 `samples/payload_shop.json` 에 있습니다.

`output/`에 `shorts_final.mp4`, `thumbnail.jpg`, `manifest.json`이 생성됩니다.

---

## 5. 폴더 구조

```
docs/index.html                     스튜디오 웹앱 (GitHub Pages)
docs/demo/sample.mp4                예시 결과 영상 (스튜디오 “예시 영상” 버튼)
scripts/render_shorts.py            렌더러 (edge-tts + ffmpeg + Pillow)
scripts/make_audio_assets.py        BGM·효과음 생성기 (assets/audio 를 다시 만들 때)
assets/audio/bgm_lofi.wav           30초 로파이 루프 BGM (직접 생성)
assets/audio/sfx_whoosh.wav         컷 전환 효과음
assets/audio/sfx_punch.wav          반전 컷 진입 “쿵” 효과음 (직접 생성)
workflow_templates/render-shorts.yml GitHub Actions 워크플로 (웹에서 복사)
assets/fonts/NanumGothic-*.ttf      한국어 폰트 (OFL)
samples/payload_sample.json         로컬 테스트용 예시(6컷 썰)
samples/payload_shop.json           쇼핑/리뷰 예시(5컷 · 상품 사진 URL 포함)
samples/payload_community.json      🩵 커뮤니티 썰 스킨 예시(4컷)
samples/payload_dialogue.json       🗣️ 대화형 다중 보이스 + 반전 연출 예시(6컷)
```

---

## 6. 문제 해결

| 증상 | 원인 / 해결 |
|---|---|
| `렌더 워크플로 파일이 없습니다 (404)` | 위 **②** 단계를 하지 않은 상태입니다. 파일을 만들고 다시 시도하세요. |
| `토큰 권한 부족 (403)` | 토큰에 **Actions: Read and write** 권한이 없습니다. 토큰을 다시 만드세요. |
| 렌더가 실패로 끝남 | Actions 로그 확인. 대부분 네트워크 일시 오류 → 다시 렌더. |
| AI 대본 생성 실패(503) | Gemini 무료 한도/혼잡. 자동으로 `2.5 → 2.0 → 1.5` 모델로 재시도하고, 그래도 안 되면 직접 쓰기. |
| 배경이 어둡기만 함 | Pexels 키가 없고 이미지 서비스가 모두 혼잡한 경우입니다. Pexels 무료 키를 넣으면 해결됩니다. |
| 아이폰에서 4단계 영상이 저장이 안 됨 | 릴리즈 MP4는 GitHub이 CORS 헤더 없이 내려주기 때문에 웹에서 파일을 직접 받아 사진첩에 넣을 수 없습니다. **📲 저장** → 열린 재생 화면에서 **공유(□↑) → 비디오 저장**을 쓰거나, **⬇ 파일로 저장**으로 파일 앱에 받으세요. |
| 📂 최근 완성 영상이 비어 있음 | 아직 렌더(릴리즈)가 없거나 ⚙ 설정의 GitHub 토큰·저장소가 다릅니다. 이 브라우저에 남은 기록이 있으면 그걸로 대신 보여줍니다. |
| 자막이 □로 보임 | `assets/fonts/NanumGothic-Bold.ttf`가 있는지 확인. 없으면 워크플로가 `fonts-noto-cjk`를 설치합니다. |

---

## 라이선스

- 나눔고딕: SIL Open Font License 1.1 (`assets/fonts/OFL.txt`)
- Pollinations.ai · Pexels 이미지: 각 서비스 약관을 따릅니다.
