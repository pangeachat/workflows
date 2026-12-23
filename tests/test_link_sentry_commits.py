"""Which commits each deploy sends to Sentry. Run: python3 -m unittest discover tests"""

import importlib.util
import io
import json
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

    def test_rollback_sends_nothing(self):
        self.assertEqual(self.run_case([release("newer", "newer")], {"newer": []}), [])

    def test_skips_a_release_whose_commit_is_not_in_the_repository(self):
        releases = [release("gone", "gone"), release("old", "old")]
        self.assertEqual(self.run_case(releases, {"old": ["a"]}), ["a"])

    def test_first_linked_release_sends_only_its_own_commit(self):
        self.assertEqual(self.run_case([release("new")], {}), ["head:new"])


class PagesTests(unittest.TestCase):
    def setUp(self):
        self.opened = []

        def open_url(url, token, body=None):
            self.opened.append(url)
            more = "true" if url == "p1" else "false"
            response = io.StringIO(json.dumps([url + "-a", url + "-b"]))
            response.headers = {
                "Link": '<p0>; rel="previous"; results="false"; cursor="0:0:1", '
                f'<p2>; rel="next"; results="{more}"; cursor="0:100:0"'
            }
            return response

        original = module.open_url
        module.open_url = open_url
        self.addCleanup(setattr, module, "open_url", original)

    def test_reads_every_page(self):
        self.assertEqual(
            list(module.pages("p1", "t")), ["p1-a", "p1-b", "p2-a", "p2-b"]
        )

    def test_stops_fetching_once_the_caller_has_enough(self):
        next(module.pages("p1", "t"))
        self.assertEqual(self.opened, ["p1"])


if __name__ == "__main__":
    unittest.main()
