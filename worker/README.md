# 관심종목 자동 상세 분석 중계 서버 설정 (한 번만)

전용 링크(`?me=1`)에서 ☆로 종목을 추가하면, 이 중계 서버가 GitHub에 "watchlist-sync" 이슈를 대신 만들어
상세 분석 목록(`analyze_extra.txt`)에 자동으로 넣어 줍니다. 버튼을 누를 필요가 없어집니다.

## 1. GitHub 토큰 만들기 (이 저장소, 이슈 권한만)
1. https://github.com/settings/personal-access-tokens/new 열기
2. Token name: `osori-sync`, Expiration: 1년(원하는 기간)
3. Repository access: **Only select repositories** → `ossori/Public`
4. Permissions → Repository permissions → **Issues: Read and write** (다른 권한은 건드리지 않기)
5. Generate token → 나온 값 복사 (`github_pat_...`)

## 2. Cloudflare Worker 만들기 (무료)
1. https://dash.cloudflare.com 가입/로그인
2. Workers & Pages → Create → Worker → 이름 `osori-sync` → Deploy
3. Edit code → 기존 코드를 지우고 `worker/sync-worker.js` 내용을 붙여넣기 → Deploy
4. Worker 화면 → Settings → Variables and Secrets → Add → Type: **Secret**, Name: `GH_TOKEN`, Value: 1번 토큰 → Deploy
5. 상단에 보이는 주소(`https://osori-sync.<이름>.workers.dev`)를 Claude에게 알려주기

토큰은 Cloudflare 비밀값으로만 보관되고 사이트·저장소에는 들어가지 않습니다.
