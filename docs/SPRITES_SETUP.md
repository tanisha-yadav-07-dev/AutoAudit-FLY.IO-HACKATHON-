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

## 5. Network egress policy

A new Sprite has unrestricted outbound networking by default. Do not run untrusted repository code in that state.

Set a deny-by-default policy from outside the Sprite (the Sprite cannot change its own policy). For each audit worker, allow only:
- Fly's required connector/control-plane destinations.
- Package registries required for the detected ecosystem, only during dependency installation.
- The explicitly approved target hostname and any additional asset/API hostnames the owner approves.

Example policy shape for a worker whose only target host is `demo.example.com`:

    {
      "rules": [
        {"domain": "api.sprites.dev", "action": "allow"},
        {"domain": "pypi.org", "action": "allow"},
        {"domain": "files.pythonhosted.org", "action": "allow"},
        {"domain": "demo.example.com", "action": "allow"},
        {"domain": "*", "action": "deny"}
      ]
    }

Apply the policy using the Fly control plane/CLI from a trusted operator environment, not from the untrusted audit process. Verify both an allowed request and a denied request before executing repository code. Do not use the broad `defaults` preset for untrusted code. Fly's egress policy is host-enforced and can restrict domains, methods and paths; it is not a data-loss-prevention system, so allowed destinations still need scrutiny.

Official guide: https://docs.fly.io/sprites/sprites-2/egress-policies

## 6. Current limitations

The initial GitHub connector integration only verifies connector access and reads repository metadata. Repository snapshotting/cloning, Playwright inspection and repair operations are not implemented yet. Do not represent them as available until they pass end-to-end tests.
