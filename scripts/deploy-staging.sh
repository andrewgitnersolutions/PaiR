#!/usr/bin/env bash
# ==============================================================================
# RaiseMark Website: deploy to staging and open the publish pull request
#
#   1. Push the `staging` branch to RM-Website
#   2. Publish a preview build to raisemark-staging (partner review)
#   3. Open (or update) the pull request `staging` -> `main` in RM-Website
#
# Merging that pull request is the approval: GitHub Pages serves `main`, so the
# merge publishes to raisemarkai.com. This script never pushes to `main`.
#
# Usage: ./scripts/deploy-staging.sh [--dry-run]
# ==============================================================================

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

SITE_REPO="andrewgitnersolutions/RM-Website"
STAGING_REPO_URL="https://github.com/andrewgitnersolutions/raisemark-staging.git"
STAGING_URL="https://andrewgitnersolutions.github.io/raisemark-staging/"
REVIEW_DOC="https://docs.google.com/document/d/1wSIiooveooBB19nOV8PheYy88YgQ4S8x9sz9SBHQCm4/edit"

DRY_RUN=0
case "${1:-}" in
    "") ;;
    --dry-run) DRY_RUN=1 ;;
    *) echo "Usage: $0 [--dry-run]"; exit 2 ;;
esac

fail() { echo "Error: $1" >&2; exit 1; }

# --- Pre-flight ---------------------------------------------------------------
if [ "$DRY_RUN" -eq 0 ]; then
    [ "$(git rev-parse --abbrev-ref HEAD)" = "staging" ] || fail "switch to the 'staging' branch first."
    if [ -n "$(git status --porcelain --untracked-files=no -- . ':(exclude,glob)**/.DS_Store')" ]; then
        git status --short --untracked-files=no
        fail "commit or stash these changes first. Only committed work is deployed."
    fi
    command -v gh >/dev/null || fail "the GitHub CLI (gh) is required."
fi

UNTRACKED="$(git ls-files --others --exclude-standard)"
if [ -n "$UNTRACKED" ]; then
    echo "Note: these untracked files will NOT be deployed:"
    echo "$UNTRACKED"
fi

[ "$(tr -d '[:space:]' < CNAME)" = "raisemarkai.com" ] || fail "CNAME must contain raisemarkai.com."
for p in index about team method ai-360-review ai-policy-tracker policy-check-up articles articles-archive contact; do
    grep -q '<ul class="nav-links"' "$p.html" || fail "navigation list missing in $p.html."
done

# --- Move briefings older than 364 days to the archive --------------------------
if [ "$DRY_RUN" -eq 1 ]; then
    python3 scripts/archive-articles.py --check
else
    python3 scripts/archive-articles.py
    ARCHIVE_FILES=(articles.html articles-archive.html sitemap.xml)
    if ! git diff --quiet -- "${ARCHIVE_FILES[@]}"; then
        git commit -q -m "chore: move articles older than 364 days to the archive" -- "${ARCHIVE_FILES[@]}"
    fi
fi

COMMIT="$(git rev-parse --short HEAD)"

# --- Build the preview from committed files only ------------------------------
TMP_DIR="$(mktemp -d -t raisemark-staging-XXXXXX)"
BODY_FILE="$(mktemp -t raisemark-pr-XXXXXX)"
trap 'rm -rf "$TMP_DIR" "$BODY_FILE"' EXIT

git archive HEAD | tar -x -C "$TMP_DIR"

# Keep agent guidance, tooling, and working documents off the preview.
rm -rf "$TMP_DIR/.agents" "$TMP_DIR/.claude" "$TMP_DIR/scripts" "$TMP_DIR/CNAME" "$TMP_DIR/.gitignore"
find "$TMP_DIR" \( -name '*.md' -o -name '*.docx' -o -name '.DS_Store' \) -delete

# Block search indexing on staging.
printf 'User-agent: *\nDisallow: /\n' > "$TMP_DIR/robots.txt"
for f in "$TMP_DIR"/*.html; do
    if grep -q '<meta name="robots"' "$f"; then
        sed -i '' 's|<meta name="robots"[^>]*>|<meta name="robots" content="noindex, nofollow">|' "$f"
    else
        sed -i '' 's|</head>|    <meta name="robots" content="noindex, nofollow">\
</head>|' "$f"
    fi
done

if [ "$DRY_RUN" -eq 1 ]; then
    echo "Dry run: preview built from commit $COMMIT. Nothing was pushed."
    (cd "$TMP_DIR" && find . -type f ! -path './assets/*' | sort)
    exit 0
fi

# --- Push the source branch, then the preview ---------------------------------
echo "Pushing 'staging' to $SITE_REPO..."
git push origin staging

echo "Publishing the preview..."
(
    cd "$TMP_DIR"
    git init -q -b main
    git config user.name "Andrew Gitner (RaiseMark Staging Deployer)"
    git config user.email "andrew@raisemarkai.com"
    git add -A
    git commit -q -m "Deploy staging preview @ $COMMIT"
    git push -q --force "$STAGING_REPO_URL" main
)

# --- Open or update the publish pull request ----------------------------------
git fetch -q origin main
if git diff --quiet origin/main HEAD; then
    echo "Preview updated: $STAGING_URL"
    echo "staging matches the live site, so there is nothing to publish."
    exit 0
fi

cat > "$BODY_FILE" <<EOF
**Merging this pull request publishes to https://raisemarkai.com.** Merge only after partner approval.

- Preview: $STAGING_URL
- Commit in preview: $COMMIT
- Review notes: $REVIEW_DOC

Merge with "Create a merge commit". Commits deployed after an approval are added to this pull request, so check the commit above matches what was approved.
EOF

PR_URL="$(gh pr list --repo "$SITE_REPO" --base main --head staging --state open --json url --jq '.[0].url // empty')"
if [ -n "$PR_URL" ]; then
    gh pr edit "$PR_URL" --body-file "$BODY_FILE" >/dev/null
else
    PR_URL="$(gh pr create --repo "$SITE_REPO" --base main --head staging \
        --title "Publish staging to raisemarkai.com" --body-file "$BODY_FILE")"
fi

echo "Preview for partners:          $STAGING_URL"
echo "Merge after approval (publishes): $PR_URL"
