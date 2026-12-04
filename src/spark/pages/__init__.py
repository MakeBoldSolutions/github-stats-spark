"""Public export of self-hosted data to GitHub Pages.

``export`` builds the public tree from an allowlist, ``check`` refuses any
tree that holds something it must not, and ``github`` pushes an accepted tree
to the data branch the Pages workflow deploys from.
"""
