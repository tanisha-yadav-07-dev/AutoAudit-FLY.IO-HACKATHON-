import pytest

from agent.github_connector import ConnectorUnavailable, GitHubConnector


def test_connector_rejects_non_fly_gateway() -> None:
    with pytest.raises(ConnectorUnavailable):
        GitHubConnector("https://attacker.example/v1/gateway/github").get_repository("owner/repo")


def test_repository_slug_must_be_owner_and_repo() -> None:
    connector = GitHubConnector("https://api.sprites.dev/v1/gateway/github")
    with pytest.raises(ValueError):
        connector.get_repository("../secrets")
