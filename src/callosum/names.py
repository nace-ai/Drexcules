"""The product's names in one place."""

from callosum import __version__

NAME = "callosum"
TITLE = "Callosum"
HOME = "~/.callosum"
# In a folder a code search runs in: the code index (abilities/search), kept out of git by its own .gitignore. Named
# beside the document index's `.callosum_workspace`; it was `.callosum` until 18 Nov 2026 (OLD_PROJECT_DIR), which a
# project may still hold and which is also the product's home in the home folder: no walk enters either.
PROJECT_DIR = ".callosum_code"
OLD_PROJECT_DIR = ".callosum"
USER_AGENT = f"{NAME}/{__version__}"
