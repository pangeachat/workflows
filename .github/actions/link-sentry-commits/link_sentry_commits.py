#!/usr/bin/env python3
"""Tell Sentry which commits a deployed release contains.

Sentry keeps an issue closed after a "Fixes <ISSUE>" commit until that commit is
linked to a release (pangeachat/.github#323). It also resolves the issue again
every time the commit is linked to another release, so each release is sent only
the commits that are new since the last linked one, never a fixed-size window.

Sentry's own lookup (`refs`) is not used: it accepted our commits and linked none.
"""

import json
import os
import re
import urllib.error
import urllib.request
from datetime import datetime

SENTRY = "https://us.sentry.io/api/0"
GITHUB = "https://api.github.com"


def open_url(url, token, body=None):
    """Send a GET, or a POST when there is a body."""
    call = urllib.request.Request(
        url,
        data=None if body is None else json.dumps(body).encode(),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "link-sentry-commits",
        },
    )
    return urllib.request.urlopen(call, timeout=30)


def request(url, token, body=None):
    with open_url(url, token, body) as response:
        return json.load(response)


def pages(url, token):
    """Yield every item of a Sentry list, fetching the next page only when needed."""
    while url:
        with open_url(url, token) as response:
            yield from json.load(response)
            link = response.headers.get("Link", "")
        following = re.search(r'<([^>]+)>; rel="next"; results="true"', link)
        url = following and following.group(1)


def parse_time(text):
    """Parse an API timestamp. Sentry sends fractions of a second and GitHub does not,
    so the two do not compare correctly as text."""
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def full_sha(text):
    """Return the SHA, or stop: Sentry would create a release for any other text."""
    if not re.fullmatch(r"[0-9a-f]{40}", text):
        raise SystemExit(f"The release must be a full commit SHA, not {text!r}.")
    return text


def new_commits(releases, sha, compare, head):
    """Return the commits to link to `sha`, given the project's newest-first releases.

    `compare(base, sha)` lists the commits in `sha` and not in `base`, or None when
    `base` is not a commit of this repository. `head(sha)` returns the one commit.

    A commit in any linked release is left out, not only one in the newest: after a
    production hotfix cut from older code, the newest linked release lacks commits
    that an earlier staging release already linked. The search ends at releases
    created before the oldest remaining commit, which cannot contain it.
    """
    commits = None
    for release in releases:
        last = release.get("lastCommit")
        if release["version"] == sha or not last:
            continue
        if commits is not None and (
            not commits
            or parse_time(release["dateCreated"])
            < min(parse_time(c["commit"]["committer"]["date"]) for c in commits)
        ):
            break
        missing = compare(last["id"], sha)
        if missing is None:
            continue
        if commits is None:
            commits = missing
        else:
            ids = {commit["sha"] for commit in missing}
            commits = [commit for commit in commits if commit["sha"] in ids]
    # With nothing to compare to, this is the project's first linked release.
    return [head(sha)] if commits is None else commits


def main():
    sha = full_sha(os.environ["RELEASE_SHA"])
    repository = os.environ["GITHUB_REPOSITORY"]
    project = os.environ["SENTRY_PROJECT"]
    org = f"{SENTRY}/organizations/pangea-chat"
    sentry_token = os.environ["SENTRY_AUTH_TOKEN"]
    github_token = os.environ["GITHUB_TOKEN"]

    def compare(base, head_sha):
        url = f"{GITHUB}/repos/{repository}/compare/{base}...{head_sha}?per_page=100"
        commits = []
        try:
            while True:
                page = request(f"{url}&page={len(commits) // 100 + 1}", github_token)
                commits += page["commits"]
                if not page["commits"] or len(commits) >= page["total_commits"]:
                    return commits
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            raise

    def head(head_sha):
        return request(f"{GITHUB}/repos/{repository}/commits/{head_sha}", github_token)

    def already_linked():
        try:
            return bool(request(f"{org}/releases/{sha}/", sentry_token)["lastCommit"])
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return False
            raise

    # True when production deploys a commit that staging already linked.
    if already_linked():
        print(f"{sha} is already linked.")
        return
    releases = pages(
        f"{SENTRY}/projects/pangea-chat/{project}/releases/?per_page=100", sentry_token
    )
    commits = new_commits(releases, sha, compare, head)
    if not commits:
        print(f"No new commits to link to {sha}.")
        return
    request(
        f"{org}/releases/",
        sentry_token,
        {
            "version": sha,
            "projects": [project],
            # Sentry wants the newest commit first; GitHub's comparison is oldest first.
            "commits": [
                {
                    "id": commit["sha"],
                    "repository": repository,
                    "message": commit["commit"]["message"],
                    "author_name": commit["commit"]["author"]["name"],
                    "author_email": commit["commit"]["author"]["email"],
                    "timestamp": commit["commit"]["author"]["date"],
                }
                for commit in reversed(commits)
            ],
        },
    )
    print(f"Linked {len(commits)} commits to {sha}.")


if __name__ == "__main__":
    main()
