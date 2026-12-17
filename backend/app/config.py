"""환경 설정. 시나리오 위치(SCENARIO_DIR)를 결정한다."""
import os
from pathlib import Path
from typing import Mapping

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PUBLIC_DIR = REPO_ROOT / "backend" / "scenarios"
DEFAULT_PRIVATE_DIR = REPO_ROOT / "private_scenarios"


def scenario_roots(env: Mapping[str, str] | None = None) -> list[Path]:
    """시나리오를 읽어올 폴더 목록.

    - `SCENARIO_DIR` 가 있으면 **그 값만** 사용한다 (OS 경로 구분자 `;`/`:` 로 여러 개 가능).
    - 없으면 공개 예시(`backend/scenarios`) + 존재하는 경우 `private_scenarios/` 를 사용한다.
    """
    env = os.environ if env is None else env
    raw = env.get("SCENARIO_DIR", "").strip()
    if raw:
        return [Path(p).expanduser() for p in raw.split(os.pathsep) if p.strip()]
    roots = [DEFAULT_PUBLIC_DIR]
    if DEFAULT_PRIVATE_DIR.is_dir():
        roots.append(DEFAULT_PRIVATE_DIR)
    return roots
