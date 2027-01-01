"""Public, read-only Hackathon Win landing page.

This deliberately exposes no workspace, agent execution, repository access, or secrets.
Those capabilities must be restored behind per-user authentication and authorization.
"""
import os
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

HOST = os.environ.get("HW_BIND", "0.0.0.0")  # nosec B104: Fly Proxy requires binding the service inside the container.
PORT = int(os.environ.get("PORT", "8080"))

PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark">
<meta name="theme-color" content="#f7f6f2">
<title>Hackathon Win — Turn ideas into proof</title>
<meta name="description" content="A deliberate workflow for discovering hackathons, shaping ideas, building, testing and preparing a strong demo.">
<style>
:root{font-family:Inter,ui-sans-serif,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;color:#1d211e;background:#f7f6f2;font-synthesis:none;text-rendering:optimizeLegibility;--paper:#f7f6f2;--ink:#1d211e;--muted:#73776f;--line:#deded6;--panel:#fffefa;--accent:#d5f36a;--accent-ink:#24310d;--serif:Georgia,"Times New Roman",serif}
*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;background:var(--paper);color:var(--ink)}body.dark{--paper:#151815;--ink:#f2f1e9;--muted:#a6aa9f;--line:#343a32;--panel:#20251f;--accent:#d5f36a;--accent-ink:#24310d;background:var(--paper);color:var(--ink)}
button,a{font:inherit}button{cursor:pointer}.topbar{height:76px;display:flex;align-items:center;justify-content:space-between;padding:0 clamp(20px,5vw,76px);border-bottom:1px solid var(--line);position:absolute;top:0;left:0;right:0;z-index:10}.top-left,.top-right{display:flex;align-items:center;gap:16px}.icon-btn{width:42px;height:42px;border:1px solid var(--line);border-radius:50%;background:var(--panel);color:var(--ink);display:grid;place-items:center;font-size:18px}.brand{font-size:12px;letter-spacing:.2em;font-weight:800}.brand span{font-weight:400;color:var(--muted)}.top-note{font-size:11px;letter-spacing:.13em;text-transform:uppercase;color:var(--muted)}
.hero{min-height:100svh;padding:150px clamp(22px,8vw,128px) 70px;display:grid;grid-template-columns:minmax(0,1.05fr) minmax(320px,.95fr);align-items:center;gap:clamp(35px,7vw,110px);max-width:1600px;margin:auto}.eyebrow{font-size:11px;letter-spacing:.19em;text-transform:uppercase;color:var(--muted);font-weight:700}.hero h1{font-family:var(--serif);font-size:clamp(54px,7vw,100px);font-weight:400;letter-spacing:-.065em;line-height:.98;margin:25px 0 24px;max-width:760px}.hero h1 em{font-style:italic;text-decoration:underline;text-decoration-thickness:2px;text-underline-offset:9px;text-decoration-color:#b4d54d}.hero-copy{font-size:clamp(15px,1.4vw,18px);line-height:1.7;color:var(--muted);max-width:490px}.hero-actions{display:flex;align-items:center;gap:22px;margin-top:35px;flex-wrap:wrap}.primary{background:var(--accent);color:var(--accent-ink);border:0;border-radius:3px;padding:15px 21px;font-weight:750}.text-link{color:var(--ink);text-decoration:none;border-bottom:1px solid var(--ink);padding:8px 0;font-size:13px}.hero-meta{display:flex;gap:25px;margin-top:55px;color:var(--muted);font-size:11px;letter-spacing:.08em;text-transform:uppercase}.hero-meta b{color:var(--ink);display:block;font-size:19px;letter-spacing:0;margin-bottom:5px}
.puzzle-wrap{position:relative;background:var(--panel);border:1px solid var(--line);padding:clamp(18px,3vw,34px);box-shadow:12px 14px 0 rgba(30,35,26,.045);transform:rotate(1.2deg)}.puzzle-head{display:flex;justify-content:space-between;align-items:center;margin-bottom:22px}.puzzle-head strong{font-family:var(--serif);font-size:19px;font-weight:400}.puzzle-head span{font-size:10px;letter-spacing:.12em;color:var(--muted);text-transform:uppercase}.letters{display:grid;grid-template-columns:repeat(10,minmax(0,1fr));gap:3px;user-select:none;touch-action:pan-y}.letter{aspect-ratio:1;display:grid;place-items:center;font-family:var(--serif);font-size:clamp(15px,2vw,22px);border:1px solid transparent;color:var(--ink);transition:background .15s,border-color .15s}.letter.marked{background:var(--accent);border-color:#a7c844;border-radius:50%;color:#26320f}.word-list{display:flex;gap:8px;flex-wrap:wrap;margin-top:23px}.word{border:1px solid var(--line);padding:7px 10px;font-size:10px;letter-spacing:.1em;color:var(--muted)}.word.found{background:var(--accent);color:var(--accent-ink);border-color:var(--accent)}.puzzle-foot{display:flex;justify-content:space-between;margin-top:20px;color:var(--muted);font-size:10px}
.section-intro{padding:90px clamp(22px,8vw,128px) 45px;max-width:1600px;margin:auto}.section-intro h2{font-family:var(--serif);font-weight:400;font-size:clamp(38px,5vw,68px);letter-spacing:-.05em;margin:15px 0 12px}.section-intro p{color:var(--muted);max-width:560px;line-height:1.7}
.agents-scroll{height:calc(100svh + 1200px);position:relative}.agents-sticky{position:sticky;top:0;height:100svh;overflow:hidden;border-top:1px solid var(--line);border-bottom:1px solid var(--line);display:flex;flex-direction:column;justify-content:center}.agents-top{display:flex;justify-content:space-between;align-items:end;padding:30px clamp(22px,6vw,90px) 25px;gap:20px}.agents-top h2{font-family:var(--serif);font-size:clamp(28px,4vw,48px);font-weight:400;letter-spacing:-.04em;margin:8px 0 0}.scroll-hint{font-size:11px;color:var(--muted);letter-spacing:.1em;text-transform:uppercase;white-space:nowrap}.track-viewport{overflow:visible;width:100%;padding:12px clamp(22px,6vw,90px) 45px}.track{display:flex;gap:18px;width:max-content;will-change:transform}.agent-card{width:clamp(260px,29vw,390px);height:min(48svh,440px);min-height:330px;background:var(--panel);border:1px solid var(--line);padding:26px;display:flex;flex-direction:column;justify-content:space-between;box-shadow:0 12px 40px rgba(0,0,0,.035)}.agent-num{font-family:var(--serif);font-size:14px;color:var(--muted)}.agent-symbol{width:48px;height:48px;border:1px solid var(--line);border-radius:50%;display:grid;place-items:center;font-family:var(--serif);font-size:20px;margin-top:25px}.agent-card h3{font-family:var(--serif);font-size:clamp(25px,3vw,35px);font-weight:400;letter-spacing:-.04em;margin:18px 0 10px}.agent-card p{font-size:13px;line-height:1.7;color:var(--muted);max-width:290px}.agent-tag{font-size:10px;letter-spacing:.12em;text-transform:uppercase;color:var(--muted);border-top:1px solid var(--line);padding-top:17px}.progress-line{height:2px;background:var(--line);margin:0 clamp(22px,6vw,90px)}.progress-fill{height:2px;width:0;background:var(--ink)}
.after{padding:100px clamp(22px,8vw,128px);max-width:1600px;margin:auto;display:grid;grid-template-columns:1fr 1fr;gap:50px;align-items:center}.after h2{font-family:var(--serif);font-size:clamp(38px,5vw,62px);font-weight:400;letter-spacing:-.05em;margin:14px 0}.after p{color:var(--muted);line-height:1.8;max-width:520px}.principles{display:grid;grid-template-columns:1fr 1fr;gap:12px}.principle{border:1px solid var(--line);padding:20px;background:var(--panel);min-height:120px}.principle b{display:block;font-family:var(--serif);font-size:21px;font-weight:400;margin-bottom:8px}.principle span{font-size:12px;line-height:1.6;color:var(--muted)}
footer{border-top:1px solid var(--line);padding:28px clamp(22px,5vw,76px);display:flex;justify-content:space-between;color:var(--muted);font-size:11px;letter-spacing:.08em}
.drawer{position:fixed;inset:0;z-index:30;display:none}.drawer.open{display:block}.scrim{position:absolute;inset:0;background:#10130f88}.drawer-panel{position:absolute;left:0;top:0;bottom:0;width:min(360px,88vw);background:var(--panel);padding:30px;border-right:1px solid var(--line);transform:translateX(-100%);transition:transform .25s}.drawer.open .drawer-panel{transform:translateX(0)}.drawer-close{float:right}.drawer-title{font-family:var(--serif);font-size:30px;margin:55px 0 25px}.drawer-link{display:block;color:var(--ink);text-decoration:none;border-top:1px solid var(--line);padding:17px 0;font-size:14px}

.cookie-notice{position:fixed;z-index:40;left:clamp(14px,3vw,34px);right:clamp(14px,3vw,34px);bottom:clamp(14px,3vw,28px);max-width:760px;margin-left:auto;background:var(--panel);color:var(--ink);border:1px solid var(--line);box-shadow:0 18px 60px rgba(0,0,0,.18);padding:22px 24px;display:none;gap:18px;align-items:center}.cookie-notice.visible{display:flex}.cookie-copy{flex:1;min-width:0}.cookie-copy strong{display:block;font-family:var(--serif);font-size:21px;font-weight:400;margin-bottom:6px}.cookie-copy p{font-size:12px;line-height:1.6;color:var(--muted);margin:0}.cookie-actions{display:flex;gap:8px;flex-wrap:wrap}.cookie-actions button,.cookie-actions a{border:1px solid var(--line);background:transparent;color:var(--ink);padding:10px 13px;font-size:11px;text-decoration:none;white-space:nowrap}.cookie-actions .cookie-accept{background:var(--accent);border-color:var(--accent);color:var(--accent-ink);font-weight:750}.cookie-policy{position:fixed;inset:0;z-index:50;background:#10130f99;display:none;align-items:center;justify-content:center;padding:18px}.cookie-policy.open{display:flex}.cookie-policy-card{width:min(560px,100%);max-height:min(80svh,620px);overflow:auto;background:var(--panel);color:var(--ink);border:1px solid var(--line);padding:26px;box-shadow:0 20px 70px #0004}.cookie-policy-card h2{font-family:var(--serif);font-weight:400;font-size:32px;margin:0 0 14px}.cookie-policy-card p{font-size:13px;line-height:1.75;color:var(--muted)}.cookie-policy-card button{background:var(--accent);border:0;padding:11px 16px;color:var(--accent-ink);font-weight:700}.cookie-footer-link{color:inherit;text-decoration:underline;text-underline-offset:3px}@media(max-width:700px){.cookie-notice{left:12px;right:12px;bottom:12px;display:none;flex-direction:column;align-items:stretch;padding:18px}.cookie-notice.visible{display:flex}.cookie-actions{display:grid;grid-template-columns:1fr 1fr}.cookie-actions a{grid-column:1/-1;text-align:center}}
@media(max-width:850px){.hero{grid-template-columns:1fr;padding-top:130px;gap:45px}.puzzle-wrap{max-width:560px;width:100%;margin:auto}.hero-meta{margin-top:35px}.after{grid-template-columns:1fr}.agents-scroll{height:auto}.agents-sticky{position:relative;height:auto;overflow:visible}.agents-top{align-items:flex-start;flex-direction:column}.track-viewport{overflow-x:auto;scroll-snap-type:x mandatory;padding-bottom:30px}.track{transform:none!important}.agent-card{scroll-snap-align:start;width:min(82vw,340px);height:390px}.progress-line{display:none}}
@media(max-width:520px){.topbar{height:66px;padding:0 16px}.top-note{display:none}.hero{padding:112px 20px 55px}.hero h1{font-size:55px}.hero-meta{gap:15px}.hero-meta b{font-size:16px}.puzzle-wrap{padding:16px}.letter{font-size:16px}.section-intro{padding:70px 20px 30px}.agents-top{padding:26px 20px 18px}.track-viewport{padding-left:20px;padding-right:20px}.agent-card{min-height:350px}.after{padding:70px 20px}.principles{grid-template-columns:1fr 1fr}footer{padding:24px 20px;gap:15px;flex-direction:column}}
@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}.drawer-panel{transition:none}.letter{transition:none}.track-viewport{overflow-x:auto;scroll-snap-type:x mandatory}.agent-card{scroll-snap-align:start}}
.signup-inline{display:grid;grid-template-columns:minmax(0,1fr) minmax(240px,.85fr);gap:18px;align-items:center;max-width:650px;margin-top:22px;padding:18px;border:1px solid var(--line);background:var(--panel)}.signup-heading strong{display:block;font-family:var(--serif);font-size:22px;font-weight:400;margin:7px 0}.signup-heading p,.signup-status{font-size:11px;line-height:1.6;color:var(--muted);margin:5px 0}.signup-inline form{min-width:0}.signup-submit{width:100%;margin-top:12px}.signup-submit:disabled{opacity:.55;cursor:not-allowed}.signup-honeypot{position:absolute!important;left:-10000px!important;width:1px!important;height:1px!important;overflow:hidden!important}@media(max-width:700px){.signup-inline{grid-template-columns:1fr;gap:12px}.signup-inline .cf-turnstile{min-height:65px}}</style>
<script src="https://challenges.cloudflare.com/turnstile/v0/api.js" async defer></script>
</head>
<body>
<header class="topbar">
<div class="top-left"><button class="icon-btn" id="menuOpen" aria-label="Open navigation" aria-expanded="false">☰</button><div class="brand">HACKATHON <span>/ WIN</span></div></div>
<div class="top-right"><span class="top-note">A place to make things matter</span><button class="icon-btn" id="themeToggle" aria-label="Switch colour theme">☼</button></div>
</header>
<aside class="drawer" id="drawer" aria-hidden="true"><div class="scrim" id="scrim"></div><nav class="drawer-panel" aria-label="Main navigation"><button class="icon-btn drawer-close" id="menuClose" aria-label="Close navigation">×</button><div class="drawer-title">Find your next win.</div><a class="drawer-link" href="#top">Home</a><a class="drawer-link" href="#agents">The six agents</a><a class="drawer-link" href="#method">Our method</a></nav></aside>
<main>
<section class="hero" id="top">
<div>
<div class="eyebrow">A better way to build for the challenge</div>
<h1>Make your next<br><em>big idea</em> count.</h1>
<p class="hero-copy">Find the right hackathon. Shape an idea worth building. Turn it into a tested project and a demo you can stand behind.</p>
<div class="hero-actions"><a class="primary" href="#agents">Meet your six agents</a><a class="text-link" href="#method">How it works</a></div>
<div class="signup-inline" id="signup">
  <div class="signup-heading"><span class="eyebrow">Private workspace</span><strong>Start with a verified sign-in.</strong><p>Complete the Cloudflare check, then continue with Google. Only the configured Google account can enter.</p></div>
  <form id="signupForm" method="post" action="/auth/google/start">
    <div class="cf-turnstile" data-sitekey="__TURNSTILE_SITE_KEY__" data-action="signup" data-theme="light"></div>
    <input type="hidden" name="elapsed_ms" id="signupElapsed" value="0">
    <label class="signup-honeypot" aria-hidden="true">Leave this empty<input type="text" name="website" tabindex="-1" autocomplete="off"></label>
    <button class="primary signup-submit" type="submit" __GOOGLE_DISABLED__>Continue with Google</button>
    <p class="signup-status" id="signupStatus">__GOOGLE_AUTH_NOTE__</p>
  </form>
</div>
<div class="hero-meta"><div><b>01—06</b>Focused agents</div><div><b>Human-led</b>Every key decision</div><div><b>Proof first</b>Build, test, show</div></div>
</div>
<div class="puzzle-wrap" aria-label="Interactive hackathon word search">
<div class="puzzle-head"><strong>Find your next move</strong><span>Word search / 01</span></div>
<div class="letters" id="letters" role="group" aria-label="Select letters to find hidden words"></div>
<div class="word-list" id="wordList"></div>
<div class="puzzle-foot"><span id="puzzleStatus">Select letters to find the words</span><span>01 / 06</span></div>
</div>
</section>
<section class="section-intro" id="agents"><div class="eyebrow">One connected workflow</div><h2>Six agents. One ambitious outcome.</h2><p>Move through the work in order. Each agent has a defined job, limited access and a clear handoff to the next stage.</p></section>
<section class="agents-scroll" id="agentScroll" aria-label="Six agent workflow">
<div class="agents-sticky"><div class="agents-top"><div><div class="eyebrow">The team behind the build</div><h2>From discovery to demo.</h2></div><div class="scroll-hint" id="scrollHint">Scroll to explore →</div></div>
<div class="track-viewport" id="trackViewport"><div class="track" id="track">
<article class="agent-card"><div><div class="agent-num">01 / DISCOVER</div><div class="agent-symbol">⌕</div><h3>Find the right room.</h3><p>Tracks hackathons, deadlines, eligibility, fees and judging rules. Surfaces opportunities that actually fit.</p></div><div class="agent-tag">Research · Eligibility · Deadlines</div></article>
<article class="agent-card"><div><div class="agent-num">02 / CONCEIVE</div><div class="agent-symbol">✳</div><h3>Find the sharp idea.</h3><p>Studies past winners, challenges assumptions and turns a broad brief into a focused, judge-ready concept.</p></div><div class="agent-tag">Research · Strategy · MVP</div></article>
<article class="agent-card"><div><div class="agent-num">03 / BUILD</div><div class="agent-symbol">⌘</div><h3>Make it real.</h3><p>Works in the repository you select, follows the approved scope and builds in an isolated project workspace.</p></div><div class="agent-tag">Repository · Implementation · Code</div></article>
<article class="agent-card"><div><div class="agent-num">04 / SECURE</div><div class="agent-symbol">◇</div><h3>Challenge the build.</h3><p>Checks authorization, secrets, dependencies, unsafe patterns and reliability. Reports evidence, not assumptions.</p></div><div class="agent-tag">Threat review · Fixes · Evidence</div></article>
<article class="agent-card"><div><div class="agent-num">05 / TEST</div><div class="agent-symbol">▦</div><h3>Break it before judges do.</h3><p>Exercises real user journeys across screen sizes, checks failures and sends defects back for correction.</p></div><div class="agent-tag">Playwright · Accessibility · QA</div></article>
<article class="agent-card"><div><div class="agent-num">06 / PRESENT</div><div class="agent-symbol">↗</div><h3>Make the proof clear.</h3><p>Prepares the demo, screenshots, short intro, documentation and submission package for your final review.</p></div><div class="agent-tag">Demo · Evidence · Submission pack</div></article>
</div></div><div class="progress-line"><div class="progress-fill" id="progressFill"></div></div></div>
</section>
<section class="after" id="method"><div><div class="eyebrow">Built around control</div><h2>AI does the work.<br>You own the decisions.</h2><p>Research and implementation should move quickly. Access, approvals and final submissions should not. Hackathon Win is designed to keep the evidence visible and the important decisions in your hands.</p><a class="text-link" href="#top">Back to the beginning ↑</a></div><div class="principles"><div class="principle"><b>Scoped access</b><span>Agents receive only the repository and tools required for their task.</span></div><div class="principle"><b>Visible progress</b><span>Work is tracked through real outputs, checks and handoffs.</span></div><div class="principle"><b>Independent review</b><span>Security and testing challenge the Builder's output.</span></div><div class="principle"><b>Human approval</b><span>You decide what gets merged, published or submitted.</span></div></div></section>
</main>

<section class="cookie-notice" id="cookieNotice" role="region" aria-label="Cookie preferences">
 <div class="cookie-copy"><strong>Your privacy matters.</strong><p>This public landing page does not use advertising or analytics cookies. Choose whether to allow optional cookies if they are introduced later. Your choice is saved in this browser.</p></div>
 <div class="cookie-actions"><button class="cookie-accept" id="cookieAccept" type="button">Accept</button><button id="cookieReject" type="button">Reject</button><a href="#cookie-policy" id="cookieRead">Read cookie policy</a></div>
</section>
<div class="cookie-policy" id="cookiePolicy" role="dialog" aria-modal="true" aria-labelledby="cookiePolicyTitle" aria-hidden="true"><div class="cookie-policy-card"><h2 id="cookiePolicyTitle">Cookie policy</h2><p><strong>Current use:</strong> this public landing page does not set HTTP cookies and does not load advertising, analytics, or third-party tracking scripts.</p><p><strong>Your preference:</strong> when you select Accept or Reject, the choice is stored in this browser's local storage under a versioned preference key so the notice does not reappear on every visit. This is browser storage, not a session key, authentication token, or server-side session.</p><p><strong>Optional cookies:</strong> none are currently active. If optional cookies or analytics are added in the future, they must remain disabled until consent is given, and this policy must be updated to identify their purpose and provider.</p><button id="cookiePolicyClose" type="button">Close</button></div></div>
<footer><span>HACKATHON / WIN</span><span>Build with evidence. Submit with control.</span><span>© 2026 · <a class="cookie-footer-link" href="#cookie-policy" id="cookieFooterLink">Cookies</a></span></footer>
<script nonce="__NONCE__">
(()=>{'use strict';
const letters=[
'B','U','I','L','D','X','W','I','N','Q',
'A','I','D','E','A','P','R','O','O','F',
'H','A','C','K','A','T','H','O','N','S',
'D','E','M','O','L','E','A','R','N','X',
'S','H','I','P','T','E','S','T','Y','Z',
'W','I','N','N','E','R','S','C','O','P','E',
'J','U','D','G','E','S','P','L','A','N',
'C','R','E','A','T','E','M','A','K','E',
'P','R','O','O','F','I','D','E','A','S',
'T','E','A','M','W','O','R','K','D','E'
];
const words=['BUILD','IDEA','HACKATHON','DEMO','SHIP','WIN'];
const found=new Set(), grid=document.getElementById('letters'), list=document.getElementById('wordList');
letters.forEach((ch,i)=>{const el=document.createElement('button');el.type='button';el.className='letter';el.textContent=ch;el.setAttribute('aria-label','Letter '+ch+' at position '+(i+1));el.addEventListener('click',()=>{el.classList.toggle('marked');checkWords()});grid.append(el)});
words.forEach(w=>{const el=document.createElement('span');el.className='word';el.textContent=w;el.dataset.word=w;list.append(el)});
function checkWords(){const selected=[...grid.children].map((e,i)=>e.classList.contains('marked')?letters[i]:'').join('');for(const w of words){if(selected.includes(w)){found.add(w);list.querySelector('[data-word="'+w+'"]').classList.add('found')}}document.getElementById('puzzleStatus').textContent=found.size===words.length?'All words found. Now make something.':found.size+' / '+words.length+' words found'}
const drawer=document.getElementById('drawer'),open=document.getElementById('menuOpen');
function setDrawer(v){drawer.classList.toggle('open',v);drawer.setAttribute('aria-hidden',String(!v));open.setAttribute('aria-expanded',String(v))}
open.addEventListener('click',()=>setDrawer(true));document.getElementById('menuClose').addEventListener('click',()=>setDrawer(false));document.getElementById('scrim').addEventListener('click',()=>setDrawer(false));drawer.querySelectorAll('a').forEach(a=>a.addEventListener('click',()=>setDrawer(false)));

const cookieNotice=document.getElementById('cookieNotice'),cookiePolicy=document.getElementById('cookiePolicy');
const consentKey='hw_cookie_consent_v1';
function readConsent(){try{return window.localStorage.getItem(consentKey)}catch(_){return null}}
function saveConsent(choice){try{window.localStorage.setItem(consentKey,choice)}catch(_){/* Storage can be disabled; keep the notice available next visit. */}cookieNotice.classList.remove('visible')}
if(!['accepted','rejected'].includes(readConsent()))cookieNotice.classList.add('visible');
document.getElementById('cookieAccept').addEventListener('click',()=>saveConsent('accepted'));
document.getElementById('cookieReject').addEventListener('click',()=>saveConsent('rejected'));
function openCookiePolicy(event){if(event)event.preventDefault();cookiePolicy.classList.add('open');cookiePolicy.setAttribute('aria-hidden','false');document.getElementById('cookiePolicyClose').focus()}
function closeCookiePolicy(){cookiePolicy.classList.remove('open');cookiePolicy.setAttribute('aria-hidden','true')}
document.getElementById('cookieRead').addEventListener('click',openCookiePolicy);document.getElementById('cookieFooterLink').addEventListener('click',openCookiePolicy);document.getElementById('cookiePolicyClose').addEventListener('click',closeCookiePolicy);cookiePolicy.addEventListener('click',e=>{if(e.target===cookiePolicy)closeCookiePolicy()});document.addEventListener('keydown',e=>{if(e.key==='Escape')closeCookiePolicy()});
document.getElementById('themeToggle').addEventListener('click',()=>{document.body.classList.toggle('dark');document.getElementById('themeToggle').textContent=document.body.classList.contains('dark')?'☾':'☼'});
const section=document.getElementById('agentScroll'),track=document.getElementById('track'),fill=document.getElementById('progressFill'),hint=document.getElementById('scrollHint');
const desktop=()=>window.matchMedia('(min-width: 851px)').matches&&!window.matchMedia('(prefers-reduced-motion: reduce)').matches;
function update(){if(!desktop()){track.style.transform='none';fill.style.width='0';return}const max=Math.max(0,track.scrollWidth-window.innerWidth+parseFloat(getComputedStyle(section).paddingLeft||0));const rect=section.getBoundingClientRect();const travel=Math.max(1,section.offsetHeight-window.innerHeight);const p=Math.min(1,Math.max(0,-rect.top/travel));track.style.transform='translate3d('+(-max*p)+'px,0,0)';fill.style.width=(p*100)+'%';hint.textContent=p>=.99?'Continue scrolling ↓':'Scroll to explore →'}
let ticking=false;function onScroll(){if(!ticking){requestAnimationFrame(()=>{update();ticking=false});ticking=true}}
window.addEventListener('scroll',onScroll,{passive:true});window.addEventListener('resize',update);update();
const params=new URLSearchParams(window.location.search);
if(params.has('auth'))document.getElementById('signupStatus').textContent='Google sign-in failed. Complete the Cloudflare check and try again.';
const params=new URLSearchParams(window.location.search);
if(params.has('auth'))document.getElementById('signupStatus').textContent='Google sign-in failed. Complete the Cloudflare check and try again.';
const signupForm=document.getElementById('signupForm');
const signupStarted=Date.now();
if(signupForm)signupForm.addEventListener('submit',()=>{document.getElementById('signupElapsed').value=String(Date.now()-signupStarted)});
})(); 
</script>
</body>
</html>"""

class Handler(BaseHTTPRequestHandler):
    server_version = "HackathonWin"
    sys_version = ""

    def log_message(self, fmt, *args):
        print("public", self.command, urlparse(self.path).path, flush=True)

    def _send_security_headers(self, nonce):
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Strict-Transport-Security", "max-age=31536000")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'nonce-" + nonce + "'; script-src 'nonce-" + nonce +
            "'; img-src 'self'; font-src 'self'; connect-src 'self'; base-uri 'none'; "
            "form-action 'self'; frame-ancestors 'none'; object-src 'none'",
        )

    def do_GET(self):
        path = urlparse(self.path).path
        if path not in ("/", "/healthz"):
            body = b'{"error":"Not found"}'
            self.send_response(404)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/healthz":
            body = b'{"status":"ok"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        nonce = secrets.token_urlsafe(18)
        page = PAGE.replace("__NONCE__", nonce)
        body = page.encode("utf-8")
        self.send_response(200)
        self._send_security_headers(nonce)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        body = b'{"error":"Method not allowed"}'
        self.send_response(405)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Allow", "GET, HEAD")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_HEAD(self):
        path = urlparse(self.path).path
        if path not in ("/", "/healthz"):
            self.send_response(404)
        else:
            self.send_response(200)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", "0")
        self.end_headers()

class LimitedServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 32

if __name__ == "__main__":
    server = LimitedServer((HOST, PORT), Handler)
    print("Hackathon Win public landing listening on port " + str(PORT), flush=True)
    server.serve_forever()
