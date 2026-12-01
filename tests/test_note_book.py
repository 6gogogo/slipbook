import json

from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication, QPushButton

from slipbook.sticky_notes import StickyNotes


def test_turning_pages_preserves_diaries_and_note_locations(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    path = tmp_path / "notes.json"
    path.write_text(json.dumps({
        "page_text": {"left": "原来的左页", "right": "原来的右页"},
        "notes": [{"title": "旧便签", "visible": False, "book_page": "right", "book_position": [35, 42]}],
    }, ensure_ascii=False), encoding="utf-8")
    notes = StickyNotes(app, path)
    notes.start(in_book=True)
    book = notes.book
    left = book.page_editors["left"]
    right = book.page_editors["right"]
    old_note = notes.windows[0]
    assert not book.previous_button.isEnabled() and not book.next_button.isEnabled()
    assert old_note in book.sheets["right"].cards
    left.moveCursor(QTextCursor.End)
    left.insertPlainText("补记")

    next(button for button in book.findChildren(QPushButton) if button.text() == "＋ 加页").click()
    assert notes.active_spread == 1 and left.toPlainText() == right.toPlainText() == ""
    assert old_note not in book.sheets["right"].cards
    left.insertPlainText("第三页")
    right.insertPlainText("第四页")
    new_note = notes.new_note(in_book=True)
    new_note.set_title("新便签")
    book.refresh()
    assert new_note in book.sheets["left"].cards

    book.previous_button.click()
    assert left.toPlainText() == "原来的左页补记" and right.toPlainText() == "原来的右页"
    assert left.document().isUndoAvailable()
    assert book.sheets["right"].cards[old_note].pos().toTuple() == (35, 42)
    assert new_note not in book.sheets["left"].cards
    book.search.setText("新便签")
    assert notes.active_spread == 1 and new_note in book.sheets["left"].cards
    assert left.toPlainText() == "第三页" and right.toPlainText() == "第四页"
    assert notes.save()

    reopened = StickyNotes(app, path)
    reopened.start(in_book=True)
    assert reopened.active_spread == 1
    assert reopened.spreads == [
        {"left": "原来的左页补记", "right": "原来的右页"},
        {"left": "第三页", "right": "第四页"},
    ]
    assert [note.book_spread for note in reopened.windows] == [0, 1]
    for runtime in (notes, reopened):
        runtime.book.close()
        runtime.book.deleteLater()
        runtime.deleteLater()
    app.processEvents()
