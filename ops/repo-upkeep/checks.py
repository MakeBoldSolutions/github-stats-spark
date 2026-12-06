"""List the checks that run on each repository's recent pull requests.

Adds them to survey.json, so the required checks in generate.py can be chosen
from checks that really run on pull requests. Secret scans, CodeQL, deploys and
releases are listed but not suggested: they are not a build.
"""

from upkeep_common import gh_json, load_survey, save_survey

NOT_A_BUILD = (
    "gitguardian",
    "dependabot",
    "auto-merge",
    "deploy",
    "publish",
    "release",
    "pages",
    "submit-nuget",
    "codeql",
    "analyze",
)


def main() -> None:
    survey = load_survey()
    for s in survey:
        prs = gh_json(
            "pr",
            "list",
            "-R",
            s["repo"],
            "--state",
            "all",
            "--limit",
            "8",
            "--json",
            "number,statusCheckRollup",
            default=[],
        )
        seen = set()
        for pr in prs:
            for check in pr["statusCheckRollup"] or []:
                name = check.get("name") or check.get("context")
                if name:
                    seen.add(name)
        s["pr_checks_seen"] = sorted(seen)
        s["build_check_candidates"] = sorted(
            n for n in seen if not any(k in n.lower() for k in NOT_A_BUILD)
        )
        print(f'{s["repo"]:45} {s["build_check_candidates"]}')
    save_survey(survey)


if __name__ == "__main__":
    main()
