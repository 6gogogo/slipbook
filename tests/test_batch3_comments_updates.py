from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication

from slipbook.sticky_notes import StickyNotes


def test_comments_and_updates_across_todos_notes_and_diary_quotes(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    path = tmp_path / "notes.json"
    notes = StickyNotes(app, path)
    notes.start(in_book=True)
    book = notes.book
    assert book is not None

    # 1. Diary inline quote annotation & span matching
    left_editor = book.page_editors["left"]
    left_editor.setPlainText("今天下午要完成传感器标定方案评审，并输出测试报告。")
    notes.add_comment_message("diary_quote", "diary:0:left", "已约好三点在二楼会议室", quote="传感器标定方案评审")
    spans = left_editor._quote_spans()
    assert len(spans) == 1
    assert spans[0][2].quote == "传感器标定方案评审"

    # 2. Note-level update + note inline quote comment
    card_note = notes.new_note(in_book=True)
    card_note.set_title("架构备忘")
    card_note.editor.setPlainText("优先验证零拷贝缓存链路。")
    book.refresh()

    notes.add_comment_message("note", card_note.note_id, "第一版压测吞吐提升 40%")
    notes.add_comment_message("note_quote", card_note.note_id, "Windows 下注意句柄释放", quote="零拷贝缓存链路")
    assert notes.comments.note_comment_count(card_note.note_id) == 2
    paper_card = book.sheets["left"].cards[card_note]
    assert "2" in paper_card.comment_button.text()
    assert len(card_note.editor._quote_spans()) == 1

    # 3. Todo progress updates + edit/delete + daily report integration
    notes.quick_add_todo("对接客户合同条款")
    todo_entry = notes.collect_all_todos()[0]
    res1 = notes.add_comment_message("todo", todo_entry.ledger_key, "已发初稿给法务")
    res2 = notes.add_comment_message("todo", todo_entry.ledger_key, "法务反馈两处措辞修改")
    assert res1 is not None and res2 is not None
    th, item2 = res2

    # Edit second update
    assert notes.edit_comment_item(th.thread_id, item2.item_id, "法务已确认通过，准备盖章")
    todo_thread = notes.comments.for_todo(todo_entry.ledger_key)
    assert todo_thread is not None and len(todo_thread.items) == 2
    assert todo_thread.latest_item.text == "法务已确认通过，准备盖章"

    # Complete todo and verify daily review includes latest progress remark!
    assert notes.toggle_todo_entry(todo_entry)
    assert notes.write_today_done_to_diary()
    assert "进展备注：法务已确认通过，准备盖章" in notes.spreads[0]["right"]

    # 4. Activity drawer & Global Search find comment content
    book.toggle_drawer("activity")
    assert book.activity_drawer.count_label.text() == "共 5 条"

    book.search.setText("压测吞吐提升")
    assert book.active_drawer == "search"
    book.search.clear()

    # 5. Blank spread deletion remaps diary comment spread index cleanly
    book._add_spread()  # spread 1 (blank)
    book._add_spread()  # spread 2
    book.page_editors["left"].setPlainText("第五页正文记录")
    notes.add_comment_message("diary_quote", "diary:2:left", "第五页眉批", quote="第五页正文")
    assert notes.delete_blank_spread(1)
    remapped = notes.comments.for_diary_sheet(1, "left")
    assert len(remapped) == 1 and remapped[0].latest_item.text == "第五页眉批"

    # 6. Popup UI smoke test (submit & delete)
    popup = notes.open_note_comment_popup(card_note, QPoint(200, 200))
    popup.input_box.setPlainText("追加一条弹窗测试记录")
    popup._submit()
    assert notes.comments.note_comment_count(card_note.note_id) == 3
    popup.close()
    popup.deleteLater()

    assert notes.save()

    # 7. Reload persistence check
    reopened = StickyNotes(app, path)
    reopened.start(in_book=True)
    assert len(reopened.comments.all_recent_items()) == 7

    for rt in (notes, reopened):
        if rt.book:
            rt.book.close()
            rt.book.deleteLater()
        rt.deleteLater()
    app.processEvents()
