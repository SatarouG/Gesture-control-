"""Gesture Control - contactless laptop control with your webcam. Entry point."""
import sys

import winput


def main() -> int:
    winput.set_dpi_aware()  # must happen before any window exists, so pixel coordinates are exact
    if not winput.acquire_single_instance():
        print("Gesture Control is already running.")
        return 1
    import config as cfgmod
    from app_ui import App

    cfg = cfgmod.load()
    app = App(cfg)
    app.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
