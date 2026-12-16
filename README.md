# 마라톤 캘린더

roadrun.co.kr(마라톤 온라인 일정)의 대회 일정을 자동으로 모아서 달력으로 보여주는 웹페이지입니다.
PC에 아무것도 설치하지 않고 **GitHub에서 무료로** 운영할 수 있습니다.

## 방법 A. 설치 없이 웹으로 (GitHub, 추천)
1. GitHub 가입 후 오른쪽 위 **+ → New repository** 로 새 저장소를 만듭니다. (예: `marathon-calendar`, Public)
2. 저장소 화면의 **Add file → Upload files** 에 이 폴더 안의 파일을 전부 끌어다 놓고 **Commit** 합니다.
   - `.github` 폴더는 숨김 폴더라 안 보일 수 있습니다. 안 올라가면 **Add file → Create new file** 에서
     파일 이름을 `.github/workflows/update.yml` 로 입력하고 내용을 붙여넣으세요.
3. **Settings → Pages** 에서 Source를 **Deploy from a branch**, Branch를 **main / (root)** 로 저장합니다.
4. **Actions** 탭 → `update-races` → **Run workflow** 를 한 번 눌러 첫 수집을 실행합니다.
5. 1~2분 뒤 `https://<내 아이디>.github.io/marathon-calendar/` 에서 달력을 볼 수 있습니다.

이후에는 6시간마다 자동으로 수집되고, 주소만 열면 항상 최신 일정이 보입니다. (휴대폰, 스마트 TV 브라우저도 가능)

## 방법 B. 내 PC에서 실행
```bash
pip install -r requirements.txt
python scraper.py -v          # races.json 갱신
python -m http.server 8000    # 그다음 브라우저에서 http://localhost:8000
```
※ index.html 을 더블클릭해서 열면 브라우저 보안 때문에 races.json 을 읽지 못합니다.

## 파일
- `index.html` : 달력 화면 (races.json 을 읽어서 표시)
- `races.json` : 수집 결과
- `scraper.py` : 수집기. 올해와 내년 일정을 연도별로 요청하고, 접수기간은 대회 상세 페이지에서 읽습니다.
- `detail_cache.json` : 한 번 읽은 상세 정보 저장 (같은 대회를 반복 요청하지 않도록)
- `.github/workflows/update.yml` : 6시간마다 자동 수집

## 참고
- 사이트 기본 목록은 '이번 달'만 보여주므로, 연도 검색(`syear_key`)으로 해마다 따로 요청합니다.
- 접수 상태는 목록의 '접수중' 표시를 우선 사용하고, 접수 시작/마감일은 상세 페이지에서 가져옵니다.
- 개인 용도이며, 사이트에 부담이 가지 않도록 요청 간격을 두고 있습니다.
