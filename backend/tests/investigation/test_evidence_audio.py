"""공개 합성 자료에만 음성 증거를 추가해 권한 경계를 확인한다."""
import json
from shutil import copytree

import pytest
from fastapi.testclient import TestClient

from app.scenario.assets import read_audio
from app.scenario.loader import load_package
from .helpers import SYN, make_env, new_game

# 44.1 kHz, 128 kb/s MPEG-1 Layer III, 빈 프레임 두 개.
SAMPLE = (bytes.fromhex("fffb9000") + bytes(413)) * 2


def episode(tmp_path, audio="private/clip.mp3"):
    path = copytree(SYN, tmp_path / "scenarios" / SYN.name)
    src = path / "variants/5.json"
    data = json.loads(src.read_bytes())
    ev = next(e for e in data["evidence"] if e["id"] == "ev-atrium-photo")
    ev["content"].update(interaction="audio", audio=audio, audioCaption="합성 자막", transcript="기록 · 합성 자막")
    src.write_text(json.dumps(data), encoding="utf-8")
    (path / "assets/private/clip.mp3").write_bytes(SAMPLE)
    return path


def test_audio_has_same_boundary_as_image(tmp_path):
    path = episode(tmp_path)
    app, clock = make_env(tmp_path, path.parent)
    with TestClient(app) as client:
        g = new_game(client, app, clock, SYN.name, path)
        a, b = g.players[:2]
        ref = g.ref("ev-atrium-photo")
        url = f"/api/rooms/{g.code}/assets/audio/{ref}"
        g.goto("r-inv1")
        assert client.get(url).status_code == 401
        assert client.get(url, headers=a.h).status_code == 404
        g.inv(a, "atrium")
        item = next(e for e in g.state(a)["evidence"]["mine"] if e["ref"] == ref)
        assert item["content"]["interaction"] == "audio"
        assert item["content"]["audioUrl"] == url
        assert item["content"]["audioCaption"] == "합성 자막"
        assert "clip.mp3" not in str(item)
        assert url not in str(g.state(b))
        assert client.get(url, headers=b.h).status_code == 404
        assert client.get(url.replace(ref, "ev-atrium-photo"), headers=a.h).status_code == 404
        res = client.get(url, headers=a.h)
        assert res.status_code == 200 and res.content == SAMPLE
        assert res.headers["content-type"] == "audio/mpeg"
        assert res.headers["cache-control"] == "private, no-store"
        g.share(a, ref)
        assert client.get(url, headers=b.h).content == SAMPLE
        (path / "assets/private/clip.mp3").write_bytes(SAMPLE[:-1])
        assert client.get(url, headers=a.h).status_code == 404


def test_audio_private_only(tmp_path):
    path = episode(tmp_path, "public/clip.mp3")
    assert any(i.code == "ASSET_WRONG_FOLDER" for i in load_package(path).issues)


@pytest.mark.parametrize("data", [b"", b"ID3", SAMPLE[:-1], SAMPLE + bytes(5 * 1024 * 1024)])
def test_invalid_audio(tmp_path, data):
    path = tmp_path / "bad.mp3"
    path.write_bytes(data)
    with pytest.raises(ValueError):
        read_audio(path)
