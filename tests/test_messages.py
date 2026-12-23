import unittest
from datetime import datetime

from bot_schedule import KST
from messages import (
    ADMIN_HELP_TEXT, HELP_TEXT, LEAVE_KEYBOARD, START_TEXT,
    format_digest, format_leave_confirm, format_mode, format_notice_message, format_status,
)

COUNTS = {"subscribers": 3, "bookmarks": 3}


def kst(h, mi, day=23):  # 2026-11-23 is a Monday
    return datetime(2026, 11, day, h, mi, tzinfo=KST)


def status(now, last_crawl, failing=(), started=None):
    return format_status(now, started or kst(9, 0), last_crawl, kst(23, 59), list(failing), COUNTS, "1.4G", "540MB")


def crawl(h, mi, ok=True, new=0, error=None):
    return {"time": kst(h, mi), "ok": ok, "new": new, "error": error}


class StatusTest(unittest.TestCase):
    def test_healthy(self):
        text = status(kst(10, 5), crawl(10, 0, new=2))
        self.assertTrue(text.startswith("<b>[영남대 공지봇] 상태: 정상</b>"), text)
        self.assertIn("성공, 새 공지 2건", text)
        self.assertIn("구독자 3명, 스크랩 3건", text)
        self.assertIn("장애 게시판: 없음", text)

    def test_failing_board_is_warning(self):
        text = status(kst(10, 5), crawl(10, 0), failing=["컴퓨터학부 공지사항"])
        self.assertTrue(text.startswith("<b>[영남대 공지봇] 상태: 점검 필요</b>"), text)
        self.assertIn("컴퓨터학부 공지사항", text)

    def test_stale_crawl_in_window_is_warning(self):
        self.assertTrue(status(kst(10, 40), crawl(10, 0)).startswith("<b>[영남대 공지봇] 상태: 점검 필요</b>"))

    def test_old_crawl_outside_window_is_ok(self):
        self.assertTrue(status(kst(22, 0), crawl(17, 50)).startswith("<b>[영남대 공지봇] 상태: 정상</b>"))

    def test_no_crawl_yet_uses_start_time(self):
        text = status(kst(10, 5), None, started=kst(10, 0))
        self.assertTrue(text.startswith("<b>[영남대 공지봇] 상태: 정상</b>"), text)
        self.assertIn("아직 없음", text)
        self.assertTrue(status(kst(10, 30), None, started=kst(10, 0)).startswith("<b>[영남대 공지봇] 상태: 점검 필요</b>"))

    def test_failed_crawl_error_is_escaped(self):
        text = status(kst(10, 5), crawl(10, 0, ok=False, error="<html> 503"))
        self.assertTrue(text.startswith("<b>[영남대 공지봇] 상태: 점검 필요</b>"), text)
        self.assertIn("&lt;html&gt; 503", text)


class HelpTextTest(unittest.TestCase):
    def test_lists_supported_commands_only(self):
        self.assertIn("/start", HELP_TEXT)
        self.assertIn("/help", HELP_TEXT)
        self.assertIn("/mode", HELP_TEXT)
        self.assertIn("/leave", HELP_TEXT)
        self.assertNotIn("/menu", HELP_TEXT)

    def test_status_only_in_admin_section(self):
        self.assertNotIn("/status", HELP_TEXT)
        self.assertIn("/status", ADMIN_HELP_TEXT)

    def test_start_is_a_guide_pointing_to_help(self):
        self.assertIn("사용법", START_TEXT)
        self.assertIn("/help", START_TEXT)


class DigestTest(unittest.TestCase):
    NAMES = {"general": "영대소식", "it": "컴퓨터학부"}

    def item(self, n, category):
        return {"notice_id": n, "category": category, "title": f"T{n}", "link": f"https://x/{n}"}

    def test_groups_by_board_and_numbers_buttons(self):
        [(text, keyboard)] = format_digest([self.item(1, "it"), self.item(2, "general"), self.item(3, "it")], self.NAMES)
        self.assertTrue(text.startswith("<b>[영남대 공지봇] 오늘의 공지 3건</b>"), text)
        self.assertLess(text.index("영대소식"), text.index("컴퓨터학부"))
        self.assertEqual(text.count("컴퓨터학부"), 1)
        self.assertIn("1. <a href='https://x/2'>T2</a>", text)
        self.assertEqual([b["callback_data"] for b in keyboard["inline_keyboard"][0]], ["bm:2", "bm:1", "bm:3"])

    def test_splits_every_ten_with_running_numbers(self):
        messages = format_digest([self.item(n, "it") for n in range(1, 13)], self.NAMES)
        self.assertEqual(len(messages), 2)
        self.assertIn("12건 (2/2)", messages[1][0])
        self.assertIn("11. ", messages[1][0])
        self.assertEqual([len(row) for row in messages[0][1]["inline_keyboard"]], [5, 5])
        self.assertEqual(
            messages[1][1]["inline_keyboard"],
            [[{"text": "11", "callback_data": "bm:11"}, {"text": "12", "callback_data": "bm:12"}]],
        )

    def test_title_and_link_are_escaped(self):
        item = {"notice_id": 1, "category": "it", "title": "<b>&", "link": "https://x/'><b>"}
        [(text, _)] = format_digest([item], self.NAMES)
        self.assertIn("&lt;b&gt;&amp;", text)
        self.assertNotIn("'><b>", text)

    def test_leave_confirm_names_scrap_count_and_has_cancel(self):
        self.assertIn("스크랩 5건", format_leave_confirm(5))
        self.assertIn("되돌릴 수 없습니다", format_leave_confirm(0))
        self.assertEqual([b["callback_data"] for b in LEAVE_KEYBOARD["inline_keyboard"][0]], ["leave:yes", "leave:no"])

    def test_mode_text_shows_current(self):
        self.assertIn("현재: 하루 한 번", format_mode("daily"))
        self.assertIn("현재: 즉시 알림", format_mode("instant"))


class FormatNoticeMessageTest(unittest.TestCase):
    def test_title_with_html_characters_is_escaped(self):
        post = {"title": "<2026> 장학금 & 근로 안내", "link": "https://www.yu.ac.kr/a?x=1&y=2"}
        text = format_notice_message("영대소식", post)
        self.assertIn("&lt;2026&gt; 장학금 &amp; 근로 안내", text)
        self.assertIn("href='https://www.yu.ac.kr/a?x=1&amp;y=2'", text)
        self.assertNotIn("<2026>", text)

    def test_quote_in_link_cannot_break_attribute(self):
        text = format_notice_message("영대소식", {"title": "t", "link": "https://x/'><b>x"})
        self.assertNotIn("'><b>", text)

    def test_plain_title_unchanged(self):
        text = format_notice_message("영대소식", {"title": "일반 공지", "link": "https://x/1"})
        self.assertEqual(
            text,
            "<b>🚨 [영대소식 새 공지!]</b>\n\n일반 공지\n\n👉 <a href='https://x/1'>공지 본문 바로가기</a>",
        )


if __name__ == "__main__":
    unittest.main()
