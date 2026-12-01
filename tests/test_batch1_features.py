import json

from PySide6.QtCore import QByteArray
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from slipbook.note_body import OBJECT_CHAR
from slipbook.sticky_notes import StickyNotes
from slipbook.todos import TODO_DONE, TODO_OPEN


def _make_png_bytes() -> QByteArray:
    img = QImage(16, 16, QImage.Format_ARGB32)
    img.fill(QColor("#e3b34c"))
    from PySide6.QtCore import QBuffer, QIODevice

    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return buf.data()


def test_todo_aggregation_two_way_sync_and_inline_media_safety(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    path = tmp_path / "notes.json"
    notes = StickyNotes(app, path)
    notes.start(in_book=True)
    book = notes.book
    assert book is not None

    # 1. Shorthand conversion in diary & sticky note
    left_diary = book.page_editors["left"]
    left_diary.insertPlainText("[] 整理桌面记录")
    assert left_diary.toPlainText() == f"{TODO_OPEN} 整理桌面记录"

    note = notes.new_note(in_book=True)
    note.set_title("采购单")
    asset_ref = notes.inline_files.store(_make_png_bytes(), ".png")
    raw_text = f"{TODO_OPEN} 买牛奶\n{OBJECT_CHAR}\n{TODO_OPEN} 买咖啡豆"
    inline_offset = raw_text.index(OBJECT_CHAR)
    note.editor.set_content(raw_text, [{"offset": inline_offset, "source": asset_ref}])
    book.refresh()

    # 2. Aggregated todos include both note todos and diary todos
    todos = notes.collect_all_todos()
    assert [t.content for t in todos] == ["买牛奶", "买咖啡豆", "整理桌面记录"]
    assert all(not t.done for t in todos)

    # 3. Toggle note todo from TodoBoard -> updates note & preserves inline media offset!
    milk_entry = next(t for t in todos if t.content == "买牛奶")
    assert notes.toggle_todo_entry(milk_entry)
    updated_text, updated_media = note.editor.content()
    assert updated_text.startswith(f"{TODO_DONE} 买牛奶")
    assert updated_media == [{"offset": inline_offset, "source": asset_ref}]
    assert updated_text[inline_offset] == OBJECT_CHAR

    # 4. Toggle diary todo from TodoBoard -> updates live PageWriting document!
    diary_entry = next(t for t in notes.collect_all_todos() if t.source_kind == "diary")
    assert notes.toggle_todo_entry(diary_entry)
    assert left_diary.toPlainText() == f"{TODO_DONE} 整理桌面记录"

    # 5. Quick add todo & Floating Todo Window
    notes.open_todo_window()
    assert notes.todo_window is not None and notes.todo_window.isVisible()
    notes.todo_window.board.quick_input.setText("复盘本周手帐")
    notes.todo_window.board._submit_quick_todo()
    all_contents = [t.content for t in notes.collect_all_todos()]
    assert "复盘本周手帐" in all_contents

    notes.todo_window.close()
    book.close()
    notes.deleteLater()
    app.processEvents()


def test_completed_stays_on_page_global_drawers_search_and_spreads(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    path = tmp_path / "notes.json"
    # Include unknown legacy/future key to verify tolerant loading
    path.write_text(
        json.dumps(
            {
                "page_text": {"left": "第一页随笔", "right": ""},
                "notes": [
                    {
                        "title": "旧卡片",
                        "text": "重要线索",
                        "visible": False,
                        "marked": True,
                        "future_unknown_field": 123,
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    notes = StickyNotes(app, path)
    notes.start(in_book=True)
    book = notes.book
    assert book is not None
    card_note = notes.windows[0]

    # Completed note stays on the page by default, hides when show_completed_on_page=False
    book.toggle_completed(card_note)
    assert card_note.completed
    assert card_note in book.sheets["left"].cards
    book.show_completed_btn.setChecked(False)
    assert card_note not in book.sheets["left"].cards
    book.show_completed_btn.setChecked(True)
    assert card_note in book.sheets["left"].cards

    # Add two more spreads; put diary text on spread 2 and archive a note from spread 2
    book._add_spread()  # spread 1 (blank)
    book.add_today_spread()  # spread 2 (has today's header)
    assert notes.active_spread == 2
    assert notes.active_spread_meta.left_header != ""
    book.page_editors["right"].insertPlainText("藏在第六页的秘密关键字")

    archived_note = notes.new_note(in_book=True)
    archived_note.set_title("跨页归档签")
    notes.set_archived(archived_note, True)
    book.refresh()

    # Turn back to spread 0; global search for diary keyword on spread 2 jumps to spread 2!
    book.turn_to_spread(0)
    assert notes.active_spread == 0
    book.search.setText("秘密关键字")
    assert notes.active_spread == 2
    assert book.active_drawer == "search"
    book.search.clear()

    # Global archive drawer shows archived note even when viewing spread 0
    book.turn_to_spread(0)
    book.toggle_drawer("archive")
    assert book.archive_drawer.count_label.text() == "共 1 张"

    # Non-wrap mode excludes note from PageWriting obstacles
    card_note.set_wrap_text(False)
    book.sheets["left"]._update_flow()
    assert book.page_editors["left"].obstacles == ()
    card_note.set_wrap_text(True)
    book.sheets["left"]._update_flow()
    assert len(book.page_editors["left"].obstacles) == 1

    # Delete blank spread 1 safely shifts spread 2 down to index 1
    assert not notes.delete_blank_spread(0)  # non-blank
    assert notes.delete_blank_spread(1)  # blank spread!
    assert len(notes.spreads) == 2
    assert archived_note.book_spread == 1

    book._cycle_paper_style()
    saved_style = notes.active_spread_meta.paper_style
    assert notes.save()

    # Reload and verify persistence
    reopened = StickyNotes(app, path)
    reopened.start(in_book=True)
    assert len(reopened.spreads) == 2
    assert reopened.spread_meta(reopened.active_spread).paper_style == saved_style
    assert reopened.windows[0].marked is True

    for rt in (notes, reopened):
        if rt.book:
            rt.book.close()
            rt.book.deleteLater()
        rt.deleteLater()
    app.processEvents()
