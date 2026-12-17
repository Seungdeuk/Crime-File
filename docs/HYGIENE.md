# 저장소 위생 (HYGIENE)

이 저장소는 **Public** 이다. 본편(비공개) 시나리오, 시나리오 작성 키트 ZIP, 비밀·DB 파일은 절대 커밋하지 않는다.
비공개 시나리오는 `private_scenarios/`(Git 무시) 또는 `SCENARIO_DIR` 이 가리키는 저장소 밖 경로에 둔다.
SQLite 개발에는 Docker가 필요 없다. PostgreSQL 회귀 검사는 전용 Docker 인스턴스를 사용한다.

## 업로드 전 추가 검사

루트에서 `python tools/audit_secrets.py --history --dist`를 실행하면 작업 파일, 스테이징한 Git 객체, 모든 로컬 참조의 이력과 프런트엔드 빌드를 구분해 집계한다. DB 연결 문자열, 키와 토큰, 현재 계정의 개인 경로 등 알려진 텍스트 패턴을 찾는다. 원문과 파일명은 출력하지 않는다. 일치하면 종료 코드 1, 검사 실패는 2다. 바이너리 내부나 의미상 비공개인 본문까지 판정하는 검사는 아니다.

기존 이력에서 개인 경로 1건을 확인했다. 이력 처리 방침을 검토하기 전에는 원격에 올리지 않는다. 훅과 매니페스트 검사는 그대로 유지한다. 기존 추적 파일은 ignore 규칙을 추가해도 계속 추적되므로 변경 목록을 별도로 확인한다.

루트 Docker 및 GCP 소스 업로드 컨텍스트는 기본 차단이다. Compose는 `deploy/postgres/Dockerfile.dockerignore`로 빌드 허용 목록을 정한다. 로컬 프로토타입 보관본, 외부 시나리오와 백업은 포함하지 않는다.

## 무엇을 검사하나 (`python tools/check_repo_hygiene.py`)

파일 **이름·크기·해시만** 보며 내용은 읽어서 출력하지 않는다. 대상은 추적 중인 파일과 `git add .` 하면 들어갈 미추적 파일이다.

| 검사 | 설명 |
| --- | --- |
| 비공개 경로 | 경로에 `private_scenarios`, `scenarios_private`, `private-scenarios` 포함 (대소문자 무시) |
| 금지 형식 | zip/7z/rar/tar/gz 등 압축, `.bak`, DB(`.db`, `.sqlite*`), `.pem`, `.key` |
| 환경 파일 | `.env`, `.env.*` (`.env.example` 만 허용) |
| 작성 키트 | 경로 어디든 이름이 `scenario-authoring-kit` 로 시작하는 파일·폴더 |
| 허용 목록 | `backend/scenarios/` 아래는 `PUBLIC_ALLOWLIST` 에 적힌 폴더만 (폴더 이름 기준) |
| 내용 매니페스트 | 허용 폴더의 모든 파일이 `PUBLIC_MANIFEST.sha256` 에 있고 해시가 같아야 함. 추가·누락·변경 모두 실패 |
| 크기 | `backend/scenarios/` 아래 5 MB 초과 파일 실패 |
| ignore 규칙 | `.gitignore`/`.dockerignore` 필수 패턴, 매니페스트 파일이 무시되지 않을 것 |
| `--history` | 모든 ref 의 전체 이력(`git log --all -m --name-only`)에서 위 경로 규칙을 적용. 이미 삭제된 파일도 검출 |

허용 목록은 폴더 **이름**만 보므로, 같은 이름 폴더에 비공개 내용을 넣는 실수는 매니페스트(내용 해시)가 막는다.

## 설치 (pre-commit 훅)

저장소는 훅을 자동 설치하지 않는다. 클론마다 한 번 실행한다.

```powershell
powershell -ExecutionPolicy Bypass -File tools/install_hooks.ps1   # Windows
```
```sh
sh tools/install_hooks.sh                                           # Git Bash / macOS / Linux
```

둘 다 `git config core.hooksPath tools/hooks` 를 설정하며 여러 번 실행해도 안전하다 (이미 설정되어 있으면 변경 없음). 훅은 `backend/.venv` 의 python(Windows·Linux), 저장소 루트 `.venv`, 그다음 `python`, `py -3`, `python3` 순으로 찾아 실제로 실행되는 첫 번째를 쓰고, 검사 실패 또는 python 없음이면 커밋을 중단한다.

## 우회 저항: CI 가 최종 권한이다

`git commit --no-verify` 나 훅 미설치로 로컬 검사는 건너뛸 수 있다. 그래서 `.github/workflows/ci.yml` 의 `hygiene` 잡이 모든 push·pull_request 에서 같은 검사와 `--history` 를 실행하고 실패하면 워크플로가 실패한다. 브랜치 보호에서 `hygiene` 를 필수 상태 검사로 지정할 것을 권한다. 단, Public 저장소에 한 번 push 된 내용은 CI 가 실패해도 이미 공개된 것이므로 **push 전에** 막는 것이 핵심이다 (훅 설치).

## 매니페스트 갱신

공개 시나리오(EP.00 등)를 의도적으로 바꾸거나 새 공개 폴더를 `PUBLIC_ALLOWLIST` 와 `.gitignore`/`.dockerignore` 예외에 추가한 뒤:

```sh
python tools/check_repo_hygiene.py --update-manifest
git diff backend/scenarios/PUBLIC_MANIFEST.sha256   # 변경된 파일이 의도한 것인지 확인
```

변경된 파일 이름(추가/변경/제거)만 출력한다. 텍스트 파일은 CRLF 를 LF 로 정규화한 뒤 해시하므로 Windows `autocrlf` 에 영향받지 않고, 바이너리(PNG 등)는 원본 그대로 해시한다. 갱신 결과를 리뷰 없이 커밋하지 말 것.

## 비공개 시나리오를 실수로 커밋했다면

1. **멈춘다. push 하지 않는다.** 아직 push 전이라면 외부 유출은 없다.
2. push 전이고 마지막 커밋 하나뿐이면 `git reset --soft HEAD~1` 후 파일을 `git restore --staged` 로 내리고 `private_scenarios/` 로 옮긴다.
3. 여러 커밋에 걸쳐 있으면 `git filter-repo --path <경로> --invert-paths` 로 이력에서 제거한다 (`git filter-repo` 는 이력을 다시 쓰므로 먼저 저장소를 통째로 백업한다. BFG 도 가능하나 설정 실수 위험이 있으니 결과를 `python tools/check_repo_hygiene.py --history` 로 반드시 재확인한다). 이력 재작성은 협업자의 클론과 열린 PR 에 영향을 주므로 팀에 알린다.
4. 이미 push 했다면 이력 재작성만으로는 부족하다. 포크·캐시·클론에 남을 수 있으니 해당 시나리오는 유출된 것으로 보고 저장소 관리자에게 알리며, 필요하면 GitHub Support 에 캐시된 뷰 제거를 요청하고 시나리오 내용 교체를 검토한다.
5. 비밀번호·키 교체는 필요 없다 (이 저장소에는 비밀이 없다는 전제). 단, `.env` 류를 커밋했다면 그 값은 교체한다.

## 한계

- 훅은 우회 가능하고, CI 는 push 이후에 동작한다.
- 매니페스트는 공개 폴더의 **변경 통제**이지 내용 심사가 아니다. 갱신 시 사람이 diff 를 봐야 한다.
- `--history` 는 현재 `PUBLIC_ALLOWLIST` 기준이다. 과거에 허용했다가 지운 폴더는 이력에서 위반으로 보일 수 있다.
- 이름이 평범한 파일에 비공개 텍스트를 넣는 경우는 허용 폴더 밖에서는 감지하지 못한다.
