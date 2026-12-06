"""Pull request and CI evidence for stewarded repositories.

``pulls`` reads open and recently closed pull requests, default-branch workflow
results and the latest release from GitHub; ``dependency`` reads what Dependabot
writes into its pull requests; ``store`` keeps the evidence in the registry and
``export`` writes the signed-in dashboard's ``maintenance/pull-requests.json``.
"""
