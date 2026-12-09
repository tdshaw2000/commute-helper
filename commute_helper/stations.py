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
# Longest names first, so "Seer Green & Jordans" wins over a bare "Seer Green".
_BY_LENGTH = sorted(SHORT_NAMES, key=lambda name: name.count(JOIN), reverse=True)


def short_name(name: str) -> str:
    """Shorten a destination, part by part when RTT joined several with " & " (a dividing train).

    Station names that themselves contain " & " are matched whole before the name is split."""
    parts = name.split(JOIN)
    out: list[str] = []
    i = 0
    while i < len(parts):
        for full in _BY_LENGTH:
            width = full.count(JOIN) + 1
            if JOIN.join(parts[i : i + width]) == full:
                out.append(SHORT_NAMES[full])
                i += width
                break
        else:
            out.append(parts[i])
            i += 1
    return JOIN.join(out)
