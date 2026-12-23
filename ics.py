"""The Important dates list as a calendar (.ics) file, to import into any calendar app.

Only dates that the list shows with nothing to check go in: a full date, no warning, no other
date written for the same item, and a deadline, quiz, test or the like named. An event is all
day unless one clock time stands right beside its date.
"""
import datetime
import hashlib
import re

import dates
import transcript

_TIME = re.compile(
    r"(?<![\d:.])(?:(?P<hour>1[0-2]|0?[1-9])(?:[:.](?P<minute>[0-5]\d))?\s*(?P<half>[ap])\.?m\b\.?"
    r"|(?P<hour24>[01]?\d|2[0-3]):(?P<minute24>[0-5]\d)(?![:\d])"
    r"|(?P<hourh>[01]\d|2[0-3])(?P<minuteh>[0-5]\d)\s*(?:h|hrs?|hours)\b)", re.IGNORECASE)
_AFTER = re.compile(r"\s*[,(@|\-–—]?\s*(?:(?:at|by|before)\s+)?", re.IGNORECASE)
_BEFORE = re.compile(r"\s*,?\s*(?:on\s+|\()?", re.IGNORECASE)
_DASH = r"(?:-|–|—|\bto\b|&|\band\b|\bor\b)"


def certain_time(line, written):
    """(hour, minute) if the line has one clock time, it stands beside the date and it can only
    be read one way. Otherwise None."""
    times = list(_TIME.finditer(line))
    at = line.rfind(written)
    if len(times) != 1 or at < 0 or dates._ZONE.search(line) \
            or re.search(r"\bbetween\b", line, re.IGNORECASE):
        return None
    time = times[0]
    end = at + len(written)
    if time.start() >= end:
        gap, rule = line[end:time.start()], _AFTER
    else:
        gap, rule = line[time.end():at], _BEFORE
    if not rule.fullmatch(gap):
        return None
    # "9am - 11am" or "from 9 to 11:00" is a sitting, not one time.
    if re.match(rf"\s*{_DASH}\s*\d", line[time.end():]) and time.start() >= end:
        return None
    if re.search(rf"(?:\d|[ap]\.?m\.?)\s*{_DASH}\s*$", line[:time.start()], re.IGNORECASE) \
            and not line[:time.start()].rstrip(" -–—").endswith(written):
        return None
    if time["half"]:
        hour, minute = int(time["hour"]), int(time["minute"] or 0)
        if hour == 12 and time["half"].lower() == "a":
            return None  # midnight at which end of the day is not certain
        return hour % 12 + (12 if time["half"].lower() == "p" else 0), minute
    if time["hourh"]:
        return int(time["hourh"]), int(time["minuteh"])
    text = time["hour24"]
    if not (text.startswith("0") or int(text) >= 12):
        return None  # "5:00" may be morning or afternoon
    return int(text), int(time["minute24"])


def _escape(text):
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", " ", text)
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line):
    """A calendar line holds at most 75 bytes; the rest follows on lines that start with a space."""
    parts, part, size = [], "", 0
    for char in line:
        width = len(char.encode("utf-8"))
        if size + width > 75:
            parts.append(part)
            part, size = " ", 1
        part, size = part + char, size + width
    return "\r\n".join(parts + [part])


def _place(item):
    if not transcript.is_transcript(item["source"]):
        return f"page {item['page']}"
    return f"part {item['page']}"


def _event(item, others, time, stamp):
    """One event. others: further places that write the same item for the same days."""
    line = item["quote"].strip()
    first = datetime.date.fromisoformat(item["days"][0])
    last = datetime.date.fromisoformat(item["days"][1])
    if time:
        when = [f"DTSTART:{first:%Y%m%d}T{time[0]:02}{time[1]:02}00"]
    else:  # the end of an all-day event is the day after its last
        when = [f"DTSTART;VALUE=DATE:{first:%Y%m%d}",
                f"DTEND;VALUE=DATE:{last + datetime.timedelta(1):%Y%m%d}"]
    name = item["item"][0].upper() + item["item"][1:] if item["item"] else " ".join(line.split())[:80]
    # The same line saved again keeps its id, so that a calendar app can update it, not copy it.
    key = "\n".join([item["source"], str(item["page"]), line, item["written"]])
    return ["BEGIN:VEVENT", f"UID:{hashlib.sha256(key.encode('utf-8')).hexdigest()[:32]}@ask-my-notes",
            f"DTSTAMP:{stamp}", *when, f"SUMMARY:{_escape(name)}",
            "DESCRIPTION:" + _escape("\n".join(
                f"From {i['source']}, {_place(i)}:\n{i['quote'].strip()}" for i in [item, *others])),
            "END:VEVENT"]


def _time(item):
    if item["days"][0] != item["days"][1]:
        return None
    return certain_time(item["quote"].strip(), item["written"])


def _same(item):
    """What makes two entries one event: the same item, or else the same line, on the same days."""
    name = item["item"] or " ".join(item["quote"].split()).casefold()
    return item["subject"], name, tuple(item["days"])


def calendar(items, now=None):
    """The items of dates.collect as {"text", "saved", "check", "other"}: the file, how many
    events are in it, and how many dates were left out as needing a check or naming no deadline."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    check = [i for i in items if not i["days"] or i["flags"] or i["conflicts"]]
    other = [i for i in items if i["other"] and i not in check]
    kept = [i for i in items if i not in check and i not in other]
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Ask My Notes//Important dates//EN"]
    groups = {}
    for item in kept:
        groups.setdefault(_same(item), []).append(item)
    saved = 0
    for group in groups.values():
        times = {_time(i) for i in group} - {None}
        if len(times) > 1:  # which time is right is not known
            check += group
            continue
        lines += _event(group[0], group[1:], next(iter(times), None), f"{now:%Y%m%dT%H%M%SZ}")
        saved += 1
    lines.append("END:VCALENDAR")
    return {"text": "".join(_fold(line) + "\r\n" for line in lines), "saved": saved,
            "check": len(check), "other": len(other)}
