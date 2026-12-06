"""Write each repository's Dependabot settings, auto-merge workflow and CI ruleset.

Output goes to repos/<owner>__<name>/. Every repository gets .github/dependabot.yml;
repositories listed in REQUIRED, where a real build runs on every pull request,
also get the auto-merge workflow and ruleset.json requiring those checks.
"""

import json
import posixpath

from upkeep_common import HERE, gh_json, load_survey

# Checks to require before auto-merge. Each must run on every Dependabot pull
# request: a check that a path filter skips would leave the pull request waiting.
REQUIRED = {
    "markhazleton/WebSpark.HttpClientUtility": ["dotnet-build-test", "frontend-web"],
    "markhazleton/ApiTestSpark": ["dotnet-build-test"],
    "markhazleton/devspark": [
        "python-tests (ubuntu-latest, 3.12)",
        "repository-contracts (ubuntu-latest, 3.12)",
    ],
    "markhazleton/git-spark": [
        "Test on Node.js 26.x and ubuntu-latest",
        "Package Validation",
    ],
    "markhazleton/MechanicsOfMotherhood": ["build", "Code Quality & Testing"],
    "markhazleton/Texecon": ["Build (and type-check)"],
    "MakeBoldSolutions/BootstrapSpark": ["Build PR Validation Job"],
    "MakeBoldSolutions/github-stats-spark": ["validate"],
    "MakeBoldSolutions/TailwindSpark": ["Build and validate"],
    "MakeBoldSolutions/ArrowSpark": ["Build and Deploy Job"],
    "MakeBoldSolutions/MakeBoldSpark.com": ["validate"],
    "MakeBoldSolutions/UISampleSpark": ["build", "Test & Coverage"],
    "MakeBoldSolutions/TeachSpark": [".NET build + test", "Frontend (lint + build)"],
    "MakeBoldSolutions/RequestSpark": ["Build and test"],
    "MakeBoldSolutions/InquirySpark": [
        "Build & Test (ubuntu-latest)",
        "Web NPM Build (ubuntu-latest)",
        "Admin NPM Build (ubuntu-latest)",
    ],
    "MakeBoldSolutions/DataSpark": ["build-test"],
}

# Settings a repository already used that its pull requests should keep.
EXTRA = {
    "markhazleton/Texecon": {
        "github-actions": [
            '    labels: ["dependencies", "github-actions"]',
            "    commit-message:",
            "      prefix: ci",
        ],
        "npm": [
            '    labels: ["dependencies", "automated"]',
            "    commit-message:",
            "      prefix: chore",
            "      include: scope",
        ],
    },
}

SKIP = (
    "node_modules/",
    "/bin/",
    "/obj/",
    "vendor/",
    "/dist/",
    "/wwwroot/lib/",
    ".archive/",
    "/docs/",
    "fixtures/",
    "/.devspark",
)
LOCKFILES = ("package-lock.json", "yarn.lock", "pnpm-lock.yaml", "npm-shrinkwrap.json")
ORDER = [
    "github-actions",
    "npm",
    "nuget",
    "pip",
    "bundler",
    "composer",
    "docker",
    "gomod",
]


def ecosystems(repo: str, branch: str) -> dict:
    """Package ecosystems in use and the folders that hold their manifests."""
    tree = gh_json(
        "api", f"repos/{repo}/git/trees/{branch}?recursive=1", default={"tree": []}
    )["tree"]
    paths = [
        t["path"]
        for t in tree
        if t["type"] == "blob" and not any(s in "/" + t["path"] for s in SKIP)
    ]
    present = set(paths)
    found: dict = {}

    def add(eco: str, path: str) -> None:
        folder = posixpath.dirname(path)
        found.setdefault(eco, set()).add("/" + folder if folder else "/")

    for p in paths:
        base, folder = posixpath.basename(p), posixpath.dirname(p)
        if base == "package.json":
            # npm workspaces share the root lockfile; only folders with one count.
            if any(posixpath.join(folder, lock) in present for lock in LOCKFILES):
                add("npm", p)
        elif base in ("requirements.txt", "pyproject.toml", "Pipfile"):
            add("pip", p)
        elif base.endswith((".csproj", ".fsproj")) or base in (
            "Directory.Packages.props",
            "packages.config",
        ):
            found["nuget"] = {"/"}  # one root entry finds every project
        elif base == "Gemfile":
            add("bundler", p)
        elif base == "composer.json":
            add("composer", p)
        elif "dockerfile" in base.lower():
            add("docker", p)
        elif base == "go.mod":
            add("gomod", p)
    if any(p.startswith(".github/workflows/") for p in paths):
        found["github-actions"] = {"/"}
    return {k: sorted(v) for k, v in found.items()}


def dependabot_yml(repo: str, eco: dict) -> str:
    lines = [
        "# Dependency upkeep: each week, per ecosystem, one grouped pull request for minor",
        "# and patch updates and one for major versions; security fixes come grouped as",
        "# they are published. Major versions wait for a person, except GitHub Actions,",
        "# which merge when CI passes. A 3-day cooldown skips releases that get pulled or",
        "# patched right after publishing; security fixes are not delayed.",
        "version: 2",
        "updates:",
    ]
    for e in ORDER:
        if e not in eco:
            continue
        dirs = eco[e]
        where = (
            f"    directories: [{', '.join(json.dumps(d) for d in dirs)}]"
            if len(dirs) > 1
            else f'    directory: "{dirs[0]}"'
        )
        lines += [
            f"  - package-ecosystem: {e}",
            where,
            "    schedule:",
            "      interval: weekly",
            "      day: monday",
            '      time: "06:00"',
            "      timezone: America/Chicago",
            "    cooldown:",
            "      default-days: 3",
            "    open-pull-requests-limit: 5",
            "    groups:",
            f"      {e}-minor-and-patch:",
            '        update-types: ["minor", "patch"]',
            f"      {e}-major:",
            '        update-types: ["major"]',
            f"      {e}-security:",
            "        applies-to: security-updates",
            '        patterns: ["*"]',
        ]
        lines += EXTRA.get(repo, {}).get(e, [])
    return "\n".join(lines) + "\n"


def ruleset(checks: list) -> dict:
    return {
        "name": "Require CI before merge",
        "target": "branch",
        "enforcement": "active",
        "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
        # Repository admins can still push directly to the default branch.
        "bypass_actors": [
            {"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "always"}
        ],
        "rules": [
            {
                "type": "required_status_checks",
                "parameters": {
                    "strict_required_status_checks_policy": False,
                    "required_status_checks": [{"context": c} for c in checks],
                },
            }
        ],
    }


def main() -> None:
    automerge = (HERE / "dependabot-auto-merge.yml").read_text(encoding="utf-8")
    for s in load_survey():
        repo = s["repo"]
        eco = ecosystems(repo, s["branch"])
        out = HERE / "repos" / repo.replace("/", "__")
        (out / ".github" / "workflows").mkdir(parents=True, exist_ok=True)
        (out / ".github" / "dependabot.yml").write_text(
            dependabot_yml(repo, eco), encoding="utf-8", newline="\n"
        )
        auto = repo in REQUIRED
        if auto:
            (out / ".github" / "workflows" / "dependabot-auto-merge.yml").write_text(
                automerge, encoding="utf-8", newline="\n"
            )
            (out / "ruleset.json").write_text(
                json.dumps(ruleset(REQUIRED[repo]), indent=2) + "\n",
                encoding="utf-8",
                newline="\n",
            )
        else:
            # Empty workflow folders are not kept in Git.
            (out / ".github" / "workflows").rmdir()
        print(f'{"AUTO" if auto else "----"} {repo}')


if __name__ == "__main__":
    main()
