"""Age of a generated data file, read from its `generated_at` stamp anywhere in the file.

    python data_age.py data.js            prints whole hours (99 if the stamp is missing or unreadable)
    python data_age.py --minutes live-data.js   prints whole minutes (9999 if unreadable)

Used by watchdog.yml, live.yml and refresh.yml. The whole file is read on purpose: the stamp sits
thousands of bytes in (about 8.5k today and it moves), so a fixed-size read silently gave "99h old"."""
from __future__ import annotations
import re, sys
from datetime import datetime, timezone

UNREADABLE_HOURS = 99
UNREADABLE_MINUTES = 9999
_STAMP = re.compile(r'"generated_at"\s*:\s*"(\d{4}-\d\d-\d\d)[ T](\d\d:\d\d)')


def age_seconds(text, now=None):
    """Seconds since the first `generated_at` stamp in `text` (UTC), or None if there is none."""
    m = _STAMP.search(text)
    if not m:
        return None
    try:
        t = datetime.strptime(f"{m.group(1)} {m.group(2)}", "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return ((now or datetime.now(timezone.utc)) - t).total_seconds()


def age_hours(text, now=None):
    s = age_seconds(text, now)
    return UNREADABLE_HOURS if s is None else int(s // 3600)


def age_minutes(text, now=None):
    s = age_seconds(text, now)
    return UNREADABLE_MINUTES if s is None else int(s // 60)


def main(argv):
    minutes = "--minutes" in argv
    paths = [a for a in argv if not a.startswith("--")]
    try:
        text = open(paths[0], encoding="utf-8").read()
    except (IndexError, OSError):
        text = ""
    print(age_minutes(text) if minutes else age_hours(text))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
