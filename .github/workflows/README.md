# 호두 세무회계 세금 웹툰 자동 게시

매일 아침 8시에 세금 웹툰 카드뉴스 6장을 인스타그램(@hodu_tax)과 스레드에 자동으로 올립니다.

## 매일 일어나는 일

| 시간 (한국) | 단계 | 하는 일 |
|---|---|---|
| 07:10 무렵 | 대본 | GPT가 오늘의 카드 6장 대본(제목 + 본문 1~3줄), 인스타·스레드 글, 출처, 주의사항을 씁니다. 이미 다룬 주제(`data/history.json`)는 피합니다. |
| | 검수 | Claude가 적용 연도, 한도, 조건, 예외, 사례 계산을 국세청·국가법령정보센터 웹 검색으로 확인합니다. |
| | 수정 | 틀린 곳이 있으면 GPT에 고칠 내용과 근거를 알려 주고 다시 쓰게 합니다. 최대 3번까지 합니다. |
| | 카드 | 카드마다 일러스트를 따로 그리고(캐릭터 참고 이미지 사용), 갈색 배지·색 제목 띠·흰 상자·노란 강조 줄에 굵은 한글을 정확하게 넣습니다. |
| | 로고 | `config/reference/logo_source.png`의 맨 아래 띠(1080×116)를 픽셀 그대로 6장에 덮어쓰고, 카드·합본 모두 원본과 완전히 같은지 비교합니다. |
| | 카드 검수 | Claude가 깨진 글자, 가짜 로고, 가려진 얼굴, 흰 여백을 찾아 그 카드만 다시 만들게 합니다. |
| | 파일 | PNG 6장(1080×1080), 합본(2160×3240), 게시글 MD, ZIP(8개)을 만들고 ZIP 무결성과 크기를 검사합니다. |
| 08:00 | 게시 | 인스타그램과 스레드에 6장짜리 캐러셀로 올립니다. |

**대본 검수를 통과하지 못하면 그날은 게시하지 않습니다.** GitHub가 실패 알림 메일을 보내 줍니다.
그림 생성이 막힌 카드는 단색 대체 배경으로 만들고, 게시글 MD의 "제작 정보"에 표시합니다.

## 만든 파일은 어디에?

- **PNG 6장, 합본, 게시글 MD, ZIP**: Actions 탭 → 그날 실행 → 아래쪽 **Artifacts**에서 내려받기 (90일 보관)
- **게시글과 대본 기록**: 저장소의 `posts/날짜/` 폴더
- **게시용 JPG**: `media` 브랜치 (인스타그램 API는 JPEG만 받아서 게시에는 품질 95 JPG를 씁니다. 매일 덮어씀)

---

## 처음 한 번만 하는 설정

### 1. API 키 만들기

| 키 | 만드는 곳 | 비고 |
|---|---|---|
| OpenAI API 키 | platform.openai.com → API keys | 결제 수단 등록 필요. ChatGPT 구독과 별도로 과금됩니다. 이미지 모델을 쓰려면 조직 인증(Verify Organization)을 요구할 수 있습니다. |
| Anthropic API 키 | console.anthropic.com → API Keys | 결제 수단(크레딧) 등록 필요. claude.ai 구독과 별도입니다. |

### 2. GitHub 저장소 만들기

1. github.com에 가입하거나 로그인합니다.
2. 오른쪽 위 **+ → New repository**를 누릅니다.
3. 이름은 예를 들어 `sejeumtoon`으로 정하고, **Public**을 선택합니다.
   - 인스타그램과 쓰레드가 이미지를 공개 주소로 가져가야 해서 공개 저장소가 필요합니다.
   - 저장소에는 코드, 웹툰 이미지, 대본만 올라갑니다. **토큰과 키는 Secrets에 따로 보관돼 공개되지 않습니다.**
4. 만든 저장소에 이 폴더의 파일을 모두 올립니다. 저장소 화면의 **Add file → Upload files**에 폴더 안의 파일과 폴더를 끌어다 놓으면 됩니다.
   - `.github` 폴더처럼 점(.)으로 시작하는 폴더도 꼭 올려야 합니다.
   - `config/reference/` 폴더(로고 원본, 캐릭터 참고, 대체 배경)도 꼭 올려야 합니다. 없으면 실행이 바로 멈춥니다.

### 3. Secrets 등록 (토큰과 키 넣는 곳)

저장소에서 **Settings → Secrets and variables → Actions → New repository secret**을 누르고 아래 이름 그대로 하나씩 등록합니다.

| 이름 | 값 |
|---|---|
| `OPENAI_API_KEY` | OpenAI API 키 |
| `ANTHROPIC_API_KEY` | Anthropic API 키 |
| `IG_ACCESS_TOKEN` | 인스타그램 토큰 (메모장에 저장한 것) |
| `IG_USER_ID` | `17841480635962496` |
| `THREADS_ACCESS_TOKEN` | 쓰레드 토큰 (메모장에 저장한 것) |
| `GH_PAT` | 아래 4번에서 만드는 GitHub 토큰 |

모두 등록했으면 **메모장 파일은 지우세요.**

### 4. GH_PAT 만들기 (쓰레드 토큰 자동 연장용)

쓰레드 토큰은 60일마다 만료됩니다. 매주 자동으로 연장해서 저장하려면 이 토큰이 필요합니다.

1. GitHub 오른쪽 위 프로필 → **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**
2. Repository access: **Only select repositories**에서 `sejeumtoon` 선택
3. Permissions → Repository permissions → **Secrets: Read and write**
4. 만든 토큰을 `GH_PAT`라는 이름으로 Secrets에 등록

### 5. 첫 시험 실행 (게시 없이)

1. 저장소의 **Actions** 탭 → 처음이면 **I understand... enable** 버튼을 눌러 켭니다.
2. 왼쪽 **세금툰 매일 게시** → **Run workflow**
3. "실제로 게시할까요?"는 **체크하지 않은 채로** 실행합니다.
4. 10~20분 뒤 끝나면 실행 화면 아래 **Artifacts**에서 ZIP을 내려받아 카드 6장과 게시글을 확인합니다.
5. 마음에 들면 다음 날부터 아침 8시에 자동으로 게시됩니다.
6. 자동 게시가 잘 되면 **ChatGPT의 매일 아침 작업은 꺼 주세요.** 같은 주제가 두 번 만들어지지 않게 하기 위해서입니다.

---

## 바꾸고 싶을 때

| 바꿀 것 | 방법 |
|---|---|
| 캐릭터, 말투, 주제, 그림체 | `config/style.md` 수정 |
| 로고 띠 원본 | `config/reference/logo_source.png` (1080×1080, 맨 아래 116픽셀 띠를 그대로 사용) |
| 캐릭터 참고 이미지 | `config/reference/characters.png` (세무사·호두 캐릭터가 나온 글자 없는 그림) |
| 그림 생성 실패 때 쓸 배경 | `config/reference/fallback_art.png` (고정 템플릿 대체 제작) |
| 제목·본문 글꼴 | 원하는 굵은 한글 글꼴 파일을 `config/fonts/title.ttf`로 올리면 우선 사용 |
| 다룬 주제 목록 | `data/history.json` (매일 자동 추가, 직접 추가해도 됨) |
| 게시 시간 | Settings → Secrets and variables → Actions → **Variables** 탭에 `POST_TIME` = `09:00`처럼 등록하고, `.github/workflows/daily.yml`의 cron 시작 시간도 1시간 앞으로 조정 |
| GPT 모델 | Variables에 `OPENAI_TEXT_MODEL`, `OPENAI_IMAGE_MODEL` 등록 (기본값 `gpt-5`, `gpt-image-1`) |
| 하루 쉬기 | Actions → 세금툰 매일 게시 → 오른쪽 위 **…** → **Disable workflow** (다시 켤 때 Enable) |

## 문제가 생기면

- **실패 메일이 왔을 때**: Actions 탭에서 실패한 실행을 눌러 로그를 보면 이유가 한국어로 적혀 있습니다.
- **"검수를 통과하지 못해"**: 그날 주제가 까다로웠던 것입니다. 다음 날 다른 주제로 다시 시도합니다.
- **인스타그램 "API 오류"**: 토큰이 취소됐을 수 있습니다. Meta 개발자 사이트에서 토큰을 새로 만들어 `IG_ACCESS_TOKEN`을 바꿔 주세요.
- **쓰레드 "API 오류"**: 토큰 연장이 실패했을 수 있습니다. Actions → 쓰레드 토큰 자동 연장 기록을 확인하세요.

## 예상 비용 (하루 1편 기준, 대략)

- OpenAI: 대본 + 그림 6~10장 → 하루 수백 원~1천 원대
- Anthropic: 대본 검수(웹 검색 포함) + 그림 검수 → 하루 수백 원대
- GitHub Actions: 공개 저장소는 무료
