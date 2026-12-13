#!/usr/bin/env python3
"""TTS OK - Piper text-to-speech player.

  python3 main.py              open the app
  python3 main.py --selection  open and immediately read the current selection
                               (handy for a keyboard shortcut)
"""
import argparse

from gui import App


def main():
    ap = argparse.ArgumentParser(description="Piper TTS player")
    ap.add_argument("--selection", action="store_true",
                    help="read the current selection/clipboard on start")
    args = ap.parse_args()
    App(autoplay=args.selection).run()


if __name__ == "__main__":
    main()
