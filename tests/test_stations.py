"""Short destination names for the board (restyle-train-board-dot-matrix task 2.1)."""

import pytest

from commute_helper.stations import short_name


@pytest.mark.parametrize(
    ("full", "short"),
    [
        ("London Marylebone", "Marylebone"),
        ("Aylesbury Vale Parkway", "Aylesbury VP"),
        ("Chalfont & Latimer", "Chalfont"),
        ("Harrow-on-the-Hill", "Harrow on Hill"),
        ("Princes Risborough", "Princes Risboro"),
        ("Seer Green & Jordans", "Seer Green"),
        ("Sudbury Hill Harrow", "Sudbury Hill"),
        ("Sudbury & Harrow Road", "Sudbury & Hrw Rd"),
    ],
)
def test_agreed_short_names(full, short):
    assert short_name(full) == short


@pytest.mark.parametrize("name", ["High Wycombe", "Aylesbury", "Amersham", ""])
def test_names_without_a_short_form_are_unchanged(name):
    assert short_name(name) == name


def test_each_part_of_a_joined_destination_is_shortened():
    assert short_name("Aylesbury Vale Parkway & London Marylebone") == "Aylesbury VP & Marylebone"
    assert short_name("High Wycombe & Princes Risborough") == "High Wycombe & Princes Risboro"


def test_station_names_containing_an_ampersand_are_not_split():
    assert short_name("Chalfont & Latimer & Amersham") == "Chalfont & Amersham"
    assert (
        short_name("Sudbury & Harrow Road & Seer Green & Jordans")
        == "Sudbury & Hrw Rd & Seer Green"
    )
