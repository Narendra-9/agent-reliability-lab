import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from find_keys import find_keys


def test_a_key_is_found_even_after_it_was_deleted(tmp_path):
    def git(*words):
        subprocess.run(["git", "-C", tmp_path, "-c", "user.name=a", "-c", "user.email=a@example.com", *words],
                       check=True, capture_output=True)

    git("init")
    settings = tmp_path / "settings.txt"
    for text in ("nothing here", "KEY=" + "sk-or-" + "v1-" + "0" * 40, "clean again"):
        settings.write_text(text)
        git("add", ".")
        git("commit", "-m", "x")
    assert [file for _, file in find_keys(tmp_path)] == ["settings.txt"]
