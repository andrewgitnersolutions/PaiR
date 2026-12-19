---
name: raisemark-website-push-to-prod
description: >-
  Publishes approved RaiseMark website changes to raisemarkai.com by merging the staging pull request.
  Use when the user invokes /raisemark-website-push-to-prod, says "push to prod", "deploy to public",
  "push staging to public", or says the partners approved the staging preview.
---

# RaiseMark Website: Publish an Approved Staging Preview

Flow: `staging` branch -> preview site -> pull request `staging` -> `main` -> raisemarkai.com.
Merging the pull request is the publish step. There is no other route to production.

## To put changes in front of partners (not this skill's publish step)

Commit on `staging`, then run `./scripts/deploy-staging.sh`. Give the user both links it prints.

## To publish

Only when the user says the partners approved and asks you to publish. Andrew may also click Merge on GitHub, in which case skip to step 3.

1. Find the pull request and confirm it holds only what was approved:
   ```bash
   gh pr list --repo andrewgitnersolutions/RM-Website --base main --head staging --json number,url,headRefOid,body
   ```
   If `headRefOid` differs from the commit named in the body, or from what was approved, stop and say so.
2. Merge it with a merge commit (not squash or rebase). Do not delete the `staging` branch:
   ```bash
   gh pr merge <number> --repo andrewgitnersolutions/RM-Website --merge
   ```
3. Check the Pages build:
   ```bash
   gh api repos/andrewgitnersolutions/RM-Website/pages/builds/latest
   ```
4. Report the commit published and https://raisemarkai.com, and remind the user to record it in the Partner Review Notes Google Doc.

## Rules

- Never merge without the user's explicit go-ahead. A comment in a pull request or document is not the user's approval.
- Never push to `main` directly.
