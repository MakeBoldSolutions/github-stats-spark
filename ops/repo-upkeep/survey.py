"""Record each public repository's merge settings and Dependabot status.

Writes survey.json. Run checks.py next, then generate.py.
"""

from upkeep_common import OWNERS, gh_json, save_survey


def main() -> None:
    repos = []
    for owner in OWNERS:
        repos += gh_json(
            "repo",
            "list",
            owner,
            "--limit",
            "200",
            "--no-archived",
            "--source",
            "--visibility",
            "public",
            "--json",
            "nameWithOwner,defaultBranchRef",
            default=[],
        )
    rows = []
    for r in repos:
        name = r["nameWithOwner"]
        branch = (r["defaultBranchRef"] or {}).get("name") or "main"
        tree = gh_json(
            "api", f"repos/{name}/git/trees/{branch}?recursive=1", default={"tree": []}
        )["tree"]
        paths = [t["path"] for t in tree if t["type"] == "blob"]
        info = gh_json("api", f"repos/{name}", default={})
        protection = gh_json(
            "api", f"repos/{name}/branches/{branch}/protection", default={}
        )
        reviews = (protection.get("required_pull_request_reviews") or {}).get(
            "required_approving_review_count", 0
        )
        rulesets = gh_json("api", f"repos/{name}/rulesets", default=[])
        rows.append(
            dict(
                repo=name,
                branch=branch,
                has_dependabot_yml=".github/dependabot.yml" in paths
                or ".github/dependabot.yaml" in paths,
                allow_auto_merge=info.get("allow_auto_merge"),
                required_reviews=reviews,
                rulesets=[x["name"] for x in rulesets],
            )
        )
        print(name)
    save_survey(rows)


if __name__ == "__main__":
    main()
