# 글로벌 환율 대시보드 V1.0
Python 3.12 표준 라이브러리만 사용. ECB 유로 기준 일별 고시환율을 교차 계산(실시간 또는 서울 종가 아님). JPY는 100엔 기준.

## 설치
1. GitHub에서 공개 저장소 `global-fx-dashboard` 생성. 개인 자산, 거래 내역, 비밀키를 넣지 마세요.
2. ZIP 압축 해제 후 VS Code에서 폴더 열기. 터미널에서 아래 명령 실행(OWNER는 본인 계정명으로 교체).
```sh
git init
git add .
git commit -m "Initial FX dashboard"
git branch -M main
git remote add origin https://github.com/OWNER/global-fx-dashboard.git
git push -u origin main
```
3. 저장소 Settings > Pages > Build and deployment > Source를 GitHub Actions로 선택. Actions 권한 및 환경 배포 제한도 확인.
4. Actions > Weekly FX update > Run workflow 실행. 성공 후 Settings > Pages에 표시되는 실제 URL 접속.
5. 매주 월요일 09:07 KST 실행(정각 혼잡 회피, 지연 가능). 공개 저장소 장기 비활동 시 예약이 비활성화될 수 있으므로 확인.

## 로컬 검증
`python -m unittest discover -s tests` 후 `python update.py` 실행(인터넷 필요). `python -m http.server 8000 --directory docs` 실행 후 http://localhost:8000 접속.

## 계산 및 한계
5/21 거래일 변동률, 20/60/120/200 거래일 SMA, Wilder RSI, 1/3/5년 관측치 백분위, 최근 20일 최저/최고(지지저항 후보). 전망은 최근 252개 수익률의 연율화 변동성으로 현재가 × exp(±변동성 × sqrt(기간))을 계산한 무추세 시나리오. 3년은 특히 불확실. 금리·기관 전망을 반영하지 않음. 매매 구간은 현재가 대비 고정 비율 예시이며 검증된 적정 가격이 아님. 매수 비중은 신규 예산, 매도 비중은 최초 매도 대상 잔액 기준. 매주 구간이 움직이므로 실제 실행 기준은 별도 고정. 1년 백분위 20 이하 및 20일 평균 이상이면 분할매수 검토, 80 이상 및 평균 미만이면 분할매도 검토, 나머지 관망. 과거 GPT 전망은 미검증으로 미수록. 정책·경제지표·기관 전망 자동 수집 및 AI 해석은 후속 개발 대상. 공식 링크만 제공. 같은 기준일 재실행은 중복 방지. 수집 실패 시 배포하지 않으며 기존 페이지 유지; 화면에 오래된 자료 표시. Actions 실패 여부 확인 필요.

## GPT 협업
매주 페이지의 최신 수치와 이력 표를 복사해 GPT에 전달하고, 최신 중앙은행 정책·기관 전망을 원문 확인한 후 시나리오와 매매 구간을 재평가하도록 요청. 이 단계는 수동이며 GPT 예약 불필요. 실제 배포 및 1~2주 검증 후 기존 GPT 예약을 중단하세요.
