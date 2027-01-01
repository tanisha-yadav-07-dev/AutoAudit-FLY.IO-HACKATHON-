"""Authenticated, human-gated web console. No API keys are ever returned to the browser."""

import hashlib
import hmac
import html
import json
import os
import secrets
import socket
import sqlite3
import stat
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import agents
import broker
import google_auth
import public
import scheduler
import sprites_runtime
import turnstile
import vault
from brain import Brain

HOST = os.environ.get("HW_BIND", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8080"))
ALLOWED_HOSTS = {
    x.strip().lower()
    for x in os.environ.get("HW_ALLOWED_HOSTS", "").split(",")
    if x.strip()
}
AUTH_READY, AUTH_MISSING = google_auth.configuration()
REDIRECT_HOST = urlparse(os.environ.get("GOOGLE_REDIRECT_URI", "")).hostname or ""
CONFIGURED = AUTH_READY and bool(ALLOWED_HOSTS) and REDIRECT_HOST.lower() in ALLOWED_HOSTS
TURNSTILE_SITE_KEY = os.environ.get("HW_TURNSTILE_SITE_KEY", "").strip()
TURNSTILE_READY = bool(TURNSTILE_SITE_KEY and os.environ.get("HW_TURNSTILE_SECRET_KEY", "").strip())
if not CONFIGURED:
    missing = list(AUTH_MISSING)
    if not ALLOWED_HOSTS:
        missing.append("HW_ALLOWED_HOSTS")
    if REDIRECT_HOST and REDIRECT_HOST.lower() not in ALLOWED_HOSTS:
        missing.append("GOOGLE_REDIRECT_URI host must be in HW_ALLOWED_HOSTS")
    print(
        "GOOGLE OIDC CONFIGURATION REQUIRED: " + ", ".join(missing)
        + ". Private routes remain fail-closed.",
        flush=True,
    )

brain = Brain(os.environ.get("BRAIN_PATH", "brain.db"))
discovery_scheduler = None
sessions = {}  # Ephemeral per-process rate counters; not the authentication authority.
lock = threading.RLock()
signup_lock = threading.Lock()
signup_attempts = {}
preview_lock = threading.RLock()
gateway_servers = {}
RUNNER_SOCKET = os.environ.get("RUNNER_SOCKET", "/run/hw-runner.sock")
TTL = google_auth.SESSION_TTL
MAX_BODY = 16_384
AI_BUDGET_PER_HOUR = 24


def allow_signup(ip):
    now = time.monotonic()
    with signup_lock:
        if len(signup_attempts) > 2048:
            for key, hits in list(signup_attempts.items()):
                if not hits or now - hits[-1] > 600:
                    signup_attempts.pop(key, None)
        hits = [stamp for stamp in signup_attempts.get(ip, []) if now - stamp < 600]
        if len(hits) >= 5:
            signup_attempts[ip] = hits
            return False
        hits.append(now)
        signup_attempts[ip] = hits
        return True


def consume_ai_budget(session, units):
    now = time.time()
    if now - session.get("ai_window", 0) >= 3600:
        session["ai_window"] = now
        session["ai_used"] = 0
    if session.get("ai_used", 0) + units > AI_BUDGET_PER_HOUR:
        return False
    session["ai_used"] = session.get("ai_used", 0) + units
    return True


PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="color-scheme" content="dark"><title>Hackathon Win · Control room</title><style>
:root{font-family:Inter,ui-sans-serif,system-ui;color:#edf2f8;background:#090d14;font-synthesis:none}*{box-sizing:border-box}body{margin:0;background:radial-gradient(ellipse at 75% 0,#17243a 0,transparent 42%),#090d14;min-height:100vh}.wrap{max-width:1100px;margin:auto;padding:42px 22px}.top{display:flex;justify-content:space-between;align-items:center;gap:20px;margin-bottom:38px}.brand{font-size:13px;letter-spacing:.22em;color:#aabbd0}.brand b{color:#fff}.muted{color:#8fa0b5}.project-button{display:block;width:100%;text-align:left;margin:7px 0}.login-panel{max-width:460px;margin:10vh auto}.separator{border:0;border-top:1px solid #273548;margin:22px 0}.gate-gap{margin-top:22px}.gate-small{margin-top:18px}.panel{background:#111925;border:1px solid #273548;border-radius:18px;padding:22px;margin:16px 0;box-shadow:0 18px 50px #0003}.hero{padding:30px}.eyebrow{color:#7dd3fc;font-size:11px;letter-spacing:.2em;text-transform:uppercase}h1{font-size:clamp(32px,5vw,52px);letter-spacing:-.04em;margin:12px 0}h2{font-size:18px;margin:0 0 12px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:14px}.btn{border:1px solid #4b789b;background:#17334a;color:#f3f8fc;padding:11px 15px;border-radius:10px;font-weight:650;cursor:pointer}.btn.secondary{background:#17212d;border-color:#344458}.btn.danger{background:#3a2028;border-color:#75404b}.btn:disabled{opacity:.5;cursor:wait}.btn-link{display:inline-block;text-decoration:none}input,textarea,select{width:100%;background:#0b121c;border:1px solid #344458;border-radius:9px;padding:12px;color:#fff;margin:8px 0 14px}textarea{min-height:95px;resize:vertical}.actions{display:flex;gap:9px;flex-wrap:wrap}.item{border-top:1px solid #273548;padding:16px 0}.item:first-child{border:0}.status{font-size:12px;color:#9cc9df}.hidden{display:none}.notice{padding:12px;border-radius:10px;background:#18283a;color:#c4d7e8;margin:12px 0;white-space:pre-wrap}.pill{display:inline-block;border:1px solid #36546b;border-radius:20px;padding:3px 9px;font-size:11px;margin-right:6px}.gate{border-left:3px solid #e2b76c;padding-left:12px}.small{font-size:12px}.right{display:flex;gap:8px;align-items:center}@media(max-width:600px){.wrap{padding:22px 14px}.top{align-items:flex-start}.hero{padding:22px}}
</style></head><body><main class="wrap"><header class="top"><div class="brand"><b>HACKATHON</b> / WIN CONTROL ROOM</div><div class="right"><span class="muted small">PRIVATE WORKSPACE</span><button class="btn secondary" id="logout" data-action="logout" hidden>Sign out</button></div></header><section id="login" class="panel login-panel"><div class="eyebrow">Private owner workspace</div><h2>Hack Win · Evidence-led hackathon control room</h2><p class="muted">Discover opportunities, evaluate eligibility, develop stronger ideas and prepare submissions. External registration and submission always remain under your control.</p><a class="btn btn-link" href="/auth/google/start">Continue with Google</a><p id="loginError" class="notice hidden">Google sign-in was not completed. Try again.</p><p class="muted small">Only the configured Google account can access private workspace actions. Sign-in does not grant access to Fly.io, GitHub, Cloudflare or infrastructure credentials.</p></section><section id="publicPreview" class="panel"><div class="eyebrow">Workspace preview</div><div class="grid"><div class="item"><b>01 · Discover</b><p class="muted small">Find hackathons and check official eligibility requirements.</p></div><div class="item"><b>02 · Research</b><p class="muted small">Compare judging criteria, timelines and verifiable winner evidence.</p></div><div class="item"><b>03 · Conceive</b><p class="muted small">Generate differentiated ideas and challenge feasibility assumptions.</p></div><div class="item"><b>04 · Build & verify</b><p class="muted small">Human-approved implementation, isolated testing and evidence.</p></div></div></section><section id="app" class="hidden"><div class="panel hero"><div class="eyebrow">Agentic hackathon workflow</div><h1>Build with evidence.<br>Submit with control.</h1><p class="muted">Three explicit human approval gates. Agents can research and prepare; they cannot register, publish, or submit on your behalf.</p><div class="actions"><button class="btn" data-action="discover">Discover hackathons</button><button class="btn secondary" data-action="refresh">Refresh projects</button></div><div id="notice" class="notice hidden"></div></div><div class="grid"><section class="panel"><h2>Shared project state</h2><p class="muted small">Persisted hackathons, approvals and agent outputs.</p><div id="projects"></div></section><section class="panel"><h2>Connected providers</h2><p class="muted small">Only connection status is shown. Secret values remain server-side.</p><div id="providers"></div><div class="item"><label for="provider">Connect provider</label><select id="provider"><option value="anthropic">Anthropic</option><option value="openai">OpenAI</option><option value="resend">Resend</option><option value="stripe">Stripe test mode</option><option value="supabase">Supabase</option></select><input id="supabaseUrl" type="url" placeholder="https://PROJECTREF.supabase.co" autocomplete="off" class="hidden"><input id="providerKey" type="password" placeholder="Paste provider key" autocomplete="off" spellcheck="false"><button class="btn secondary" data-action="connect">Encrypt and save key</button><p class="muted small">Key is sent over HTTPS, encrypted server-side, never returned to this page, and cleared from the input after the request.</p></div></section></div><section class="panel"><h2>Selected hackathon</h2><p id="selectedHint" class="muted">Choose a project from the left.</p><div id="detail" class="hidden"><div id="projectMeta"></div><div class="gate"><b>Gate 1 · Registration</b><p class="muted small">Review official rules and register on the host website yourself. Approval records your decision; it does not submit a registration.</p><button class="btn secondary" data-approve="register">Approve registration review</button></div><hr class="separator"><b>Idea coach</b><div id="chatlog" class="muted small"></div><textarea id="message" placeholder="Describe or refine your idea."></textarea><button class="btn" data-action="chat">Send to idea coach</button><div class="gate gate-gap"><b>Gate 2 · Idea</b><p class="muted small">Approve the current idea after reviewing the coach's critique.</p><button class="btn secondary" data-approve="idea">Approve idea</button></div><hr class="separator"><b>API requirement review</b><p class="muted small">The agent proposes minimal provider access. You must inspect each method and path.</p><button class="btn secondary" data-action="needs">Analyse API needs</button><div id="needs"></div><button class="btn secondary" data-approve="access">Approve proposed API access</button><div class="gate gate-small"><b>Build and quality checks</b><p class="muted small">The Tester uses a private Sprites 2 Playwright service, a fresh ephemeral fork, and returns screenshots plus test evidence. Code generation is not execution approval.</p><div class="actions"><button class="btn secondary" data-action="sprite-status">Check Sprites setup</button><button class="btn secondary" data-action="build">Build project</button><button class="btn secondary" data-action="run">Start isolated test run</button><button class="btn secondary" data-action="stop">Stop test run</button><button class="btn secondary" data-action="qa">Run QA</button><button class="btn secondary" data-action="package">Prepare submission pack</button><p id="previewStatus" class="muted small">Local preview stopped; remote QA not run.</p><div id="evidence" class="small"></div></div></div><div class="gate gate-small"><b>Gate 3 · Submission</b><p class="muted small">Final package approval only. You submit manually on the hackathon site.</p><button class="btn danger" data-approve="submit">Approve submission package</button></div></div></section></section></main><script>
let csrf='',active='';
const $=id=>document.getElementById(id);
async function api(path,body){const r=await fetch(path,{method:body?'POST':'GET',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:body?JSON.stringify(body):undefined,credentials:'same-origin'});let j={};try{j=await r.json()}catch{}if(r.status===401){showLogin();throw Error('Session expired')}if(!r.ok)throw Error(j.error||'Request failed');return j}
function note(s){$('notice').textContent=s;$('notice').classList.remove('hidden')}
function showLogin(){window.location.assign('/')}
function showApp(c){csrf=c;$('login').classList.add('hidden');$('publicPreview').classList.add('hidden');$('app').classList.remove('hidden');$('logout').hidden=false;refresh()}
if(new URLSearchParams(location.search).get('auth')==='failed')$('loginError').classList.remove('hidden');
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


def safe_hid(hid):
    return (
        isinstance(hid, str)
        and len(hid) == 8
        and all(c in "0123456789abcdef" for c in hid)
    )


def valid_session(handler):
    cookie = google_auth.cookie_value(handler.headers, "__Host-hw_session")
    claims = google_auth.read_session(cookie)
    if not claims:
        return None
    sid = claims.get("sid")
    if not isinstance(sid, str) or len(sid) < 24:
        return None
    try:
        if not brain.auth_session_active(sid, claims.get("sub", "")):
            return None
    except sqlite3.Error:
        return None
    with lock:
        item = sessions.get(sid)
        if item is None:
            item = {
                **claims, "last_action": 0, "provider_window": 0,
                "provider_count": 0, "ai_window": 0, "ai_used": 0,
            }
            sessions[sid] = item
        return item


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

    def send_json(self, code, obj, cookie=None, clear=False):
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

    def send_redirect(self, location, session_cookie=None, oauth_cookie=None, clear_session=False, clear_oauth=False):
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        if session_cookie:
            self.send_header("Set-Cookie", f"__Host-hw_session={session_cookie}; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age={TTL}")
        if oauth_cookie:
            self.send_header("Set-Cookie", f"__Host-hw_oauth={oauth_cookie}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=300")
        if clear_session:
            self.send_header("Set-Cookie", "__Host-hw_session=; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=0")
        if clear_oauth:
            self.send_header("Set-Cookie", "__Host-hw_oauth=; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=0")
        self.send_header("Content-Length", "0")
        self.end_headers()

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
        nonce = secrets.token_urlsafe(18)
        page = PAGE.replace("<style>", f'<style nonce="{nonce}">').replace(
            "<script>", f'<script nonce="{nonce}">'
        )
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
            f"default-src 'self'; script-src 'self' 'nonce-{nonce}'; style-src 'self' 'nonce-{nonce}'; img-src 'self'; connect-src 'self'; object-src 'none'; frame-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'; upgrade-insecure-requests",
        )
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_landing_page(self):
        nonce = secrets.token_urlsafe(18)
        page = (
            public.PAGE.replace("__NONCE__", nonce)
            .replace("__TURNSTILE_SITE_KEY__", html.escape(TURNSTILE_SITE_KEY, quote=True))
            .replace("<style>", f'<style nonce="{nonce}">')
        )
        enabled = CONFIGURED and TURNSTILE_READY
        page = page.replace("__GOOGLE_DISABLED__", "" if enabled else "disabled")
        if not TURNSTILE_READY:
            note = "Cloudflare verification is not configured. Sign-in is disabled."
        elif not CONFIGURED:
            note = "Google sign-in setup is incomplete. The workspace remains locked until the owner configures Google OAuth."
        else:
            note = "Protected by Cloudflare Turnstile. Google access is limited to the configured account."
        page = page.replace("__GOOGLE_AUTH_NOTE__", html.escape(note))
        body = page.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Strict-Transport-Security", "max-age=31536000")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header(
            "Content-Security-Policy",
            f"default-src 'self'; script-src 'self' 'nonce-{nonce}' https://challenges.cloudflare.com; "
            f"style-src 'self' 'nonce-{nonce}'; img-src 'self'; "
            "connect-src 'self' https://challenges.cloudflare.com; "
            "frame-src https://challenges.cloudflare.com; object-src 'none'; "
            "base-uri 'none'; frame-ancestors 'none'; form-action 'self'; upgrade-insecure-requests",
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

    def read_form(self):
        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if content_type != "application/x-www-form-urlencoded":
            raise ValueError("Invalid form content type")
        n = int(self.headers.get("Content-Length", "0"))
        if n < 0 or n > 8192:
            raise ValueError("Request too large")
        raw = self.rfile.read(n)
        return parse_qs(raw.decode("utf-8", "strict"), keep_blank_values=True, max_num_fields=16)

    def handle_error(self, request, client_address):
        # Suppress default tracebacks; request failures must not disclose internals.
        print("web request failed")

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/":
            return self.send_landing_page()
        if path == "/workspace":
            if not CONFIGURED or not valid_session(self):
                return self.send_redirect("/")
            return self.send_page()
        if path == "/auth/google/start":
            return self.send_json(405, {"error": "Cloudflare verification is required"})
        if path == "/auth/google/callback" and not CONFIGURED:
            return self.send_json(503, {"error": "Google sign-in is not configured"})
        if path == "/auth/google/start":
            try:
                destination, state_cookie = google_auth.create_login()
                return self.send_redirect(destination, oauth_cookie=state_cookie)
            except google_auth.AuthError:
                return self.send_json(503, {"error": "Google sign-in is temporarily unavailable"})
        if path == "/auth/google/callback":
            from urllib.parse import parse_qs
            params = parse_qs(parsed.query, keep_blank_values=True)
            code = params.get("code", [""])[0]
            state = params.get("state", [""])[0]
            state_cookie = google_auth.cookie_value(self.headers, "__Host-hw_oauth")
            try:
                if params.get("error") or not state_cookie:
                    raise google_auth.AuthError("OAuth callback rejected")
                token, _csrf = google_auth.complete_login(code, state, state_cookie)
                claims = google_auth.read_session(token)
                if not claims:
                    raise google_auth.AuthError("Session creation failed")
                brain.create_auth_session(claims["sid"], claims["sub"], claims["exp"])
                return self.send_redirect("/workspace", session_cookie=token, clear_oauth=True)
            except (google_auth.AuthError, sqlite3.Error, ValueError):
                return self.send_redirect("/?auth=failed", clear_oauth=True, clear_session=True)
        if path == "/auth/status":
            s = valid_session(self) if CONFIGURED else None
            return self.send_json(
                200,
                {"authenticated": True, "csrf": s["csrf"]}
                if s
                else {"authenticated": False},
                clear=not bool(s),
            )
        if not CONFIGURED:
            return self.send_json(503, {"error": "Google sign-in is not configured"})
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
                    "discovery": discovery_scheduler.status()
                    if discovery_scheduler
                    else brain.get("_system", "discovery_status", {"state": "not_started"}),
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
        if path == "/auth/google/start":
            if not TURNSTILE_READY:
                return self.send_json(503, {"error": "Cloudflare verification is not configured"})
            try:
                form = self.read_form()
                token = form.get("cf-turnstile-response", [""])[0]
                website = form.get("website", [""])[0]
                elapsed = int(form.get("elapsed_ms", ["0"])[0])
            except (ValueError, UnicodeDecodeError):
                return self.send_json(400, {"error": "Invalid sign-in request"})
            if website or elapsed < 1200:
                return self.send_json(403, {"error": "Automated sign-in rejected"})
            if not allow_signup(self.client_address[0]):
                return self.send_json(429, {"error": "Too many sign-in attempts. Try again later."})
            hostname = self.headers.get("Host", "").split(":", 1)[0].lower()
            if not turnstile.verify_signup(token, hostname):
                return self.send_json(403, {"error": "Cloudflare verification failed. Complete the check and try again."})
            try:
                destination, state_cookie = google_auth.create_login()
                return self.send_redirect(destination, oauth_cookie=state_cookie)
            except google_auth.AuthError:
                return self.send_json(503, {"error": "Google sign-in is temporarily unavailable"})
        try:
            data = self.read_json()
        except (ValueError, json.JSONDecodeError):
            return self.send_json(400, {"error": "Invalid request"})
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
            sid = s.get("sid")
            try:
                brain.revoke_auth_session(sid)
            except sqlite3.Error:
                return self.send_json(503, {"error": "Session revocation could not be confirmed"}, clear=True)
            with lock:
                sessions.pop(sid, None)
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
                try:
                    new = (
                        discovery_scheduler.run_now()
                        if discovery_scheduler
                        else agents.discover(brain)
                    )
                except RuntimeError:
                    return self.send_json(
                        503, {"error": "Discovery could not complete. Check provider configuration or an active run."}
                    )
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
    global discovery_scheduler
    server = LimitedWebServer((HOST, PORT), Handler)
    discovery_scheduler = scheduler.DiscoveryScheduler(brain)
    discovery_scheduler.start()
    print(f"Hackathon Win console listening on port {PORT}", flush=True)
    try:
        server.serve_forever()
    finally:
        discovery_scheduler.stop()
        server.server_close()


if __name__ == "__main__":
    serve()