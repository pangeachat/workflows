"""Which commits each deploy sends to Sentry. Run: python3 -m unittest discover tests"""

import importlib.util
import unittest
from pathlib import Path

PATH = (
    Path(__file__).parents[1]
    / ".github/actions/link-sentry-commits/link_sentry_commits.py"
)
spec = importlib.util.spec_from_file_location("link_sentry_commits", PATH)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def release(version, last=None):
    return {"version": version, "lastCommit": {"id": last} if last else None}


class NewCommitsTests(unittest.TestCase):
    def run_case(self, releases, known):
        self.compared = []

        def compare(base, sha):
            self.compared.append((base, sha))
            return known.get(base)

        return module.new_commits(releases, "new", compare, lambda sha: f"head:{sha}")

    def test_sends_only_commits_since_the_last_linked_release(self):
        releases = [release("new"), release("unlinked"), release("old", "old")]
        self.assertEqual(self.run_case(releases, {"old": ["a", "b"]}), ["a", "b"])
        self.assertEqual(self.compared, [("old", "new")])

    def test_release_already_linked_on_staging_sends_nothing(self):
        self.assertEqual(self.run_case([release("new", "new")], {}), [])
        self.assertEqual(self.compared, [])

    def test_rollback_sends_nothing(self):
        self.assertEqual(self.run_case([release("newer", "newer")], {"newer": []}), [])

    def test_skips_a_release_whose_commit_is_not_in_the_repository(self):
        releases = [release("gone", "gone"), release("old", "old")]
        self.assertEqual(self.run_case(releases, {"old": ["a"]}), ["a"])

    def test_first_linked_release_sends_only_its_own_commit(self):
        self.assertEqual(self.run_case([release("new")], {}), ["head:new"])


if __name__ == "__main__":
    unittest.main()
