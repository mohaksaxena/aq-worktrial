#!/usr/bin/env bash
# Wrapper around harbor that auto-injects the Claude Code OAuth token from the macOS Keychain.
# Usage: ./harbor.sh run -p test0 -a claude-code -m claude-sonnet-4-6

set -euo pipefail

CLAUDE_CODE_OAUTH_TOKEN=$(
    security find-generic-password -s "Claude Code-credentials" -w \
    | python3 -c "import sys,json; d=json.load(sys.stdin); print(d['claudeAiOauth']['accessToken'])"
)
export CLAUDE_CODE_OAUTH_TOKEN

exec harbor "$@"
