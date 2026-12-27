# Fly.io Sprites 2 setup

AutoAudit's agent runtime must execute inside a Fly.io Sprite. A regular API deployment is not a substitute for the hackathon's Sprite requirement.

## 1. Create the Sprite

Install/update Fly CLI and create a Sprite from the Fly dashboard or CLI. Use a dedicated name such as autoaudit-agent.

    fly auth login
    fly sprites create --skip-console autoaudit-agent
    fly sprites console -s autoaudit-agent

Check the official Sprites 2 documentation:
- https://docs.fly.io/sprites
- https://docs.fly.io/sprites/sprites-2/sdks

## 2. Connect GitHub without putting a token in the Sprite

In the Fly organization dashboard:
1. Open Sprites → Connectors.
2. Add the GitHub OAuth connector.
3. Grant only the repository permissions needed for the demo.
4. Restrict access to the named AutoAudit Sprite; do not enable access for every Sprite by default.
5. Inside the Sprite, run:

    sprite-env connectors find github

The result must report match=connected and include connector.gateway_base_url.

The connector gateway injects credentials outside the Sprite. Do not create GITHUB_TOKEN, paste a PAT into the Sprite, or add a GitHub token to .env.

## 3. Verify connector access

Install AutoAudit in the Sprite and run:

    python -m agent.cli inspect-repo tanisha-yadav-07-dev/AutoAudit-FLY.IO-HACKATHON-

The command reads repository metadata through the Fly connector. It does not clone, execute or modify repository code.

## 4. Isolation model

Use two distinct execution roles:
- Orchestrator Sprite: agent state, job coordination and connector access.
- Disposable audit Sprite: untrusted repository checkout, dependency installation, browser execution and tests.

Do not run a target repository's install scripts in the orchestrator. The disposable worker must have deny-by-default network egress, resource/time limits, no production secrets, and a fresh filesystem or checkpoint for each audit.

## 5. Current limitations

The initial GitHub connector integration only verifies connector access and reads repository metadata. Repository snapshotting/cloning, Playwright inspection and repair operations are not implemented yet. Do not represent them as available until they pass end-to-end tests.
