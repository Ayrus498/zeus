"""The .deb must run on a machine that has none of the software the app needs except what apt installs for it: its own Python, every dependency as wheels (the backend's and the document converter's), no network."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CONF = json.loads((ROOT / "src-tauri" / "tauri.conf.json").read_text())["bundle"]


def test_the_package_carries_its_python_and_all_wheels():
    res = CONF["resources"]
    assert res["../build/python"] == "python" and res["../build/wheelhouse"] == "wheelhouse"
    assert "../backend/requirements-docs.txt" in res and "../backend/requirements.txt" in res


def test_the_package_does_not_need_the_systems_python():
    deps = " ".join(CONF["linux"]["deb"]["depends"])
    assert "python3" not in deps and "venv" not in deps
    assert "zenity" in deps and "libwebkit2gtk-4.1-0" in deps and "xdg-utils" in deps          # what apt installs for the app


def test_postinst_builds_the_environment_from_the_bundled_python_and_wheels():
    text = (ROOT / "packaging" / "debian" / "postinst").read_text()
    assert '$RES/python/bin/python3' in text and "--no-index" in text and '--find-links "$RES/wheelhouse"' in text
    assert text.index("$RES/python/bin/python3") < text.index("command -v python3")           # the bundled Python first, the system's only as a fallback


def test_the_wheelhouse_holds_the_backend_and_the_document_converter_for_the_bundled_python():
    text = (ROOT / "packaging" / "make-wheelhouse.sh").read_text()
    assert "requirements-docs.txt" in text and "build/python/bin/python3" in text and "--no-index" in text
    env = (ROOT / "packaging" / "python-standalone.env").read_text()
    assert re.search(r"^PBS_SHA256=[0-9a-f]{64}$", env, re.M) and re.search(r"^PY_VERSION=3\.\d+\.\d+$", env, re.M)
    assert "sha256sum -c" in (ROOT / "packaging" / "fetch-python.sh").read_text()              # the downloaded Python is verified
    build = (ROOT / "packaging" / "build-deb.sh").read_text()
    assert build.index("fetch-python.sh") < build.index("make-wheelhouse.sh")


def test_the_document_converter_installs_from_the_bundled_wheels_first(tmp_path, monkeypatch):
    from app.documents import service
    seen = []

    def fake_run(cmd, **kw):
        seen.append(cmd)
        target = Path(cmd[cmd.index("--target") + 1])
        (target / "markitdown-0.1.dist-info").mkdir(parents=True)
        return type("P", (), {"returncode": 0, "stderr": b""})()
    wh = tmp_path / "wheelhouse"
    wh.mkdir()
    monkeypatch.setattr(service, "WHEELHOUSE", wh)
    monkeypatch.setattr(service, "DOCS_DIR", tmp_path / "docs-packages")
    monkeypatch.setattr(service.subprocess, "run", fake_run)
    service._install_blocking()
    assert len(seen) == 1 and "--no-index" in seen[0] and str(wh) in seen[0]                  # offline: no download was needed
