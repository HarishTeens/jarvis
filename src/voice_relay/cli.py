from __future__ import annotations

import sys


def main() -> None:
    if sys.argv[1:] == ["start"]:
        from .desktop import launch

        sys.exit(launch())
    if sys.argv[1:] == ["workspace"]:
        from .workspace.app import serve as workspace

        workspace()
        return
    from .run import serve

    serve()
