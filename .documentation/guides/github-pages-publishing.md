# Publishing to GitHub Pages

The public site (https://github-stats.makeboldspark.com) shows every enabled source's
dashboard: each user, organization and repository the self-hosted stack collects. The
stack does the collecting and checking; GitHub only builds and serves the result.

```text
worker (home server)                         GitHub
────────────────────                         ──────
collect every enabled source
build public export (allowlist) ──push──▶   branch pages-data
check the export                             │
send pages-data-updated ───────dispatch──▶   workflow "Publish GitHub Pages"
                                               build dashboard from main + export
                                               check the built site
                                               deploy to Pages
```

## What is published, and what never is

| Published | Never published |
| --- | --- |
| Each source's repositories, commit history, languages, dependencies, pull request counts, attention score | Dependabot and code-scanning alerts or counts (shown as "not published"; the attention score is recomputed without them) |
| The stat SVGs, and the website screenshots of published repositories | Clients, projects, applications and classification domains (`portfolio.json`) |
| `data/sources.json`, the index the site's source switcher reads | Private repositories and anything about them (a repository of unknown visibility counts as private; a screenshot left behind by one that went private is not copied), `status.json`, the screenshot reports, the registry, backups and tokens |

The export is built from an allowlist in `src/spark/pages/export.py`: a field the collector
adds later is left out (and logged) until someone adds it there. `src/spark/pages/check.py`
then inspects the files and refuses the whole publish if anything it must not contain is
there; the workflow runs the same check on the built site. This is the boundary
constitution Principle VII (Public export) requires.

## Set it up

1. **Create a token.** On GitHub, create a fine-grained personal access token with access
   to only `MakeBoldSolutions/github-stats-spark` and the repository permission
   **Contents: Read and write**. Give it an expiry and note the date.
2. **Store it.** In the dashboard, sign in, open **Admin → Tokens**, and add a
   token connection (for example named `pages`) with the token and its expiry. It is encrypted
   at rest like the other connections.
3. **Turn publishing on.** Set these in the stack environment (Portainer) and redeploy:

   ```env
   SPARK_PAGES_REPOSITORY=MakeBoldSolutions/github-stats-spark
   SPARK_PAGES_CONNECTION=pages
   ```

   `SPARK_PAGES_BRANCH` defaults to `pages-data`.
4. **Point Pages at the workflow.** In the repository settings, **Pages → Build and
   deployment → Source: GitHub Actions**. The custom domain stays as it is.

After the next successful collection, `status.json` has a `pages` section with the outcome
(`published`, `unchanged`, `refused` or `failed`), the commit and the reason.

## When something goes wrong

- **`failed` with 401 or 403**: the token expired or lacks Contents: write on the
  repository. Replace the connection's token.
- **`refused`**: the export check found something it must not publish; the worker log lists
  each problem and nothing was pushed. Fix the cause; do not loosen the check.
- **The site did not update**: check the "Publish GitHub Pages" run in the Actions tab; run
  it by hand with **Run workflow** to redeploy the current export.
- **The server is down**: the site keeps serving the last export until the next successful
  collection.
