"""Authenticated, human-gated web console. No API keys are ever returned to the browser."""

import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import socket
import stat
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import agents
import broker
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
preview_lock = threading.RLock()
gateway_servers = {}
RUNNER_SOCKET = os.environ.get("RUNNER_SOCKET", "/run/hw-runner.sock")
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
</style></head><body><div id="wordfield" class="wordfield" aria-hidden="true"></div><header class="topbar"><div class="top-left"><button class="icon-btn" id="drawerToggle" aria-label="Open sidebar" aria-expanded="false"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><rect x="3.5" y="4" width="17" height="16" rx="2"/><path d="M9 4v16"/></svg></button><div class="brand"><b>HACKATHON</b> / WIN</div></div><div class="top-right"><div class="top-actions"><button class="icon-btn" id="themeToggle" aria-label="Switch theme"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.42 1.42m11.3 11.3 1.42 1.42M2 12h2m16 0h2M4.93 19.07l1.42-1.42m11.3-11.3 1.42-1.42"/></svg></button><button class="icon-btn" id="moonToggle" aria-label="Toggle dark mode"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M20.2 15.1A8.3 8.3 0 0 1 8.9 3.8 8.5 8.5 0 1 0 20.2 15.1Z"/></svg></button></div><button class="btn secondary" id="logout" data-action="logout" hidden>Sign out</button></div></header><div class="drawer-scrim" id="drawerScrim"></div><aside class="drawer" id="drawer" aria-label="Navigation"><h2>Hackathon Win</h2><p>Your agent workspace. Choose an area to continue.</p><button class="btn secondary" data-scroll="agent-stage">Six agents</button><button class="btn secondary" data-scroll="workspace-content">Workspace</button><div class="drawer-foot">Owner workspace · human approvals required</div></aside><main class="wrap"><section id="login" class="login-panel"><div class="eyebrow">Cloudflare-verified access</div><h2>Owner sign-in</h2><form id="loginForm"><div id="turnstile-box" aria-label="Cloudflare security verification"></div><p id="turnstile-status" class="muted small" role="status">Complete Cloudflare verification to unlock sign-in.</p><label class="small muted" for="password">Application access password</label><input id="password" type="password" autocomplete="current-password" minlength="24" required disabled><label class="hidden" for="website">Leave blank</label><input class="hidden" id="website" name="website" type="text" tabindex="-1" autocomplete="off"><button class="btn" id="loginSubmit" type="submit" disabled>Continue to agents</button></form><div id="loginError" class="notice hidden"></div><p class="muted small">Owner-only access is enabled. Separate user accounts and tenant isolation are not enabled yet.</p></section><section id="app" class="hidden"><section class="agent-stage" id="agent-stage"><div id="agentToast" class="agent-toast hidden" role="status">!! Set up your agents as champions!</div><div class="agent-grid" aria-label="Six agents"><button class="agent-card" data-agent="Discovery"><span class="agent-icon" style="background:#eaf1ff;color:#6288d6">⌕</span><span class="agent-copy"><span class="agent-name">Discovery</span><span class="agent-meta">Find eligible hackathons</span></span><span class="agent-number">Agent 01</span></button><button class="agent-card" data-agent="Idea Conceiver"><span class="agent-icon" style="background:#f4eaff;color:#a36cc5">✦</span><span class="agent-copy"><span class="agent-name">Idea Conceiver</span><span class="agent-meta">Shape and challenge the idea</span></span><span class="agent-number">Agent 02</span></button><button class="agent-card" data-agent="Builder Agent"><span class="agent-icon" style="background:#fff0df;color:#d5964b">⚒</span><span class="agent-copy"><span class="agent-name">Builder Agent</span><span class="agent-meta">Build the approved concept</span></span><span class="agent-number">Agent 03</span></button><button class="agent-card" data-agent="Security Check"><span class="agent-icon" style="background:#ffecef;color:#d87587">♢</span><span class="agent-copy"><span class="agent-name">Security Check</span><span class="agent-meta">Review risks and evidence</span></span><span class="agent-number">Agent 04</span></button><button class="agent-card" data-agent="UI &amp; Tests"><span class="agent-icon" style="background:#eeedff;color:#8278d1">♧</span><span class="agent-copy"><span class="agent-name">UI &amp; Tests</span><span class="agent-meta">Verify journeys and layouts</span></span><span class="agent-number">Agent 05</span></button><button class="agent-card" data-agent="Submission"><span class="agent-icon" style="background:#e8f7ef;color:#5aaf83">↗</span><span class="agent-copy"><span class="agent-name">Submission</span><span class="agent-meta">Prepare delivery evidence</span></span><span class="agent-number">Agent 06</span></button></div><div id="agentDetail" class="agent-detail">Select an agent to inspect its role and setup status.</div></section><section class="workspace-content" id="workspace-content"><div class="panel hero"><div class="eyebrow">Agentic hackathon workflow</div><h1>Build with evidence.<br>Submit with control.</h1><p class="muted">Three explicit human approval gates. Agents can research and prepare; they cannot register, publish, or submit on your behalf.</p><div class="actions"><button class="btn" data-action="discover">Discover hackathons</button><button class="btn secondary" data-action="refresh">Refresh projects</button></div><div id="notice" class="notice hidden"></div></div><div class="grid"><section class="panel"><h2>Owner project state</h2><p class="muted small">Owner-only persisted hackathons, approvals and agent outputs.</p><div id="projects"></div></section><section class="panel"><h2>Owner-connected providers</h2><p class="muted small">Only connection status is shown. Secret values remain server-side.</p><div id="providers"></div><div class="item"><label for="provider">Connect provider</label><select id="provider"><option value="anthropic">Anthropic</option><option value="openai">OpenAI</option><option value="resend">Resend</option><option value="stripe">Stripe test mode</option><option value="supabase">Supabase</option></select><input id="supabaseUrl" type="url" placeholder="https://PROJECTREF.supabase.co" autocomplete="off" class="hidden"><input id="providerKey" type="password" placeholder="Paste provider key" autocomplete="off" spellcheck="false"><button class="btn secondary" data-action="connect">Encrypt and save key</button><p class="muted small">Key is sent over HTTPS, encrypted server-side, never returned to this page, and cleared from the input after the request.</p></div></section></div><section class="panel"><h2>Selected hackathon</h2><p id="selectedHint" class="muted">Choose a project from the left.</p><div id="detail" class="hidden"><div id="projectMeta"></div><div class="gate"><b>Gate 1 · Registration</b><p class="muted small">Review official rules and register on the host website yourself. Approval records your decision; it does not submit a registration.</p><button class="btn secondary" data-approve="register">Approve registration review</button></div><hr class="separator"><b>Idea coach</b><div id="chatlog" class="muted small"></div><textarea id="message" placeholder="Describe or refine your idea."></textarea><button class="btn" data-action="chat">Send to idea coach</button><div class="gate gate-gap"><b>Gate 2 · Idea</b><p class="muted small">Approve the current idea after reviewing the coach's critique.</p><button class="btn secondary" data-approve="idea">Approve idea</button></div><hr class="separator"><b>API requirement review</b><p class="muted small">The agent proposes minimal provider access. You must inspect each method and path.</p><button class="btn secondary" data-action="needs">Analyse API needs</button><div id="needs"></div><button class="btn secondary" data-approve="access">Approve proposed API access</button><div class="gate gate-small"><b>Build and quality checks</b><p class="muted small">The Tester uses a private Sprites 2 Playwright service, a fresh ephemeral fork, and returns screenshots plus test evidence. Code generation is not execution approval.</p><div class="actions"><button class="btn secondary" data-action="sprite-status">Check Sprites setup</button><button class="btn secondary" data-action="build">Build project</button><button class="btn secondary" data-action="run">Start isolated test run</button><button class="btn secondary" data-action="stop">Stop test run</button><button class="btn secondary" data-action="qa">Run QA</button><button class="btn secondary" data-action="package">Prepare submission pack</button><p id="previewStatus" class="muted small">Local preview stopped; remote QA not run.</p><div id="evidence" class="small"></div></div></div><div class="gate gate-small"><b>Gate 3 · Submission</b><p class="muted small">Final package approval only. You submit manually on the hackathon site.</p><button class="btn danger" data-approve="submit">Approve submission package</button></div></div></section></section></main><script>
let csrf='',active='',turnstileToken='',loginRenderedAt=Date.now();


window.turnstileSolved=t=>{turnstileToken=t};window.turnstileExpired=()=>{turnstileToken=''};
const tsScript=document.createElement('script');tsScript.src='https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';tsScript.async=true;tsScript.defer=true;tsScript.onload=()=>{if(!window.turnstile){$('password').disabled=true;$('loginSubmit').disabled=true;$('turnstile-status').textContent='Cloudflare verification could not load. Check your connection or site configuration.';return}try{window.turnstile.render('turnstile-box',{sitekey:'__TURNSTILE_SITE_KEY__',action:'login',appearance:'always',size:'normal',callback:t=>{turnstileToken=t;$('password').disabled=false;$('loginSubmit').disabled=false;$('turnstile-status').textContent='Cloudflare verification complete. Enter your application password.'},'expired-callback':()=>{turnstileToken='';$('password').disabled=true;$('loginSubmit').disabled=true;$('turnstile-status').textContent='Verification expired. Complete it again.'},'error-callback':()=>{turnstileToken='';$('password').disabled=true;$('loginSubmit').disabled=true;$('turnstile-status').textContent='Cloudflare verification failed to load. Refresh and try again.'}})}catch(e){$('password').disabled=true;$('loginSubmit').disabled=true;$('turnstile-status').textContent='Cloudflare verification could not start. Refresh and try again.'}};tsScript.onerror=()=>{$('password').disabled=true;$('loginSubmit').disabled=true;$('turnstile-status').textContent='Cloudflare could not be reached. Check your connection and refresh.'};document.head.append(tsScript);
const $=id=>document.getElementById(id);function buildWordfield(){const root=$('wordfield');if(!root)return;const rows=17,cols=34,words=['DISCOVER','INNOVATE','BUILD','CODE','PLAN','DEVELOP','TEST','FLOW','CREATE','LAUNCH','BRAIN','SEARCH','SECURE','DESIGN','SOLVE','PROCESS'];const tones=[['#dce8f1','#eef4f8'],['#d8ece5','#eef7f3'],['#eadff0','#f7f0fa'],['#f0dfd5','#fbf3ee']];const cells=Array.from({length:rows*cols},(_,i)=>({ch:'ABCDEFGHIJKLMNOPQRSTUVWXYZ'[(i*17+Math.floor(i/cols)*7+11)%26],word:false,tone:0}));let row=2;for(let w=0;w<words.length;w++){const word=words[w],col=(w*7+3)%(cols-word.length-1),r=(row+w*3)%rows;for(let k=0;k<word.length;k++){const cell=cells[r*cols+col+k];cell.ch=word[k];cell.word=true;cell.tone=w%tones.length}}root.innerHTML='';cells.forEach(cell=>{const el=document.createElement('span');el.className='letter'+(cell.word?' word':'');el.textContent=cell.ch;if(cell.word){el.style.setProperty('--tone',tones[cell.tone][0]);el.style.setProperty('--fill',tones[cell.tone][1])}root.append(el)})}
let toastTimer=0;function showAgentToast(){const el=$('agentToast');el.classList.remove('hidden','dismiss');clearTimeout(toastTimer);toastTimer=setTimeout(()=>{el.classList.add('dismiss');setTimeout(()=>el.classList.add('hidden'),320)},5000)}
function toggleDrawer(open){const d=$('drawer'),s=$('drawerScrim'),b=$('drawerToggle');d.classList.toggle('open',open);s.classList.toggle('open',open);b.setAttribute('aria-expanded',String(open))}
function setTheme(dark){document.documentElement.classList.toggle('dark',dark)}
$('drawerToggle').addEventListener('click',()=>toggleDrawer(!$('drawer').classList.contains('open')));$('drawerScrim').addEventListener('click',()=>toggleDrawer(false));document.querySelectorAll('[data-scroll]').forEach(b=>b.addEventListener('click',()=>{toggleDrawer(false);$(b.dataset.scroll).scrollIntoView({behavior:'smooth'})}));$('themeToggle').addEventListener('click',()=>setTheme(!document.documentElement.classList.contains('dark')));$('moonToggle').addEventListener('click',()=>setTheme(!document.documentElement.classList.contains('dark')));document.querySelectorAll('[data-agent]').forEach(b=>b.addEventListener('click',()=>{$('agentDetail').textContent=b.dataset.agent+' · Setup is pending until the required provider and permissions are connected.'}));buildWordfield();
async function api(path,body){const r=await fetch(path,{method:body?'POST':'GET',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:body?JSON.stringify(body):undefined,credentials:'same-origin'});let j={};try{j=await r.json()}catch{}if(r.status===401&&path!=='/auth/login'){showLogin();throw Error('Session expired')}if(!r.ok)throw Error(j.error||'Request failed');return j}
function note(s){$('notice').textContent=s;$('notice').classList.remove('hidden')}
function showLogin(){$('login').classList.remove('hidden');$('app').classList.add('hidden');$('logout').hidden=true;$('wordfield').classList.remove('faded')}
function showApp(c){csrf=c;$('login').classList.add('hidden');$('app').classList.remove('hidden');$('logout').hidden=false;$('wordfield').classList.add('faded');showAgentToast();refresh()}
$('loginForm').onsubmit=async e=>{e.preventDefault();try{if(!turnstileToken)throw Error('Complete Cloudflare verification first.');const j=await api('/auth/login',{password:$('password').value,turnstile_token:turnstileToken,elapsed_ms:Date.now()-loginRenderedAt,website:$('website').value});turnstileToken='';if(window.turnstile)window.turnstile.reset();$('password').value='';$('loginError').classList.add('hidden');showApp(j.csrf)}catch(x){turnstileToken='';$('password').disabled=true;$('loginSubmit').disabled=true;if(window.turnstile)window.turnstile.reset();$('turnstile-status').textContent='Complete Cloudflare verification to try again.';$('password').value='';$('loginError').textContent=x.message;$('loginError').classList.remove('hidden')}};
async function logout(){try{await api('/auth/logout',{})}finally{csrf='';showLogin()}}
async function refresh(){try{const j=await api('/api/state');$('projects').innerHTML='';j.projects.forEach(p=>{const b=document.createElement('button');b.className='btn secondary project-button';b.textContent=p.name+' · '+p.id;b.onclick=()=>select(p.id);$('projects').append(b)});$('providers').innerHTML=j.providers.map(p=>'<div class="item">'+p.name+' <span class="pill">'+(p.connected?'CONNECTED':'NOT CONNECTED')+'</span></div>').join('');if(active)await select(active)}catch(e){note(e.message)}}
async function select(id){active=id;const j=await api('/api/project/'+id);$('detail').classList.remove('hidden');$('selectedHint').textContent='';$('projectMeta').innerHTML='<h2>'+esc(j.info.name)+'</h2><p class="muted small">'+esc(j.info.deadline||'Deadline unverified')+' · '+esc(j.info.eligible||'unverified')+'</p><p><a target="_blank" rel="noopener noreferrer" href="'+esc(j.info.url)+'">Open official hackathon page</a></p><p class="muted small">Idea: '+esc(j.idea||'Not recorded yet')+'</p>';const c=j.chat||[];$('chatlog').textContent=c.map(x=>(x.student?'You: '+x.student:'Coach: '+x.coach)).join('\n');$('previewStatus').textContent='Local preview: '+(j.preview||'stopped')+' · remote QA: '+(j.qa?(j.qa.fails&&j.qa.fails.length?'failed':'passed'):'not run');$('evidence').textContent='';if(j.qa&&j.qa.evidence_sha256){const a=document.createElement('a');a.href='/api/evidence/'+encodeURIComponent(id);a.textContent='Download verified Playwright screenshots';a.rel='noopener';$('evidence').append(a)}$('needs').textContent=(j.brief?'Host research: '+JSON.stringify(j.brief,null,2)+'\n\n':'')+(j.needs?'Proposed API access: '+JSON.stringify(j.needs,null,2):'No API access plan proposed.')}
function esc(s){return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
async function act(cmd){if(!active&&cmd!=='discover'&&cmd!=='sprite-status')return note('Select a hackathon first.');try{note('Working…');const j=await api('/api/action',{cmd,hid:active});note(j.message||'Completed.');await refresh()}catch(e){note(e.message)}}
async function chat(){if(!active)return;try{const j=await api('/api/chat',{hid:active,message:$('message').value});$('message').value='';note(j.reply);await select(active)}catch(e){note(e.message)}}
$('provider').addEventListener('change',()=>{$('supabaseUrl').classList.toggle('hidden',$('provider').value!=='supabase')});
async function connectProvider(){const provider=$('provider').value;const key=$('providerKey').value;const host=provider==='supabase'?$('supabaseUrl').value:'';if(!key)return note('Enter the provider key first.');try{const j=await api('/api/provider/connect',{provider,key,host});note(j.message);await refresh()}catch(e){note(e.message)}finally{$('providerKey').value=''}}
document.addEventListener('click',e=>{const a=e.target.closest('[data-action]');if(a){const k=a.dataset.action;if(k==='logout')logout();else if(k==='refresh')refresh();else if(k==='chat')chat();else if(k==='connect')connectProvider();else act(k);return}const g=e.target.closest('[data-approve]');if(g)approve(g.dataset.approve)});
async function approve(gate){if(!active)return;const phrase=prompt('This records a human approval. Type APPROVE '+gate.toUpperCase()+' '+active+' to confirm.');if(phrase!=='APPROVE '+gate.toUpperCase()+' '+active)return note('Approval cancelled.');try{const j=await api('/api/approve',{hid:active,gate,phrase});note(j.message);await select(active)}catch(e){note(e.message)}}
(async()=>{try{const j=await api('/auth/status');if(j.authenticated)showApp(j.csrf);else showLogin()}catch{showLogin()}})();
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


def runner_call(action, hid, token=None):
    request = {"action": action, "hid": hid}
    if token is not None:
        request["token"] = token
    payload = json.dumps(request).encode() + b"\n"
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(15)
        client.connect(RUNNER_SOCKET)
        client.sendall(payload)
        response = b""
        while not response.endswith(b"\n") and len(response) <= 4096:
            chunk = client.recv(4096)
            if not chunk:
                break
            response += chunk
    if len(response) > 4096 or not response:
        raise RuntimeError("Isolated runner returned an invalid response")
    result = json.loads(response)
    if not result.get("ok"):
        raise RuntimeError(result.get("error", "Isolated runner rejected the request"))
    return result


def preview_status(hid):
    try:
        status = runner_call("status", hid)["status"]
    except (OSError, RuntimeError, ValueError, json.JSONDecodeError):
        status = "unknown"
    if status != "running":
        with preview_lock:
            server = gateway_servers.pop(hid, None)
        if server:
            server.shutdown()
            server.server_close()
    return status


def stop_preview(hid):
    try:
        runner_call("stop", hid)
    except (OSError, RuntimeError, ValueError, json.JSONDecodeError):
        pass
    with preview_lock:
        server = gateway_servers.pop(hid, None)
    if server:
        server.shutdown()
        server.server_close()
    return True


def stop_all_previews():
    with preview_lock:
        active = list(gateway_servers)
    for hid in active:
        stop_preview(hid)


def start_preview(hid, needs):
    folder = os.path.join(os.environ.get("WORKSPACE", "workspace"), hid)
    app_file = os.path.join(folder, "app.py")
    if os.path.islink(app_file) or not os.path.isfile(app_file):
        raise ValueError("Generated project must contain a regular app.py entry point")
    if preview_status(hid) == "running":
        raise ValueError("Test run is already running")
    token, server = broker.start(needs)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        result = runner_call("start", hid, token)
    except (OSError, RuntimeError, ValueError, json.JSONDecodeError):
        server.shutdown()
        server.server_close()
        raise RuntimeError(
            "Isolated runner could not start the generated app"
        ) from None
    with preview_lock:
        gateway_servers[hid] = server
    return result["pid"]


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
            connected = vault.load()
            return self.send_json(
                200,
                {
                    "projects": projects,
                    "providers": [
                        {"name": n, "connected": n in connected} for n in vault.CATALOG
                    ],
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
                    "needs": brain.get(hid, "needs"),
                    "brief": brain.get(hid, "brief"),
                    "preview": preview_status(hid),
                    "qa": brain.get(hid, "qa"),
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
        if path == "/api/provider/connect":
            now = time.time()
            if now - s.get("provider_window", 0) >= 3600:
                s["provider_window"], s["provider_count"] = now, 0
            if s.get("provider_count", 0) >= 5:
                return self.send_json(
                    429, {"error": "Provider connection limit reached for this hour"}
                )
            provider, key, host = (
                data.get("provider"),
                data.get("key"),
                data.get("host"),
            )
            if (
                provider not in vault.CATALOG
                or not isinstance(key, str)
                or not key
                or len(key) > 4096
            ):
                return self.send_json(400, {"error": "Invalid provider details"})
            try:
                vault.connect(provider, key, host)
            except (ValueError, RuntimeError):
                return self.send_json(
                    400, {"error": "Provider key or project URL was rejected"}
                )
            s["provider_count"] = s.get("provider_count", 0) + 1
            return self.send_json(
                200,
                {
                    "message": provider
                    + " key encrypted and stored. Secret value was not returned."
                },
            )
        if path == "/auth/logout":
            raw = self.headers.get("Cookie", "")
            for part in raw.split(";"):
                if part.strip().startswith("__Host-hw_session="):
                    cookie_value = part.strip()[18:].split(".", 1)[0]
                    with lock:
                        sessions.pop(cookie_value, None)
            stop_all_previews()
            return self.send_json(200, {"ok": True}, clear=True)
        hid = data.get("hid")
        if path not in (
            "/api/action",
            "/api/provider/connect",
            "/auth/logout",
        ) and not safe_hid(hid):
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
                stop_preview(hid)
            return self.send_json(200, {"reply": reply})
        if path == "/api/approve":
            gate = data.get("gate")
            expected = f"APPROVE {str(gate).upper()} {hid}"
            if gate not in (
                "register",
                "idea",
                "access",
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
            elif gate == "access":
                artifact = brain.approval_artifact(hid, "access")
                if brain.get(hid, "needs") is None or not brain.approved(
                    hid, "idea", brain.approval_artifact(hid, "idea")
                ):
                    return self.send_json(
                        403,
                        {"error": "API requirements and an approved idea are required"},
                    )
            else:
                needs = brain.get(hid, "needs")
                folder = os.path.join(os.environ.get("WORKSPACE", "workspace"), hid)
                report = brain.get(hid, "qa")
                if (
                    not brain.approved(
                        hid, "register", brain.approval_artifact(hid, "register")
                    )
                    or not brain.approved(
                        hid, "idea", brain.approval_artifact(hid, "idea")
                    )
                    or needs is None
                    or not brain.approved(
                        hid, "access", brain.approval_artifact(hid, "access")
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
                    return self.send_json(
                        429, {"error": "AI action budget reached for this hour"}
                    )
                new = agents.discover(brain)
                return self.send_json(
                    200,
                    {"message": "Discovery complete. New records: " + ", ".join(new)},
                )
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
            if cmd == "needs":
                if not brain.approved(
                    hid, "idea", brain.approval_artifact(hid, "idea")
                ):
                    return self.send_json(403, {"error": "Approve the idea first"})
                if not consume_ai_budget(s, 1):
                    return self.send_json(
                        429, {"error": "AI action budget reached for this hour"}
                    )
                needs = agents.requirements(brain, hid)
                return self.send_json(200, {"message": json.dumps(needs, indent=2)})
            if cmd == "stop":
                stop_preview(hid)
                return self.send_json(200, {"message": "Test run stopped."})
            if cmd == "run":
                needs = brain.get(hid, "needs")
                if not brain.approved(
                    hid, "idea", brain.approval_artifact(hid, "idea")
                ):
                    return self.send_json(403, {"error": "Approve the idea first"})
                if needs is None or not brain.approved(
                    hid, "access", brain.approval_artifact(hid, "access")
                ):
                    return self.send_json(
                        403, {"error": "Approve the exact API requirements first"}
                    )
                missing = [
                    n["provider"] for n in needs if n["provider"] not in vault.load()
                ]
                if missing:
                    return self.send_json(
                        403,
                        {
                            "error": "Connect required providers first: "
                            + ", ".join(missing)
                        },
                    )
                try:
                    pid = start_preview(hid, needs)
                except (ValueError, RuntimeError) as exc:
                    return self.send_json(400, {"error": str(exc)})
                return self.send_json(
                    200,
                    {
                        "message": "Isolated test process started as nobody (PID "
                        + str(pid)
                        + "). Secrets are not inherited."
                    },
                )
            if cmd == "build":
                if preview_status(hid) == "running":
                    return self.send_json(
                        409,
                        {
                            "error": "Stop the current test run before changing project files"
                        },
                    )
                if not brain.approved(
                    hid, "idea", brain.approval_artifact(hid, "idea")
                ):
                    return self.send_json(403, {"error": "Approve the idea first"})
                needs = brain.get(hid, "needs")
                if needs is None or not brain.approved(
                    hid, "access", brain.approval_artifact(hid, "access")
                ):
                    return self.send_json(
                        403,
                        {
                            "error": "Review and approve API needs through the CLI before building"
                        },
                    )
                missing = [
                    n["provider"] for n in needs if n["provider"] not in vault.load()
                ]
                if missing:
                    return self.send_json(
                        403,
                        {
                            "error": "Connect required providers through CLI: "
                            + ", ".join(missing)
                        },
                    )
                if not consume_ai_budget(s, 6):
                    return self.send_json(
                        429, {"error": "AI action budget reached for this hour"}
                    )
                agents.build(
                    brain,
                    hid,
                    os.path.join(os.environ.get("WORKSPACE", "workspace"), hid),
                )
                return self.send_json(
                    200,
                    {
                        "message": "Code generated. It has NOT been executed; inspect it before running."
                    },
                )
            if cmd == "qa":
                if not brain.approved(
                    hid, "idea", brain.approval_artifact(hid, "idea")
                ) or not brain.approved(
                    hid, "access", brain.approval_artifact(hid, "access")
                ):
                    return self.send_json(
                        403, {"error": "Approve the current idea and exact API requirements before QA"}
                    )
                folder = os.path.join(os.environ.get("WORKSPACE", "workspace"), hid)
                if not os.path.isfile(os.path.join(folder, "app.py")):
                    return self.send_json(409, {"error": "Build the project before running the remote Tester"})
                if not all((
                    os.environ.get("SPRITES_TESTER_TEMPLATE"),
                    os.environ.get("SPRITES_TESTER_CHECKPOINT"),
                    os.environ.get("SPRITES_BUILDER_SPRITE"),
                )):
                    return self.send_json(
                        503,
                        {"error": "Sprites 2 Tester is not provisioned. Remote QA is blocked; no local fallback will be reported as a pass."},
                    )
                try:
                    report = sprites_runtime.run_remote_qa(
                        agents.read_files(folder),
                        os.environ["SPRITES_TESTER_TEMPLATE"],
                        os.environ["SPRITES_TESTER_CHECKPOINT"],
                        os.path.join(folder, "evidence"),
                    )
                except (sprites_runtime.SpritesError, ValueError, OSError):
                    return self.send_json(
                        503,
                        {"error": "The isolated Sprites Tester could not complete. No QA pass was recorded; inspect Sprites service state and retry."},
                    )
                report["code_digest"] = agents.digest(agents.read_files(folder))
                brain.put(hid, "qa", report)
                return self.send_json(
                    200,
                    {
                        "message": "Remote Playwright QA complete: "
                        + str(len(report["fails"]))
                        + " failures. "
                        + json.dumps(report, indent=2)
                    },
                )
            if cmd == "package":
                report = brain.get(hid, "qa")
                folder = os.path.join(os.environ.get("WORKSPACE", "workspace"), hid)
                if (
                    not report
                    or report.get("fails")
                    or report.get("cleanup_warning")
                    or report.get("code_digest") != agents.digest(agents.read_files(folder))
                ):
                    return self.send_json(
                        403,
                        {
                            "error": "Run passing QA against the current code before packaging"
                        },
                    )
                if not brain.approved(
                    hid, "idea", brain.approval_artifact(hid, "idea")
                ):
                    return self.send_json(403, {"error": "Approve the idea first"})
                if not consume_ai_budget(s, 1):
                    return self.send_json(
                        429, {"error": "AI action budget reached for this hour"}
                    )
                agents.package(
                    brain,
                    hid,
                    os.path.join(os.environ.get("WORKSPACE", "workspace"), hid),
                )
                return self.send_json(
                    200, {"message": "Submission materials prepared for review."}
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
    server = LimitedWebServer((HOST, PORT), Handler)
    print(f"Hackathon Win console listening on port {PORT}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    serve()