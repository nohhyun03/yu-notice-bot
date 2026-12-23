import os
import sqlite3
import tempfile
import unittest

import db


class DbTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        db.init_db(os.path.join(self.tmp.name, "t.db"))

    def tearDown(self):
        self.tmp.cleanup()

    def test_subscriptions_roundtrip(self):
        db.set_subscriptions("1", "A", ["general"])
        self.assertEqual(db.get_subscriptions("1"), ["general"])
        self.assertEqual(db.list_subscribers(), [{"chat_id": "1", "name": "A", "subscriptions": ["general"], "mode": "instant"}])
        self.assertEqual(db.get_subscriptions("unknown"), [])

    def test_add_bookmark_twice(self):
        self.assertTrue(db.add_bookmark("1", "T", "https://x/1"))
        self.assertFalse(db.add_bookmark("1", "T", "https://x/1"))
        self.assertEqual(len(db.list_bookmarks("1")), 1)

    def test_delete_other_users_bookmark(self):
        db.add_bookmark("1", "T", "https://x/1")
        bookmark_id = db.list_bookmarks("1")[0]["id"]
        self.assertFalse(db.delete_bookmark("2", bookmark_id))
        self.assertEqual(len(db.list_bookmarks("1")), 1)
        self.assertTrue(db.delete_bookmark("1", bookmark_id))
        self.assertEqual(db.list_bookmarks("1"), [])

    def test_connection_closed_after_error(self):
        with self.assertRaises(sqlite3.OperationalError):
            with db._connect() as conn:
                conn.execute("SELECT * FROM missing_table")
        with self.assertRaises(sqlite3.ProgrammingError):
            conn.execute("SELECT 1")  # closed connection

    def test_mode_needs_subscriber_and_survives_board_changes(self):
        self.assertIsNone(db.get_mode("1"))
        self.assertFalse(db.set_mode("1", "daily"))
        db.set_subscriptions("1", "A", ["general"])
        self.assertEqual(db.get_mode("1"), "instant")
        self.assertTrue(db.set_mode("1", "daily"))
        db.set_subscriptions("1", "A", ["it"])
        self.assertEqual(db.get_mode("1"), "daily")
        with self.assertRaises(ValueError):
            db.set_mode("1", "weekly")

    def test_digest_queue_roundtrip(self):
        a = db.remember_notice("general", "1", "T1", "https://x/1")
        b = db.remember_notice("it", "2", "T2", "https://x/2")
        for n in (a, b, a):
            db.queue_digest("1", n)
        self.assertEqual([i["title"] for i in db.list_digests()["1"]], ["T1", "T2"])
        db.clear_digest("1", [a])
        self.assertEqual([i["notice_id"] for i in db.list_digests()["1"]], [b])
        db.clear_digest("1", [b])
        self.assertEqual(db.list_digests(), {})

    def test_old_database_gets_mode_column(self):
        path = os.path.join(self.tmp.name, "old.db")
        conn = sqlite3.connect(path)
        conn.execute(
            "CREATE TABLE subscribers (chat_id TEXT PRIMARY KEY, name TEXT NOT NULL DEFAULT '', "
            "subscriptions TEXT NOT NULL DEFAULT '[]', updated_at TEXT NOT NULL)"
        )
        conn.execute("INSERT INTO subscribers VALUES ('9', 'Old', '[]', 'x')")
        conn.commit()
        conn.close()
        db.init_db(path)
        self.assertEqual(db.get_mode("9"), "instant")

    def test_delete_user_removes_only_their_data(self):
        db.set_subscriptions("1", "A", ["general"])
        db.set_subscriptions("2", "B", ["general"])
        db.add_bookmark("1", "T", "https://x/1")
        db.add_bookmark("2", "T", "https://x/1")
        db.queue_digest("1", db.remember_notice("general", "1", "T", "https://x/1"))
        self.assertTrue(db.delete_user("1"))
        self.assertIsNone(db.get_mode("1"))
        self.assertEqual(db.list_bookmarks("1"), [])
        self.assertEqual(db.list_digests(), {})
        self.assertEqual([s["chat_id"] for s in db.list_subscribers()], ["2"])
        self.assertEqual(len(db.list_bookmarks("2")), 1)
        self.assertFalse(db.delete_user("1"))

    def test_remember_notice_is_idempotent(self):
        first = db.remember_notice("general", "100", "T", "https://x/100")
        second = db.remember_notice("general", "100", "T", "https://x/100")
        self.assertEqual(first, second)

    def test_parse_bookmark_data_rejects_garbage(self):
        self.assertEqual(db.parse_bookmark_data("bm:5"), 5)
        for bad in ["bm:abc", "xx", "", "bm:", "bm:²", "bm:" + "9" * 30]:
            self.assertIsNone(db.parse_bookmark_data(bad), bad)

    def test_bookmark_notice_missing(self):
        self.assertEqual(db.bookmark_notice("1", 999), "missing")
        notice_id = db.remember_notice("general", "100", "T", "https://x/100")
        self.assertEqual(db.bookmark_notice("1", notice_id), "added")
        self.assertEqual(db.bookmark_notice("1", notice_id), "exists")


if __name__ == "__main__":
    unittest.main()
