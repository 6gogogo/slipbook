from PySide6.QtCore import QRect

from slipbook.note_writing import open_spaces


def test_diary_row_flows_around_overlapping_cards() -> None:
    obstacles = (QRect(75, 25, 120, 80), QRect(150, 40, 90, 70), QRect(330, 0, 95, 18))

    assert open_spaces(430, 45, 20, obstacles) == [(9, 66), (240, 181)]


def test_diary_row_skips_gaps_too_narrow_for_text() -> None:
    obstacles = (QRect(8, 5, 100, 50), QRect(130, 4, 80, 60), QRect(300, 4, 131, 60))

    assert open_spaces(440, 20, 21, obstacles) == [(210, 90)]


def test_diary_row_can_be_entirely_covered() -> None:
    obstacles = (QRect(0, 9, 430, 70),)

    assert open_spaces(430, 32, 20, obstacles) == []
    assert open_spaces(430, 79, 20, obstacles) == [(9, 412)]
