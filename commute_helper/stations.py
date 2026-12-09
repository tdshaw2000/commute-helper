"""Short station names for the departure board (spec: train-departures, Short destination names)."""

# Realtime Trains name -> the agreed short name. Anything else is shown in full.
SHORT_NAMES = {
    "London Marylebone": "Marylebone",
    "Aylesbury Vale Parkway": "Aylesbury VP",
    "Chalfont & Latimer": "Chalfont",
    "Harrow-on-the-Hill": "Harrow on Hill",
    "Princes Risborough": "Princes Risboro",
    "Seer Green & Jordans": "Seer Green",
    "Sudbury Hill Harrow": "Sudbury Hill",
    "Sudbury & Harrow Road": "Sudbury & Hrw Rd",
}

JOIN = " & "
# Station names made of several " & " parts are tried before single parts, so a name such as
# "Chalfont & Latimer" is matched whole rather than split at its ampersand.
_MOST_PARTS_FIRST = sorted(SHORT_NAMES, key=lambda name: name.count(JOIN), reverse=True)


def short_name(name: str) -> str:
    """Shorten a destination, part by part when RTT joined several with " & " (a dividing train).

    Station names that themselves contain " & " are matched whole before the name is split."""
    parts = name.split(JOIN)
    out: list[str] = []
    i = 0
    while i < len(parts):
        for full in _MOST_PARTS_FIRST:
            width = full.count(JOIN) + 1
            if JOIN.join(parts[i : i + width]) == full:
                out.append(SHORT_NAMES[full])
                i += width
                break
        else:
            out.append(parts[i])
            i += 1
    return JOIN.join(out)
