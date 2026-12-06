#!/usr/bin/env bash
# Validate the actual checkout, not the UI-selected branch label.
set -euo pipefail
actual="$(git rev-parse HEAD)"
echo "OS4_BUILD_CHECKOUT_SHA=$actual"
echo "OS4_WORKFLOW_EVENT_SHA=${GITHUB_SHA:?missing GITHUB_SHA}"
[[ "$actual" == "$GITHUB_SHA" ]] || {
  echo "::error::实际检出提交与本次工作流提交不一致，禁止继续构建"; exit 1;
}
# Development branches may test code but must not silently use stale or
# changed OTA/LKG configuration. Keep the live dev configuration authoritative.
git fetch --no-tags origin +refs/heads/dev:refs/remotes/origin/dev
git diff --quiet refs/remotes/origin/dev HEAD -- .github/config/ || {
  echo "::error::本次提交的配置与当前 dev 不一致，请先同步最新 dev 后再构建"
  git diff --name-only refs/remotes/origin/dev HEAD -- .github/config/
  exit 1
}
echo "OS4_BUILD_CHECKOUT_IDENTITY=PASS"
