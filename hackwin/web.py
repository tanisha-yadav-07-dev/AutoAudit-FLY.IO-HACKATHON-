"""Authenticated, human-gated web console. No API keys are ever returned to the browser."""

import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import stat
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import agents
import llm
import orchestrator as orchestration
import sprites_runtime
import vault
from auth_security import LoginRateLimiter, verify_shared_password
from brain import Brain

HOST = os.environ.get("HW_BIND", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8080"))
APP_PASSWORD = os.environ.get("FLY_PASSWORD", "")
SESSION_KEY = os.environ.get("HW_SESSION_KEY", "")
TURNSTILE_SITE_KEY = os.environ.get("HW_TURNSTILE_SITE_KEY", "")
TURNSTILE_SECRET_KEY = os.environ.get("HW_TURNSTILE_SECRET_KEY", "")
VAULT_KEY = os.environ.get("VAULT_KEY", "")
ALLOWED_HOSTS = {
    x.strip().lower()
    for x in os.environ.get("HW_ALLOWED_HOSTS", "").split(",")
    if x.strip()
}
CONFIGURED = (24 <= len(APP_PASSWORD.encode('utf-8')) <= 1024 and len(SESSION_KEY) >= 32 and len(TURNSTILE_SITE_KEY) >= 10 and len(TURNSTILE_SECRET_KEY) >= 20 and len(VAULT_KEY) >= 40 and bool(ALLOWED_HOSTS))
if CONFIGURED:
    try:
        vault._fernet()
    except RuntimeError:
        CONFIGURED = False
if not CONFIGURED:
    # Keep the HTTP service alive so Fly health checks and the browser receive
    # a clear setup page instead of a proxy 502. Authentication stays disabled.
    print(
        "SECURITY CONFIGURATION REQUIRED: set FLY_PASSWORD, HW_SESSION_KEY, "
        "HW_ALLOWED_HOSTS, HW_TURNSTILE_SITE_KEY, HW_TURNSTILE_SECRET_KEY, and VAULT_KEY "
        "in Fly secrets. Authenticated routes remain disabled.",
        flush=True,
    )

brain = Brain(os.environ.get("BRAIN_PATH", "brain.db"))
sessions, failures = {}, {}
login_rate_limiter = LoginRateLimiter(max_attempts=10, window_seconds=60)
lock = threading.RLock()
agent_orchestrator = orchestration.AgentOrchestrator(brain)
TTL = 1800
MAX_BODY = 16_384
AI_BUDGET_PER_HOUR = 24


def consume_ai_budget(session, units):
    now = time.time()
    if now - session.get("ai_window", 0) >= 3600:
        session["ai_window"] = now
        session["ai_used"] = 0
    if session.get("ai_used", 0) + units > AI_BUDGET_PER_HOUR:
        return False
    session["ai_used"] = session.get("ai_used", 0) + units
    return True


PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="color-scheme" content="light dark"><title>Hackathon Win</title><style>
:root{font-family:Inter,ui-sans-serif,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;color:#1c2430;background:#fbfcfd;font-synthesis:none;--ink:#1d2733;--muted:#77818e;--line:#e6e9ed;--paper:#fff;--wash:#f5f7f8;--shadow:0 8px 28px rgba(24,38,54,.07)}
*{box-sizing:border-box}html{min-height:100%;scroll-behavior:smooth}body{margin:0;min-height:100vh;background:#fbfcfd;color:var(--ink);overflow-x:hidden}button,input,textarea,select{font:inherit}.hidden{display:none!important}
.wordfield{position:fixed;z-index:0;inset:54px 0 0;display:grid;grid-template-columns:repeat(34,minmax(0,1fr));grid-auto-rows:35px;align-content:start;overflow:hidden;pointer-events:none;opacity:.96;transition:opacity .8s ease,filter .8s ease;background:linear-gradient(180deg,rgba(255,255,255,.2),rgba(255,255,255,.1))}.wordfield.faded{opacity:.17;filter:blur(.25px)}.letter{display:grid;place-items:center;color:#9aa1a9;font-size:12px;font-weight:500;letter-spacing:.1em}.letter.word{position:relative;color:#293745;isolation:isolate}.letter.word:before{content:"";position:absolute;inset:5px -2px;border-radius:20px;border:1px solid var(--tone,#dce7ee);background:var(--fill,#edf3f6);z-index:-1}
.topbar{height:54px;position:sticky;top:0;z-index:20;display:flex;align-items:center;justify-content:space-between;padding:0 20px;background:rgba(255,255,255,.9);border-bottom:1px solid #edf0f2;backdrop-filter:blur(14px)}.top-left,.top-right{display:flex;align-items:center;gap:10px}.icon-btn{width:36px;height:36px;border:1px solid #e2e7eb;background:#fff;color:#56616d;border-radius:10px;display:grid;place-items:center;cursor:pointer}.icon-btn:hover{background:#f2f5f7;border-color:#cbd4dc}.icon-btn svg{width:18px;height:18px}.brand{font-size:11px;letter-spacing:.2em;font-weight:750;color:#65717d}.brand b{color:#24313d}.top-actions{display:flex;gap:7px;align-items:center}.wrap{position:relative;z-index:2;max-width:1180px;margin:auto;padding:36px 24px 72px}.login-panel{max-width:410px;margin:clamp(75px,17vh,180px) auto 0;padding:28px;background:rgba(255,255,255,.96);border:1px solid #e8ebef;border-radius:17px;box-shadow:0 16px 55px rgba(32,48,65,.1)}.eyebrow{font-size:10px;font-weight:750;letter-spacing:.19em;text-transform:uppercase;color:#84909b}.login-panel h2{font-size:22px;letter-spacing:-.035em;margin:9px 0 22px}.muted{color:var(--muted)}.small{font-size:12px}.login-panel input,.panel input,.panel textarea,.panel select{width:100%;background:#fff;border:1px solid #dfe4e8;border-radius:9px;padding:12px 13px;color:#1f2b36;margin:8px 0 14px;outline:none}.login-panel input:focus,.panel input:focus,.panel textarea:focus,.panel select:focus{border-color:#9eb6c7;box-shadow:0 0 0 3px #eaf1f5}.btn{border:1px solid #d4dce2;background:#263744;color:#fff;padding:10px 15px;border-radius:9px;font-weight:650;cursor:pointer;transition:transform .15s,background .15s}.btn:hover{background:#354a59;transform:translateY(-1px)}.btn.secondary{background:#fff;color:#344451;border-color:#dfe5e9}.btn.secondary:hover{background:#f4f7f8}.btn.danger{background:#7b3c46;border-color:#7b3c46}.btn:disabled{opacity:.5;cursor:wait}.login-panel .btn{width:100%;margin-top:5px}#turnstile-box{min-height:65px;margin:12px 0 4px;display:flex;align-items:center;justify-content:center}#turnstile-status{min-height:18px;margin:0 0 8px;text-align:center}.notice{padding:12px;border-radius:10px;background:#f2f5f6;color:#43525e;margin:12px 0;white-space:pre-wrap;border:1px solid #e5eaed}.pill{display:inline-block;border:1px solid #dce4e9;border-radius:20px;padding:3px 9px;font-size:10px;margin-right:6px;color:#63717c}.right{display:flex;gap:8px;align-items:center}.agent-stage{min-height:calc(100vh - 100px);display:flex;flex-direction:column;align-items:center;justify-content:center;padding:30px 0 48px}.agent-toast{position:relative;background:#fff9d9;border:1px solid #eee1a4;color:#6d6027;padding:9px 15px;border-radius:9px;font-size:12px;font-weight:600;box-shadow:0 5px 15px #6e602012;margin-bottom:16px;animation:toast-in .35s ease both}.agent-toast:after{content:"";position:absolute;left:50%;bottom:-7px;width:12px;height:12px;background:#fff9d9;border-right:1px solid #eee1a4;border-bottom:1px solid #eee1a4;transform:translateX(-50%) rotate(45deg)}.agent-toast.dismiss{animation:toast-out .3s ease forwards}@keyframes toast-in{from{opacity:0;transform:translateY(-8px)}to{opacity:1;transform:none}}@keyframes toast-out{to{opacity:0;transform:translateY(-7px)}}.agent-grid{width:min(100%,560px);display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:11px}.agent-card{display:flex;align-items:center;gap:13px;min-height:74px;padding:13px 15px;background:rgba(255,255,255,.96);border:1px solid #e5e9ed;border-radius:12px;box-shadow:0 4px 15px rgba(33,49,63,.045);color:#26333e;cursor:pointer;transition:transform .18s,border-color .18s,box-shadow .18s;text-align:left}.agent-card:hover,.agent-card:focus-visible{transform:translateY(-2px);border-color:#c8d5de;box-shadow:0 10px 22px rgba(33,49,63,.09);outline:none}.agent-icon{width:38px;height:38px;flex:0 0 38px;display:grid;place-items:center;border-radius:11px;font-size:19px}.agent-copy{min-width:0;flex:1}.agent-name{font-size:13px;font-weight:700;display:block}.agent-meta{display:block;color:#89939d;font-size:10px;margin-top:4px}.agent-number{font-size:10px;color:#7b8791;white-space:nowrap}.agent-detail{width:min(100%,560px);margin-top:12px;padding:12px 15px;background:rgba(255,255,255,.92);border:1px solid #e8ecef;border-radius:10px;color:#65717b;font-size:12px;min-height:44px}.workspace-content{margin-top:18px}.panel{background:rgba(255,255,255,.97);border:1px solid #e7ebee;border-radius:15px;padding:21px;margin:14px 0;box-shadow:var(--shadow)}.hero{padding:26px}.hero h1{font-size:clamp(28px,4vw,44px);letter-spacing:-.045em;margin:9px 0}.hero p{max-width:690px;line-height:1.6}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:14px}.panel h2{font-size:17px;margin:0 0 11px}.project-button{display:block;width:100%;text-align:left;margin:7px 0}.actions{display:flex;gap:9px;flex-wrap:wrap}.item{border-top:1px solid #edf0f2;padding:14px 0}.item:first-child{border:0}.separator{border:0;border-top:1px solid #e9edf0;margin:20px 0}.gate{border-left:3px solid #dfc46a;padding-left:12px}.gate-gap{margin-top:20px}.gate-small{margin-top:16px}.drawer-scrim{position:fixed;inset:54px 0 0;background:#17212b33;z-index:29;opacity:0;pointer-events:none;transition:opacity .2s}.drawer-scrim.open{opacity:1;pointer-events:auto}.drawer{position:fixed;z-index:30;top:54px;bottom:0;left:0;width:min(300px,84vw);background:#fff;border-right:1px solid #e5e9ed;box-shadow:15px 0 40px #1d2a371a;transform:translateX(-105%);transition:transform .25s ease;padding:22px}.drawer.open{transform:translateX(0)}.drawer h2{font-size:15px}.drawer p{font-size:12px;line-height:1.6;color:#78838d}.drawer .btn{width:100%;margin:5px 0;text-align:left}.drawer-foot{position:absolute;bottom:20px;left:22px;right:22px;color:#98a1a9;font-size:10px}
@media(max-width:680px){.topbar{padding:0 12px}.brand{font-size:9px;letter-spacing:.12em}.wrap{padding:22px 13px 50px}.wordfield{grid-template-columns:repeat(22,minmax(0,1fr));grid-auto-rows:31px}.agent-stage{min-height:calc(100vh - 70px);padding:18px 0 30px}.agent-grid{grid-template-columns:1fr;max-width:390px;gap:8px}.agent-card{min-height:64px}.agent-detail{max-width:390px}.login-panel{margin:clamp(65px,13vh,130px) auto 0;padding:23px}.panel{padding:17px}.hero{padding:20px}}
@media(prefers-reduced-motion:reduce){*,*:before,*:after{animation-duration:.01ms!important;transition-duration:.01ms!important;scroll-behavior:auto!important}}
:root.dark{color-scheme:dark;background:#10171e;color:#edf2f5}:root.dark body{background:#10171e;color:#edf2f5}:root.dark .topbar,:root.dark .drawer,:root.dark .login-panel,:root.dark .panel,:root.dark .agent-card,:root.dark .agent-detail{background:rgba(23,33,42,.97);color:#edf2f5;border-color:#33414c}:root.dark .icon-btn,:root.dark .btn.secondary,:root.dark .login-panel input,:root.dark .panel input,:root.dark .panel textarea,:root.dark .panel select{background:#17232d;color:#edf2f5;border-color:#3b4b57}:root.dark .agent-toast{background:#3c3824;color:#f4e8a9;border-color:#655a32}:root.dark .agent-toast:after{background:#3c3824;border-color:#655a32}:root.dark .letter{color:#7f8a94}:root.dark .letter.word{color:#d4dde4}
.public-hero{position:relative;z-index:2;display:grid;grid-template-columns:minmax(0,1.2fr) minmax(320px,.8fr);gap:28px;align-items:center;max-width:1080px;margin:clamp(32px,8vh,88px) auto 60px}.puzzle-panel{padding:28px;background:rgba(255,255,255,.88);border:1px solid #e8edf0;border-radius:18px;box-shadow:0 14px 48px rgba(32,48,65,.07)}.puzzle-panel h1,.agent-heading h1,.model-setup h1{font-size:clamp(28px,4vw,42px);letter-spacing:-.045em;line-height:1.08;margin:9px 0 12px}.puzzle-panel>p{line-height:1.55}.puzzle-grid{display:grid;grid-template-columns:repeat(12,minmax(0,1fr));gap:4px;margin:20px 0 14px;max-width:620px}.puzzle-cell{aspect-ratio:1;border:1px solid #edf0f2;background:#fbfcfd;border-radius:7px;color:#65717d;font-size:clamp(10px,1.2vw,14px);font-weight:650;cursor:pointer;min-width:0;padding:0}.puzzle-cell:hover,.puzzle-cell:focus-visible{outline:2px solid #b9cbd8;outline-offset:1px;background:#f2f7fa}.puzzle-cell.selected{background:#e9f1f7;border-color:#b6cad8;color:#314b5d}.puzzle-cell.found{background:#e8f5ef;border-color:#b8ddca;color:#347454}.puzzle-footer{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}.puzzle-words{display:flex;gap:6px;flex-wrap:wrap}.puzzle-word{padding:5px 8px;border:1px solid #e5e9ed;border-radius:20px;color:#71808b;font-size:10px;letter-spacing:.08em}.puzzle-word.found{background:#edf7f1;border-color:#cde6d7;color:#4c8665;text-decoration:line-through}.login-panel{margin:0;max-width:none}.agent-heading{text-align:center;margin-bottom:22px}.agent-heading h1{font-size:clamp(25px,3vw,34px)}.agent-grid{width:min(100%,900px);grid-template-columns:repeat(3,minmax(0,1fr));gap:13px}.agent-card{position:relative;min-height:106px;padding:16px;flex-wrap:wrap}.agent-card .agent-copy{flex-basis:calc(100% - 64px)}.agent-card .agent-number{position:absolute;right:14px;top:14px}.agent-state{margin-left:51px;color:#8a969f;font-size:9px;letter-spacing:.1em}.agent-state[data-state="running"]{color:#a4772e}.agent-state[data-state="failed"],.agent-state[data-state="blocked"]{color:#b64d5d}.agent-state[data-state="completed"]{color:#438866}.agent-workspace{max-width:900px;margin:8px auto 20px}.workspace-title{display:flex;align-items:center;justify-content:space-between;gap:16px}.workspace-title h2{font-size:22px;margin:5px 0}.agent-workspace-body{margin-top:16px}.model-setup{max-width:650px;margin:40px auto}.model-setup input{width:100%;background:#fff;border:1px solid #dfe4e8;border-radius:9px;padding:13px;color:#1f2b36;margin:8px 0 14px}.model-setup .btn{min-width:220px}.agent-timeline-item{display:grid;grid-template-columns:12px minmax(0,1fr);gap:10px;padding:9px 0;border-bottom:1px solid #eef1f3;font-size:12px}.agent-timeline-dot{width:8px;height:8px;border-radius:50%;background:#cbd3d9;margin-top:5px}.agent-timeline-item[data-state="running"] .agent-timeline-dot{background:#d3a24b}.agent-timeline-item[data-state="completed"] .agent-timeline-dot{background:#63a47d}.agent-timeline-item[data-state="failed"],.agent-timeline-item[data-state="blocked"] .agent-timeline-dot{background:#c76d79}.agent-timeline-detail{color:#7b8791;font-size:11px;margin-top:3px;line-height:1.45}.project-evidence{font-size:11px;line-height:1.55;color:#697681}.project-evidence a{color:#4d7188}.agent-workspace .btn{margin:6px 6px 6px 0}.agent-workspace textarea{width:100%;min-height:90px}.agent-workspace .status-line{padding:10px 12px;background:#f5f7f8;border-radius:8px;color:#5f6c76;font-size:12px}.public-hero .login-panel h2{font-size:22px}@media(max-width:800px){.public-hero{grid-template-columns:1fr;max-width:620px;margin:25px auto 45px}.agent-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.login-panel{max-width:620px}}@media(max-width:520px){.public-hero{margin:16px auto 30px;gap:14px}.puzzle-panel{padding:18px}.puzzle-grid{gap:2px}.puzzle-cell{border-radius:4px}.agent-grid{grid-template-columns:1fr;max-width:420px}.agent-card{min-height:78px}.agent-card .agent-copy{flex-basis:auto}.agent-state{margin-left:51px}.agent-stage{padding:22px 0}.workspace-title{align-items:flex-start}}</style></head><body><div id="wordfield" class="wordfield" aria-hidden="true"></div><header class="topbar"><div class="top-left"><button class="icon-btn" id="drawerToggle" aria-label="Open sidebar" aria-expanded="false"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><rect x="3.5" y="4" width="17" height="16" rx="2"/><path d="M9 4v16"/></svg></button><div class="brand"><b>HACKATHON</b> / WIN</div></div><div class="top-right"><div class="top-actions"><button class="icon-btn" id="themeToggle" aria-label="Switch theme"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.42 1.42m11.3 11.3 1.42 1.42M2 12h2m16 0h2M4.93 19.07l1.42-1.42m11.3-11.3 1.42-1.42"/></svg></button><button class="icon-btn" id="moonToggle" aria-label="Toggle dark mode"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M20.2 15.1A8.3 8.3 0 0 1 8.9 3.8 8.5 8.5 0 1 0 20.2 15.1Z"/></svg></button></div><button class="btn secondary" id="logout" data-action="logout" hidden>Sign out</button></div></header><div class="drawer-scrim" id="drawerScrim"></div><aside class="drawer" id="drawer" aria-label="Navigation"><h2>Hackathon Win</h2><p>Your agent workspace. Choose an area to continue.</p><button class="btn secondary" data-scroll="agent-stage">Six agents</button><button class="btn secondary" data-scroll="workspace-content">Workspace</button><div class="drawer-foot">Owner workspace · human approvals required</div></aside><main class="wrap">
<section id="publicHero" class="public-hero">
  <div class="puzzle-panel">
    <div class="eyebrow">THE HACKATHON CHALLENGE</div>
    <h1>Find the words.<br>Build the win.</h1>
    <p class="muted">Select a starting letter, then an ending letter. Find the six words hidden in the grid.</p>
    <div id="puzzleGrid" class="puzzle-grid" role="group" aria-label="Interactive hackathon word search"></div>
    <div class="puzzle-footer"><div id="puzzleWords" class="puzzle-words" aria-label="Words to find"></div><p id="puzzleStatus" class="muted small" role="status">Select a word in a straight line.</p></div>
  </div>
  <section id="login" class="login-panel">
    <div class="eyebrow">Cloudflare-verified access</div>
    <h2>Enter the workspace</h2>
    <form id="loginForm">
      <div id="turnstile-box" aria-label="Cloudflare security verification"></div>
      <p id="turnstile-status" class="muted small" role="status">Complete Cloudflare verification to unlock sign-in.</p>
      <label class="small muted" for="password">Application access password</label>
      <input id="password" type="password" autocomplete="current-password" minlength="24" required disabled>
      <label class="hidden" for="website">Leave blank</label>
      <input class="hidden" id="website" name="website" type="text" tabindex="-1" autocomplete="off">
      <button class="btn" id="loginSubmit" type="submit" disabled>Continue to agents</button>
    </form>
    <div id="loginError" class="notice hidden"></div>
    <p class="muted small">The application password grants browser access only. It does not grant Fly.io, repository, or infrastructure access.</p>
  </section>
</section>
<section id="app" class="hidden">
  <section id="modelSetup" class="panel model-setup hidden">
    <div class="eyebrow">ONE-TIME AGENT SETUP</div>
    <h1>Connect the brain.</h1>
    <p class="muted">Enter one AI API key. Hackathon Win detects the provider, verifies access to a supported model, and stores the key encrypted on the server. It is never saved in this browser or passed to generated projects.</p>
    <form id="modelKeyForm">
      <label class="small muted" for="modelApiKey">Your AI API key</label>
      <input id="modelApiKey" type="password" autocomplete="off" spellcheck="false" placeholder="Paste one OpenAI, Anthropic, or Gemini API key" minlength="20" maxlength="4096" required>
      <div class="actions"><button class="btn" id="saveModelKey" type="submit">Verify and set up agents</button></div>
    </form>
    <p id="modelKeyStatus" class="muted small" role="status">No model key is configured.</p>
    <p class="muted small">Model usage and web-search charges, if any, are billed by your AI provider. Never paste this key into chat or a project repository.</p>
  </section>
  <section class="agent-stage" id="agent-stage">
    <div id="agentToast" class="agent-toast hidden" role="status">!! Set up your agents as champions!</div>
    <div class="agent-heading"><div class="eyebrow">YOUR SIX-AGENT TEAM</div><h1>One goal. Six specialists.</h1><p class="muted small">Select an agent to open its dedicated workspace. Execution status comes from real orchestration events.</p></div>
    <div class="agent-grid" aria-label="Six agents">
      <button class="agent-card" data-agent="Discovery"><span class="agent-icon" style="background:#eaf1ff;color:#6288d6">⌕</span><span class="agent-copy"><span class="agent-name">Discovery</span><span class="agent-meta">Find eligible hackathons</span></span><span class="agent-number">01</span><span class="agent-state" data-agent-state="Discovery">READY</span></button>
      <button class="agent-card" data-agent="Idea Conceiver"><span class="agent-icon" style="background:#f4eaff;color:#a36cc5">✦</span><span class="agent-copy"><span class="agent-name">Idea Conceiver</span><span class="agent-meta">Challenge and shape the idea</span></span><span class="agent-number">02</span><span class="agent-state" data-agent-state="Idea Conceiver">READY</span></button>
      <button class="agent-card" data-agent="Builder"><span class="agent-icon" style="background:#fff0df;color:#d5964b">⚒</span><span class="agent-copy"><span class="agent-name">Builder</span><span class="agent-meta">Build the approved concept</span></span><span class="agent-number">03</span><span class="agent-state" data-agent-state="Builder">READY</span></button>
      <button class="agent-card" data-agent="Security &amp; Engineering Quality"><span class="agent-icon" style="background:#ffecef;color:#d87587">♢</span><span class="agent-copy"><span class="agent-name">Security &amp; Engineering Quality</span><span class="agent-meta">Inspect code and agent controls</span></span><span class="agent-number">04</span><span class="agent-state" data-agent-state="Security &amp; Engineering Quality">READY</span></button>
      <button class="agent-card" data-agent="UI &amp; Tests"><span class="agent-icon" style="background:#eeedff;color:#8278d1">▦</span><span class="agent-copy"><span class="agent-name">UI &amp; Tests</span><span class="agent-meta">Playwright on three viewports</span></span><span class="agent-number">05</span><span class="agent-state" data-agent-state="UI &amp; Tests">READY</span></button>
      <button class="agent-card" data-agent="Submission &amp; Delivery"><span class="agent-icon" style="background:#e8f7ef;color:#5aaf83">↗</span><span class="agent-copy"><span class="agent-name">Submission &amp; Delivery</span><span class="agent-meta">Prepare verified deliverables</span></span><span class="agent-number">06</span><span class="agent-state" data-agent-state="Submission &amp; Delivery">READY</span></button>
    </div>
    <div id="agentDetail" class="agent-detail">Select an agent to open its workspace.</div>
  </section>
  <section id="agentWorkspace" class="panel agent-workspace hidden">
    <div class="workspace-title"><div><div class="eyebrow" id="agentEyebrow">AGENT WORKSPACE</div><h2 id="agentWorkspaceTitle">Discovery</h2></div><button class="btn secondary" id="closeAgentWorkspace" type="button">Close</button></div>
    <p id="agentWorkspaceDescription" class="muted"></p>
    <div id="agentWorkspaceBody"></div>
  </section>
  <section class="workspace-content" id="workspace-content">
    <div class="panel hero">
      <div class="eyebrow">LIVE ORCHESTRATION</div>
      <h1>Agents work in sequence.<br>Evidence decides what ships.</h1>
      <p class="muted">Discovery runs every three hours. Builder, Security, Playwright, and Submission run as one bounded pipeline after the required human approvals.</p>
      <div class="actions"><button class="btn" data-action="discover">Run Discovery now</button><button class="btn secondary" data-action="refresh">Refresh activity</button><button class="btn secondary" data-action="change-key">Change AI key</button></div>
      <p id="scheduleStatus" class="muted small">Discovery schedule will appear after model setup.</p>
      <div id="notice" class="notice hidden" role="status"></div>
    </div>
    <div class="grid">
      <section class="panel"><h2>Discovered hackathons</h2><p class="muted small">Official links and eligibility evidence. Unknown means not verified.</p><div id="projects"></div></section>
      <section class="panel"><h2>Agent activity</h2><p class="muted small">Live states and execution notes; not simulated progress.</p><div id="agentTimeline"></div></section>
    </div>
    <section class="panel"><h2>Selected hackathon</h2><p id="selectedHint" class="muted">Choose a discovered hackathon to open its project workspace.</p>
      <div id="detail" class="hidden">
        <div id="projectMeta"></div>
        <div class="gate"><b>Gate 1 · Registration review</b><p class="muted small">Review the official eligibility rules and register yourself on the event website. The agent never submits registration.</p><button class="btn secondary" data-approve="register">Approve registration review</button></div>
        <hr class="separator">
        <b>Idea Conceiver</b><div id="chatlog" class="muted small"></div>
        <textarea id="message" placeholder="Describe your idea, intended user, and what it must do."></textarea>
        <button class="btn" data-action="chat">Discuss and refine idea</button>
        <div class="gate gate-gap"><b>Gate 2 · Approve concept</b><p class="muted small">The Builder cannot start until you approve the current idea.</p><button class="btn secondary" data-approve="idea">Approve idea</button></div>
        <div class="gate gate-small"><b>Run the six-agent orchestra</b><p class="muted small">Builder → Security &amp; Engineering Quality → Playwright UI &amp; Tests → Submission &amp; Delivery. One bounded repair pass is allowed. Unresolved security findings or failed tests block packaging.</p><button class="btn" data-action="build">Start six-agent run</button><p id="agentRunStatus" class="muted small">Waiting for an approved concept.</p><div id="evidence" class="small"></div></div>
        <div class="gate gate-small"><b>Gate 3 · Submission</b><p class="muted small">Review the final package and test evidence. You submit manually on the hackathon website.</p><button class="btn danger" data-approve="submit">Approve submission package</button></div>
      </div>
    </section>
  </section>
</section>
</main><script>
const $=id=>document.getElementById(id);
let csrf='',active='',turnstileToken='',loginRenderedAt=Date.now(),toastShown=false,firstCell=null,discoveryEvents=[],discoveryProfile={};
const AGENT_INFO={
"Discovery":{title:"Discovery",desc:"Find hackathons that match the configured criteria. Official rules, deadlines, eligibility evidence, and unknowns are stored with each result.",body:'<form id="discoveryProfileForm"><label class="small muted" for="discCountry">Country / region</label><input id="discCountry" maxlength="80" value="India" required><label class="small muted" for="discAge">Age eligibility</label><select id="discAge"><option value="unknown">Do not disclose / unknown</option><option value="under18">Under 18</option><option value="18plus">18 or older</option></select><label class="small muted" for="discStudent">Student status</label><select id="discStudent"><option value="unknown">Unknown / do not specify</option><option value="school">School student</option><option value="college">College student</option><option value="non_student">Not a student</option></select><label class="small muted" for="discParticipation">Participation</label><select id="discParticipation"><option value="online_or_india">Online or in-person in India</option><option value="online">Online only</option><option value="in_person">In-person only</option><option value="both">Any location</option></select><label class="small muted" for="discFee">Entry fee</label><select id="discFee"><option value="free_only">Free entry only</option><option value="any">Any fee (show the amount)</option></select><label class="small muted" for="discInterests">Skills and interests (comma-separated)</label><input id="discInterests" maxlength="480" value="UI/UX, AI agents, automation, full stack"><button class="btn secondary" type="submit">Save Discovery criteria</button></form><div class="status-line">Scheduled every three hours after model setup. Search results are deduplicated; official eligibility still requires owner verification.</div><button class="btn" data-action="discover">Run Discovery now</button>'},
"Idea Conceiver":{title:"Idea Conceiver",desc:"Research judging criteria and past winners, challenge assumptions, and turn your idea into an approved build specification.",body:'<div class="status-line">Select a hackathon below, review its rules, then use the Idea Conceiver conversation to shape your concept. Builder remains blocked until you approve the concept.</div><button class="btn secondary" data-scroll="workspace-content">Open selected hackathon</button>'},
"Builder":{title:"Builder",desc:"Generate the approved project source in a bounded workspace. The Builder does not receive your model key or infrastructure secrets in generated files.",body:'<div class="status-line">Builder runs after Gate 1 and Gate 2. It creates source files, then hands them to the independent Security and Playwright agents.</div><button class="btn" data-action="build">Start six-agent run</button><p class="muted small">Select a hackathon and approve its concept first.</p>'},
"Security & Engineering Quality":{title:"Security & Engineering Quality",desc:"Independently inspect generated code, secret handling, injection risks, unsafe execution, permissions, dependencies, and orchestration boundaries.",body:'<div class="status-line">This agent runs after Builder and again after any bounded repair. Unresolved medium, high, or critical findings block packaging. An LLM review is not a security certification.</div><div id="securitySummary" class="project-evidence">Select a project to see the latest findings.</div>'},
"UI & Tests":{title:"UI & Tests",desc:"Run the real Playwright Tester against the exact source digest at mobile, tablet, and desktop sizes.",body:'<div class="status-line">Mobile 375×812 · Tablet 768×1024 · Desktop 1440×900. The Tester captures screenshots, browser errors, overflow checks, and test failures. Missing Tester infrastructure means blocked, never passed.</div><button class="btn secondary" data-action="build">Start the orchestrated test pipeline</button>'},
"Submission & Delivery":{title:"Submission & Delivery",desc:"Prepare the source summary, demo plan, screenshots, test evidence, security findings, and competition-specific submission copy.",body:'<div class="status-line">This agent runs only after security review and Playwright pass. You review the package and submit manually; no registration or final submission is automated.</div><button class="btn secondary" data-scroll="workspace-content">Review project and approvals</button>'}
};
function buildWordfield(){const root=$('wordfield');if(!root)return;const rows=17,cols=34,words=['DISCOVER','INNOVATE','BUILD','CODE','PLAN','DEVELOP','TEST','FLOW','CREATE','LAUNCH','BRAIN','SEARCH','SECURE','DESIGN','SOLVE','PROCESS'];const tones=[['#dce8f1','#eef4f8'],['#d8ece5','#eef7f3'],['#eadff0','#f7f0fa'],['#f0dfd5','#fbf3ee']];const cells=Array.from({length:rows*cols},(_,i)=>({ch:'ABCDEFGHIJKLMNOPQRSTUVWXYZ'[(i*17+Math.floor(i/cols)*7+11)%26],word:false,tone:0}));let row=2;for(let w=0;w<words.length;w++){const word=words[w],col=(w*7+3)%(cols-word.length-1),r=(row+w*3)%rows;for(let k=0;k<word.length;k++){const cell=cells[r*cols+col+k];cell.ch=word[k];cell.word=true;cell.tone=w%tones.length}}root.replaceChildren();cells.forEach(cell=>{const el=document.createElement('span');el.className='letter'+(cell.word?' word':'');el.textContent=cell.ch;if(cell.word){el.style.setProperty('--tone',tones[cell.tone][0]);el.style.setProperty('--fill',tones[cell.tone][1])}root.append(el)})}
function buildPuzzle(){const words=["DISCOVERY","IDEA","BUILDER","SECURITY","PLAYWRIGHT","ORCHESTRA"];const grid=Array.from({length:12},(_,r)=>Array.from({length:12},(_,col)=>"ABCDEFGHIJKLMNOPQRSTUVWXYZ"[(r*19+col*13+r*col+7)%26]));const placements=[{w:words[0],r:0,c:1},{w:words[1],r:2,c:4},{w:words[2],r:4,c:2},{w:words[3],r:6,c:1},{w:words[4],r:8,c:1},{w:words[5],r:10,c:2}];placements.forEach(p=>[...p.w].forEach((ch,i)=>grid[p.r][p.c+i]=ch));const root=$('puzzleGrid');root.replaceChildren();grid.flat().forEach((ch,index)=>{const b=document.createElement('button');b.type='button';b.className='puzzle-cell';b.textContent=ch;b.dataset.index=String(index);b.setAttribute('aria-label','Row '+(Math.floor(index/12)+1)+', column '+(index%12+1)+', '+ch);b.addEventListener('click',()=>selectPuzzleCell(index));root.append(b)});$('puzzleWords').replaceChildren();words.forEach(w=>{const span=document.createElement('span');span.className='puzzle-word';span.dataset.word=w;span.textContent=w;$('puzzleWords').append(span)});window.__puzzleGrid=grid;window.__puzzleFound=new Set()}
function selectPuzzleCell(index){const row=Math.floor(index/12),col=index%12;if(firstCell===null){firstCell=index;document.querySelectorAll('.puzzle-cell.selected').forEach(x=>x.classList.remove('selected'));$('puzzleGrid').querySelector('[data-index="'+index+'"]').classList.add('selected');$('puzzleStatus').textContent='Now select the last letter of that word.';return}const start=firstCell,sr=Math.floor(start/12),sc=start%12,dr=row-sr,dc=col-sc;if(start===index){firstCell=null;$('puzzleGrid').querySelector('[data-index="'+index+'"]').classList.remove('selected');$('puzzleStatus').textContent='Selection cleared.';return}if(!(dr===0||dc===0||Math.abs(dr)===Math.abs(dc))){firstCell=index;document.querySelectorAll('.puzzle-cell.selected').forEach(x=>x.classList.remove('selected'));$('puzzleGrid').querySelector('[data-index="'+index+'"]').classList.add('selected');$('puzzleStatus').textContent='Choose a straight line. Select the new starting letter.';return}const steps=Math.max(Math.abs(dr),Math.abs(dc)),rs=Math.sign(dr),cs=Math.sign(dc),indices=[];for(let i=0;i<=steps;i++)indices.push((sr+rs*i)*12+(sc+cs*i));const word=indices.map(i=>window.__puzzleGrid[Math.floor(i/12)][i%12]).join(''),reverse=[...word].reverse().join('');const match=[...$('puzzleWords').querySelectorAll('[data-word]')].find(x=>x.dataset.word===word||x.dataset.word===reverse);if(match&&!window.__puzzleFound.has(match.dataset.word)){window.__puzzleFound.add(match.dataset.word);match.classList.add('found');indices.forEach(i=>$('puzzleGrid').querySelector('[data-index="'+i+'"]').classList.add('found'));$('puzzleStatus').textContent='Found '+match.dataset.word+'. '+window.__puzzleFound.size+' of 6 words found.'}else{$('puzzleStatus').textContent=match?'That word is already found.':'Not a target word. Try another line.'}document.querySelectorAll('.puzzle-cell.selected').forEach(x=>x.classList.remove('selected'));firstCell=null;if(window.__puzzleFound.size===6)$('puzzleStatus').textContent='All six words found. Continue through Cloudflare verification to enter.'}
let toastTimer=0;function showAgentToast(){const el=$('agentToast');if(!el)return;el.classList.remove('hidden','dismiss');clearTimeout(toastTimer);toastTimer=setTimeout(()=>{el.classList.add('dismiss');setTimeout(()=>el.classList.add('hidden'),320)},5000)}
function toggleDrawer(open){const d=$('drawer'),s=$('drawerScrim'),b=$('drawerToggle');d.classList.toggle('open',open);s.classList.toggle('open',open);b.setAttribute('aria-expanded',String(open))}
function setTheme(dark){document.documentElement.classList.toggle('dark',dark)}
function esc(s){return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function note(s){$('notice').textContent=s;$('notice').classList.remove('hidden')}
function showLogin(){turnstileToken='';$('password').value='';if(window.turnstile)window.turnstile.reset();$('publicHero').classList.remove('hidden');$('app').classList.add('hidden');$('logout').hidden=true;$('wordfield').classList.remove('faded')}
function showApp(c){csrf=c;$('publicHero').classList.add('hidden');$('app').classList.remove('hidden');$('logout').hidden=false;$('wordfield').classList.add('faded');refresh()}
async function api(path,body){const r=await fetch(path,{method:body?'POST':'GET',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:body?JSON.stringify(body):undefined,credentials:'same-origin'});let j={};try{j=await r.json()}catch{}if(r.status===401&&path!=='/auth/login'){showLogin();throw Error('Session expired')}if(!r.ok)throw Error(j.error||'Request failed');return j}
function renderEvents(events){const root=$('agentTimeline');root.replaceChildren();const latest={};(events||[]).forEach(e=>{if(!latest[e.agent]||e.at>latest[e.agent].at)latest[e.agent]=e});document.querySelectorAll('[data-agent-state]').forEach(el=>{const event=latest[el.dataset.agentState];const state=event?event.state:'READY';el.textContent=state.toUpperCase();el.dataset.state=state});(events||[]).slice().reverse().slice(0,16).forEach(e=>{const item=document.createElement('div');item.className='agent-timeline-item';item.dataset.state=e.state;const dot=document.createElement('span');dot.className='agent-timeline-dot';const copy=document.createElement('div');const title=document.createElement('b');title.textContent=e.agent+' · '+e.state.toUpperCase();const detail=document.createElement('div');detail.className='agent-timeline-detail';detail.textContent=e.detail;copy.append(title,detail);item.append(dot,copy);root.append(item)});if(!root.childElementCount){const p=document.createElement('p');p.className='muted small';p.textContent='No agent runs yet.';root.append(p)}}
function renderDiscoverySchedule(j){const el=$('scheduleStatus');if(!j.model_ready){el.textContent='Add your model API key to activate the three-hour Discovery schedule.';return}const next=Number(j.discovery_next_at||0);el.textContent=next?'Next scheduled Discovery check: '+new Date(next*1000).toLocaleString()+'. Runs every three hours.':'Discovery will start shortly and then repeat every three hours.'}
function updateSetup(j){const ready=!!j.model_ready;$('modelSetup').classList.toggle('hidden',ready);$('agent-stage').classList.toggle('hidden',!ready);$('workspace-content').classList.toggle('hidden',!ready);if(ready){$('modelKeyStatus').textContent='Connected: '+(j.model_provider||'model provider')+' · '+(j.model_name||'model');if(!toastShown){showAgentToast();toastShown=true}}else{$('modelKeyStatus').textContent='No model key is configured. Add one key to activate the agents.'}}
async function saveDiscoveryProfile(e){e.preventDefault();const payload={country:$('discCountry').value,age_band:$('discAge').value,student_status:$('discStudent').value,participation:$('discParticipation').value,fee_limit:$('discFee').value,interests:$('discInterests').value.split(',').map(x=>x.trim()).filter(Boolean)};try{const j=await api('/api/discovery-profile',payload);discoveryProfile=payload;note(j.message)}catch(err){note(err.message)}}
function openAgent(name){const cfg=AGENT_INFO[name];if(!cfg)return;$('agentWorkspace').classList.remove('hidden');$('agentEyebrow').textContent='AGENT  /  '+name.toUpperCase();$('agentWorkspaceTitle').textContent=cfg.title;$('agentWorkspaceDescription').textContent=cfg.desc;$('agentWorkspaceBody').innerHTML=cfg.body;if(name==="Discovery")$('discoveryProfileForm')?.addEventListener('submit',saveDiscoveryProfile);if(name==="Discovery"){const p=discoveryProfile;$('discCountry').value=p.country||'India';$('discAge').value=p.age_band||'unknown';$('discStudent').value=p.student_status||'unknown';$('discParticipation').value=p.participation||'online_or_india';$('discFee').value=p.fee_limit||'free_only';$('discInterests').value=(p.interests||['UI/UX','AI agents','automation','full stack']).join(', ')}if(name==="Security & Engineering Quality"&&active){api('/api/project/'+active).then(j=>{const box=$('securitySummary');if(box)box.textContent=j.security_review?JSON.stringify(j.security_review,null,2):'No security review has run for this project yet.'}).catch(()=>{})}$('agentWorkspace').scrollIntoView({behavior:'smooth',block:'start'})}
function renderDiscoveryEvents(j){discoveryEvents=j.discovery_events||[];renderEvents(discoveryEvents);renderDiscoverySchedule(j)}
$('drawerToggle').addEventListener('click',()=>toggleDrawer(!$('drawer').classList.contains('open')));$('drawerScrim').addEventListener('click',()=>toggleDrawer(false));document.querySelectorAll('[data-scroll]').forEach(b=>b.addEventListener('click',()=>{toggleDrawer(false);$(b.dataset.scroll).scrollIntoView({behavior:'smooth'})}));$('themeToggle').addEventListener('click',()=>setTheme(!document.documentElement.classList.contains('dark')));$('moonToggle').addEventListener('click',()=>setTheme(!document.documentElement.classList.contains('dark')));document.querySelectorAll('[data-agent]').forEach(b=>b.addEventListener('click',()=>openAgent(b.dataset.agent)));$('closeAgentWorkspace').addEventListener('click',()=>$('agentWorkspace').classList.add('hidden'));buildWordfield();buildPuzzle();
const tsScript=document.createElement('script');tsScript.src='https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';tsScript.async=true;tsScript.defer=true;tsScript.onload=()=>{if(!window.turnstile){$('password').disabled=true;$('loginSubmit').disabled=true;$('turnstile-status').textContent='Cloudflare verification could not load. Check your connection or site configuration.';return}try{window.turnstile.render('turnstile-box',{sitekey:'__TURNSTILE_SITE_KEY__',action:'login',appearance:'always',size:'normal',callback:t=>{turnstileToken=t;$('password').disabled=false;$('loginSubmit').disabled=false;$('turnstile-status').textContent='Cloudflare verification complete. Enter your application password.'},'expired-callback':()=>{turnstileToken='';$('password').disabled=true;$('loginSubmit').disabled=true;$('turnstile-status').textContent='Verification expired. Complete it again.'},'error-callback':()=>{turnstileToken='';$('password').disabled=true;$('loginSubmit').disabled=true;$('turnstile-status').textContent='Cloudflare verification failed to load. Refresh and try again.'}})}catch(e){$('password').disabled=true;$('loginSubmit').disabled=true;$('turnstile-status').textContent='Cloudflare verification could not start. Refresh and try again.'}};tsScript.onerror=()=>{$('password').disabled=true;$('loginSubmit').disabled=true;$('turnstile-status').textContent='Cloudflare could not be reached. Check your connection and refresh.'};document.head.append(tsScript);
$('loginForm').onsubmit=async e=>{e.preventDefault();try{if(!turnstileToken)throw Error('Complete Cloudflare verification first.');const password=$('password').value;const j=await api('/auth/login',{password,turnstile_token:turnstileToken,elapsed_ms:Date.now()-loginRenderedAt,website:$('website').value});turnstileToken='';if(window.turnstile)window.turnstile.reset();$('password').value='';$('loginError').classList.add('hidden');showApp(j.csrf)}catch(x){turnstileToken='';$('password').disabled=true;$('loginSubmit').disabled=true;if(window.turnstile)window.turnstile.reset();$('turnstile-status').textContent='Complete Cloudflare verification to try again.';$('password').value='';$('loginError').textContent=x.message;$('loginError').classList.remove('hidden')}};
$('modelKeyForm').onsubmit=async e=>{e.preventDefault();const input=$('modelApiKey'),button=$('saveModelKey');let apiKey=input.value;input.value='';button.disabled=true;$('modelKeyStatus').textContent='Verifying key and checking model access…';try{const j=await api('/api/model-key',{api_key:apiKey});apiKey=null;$('modelKeyStatus').textContent=j.message+' Provider: '+j.provider+' · Model: '+j.model;await refresh()}catch(err){apiKey=null;$('modelKeyStatus').textContent=err.message}finally{input.value='';button.disabled=false}};
async function logout(){try{await api('/auth/logout',{})}finally{csrf='';showLogin()}}
async function refresh(){try{const j=await api('/api/state');discoveryProfile=j.discovery_profile||{};updateSetup(j);$('projects').replaceChildren();j.projects.forEach(p=>{const b=document.createElement('button');b.className='btn secondary project-button';b.textContent=p.name+' · '+p.id;b.onclick=()=>select(p.id);$('projects').append(b)});renderDiscoveryEvents(j);if(active)await select(active)}catch(e){note(e.message)}}
async function select(id){active=id;const j=await api('/api/project/'+id);$('detail').classList.remove('hidden');$('selectedHint').textContent='';const info=j.info||{};$('projectMeta').innerHTML='<h2>'+esc(info.name)+'</h2><p class="muted small">'+esc(info.deadline||'Deadline unverified')+' · Eligibility: '+esc(info.eligible||'unknown')+' · Fee: '+esc(info.fee||'unknown')+'</p><p><a target="_blank" rel="noopener noreferrer" href="'+esc(info.url)+'">Open official hackathon page</a> · <a target="_blank" rel="noopener noreferrer" href="'+esc(info.rules_url||info.url)+'">Open rules</a></p><p class="muted small">Evidence: '+esc(info.eligibility_evidence||'Not available')+' · '+esc(info.evidence_status||'Owner verification required')+'</p><p class="muted small">Idea: '+esc(j.idea||'Not recorded yet')+'</p>';const chatlog=j.chat||[];$('chatlog').textContent=chatlog.map(x=>(x.student?'You: '+x.student:'Coach: '+x.coach)).join('\n');$('agentRunStatus').textContent=j.agent_job?'Agent run: '+j.agent_job.state+' · '+(j.agent_job.payload.summary||'Pipeline executing'):'Waiting for an agent run.';$('evidence').replaceChildren();if(j.qa&&j.qa.evidence_sha256){const a=document.createElement('a');a.href='/api/evidence/'+encodeURIComponent(id);a.textContent='Download verified Playwright screenshots';a.rel='noopener';$('evidence').append(a)}renderEvents([...discoveryEvents,...(j.agent_events||[])]);const security=$('securitySummary');if(security)security.textContent=j.security_review?JSON.stringify(j.security_review,null,2):'No security review yet.'}
async function act(cmd){if(!active&&cmd!=='discover')return note('Select a hackathon first.');try{note('Starting '+cmd+'…');const j=await api('/api/action',{cmd,hid:active});note(j.message||'Accepted.');await refresh()}catch(e){note(e.message)}}
async function chat(){if(!active)return note('Select a hackathon first.');const input=$('message');const message=input.value;input.value='';try{const j=await api('/api/chat',{hid:active,message});note(j.reply);await select(active)}catch(e){note(e.message);input.value=message}}
document.addEventListener('click',e=>{const a=e.target.closest('[data-action]');if(a){const k=a.dataset.action;if(k==='logout')logout();else if(k==='refresh')refresh();else if(k==='chat')chat();else if(k==='change-key'){$('modelSetup').classList.remove('hidden');$('agent-stage').classList.add('hidden');$('workspace-content').classList.add('hidden');$('modelApiKey').focus()}else act(k);return}const g=e.target.closest('[data-approve]');if(g)approve(g.dataset.approve)});
async function approve(gate){if(!active)return;const phrase=prompt('This records a human approval. Type APPROVE '+gate.toUpperCase()+' '+active+' to confirm.');if(phrase!=='APPROVE '+gate.toUpperCase()+' '+active)return note('Approval cancelled.');try{const j=await api('/api/approve',{hid:active,gate,phrase});note(j.message);await select(active)}catch(e){note(e.message)}}
(async()=>{try{const j=await api('/auth/status');if(j.authenticated)showApp(j.csrf);else showLogin()}catch{showLogin()}})();
setInterval(()=>{if(!$('app').classList.contains('hidden'))refresh()},5000);
</script></body></html>"""


def verify_turnstile(token, remote_ip=""):
    """Verify Turnstile with Cloudflare; never trust browser callback alone."""
    if not TURNSTILE_SECRET_KEY or not TURNSTILE_SITE_KEY:
        return False
    fields = {"secret": TURNSTILE_SECRET_KEY, "response": token}
    try:
        fields["remoteip"] = str(ipaddress.ip_address(remote_ip.strip()))
    except (ValueError, AttributeError):
        pass
    request = urllib.request.Request("https://challenges.cloudflare.com/turnstile/v0/siteverify", data=urllib.parse.urlencode(fields).encode("ascii"), headers={"Content-Type": "application/x-www-form-urlencoded"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=5) as response:  # nosec B310 -- request URL is the fixed Cloudflare HTTPS Siteverify endpoint above.
            if response.status != 200:
                return False
            result = json.loads(response.read(8192))
        return result.get("success") is True and result.get("hostname") in ALLOWED_HOSTS and result.get("action") == "login"
    except (OSError, ValueError, json.JSONDecodeError):
        return False


def safe_hid(hid):
    return (
        isinstance(hid, str)
        and len(hid) == 8
        and all(c in "0123456789abcdef" for c in hid)
    )


def session_cookie(token):
    sig = hmac.new(SESSION_KEY.encode(), token.encode(), hashlib.sha256).hexdigest()
    return token + "." + sig


def client_ip(handler):
    forwarded_ip = handler.headers.get("Fly-Client-IP", "").strip()
    try:
        return str(ipaddress.ip_address(forwarded_ip))
    except ValueError:
        return str(ipaddress.ip_address(handler.client_address[0]))


def valid_session(handler):
    ip = client_ip(handler)
    if brain.ip_banned(ip):
        return None
    raw = handler.headers.get("Cookie", "")
    cookie_value = ""
    for part in raw.split(";"):
        if part.strip().startswith("__Host-hw_session="):
            cookie_value = part.strip()[18:]
    try:
        value, sig = cookie_value.split(".", 1)
        expected = hmac.new(
            SESSION_KEY.encode(), value.encode(), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(sig, expected):
            brain.record_login_failure(ip)
            return None
        with lock:
            item = sessions.get(value)
            if not item or item["expires"] < time.time():
                sessions.pop(value, None)
                return None
            item["expires"] = time.time() + TTL
            return item
    except (ValueError, AttributeError):
        return None


class Handler(BaseHTTPRequestHandler):
    timeout = 15
    server_version = "HackathonWin"
    sys_version = ""
    def log_message(self, fmt, *args):
        # Never log request bodies, cookies, credentials, or query values.
        print(
            "web",
            self.address_string(),
            self.command,
            urlparse(self.path).path,
            self.log_date_time_string(),
        )

    def send_json(self, code, obj, cookie=None, clear=False, retry_after=None):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Strict-Transport-Security", "max-age=31536000")
        if retry_after is not None:
            self.send_header("Retry-After", str(retry_after))
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        )
        if cookie:
            self.send_header(
                "Set-Cookie",
                f"__Host-hw_session={cookie}; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age={TTL}",
            )
        if clear:
            self.send_header(
                "Set-Cookie",
                "__Host-hw_session=; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=0",
            )
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_evidence(self, body):
        self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Disposition", 'attachment; filename="playwright-evidence.zip"')
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_page(self):
        if not CONFIGURED:
            body = (
                b"<!doctype html><html lang='en'><head><meta charset='utf-8'>"
                b"<meta name='viewport' content='width=device-width,initial-scale=1'>"
                b"<meta name='color-scheme' content='dark'><title>Hackathon Win - Setup required</title>"
                b"<style>body{margin:0;min-height:100vh;display:grid;place-items:center;"
                b"background:#090d14;color:#edf2f8;font:16px system-ui;padding:24px}"
                b"main{max-width:620px;background:#111925;border:1px solid #344458;"
                b"border-radius:16px;padding:28px}h1{font-size:26px}p,li{color:#b7c5d5;line-height:1.6}"
                b"code{color:#9bdcff}</style></head><body><main><h1>Workspace setup required</h1>"
                b"<p>The web service is running, but secure sign-in is unavailable until the owner "
                b"configures the required Fly.io secrets.</p><ul>"
                b"<li><code>FLY_PASSWORD</code> (at least 24 characters; browser application access only)</li>"
                b"<li><code>HW_SESSION_KEY</code> (at least 32 characters; server-only signing key)</li>"
                b"<li><code>HW_ALLOWED_HOSTS</code> (must include <code>hack-win.fly.dev</code>)</li>"
                b"<li><code>HW_TURNSTILE_SITE_KEY</code> (public site key)</li>"
                b"<li><code>HW_TURNSTILE_SECRET_KEY</code> (server-only verification key)</li>"
                b"<li><code>VAULT_KEY</code> (valid Fernet key; generated with Fernet.generate_key())</li></ul>"
                b"<p>No default password or public setup route is enabled. The private workspace remains locked.</p>"
                b"</main></body></html>"
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        nonce = secrets.token_urlsafe(18)
        page = PAGE.replace("<style>", f'<style nonce="{nonce}">').replace(
            "<script>", f'<script nonce="{nonce}">'
        ).replace("__TURNSTILE_SITE_KEY__", TURNSTILE_SITE_KEY)
        body = page.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Strict-Transport-Security", "max-age=31536000")
        self.send_header(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        self.send_header(
            "Content-Security-Policy",
            f"default-src 'self'; script-src 'self' 'nonce-{nonce}' https://challenges.cloudflare.com; style-src 'self' 'nonce-{nonce}'; img-src 'self'; connect-src 'self' https://challenges.cloudflare.com; object-src 'none'; frame-src https://challenges.cloudflare.com; base-uri 'none'; frame-ancestors 'none'; form-action 'self'; upgrade-insecure-requests",
        )
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def origin_ok(self):
        raw_host = self.headers.get("Host", "").lower()
        host = raw_host.split(":", 1)[0]
        origin = self.headers.get("Origin", "")
        allowed_origins = {"https://" + raw_host}
        if host in ("localhost", "127.0.0.1"):
            allowed_origins.add("http://" + raw_host)
        return host in ALLOWED_HOSTS and origin in allowed_origins

    def read_json(self):
        n = int(self.headers.get("Content-Length", "0"))
        if n < 0 or n > MAX_BODY:
            raise ValueError("Request too large")
        raw = self.rfile.read(n)
        value = json.loads(raw or b"{}")
        if not isinstance(value, dict):
            raise TypeError("Invalid request")
        return value

    def handle_error(self, request, client_address):
        # Suppress default tracebacks; request failures must not disclose internals.
        print("web request failed")

    def do_GET(self):
        path = urlparse(self.path).path
        if not CONFIGURED and path != "/":
            return self.send_json(503, {"error": "Secure workspace configuration is incomplete"})
        if path == "/":
            return self.send_page()
        if path == "/auth/status":
            s = valid_session(self)
            return self.send_json(
                200,
                {"authenticated": True, "csrf": s["csrf"]}
                if s
                else {"authenticated": False},
                clear=not bool(s),
            )
        s = valid_session(self)
        if not s:
            return self.send_json(401, {"error": "Sign in required"})
        if path.startswith("/api/evidence/"):
            hid = path.rsplit("/", 1)[-1]
            if not safe_hid(hid):
                return self.send_json(400, {"error": "Invalid project id"})
            report = brain.get(hid, "qa") or {}
            expected = report.get("evidence_sha256")
            if not isinstance(expected, str) or len(expected) != 64:
                return self.send_json(404, {"error": "Playwright evidence not found"})
            workspace = Path(os.environ.get("WORKSPACE", "workspace")).resolve()
            project = workspace / hid
            evidence_dir = project / "evidence"
            target = evidence_dir / "playwright-evidence.zip"
            if (
                project.is_symlink()
                or evidence_dir.is_symlink()
                or target.is_symlink()
                or project.resolve().parent != workspace
                or evidence_dir.resolve().parent != project.resolve()
            ):
                return self.send_json(404, {"error": "Playwright evidence not found"})
            try:
                fd = os.open(target, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
                with os.fdopen(fd, "rb") as handle:
                    metadata = os.fstat(handle.fileno())
                    if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > 6 * 1024 * 1024:
                        return self.send_json(404, {"error": "Playwright evidence not found"})
                    body = handle.read(6 * 1024 * 1024 + 1)
            except OSError:
                return self.send_json(404, {"error": "Playwright evidence not found"})
            if len(body) > 6 * 1024 * 1024 or not hmac.compare_digest(
                hashlib.sha256(body).hexdigest(), expected
            ):
                return self.send_json(409, {"error": "Playwright evidence integrity check failed"})
            return self.send_evidence(body)
        if path == "/api/state":
            projects = []
            for hid in brain.ids():
                info = brain.get(hid, "info") or {}
                projects.append(
                    {"id": hid, "name": str(info.get("name", "Untitled"))[:120]}
                )
            try:
                model = vault.load_model_key()
            except RuntimeError:
                model = None
            return self.send_json(
                200,
                {
                    "projects": projects,
                    "model_ready": bool(model),
                    "model_provider": model.get("provider") if model else None,
                    "model_name": model.get("model") if model else None,
                    "discovery_last_run": brain.get("_system", "discovery_last_run"),
                    "discovery_next_at": brain.get("_system", "discovery_next_at", 0),
                    "discovery_profile": brain.get("_system", "discovery_profile", agents.PROFILE),
                    "discovery_events": brain.agent_events("__system__", 12),
                },
            )
        if path.startswith("/api/project/"):
            hid = path.rsplit("/", 1)[-1]
            if not safe_hid(hid):
                return self.send_json(400, {"error": "Invalid project id"})
            info = brain.get(hid, "info")
            if not info:
                return self.send_json(404, {"error": "Project not found"})
            return self.send_json(
                200,
                {
                    "info": info,
                    "idea": brain.get(hid, "idea"),
                    "chat": brain.get(hid, "chat", []),
                    "brief": brain.get(hid, "brief"),
                    "qa": brain.get(hid, "qa"),
                    "security_review": brain.get(hid, "security_review"),
                    "ui_test_plan": brain.get(hid, "ui_test_plan"),
                    "package": brain.get(hid, "package"),
                    "agent_events": brain.agent_events(hid, 80),
                    "agent_job": brain.get_agent_job(brain.active_agent_job(hid)) if brain.active_agent_job(hid) else None,
                },
            )
        return self.send_json(404, {"error": "Not found"})

    def do_POST(self):
        if not CONFIGURED:
            return self.send_json(503, {"error": "Secure workspace configuration is incomplete"})
        path = urlparse(self.path).path
        if not self.origin_ok():
            return self.send_json(403, {"error": "Origin rejected"})
        try:
            data = self.read_json()
        except (ValueError, json.JSONDecodeError):
            return self.send_json(400, {"error": "Invalid request"})
        if path == "/auth/login":
            token = data.get("turnstile_token")
            ip = client_ip(self)
            if not login_rate_limiter.allow(ip):
                return self.send_json(429, {"error": "Too many login requests. Wait before trying again."}, retry_after=60)
            if data.get("website") or not isinstance(data.get("elapsed_ms"), int) or data["elapsed_ms"] < 1200:
                return self.send_json(403, {"error": "Automated login rejected"})
            if not isinstance(token, str) or not token or len(token) > 2048 or not verify_turnstile(token, ip):
                return self.send_json(403, {"error": "Cloudflare verification failed. Please try again."})
            now = time.time()
            with lock:
                if len(failures) > 2048:
                    for old_ip in list(failures)[:512]:
                        failures.pop(old_ip, None)
                if brain.ip_banned(ip):
                    return self.send_json(403, {"error": "This IP address is permanently blocked after repeated authentication failures."})
                if not verify_shared_password(data.get("password"), APP_PASSWORD):
                    attempts, banned = brain.record_login_failure(ip)
                    if banned:
                        return self.send_json(403, {"error": "Five failed authentication attempts. This IP address is permanently blocked."})
                    return self.send_json(401, {"error": f"Invalid credentials. {5 - attempts} attempt(s) remain before permanent IP block."})
                token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
                sessions[token] = {"csrf": csrf, "expires": now + TTL}
            return self.send_json(200, {"csrf": csrf}, cookie=session_cookie(token))
        s = valid_session(self)
        if not s:
            return self.send_json(401, {"error": "Sign in required"})
        if not hmac.compare_digest(self.headers.get("X-CSRF-Token", ""), s["csrf"]):
            return self.send_json(403, {"error": "CSRF check failed"})
        if path != "/auth/logout" and time.time() - s.get("last_action", 0) < 1.0:
            return self.send_json(
                429, {"error": "Please wait before sending another action"}
            )
        s["last_action"] = time.time()
        if path == "/auth/logout":
            raw = self.headers.get("Cookie", "")
            for part in raw.split(";"):
                if part.strip().startswith("__Host-hw_session="):
                    cookie_value = part.strip()[18:].split(".", 1)[0]
                    with lock:
                        sessions.pop(cookie_value, None)
            return self.send_json(200, {"ok": True}, clear=True)
        if path == "/api/discovery-profile":
            profile = {
                "country": data.get("country"),
                "age_band": data.get("age_band"),
                "student_status": data.get("student_status"),
                "participation": data.get("participation"),
                "fee_limit": data.get("fee_limit"),
                "interests": data.get("interests"),
            }
            if (
                not isinstance(profile["country"], str)
                or not 2 <= len(profile["country"].strip()) <= 80
                or profile["age_band"] not in ("under18", "18plus", "unknown")
                or profile["student_status"] not in ("school", "college", "non_student", "unknown")
                or profile["participation"] not in ("online", "in_person", "both", "online_or_india")
                or profile["fee_limit"] not in ("free_only", "any")
                or not isinstance(profile["interests"], list)
                or not 1 <= len(profile["interests"]) <= 8
                or any(not isinstance(x, str) or not x.strip() or len(x) > 60 for x in profile["interests"])
            ):
                return self.send_json(400, {"error": "Invalid Discovery criteria"})
            profile["country"] = agents.clean(profile["country"].strip(), 80)
            profile["interests"] = [agents.clean(x.strip(), 60) for x in profile["interests"]]
            brain.put("_system", "discovery_profile", profile)
            return self.send_json(200, {"message": "Discovery criteria saved. The next search will use these settings."})
        if path == "/api/model-key":
            now = time.time()
            if now - s.get("model_key_window", 0) >= 3600:
                s["model_key_window"], s["model_key_count"] = now, 0
            if s.get("model_key_count", 0) >= 5:
                data["api_key"] = None
                return self.send_json(429, {"error": "Model-key setup limit reached. Try again later."}, retry_after=3600)
            s["model_key_count"] = s.get("model_key_count", 0) + 1
            candidate = data.get("api_key")
            if not isinstance(candidate, str) or not 20 <= len(candidate) <= 4096:
                data["api_key"] = None
                return self.send_json(400, {"error": "Enter a valid model API key."})
            try:
                configured = llm.configure_key(candidate)
            except (ValueError, RuntimeError):
                return self.send_json(400, {"error": "The key was not accepted or no supported model is available. Check the provider key and permissions."})
            finally:
                candidate = None
                data["api_key"] = None
            return self.send_json(200, {"message": "AI model key verified and encrypted on the server.", "provider": configured["provider"], "model": configured["model"]})
        if path == "/api/model-key/remove":
            vault.clear_model_key()
            return self.send_json(200, {"message": "Model key removed from the encrypted vault."})
        hid = data.get("hid")
        if path not in ("/api/action", "/auth/logout") and not safe_hid(hid):
            return self.send_json(400, {"error": "Invalid project id"})
        if path == "/api/chat":
            msg = data.get("message")
            if not isinstance(msg, str) or not msg.strip() or len(msg) > 3000:
                return self.send_json(
                    400, {"error": "Message must be 1–3000 characters"}
                )
            if not brain.approved(
                hid, "register", brain.approval_artifact(hid, "register")
            ):
                return self.send_json(
                    403, {"error": "Approve registration review first"}
                )
            units = 2 if not brain.get(hid, "brief") else 1
            if not consume_ai_budget(s, units):
                return self.send_json(
                    429, {"error": "AI action budget reached for this hour"}
                )
            if not brain.get(hid, "brief"):
                agents.research(brain, hid)
            old_idea = brain.get(hid, "idea")
            reply = agents.coach(brain, hid, msg.strip())
            if brain.get(hid, "idea") != old_idea:
                brain.put(hid, "qa", None)
                brain.put(hid, "package", None)
                brain.put(hid, "security_review", None)
                brain.put(hid, "ui_test_plan", None)
            return self.send_json(200, {"reply": reply})
        if path == "/api/approve":
            gate = data.get("gate")
            expected = f"APPROVE {str(gate).upper()} {hid}"
            if gate not in (
                "register",
                "idea",
                "submit",
            ) or not hmac.compare_digest(str(data.get("phrase", "")), expected):
                return self.send_json(
                    400, {"error": "Approval confirmation did not match"}
                )
            if gate == "register":
                artifact = brain.approval_artifact(hid, "register")
                if not artifact:
                    return self.send_json(404, {"error": "Project not found"})
            elif gate == "idea":
                artifact = brain.approval_artifact(hid, "idea")
                if not brain.get(hid, "idea") or not brain.approved(
                    hid, "register", brain.approval_artifact(hid, "register")
                ):
                    return self.send_json(
                        403, {"error": "Registration review and an idea are required"}
                    )
            else:
                folder = os.path.join(os.environ.get("WORKSPACE", "workspace"), hid)
                report = brain.get(hid, "qa")
                if (
                    not brain.approved(
                        hid, "register", brain.approval_artifact(hid, "register")
                    )
                    or not brain.approved(
                        hid, "idea", brain.approval_artifact(hid, "idea")
                    )
                ):
                    return self.send_json(
                        403, {"error": "All earlier approval gates must be current"}
                    )
                if (
                    not report
                    or report.get("fails")
                    or report.get("cleanup_warning")
                    or report.get("code_digest") != agents.digest(agents.read_files(folder))
                    or not brain.get(hid, "package")
                    or brain.get(hid, "package").get("code_digest")
                    != agents.digest(agents.read_files(folder))
                ):
                    return self.send_json(
                        403,
                        {
                            "error": "Current code must pass QA and have a submission package"
                        },
                    )
                artifact = agents.submit_artifact(brain, hid, folder)
            brain.approve(hid, gate, artifact)
            return self.send_json(
                200,
                {
                    "message": "Approval recorded. External registration/submission remains manual."
                },
            )
        if path == "/api/action":
            cmd = data.get("cmd")
            if cmd == "discover":
                if not consume_ai_budget(s, 2):
                    return self.send_json(429, {"error": "AI action budget reached for this hour"})
                run_id = agent_orchestrator.start_discovery()
                return self.send_json(202, {"message": "Discovery agent queued. It runs in the background every three hours after setup.", "run_id": run_id})
            if cmd == "sprite-status":
                try:
                    client = sprites_runtime.SpritesClient()
                    template_name = os.environ.get("SPRITES_TESTER_TEMPLATE", "hw-playwright-template")
                    builder_name = os.environ.get("SPRITES_BUILDER_SPRITE", "mcp-flyhack-docker-verify")
                    checkpoint_id = os.environ.get("SPRITES_TESTER_CHECKPOINT", "")
                    shared_token = os.environ.get("SPRITES_WORKER_SHARED_TOKEN", "")
                    template = client.get_sprite(template_name)
                    builder = client.get_sprite(builder_name)
                    services = client.list_services(template_name)
                    checkpoints = client.list_checkpoints(template_name)
                    grants = client.list_service_grants()
                    tester_policy = client.get_network_policy(template_name).get("rules", [])
                    builder_policy = client.get_network_policy(builder_name).get("rules", [])
                    grant = next((g for g in grants if g.get("id") == "hw-builder-to-tester"), None)
                    service = services.get("test-runner", {}) if isinstance(services, dict) else {}
                    service_endpoint = service.get("endpoint") or {}
                    problems = []
                    if (template.get("config") or {}).get("image_url") != sprites_runtime.PLAYWRIGHT_IMAGE:
                        problems.append("Playwright image mismatch")
                    if "hw-tester" not in (template.get("labels") or []):
                        problems.append("Tester label missing")
                    if (template.get("config") or {}).get("ephemeral_disk"):
                        problems.append("Template must use durable storage before forking")
                    if service_endpoint.get("port") != 8090:
                        problems.append("Private test-runner service missing")
                    if not checkpoint_id or not any(x.get("id") == checkpoint_id for x in checkpoints):
                        problems.append("Checkpoint missing or stale")
                    if "hw-builder" not in (builder.get("labels") or []):
                        problems.append("Builder label missing")
                    if not grant or (
                        grant.get("service_name") != "test-runner"
                        or grant.get("source") != {"labels_all": ["hw-builder"]}
                        or grant.get("target") != {"labels_all": ["hw-tester"]}
                    ):
                        problems.append("Builder-to-Tester service grant missing or mis-scoped")
                    if len(shared_token) < 32:
                        problems.append("Worker authentication token missing")
                    if not any(r.get("action") == "deny" and r.get("domain") == "*" for r in tester_policy):
                        problems.append("Tester egress policy is not deny-all")
                    if not any(
                        r.get("action") == "allow"
                        and r.get("domain") == "*.sprite.internal"
                        and r.get("methods") == ["POST"]
                        and r.get("paths") == ["/run"]
                        for r in builder_policy
                    ):
                        problems.append("Builder egress policy is not restricted to private test POST")
                    return self.send_json(
                        200 if not problems else 503,
                        {"message": "Sprites 2 ready." if not problems else "Sprites 2 setup incomplete: " + "; ".join(problems)},
                    )
                except (sprites_runtime.SpritesError, ValueError):
                    return self.send_json(
                        503,
                        {"error": "Sprites API is not configured or is unavailable. No local QA fallback was run."},
                    )
            info = brain.get(hid, "info")
            if not info or not brain.approved(
                hid, "register", brain.approval_artifact(hid, "register")
            ):
                return self.send_json(
                    403, {"error": "Approve registration review first"}
                )
            return self.send_json(400, {"error": "Unsupported action"})
        return self.send_json(404, {"error": "Not found"})


class LimitedWebServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64

    def __init__(self, address, handler):
        self.slots = threading.BoundedSemaphore(32)
        super().__init__(address, handler)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            try:
                request.sendall(
                    b"HTTP/1.1 503 Service Unavailable\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"
                )
            finally:
                request.close()
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


def serve():
    agent_orchestrator.start()
    server = LimitedWebServer((HOST, PORT), Handler)
    print(f"Hackathon Win console listening on port {PORT}", flush=True)
    try:
        server.serve_forever()
    finally:
        agent_orchestrator.stop()
        server.server_close()


if __name__ == "__main__":
    serve()