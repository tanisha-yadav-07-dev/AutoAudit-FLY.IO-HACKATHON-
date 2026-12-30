"""One-time, idempotent bootstrap for the Sprites 2 Playwright template and grant.

Run with SPRITES_ADMIN_API_TOKEN and SPRITES_WORKER_SHARED_TOKEN set in a secure shell.
Never pass either value as a command-line argument or commit it.
"""
import base64
import json
import os
import pathlib

import sprites_runtime as sr

TEMPLATE = os.environ.get("SPRITES_TESTER_TEMPLATE", "hw-playwright-template")
BUILDER = os.environ.get("SPRITES_BUILDER_SPRITE", "mcp-flyhack-docker-verify")
IMAGE = sr.PLAYWRIGHT_IMAGE
TOKEN = os.environ.get("SPRITES_WORKER_SHARED_TOKEN", "")

def policy_matches(actual, expected):
    if not isinstance(actual, list) or len(actual) != len(expected):
        return False
    return all(
        all(rule.get(key) == value for key, value in wanted.items())
        for rule, wanted in zip(actual, expected)
    )

def main():
    if len(TOKEN) < 32:
        raise SystemExit("SPRITES_WORKER_SHARED_TOKEN must be at least 32 characters")
    admin_token = os.environ.get("SPRITES_ADMIN_API_TOKEN", "")
    if len(admin_token) < 20:
        raise SystemExit("SPRITES_ADMIN_API_TOKEN is required for one-time bootstrap")
    client = sr.SpritesClient(token=admin_token, timeout=600)
    names = {item.get("name") for item in client.list_sprites()}
    if TEMPLATE not in names:
        client.create_sprite(TEMPLATE, IMAGE, ["hw-tester"], ephemeral=False)
    else:
        # Do not silently replace an existing image or its filesystem.
        existing = client.get_sprite(TEMPLATE)
        configured_image = (existing.get("config") or {}).get("image_url")
        if configured_image != IMAGE:
            raise SystemExit("Existing template uses a different image; refusing to overwrite it.")
        print("Template already exists with the expected Playwright image.")
    # Egress is deny-by-default: the Tester needs no public internet access.
    tester_policy = [{"action": "deny", "domain": "*"}]
    current_tester_policy = client.get_network_policy(TEMPLATE).get("rules", [])
    if not current_tester_policy:
        client.set_network_policy(TEMPLATE, tester_policy)
    elif not policy_matches(current_tester_policy, tester_policy):
        raise SystemExit("Tester template has a different network policy; refusing to replace it.")

    # The Builder bridge may only POST to a private Sprite service's /run endpoint.
    builder_policy = [{
        "action": "allow",
        "domain": "*.sprite.internal",
        "methods": ["POST"],
        "paths": ["/run"],
    }]
    current_builder_policy = client.get_network_policy(BUILDER).get("rules", [])
    if not current_builder_policy:
        client.set_network_policy(BUILDER, builder_policy)
    elif not policy_matches(current_builder_policy, builder_policy):
        raise SystemExit("Builder Sprite has a different network policy; refusing to replace it.")

    source = pathlib.Path(__file__).resolve().parent
    bundle = {
        "sprite_tester_service.py": (source / "sprite_tester_service.py").read_text(),
        "qa.py": (source / "qa.py").read_text(),
        "clicker.py": (source / "clicker.py").read_text(),
    }
    archive = sr.make_project_archive(bundle)
    write_script = (
        "import os,base64,zipfile,io,pathlib; "
        "root=pathlib.Path('/opt/hackwin'); root.mkdir(parents=True,exist_ok=True); "
        "z=zipfile.ZipFile(io.BytesIO(base64.b64decode(os.environ['HW_TEMPLATE_BUNDLE']))); "
        "[(root / n).write_bytes(z.read(n)) for n in z.namelist()]; "
        "p=root/'private'; p.mkdir(mode=0o700,exist_ok=True); os.chmod(p,0o700); "
        "(p/'worker.token').write_text(os.environ['HW_WORKER_TOKEN']); "
        "os.chmod(p/'worker.token',0o600)"
    )
    result = client.exec(
        TEMPLATE,
        ["python", "-c", write_script],
        {
            "HW_TEMPLATE_BUNDLE": base64.b64encode(archive).decode(),
            "HW_WORKER_TOKEN": TOKEN,
        },
    )
    if result.get("exit_status") not in (0, None):
        raise SystemExit("Could not install the Tester worker into its template")
    isolation = client.exec(
        TEMPLATE,
        ["sh", "-lc", "command -v setpriv && command -v prlimit"],
        timeout_ms=15000,
    )
    if isolation.get("exit_status", 0) != 0:
        raise SystemExit("Playwright image is missing util-linux setpriv/prlimit; rebuild the template image with util-linux.")
    client.set_service(
        TEMPLATE,
        "test-runner",
        8090,
        ["python", "/opt/hackwin/sprite_tester_service.py", "--serve"],
        "Private Playwright test runner. POST /run with {archive_b64, code_digest}; requires Bearer HMAC token.",
        {"HW_WORKER_CREDENTIAL_PATH": str(pathlib.Path("/opt/hackwin/private") / "worker.key")},
    )
    probe = client.exec(
        TEMPLATE,
        ["python", "-c", "import time,urllib.request; time.sleep(2); print(urllib.request.urlopen('http://127.0.0.1:8090/health',timeout=5).read().decode())"],
        timeout_ms=15000,
    )
    if probe.get("exit_status", 0) != 0 or '"status":"ready"' not in str(probe.get("stdout", "")):
        raise SystemExit("Tester service did not pass its local health check")
    checkpoint = client.checkpoint(TEMPLATE, "hackathon-win-playwright-deps-ready")
    checkpoint_id = checkpoint.get("id") or checkpoint.get("checkpoint", {}).get("id")
    if not checkpoint_id:
        raise SystemExit("Checkpoint was not confirmed; inspect template checkpoints before retrying")
    client.update_sprite_labels(BUILDER, add_labels=["hw-builder"])
    bridge = pathlib.Path(__file__).resolve().parent / "sprite_builder_bridge.py"
    encoded_bridge = base64.b64encode(bridge.read_bytes()).decode()
    install_bridge = (
        "import os,base64,pathlib; p=pathlib.Path('/opt/hackwin'); p.mkdir(parents=True,exist_ok=True); "
        "(p/'sprite_builder_bridge.py').write_bytes(base64.b64decode(os.environ['HW_BRIDGE_B64']))"
    )
    client.exec(BUILDER, ["python3", "-c", install_bridge], {"HW_BRIDGE_B64": encoded_bridge})
    grants = client.list_service_grants()
    grant = next((g for g in grants if g.get("id") == "hw-builder-to-tester"), None)
    if grant:
        if (
            grant.get("service_name") != "test-runner"
            or grant.get("source") != {"labels_all": ["hw-builder"]}
            or grant.get("target") != {"labels_all": ["hw-tester"]}
        ):
            raise SystemExit("Existing Builder→Tester grant has unexpected scope; refusing to modify it.")
    else:
        grant = client.create_service_grant(
            "hw-builder-to-tester",
            "test-runner",
            "hw-builder",
            "hw-tester",
        )
    print(json.dumps({
        "template": TEMPLATE,
        "image": IMAGE,
        "checkpoint_id": checkpoint_id,
        "builder_sprite": BUILDER,
        "service_grant": grant.get("id", "created"),
        "ephemeral_forks": True,
    }, indent=2))

if __name__ == "__main__":
    main()
