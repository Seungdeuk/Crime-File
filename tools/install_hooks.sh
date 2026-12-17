#!/bin/sh
# git hooks 경로를 tools/hooks 로 설정한다 (idempotent).
root=$(git rev-parse --show-toplevel 2>/dev/null) || { echo "git 저장소 안에서 실행하세요." >&2; exit 1; }
cd "$root" || exit 1
current=$(git config --local --get core.hooksPath 2>/dev/null)
if [ "$current" = "tools/hooks" ]; then
  echo "이미 설정됨: core.hooksPath = tools/hooks (변경 없음)"
else
  git config core.hooksPath tools/hooks || exit 1
  echo "설정함: core.hooksPath = tools/hooks (이전 값: ${current:-없음})"
fi
chmod +x tools/hooks/pre-commit 2>/dev/null || true
git update-index --chmod=+x tools/hooks/pre-commit 2>/dev/null || true
echo "완료. 이제 커밋 때마다 tools/check_repo_hygiene.py 가 실행됩니다."
