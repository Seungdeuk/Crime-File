# CRIME FILE 친구 초대

## 게임을 열 때

1. Windows PC에서 `Start-QuickTunnel.cmd`를 더블클릭한다. 처음에는 실행 파일 검증, 화면 빌드, 외부 연결 확인에 몇 분 걸릴 수 있다. 이미 실행 중이면 현재 상태만 표시한다.
2. **친구용 접속 주소**가 표시되면 그 주소를 휴대폰으로 열고 방을 만든다. **외부 연결 대기 중**이면 잠시 후 `Status-QuickTunnel.cmd`로 확인한다.
3. 같은 방에 들어올 친구에게 대기실의 초대 링크나 QR 코드를 보낸다. 접속 주소는 공개 인터넷에서 열리므로 필요한 사람에게만 전달한다. 참가자별 복구 코드는 각자 보관한다.
4. 실행 창은 닫아도 된다. 플레이 중에는 PC와 인터넷 연결을 유지하고 절전 모드 진입을 피한다.
5. 게임이 끝나면 `Stop-QuickTunnel.cmd`로 서버와 터널을 함께 종료한다.

[Cloudflare Quick Tunnel 안내](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)에서 설명하는 임시 주소를 사용한다. 종료 후 다시 시작하면 주소가 바뀐다. 새 주소에서는 브라우저가 이전 로그인 정보를 자동으로 가져오지 못하므로 새 초대 링크와 각자의 복구 코드가 필요할 수 있다.

## 접속이 끊겼을 때

- 우선 같은 휴대폰의 같은 브라우저로 기존 방을 다시 연다. PC에서 `Status-QuickTunnel.cmd`로 외부 연결을 확인한다.
- 터널이 정상이고 게임 서버만 재시작할 때는 `Restart-QuickTunnel.cmd`를 사용한다. 참가자 연결이 잠시 끊기며 주소와 저장된 진행 상태는 유지된다. 이전 실행기로 이미 열려 있던 세션은 보호를 위해 이 명령을 거부한다.
- 터널 자체가 종료됐다면 `Start-QuickTunnel.cmd`로 다시 열고 새 주소를 공유한다. 발급 한도 안내가 나오면 잠시 뒤 다시 시도한다.
- 네 명령 모두 뒤에 `--quiet`를 붙이면 완료 후 키 입력을 기다리지 않는다.

## 저장 위치와 실행 환경

이 PC의 Windows x64 개발 환경과 `backend\.venv`의 Python 3.11 이상, Node.js와 설치된 프런트엔드 의존성을 사용한다. 처음 시작할 때 공식 cloudflared 실행 파일을 내려받아 지정된 SHA-256과 비교한다. 서버는 로컬 루프백에만 바인딩하며 React 빌드와 API 및 WebSocket을 한 포트에서 제공한다.

친구용 방과 서버 키는 `%LOCALAPPDATA%\CrimeFile\QuickTunnel\play`의 `rooms.db`와 `server_secret.txt`에 유지된다. 기존 로컬 개발용 DB와 분리된다. 백업할 때는 서버 종료 후 이 폴더와 별도 보관한 비공개 시나리오 원본을 함께 보존한다. DB와 키를 공유하지 않는다. 진행 중에는 `private_scenarios`가 가리키는 패키지를 변경하지 않는다.

## 개발자용 합성 시험

저장소 루트의 PowerShell에서 실행한다. 합성 자료 준비는 최초 한 번만 필요하다. 시험 서버는 `qa` 폴더에 별도 DB와 키를 사용한다. 스크립트에는 반드시 **합성 시험 전용**으로 표시된 주소를 입력한다.

```powershell
backend\.venv\Scripts\python.exe -B tools\browser_e2e\prepare_tunnel_qa.py
backend\.venv\Scripts\python.exe -I -B deploy\windows\quick_tunnel.py start --qa
$qaUrl = Read-Host "합성 시험 전용 주소"
node tools/browser_e2e/tunnel_smoke.mjs $qaUrl
node tools/browser_e2e/tunnel_puzzle.mjs $qaUrl
backend\.venv\Scripts\python.exe -I -B deploy\windows\quick_tunnel.py stop --qa
```
