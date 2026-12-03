from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class BookTheme:
    key: str
    name: str
    swatch: str
    is_dark: bool
    desk_bg: str
    spread_frame_bg: str
    spread_frame_border: str
    page_bg: str
    page_border: str
    page_drop_bg: str
    page_drop_border: str
    stack_paper: str
    stack_border: str
    spine_outer_rgba: tuple[int, int, int, int]
    spine_mid_rgba: tuple[int, int, int, int]
    ink: str
    muted_ink: str
    subtle_ink: str
    rule_rgba: tuple[int, int, int, int]
    grid_rgba: tuple[int, int, int, int]
    drawer_bg: str
    drawer_border: str
    card_bg: str
    card_border: str
    card_hover_bg: str
    card_hover_border: str
    toolbar_fg: str
    pill_bg: str
    pill_border: str
    pill_fg: str
    pill_hover_bg: str
    pill_checked_bg: str
    pill_checked_fg: str
    primary_bg: str
    primary_hover_bg: str
    primary_fg: str
    primary_border: str
    input_bg: str
    input_border: str
    input_focus_border: str
    accent: str
    todo_open_fg: str
    todo_done_fg: str


THEMES: dict[str, BookTheme] = {
    "daylight": BookTheme(
        key="daylight",
        name="晨雾极简白 · Daylight",
        swatch="#3B82F6",
        is_dark=False,
        desk_bg="#EEF1F6",
        spread_frame_bg="#E2E7F0",
        spread_frame_border="#CFD7E3",
        page_bg="#FFFFFF",
        page_border="#DDE3EC",
        page_drop_bg="#EFF6FF",
        page_drop_border="#3B82F6",
        stack_paper="#F8FAFC",
        stack_border="#CBD5E1",
        spine_outer_rgba=(148, 163, 184, 48),
        spine_mid_rgba=(100, 116, 139, 105),
        ink="#1E293B",
        muted_ink="#64748B",
        subtle_ink="#94A3B8",
        rule_rgba=(203, 213, 225, 135),
        grid_rgba=(148, 163, 184, 135),
        drawer_bg="#F8FAFC",
        drawer_border="#DCE3ED",
        card_bg="#FFFFFF",
        card_border="#E2E8F0",
        card_hover_bg="#F8FAFC",
        card_hover_border="#93C5FD",
        toolbar_fg="#1E293B",
        pill_bg="#FFFFFF",
        pill_border="#D5DDE8",
        pill_fg="#334155",
        pill_hover_bg="#F1F5F9",
        pill_checked_bg="#1E293B",
        pill_checked_fg="#FFFFFF",
        primary_bg="#2563EB",
        primary_hover_bg="#1D4ED8",
        primary_fg="#FFFFFF",
        primary_border="#1D4ED8",
        input_bg="#FFFFFF",
        input_border="#CBD5E1",
        input_focus_border="#3B82F6",
        accent="#2563EB",
        todo_open_fg="#2563EB",
        todo_done_fg="#10B981",
    ),
    "atelier": BookTheme(
        key="atelier",
        name="原浆棉纸 · Atelier Paper",
        swatch="#0D9488",
        is_dark=False,
        desk_bg="#EBE6DC",
        spread_frame_bg="#DFD9CD",
        spread_frame_border="#CFC7B8",
        page_bg="#FBF9F5",
        page_border="#E2DCD0",
        page_drop_bg="#F0FDFA",
        page_drop_border="#0D9488",
        stack_paper="#F4F1EA",
        stack_border="#D1C9BA",
        spine_outer_rgba=(168, 162, 158, 55),
        spine_mid_rgba=(120, 113, 108, 115),
        ink="#2C2A29",
        muted_ink="#57534E",
        subtle_ink="#A8A29E",
        rule_rgba=(214, 208, 196, 145),
        grid_rgba=(168, 162, 158, 140),
        drawer_bg="#F4F1EA",
        drawer_border="#DDD6C7",
        card_bg="#FFFEFC",
        card_border="#E4DECFE0"[:7],
        card_hover_bg="#FAF7F0",
        card_hover_border="#0D9488",
        toolbar_fg="#2C2A29",
        pill_bg="#F7F4EE",
        pill_border="#D6CFC1",
        pill_fg="#44403C",
        pill_hover_bg="#EFECE4",
        pill_checked_bg="#2C2A29",
        pill_checked_fg="#FBF9F5",
        primary_bg="#0F766E",
        primary_hover_bg="#0D9488",
        primary_fg="#FFFFFF",
        primary_border="#0F766E",
        input_bg="#FFFEFC",
        input_border="#D6CFC1",
        input_focus_border="#0D9488",
        accent="#0D9488",
        todo_open_fg="#D97706",
        todo_done_fg="#0D9488",
    ),
    "rose_pine_dawn": BookTheme(
        key="rose_pine_dawn",
        name="玫瑰松晓 · Rosé Pine Dawn",
        swatch="#D7827E",
        is_dark=False,
        desk_bg="#F2E9E1",
        spread_frame_bg="#E8DDD5",
        spread_frame_border="#DFDAD9",
        page_bg="#FFFAF3",
        page_border="#EBE0D8",
        page_drop_bg="#F9EDF0",
        page_drop_border="#D7827E",
        stack_paper="#FAF4ED",
        stack_border="#DFDAD9",
        spine_outer_rgba=(152, 147, 165, 50),
        spine_mid_rgba=(121, 117, 147, 105),
        ink="#575279",
        muted_ink="#797593",
        subtle_ink="#9893A5",
        rule_rgba=(223, 218, 217, 165),
        grid_rgba=(152, 147, 165, 130),
        drawer_bg="#FAF4ED",
        drawer_border="#E6DCD4",
        card_bg="#FFFAF3",
        card_border="#EAE0D8",
        card_hover_bg="#FDF6EE",
        card_hover_border="#D7827E",
        toolbar_fg="#575279",
        pill_bg="#FFFAF3",
        pill_border="#DFDAD9",
        pill_fg="#575279",
        pill_hover_bg="#F4EDE8",
        pill_checked_bg="#575279",
        pill_checked_fg="#FFFAF3",
        primary_bg="#286983",
        primary_hover_bg="#337A96",
        primary_fg="#FFFAF3",
        primary_border="#286983",
        input_bg="#FFFAF3",
        input_border="#DFDAD9",
        input_focus_border="#286983",
        accent="#B4637A",
        todo_open_fg="#EA9D34",
        todo_done_fg="#286983",
    ),
    "catppuccin_latte": BookTheme(
        key="catppuccin_latte",
        name="晴空拿铁 · Catppuccin Latte",
        swatch="#8839EF",
        is_dark=False,
        desk_bg="#E6E9EF",
        spread_frame_bg="#DCE0E8",
        spread_frame_border="#CCD0DA",
        page_bg="#F9FAFC",
        page_border="#DCE0E8",
        page_drop_bg="#EEF2FF",
        page_drop_border="#7287FD",
        stack_paper="#EFF1F5",
        stack_border="#BCC0CC",
        spine_outer_rgba=(140, 143, 161, 52),
        spine_mid_rgba=(108, 111, 133, 110),
        ink="#4C4F69",
        muted_ink="#6C6F85",
        subtle_ink="#9CA0B0",
        rule_rgba=(204, 208, 218, 150),
        grid_rgba=(156, 160, 176, 135),
        drawer_bg="#EFF1F5",
        drawer_border="#CCD0DA",
        card_bg="#FFFFFF",
        card_border="#DCE0E8",
        card_hover_bg="#F5F7FB",
        card_hover_border="#7287FD",
        toolbar_fg="#4C4F69",
        pill_bg="#F8FAFC",
        pill_border="#CCD0DA",
        pill_fg="#4C4F69",
        pill_hover_bg="#E6E9EF",
        pill_checked_bg="#7287FD",
        pill_checked_fg="#FFFFFF",
        primary_bg="#1E66F5",
        primary_hover_bg="#1754CC",
        primary_fg="#FFFFFF",
        primary_border="#1E66F5",
        input_bg="#FFFFFF",
        input_border="#CCD0DA",
        input_focus_border="#7287FD",
        accent="#8839EF",
        todo_open_fg="#FE640B",
        todo_done_fg="#40A02B",
    ),
    "everforest": BookTheme(
        key="everforest",
        name="森屿抹茶 · Everforest",
        swatch="#8DA101",
        is_dark=False,
        desk_bg="#EAE9D7",
        spread_frame_bg="#DFDEC8",
        spread_frame_border="#CFCEB6",
        page_bg="#FDFBF2",
        page_border="#E3E1CC",
        page_drop_bg="#F1F6E4",
        page_drop_border="#8DA101",
        stack_paper="#F3F1E2",
        stack_border="#CAC9B2",
        spine_outer_rgba=(130, 145, 129, 52),
        spine_mid_rgba=(92, 106, 114, 105),
        ink="#475258",
        muted_ink="#708089",
        subtle_ink="#939F91",
        rule_rgba=(211, 214, 195, 155),
        grid_rgba=(147, 159, 145, 135),
        drawer_bg="#F4F2E4",
        drawer_border="#DBD9C3",
        card_bg="#FFFEF8",
        card_border="#E2E0CB",
        card_hover_bg="#F8F7EC",
        card_hover_border="#8DA101",
        toolbar_fg="#475258",
        pill_bg="#FAF8EE",
        pill_border="#D4D3BC",
        pill_fg="#475258",
        pill_hover_bg="#EFEEDA",
        pill_checked_bg="#4F6857",
        pill_checked_fg="#FDFBF2",
        primary_bg="#3A94C5",
        primary_hover_bg="#3180AC",
        primary_fg="#FFFFFF",
        primary_border="#3A94C5",
        input_bg="#FFFEF8",
        input_border="#D4D3BC",
        input_focus_border="#8DA101",
        accent="#8DA101",
        todo_open_fg="#DFA000",
        todo_done_fg="#35A77C",
    ),
    "nord_snow": BookTheme(
        key="nord_snow",
        name="北欧冰川 · Nord Snow",
        swatch="#5E81AC",
        is_dark=False,
        desk_bg="#E1E6EF",
        spread_frame_bg="#D4DCE8",
        spread_frame_border="#C2CDDD",
        page_bg="#F9FBFE",
        page_border="#D8DEE9",
        page_drop_bg="#EBF3FA",
        page_drop_border="#5E81AC",
        stack_paper="#ECEFF4",
        stack_border="#C5CFDE",
        spine_outer_rgba=(129, 161, 193, 52),
        spine_mid_rgba=(76, 86, 106, 105),
        ink="#2E3440",
        muted_ink="#4C566A",
        subtle_ink="#7B88A1",
        rule_rgba=(208, 216, 228, 155),
        grid_rgba=(129, 161, 193, 130),
        drawer_bg="#ECEFF4",
        drawer_border="#D2DAE6",
        card_bg="#FFFFFF",
        card_border="#D8DEE9",
        card_hover_bg="#F3F6FA",
        card_hover_border="#81A1C1",
        toolbar_fg="#2E3440",
        pill_bg="#F5F7FA",
        pill_border="#CBD4E2",
        pill_fg="#3B4252",
        pill_hover_bg="#E5E9F0",
        pill_checked_bg="#3B4252",
        pill_checked_fg="#ECEFF4",
        primary_bg="#5E81AC",
        primary_hover_bg="#4E6F98",
        primary_fg="#ECEFF4",
        primary_border="#5E81AC",
        input_bg="#FFFFFF",
        input_border="#CBD4E2",
        input_focus_border="#5E81AC",
        accent="#5E81AC",
        todo_open_fg="#D08770",
        todo_done_fg="#689D6A",
    ),
    "nord_night": BookTheme(
        key="nord_night",
        name="极夜冰蓝 · Nord Night",
        swatch="#88C0D0",
        is_dark=True,
        desk_bg="#242933",
        spread_frame_bg="#1E222A",
        spread_frame_border="#3B4252",
        page_bg="#2E3440",
        page_border="#3B4252",
        page_drop_bg="#354152",
        page_drop_border="#88C0D0",
        stack_paper="#3B4252",
        stack_border="#4C566A",
        spine_outer_rgba=(15, 18, 24, 90),
        spine_mid_rgba=(10, 12, 16, 175),
        ink="#ECEFF4",
        muted_ink="#A5B1C2",
        subtle_ink="#7B88A1",
        rule_rgba=(76, 86, 106, 140),
        grid_rgba=(94, 129, 172, 125),
        drawer_bg="#292F3B",
        drawer_border="#3B4252",
        card_bg="#353C4A",
        card_border="#434C5E",
        card_hover_bg="#3B4252",
        card_hover_border="#88C0D0",
        toolbar_fg="#ECEFF4",
        pill_bg="#323846",
        pill_border="#434C5E",
        pill_fg="#D8DEE9",
        pill_hover_bg="#3B4252",
        pill_checked_bg="#88C0D0",
        pill_checked_fg="#1E222A",
        primary_bg="#81A1C1",
        primary_hover_bg="#88C0D0",
        primary_fg="#1E222A",
        primary_border="#81A1C1",
        input_bg="#2E3440",
        input_border="#434C5E",
        input_focus_border="#88C0D0",
        accent="#88C0D0",
        todo_open_fg="#EBCB8B",
        todo_done_fg="#A3BE8C",
    ),
    "catppuccin_mocha": BookTheme(
        key="catppuccin_mocha",
        name="摩卡星夜 · Catppuccin Mocha",
        swatch="#CBA6F7",
        is_dark=True,
        desk_bg="#181825",
        spread_frame_bg="#11111B",
        spread_frame_border="#313244",
        page_bg="#1E1E2E",
        page_border="#313244",
        page_drop_bg="#28283D",
        page_drop_border="#CBA6F7",
        stack_paper="#262637",
        stack_border="#45475A",
        spine_outer_rgba=(10, 10, 16, 100),
        spine_mid_rgba=(5, 5, 10, 185),
        ink="#CDD6F4",
        muted_ink="#A6ADC8",
        subtle_ink="#6C7086",
        rule_rgba=(69, 71, 90, 145),
        grid_rgba=(108, 112, 134, 130),
        drawer_bg="#1B1B2A",
        drawer_border="#313244",
        card_bg="#26273B",
        card_border="#383A52",
        card_hover_bg="#2E3047",
        card_hover_border="#CBA6F7",
        toolbar_fg="#CDD6F4",
        pill_bg="#252638",
        pill_border="#3B3D54",
        pill_fg="#CDD6F4",
        pill_hover_bg="#313244",
        pill_checked_bg="#CBA6F7",
        pill_checked_fg="#11111B",
        primary_bg="#89B4FA",
        primary_hover_bg="#A6C8FF",
        primary_fg="#11111B",
        primary_border="#89B4FA",
        input_bg="#1E1E2E",
        input_border="#45475A",
        input_focus_border="#CBA6F7",
        accent="#CBA6F7",
        todo_open_fg="#FAB387",
        todo_done_fg="#A6E3A1",
    ),
}

DEFAULT_THEME_KEY = "daylight"


def get_theme(key: str | None) -> BookTheme:
    if key and key in THEMES:
        return THEMES[key]
    return THEMES[DEFAULT_THEME_KEY]


def build_book_stylesheet(t: BookTheme) -> str:
    return f"""
        QWidget#NoteBook {{ background: {t.desk_bg}; }}
        QWidget {{ color: {t.ink}; font: 13.5px 'Microsoft YaHei UI'; }}
        QLabel#BookHeading {{ color: {t.toolbar_fg}; font-size: 18px; font-weight: 700; }}
        QLabel#FolioNumber {{ color: {t.subtle_ink}; font: 700 12px 'Georgia'; padding: 0 3px; }}
        QLineEdit#PageHeaderEdit {{
            background: transparent; border: 0; border-bottom: 1px solid {t.page_border};
            color: {t.muted_ink}; font: 600 12.5px 'Microsoft YaHei UI'; padding: 2px 4px;
            placeholder-text-color: {t.subtle_ink};
        }}
        QLineEdit#PageHeaderEdit:focus {{
            border-bottom: 1px solid {t.accent};
        }}
        QToolButton#StampTodayBtn {{
            background: transparent; border: 1px solid {t.page_border}; border-radius: 5px;
            color: {t.muted_ink}; font: 11px 'Microsoft YaHei UI'; padding: 2px 7px;
        }}
        QToolButton#StampTodayBtn:hover {{
            background: {t.pill_hover_bg}; color: {t.ink}; border-color: {t.accent};
        }}
        QLabel#DropHint {{ color: {t.muted_ink}; font-size: 12px; }}
        QLabel#BookSaveError {{ color: #E11D48; font-size: 12px; font-weight: 600; }}
        QFrame#BookSpreadFrame {{
            background: {t.spread_frame_bg}; border: 1px solid {t.spread_frame_border}; border-radius: 12px;
        }}
        QFrame#LeftPage {{
            background: {t.page_bg}; border: 1px solid {t.page_border};
            border-right: 0; border-radius: 9px 0px 0px 9px;
        }}
        QFrame#RightPage {{
            background: {t.page_bg}; border: 1px solid {t.page_border};
            border-left: 0; border-radius: 0px 9px 9px 0px;
        }}
        QFrame#LeftPage[receiving="true"], QFrame#RightPage[receiving="true"] {{
            background: {t.page_drop_bg}; border-color: {t.page_drop_border};
        }}
        QLineEdit#SearchNotes {{
            padding: 5px 11px; background: {t.input_bg}; border: 1px solid {t.input_border};
            border-radius: 8px; color: {t.ink}; font-size: 12.5px;
            placeholder-text-color: {t.subtle_ink};
        }}
        QLineEdit#SearchNotes:focus {{ border-color: {t.input_focus_border}; }}
        QPlainTextEdit#PageWriting {{ background: transparent; border: 0; }}
        QScrollArea#PaperScroll {{ background: transparent; border: 0; }}
        QWidget#NoteSheet, QWidget#PaperViewport {{ background: transparent; }}
        QPushButton {{
            background: {t.pill_bg}; border: 1px solid {t.pill_border}; border-radius: 7px;
            padding: 5px 11px; font-size: 12.5px; color: {t.pill_fg};
        }}
        QPushButton:hover, QPushButton:focus {{
            background: {t.pill_hover_bg}; border-color: {t.accent};
        }}
        QPushButton:disabled {{
            background: {t.spread_frame_bg}; color: {t.subtle_ink}; border-color: {t.page_border};
        }}
        QPushButton#TopTogglePill {{
            background: {t.pill_bg}; border: 1px solid {t.pill_border};
            border-radius: 14px; padding: 4px 11px; color: {t.pill_fg}; font-size: 12px;
        }}
        QPushButton#TopTogglePill:hover {{
            background: {t.pill_hover_bg}; border-color: {t.accent};
        }}
        QPushButton#TopTogglePill:checked {{
            background: {t.pill_checked_bg}; border-color: {t.pill_checked_bg};
            color: {t.pill_checked_fg}; font-weight: 600;
        }}
        QPushButton#PrimaryNewBtn {{
            background: {t.primary_bg}; border: 1px solid {t.primary_border}; border-radius: 8px;
            padding: 5px 14px; color: {t.primary_fg}; font-weight: 600;
        }}
        QPushButton#PrimaryNewBtn:hover {{ background: {t.primary_hover_bg}; }}
        QPushButton#PageOverviewBtn {{
            background: {t.pill_bg}; border: 1px solid {t.pill_border};
            border-radius: 7px; padding: 5px 12px; color: {t.ink}; font-weight: 600;
        }}
        QPushButton#PageOverviewBtn:hover {{
            background: {t.pill_hover_bg}; border-color: {t.accent};
        }}
        QFrame#DrawerHostFrame {{
            border-radius: 10px; border: 1px solid {t.drawer_border}; background: {t.drawer_bg};
        }}
    """


def build_drawer_stylesheet(t: BookTheme) -> str:
    return f"""
        QFrame#TodoBoard, QFrame#CollectionDrawer, QFrame#SearchDrawer {{
            background: {t.drawer_bg}; border: 0; border-radius: 10px;
        }}
        QLabel#DrawerHeading {{ font: 700 15px 'Microsoft YaHei UI'; color: {t.ink}; }}
        QLabel#DrawerSub {{ font: 11.5px 'Microsoft YaHei UI'; color: {t.muted_ink}; }}
        QLineEdit#QuickTodoInput {{
            background: {t.input_bg}; border: 1px solid {t.input_border}; border-radius: 7px;
            padding: 6px 10px; color: {t.ink}; font: 12.5px 'Microsoft YaHei UI';
            placeholder-text-color: {t.subtle_ink};
        }}
        QLineEdit#QuickTodoInput:focus {{ border-color: {t.input_focus_border}; }}
        QPushButton#TodoPill {{
            background: {t.pill_bg}; border: 1px solid {t.pill_border}; border-radius: 11px;
            padding: 3px 9px; font: 11.5px 'Microsoft YaHei UI'; color: {t.pill_fg};
        }}
        QPushButton#TodoPill:hover {{ background: {t.pill_hover_bg}; }}
        QPushButton#TodoPill:checked {{
            background: {t.pill_checked_bg}; border-color: {t.pill_checked_bg};
            color: {t.pill_checked_fg}; font-weight: 600;
        }}
        QPushButton#TodoActionBtn {{
            background: {t.primary_bg}; color: {t.primary_fg}; border: 0; border-radius: 7px;
            padding: 6px 12px; font: 600 12px 'Microsoft YaHei UI';
        }}
        QPushButton#TodoActionBtn:hover {{ background: {t.primary_hover_bg}; }}
        QFrame#TodoRow, QFrame#DrawerCard {{
            background: {t.card_bg}; border: 1px solid {t.card_border}; border-radius: 8px;
        }}
        QFrame#TodoRow:hover, QFrame#DrawerCard:hover {{
            background: {t.card_hover_bg}; border-color: {t.card_hover_border};
        }}
        QToolButton#TodoCheckBtn {{
            border: 0; background: transparent; font: 16px 'Segoe UI Symbol'; color: {t.todo_open_fg};
        }}
        QToolButton#TodoCheckBtn[done="true"] {{ color: {t.todo_done_fg}; }}
        QToolButton#TodoStarBtn {{
            border: 0; background: transparent; font: 13px 'Segoe UI Symbol'; color: {t.subtle_ink};
        }}
        QToolButton#TodoStarBtn[starred="true"] {{ color: #F59E0B; }}
        QLabel#TodoTextOpen {{ color: {t.ink}; font: 13px 'Microsoft YaHei UI'; }}
        QLabel#TodoTextDone {{ color: {t.muted_ink}; font: 13px 'Microsoft YaHei UI'; }}
        QLabel#TodoMeta {{ color: {t.muted_ink}; font: 11px 'Microsoft YaHei UI'; }}
        QLabel#TodoTimeInfo {{ color: {t.subtle_ink}; font: 11px 'Microsoft YaHei UI'; }}
        QLabel#TodoTimeInfo[stale="true"] {{ color: #D97706; font-weight: 600; }}
        QLabel#TodoCommentPreview {{
            background: rgba(245, 158, 11, 22); color: {t.ink};
            border-left: 2px solid {t.accent}; border-radius: 4px;
            padding: 3px 7px; font: 11.5px 'Microsoft YaHei UI';
        }}
        QToolButton#TodoCommentBtn {{
            border: 1px solid {t.pill_border}; background: {t.pill_bg}; border-radius: 5px;
            padding: 2px 6px; font: 11px 'Microsoft YaHei UI'; color: {t.pill_fg};
        }}
        QToolButton#TodoCommentBtn[hasComments="true"] {{
            background: rgba(245, 158, 11, 28); border-color: #D97706; color: #B45309; font-weight: 600;
        }}
        QToolButton#TodoCommentBtn:hover {{ background: {t.pill_hover_bg}; border-color: {t.accent}; }}
        QLabel#TodoDueBadge {{
            background: rgba(37, 99, 235, 22); color: {t.accent};
            border-radius: 5px; padding: 1px 6px; font: 600 10.5px 'Microsoft YaHei UI';
        }}
        QLabel#TodoDueBadge[overdue="true"] {{
            background: rgba(225, 29, 72, 24); color: #E11D48;
        }}
        QLabel#DoneDateHeader {{
            color: {t.muted_ink}; font: 700 11.5px 'Microsoft YaHei UI'; padding: 6px 2px 2px 2px;
        }}
        QToolButton#TodoJumpBtn, QPushButton#DrawerMiniBtn {{
            border: 1px solid {t.pill_border}; background: {t.pill_bg}; border-radius: 5px;
            padding: 2px 7px; font: 11px 'Microsoft YaHei UI'; color: {t.pill_fg};
        }}
        QToolButton#TodoJumpBtn:hover, QPushButton#DrawerMiniBtn:hover {{
            background: {t.pill_hover_bg}; border-color: {t.accent};
        }}
        QPushButton#DrawerDangerBtn {{
            background: rgba(225, 29, 72, 16); border: 1px solid rgba(225, 29, 72, 65);
            border-radius: 5px; padding: 3px 8px; font: 11px 'Microsoft YaHei UI'; color: #E11D48;
        }}
        QPushButton#DrawerDangerBtn:hover {{ background: rgba(225, 29, 72, 34); }}
        QPushButton#SearchHit {{
            background: {t.card_bg}; border: 1px solid {t.card_border}; border-radius: 8px;
            padding: 8px 10px; text-align: left; font: 12.5px 'Microsoft YaHei UI'; color: {t.ink};
        }}
        QPushButton#SearchHit:hover {{
            background: {t.card_hover_bg}; border-color: {t.card_hover_border};
        }}
        QLabel#SearchSection {{
            color: {t.muted_ink}; font: 700 11.5px 'Microsoft YaHei UI'; padding-top: 4px;
        }}
    """


def build_todo_window_stylesheet(t: BookTheme) -> str:
    return f"""
        QWidget#TodoFloatingWindow {{
            background: {t.drawer_bg}; border: 1px solid {t.spread_frame_border}; border-radius: 10px;
        }}
        QFrame#TodoFloatHeader {{
            background: {t.page_bg}; border-bottom: 1px solid {t.drawer_border};
            border-top-left-radius: 9px; border-top-right-radius: 9px;
        }}
        QLabel#TodoFloatTitle {{
            color: {t.ink}; font: 700 13.5px 'Microsoft YaHei UI';
        }}
        QLabel#TodoFloatCount {{
            background: {t.pill_checked_bg}; color: {t.pill_checked_fg};
            border-radius: 9px; padding: 1px 8px; font: 600 11px 'Microsoft YaHei UI';
        }}
        QToolButton#TodoHeaderBtn {{
            background: transparent; border: 0; border-radius: 5px; color: {t.muted_ink};
            font: 12px 'Microsoft YaHei UI'; padding: 0 4px;
        }}
        QToolButton#TodoHeaderBtn:hover {{ background: {t.pill_hover_bg}; color: {t.ink}; }}
        QToolButton#TodoHeaderBtn:checked {{ background: {t.pill_checked_bg}; color: {t.pill_checked_fg}; }}
    """
