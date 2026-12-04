from datetime import datetime, timedelta

from PySide6.QtCore import QByteArray, QPoint
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from slipbook.note_body import OBJECT_CHAR
from slipbook.sticky_notes import StickyNotes
from slipbook.themes import THEMES
from slipbook.todos import TODO_DONE, TODO_OPEN, format_todo_timeline


def _png_payload() -> QByteArray:
    from PySide6.QtCore import QBuffer, QIODevice

    image = QImage(24, 24, QImage.Format_ARGB32)
    image.fill(QColor("#3B82F6"))
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    image.save(buf, "PNG")
    return buf.data()


def test_all_eight_themes_and_todo_timestamps_lifecycle(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    path = tmp_path / "notes.json"
    notes = StickyNotes(app, path)
    notes.start(in_book=True)
    book = notes.book
    assert book is not None
    notes.open_todo_window()

    # Cycle through all 8 curated themes without error
    assert len(THEMES) >= 8
    for key in THEMES:
        notes.set_theme(key)
        assert notes.theme.key == key

    # Add a todo and verify created_at is automatically recorded while completed_at is empty
    notes.quick_add_todo("完成配色与时间线")
    items = notes.collect_all_todos()
    assert len(items) == 1
    first = items[0]
    assert first.created_at != ""
    assert first.completed_at == ""

    # Complete the todo -> completed_at gets stamped while created_at is preserved!
    orig_created = first.created_at
    assert notes.toggle_todo_entry(first)
    done_item = notes.collect_all_todos()[0]
    assert done_item.done is True
    assert done_item.created_at == orig_created
    assert done_item.completed_at != ""
    label, stale = format_todo_timeline(done_item.created_at, done_item.completed_at)
    assert "加入" in label and "完成" in label and not stale

    # Archive today's completed todos into today's diary page!
    assert notes.write_today_done_to_diary()
    assert "今日完成复盘" in notes.spreads[notes.active_spread]["left"]
    assert "完成配色与时间线" in notes.spreads[notes.active_spread]["left"]

    # Uncheck the original note todo -> completed_at resets to empty, created_at still preserved!
    assert notes.toggle_todo_entry(done_item)
    reopened_item = next(e for e in notes.collect_all_todos() if e.source_kind == "note")
    assert reopened_item.done is False
    assert reopened_item.created_at == orig_created
    assert reopened_item.completed_at == ""

    # Star & Due reminder trigger
    notes.toggle_todo_star(reopened_item)
    past_due = (datetime.now() - timedelta(minutes=2)).isoformat(timespec="seconds")
    notes.set_todo_due(reopened_item, past_due)
    alerts = notes.check_reminders()
    assert "完成配色与时间线" in alerts

    if notes.todo_window:
        notes.todo_window.close()
    book.close()
    notes.deleteLater()
    app.processEvents()


def test_desktop_rollup_opacity_polaroid_ghost_snap_and_export(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    path = tmp_path / "notes.json"
    notes = StickyNotes(app, path)
    notes.start(in_book=True)
    book = notes.book
    assert book is not None

    # Create two cards on left sheet and verify magnetic snap
    n1 = notes.new_note(in_book=True)
    n1.book_position = (20, 20)
    n1.set_marked(True)
    n2 = notes.new_note(in_book=True)
    n2.book_position = (20, 200)
    book.refresh()

    left_sheet = book.sheets["left"]
    c2 = left_sheet.cards[n2]
    snapped = left_sheet.snap_card_position(c2, QPoint(24, 200), record_guides=False)
    assert snapped.x() == 20

    # Polaroid mode with inline image
    asset = notes.inline_files.store(_png_payload(), ".png")
    n1.editor.set_content(OBJECT_CHAR, [{"offset": 0, "source": asset}])
    n1.set_polaroid_mode(True)
    book.refresh()
    assert left_sheet.cards[n1].polaroid_caption.isVisible()

    # Deploy marked note to desktop -> defaults to pinned & shows ghost recall badge on book page!
    assert not n1.pin_button.isChecked()
    assert book.deploy_marked_to_desktop() == 1
    assert n1.isVisible()
    assert n1.pin_button.isChecked()
    assert left_sheet.cards[n1].recall_badge.isVisible()

    # Tearing out an unpinned book card via take_out also defaults to pinned!
    assert not n2.pin_button.isChecked()
    book.take_out(n2)
    assert n2.isVisible() and n2.pin_button.isChecked()
    notes.stow(n2)

    # Roll-up & opacity on desktop note
    n1.set_opacity_level(0.75)
    assert n1.opacity_level == 0.75
    full_h = n1.height()
    n1.toggle_rolled_up()
    assert n1.rolled_up and n1.height() <= 40
    n1.toggle_rolled_up()
    assert not n1.rolled_up and n1.height() >= full_h

    # Recall all desktop notes back to book
    assert book.recall_all_desktop_notes() == 1
    assert not n1.isVisible()
    assert not left_sheet.cards[n1].recall_badge.isVisible()

    # Export high-res spread PNG
    out_png = tmp_path / "spread_export.png"
    assert book.export_spread_image(out_png)
    assert out_png.is_file() and out_png.stat().st_size > 1000

    # Burn without blocking modal dialog
    assert notes.burn_note_now(n2, left_sheet.cards[n2])
    assert n2 not in notes.windows

    assert notes.save()
    book.close()
    notes.deleteLater()
    app.processEvents()
