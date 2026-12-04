import json
import subprocess
import sys
from pathlib import Path

from wordstat import main

ROOT = Path(__file__).resolve().parents[1]


def write(tmp_path, text):
    p = tmp_path / "in.txt"
    p.write_text(text)
    return str(p)


def test_counts_and_orders(tmp_path, capsys):
    assert main([write(tmp_path, "the cat and The dog and the bird")]) == 0
    assert capsys.readouterr().out.splitlines() == ["the 3", "and 2", "bird 1", "cat 1", "dog 1"]


def test_top(tmp_path, capsys):
    assert main([write(tmp_path, "a a b b c"), "--top", "2"]) == 0
    assert capsys.readouterr().out.splitlines() == ["a 2", "b 2"]


def test_apostrophes_and_punctuation(tmp_path, capsys):
    main([write(tmp_path, "Don't stop. Don't!"), "--top", "1"])
    assert capsys.readouterr().out.strip() == "don't 2"


def test_json(tmp_path, capsys):
    main([write(tmp_path, "x y x"), "--json", "--top", "2"])
    assert json.loads(capsys.readouterr().out) == [{"word": "x", "count": 2}, {"word": "y", "count": 1}]


def test_missing_file(tmp_path, capsys):
    assert main([str(tmp_path / "nope.txt")]) == 2
    assert "nope.txt" in capsys.readouterr().err


def test_bad_top(tmp_path):
    assert main([write(tmp_path, "a"), "--top", "0"]) == 2
    assert main([write(tmp_path, "a"), "--top", "x"]) == 2


def test_empty_file(tmp_path, capsys):
    assert main([write(tmp_path, "")]) == 0
    assert capsys.readouterr().out == ""


def test_runs_as_a_script(tmp_path):
    r = subprocess.run([sys.executable, str(ROOT / "src" / "wordstat.py"), write(tmp_path, "q q r")], capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0 and r.stdout.splitlines() == ["q 2", "r 1"]
