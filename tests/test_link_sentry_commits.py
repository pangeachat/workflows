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


def release(version, last=None, day=9):
    return {
        "version": version,
        "lastCommit": {"id": last} if last else None,
        "dateCreated": f"2026-12-{day:02}T00:00:00.000000Z",
    }


def commits(*shas):
    return [
        {"sha": sha, "commit": {"committer": {"date": "2026-12-05T00:00:00Z"}}}
        for sha in shas
    ]


class NewCommitsTests(unittest.TestCase):
    def run_case(self, releases, known):
        """`known` maps a release's commit to the commits "new" has and it lacks."""
        self.compared = []

        def compare(base, sha):
            self.compared.append(base)
            return commits(*known[base]) if base in known else None

        sent = module.new_commits(
            releases, "new", compare, lambda sha: {"sha": f"head:{sha}"}
        )
        return [commit["sha"] for commit in sent]

    def test_sends_only_commits_since_the_last_linked_release(self):
        releases = [release("new"), release("unlinked"), release("old", "old")]
        self.assertEqual(self.run_case(releases, {"old": ["a", "b"]}), ["a", "b"])
        self.assertEqual(self.compared, ["old"])

    def test_staging_after_a_production_hotfix_does_not_resend_staging_commits(self):
        # The hotfix was cut from older code, so it lacks s1, which staging linked.
        releases = [release("hotfix", "hotfix"), release("staging", "staging")]
        known = {"hotfix": ["s1", "s2"], "staging": ["s2"]}
        self.assertEqual(self.run_case(releases, known), ["s2"])

    def test_a_hotfix_merged_back_is_not_resent(self):
        releases = [release("staging", "staging"), release("hotfix", "hotfix")]
        known = {"staging": ["h1", "s2"], "hotfix": ["s1", "s2"]}
        self.assertEqual(self.run_case(releases, known), ["s2"])

    def test_rollback_sends_nothing(self):
        self.assertEqual(self.run_case([release("newer", "newer")], {"newer": []}), [])

    def test_skips_a_release_whose_commit_is_not_in_the_repository(self):
        releases = [release("gone", "gone"), release("old", "old")]
        self.assertEqual(self.run_case(releases, {"old": ["a"]}), ["a"])

    def test_first_linked_release_sends_only_its_own_commit(self):
        self.assertEqual(self.run_case([release("new")], {}), ["head:new"])

    def test_a_hotfix_merged_back_after_many_releases_is_not_resent(self):
        releases = [release(f"s{n}", f"s{n}") for n in range(50)]
        releases.append(release("hotfix", "hotfix", day=6))
        known = {f"s{n}": ["hotfix", "merge"] for n in range(50)}
        known["hotfix"] = ["merge"]
        self.assertEqual(self.run_case(releases, known), ["merge"])

    def test_a_release_made_in_the_same_second_as_the_commit_is_compared(self):
        hotfix = release("hotfix", "hotfix")
        hotfix["dateCreated"] = "2026-12-05T00:00:00.500000Z"
        known = {"staging": ["hotfix", "merge"], "hotfix": ["merge"]}
        releases = [release("staging", "staging"), hotfix]
        self.assertEqual(self.run_case(releases, known), ["merge"])

    def test_stops_at_releases_older_than_the_commits(self):
        releases = [release("last", "last"), release("old", "old", day=4)]
        self.assertEqual(self.run_case(releases, {"last": ["a"], "old": []}), ["a"])
        self.assertEqual(self.compared, ["last"])


class FullShaTests(unittest.TestCase):
    def test_accepts_a_full_sha(self):
        self.assertEqual(module.full_sha("a1" * 20), "a1" * 20)

    def test_stops_on_anything_else(self):
        for text in ("", "latest", "a1b2c3d", "a1" * 20 + "\n"):
            with self.subTest(text), self.assertRaises(SystemExit):
                module.full_sha(text)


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
