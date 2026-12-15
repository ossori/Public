# 오소리 국장 레이더

직장인 주식 이슈 · DART공시 · 배당 3초 요약

- 이슈 피드 / DART 공시 레이더 / 검색·테마 / 관심종목 / 종목 상세 분석 리포트
- GitHub Actions가 20분마다 `scripts/build.py`를 실행해 데이터를 모으고 GitHub Pages로 공개합니다.

## 데이터 출처
- 공시 레이더·재무제표·주식수·CB/BW/유상증자: DART OpenAPI (Secret `DART_API_KEY`)
- 시세·일봉·외국인/기관 수급·테마·업종: 네이버 증권
- 기업개요·매출구성·컨센서스: FnGuide
- 뉴스: 네이버 증권 종목뉴스, Google 뉴스 RSS

## 설정
- `watchlist.txt`: 항상 상세 분석할 종목코드
- 환경변수 `RADAR_START`(기본 20261201), `MOVERS_PER_SIDE`, `MAX_UNIVERSE`

투자 참고용이며 투자 권유가 아닙니다.
