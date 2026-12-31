"""Minimal local entry point. Credentials are configured only through the authenticated web setup."""

import argparse

import agents
from brain import Brain


def main():
    parser = argparse.ArgumentParser(description="Hackathon Win")
    parser.add_argument("cmd", choices=("discover", "list"))
    args = parser.parse_args()
    brain = Brain()
    if args.cmd == "discover":
        new = agents.discover(brain)
        print("New hackathons: " + ", ".join(new))
        return
    for hid in brain.ids():
        item = brain.get(hid, "info") or {}
        print(
            hid,
            item.get("deadline", "unknown"),
            "[" + str(item.get("eligible", "unknown")).upper() + "]",
            item.get("name", "Untitled"),
            item.get("url", ""),
        )


if __name__ == "__main__":
    main()
