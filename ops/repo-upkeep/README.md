# Repository upkeep

Dependabot settings, an auto-merge workflow and a CI ruleset for the public
repositories under MarkHazleton and MakeBoldSolutions. They keep dependencies
current without a person opening each repository: minor and patch updates, and
major updates to GitHub Actions, merge on their own once CI passes. Only other
major versions and failures wait for you.

## What each repository gets

| File | Repositories | Effect |
|---|---|---|
| `.github/dependabot.yml` | all | Each package ecosystem (GitHub Actions, npm, NuGet, pip, Docker, Bundler, Composer) is checked weekly on Monday at 06:00 Central time. Minor and patch updates come as one grouped pull request and major versions as another, so each ecosystem has at most two open each week; security fixes come grouped as they are published. A 3-day cooldown skips releases that are pulled or patched just after publishing; security fixes are not delayed. |
| `.github/workflows/dependabot-auto-merge.yml` | those in `REQUIRED` in `generate.py` | Turns on auto-merge for Dependabot's minor and patch updates and for major updates to GitHub Actions (usually runner updates; CI catches the rest), and approves them where a review is required. Other major versions stay open, as do Docker images (a base-image tag can change the runtime, such as Python 3.11 to 3.15, and CI doesn't build the images). An update Dependabot can't size still merges if Dependabot put it in a minor-and-patch group. One major version that needs work holds up the rest of its group until you deal with it. |
| `ruleset.json` (applied as a repository ruleset, not committed) | the same | "Require CI before merge": the repository's build checks must pass before anything merges into the default branch. Repository admins can still push directly. |

Auto-merge only waits for *required* checks. Without the ruleset it would merge
before CI finished, so a repository gets the workflow only together with the
ruleset.

A repository gets auto-merge only when a real build or test runs on every
pull request. A secret scan alone (GitGuardian) is not a build. A required
check that a path filter skips leaves pull requests waiting forever, so required
checks must run on every pull request.

## Limits

- Merges made with `GITHUB_TOKEN` do not start other workflows. A dependency
  update does not redeploy a site; the next ordinary push does.
- Where CI on the default branch is already failing, nothing merges until it is
  fixed.
- Repositories without a build on pull requests get grouped updates but no
  auto-merge. Each needs a pull-request build workflow first.

## Regenerating

Needs the GitHub CLI (`gh`), signed in.

```sh
cd ops/repo-upkeep
python survey.py     # merge settings and Dependabot status -> survey.json
python checks.py     # checks seen on recent pull requests -> survey.json
python generate.py   # repos/<owner>__<name>/...
```

`generate.py` reads each repository's file tree, so the ecosystems and folders
are current when it runs. Choose required checks from `build_check_candidates`
in `survey.json` and record them in `REQUIRED`. Keep a repository's own label or
commit-message settings in `EXTRA`.

## Rolling out to a repository

1. Commit `repos/<owner>__<name>/.github/` to the repository's default branch.
   Where the repository already has a `dependabot.yml`, compare first and carry
   anything it needs into `EXTRA`.
2. For repositories with a `ruleset.json`:

   ```sh
   gh api -X PATCH repos/<owner>/<name> -F allow_auto_merge=true
   gh api -X POST repos/<owner>/<name>/rulesets --input repos/<owner>__<name>/ruleset.json
   ```

3. Where branch protection requires an approving review, also turn on
   Settings → Actions → General → "Allow GitHub Actions to create and approve
   pull requests".

## Status

Trial running since 2026-12-06 on `github-stats-spark`, `Texecon` and
`DataSpark`. Roll out to the remaining repositories once a Monday's updates have
been handled correctly.
