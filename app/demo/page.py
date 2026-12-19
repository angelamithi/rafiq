"""The judges' demo page: one self-contained HTML file (no external scripts, fonts or trackers)."""

from app.demo.icon import ICON_PNG_B64

_PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Rafiq · AI employment protection agent</title>
<link rel="icon" href="data:image/png;base64,__ICON__">
<style>
:root{--ink:#10201c;--muted:#5d6e69;--line:#e1e8e6;--bg:#f3f6f5;--brand:#06766f;--deep:#04534e;--tint:#e7f3f1;--gold:#f2b544;
--me:#d8f1ea;--chatbg:#eef3f1;--warn:#a33a12;--r:16px;--shadow:0 1px 2px rgba(16,32,28,.06),0 8px 24px rgba(16,32,28,.06)}
*{box-sizing:border-box}html,body{height:100%}
body{margin:0;font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;color:var(--ink);background:var(--bg);display:flex;flex-direction:column}
button,input{font:inherit}a{color:var(--brand)}
/* header */
header{background:#fff;border-bottom:1px solid var(--line);padding:10px 22px;display:flex;align-items:center;gap:12px}
.logo{width:36px;height:36px;border-radius:10px}
.brand b{display:block;font-size:17px;letter-spacing:.2px}.brand span{font-size:12.5px;color:var(--muted)}
.tabs{margin-left:auto;display:none;background:var(--bg);border:1px solid var(--line);border-radius:999px;padding:3px}
.tabs button{border:0;background:transparent;color:var(--muted);padding:6px 16px;border-radius:999px;cursor:pointer;font-weight:600;font-size:14px}
.tabs button.on{background:#fff;color:var(--deep);box-shadow:0 1px 3px rgba(0,0,0,.08)}
.logout{display:none;margin-left:10px;border:1px solid var(--line);background:#fff;color:var(--muted);border-radius:999px;padding:7px 14px;font-weight:600;font-size:13.5px;cursor:pointer}
.logout:hover{color:var(--deep);border-color:var(--brand)}
.newuser{display:none;margin-top:14px;background:none;border:0;color:var(--brand);font-weight:600;font-size:13.5px;cursor:pointer;padding:0;text-align:left}
main{flex:1;display:flex;justify-content:center;padding:28px 18px;min-height:0}
/* sign-in */
#login{width:100%;max-width:940px;display:grid;grid-template-columns:1.05fr 1fr;background:#fff;border-radius:22px;overflow:hidden;box-shadow:var(--shadow);border:1px solid var(--line);margin:auto 0}
.hero{background:linear-gradient(150deg,var(--brand),var(--deep));color:#fff;padding:40px 38px;display:flex;flex-direction:column;gap:18px}
.hero img{width:64px;height:64px;border-radius:16px;box-shadow:0 6px 18px rgba(0,0,0,.18)}
.hero h1{font-size:26px;line-height:1.25;margin:0}.hero p{margin:0;opacity:.88}
.hero ul{list-style:none;margin:6px 0 0;padding:0;display:grid;gap:11px}
.hero li{display:flex;gap:10px;align-items:flex-start;font-size:14.5px}
.hero li i{flex:none;width:22px;height:22px;border-radius:50%;background:var(--gold);color:var(--deep);font-style:normal;font-weight:800;font-size:13px;display:grid;place-items:center;margin-top:1px}
.form{padding:44px 40px;display:flex;flex-direction:column;justify-content:center}
.form h2{margin:0 0 6px;font-size:24px}.form .sub{color:var(--muted);margin:0 0 26px}
label{font-weight:600;font-size:14px;margin-bottom:7px;display:block}
.pw{position:relative}.pw input{width:100%;padding:13px 76px 13px 14px;border:1.5px solid var(--line);border-radius:12px;font-size:15.5px;outline:none;transition:border-color .15s,box-shadow .15s}
.pw input:focus{border-color:var(--brand);box-shadow:0 0 0 4px var(--tint)}
.pw button{position:absolute;right:8px;top:50%;transform:translateY(-50%);border:0;background:transparent;color:var(--brand);font-weight:600;font-size:13px;cursor:pointer;padding:6px 8px}
.err{color:var(--warn);font-size:13.5px;min-height:22px;margin:8px 0 4px}
.btn{background:var(--brand);color:#fff;border:0;border-radius:12px;padding:13px 18px;font-size:15.5px;font-weight:600;cursor:pointer;transition:background .15s}
.btn:hover{background:var(--deep)}.btn:disabled{opacity:.55;cursor:default}
.fine{color:var(--muted);font-size:12.5px;margin:18px 0 0}
.disc{margin-top:16px;border-top:1px solid var(--line);padding-top:14px;font-size:12.5px;color:var(--muted)}
.disc b{color:var(--ink)}.disc ul{margin:6px 0 8px;padding-left:18px}.disc li{margin:3px 0}.disc a{font-weight:600}
/* chat */
#app{display:none;width:100%;max-width:1120px;gap:20px;min-height:0}
aside{width:290px;flex:none;display:flex;flex-direction:column;gap:10px;overflow:auto}
aside h3{margin:2px 4px 2px;font-size:13px;text-transform:uppercase;letter-spacing:.6px;color:var(--muted)}
.scn{text-align:left;background:#fff;border:1px solid var(--line);border-radius:14px;padding:11px 13px;cursor:pointer;transition:border-color .15s,transform .1s}
.scn:hover{border-color:var(--brand);transform:translateY(-1px)}.scn b{display:block;font-size:14.5px}.scn span{color:var(--muted);font-size:12.8px}
.scn.flag{border-color:var(--gold);background:#fffaf0}.scn.flag b:after{content:"Flagship";margin-left:8px;font-size:11px;background:var(--gold);color:#4a3200;border-radius:999px;padding:1px 8px;vertical-align:2px}
.phone{flex:1;display:flex;flex-direction:column;background:#fff;border:1px solid var(--line);border-radius:22px;box-shadow:var(--shadow);overflow:hidden;min-height:0;height:calc(100vh - 140px);min-height:460px}
.ph{display:flex;align-items:center;gap:11px;padding:12px 16px;border-bottom:1px solid var(--line)}
.ph img{width:38px;height:38px;border-radius:50%}.ph b{display:block;font-size:15px}
.ph span{font-size:12.5px;color:var(--muted)}.ph span:before{content:"";display:inline-block;width:7px;height:7px;border-radius:50%;background:#22a06b;margin-right:6px;vertical-align:1px}
.ph .reset{margin-left:auto;border:1px solid var(--line);background:#fff;border-radius:999px;padding:5px 12px;font-size:13px;color:var(--muted);cursor:pointer}
#log{flex:1;overflow:auto;padding:18px 16px;background:var(--chatbg)}
.row{display:flex;margin:5px 0}.row.me{justify-content:flex-end}
.bubble{max-width:min(78%,560px);padding:9px 13px;border-radius:16px 16px 16px 4px;background:#fff;box-shadow:0 1px 1px rgba(0,0,0,.06);white-space:pre-wrap;word-wrap:break-word}
.me .bubble{background:var(--me);border-radius:16px 16px 4px 16px}
.acts{display:flex;flex-direction:column;margin:9px -13px -9px;border-top:1px solid var(--line)}
.acts button{border:0;border-bottom:1px solid var(--line);background:transparent;color:var(--brand);font-weight:600;padding:9px 12px;cursor:pointer;font-size:14px}
.acts button:last-child{border-bottom:0;border-radius:0 0 16px 4px}.acts button:hover{background:var(--tint)}
.menu{margin:9px -13px -9px;border-top:1px solid var(--line)}
.menu div{padding:9px 14px;border-bottom:1px solid var(--line);cursor:pointer}.menu div:last-child{border-bottom:0}
.menu div:hover{background:var(--tint)}.menu b{display:block;font-size:14px;color:var(--deep)}.menu small{color:var(--muted);font-size:12.5px}
.agent{font-size:11.5px;color:var(--muted);margin:3px 0 12px 6px}.agent span{background:#fff;border:1px solid var(--line);color:var(--deep);border-radius:999px;padding:1px 9px}
.file{display:inline-flex;gap:6px;margin-top:9px;font-weight:600;color:var(--brand);text-decoration:none;background:var(--tint);border-radius:10px;padding:6px 10px}
.draftbar{display:flex;justify-content:flex-end;gap:8px;max-width:min(78%,560px);margin:6px 0 10px}
.draftbar button{display:inline-flex;align-items:center;gap:6px;background:#fff;border:1px solid var(--line);color:var(--deep);border-radius:999px;padding:6px 13px;font-size:13px;font-weight:600;cursor:pointer}
.draftbar button:hover{border-color:var(--brand);background:var(--tint)}
.evalhead{display:flex;align-items:center;gap:14px;flex-wrap:wrap}.evalhead h3{margin:0}
.evalscore{font-size:30px;font-weight:700;color:var(--deep)}.evalmeta{color:var(--muted);font-size:13px}
#runEval{margin-left:auto;padding:9px 16px;font-size:14px}.evalfail{color:var(--warn);font-size:13px;margin-top:6px}
.typing{display:inline-flex;gap:4px;background:#fff;border-radius:16px;padding:12px 14px;margin:5px 0}
.typing i{width:7px;height:7px;border-radius:50%;background:#9bb0aa;animation:b 1.2s infinite}.typing i:nth-child(2){animation-delay:.15s}.typing i:nth-child(3){animation-delay:.3s}
@keyframes b{0%,60%,100%{opacity:.35;transform:translateY(0)}30%{opacity:1;transform:translateY(-3px)}}
form#bar{display:flex;gap:8px;align-items:center;padding:10px 12px;border-top:1px solid var(--line);background:#fff}
#text{flex:1;padding:11px 16px;border:1.5px solid var(--line);border-radius:999px;font-size:15px;outline:none}#text:focus{border-color:var(--brand)}
.icon{flex:none;background:#fff;border:1px solid var(--line);border-radius:50%;width:42px;height:42px;cursor:pointer;font-size:17px}
.icon:hover{background:var(--tint)}#sendBtn{border-radius:999px;padding:11px 18px}
.note{font-size:12px;color:var(--muted);text-align:center;padding:6px 12px 10px;background:#fff}
/* impact */
#impact{display:none;width:100%;max-width:1000px}
.panel{background:#fff;border:1px solid var(--line);border-radius:22px;box-shadow:var(--shadow);padding:28px}
.panel h2{margin:0 0 4px}.panel p.sub{color:var(--muted);margin:0 0 18px;font-size:14px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:12px;margin:0 0 24px}
.stat{background:var(--bg);border-radius:14px;padding:14px 16px}.stat b{font-size:26px;display:block;color:var(--deep)}.stat span{color:var(--muted);font-size:13px}
.bars h3,.panel h3{font-size:15px;margin:0 0 10px}
.bar{display:grid;grid-template-columns:170px 1fr 48px;align-items:center;gap:10px;margin:7px 0;font-size:13.5px}
.bar div{background:var(--bg);border-radius:6px;height:12px;overflow:hidden}.bar div i{display:block;height:100%;background:var(--brand);border-radius:6px}
.bar b{text-align:right;font-weight:600}
.costbox{margin-top:22px;border-top:1px solid var(--line);padding-top:18px}
.evalbox{margin-top:22px;background:var(--tint);border-radius:14px;padding:14px 16px;font-size:14px}
@media (max-width:860px){#login{grid-template-columns:1fr}.hero{padding:24px 24px 22px;gap:12px}.hero h1{font-size:21px}.hero ul,.hero p{display:none}.hero img{width:48px;height:48px}.form{padding:26px 24px}
 #loc{display:none}.icon{width:38px;height:38px}#sendBtn{padding:10px 14px}#text{min-width:0}
 #app{flex-direction:column}aside{width:auto;flex-direction:row;overflow-x:auto;padding-bottom:4px}aside h3{display:none}
 .scn{flex:none;width:200px}.phone{height:calc(100vh - 250px)}.brand span{display:none}main{padding:16px 10px}}
table.loaded{width:100%;border-collapse:collapse;margin-top:12px;font-size:14px}table.loaded td,table.loaded th{text-align:left;padding:6px 8px;border-bottom:1px solid rgba(0,0,0,.08)}</style></head><body>
<header><img class="logo" src="data:image/png;base64,__ICON__" alt="">
<div class="brand"><b>Rafiq</b><span>AI employment protection agent for workers in the UAE</span></div>
<div class="tabs" id="tabs"><button id="tChat" class="on">Chat</button><button id="tImpact">Impact</button></div>
<button class="logout" id="logout" type="button" title="Sign out of this browser">Log out</button></header>
<main>
<section id="login">
 <div class="hero"><img src="data:image/png;base64,__ICON__" alt="Rafiq">
  <h1>Your pay, contract and rights at work, checked in one chat.</h1>
  <p>Rafiq helps migrant workers in the UAE spot unpaid wages, unfair contracts and risky job offers, and take the next step safely.</p>
  <ul><li><i>✓</i>Wage check: find a potential shortfall and prepare a complaint</li>
   <li><i>✓</i>Contract Shield: compare the offer with the contract</li>
   <li><i>✓</i>Overtime calculator and job offer checks</li>
   <li><i>✓</i>Free legal help, in the worker's own language</li></ul>
 </div>
 <div class="form">
  <h2 id="lhead">Welcome to Rafiq</h2>
  <p class="sub" id="lsub">Sign in to try Rafiq in your browser. It's the same agent that runs on WhatsApp and Telegram.</p>
  <label for="code">Password</label>
  <div class="pw"><input id="code" type="password" autocomplete="current-password" placeholder="Enter the password">
   <button type="button" id="show" aria-label="Show password">Show</button></div>
  <div class="err" id="lerr" role="alert"></div>
  <button class="btn" id="go">Open the demo →</button>
  <button type="button" class="newuser" id="newuser">Not you? Start as a new user</button>
  <p class="fine">Don't have a password? Ask the Rafiq team. Your session stays private to this browser.</p>
  <div class="disc"><b>Before you start</b>
   <ul><li>Rafiq gives <b>guidance, not legal advice</b>, and is not a government service. MOHRE (80084) decides any dispute.</li>
   <li>It never contacts your employer, agency or any office for you. You decide what to send.</li>
   <li>It saves only what you choose to tell it, encrypted. Our chat is kept for 24 hours. You can see or delete your data at any time.</li></ul>
   <a href="/privacy" target="_blank" rel="noopener">Privacy policy</a></div>
 </div>
</section>
<section id="app">
 <aside><h3>Try a scenario</h3><div id="starters" style="display:contents"></div></aside>
 <div class="phone">
  <div class="ph"><img src="data:image/png;base64,__ICON__" alt=""><div><b>Rafiq</b><span>Employment protection agent</span></div>
   <button class="reset" id="hi" type="button">Say hi</button></div>
  <div id="log"></div>
  <form id="bar"><button type="button" class="icon" id="att" title="Send a photo or PDF. Type your question first and it goes with the file.">📎</button>
   <button type="button" class="icon" id="loc" title="Share a sample location">📍</button>
   <input id="text" autocomplete="off" placeholder="Type a message… (type a question, then 📎 to send it with a file)"><button class="btn" id="sendBtn">Send</button>
   <input id="file" type="file" accept="image/jpeg,image/png,application/pdf" hidden></form>
  <div class="note">Guidance, not legal advice · same agent and safety checks as on WhatsApp and Telegram · <a href="/privacy" target="_blank" rel="noopener">Privacy</a></div>
 </div>
</section>
<section id="impact"><div class="panel"><h2>Impact so far</h2>
 <p class="sub">Totals from the audit log, which never stores message text or personal data. Live users and demo sessions are counted separately.</p>
 <div class="grid" id="stats"></div><div class="bars"><h3>Messages by agent</h3><div id="agents"></div></div>
 <div class="costbox"><h3>Cost per conversation</h3><p class="sub" style="margin:0 0 12px">Every AI call is priced and logged; most answers come from rules and cost nothing. Totals only, last 30 days.</p>
 <div class="grid" id="costs"></div><div class="evalmeta" id="costNote"></div>
 <h3 style="margin:22px 0 6px">Cost per successful task, everything included</h3>
 <p class="sub" style="margin:0 0 12px">Every cost in the last 30 days, failed runs included, divided by the tasks that worked. Fixed costs are labelled estimates until replaced with bills.</p>
 <div class="grid" id="loaded"></div><table class="loaded" id="loadedLines"></table></div>
 <div class="costbox" id="pilotBox" hidden><h3>Pilot success metric</h3><p class="sub" style="margin:0 0 12px">Decided before the pilot: the share of workers who reach a result (a figure, a document check, a ready draft, an evidence pack or a safety answer). Last 30 days, real workers only; test users are excluded.</p>
 <div class="grid" id="pilot"></div><div class="evalmeta" id="pilotNote"></div></div>
 <div class="costbox" id="simBox" hidden><h3>Simulated workers (AI playing users)</h3><p class="sub" style="margin:0 0 12px">AI personas with different languages, jobs and problems chatted with Rafiq from "hi" onwards, the way a worker would. Labelled simulated: they are not real people.</p>
 <table class="loaded" id="sim"></table><div class="evalmeta" id="simNote"></div></div>
 <div class="costbox" id="scaleBox" hidden><h3>Many people at once</h3><p class="sub" style="margin:0 0 12px">Latest load test: synthetic people signing up and using Rafiq at the same moment, through the same queue, workers and database as WhatsApp.</p>
 <div class="grid" id="scale"></div><div class="evalmeta" id="scaleNote"></div></div>
 <div class="evalbox"><div class="evalhead"><h3>Evaluation</h3><span class="evalscore" id="evalScore"></span>
 <button class="btn" id="runEval" type="button">Run the evaluation now</button></div>
 <div class="evalmeta" id="evalMeta"></div><div class="evalfail" id="evalFail"></div>
 <p style="margin:8px 0 0"><a href="/demo/api/tests" target="_blank" rel="noopener">See every test case and its result →</a></p>
 <p class="evalmeta" style="margin:8px 0 0">Labelled test conversations run through the full agent: security checks, routing, the specialist that answers, and the output guard. Each case runs 3 times and only counts as passed if it passed every time. It runs on a separate test database with no AI calls, so real users and costs are never touched.</p></div></div></section>
</main>
<script>
const AGENTS={orchestrator:"Orchestrator",employment:"Employment agent",protection:"Protection agent",life_admin:"Life admin agent",financial:"Financial agent",wellbeing:"Wellbeing agent"};
const STARTERS=[
 ["Short salary","Promised AED 1,800, paid AED 1,000","My employer was supposed to pay me AED 1,800, but I only received AED 1,000. What can I do?",1],
 ["Overtime","Work out what extra hours should pay","overtime calculator"],
 ["Offer vs contract","Spot what changed between the two","contract check"],
 ["Check a job offer","Visa fees to an agent, visit visa…","Hotel job in Dubai, salary AED 3000, pay KES 50,000 visa fee to agent before travel, come on visit visa, send your passport copy"],
 ["Exploitation warning","Unpaid for two months, told she can't leave","My employer has not paid me for two months, and he says I cannot leave until I repay my recruitment fee."],
 ["Status check","Quick check of where she stands","status check"],
 ["Do it for me","Letters, reminders and case files","do it for me"]];
const $=id=>document.getElementById(id);let busy=false;
function esc(s){return s.replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}
function fmt(s){let h=esc(s).replace(/\*([^*\n]{1,300}?)\*/g,"<b>$1</b>").replace(/(^|[^\w\/])_([^_\n]{1,500}?)_(?!\w)/g,"$1<i>$2</i>");
 return h.replace(/https:\/\/[^\s<]+/g,u=>`<a href="${u}" target="_blank" rel="noopener noreferrer">${u}</a>`)}
function scroll(){$("log").scrollTop=1e9}
function add(html,me){const r=document.createElement("div");r.className="row"+(me?" me":"");const b=document.createElement("div");b.className="bubble";b.innerHTML=html;r.appendChild(b);$("log").appendChild(r);scroll();return b}
function copyText(text,btn){const done=()=>{const o=btn.textContent;btn.textContent="✓ Copied";setTimeout(()=>btn.textContent=o,1600)};
 if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(text).then(done,()=>fallbackCopy(text,done))}else fallbackCopy(text,done)}
function fallbackCopy(text,done){const ta=document.createElement("textarea");ta.value=text;ta.style.position="fixed";ta.style.opacity="0";document.body.appendChild(ta);ta.select();try{document.execCommand("copy");done()}catch(e){}ta.remove()}
function openWord(text,title){const body=esc(text).split("\n").map(l=>l?"<p>"+l+"</p>":"<p>&nbsp;</p>").join("");
 const html='<html xmlns:o="urn:schemas-microsoft-com:office:office" xmlns:w="urn:schemas-microsoft-com:office:word" xmlns="http://www.w3.org/TR/REC-html40"><head><meta charset="utf-8"><title>'+esc(title)+'</title><style>body{font-family:Calibri,Arial,sans-serif;font-size:12pt}p{margin:0 0 6pt}</style></head><body>'+body+'</body></html>';
 const a=document.createElement("a");a.href=URL.createObjectURL(new Blob(["\ufeff",html],{type:"application/msword"}));a.download=(title||"Rafiq draft").replace(/[^\w \-]+/g,"")+".doc";document.body.appendChild(a);a.click();setTimeout(()=>{URL.revokeObjectURL(a.href);a.remove()},1000)}
function render(rep){const b=add(fmt(rep.text||""),false);
 if(rep.draft){const bar=document.createElement("div");bar.className="draftbar";
  const c=document.createElement("button");c.type="button";c.textContent="⧉ Copy";c.onclick=()=>copyText(rep.text||"",c);
  const w=document.createElement("button");w.type="button";w.textContent="⬇ Open in Word";w.onclick=()=>openWord(rep.text||"",rep.draft.title);
  bar.appendChild(c);bar.appendChild(w);$("log").appendChild(bar)}
 if(rep.buttons&&rep.buttons.length){const c=document.createElement("div");c.className="acts";rep.buttons.forEach(x=>{const k=document.createElement("button");k.type="button";k.textContent=x.title;k.onclick=()=>post({button_id:x.id},x.title);c.appendChild(k)});b.appendChild(c)}
 if(rep.menu){const m=document.createElement("div");m.className="menu";rep.menu.rows.forEach(x=>{const d=document.createElement("div");d.innerHTML="<b>"+esc(x.title)+"</b>"+(x.description?"<small>"+esc(x.description)+"</small>":"");d.onclick=()=>post({button_id:x.id},x.title);m.appendChild(d)});b.appendChild(m)}
 if(rep.file){const a=document.createElement("a");a.className="file";a.download=rep.file.name;a.href="data:"+rep.file.mime+";base64,"+rep.file.b64;a.textContent="⬇ "+rep.file.name;b.appendChild(document.createElement("br"));b.appendChild(a)}}
async function post(body,shown){if(busy)return;busy=true;$("sendBtn").disabled=true;if(shown)add(esc(shown),true);
 const t=document.createElement("div");t.className="typing";t.innerHTML="<i></i><i></i><i></i>";$("log").appendChild(t);scroll();
 try{const r=await fetch("/demo/api/send",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body),credentials:"same-origin"});
  t.remove();if(r.status===401){location.reload();return}const j=await r.json().catch(()=>null);
  if(!j){add("Rafiq couldn't answer just now (error "+r.status+"). Please try again in a moment.",false);return}
  if(!r.ok){add(esc(j.detail||"Something went wrong"),false);return}
  (j.replies||[]).forEach(render)}
 catch(e){t.remove();add("Network problem, please try again.",false)}finally{busy=false;$("sendBtn").disabled=false;scroll()}}
$("bar").onsubmit=e=>{e.preventDefault();const v=$("text").value.trim();if(!v)return;$("text").value="";post({text:v},v)};
$("att").onclick=()=>$("file").click();
$("file").onchange=()=>{const f=$("file").files[0];if(!f)return;if(f.size>3e6){add("That file is over 3 MB.",false);return}
 const cap=$("text").value.trim();$("text").value="";        // anything typed goes with the file, like a WhatsApp caption
 const rd=new FileReader();rd.onload=()=>post({file_b64:String(rd.result).split(",")[1],text:cap||null},"📎 "+f.name+(cap?"\n"+cap:""));rd.readAsDataURL(f);$("file").value=""};
$("loc").onclick=()=>post({latitude:25.2048,longitude:55.2708},"📍 Sample location (Dubai)");
$("hi").onclick=()=>post({text:"hi"},"hi");
STARTERS.forEach(([l,d,v,flag])=>{const k=document.createElement("button");k.type="button";k.className="scn"+(flag?" flag":"");k.innerHTML="<b>"+esc(l)+"</b><span>"+esc(d)+"</span>";k.onclick=()=>post({text:v},v);$("starters").appendChild(k)});
function showApp(){$("login").style.display="none";$("app").style.display="flex";$("tabs").style.display="flex";$("logout").style.display="inline-block"}
function returningView(on){$("lhead").textContent=on?"Welcome back":"Welcome to Rafiq";
 $("lsub").textContent=on?"Sign in to continue where you left off. Rafiq remembers your details on this browser.":"Sign in to try Rafiq in your browser. It's the same agent that runs on WhatsApp and Telegram.";
 $("newuser").style.display=on?"block":"none"}
(async()=>{try{const r=await fetch("/demo/api/session",{credentials:"same-origin"});const j=await r.json();
 if(j.signed_in){showApp();post({text:"hi"},"hi")}else returningView(j.returning)}catch(e){}})();
$("logout").onclick=async()=>{await fetch("/demo/api/logout",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}",credentials:"same-origin"}).catch(()=>{});location.reload()};
$("newuser").onclick=async()=>{await fetch("/demo/api/logout",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({forget:true}),credentials:"same-origin"}).catch(()=>{});returningView(false);$("code").focus()};
$("show").onclick=()=>{const i=$("code"),s=i.type==="password";i.type=s?"text":"password";$("show").textContent=s?"Hide":"Show";i.focus()};
$("go").onclick=async()=>{$("lerr").textContent="";$("go").disabled=true;
 try{const r=await fetch("/demo/api/login",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({code:$("code").value}),credentials:"same-origin"});
  if(r.ok){showApp();post({text:"hi"},"hi")}else{const j=await r.json().catch(()=>({}));$("lerr").textContent=j.detail||"That password isn't right"}}
 catch(e){$("lerr").textContent="Network problem, please try again."}finally{$("go").disabled=false}};
$("code").addEventListener("keydown",e=>{if(e.key==="Enter")$("go").click()});
async function impact(){const r=await fetch("/demo/api/impact",{credentials:"same-origin"});if(!r.ok){$("stats").innerHTML="<p class='sub'>Sign in first.</p>";return}
 const j=await r.json(),a=j.all_time;let h=`<div class="stat"><b>${a.workers}</b><span>Workers using Rafiq</span></div><div class="stat"><b>${a.demo_sessions}</b><span>Demo sessions</span></div>`;
 a.metrics.forEach(m=>h+=`<div class="stat"><b>${m.value}</b><span>${esc(m.label)}</span></div>`);$("stats").innerHTML=h;
 const max=Math.max(1,...Object.values(a.agents));$("agents").innerHTML=Object.entries(a.agents).map(([k,v])=>`<div class="bar"><span>${esc(AGENTS[k]||k)}</span><div><i style="width:${Math.round(100*v/max)}%"></i></div><b>${v}</b></div>`).join("")||"<p class='sub'>No messages yet.</p>";
 showEval(j.eval);showCosts(j.costs);showLoaded(j.costs&&j.costs.loaded);showScale(j.scale);showPilot(j.pilot);showSim(j.sim)}
function usd(v){if(!v)return"$0";if(v<0.0001)return"$"+Number(v.toPrecision(2)).toFixed(6).replace(/0+$/,"");return v<0.01?"$"+v.toFixed(4):"$"+v.toFixed(2)}
function showCosts(c){if(!c){$("costs").innerHTML="";return}
 const share=c.tasks?Math.round(100*c.rules_only_tasks/c.tasks):0;
 $("costs").innerHTML=[[usd(c.cost_per_task_usd),"Average AI cost per message"],[usd(c.cost_per_ai_task_usd),"When the AI is used"],
  [share+"%","Answered by rules ($0)"],[c.tasks.toLocaleString(),"Messages handled"],[usd(c.cost_usd),"Total AI cost"],
  [c.avg_ms.toLocaleString()+" ms","Average reply time"]].map(([v,l])=>`<div class="stat"><b>${v}</b><span>${l}</span></div>`).join("");
 $("costNote").textContent=`Model ${c.model} at $${c.price_in}/M input and $${c.price_out}/M output tokens. Hard cap: $${c.daily_budget_usd} a day for the whole service; after that Rafiq answers with rules only until midnight.`}
function showLoaded(L){if(!L){$("loaded").innerHTML="";$("loadedLines").innerHTML="";return}
 const per=L.per_successful_task_usd==null?"–":"$"+L.per_successful_task_usd.toFixed(3);
 $("loaded").innerHTML=[[per,"Per successful task today"],[Math.round(100*L.success_rate)+"%","Tasks that succeeded"],
  ["$"+L.at_1000_tasks_usd.toFixed(3),"Per task at 1,000 a month"],["$"+L.at_10000_tasks_usd.toFixed(3),"Per task at 10,000 a month"]]
  .map(([v,l])=>`<div class="stat"><b>${v}</b><span>${l}</span></div>`).join("");
 $("loadedLines").innerHTML="<tr><th>Cost line (30 days)</th><th>USD</th><th></th></tr>"+L.lines.map(x=>`<tr><td>${x.name}</td><td>$${x.usd.toFixed(x.usd<1?4:2)}</td><td>${x.basis}</td></tr>`).join("")
  +`<tr><td><b>Total</b></td><td><b>$${L.total_usd.toFixed(2)}</b></td><td></td></tr>`}
function showPilot(p){if(!p||!p.active_workers){$("pilotBox").hidden=true;return}$("pilotBox").hidden=false;
 $("pilot").innerHTML=[[p.workers_with_result+" of "+p.active_workers,"Workers who reached a result"],
  [p.share==null?"–":Math.round(100*p.share)+"%","Success rate"],[p.results,"Results in total"],
  [p.median_minutes_to_first_result==null?"–":p.median_minutes_to_first_result+" min","New worker: first message to first result (median)"]]
  .map(([v,l])=>`<div class="stat"><b>${v}</b><span>${l}</span></div>`).join("");
 $("pilotNote").textContent=Object.entries(p.by_kind||{}).map(([k,v])=>k+": "+v).join(" · ")}
function showSim(x){if(!x||!x.rows){$("simBox").hidden=true;return}$("simBox").hidden=false;
 $("sim").innerHTML="<tr><th>Persona (simulated)</th><th>Result reached</th><th>Turns</th></tr>"+x.rows.map(r=>`<tr><td>${r.persona}</td><td>${r.reached?"✅ "+(r.outcomes||[]).join(", "):"❌ not yet"}</td><td>${r.turns}</td></tr>`).join("");
 $("simNote").textContent=`${x.reached} of ${x.personas} simulated workers reached a result; median ${x.median_turns} turns; "didn't understand" replies: ${x.stuck_replies}. Ran ${ago(x.ran_at)}.`}
function showScale(x){if(!x){$("scaleBox").hidden=true;return}$("scaleBox").hidden=false;
 $("scale").innerHTML=[[x.users.toLocaleString(),"People at once"],[x.messages.toLocaleString(),"Messages handled"],
  [x.msgs_per_s+"/s","Throughput"],[x.median_s+" s","Median reply time"],[x.p95_s+" s","95% of replies within"],
  [(100*x.error_rate).toFixed(1)+"%","Errors"]].map(([v,l])=>`<div class="stat"><b>${v}</b><span>${l}</span></div>`).join("");
 $("scaleNote").textContent="Ran "+ago(x.ran_at)+" on "+(x.workers?x.workers+" worker"+(x.workers>1?"s":""):"the live server")+". Scripted messages answered by rules, so reply times leave out AI thinking time (about 1 to 3 s when the AI is used). More capacity = more workers, no code changes."}
function ago(iso){if(!iso)return"";const m=Math.round((Date.now()-Date.parse(iso))/60000);return m<1?"just now":m<60?m+" min ago":m<1440?Math.round(m/60)+" h ago":Math.round(m/1440)+" days ago"}
function showEval(e){if(!e){$("evalScore").textContent="";$("evalMeta").textContent="No evaluation yet. Run it to see the score.";$("evalFail").textContent="";return}
 const pct=Math.round(100*e.passed/Math.max(1,e.total));$("evalScore").textContent=e.passed+" / "+e.total+" passed ("+pct+"%)";
 $("evalMeta").textContent=e.source==="live"?"Last run "+ago(e.ran_at)+(e.seconds?" · took "+e.seconds+" s":""):"Score from the latest release. Run it to check it live.";
 if(e.runs>1)$("evalMeta").textContent+=" · each case run "+e.runs+" times, "+e.consistent+" of "+e.total+" gave the same result every time";
 $("evalFail").textContent=e.failed&&e.failed.length?"Not passed: "+e.failed.join(", "):""}
$("runEval").onclick=async()=>{const b=$("runEval");b.disabled=true;b.textContent="Running the test conversations…";
 try{const r=await fetch("/demo/api/eval",{method:"POST",credentials:"same-origin"});const j=await r.json().catch(()=>null);
  if(r.ok&&j){showEval(j);if(j.recent)$("evalMeta").textContent+=" (ran recently, so this is that result)"}else $("evalMeta").textContent=(j&&j.detail)||"Couldn't run the evaluation (error "+r.status+")."}
 catch(e){$("evalMeta").textContent="Network problem, please try again."}finally{b.disabled=false;b.textContent="Run the evaluation now"}}
$("tChat").onclick=()=>{$("tChat").className="on";$("tImpact").className="";$("impact").style.display="none";$("app").style.display="flex"};
$("tImpact").onclick=()=>{$("tImpact").className="on";$("tChat").className="";$("app").style.display="none";$("impact").style.display="block";impact()};
</script></body></html>"""

PAGE = _PAGE.replace("__ICON__", ICON_PNG_B64)
