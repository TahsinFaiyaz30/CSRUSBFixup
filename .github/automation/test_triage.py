"""Offline fixtures. No GitHub credentials, network requests or live posts."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import triage as t


def item(n, kind="Issue", title="[Bug] JBL Charge 5 audio drops during playback",
         body="The speaker stops playing whenever the mouse reconnects after a long idle period.",
         author="reporter", tags=(), **extra):
    obj = {"number": n, "__typename": kind, "title": title, "body": body, "id": str(n),
           "closed": False, "locked": False, "author": {"login": author},
           "labels": {"nodes": [{"name": name} for name in tags]}}
    if kind == "Discussion":
        obj["category"] = {"slug": "q-a"}
    if kind == "PullRequest":
        obj.update(baseRefName="main", headRefOid="abc")
    return {**obj, **extra}


class TriageTests(unittest.TestCase):
    def test_exact_repeat_in_each_channel(self):
        for kind in t.KINDS:
            old, new = item(1, kind), item(2, kind)
            labels, note, target = t.plan(new, [old, new], new=True)
            self.assertEqual(target, old)
            self.assertIn("duplicate", labels)
            self.assertIn("#1", note)
            self.assertNotIn("needs triage", labels)

    def test_different_device_problem_is_independent(self):
        old = item(1)
        new = item(2, title="JBL Charge 5 missing in Settings", body="The discovery list stays empty.")
        labels, note, target = t.plan(new, [old], new=True)
        self.assertIsNone(target)
        self.assertNotIn("possible duplicate", labels)
        self.assertIn("Related hardware", note)
        self.assertIn("JBL Charge 5", labels)

    def test_same_title_from_another_reporter_needs_review(self):
        labels, note, target = t.plan(item(2, author="independent"), [item(1)], new=True)
        self.assertIsNone(target)
        self.assertIn("possible duplicate", labels)
        self.assertIn("#1", note)

    def test_different_setup_or_results_never_close(self):
        new = item(2, body="I tested a different controller revision and a different system.")
        self.assertIsNone(t.plan(new, [item(1)], new=True)[2])
        for prior in (item(1, closed=True), item(1, locked=True), item(1, tags=("duplicate",)),
                      item(1, tags=("skip triage",)), item(1, "Discussion"), item(1, "PullRequest")):
            self.assertIsNone(t.plan(item(2), [prior], new=True)[2])

    def test_different_pull_request_contents(self):
        old = item(1, "PullRequest")
        for change in ({"headRefOid": "other"}, {"baseRefName": "release"}, {"headRefOid": None}):
            self.assertIsNone(t.plan(item(2, "PullRequest", **change), [old], new=True)[2])

    def test_reopen_or_manual_run_cannot_close(self):
        self.assertIsNone(t.plan(item(2), [item(1)], new=False)[2])

    def test_original_does_not_match_itself_or_later_posts(self):
        self.assertEqual(t.match(item(1), [item(1), item(2)]), (None, None))

    def test_untouched_form(self):
        obj = item(2, title="[Bug] ", body="### What happened?\nExpected:\nActual:\nSteps:\n")
        labels, note, target = t.plan(obj, [dict(obj, number=1)], new=True)
        self.assertIsNone(target)
        self.assertIn("needs info", labels)
        self.assertIn("steps to reproduce", note)
        self.assertFalse(t.missing(item(2, body="Expected:\nA sustained Bluetooth connection.\nActual: It dropped.")))

    def test_no_label_from_links_checklist_or_prompt(self):
        obj = item(1, title="[Bug] Mouse delay", body="### BLE audio\n- [ ] USB checks\n"
                   "https://github.com/example/repo/blob/main/docs/input.md\nA delay moving the pointer.")
        self.assertEqual(t.classify(obj), {"bug"})

    def test_pr_paths(self):
        labels = t.classify(item(1, "PullRequest"), ["docs/install.md", ".github/CODEOWNERS",
                                                     "tools/test_ci.cpp", "scripts/build.sh"])
        self.assertTrue({"documentation", "automation", "tests", "build"} <= labels)

    def test_discussion_category_and_announcement(self):
        self.assertIn("question", t.classify(item(1, "Discussion")))
        self.assertEqual(t.plan(item(1, "Discussion", category={"slug": "announcements"}), []),
                         ({"announcement"}, "", None))

    def test_override_and_locked_items(self):
        for obj in (item(1, closed=True), item(1, locked=True), item(1, tags=("skip triage",))):
            self.assertEqual(t.triage(obj, [], {}, True, True, False), "skipped")

    def test_never_treat_a_users_text_as_a_bot_comment(self):
        fake = {"body": t.MARK + " -->", "author": {"login": "reporter"}}
        with patch.object(t, "connection", return_value=[fake]):
            self.assertIsNone(t.bot_note(item(1)))

    def test_notes_never_echo_user_text_or_commands(self):
        user_value = "important @someone <b>raw</b>"
        new = item(2, title="[Bug] JBL Charge 5 " + user_value, body="Actual:")
        self.assertNotIn(user_value, t.plan(new, [item(1)], new=True)[1])

    def test_link_precedes_close_and_correct_target_for_all_three_kinds(self):
        for kind in t.KINDS:
            old, obj = item(1, kind), item(2, kind)
            ids = {name: name for name in t.plan(obj, [old], new=True)[0]}
            with patch.object(t, "graphql") as api, patch.object(t, "connection", return_value=[]):
                t.triage(obj, [old], ids, True, True, False)
                calls = api.call_args_list
                self.assertIn("#1", calls[-2].kwargs["body"])
                self.assertIn("close" + kind, calls[-1].args[0])
                self.assertEqual(calls[-1].kwargs["id"], "2")
                if kind == "Issue":
                    self.assertEqual(calls[-1].kwargs["first"], "1")

    def test_comment_failure_leaves_the_repeat_open(self):
        with patch.object(t, "bot_note", return_value=None), patch.object(t, "change_labels"), \
                patch.object(t, "write_note", side_effect=RuntimeError), patch.object(t, "close_repeat") as close:
            with self.assertRaises(RuntimeError):
                t.triage(item(2), [item(1)], {}, True, True, False)
            close.assert_not_called()

    def test_exact_same_note_not_posted_twice(self):
        with patch.object(t, "graphql") as api:
            t.write_note(item(1), {"id": "2", "body": "same"}, "same")
            api.assert_not_called()

    def test_batch_only_labels(self):
        with patch.object(t, "change_labels"), patch.object(t, "write_note") as note, \
                patch.object(t, "close_repeat") as close:
            t.triage(item(2), [item(1)], {}, False, True, True)
            note.assert_not_called()
            close.assert_not_called()


if __name__ == "__main__":
    unittest.main()
