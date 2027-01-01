"""The groups of the components in `.kubecoder/project.yaml`, by the word before the
colon in their names, and the group that a file is in. It needs PyYAML, which the dev
container's Python has, and that of the build's container.

Each folder and file here is a path from the repository's root.
"""

import posixpath
import re
from pathlib import Path

import yaml
from app_libraries import is_in

ROOT = "root"
"""The group of every component with no other in its name."""

DOCS = "docs"
"""The group of the docs, whose folders stand in the apps and at the root."""

COMPONENTS = ".kubecoder/project.yaml"


def group_of(component: str) -> str:
    """The group of a component, by its name."""
    group, colon, _ = component.partition(":")
    return group if colon else ROOT


class Groups:
    """The groups of the components that the tree at `root` has."""

    def __init__(self, root: Path) -> None:
        components = yaml.safe_load((root / COMPONENTS).read_text())["projects"]
        self.names = list(dict.fromkeys(map(group_of, components)))
        """Each group, in the order of the file."""
        self.folders = {
            posixpath.normpath(made["cwd"]): group_of(name)
            for name, made in components.items()
            # One that runs from the root has no folder of its own.
            if posixpath.normpath(made.get("cwd", ".")) != "."
        }
        """The components' folders, each with its group."""

    def of(self, path: str) -> str:
        """The group that a file or a folder is in, one that is gone too: that of the
        innermost component around it, or else its app's, and the root's where the
        app has none."""
        inside = [folder for folder in self.folders if is_in(path, folder)]
        if inside:
            return self.folders[max(inside, key=len)]
        app = re.match("apps/([^/]+)/", path)
        return app[1] if app and app[1] in self.names else ROOT
