"""Look for API keys in every commit. Prints where a key is, never the key itself."""

import re
import subprocess
import sys

KEYS = re.compile(r"sk-(or|proj|ant|svcacct)-[\w-]{16}|sk-[A-Za-z0-9]{32}|gh[pousr]_[A-Za-z0-9]{30}|github_pat_\w{30}"
                  r"|AKIA[0-9A-Z]{16}|AIza[\w-]{30}|hf_[A-Za-z0-9]{30}|-----BEGIN [A-Z ]*PRIVATE KEY")


def find_keys(folder="."):
    """(commit, file) for each added line that holds a key."""
    log = subprocess.run(["git", "-C", folder, "log", "--all", "-p", "--no-color", "--format=commit %h"],
                         capture_output=True, check=True).stdout.decode(errors="replace")
    found, commit, file = [], "", ""
    for line in log.split("\n"):
        if line.startswith("commit "):
            commit = line[7:]
        elif line.startswith("+++ "):
            file = line[4:].removeprefix("b/")
        elif line.startswith("+") and KEYS.search(line) and (commit, file) not in found:
            found.append((commit, file))
    return found


if __name__ == "__main__":
    places = find_keys()
    for commit, file in places:
        print(f"There is a key in {file}, commit {commit}. Cancel that key now: deleting the line is not enough.")
    print(f"{len(places)} keys found.")
    sys.exit(bool(places))
