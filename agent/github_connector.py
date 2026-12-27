import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx


REPO_SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*$")


class ConnectorUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class GitHubConnector:
    gateway_base_url: str

    def __post_init__(self) -> None:
        parsed = urlsplit(self.gateway_base_url)
        if (
            parsed.scheme != "https"
            or parsed.hostname != "api.sprites.dev"
            or not parsed.path.startswith("/v1/gateway/")
            or parsed.query
            or parsed.fragment
        ):
            raise ConnectorUnavailable("Fly connector returned an unexpected gateway URL.")

    @classmethod
    def discover(cls) -> "GitHubConnector":
        """Discover the Fly-managed connector without reading or storing a token."""
        executable = shutil.which("sprite-env")
        if executable is None:
            raise ConnectorUnavailable("sprite-env is not available in this Fly Sprite.")

        try:
            # Trusted Fly image CLI; constant argv, no shell and no user-controlled arguments.
            result = subprocess.run(  # noqa: S603
                [executable, "connectors", "find", "github"],
                check=True,
                capture_output=True,
                text=True,
                timeout=10,
            )
            payload = json.loads(result.stdout)
        except (FileNotFoundError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
            raise ConnectorUnavailable(
                "Could not discover the Fly GitHub connector inside this Sprite."
            ) from exc

        if payload.get("match") != "connected":
            match = payload.get("match", "unknown")
            raise ConnectorUnavailable(
                f"Fly GitHub connector is not connected (match={match})."
            )

        gateway = payload.get("connector", {}).get("gateway_base_url")
        if not isinstance(gateway, str):
            raise ConnectorUnavailable("Fly connector response did not include a gateway URL.")

        return cls(gateway_base_url=gateway.rstrip("/"))

    def get_repository(self, full_name: str) -> dict[str, object]:
        """Read repository metadata through the Fly connector gateway."""
        if not REPO_SLUG.fullmatch(full_name):
            raise ValueError("Repository must use the owner/repository format.")

        url = f"{self.gateway_base_url}/repos/{full_name}"
        try:
            with httpx.Client(
                timeout=httpx.Timeout(12.0, connect=4.0),
                follow_redirects=False,
            ) as client:
                response = client.get(url, headers={"Accept": "application/vnd.github+json"})
        except httpx.HTTPError as exc:
            raise ConnectorUnavailable("GitHub connector request failed.") from exc

        if response.status_code in {401, 403}:
            raise ConnectorUnavailable(
                "GitHub connector denied access. Check its repository scope "
                "and Sprite access policy."
            )
        if response.status_code == 404:
            raise ConnectorUnavailable(
                "Repository was not found or is not accessible to this connector."
            )
        if response.status_code != 200:
            raise ConnectorUnavailable(
                f"GitHub connector returned HTTP {response.status_code}."
            )

        data = response.json()
        return {
            "full_name": data.get("full_name"),
            "private": data.get("private"),
            "default_branch": data.get("default_branch"),
            "html_url": data.get("html_url"),
            "archived": data.get("archived"),
        }
