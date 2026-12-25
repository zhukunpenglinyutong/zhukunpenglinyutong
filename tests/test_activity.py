"""Offline checks for the public GitHub activity snapshot."""

import json
from datetime import date
from subprocess import CompletedProcess
from unittest import TestCase
from unittest.mock import patch

from scripts import activity

END = date(2026, 1, 1)
BEFORE = "2025-12-31T15:59:59Z"
MIDNIGHT = "2025-12-31T16:00:00Z"
PUBLIC = {"visibility": "PUBLIC"}


def page(*nodes, cursor=None, total=None):
    return {
        "nodes": nodes,
        "totalCount": len(nodes) if total is None else total,
        "pageInfo": {"hasNextPage": cursor is not None, "endCursor": cursor},
    }


def github(query, variables):
    if "repos:" in query:
        repos = [
            dict(PUBLIC, id=name, name=name, owner={"login": "alice"}, isFork=False,
                 pushedAt=MIDNIGHT, defaultBranchRef={"target": {"id": name}}, stargazerCount=i)
            for i, name in enumerate(("jetbrains-cc-gui", "desktop-cc-gui", "new-bot"))
        ]
        return {"user": {"repos": page(*repos)}}
    if "history(" in query:
        # The same commit may be reachable from several default branches.
        commit = {"id": "sha", "authoredDate": MIDNIGHT, "author": {"user": {"id": "u"}}}
        return {"node": {"history": page(
            commit, dict(commit, id="other", author=None),
            dict(commit, id="future", authoredDate="2026-01-01T16:00:00Z"),
        )}}
    if "search(" in query:
        # Both search scopes return the same PRs. Only the merge actor counts.
        pr = {"id": "p", "mergedAt": BEFORE, "mergedBy": {"login": "Alice"}, "repository": PUBLIC}
        results = page(pr, dict(pr, id="other", mergedBy={"login": "bob"}))
        results["issueCount"] = results.pop("totalCount")
        return {"search": results}
    if "issueComments(" in query:
        comment = {"id": "a", "createdAt": MIDNIGHT, "issue": {"id": "i"},
                   "pullRequest": None, "repository": PUBLIC}
        if variables["cursor"] is None:
            comments = page(dict(comment, id="before", createdAt=BEFORE), comment,
                            cursor="next", total=5)
        else:
            comments = page(
                dict(comment, id="repeat"),
                dict(comment, id="pr", issue={"id": "p"}, pullRequest={"id": "p"}),
                dict(comment, id="hidden", issue={"id": "secret"}, repository={"visibility": "PRIVATE"}),
                total=5,
            )
        return {"user": {"issueComments": comments}}
    return {"user": {"id": "u"}}


class ActivityTests(TestCase):
    @patch.object(activity, "_graphql", new=github)
    def test_public_daily_counts_across_beijing_midnight(self):
        days, stars = activity.collect("alice", END)
        self.assertEqual(stars, {"jetbrains-cc-gui": 0, "desktop-cc-gui": 1, "new-bot": 2})
        self.assertEqual(len(days), 365)
        self.assertEqual(days[0], dict(date="2025-01-02", commits=0, prs=0, issues=0))
        self.assertEqual(days[-2], dict(date="2025-12-31", commits=0, prs=1, issues=1))
        self.assertEqual(days[-1], dict(date="2026-01-01", commits=1, prs=0, issues=1))

    @patch.object(activity, "_graphql")
    def test_large_pr_search_splits_into_non_overlapping_days(self, query):
        empty = {"search": {"issueCount": 0, "nodes": [], "pageInfo": {"hasNextPage": False}}}
        query.side_effect = [{"search": {"issueCount": 1001}}, empty, empty]
        list(activity._merged("alice", "user", date(2025, 12, 31), END))
        windows = [call.args[1]["filter"].split("merged:")[-1] for call in query.call_args_list]
        self.assertEqual(windows[1:], ["2025-12-31..2025-12-31", "2026-01-01..2026-01-01"])

    def test_incomplete_page_cannot_be_published(self):
        incomplete = {"user": {"id": "u", "repos": page(total=1)}}
        with patch.object(activity, "_graphql", return_value=incomplete):
            with self.assertRaisesRegex(RuntimeError, "Incomplete pagination"):
                activity.collect("alice", END)

    @patch("scripts.activity.time.sleep")
    @patch("scripts.activity.subprocess.run")
    def test_partial_graphql_response_is_rejected(self, run, _sleep):
        output = {"data": {"user": {"id": "u"}}, "errors": [{"message": "partial response"}]}
        run.return_value = CompletedProcess(["gh"], 0, stdout=json.dumps(output), stderr="")
        with self.assertRaisesRegex(RuntimeError, "GraphQL"):
            activity.collect("alice", END)
