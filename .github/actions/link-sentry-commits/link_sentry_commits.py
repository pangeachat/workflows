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
import urllib.error
import urllib.request

SENTRY = "https://us.sentry.io/api/0"
GITHUB = "https://api.github.com"


def request(url, token, body=None):
    """Return the decoded JSON of a GET, or of a POST when there is a body."""
    call = urllib.request.Request(
        url,
        data=None if body is None else json.dumps(body).encode(),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "link-sentry-commits",
        },
    )
    with urllib.request.urlopen(call, timeout=30) as response:
        return json.load(response)


def new_commits(releases, sha, compare, head):
    """Return the commits to link to `sha`, given the project's newest-first releases.

    `compare(base, sha)` lists the commits in `sha` and not in `base`, or None when
    `base` is not a commit of this repository. `head(sha)` returns the one commit.
    """
    for release in releases:
        if release["version"] == sha and release.get("lastCommit"):
            return []  # Staging already linked the commit production now deploys.
    for release in releases:
        last = release.get("lastCommit")
        if release["version"] == sha or not last:
            continue
        commits = compare(last["id"], sha)
        if commits is not None:
            return commits
    return [head(sha)]  # The project's first linked release.


def main():
    sha = os.environ["GITHUB_SHA"]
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

    releases = request(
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
