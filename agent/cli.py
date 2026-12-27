import argparse
import json
import sys

from agent.github_connector import ConnectorUnavailable, GitHubConnector


def main() -> int:
    parser = argparse.ArgumentParser(prog="autoaudit-agent")
    subparsers = parser.add_subparsers(dest="command", required=True)

    inspect_parser = subparsers.add_parser(
        "inspect-repo",
        help="Verify Fly GitHub connector access and read repository metadata.",
    )
    inspect_parser.add_argument("repository", help="GitHub repository in owner/name format")

    args = parser.parse_args()
    try:
        if args.command == "inspect-repo":
            connector = GitHubConnector.discover()
            result = connector.get_repository(args.repository)
            print(json.dumps({"connector": "connected", "repository": result}, indent=2))
            return 0
    except (ConnectorUnavailable, ValueError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
