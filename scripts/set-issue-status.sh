#!/usr/bin/env bash
# Set the native GitHub status of one issue; usage: scripts/set-issue-status.sh <number> <status name>
set -euo pipefail

number=${1:?issue number is missing}
export STATUS=${2:?status name is missing}

ids=$(gh api graphql -F owner='{owner}' -F repo='{repo}' -F number="$number" -f query='
  query($owner: String!, $repo: String!, $number: Int!) {
    repository(owner: $owner, name: $repo) {
      issue(number: $number) { id }
      planningStatuses(first: 100) { nodes { id name } }
    }
  }' --jq '.data.repository | .issue.id as $issue
    | .planningStatuses.nodes[] | select(.name == env.STATUS) | "\($issue) \(.id)"')
[ -n "$ids" ] || { echo "no status named '$STATUS' in this repo" >&2; exit 1; }

gh api graphql -f issue="${ids% *}" -f status="${ids#* }" -f query='
  mutation($issue: ID!, $status: ID!) {
    setIssueStatus(input: { issueId: $issue, statusId: $status }) {
      issue { number state status { name } }
    }
  }' --jq '.data.setIssueStatus.issue'
