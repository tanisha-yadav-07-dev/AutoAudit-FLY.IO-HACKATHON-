import argparse
import getpass
import json
import os

import agents
import broker
import qa
import vault
from brain import Brain


def confirm(brain, hid, gate, artifact):
    print(json.dumps(artifact, indent=2, ensure_ascii=False))
    if (
        input(f"\nRead it all. Type 'approve {gate} {hid}' to approve: ").strip()
        != f"approve {gate} {hid}"
    ):
        raise SystemExit("Not approved.")
    brain.approve(hid, gate, artifact)
    print("Approved.")


def need(ok, msg):
    if not ok:
        raise SystemExit("Stopped: " + msg)


def main():
    ap = argparse.ArgumentParser(description="Hackathon Win")
    ap.add_argument(
        "cmd",
        choices=[
            "discover",
            "list",
            "approve-reg",
            "chat",
            "approve-idea",
            "build",
            "qa",
            "package",
            "approve-submit",
            "connect",
            "providers",
            "needs",
            "gateway",
        ],
    )
    ap.add_argument("hid", nargs="?")
    ap.add_argument("--port", type=int, default=3000)
    ap.add_argument("--replay")
    a = ap.parse_args()
    brain = Brain()
    if a.cmd == "providers":
        have = vault.load()
        for n, v in vault.CATALOG.items():
            print(n, "CONNECTED" if n in have else "-", "|", v[3])
        return
    if a.cmd == "connect":
        need(a.hid in vault.CATALOG, "choose one of: " + ", ".join(vault.CATALOG))
        host = input("Project https URL: ") if a.hid == "supabase" else None
        vault.connect(a.hid, getpass.getpass("API key (hidden): ").strip(), host)
        return print("Stored encrypted.")
    if a.cmd == "discover":
        new = agents.discover(brain)
        print(f"NEW hackathons: {new}" if new else "Nothing new.")
    if a.cmd in ("discover", "list"):
        for h in brain.ids():
            i = brain.get(h, "info")
            print(
                h,
                i["deadline"],
                "[%s]" % ("eligible" if i["eligible"] == "yes" else "UNVERIFIED"),
                i["name"],
                i["url"],
            )
        return
    hid, folder = (
        a.hid,
        os.path.join(os.environ.get("WORKSPACE", "workspace"), str(a.hid)),
    )
    info = brain.get(hid, "info")
    need(info, "unknown id; run: python main.py list")
    if a.cmd == "approve-reg":
        print(
            "Open the rules yourself and check age/country/guardian rules. Then register on the site yourself."
        )
        return confirm(brain, hid, "register", brain.approval_artifact(hid, "register"))
    need(
        brain.approved(hid, "register", brain.approval_artifact(hid, "register")),
        "approve-reg first (approval 1)",
    )
    if a.cmd == "chat":
        if not brain.get(hid, "brief"):
            print("Researching host...")
            agents.research(brain, hid)
        print("Type 'exit' to stop.")
        msg = "Start: help me understand what this host wants."
        while msg != "exit":
            print("\nCOACH:", agents.coach(brain, hid, msg))
            msg = input("\nYOU: ").strip() or "continue"
        return
    idea = brain.get(hid, "idea")
    need(idea, "chat and state your idea first")
    if a.cmd == "approve-idea":
        return confirm(brain, hid, "idea", brain.approval_artifact(hid, "idea"))
    need(
        brain.approved(hid, "idea", brain.approval_artifact(hid, "idea")),
        "approve-idea first (approval 2)",
    )
    if a.cmd == "needs":
        needs, have = agents.requirements(brain, hid), vault.load()
        for n in needs:
            _, _, _, why, power, setup = vault.CATALOG[n["provider"]]
            state = "REUSE" if n["provider"] in have else "MISSING"
            print(
                f"{state} {n['provider']} ({why})\n  permission: {power}\n  setup: {setup}\n  cost: check the provider pricing page"
            )
        return confirm(brain, hid, "access", brain.approval_artifact(hid, "access"))
    needs = brain.get(hid, "needs")
    need(
        needs is not None
        and brain.approved(hid, "access", brain.approval_artifact(hid, "access")),
        "run needs and approve access",
    )
    missing = [n["provider"] for n in needs if n["provider"] not in vault.load()]
    need(not missing, f"connect first: {missing}")
    if a.cmd == "gateway":
        return broker.serve(needs)
    if a.cmd == "build":
        agents.build(brain, hid, folder)
        print(f"Built in {folder}. READ the code before running it.")
    elif a.cmd == "qa":
        import clicker

        report = qa.run(a.port, a.replay)
        report["fails"] += clicker.run(a.port)
        report = {**report, "code": agents.digest(agents.read_files(folder))}
        brain.put(hid, "qa", report)
        print(json.dumps(report, indent=2))
    else:
        report = brain.get(hid, "qa")
        need(
            report and report["code"] == agents.digest(agents.read_files(folder)),
            "run qa on the current code",
        )
        need(not report["fails"], "fix QA failures first")
        if a.cmd == "package":
            agents.package(brain, hid, folder)
            print(json.dumps(brain.get(hid, "package"), indent=2, ensure_ascii=False))
        else:
            package = brain.get(hid, "package")
            need(package, "run package first")
            need(
                package.get("code_digest") == agents.digest(agents.read_files(folder)),
                "regenerate the package after code changes",
            )
            confirm(brain, hid, "submit", agents.submit_artifact(brain, hid, folder))
            print("Now submit and post it yourself.")


if __name__ == "__main__":
    main()
