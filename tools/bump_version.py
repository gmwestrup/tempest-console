#!/usr/bin/env python3
"""Set a new Tempest Console version and roll the changelog forward.

    python tools/bump_version.py 1.0.1

It does three things:
  1. sets __version__ in tempest_console/__init__.py (the one place the version lives),
  2. updates the version badge in README.md,
  3. in CHANGELOG.md, turns the "## [Unreleased]" notes into "## [1.0.1] - <today>"
     and starts a fresh, empty "## [Unreleased]" section above it.

Then commit and push to main: the Release workflow builds and publishes everything.
"""
import datetime
import pathlib
import re
import sys

root = pathlib.Path(__file__).resolve().parent.parent
if len(sys.argv) != 2 or not re.fullmatch(r"\d+\.\d+\.\d+", sys.argv[1]):
    sys.exit("usage: python tools/bump_version.py X.Y.Z")
new = sys.argv[1]

# 1. the version itself
init = root / "tempest_console" / "__init__.py"
s = init.read_text(encoding="utf-8")
old = re.search(r'__version__ = "([^"]+)"', s).group(1)
init.write_bytes(re.sub(r'__version__ = "[^"]+"', f'__version__ = "{new}"', s).encode("utf-8"))
print(f"version {old} -> {new}")

# 2. README badge
readme = root / "README.md"
s = readme.read_text(encoding="utf-8")
s = re.sub(r"badge/version-[0-9.]+-", f"badge/version-{new}-", s)
s = re.sub(r'alt="Version [0-9.]+"', f'alt="Version {new}"', s)
readme.write_bytes(s.encode("utf-8"))
print("updated README badge")

# 3. changelog
log = root / "CHANGELOG.md"
s = log.read_text(encoding="utf-8")
if f"## [{new}]" in s:
    print(f"CHANGELOG already has a [{new}] section - left as is")
else:
    m = re.search(r"^## \[Unreleased\][^\n]*\n(.*?)(?=^## \[|\Z)", s, re.M | re.S)
    if not m:
        sys.exit("CHANGELOG.md has no '## [Unreleased]' section")
    notes = m.group(1).strip()
    if not notes:
        print("warning: nothing under [Unreleased] - the release notes will be empty")
    today = datetime.date.today().isoformat()
    block = f"## [Unreleased]\n\n## [{new}] - {today}\n\n{notes}\n\n"
    s = s[:m.start()] + block + s[m.end():]
    log.write_bytes(s.encode("utf-8"))
    print(f"CHANGELOG: [Unreleased] -> [{new}] - {today}")

print("\nNext: commit to main and push. The release is built automatically.")
