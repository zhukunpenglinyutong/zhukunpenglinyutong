"""Collect public GitHub activity by Beijing calendar day, with no local cache."""

import datetime as dt
import json
import re
import subprocess
import time

BEIJING = dt.timezone(dt.timedelta(hours=8))
PROJECTS = ("jetbrains-cc-gui", "desktop-cc-gui", "new-bot")


def _graphql(query, variables):
    payload = json.dumps({"query": query, "variables": variables})
    for attempt in range(4):
        try:
            process = subprocess.run(
                ["gh", "api", "graphql", "--input", "-"],
                input=payload, text=True, capture_output=True, timeout=30,
            )
            if process.returncode == 0:
                result = json.loads(process.stdout)
                if not result.get("errors") and result.get("data"):
                    return result["data"]
            if "rate limit" in process.stderr.lower():
                raise RuntimeError("GitHub rate limit reached. Retry the workflow later.")
        except (subprocess.TimeoutExpired, json.JSONDecodeError):
            pass
        if attempt < 3:
            time.sleep(2 ** attempt)
    # Do not expose gh output or partial GraphQL data in workflow logs.
    raise RuntimeError("GitHub GraphQL request failed or returned incomplete data.")


class _SearchLimit(Exception):
    """GitHub exposes at most 1,000 search results for a single query."""


def _nodes(query, path, **variables):
    cursor = None
    seen = set()
    expected = None
    while True:
        page = _graphql(query, dict(variables, cursor=cursor))
        for field in path.split("."):
            page = page[field]
        if "issueCount" in page and page["issueCount"] > 1000:
            raise _SearchLimit
        count = page.get("totalCount", page.get("issueCount"))
        if expected is None:
            expected = count
        if count is None or count != expected:
            raise RuntimeError(f"Unstable GitHub result count for {path}.")
        for node in page["nodes"]:
            if not node or not node["id"] or node["id"] in seen:
                raise RuntimeError(f"Missing or duplicate node in {path}.")
            seen.add(node["id"])
            yield node
        info = page["pageInfo"]
        if not info["hasNextPage"]:
            if len(seen) != expected:
                raise RuntimeError(f"Incomplete pagination for {path}.")
            return
        if not page["nodes"] or not info["endCursor"] or info["endCursor"] == cursor:
            raise RuntimeError(f"Invalid pagination cursor for {path}.")
        cursor = info["endCursor"]


def _repositories(login):
    for field, qualifier in (
        ("repositories", "ownerAffiliations: [OWNER]"),
        ("repositoriesContributedTo", "contributionTypes: [COMMIT]"),
    ):
        query = """
          query($login: String!, $cursor: String) {
            user(login: $login) {
              repos: FIELD(privacy: PUBLIC, FILTER, first: 100, after: $cursor) {
                totalCount pageInfo { hasNextPage endCursor }
                nodes { id name visibility isFork pushedAt stargazerCount
                        owner { login } defaultBranchRef { target { id } } }
              }
            }
          }
        """.replace("FIELD", field).replace("FILTER", qualifier)
        yield from _nodes(query, "user.repos", login=login)


def _commits(head, user, since):
    # Follow the captured default-branch tip even if the branch moves mid-run.
    query = """
      query($head: ID!, $user: ID!, $since: GitTimestamp!, $cursor: String) {
        node(id: $head) {
          ... on Commit {
            history(first: 100, after: $cursor, since: $since, author: {id: $user}) {
              totalCount pageInfo { hasNextPage endCursor }
              nodes { id: oid authoredDate author { user { id } } }
            }
          }
        }
      }
    """
    for commit in _nodes(query, "node.history", head=head, user=user, since=since):
        if ((commit["author"] or {}).get("user") or {}).get("id") == user:
            yield commit


def _merged(login, scope, start, end):
    query = """
      query($filter: String!, $cursor: String) {
        search(type: ISSUE, query: $filter, first: 100, after: $cursor) {
          issueCount pageInfo { hasNextPage endCursor }
          nodes {
            ... on PullRequest { id mergedAt mergedBy { login } repository { visibility } }
          }
        }
      }
    """
    search = f"is:pr is:public is:merged {scope}:{login} merged:{start}..{end}"
    try:
        for pr in _nodes(query, "search", filter=search):
            if pr["repository"]["visibility"] != "PUBLIC":
                raise RuntimeError("Unexpected non-public pull request.")
            if (pr["mergedBy"] or {}).get("login", "").lower() == login.lower():
                yield pr
    except _SearchLimit:
        if start == end:
            raise RuntimeError("Too many PRs in one day for GitHub search.") from None
        middle = start + (end - start) // 2
        yield from _merged(login, scope, start, middle)
        yield from _merged(login, scope, middle + dt.timedelta(days=1), end)


def _comments(login):
    query = """
      query($login: String!, $cursor: String) {
        user(login: $login) {
          issueComments(first: 100, after: $cursor) {
            totalCount pageInfo { hasNextPage endCursor }
            nodes { id createdAt repository { visibility } issue { id } pullRequest { id } }
          }
        }
      }
    """
    for comment in _nodes(query, "user.issueComments", login=login):
        if (comment["repository"]["visibility"] == "PUBLIC"
                and comment["issue"] and not comment["pullRequest"]):
            yield comment


def _day(timestamp):
    return dt.datetime.fromisoformat(timestamp.replace("Z", "+00:00")).astimezone(BEIJING).date()


def collect(login: str, end: dt.date) -> tuple[list[dict], dict[str, int]]:
    """Return 365 ascending daily counts through end (inclusive) and project stars."""
    if not re.fullmatch(r"[a-zA-Z0-9-]+", login):
        raise ValueError("Invalid GitHub login.")
    start = end - dt.timedelta(days=364)
    counts = {start + dt.timedelta(days=i): {"commits": set(), "prs": set(), "issues": set()}
              for i in range(365)}

    def record(timestamp, metric, key):
        day = _day(timestamp)
        if day in counts:
            counts[day][metric].add(key)

    user = _graphql("query($login: String!) { user(login: $login) { id } }",
                    {"login": login})["user"]["id"]
    repos = {repo["id"]: repo for repo in _repositories(login)
             if repo["visibility"] == "PUBLIC" and not repo["isFork"]}
    stars = {r["name"]: r["stargazerCount"] for r in repos.values()
             if r["owner"]["login"].lower() == login.lower() and r["name"] in PROJECTS}
    if set(stars) != set(PROJECTS) or any(type(n) is not int or n < 0 for n in stars.values()):
        raise RuntimeError("Incomplete public project star counts.")

    # History filters by committer time. Pad the start, then use the author date.
    cutoff = start - dt.timedelta(days=3)
    since = dt.datetime.combine(cutoff, dt.time.min, BEIJING).astimezone(dt.timezone.utc)
    for repo in repos.values():
        if repo["defaultBranchRef"] and repo["pushedAt"] and _day(repo["pushedAt"]) >= cutoff:
            head = repo["defaultBranchRef"]["target"]["id"]
            for commit in _commits(head, user, since.isoformat()):
                record(commit["authoredDate"], "commits", commit["id"])

    # GitHub search dates use UTC. Cover both edges, then filter in Beijing time.
    for scope in ("user", "involves"):
        for pr in _merged(login, scope, start - dt.timedelta(days=1), end):
            record(pr["mergedAt"], "prs", pr["id"])
    for comment in _comments(login):
        record(comment["createdAt"], "issues", comment["issue"]["id"])

    days = [{"date": str(day), **{k: len(v) for k, v in metrics.items()}}
            for day, metrics in counts.items()]
    return days, stars
