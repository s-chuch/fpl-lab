// Shared utilities for index.html and bacalhau.html — kept in one place so a
// fix (like escaping) only has to be made once instead of drifting between pages.
const TZ="America/Toronto";
function toToronto(s){
  if(s==null||s==="") return "-";
  const raw=String(s).trim();
  if(/\b(EDT|EST)\b/i.test(raw) && !/UTC/i.test(raw)) return raw.replace(/\bUTC\b/g,"").trim()+" (Toronto)";
  let d=null;
  const m=raw.match(/^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})(?::(\d{2}))?\s*(UTC|Z)?$/i);
  if(m) d=new Date(m[1]+"T"+m[2]+":"+(m[3]||"00")+"Z");
  else { const ms=Date.parse(raw); if(!isNaN(ms)) d=new Date(ms); }
  if(!d||isNaN(+d)) return raw;
  return new Intl.DateTimeFormat("en-CA",{timeZone:TZ,weekday:"short",month:"short",day:"numeric",hour:"numeric",minute:"2-digit",hour12:true,timeZoneName:"short"}).format(d);
}
const fmt=n=>n==null?"-":Number(n).toLocaleString();
const sign=n=>n==null?"-":(n>0?"+"+n:String(n));
const cls=n=>n==null?"":n>0?"pos":n<0?"neg":"";
// A price that is missing or not a number shows as a dash instead of throwing (one null cost used to stop the whole page).
const money=(x,d=1)=>x==null||x===""||!isFinite(Number(x))?"–":"£"+Number(x).toFixed(d);
// Every section is built through one of these, so one that fails shows a short note in its own place and the rest of the page still works.
const labNote=(name,what)=>`<div class="card"><h2>${esc(name)}</h2><p class="note" data-keep>${what||"This section could not be shown: its data is incomplete. It should return with the next refresh."}</p></div>`;
function labSafe(name,fn){ try{ const h=fn(); return h==null?"":h; }catch(e){ console.warn("section failed: "+name,e); return labNote(name); } }
function labInto(id,name,fn){ const el=document.getElementById(id); if(el) el.innerHTML=labSafe(name,fn); }
function labTry(name,fn,...ids){ try{ return fn(); }catch(e){ console.warn("section failed: "+name,e); ids.forEach(id=>{ const el=document.getElementById(id); if(el&&!el.innerHTML.trim()) el.innerHTML=labNote(name); }); } }
// Escape untrusted text (scraped article titles, X posts, other managers' FPL
// team/league names) before it goes into innerHTML — none of it is ours to trust.
function esc(s){return String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));}
function safeHref(u){try{const p=new URL(String(u||""),location.href);if(p.protocol==="http:"||p.protocol==="https:")return p.href;}catch(e){}return "#";}
// Player name + club folded into one cell, club stacked on its own line
// below the name ("Groß" / "(BHA)") — used by every compact player table
// so Club doesn't need its own column everywhere.
function nameCell(name,club){return `${esc(name)}${club?`<br><span style="color:var(--muted);font-size:10px">(${esc(club)})</span>`:""}`;}
function trNet(t){const n=Number(String(t&&t.net!=null?t.net:0).replace("+",""));return Number.isFinite(n)?n:0;}
// Rival gap-trend/chip/fixture note for the Leagues tab. pronoun="you" (index.html,
// your own decisions) or "they" (bacalhau.html, auditing someone else's squad) —
// same underlying refresh.py data (build_tactics' rival_ctx), just the wording.
function trendNote(gt, pronoun, gap){
  const subj=pronoun==="they"?"they":"you", obj=pronoun==="they"?"them":"you";
  if(gt==null) return null;
  if(gt===0) return "even with "+obj+" last GW";
  // gt = our last-GW points minus the rival's; gap > 0 = the rival is ahead, gap < 0 = the rival is behind
  if(gap!=null&&gap<0) return gt>0?subj+" stretched the lead by "+gt+" last GW":"they closed "+(-gt)+" last GW";
  return gt>0?subj+" closed "+gt+" last GW":"they gained "+(-gt)+" on "+obj+" last GW";
}
function rivalExtra(card, pronoun){
  if(!card) return "";
  const bits=[];
  const tn=trendNote(card.gap_trend, pronoun, card.gap); if(tn) bits.push(tn);
  if(card.chips_used&&card.chips_used.length) bits.push("used "+card.chips_used.join(", "));
  if(card.fixture) bits.push(card.fixture.label.toLowerCase()+" fixtures ("+card.fixture.avg_fdr+")");
  return bits.length?` <span class="note">— ${esc(bits.join(", "))}</span>`:"";
}
const NEWS_ALIAS=[["de cuyper","De Cuyper"],["decuyper","De Cuyper"],["joao pedro","João Pedro"],["joão pedro","João Pedro"],["szoboszlai","Szoboszlai"],["szobos","Szoboszlai"],["b.fernandes","B.Fernandes"],["fernandes","B.Fernandes"],["calvert-lewin","Calvert-Lewin"],["gakpo","Gakpo"],["isak","Isak"],["rogers","Rogers"],["palmer","Palmer"],["haaland","Haaland"],["wissa","Wissa"],["shaw","Shaw"],["gibbs-white","Gibbs-White"],["gibbs white","Gibbs-White"],["gvardiol","Gvardiol"],["saka","Saka"]];
function normTxt(s){return String(s||"").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g,"");}
// news.js themes older than 72 hours are not used (the Python side ignores them too): age in hours / days, or null when undated
function newsAgeHours(N){const t=new Date(String((N||{}).generated_at||"").replace(" UTC","Z").replace(" ","T")).getTime(); return isNaN(t)?null:(Date.now()-t)/3600000;}
function newsAgeDays(N){const h=newsAgeHours(N); return h==null?null:Math.floor(h/24);}
function newsStale(N){const h=newsAgeHours(N); return h==null||h>72;}
function agreedPool(){const N=window.FPL_NEWS||{}; if(newsStale(N)) return []; return (N.agreed||[]).map(x=>({text:x.text,from:"News",player:x.player,club:x.club,tags:(((window.FPL_DATA||{}).news_players||{})[String(x.id)]||{}).tags||x.tags,sources:x.sources,verdict:String(x.verdict||"").split(" (")[0],llm:(x.llm||{}).verdict}));}
function namesInText(text){const t=normTxt(text), hits=[]; for(const [key,name] of NEWS_ALIAS){ if(t.includes(normTxt(key)) && !hits.includes(name)) hits.push(name);} return hits;}
// news_scrape.py now discovers trending players dynamically and tags each theme
// with the exact player it found (it.player), rather than the page having to
// re-derive a name from free text via the fixed NEWS_ALIAS list below. Prefer
// that structured field; fall back to NEWS_ALIAS matching for X items (X live
// ingest and manual seeds are curated free text and don't carry a player field).
const CHIP_LABELS={bboost:"Bench Boost","3xc":"Triple Captain",freehit:"Free Hit",wildcard:"Wildcard"};
function fmtCountdown(ms){
  if(ms<=0) return "Locked";
  const s=Math.floor(ms/1000);
  const d=Math.floor(s/86400), h=Math.floor(s%86400/3600), m=Math.floor(s%3600/60), sec=s%60;
  // Always includes seconds, even at day-scale — without them, a tick every
  // 1000ms is invisible for minutes at a time and reads as frozen rather
  // than live (this was reported as "not counting down" for a far-off GW).
  if(d>0) return d+"d "+h+"h "+m+"m "+sec+"s";
  if(h>0) return h+"h "+m+"m "+sec+"s";
  return m+"m "+sec+"s";
}
// The next not-yet-passed deadline, from plan.upcoming (already carries a raw
// UTC timestamp per GW) — the countdown ticks off the real clock, so it stays
// accurate between refreshes even though the rest of the page is a snapshot.
function nextDeadline(D){
  const up=(D.plan&&D.plan.upcoming)||[];
  const next=up.find(u=>u.deadline_utc && !u.deadline_passed);
  if(!next) return null;
  const ts=Date.parse(next.deadline_utc);
  if(isNaN(ts)) return null;
  return {gw:next.gw, ts, label:next.deadline||""};
}
// The one answer to "which transfers this gameweek", used by every card that states a move: the model plan's moves (planner.py), and the
// moves you logged yourself for the same gameweek (log-transfers), which win where they exist.
function planMoves(D){
  const PL=D.planner||{}, s0=(PL.steps||[])[0]||{}, tr=(D.plan||{}).transfer||{};
  const follow=(PL.steps||[]).length?(PL.recommend==="follow"&&(s0.moves||[]).length>0):!!tr.move;
  const moves=!follow?[]:(PL.steps||[]).length?s0.moves.map(m=>({out:m.out,in:m.in})):[{out:tr.move.out,in:tr.move.inn}];
  const V=D.logged_transfers, next=(D.deadline||{}).next_gw;
  const mine=V&&next!=null&&V.gw===next&&(V.moves||[]).length?V:null;
  return {follow, moves, hits:s0.hits||0, logged:mine?mine.moves.map(m=>({out:m.out,in:m.in})):null, lineup:mine?mine.lineup:null};
}
const movesLine=ms=>(ms||[]).map(m=>esc(m.out)+" → "+esc(m.in)).join(", ");
function startDeadlineBanner(D, elId){
  const el=document.getElementById(elId); if(!el) return;
  const nd=nextDeadline(D);
  if(!nd){ el.style.display="none"; return; }
  let timer=null;
  const tick=()=>{
    const ms=nd.ts-Date.now();
    const pm=planMoves(D), move=movesLine(pm.logged||pm.moves);
    const step=((D.planner||{}).steps||[])[0]||{};
    const capName=step.captain?esc(step.captain):"";
    const bits=["GW"+nd.gw];
    if(capName) bits.push("C "+capName);
    if(move) bits.push(move);
    el.innerHTML=`<span>${bits.join(" · ")}</span><b>${esc(fmtCountdown(ms))}</b>`;
    if(ms<=0 && timer) clearInterval(timer);
  };
  tick();
  timer=setInterval(tick,1000);
}
// FPL's own 2026/27 rule change: price changes now land at midnight UK time
// (not the old 1:30am GMT/2:30am BST cutoff). Computed via Intl against
// Europe/London rather than hardcoding a UTC offset, so it stays correct
// across the GMT/BST switch: take "tomorrow" in London as a UTC midnight
// guess, then correct by however many hours London actually is ahead of UTC
// at that instant (0 in GMT, 1 in BST).
function nextLondonMidnight(){
  const now=new Date();
  const ymd=new Intl.DateTimeFormat("en-CA",{timeZone:"Europe/London",year:"numeric",month:"2-digit",day:"2-digit"}).format(now);
  const [y,m,d]=ymd.split("-").map(Number);
  let candidate=Date.UTC(y,m-1,d+1,0,0,0);
  const londonHour=parseInt(new Intl.DateTimeFormat("en-GB",{timeZone:"Europe/London",hour:"2-digit",hour12:false}).format(new Date(candidate)),10);
  candidate-=(londonHour%24)*3600000;
  return candidate;
}
function startPriceCountdown(elId){
  const el=document.getElementById(elId); if(!el) return;
  let nextTs=nextLondonMidnight();
  const tick=()=>{
    let ms=nextTs-Date.now();
    if(ms<=0){ nextTs=nextLondonMidnight(); ms=nextTs-Date.now(); }
    // Instant is fixed by FPL's rule (midnight UK time); label it in the
    // viewer's own timezone rather than UK time, since London/Toronto DST
    // switchover dates don't line up, so a hardcoded clock time would be
    // wrong for a week or two each spring/fall.
    const local=new Intl.DateTimeFormat("en-US",{timeZone:TZ,hour:"numeric",minute:"2-digit",hour12:true,timeZoneName:"short"}).format(new Date(nextTs));
    // "Today"/"Tomorrow" per the viewer's own calendar date, not the UTC one
    // — near midnight Toronto time, the raw UTC date can already have
    // rolled over while it's still "today" locally (or vice versa).
    const dayFmt=d=>new Intl.DateTimeFormat("en-CA",{timeZone:TZ}).format(d);
    const day=dayFmt(new Date(nextTs))===dayFmt(new Date())?"Today":"Tomorrow";
    el.innerHTML=`<span>Next price change (${day} ${esc(local)})</span><b>${esc(fmtCountdown(ms))}</b>`;
  };
  tick();
  setInterval(tick,1000);
}
// Flags a chip active for the live/just-locked GW or already queued for the
// next one, so a chip play surfaces as soon as it's visible instead of only
// on the Chips tab. chips_official has a key per play (chip, and chip_h2 for the second half).
function chipAlertBanner(D){
  const co=D.chips_official||{}, dl=D.deadline||{};
  const targets=new Set([dl.current_gw, dl.next_gw, dl.locked_gw].filter(x=>x!=null));
  const hits=Object.keys(co).filter(k=>CHIP_LABELS[k.replace(/_h2$/,"")] && co[k]!=null && targets.has(co[k])).map(k=>({gw:co[k],label:CHIP_LABELS[k.replace(/_h2$/,"")]}));
  if(!hits.length) return "";
  const team=esc((D.team&&D.team.name)||"Team");
  const lines=hits.map(h=>`${team} played <b>${esc(h.label)}</b> in GW${h.gw}.`).join(" ");
  return `<div class="chip-alert">${lines}</div>`;
}
function newsVsSquad(squadNames, startedNames, clubsByName){
  const have=new Set((squadNames||[]).map(n=>n)); const start=new Set(startedNames||[]); const owned=[], missing=[], fade=[], caps=[];
  for(const it of agreedPool()){
    const t=normTxt(it.text); const names=it.player?[it.player]:namesInText(it.text);
    // classify on the structured verdict, not the text line (its count suffix says "1 captain, 1 fitness/rotation mentions")
    const v=it.llm||({"Leaning buy":"buy","Captain candidate":"captain","Leaning sell / avoid":"sell"})[it.verdict]||null;
    const isFade=it.player?(v==="sell"||v==="avoid"):/fade|sell into|sell /.test(t);
    const isCap=it.player?v==="captain":/captain/.test(t);
    const isIn=it.player?(v==="buy"||v==="captain"):/transfer in|to target|popular forward|priority/.test(t);
    if(isCap) caps.push(it.text);
    if(isFade){ const aboutUnited=it.club==="MUN"||/\bman(?:chester)? (?:utd|united)\b|\bmun\b/.test(t); const startedUnited=aboutUnited?(startedNames||[]).filter(n=>(clubsByName[n]||"")==="MUN"):[]; const hit=names.filter(n=>start.has(n)).concat(startedUnited); const uniq=[...new Set(hit)]; if(uniq.length) fade.push(uniq.join(", ")+" · "+it.text); continue; }
    // Structured fields (it.sources/it.tags) let the Plan-tab card render a
    // real table instead of one paragraph per player — club is only trusted
    // when the item names exactly one player (it.club can't be right for a
    // name pulled from NEWS_ALIAS fallback matching against a multi-name item).
    const mine=names.filter(n=>have.has(n)); const other=names.filter(n=>!have.has(n));
    const club=names.length===1?it.club:null, mentions=(it.sources||[]).length, tags=it.tags||[];
    mine.forEach(n=>owned.push({name:n, club, mentions, tags}));
    if(isIn) other.forEach(n=>missing.push({name:n, club, mentions, tags}));
  }
  return {owned, missing, fade, caps};
}

// Wildcard tab: how the hand-captured wildcard squad (W.xi + W.bench) lines up
// against the other managers' CURRENT squads in the European Super League
// mini-league (id 125784) — what the room owns, what you'd be fading, who you'd
// overlap with. Built from D.leagues.mini[].member_squads (already in the data
// file), excluding the page owner's own row so the room is "the other N".
const ESL_ID=125784;
function eslWildcardCard(WC,D,who){
  const lg=((D&&D.leagues&&D.leagues.mini)||[]).find(l=>l.id===ESL_ID);
  const rivals=((lg&&lg.member_squads)||[]).filter(m=>!m.me);
  const mine=((W&&WC.xi)||[]).concat((W&&WC.bench)||[]);
  if(!rivals.length||!mine.length) return "";
  const n=rivals.length, key=p=>p.name+"|"+p.club;
  const own={}, cap={}, info={};
  rivals.forEach(m=>{
    (m.xi||[]).concat(m.bench||[]).forEach(p=>{own[key(p)]=(own[key(p)]||0)+1;info[key(p)]=p;});
    const c=(m.xi||[]).find(p=>p.name===m.captain);
    if(c) cap[key(c)]=(cap[key(c)]||0)+1;
  });
  const pct=c=>Math.round(100*c/n);
  const diffMax=Math.max(1,Math.floor(n/4));
  const tag=c=>c>=Math.ceil(n/2)?["Template","pos"]:c===0?["Unique","used"]:c<=diffMax?["Differential","mid"]:["Shared",""];
  const myKeys=new Set(mine.map(key));
  const rows=mine.map(p=>({p,c:own[key(p)]||0,cc:cap[key(p)]||0}))
    .sort((a,b)=>b.c-a.c)
    .map(({p,c,cc})=>{const [t,k]=tag(c);
      return `<tr><td>${nameCell(p.name,p.club)}${p.captain?` <span class="pill used">C</span>`:p.vice?` <span class="pill free">VC</span>`:""}</td><td>${c}/${n} (${pct(c)}%)</td><td>${cc||"–"}</td><td><span class="pill ${k}">${t}</span></td></tr>`;}).join("");
  const nTemplate=mine.filter(p=>(own[key(p)]||0)>=Math.ceil(n/2)).length;
  const nDiff=mine.filter(p=>(own[key(p)]||0)<=diffMax).length;
  const missing=Object.keys(own).filter(k=>!myKeys.has(k)&&own[k]>=Math.max(3,Math.ceil(n/3)))
    .sort((a,b)=>own[b]-own[a]).slice(0,8)
    .map(k=>`<li><span class="who">${esc(info[k].name)} (${esc(info[k].club)}) · ${esc(info[k].pos)}</span><div class="detail">${own[k]}/${n} rivals (${pct(own[k])}%) own him${cap[k]?` · captained by ${cap[k]}`:""}</div></li>`).join("");
  const overlaps=rivals.map(m=>{
    const set=new Set((m.xi||[]).concat(m.bench||[]).map(key));
    return {m,shared:mine.filter(p=>set.has(key(p))).length};
  }).sort((a,b)=>(a.m.rank||99)-(b.m.rank||99));
  const avgOverlap=(overlaps.reduce((s,o)=>s+o.shared,0)/overlaps.length).toFixed(1);
  const ovRows=overlaps.map(o=>`<tr><td>${esc(o.m.team)}<br><span style="color:var(--muted);font-size:10px">#${o.m.rank} · ${fmt(o.m.pts)} pts</span></td><td>${o.shared}/${mine.length}</td><td>${esc(o.m.captain||"–")}</td></tr>`).join("");
  const wc=mine.find(p=>p.captain), wcKey=wc&&key(wc);
  const capTally={};rivals.forEach(m=>{if(m.captain)capTally[m.captain]=(capTally[m.captain]||0)+1;});
  const top=Object.entries(capTally).sort((a,b)=>b[1]-a[1])[0];
  const capLine=wc?`<li>Wildcard captain <b>${esc(wc.name)}</b>: ${cap[wcKey]||0} of ${n} rivals captain him${top?` · the room's most-captained is <b>${esc(top[0])}</b> (${top[1]})`:""}</li>`:"";
  return `<div class="card"><h2>${esc(who||"Wildcard")} vs ${esc((lg&&lg.name)||"the European Super League")}</h2><ul class="note-list"><li>Compares the squad above with the other ${n} managers' <b>current</b> squads (their wildcards, if any, aren't visible until they confirm)</li><li><b>${nTemplate}</b> of ${mine.length} picks are template (owned by half the room or more) · <b>${nDiff}</b> are differentials (owned by ${diffMax} or fewer) · average overlap with a rival: <b>${avgOverlap}</b> of ${mine.length}</li>${capLine}</ul><table class="table-compact"><thead><tr><th style="width:36%">Player</th><th style="width:26%">Room owns</th><th style="width:14%">Cap</th><th style="width:24%">Type</th></tr></thead><tbody>${rows}</tbody></table>${missing?`<h3>Room template ${W.notplaying}</h3><ul class="chiplist">${missing}</ul>`:""}<h3>Overlap with each rival</h3><table class="table-compact"><thead><tr><th style="width:50%">Manager</th><th style="width:20%">Shared</th><th style="width:30%">Captain</th></tr></thead><tbody>${ovRows}</tbody></table></div>`;
}

// Remember the open tab across a browser refresh. The URL fragment (#tab=<id>)
// wins, so a refreshed or bookmarked URL reopens the same tab; localStorage is
// the fallback for a fresh visit to the bare URL. "#tab=" rather than "#<id>"
// because the sections carry those ids and a bare fragment would scroll to one.
function restoreTab(groups,key,defGroup,defTab){
  const find=id=>groups.find(g=>g.tabs.some(t=>t[0]===id));
  let id=null;
  const m=(location.hash||"").match(/^#tab=([\w-]+)$/);
  if(m&&find(m[1])) id=m[1];
  if(!id){try{const s=localStorage.getItem(key);if(s&&find(s)) id=s;}catch(e){}}
  if(!id) return {group:defGroup,tab:defTab};
  return {group:find(id).id,tab:id};
}
function saveTab(key,id){
  try{history.replaceState(null,"",location.pathname+location.search+"#tab="+id);}catch(e){}
  try{localStorage.setItem(key,id);}catch(e){}
}

// "Rivals that matter" card for a mini-league: the managers closest to you on
// points (league_tactics.pick_contenders), labelled by their real table
// position, with the chips each can still play this half — the thing that lets
// a close rival swing a week. Replaces the old fixed top-2 / bottom-2 strip.
const CHIP_SHORT={wildcard:"Wildcard",freehit:"Free Hit",bboost:"Bench Boost","3xc":"Triple Captain"};
function rivalsCard(tac,leagueName,pronoun){
  if(!tac) return "";
  const list=tac.contenders;
  if(!Array.isArray(list)||!list.length) return `<div class="card"><h2>Rivals that matter · ${esc(leagueName||"league")}</h2><p class="note">Computed on the next refresh.</p></div>`;
  const chipNames=a=>a.map(c=>CHIP_SHORT[c]||c).join(", ");
  const rows=list.map(c=>{
    const gap=c.gap==null?"?":(c.gap>0?`${c.gap} ahead`:c.gap<0?`${-c.gap} behind`:"level");
    const left=c.chips_left==null?`<span class="note">chips: unknown</span>`:(c.chips_left.length?`chips left: <b>${esc(chipNames(c.chips_left))}</b>`:`<span class="note">no chips left this half</span>`);
    const used=(c.chips_used&&c.chips_used.length)?` · used: ${esc(chipNames(c.chips_used))}`:"";
    const tn=trendNote(c.gap_trend,pronoun||"you",c.gap);
    const extra=[tn,c.fixture?c.fixture.label.toLowerCase()+" fixtures ("+c.fixture.avg_fdr+")":null].filter(Boolean);
    return `<li><span class="who">P${c.rank} · ${esc(c.name||"?")} · ${c.pts??"?"} (${gap})</span><div class="detail">${left}${used}${extra.length?` · ${esc(extra.join(", "))}`:""}</div></li>`;
  }).join("");
  return `<div class="card"><h2>Rivals that matter · ${esc(leagueName||"league")}</h2><ul class="note-list"><li>The managers closest to ${W.you==="they"?"them":"you"} on points (within 25, at least 3) — not simply 2nd, 3rd and last</li><li>"Chips left" = unused in the current half-season window; each chip comes back once per half</li></ul><ul class="chiplist">${rows}</ul>${tac.you_rank===1?`<p class="note">They can still chip a week ${W.you} cannot match. A −4 this half is a gift unless the incoming player is out for weeks.</p>`:""}</div>`;
}


// Fixture ticker: every club's opponent for the next few unlocked gameweeks, coloured by
// FDR, your clubs on top (with the players you own there), then the rest kindest-run
// first. Home = CAPITALS, away = lower case. A blank gameweek shows a dash; a double
// stacks two fixtures. Built from strategy.fixtures.ticker (refresh.py build_strategy).
function fixtureTickerCard(F,who){
  const T=F&&F.ticker; if(!T||!(T.rows||[]).length) return "";
  const cell=c=>{
    if(!c.fx.length) return `<td class="f blank">–</td>`;
    const txt=c.fx.map(f=>esc(f.side==="H"?String(f.opp).toUpperCase():String(f.opp).toLowerCase())).join("<br>");
    return `<td class="f d${Math.min(5,Math.max(1,Math.round(c.fx.reduce((a,f)=>a+(f.fdr||3),0)/c.fx.length)))}" title="${esc(c.fx.map(f=>f.opp+" ("+f.side+") FDR "+(f.fdr??"?")).join(" + "))}">${txt}</td>`;
  };
  const head=`<thead><tr><th style="width:20%">Club</th>${T.gws.map(g=>`<th style="width:${Math.floor(80/T.gws.length)}%">GW${g}</th>`).join("")}</tr></thead>`;
  const row=r=>`<tr class="${r.squad.length?"mine":""}"><td><b>${esc(r.club)}</b>${r.squad.length?`<span class="who">${esc(r.squad.join(", "))}</span>`:""}</td>${T.gws.map(g=>cell(r.cells.find(c=>c.gw===g)||{fx:[]})).join("")}</tr>`;
  const mine=T.rows.filter(r=>r.squad.length), rest=T.rows.filter(r=>!r.squad.length);
  return `<div class="card"><h2>Fixture ticker · next ${T.gws.length} GWs</h2><ul class="note-list"><li>Every club's opponents for the gameweeks ${who==="you"?"you can still change":"that can still be changed"}, coloured by difficulty</li><li>Gold-edged rows are ${who==="you"?"your":esc(who)+"'s"} clubs, with the players ${who==="you"?"you":"they"} own there; the rest are ordered kindest run first — the place to look for targets</li></ul><table class="table-compact ticker">${head}<tbody>${mine.map(row).join("")}${rest.length?`<tr><td colspan="${T.gws.length+1}" style="color:var(--muted);font-size:10px;letter-spacing:.1em;text-transform:uppercase;padding-top:10px">Other clubs · easiest run first</td></tr>`:""}${rest.map(row).join("")}</tbody></table><ul class="legend-list"><li>CAPITALS = home, lower case = away · a dash is a blank gameweek, two names stacked is a double</li><li>Colour: green = easy (FDR 1–2), grey = 3, amber = 4, red = hard (5)</li></ul></div>`;
}

// Captain tab (Review): one row per gameweek for your captain and the AI team's, built by capRows(D).
// Source order: D.review_overview.weeks[].captain / ai_captain when the backend wrote them, else captain_board
// (build_captain_board) + ai_team.history / reviews, so the tab also works on older data files.
function capRows(D){
  const num=k=>Number(String(k).replace(/\D/g,""));
  const tot=(o)=>o&&(o.pts!=null?Number(o.pts):(o.raw!=null?Number(o.raw)*(Number(o.mult)||1):null));
  const rows={}, get=n=>rows[n]||(rows[n]={gw:n,you:null,ai:null,best:null,process:null,options:[],vice:null,chip:null,elite:null,aiInfo:null});
  const CB=D.captain_board||{}, AT=D.ai_team||{}, HI=AT.history||{}, RV=AT.reviews||{};
  Object.keys(CB).forEach(k=>{
    try{
      const b=CB[k], r=get(num(k)), mult=b.mult||1, took=!!(b.effective&&b.effective!==b.captain[0]);
      const raw=took?Math.round(b.you/mult):b.captain[1];
      r.you={name:took?b.effective:b.captain[0],raw,mult,pts:b.you,took,named:b.captain[0]};
      r.best={name:b.best&&b.best[0],pts:b.hindsight}; r.process={name:b.process_pick&&b.process_pick[0],pts:b.process,form:b.process_pick&&b.process_pick[2]};
      r.options=b.options||[]; r.vice=b.vice&&b.vice[0]; r.chip=b.chip||(mult===3?"3xc":null);
      r.basis=b.basis||"form"; r.tag=b.tag||null; r.why=b.why||null; r.capXp=b.cap_xp!=null?b.cap_xp:null; r.processXp=b.process_xp!=null?b.process_xp:null; r.xp=b.xp||null; r.optionTags=b.option_tags||null;
      if(b.ai&&b.ai.name){ const q=b.ai; r.ai={name:q.name,raw:q.raw,mult:q.mult||1,pts:q.pts!=null?q.pts:q.raw*(q.mult||1),final:q.final!==false,took:false,tag:q.tag||null}; r.aiAgrees=q.process_agrees!=null?q.process_agrees:null; }
    }catch(e){}
  });
  Object.keys(HI).forEach(k=>{
    try{
      const h=HI[k], res=h&&h.result; if(!res||!Array.isArray(res.lines)) return;
      const n=num(k), lines=res.lines, holder=lines.find(l=>l.mult>1); if(!holder) return;
      const rv=((RV[String(n)]||{}).captain)||{}, r=get(n);
      r.ai={name:holder.name,raw:holder.pts,mult:holder.mult,pts:holder.pts*holder.mult,final:!!res.final,took:h.captain!=null&&holder.id!==h.captain,tag:r.ai&&r.ai.tag||null};
      r.aiInfo={regret:rv.regret,best:rv.best,best_pts:rv.best_pts,rank:rv.best_xp_rank};
    }catch(e){}
  });
  Object.keys(RV).forEach(k=>{ try{ const e=RV[k].elite; if(e&&e.captain) get(num(k)).elite=e; }catch(_){} });
  const ro=D.review_overview&&Array.isArray(D.review_overview.weeks)?D.review_overview.weeks:[];
  ro.forEach(w=>{
    try{
      const r=get(num(w.gw)), c=w.captain, a=w.ai_captain;
      if(c&&c.name){
        const pts=tot(c); let best=c.best&&c.best.name?{name:c.best.name,pts:Number(c.best.pts)}:r.best, pr=c.process&&c.process.name?{name:c.process.name,pts:Number(c.process.pts),form:r.process&&r.process.name===c.process.name?r.process.form:null}:r.process;
        r.you={name:c.name,raw:c.raw,mult:c.mult||1,pts,took:!!c.vice_took_over,named:r.you&&r.you.named};
        r.best=best; r.process=pr; if((c.mult||1)===3) r.chip="3xc";
      }
      if(a&&a.name){
        const prev=r.aiInfo||{};
        r.ai={name:a.name,raw:a.raw,mult:a.mult||1,pts:tot(a),final:a.final!==false,took:r.ai?r.ai.took:false,tag:r.ai&&r.ai.tag||null};
        r.aiInfo={regret:a.regret!=null?a.regret:prev.regret,best:(a.best&&a.best.name)||(typeof a.best==="string"?a.best:prev.best),best_pts:(a.best&&a.best.pts)!=null?a.best.pts:prev.best_pts,rank:prev.rank};
      }
    }catch(e){}
  });
  return Object.values(rows).filter(r=>r.you||r.ai).sort((a,b)=>b.gw-a.gw);
}
// The wildcard watch file keeps following the squad after the wildcard week: from then on it is simply the current squad, so no old gameweek or
// deadline in the heading, and no "worth" total that compares two different squads.
function wcMoved(w){ return (w.squad_gw||0)>(w.gw||0); }
function wcHead(w,who){
  return wcMoved(w)?`<h2>${esc(who)} squad · GW${esc(w.squad_gw)}</h2><p class="note">The squad locked in at the GW${esc(w.squad_gw)} deadline. The Wildcard was played in GW${esc(w.gw)}.</p>`
    :`<h2>${esc(who)} Wildcard · GW${esc(w.gw)}</h2><p class="note">Deadline <b>${esc(w.deadline)}</b> · Captured ${esc(w.captured_at)} · Status: <b>${esc(w.status)}</b></p>`;
}
function wcWorthLater(w){
  const T=w.worth_tracker, held=((T&&T.players)||[]).filter(p=>p.baseline_cost!=null&&p.current_cost!=null), now=new Set((w.xi||[]).concat(w.bench||[]).map(p=>p.name));
  const rows=held.filter(p=>now.has(p.name)); if(!rows.length) return "";
  const d=Math.round(rows.reduce((s,p)=>s+(p.delta||0),0)*10)/10;
  return `<div class="card"><h2>Prices since the Wildcard</h2><p class="note" data-keep>${rows.length} player${rows.length===1?"":"s"} from the GW${esc(w.gw)} Wildcard ${rows.length===1?"is":"are"} still in the squad. Together their prices moved <b class="${cls(d)}">${d<0?"-":"+"}${money(Math.abs(d))}m</b>.</p><table class="table-compact"><thead><tr><th>Player</th><th>Then</th><th>Now</th><th>Change</th></tr></thead><tbody>${rows.map(p=>`<tr><td>${esc(p.name)}</td><td>${money(p.baseline_cost)}</td><td>${money(p.current_cost)}</td><td class="${cls(p.delta)}">${sign(p.delta)}</td></tr>`).join("")}</tbody></table></div>`;
}
function capSummaryCard(rows){
  const you=W.You, n=x=>x==null||isNaN(x)?"–":String(Math.round(x));
  const sum=(a,f)=>a.reduce((s,r)=>s+(f(r)||0),0);
  // moving the armband only moves its extra multiple: both players already score once in the XI
  const left=(a,k)=>sum(a,r=>r[k]&&r[k].pts!=null?(r[k].pts-r.you.pts)*((r.you.mult||2)-1)/(r.you.mult||2):0);
  const all=rows.filter(r=>r.you), both=all.filter(r=>r.ai&&r.ai.final);
  if(!all.length&&!both.length) return `<div class="card"><h2>Captain · season</h2><p class="note" data-keep>No finished gameweek yet.</p></div>`;
  const box=(l,v)=>`<div><span class="note">${l}</span><b>${v}</b></div>`;
  const rng=a=>a.length?`GW${Math.min(...a.map(r=>r.gw))}–${Math.max(...a.map(r=>r.gw))}`:"–";
  let body="", verdict="";
  if(both.length){
    const yt=sum(both,r=>r.you.pts), at=sum(both,r=>r.ai.pts), pt=sum(both,r=>r.process&&r.process.pts), ht=sum(both,r=>r.best&&r.best.pts), d=yt-at, lp=left(both,"process");
    const yw=both.filter(r=>r.you.pts>r.ai.pts).length, aw=both.filter(r=>r.ai.pts>r.you.pts).length;
    body+=`<div class="lab-cp4" data-keep>${box(you,n(yt))}${box("AI team",n(at))}${box("Process",n(pt))}${box("Hindsight",n(ht))}</div>`;
    verdict=Math.abs(d)<=2?`${you} and the AI are level on captain points (${n(yt)} vs ${n(at)}).`:d>0?`${you} are ${n(d)} points ahead of the AI team on captain points.`:`The AI team would be ${n(-d)} points ahead of ${W.you==="they"?"them":"you"} on captain points.`;
    verdict+=` ${you} won ${yw} week${yw===1?"":"s"}, the AI ${aw}, level in ${both.length-yw-aw}.`+(both.length<8?" Too few weeks to call a winner.":"");
    body+=`<p class="note" data-keep><b>${verdict}</b> Covers ${both.length} settled week${both.length===1?"":"s"} (${rng(both)}), the only ones where both captains exist.</p>`;
    body+=`<p class="note" data-keep>Left on the table over the same weeks: ${n(left(both,"best"))} against the best player in ${W.Your.toLowerCase()} XI (Hindsight), ${n(lp)==="0"?"nothing":(lp>0?n(lp):"none (+"+n(-lp)+" ahead)")} against the model's pick (Process). The boxes show the captain's full doubled points; only the extra share would have moved.</p>`;
  }
  if(all.length){
    const yt=sum(all,r=>r.you.pts), pt=sum(all,r=>r.process&&r.process.pts), ht=sum(all,r=>r.best&&r.best.pts);
    body+=`<p class="note" data-keep>Whole season, ${W.you}: ${n(yt)} captain points over ${all.length} weeks (${rng(all)}) · Process ${n(pt)} · Hindsight ${n(ht)} · ${n(left(all,"best"))} points left on the table. The AI team only exists from GW7.</p>`;
  }
  const tg=all.filter(r=>r.tag), cnt=t=>tg.filter(r=>r.tag===t).length;
  if(tg.length) body+=`<p class="note" data-keep>${tg.length} week${tg.length===1?"":"s"} judged on the model's pick before the deadline: <b class="pos">${cnt("ok")} good call${cnt("ok")===1?"":"s"}</b> · <b class="neg">${cnt("process")} process miss${cnt("process")===1?"":"es"}</b> · <b>${cnt("variance")} unlucky</b>.</p>`;
  return `<div class="card lab-cp"><h2>Captain · season</h2>${body}</div>`;
}
// One fold card per gameweek, same shape as the Bench tab (benchBlock): summary "You N · AI team N · Process N · Hindsight N",
// bars, a verdict line from the backend tag (ok / process / variance), chips for the captain, vice, AI team's captain,
// the model's pick and the top options (colour = tag, hover = the model's expected points before the deadline).
function capWeekCard(r,open){
  const y=r.you, a=r.ai, aFin=a&&a.final, aLive=a&&!a.final, pr=r.process, bs=r.best;
  const R=x=>Math.round(x), yp=y?R(y.pts):null;
  const pPts=pr&&pr.pts!=null?R(pr.pts):null, hPts=bs&&bs.pts!=null?R(bs.pts):null, aPts=a?R(a.pts):null;
  const vals=[yp,aFin?aPts:null,pPts,hPts].filter(v=>v!=null&&!isNaN(v)), max=Math.max(1,...vals);
  const good=y&&pPts!=null?yp>=pPts:null, youCls=good==null?"":(good?"pos":"neg");
  const m=(y&&y.mult)||2, xpOf=n=>(r.xp&&r.xp[n]!=null)?` title="${esc(n)}: ${Number(r.xp[n]).toFixed(1)} expected points before the deadline"`:"";
  // chips: one per distinct name, labelled C / VC / AI / P, then the top options
  const chips={}, order=[], add=(n,lab,pts,tag)=>{ if(!n) return; const c=chips[n]||(chips[n]={labels:[],pts:null,tag:null}); if(!chips[n].labels.length&&!order.includes(n)) order.push(n); if(lab&&!c.labels.includes(lab)) c.labels.push(lab); if(pts!=null&&c.pts==null) c.pts=pts; if(tag&&!c.tag) c.tag=tag; };
  const opt=n=>{ const o=(r.options||[]).find(x=>x[0]===n); return o?R(o[1]*m):null; };
  const ot=n=>(r.optionTags&&r.optionTags[n])||null;
  if(y){ const cn=y.named||y.name; add(cn,"C",y.took?0:yp,ot(cn)||r.tag); if(y.took) add(y.name,"VC",yp,ot(y.name)); else if(r.vice) add(r.vice,"VC",opt(r.vice),ot(r.vice)); }
  if(a) add(a.name,"AI",aPts,a.tag||ot(a.name));
  if(pr&&pr.name) add(pr.name,"P",pPts,ot(pr.name));
  (r.options||[]).forEach(o=>add(o[0],null,R(o[1]*m),ot(o[0])));
  const chipHtml=order.slice(0,8).map(n=>{ const c=chips[n]; const cls=c.tag?"chip "+esc(c.tag):(c.labels.length?"chip":"chip sit"); return `<div class="${cls}"${xpOf(n)}>${c.labels.length?`<b>${c.labels.join("/")}</b> `:""}${esc(n)}${c.pts!=null?" · "+c.pts:""}</div>`; }).join("");
  // verdict
  const pn=pr&&pr.name, cn=y&&(y.named||y.name), xpt=v=>v!=null?Number(v).toFixed(1):"?";
  let verdict="";
  if(y&&r.tag==="ok") verdict=(pn&&pn===cn)?`Good call: matched the model's pick before the deadline`:`Good call: ${esc(cn)} scored at least as much as the model's pick${pn?" ("+esc(pn)+")":""}`;
  else if(y&&r.tag==="process") verdict=`Process miss: the model preferred ${esc(pn||"another player")}${r.processXp!=null||r.capXp!=null?` (${xpt(r.processXp)} xP vs ${xpt(r.capXp)} xP)`:""} and he scored more`;
  else if(y&&r.tag==="variance") verdict=`Unlucky: ${esc(cn)} was the model's pick, ${esc((bs&&bs.name)||"another player")} simply scored more`;
  const vCls="cpv "+(r.tag==="ok"?"ok":r.tag==="process"?"process":r.tag==="variance"?"variance":"");
  const notes=[];
  if(y) notes.push(r.basis==="xp"?`Judged on the model's expected points before the deadline (minutes, fitness, fixtures, odds), not on points scored`:`Judged on points per appearance over the previous 3 gameweeks; no saved expected points for this gameweek`);
  if(y&&y.took) notes.push(`${esc(y.named||"The captain")} did not play, so the vice (${esc(y.name)}) took the armband`);
  if(y&&r.chip==="3xc") notes.push(`Triple Captain: ${y.raw!=null?esc(y.raw)+" × 3 = ":""}${yp}`);
  if(a){
    const i=r.aiInfo||{}, ai=[`AI team: ${esc(a.name)} ${esc(a.raw)} × ${esc(a.mult)} = ${aPts}`];
    if(a.mult===3) ai.push("Triple Captain"); if(a.took) ai.push("the vice took the armband"); if(r.aiAgrees===true) ai.push("the model's pick agrees"); else if(r.aiAgrees===false) ai.push("not the model's pick");
    if(aLive) ai.push("live, not settled, left out of the season totals");
    if(i.best) ai.push(`regret ${i.regret!=null?esc(i.regret):"–"} points, best in its XI ${esc(i.best)}${i.best_pts!=null?" "+esc(i.best_pts):""}${i.rank!=null?`, ranked ${esc(i.rank)} by the model`:""}`);
    notes.push(ai.join(" · "));
  }
  const el=r.elite; if(el&&el.captain) notes.push(`Top 50 captained ${esc(el.captain)} (${Math.round(100*(el.captain_share||0))}%)${el.captain_pts!=null?" · "+esc(el.captain_pts)+" pts":""}${el.agrees===true?" · same as the AI":el.agrees===false?" · not the AI's pick":""}`);
  const sum=`<b class="${youCls}">${W.You} ${yp==null?"–":yp}</b>${a?` · AI team ${aPts}${aLive?" <span class=\"pill mid\">live</span>":""}`:""} · Process ${pPts==null?"–":pPts} · Hindsight ${hPts==null?"–":hPts}`;
  return `<details class="card fold"${open?" open":""}><summary><h2>GW${r.gw}</h2><span class="foldsum">${sum}</span></summary>${y?bar(W.You,yp,max,"you"):""}${aFin?bar("AI team",aPts,max,"ai"):""}${pPts!=null?bar("Process",pPts,max,"proc"):""}${hPts!=null?bar("Hindsight",hPts,max,"hind"):""}${verdict?`<p class="note ${vCls}" data-keep><b>${verdict}</b></p>`:""}<div class="xi">${chipHtml}</div>${notes.map(t=>`<p class="note">${t}</p>`).join("")}</details>`;
}
function capWeekCards(rows){
  const first=rows.findIndex(r=>r.you);   // newest week with an armband result stays open; a live-only AI week folds
  return rows.map((r,i)=>{ try{ return capWeekCard(r,i===first); }catch(e){ return `<div class="card"><h2>GW${r.gw}</h2><p class="note" data-keep>Could not render this week.</p></div>`; } }).join("");
}
// Prediction scorecard (refresh.py update_pred_log): what the program said its captain would be each gameweek,
// and what that player actually scored once FPL had checked the data.
function predLogCard(D){
  const L=D.pred_log||{};
  const rows=Object.values(L).sort((a,b)=>b.gw-a.gw);
  if(!rows.length) return "";
  const body=rows.map(e=>{
    const done=e.graded;
    const cell=(name,pts)=>name?`${esc(name)}${done&&pts!=null?` <b>${pts}</b>`:""}`:"–";
    return `<tr><td>GW${e.gw}${done?"":` <span class="pill free">open</span>`}</td><td>${cell(e.plan_captain,e.plan_captain_points)}</td><td>${cell(e.ai_captain,e.ai_captain_points)}</td><td>${done?e.best_player_points:"–"}</td></tr>`;
  }).join("");
  const gn=rows.filter(e=>e.graded&&e.news_points&&e.news_points.avg!=null);
  const newsLine=gn.length?`<li>News-agreed players (3+ sites) averaged <b>${(gn.reduce((s,e)=>s+e.news_points.avg,0)/gn.length).toFixed(1)}</b> points when they played, against <b>${(gn.reduce((s,e)=>s+e.news_points.field_avg,0)/gn.length).toFixed(1)}</b> for every player who played (${gn.length} gameweek${gn.length===1?"":"s"})</li>`:`<li>News themes are logged each gameweek and scored here once it is settled</li>`;
  const g=rows.filter(e=>e.graded&&e.plan_captain_points!=null);
  const avg=g.length?(g.reduce((s,e)=>s+e.plan_captain_points,0)/g.length).toFixed(1):null;
  const bestAvg=g.length?(g.reduce((s,e)=>s+e.best_player_points,0)/g.length).toFixed(1):null;
  return `<details class="card fold"><summary><h2>Model pick scorecard</h2><span class="foldsum">${avg?`Plan captain ${avg} vs best ${bestAvg}`:"nothing graded yet"}</span></summary><ul class="note-list"><li>The captain the program picked before each deadline, and the raw points that player scored (before the armband multiple)</li>${newsLine}<li>Best player = the top scorer in the whole league that week, for scale${avg?` · graded gameweeks: Plan captain averaged <b>${avg}</b> vs <b>${bestAvg}</b> for the best player`:" · no gameweek graded yet"}</li></ul><table class="table-compact"><thead><tr><th>GW</th><th>Plan captain</th><th>AI captain</th><th>Best player</th></tr></thead><tbody>${body}</tbody></table></details>`;
}
// "This GW" card: the answer to "what do I do before the deadline" in one place, built from what the Plan,
// Chips and AI team already know (one captain, like-for-like transfer advice, fitness flags, chips).
function thisGwCard(D){
  try{
    const P=D.plan||{}, up=(P.upcoming||[]).filter(u=>!u.deadline_passed);
    const u=up[0]; if(!u) return "";
    const key="gw"+u.gw, xi=(((P.xis||{})[key]||{}).xi)||[];
    const bare=n=>String(n).split(" (")[0], pm=planMoves(D);
    const cap=xi.find(n=>/ \(C\)$/.test(n)), vice=xi.find(n=>/ \(VC\)$/.test(n));
    const I=(window.planIntel&&window.planIntel(D))||{};
    const transfer=(I.action&&!I.cleared)?`${esc(I.moveLine||"")} <span class="note">(${esc(I.ft!=null?I.ft+" FT":"")}${D.team&&D.team.bank!=null?" · bank £"+Number(D.team.bank).toFixed(1):""})</span>`:(pm.logged?`Logged: ${movesLine(pm.logged)}`:movesLine(pm.moves)||"Roll the free transfer");
    const av=P.availability||{};
    const flags=xi.map(bare).filter(n=>av[n]&&(av[n].kind==="out"||av[n].kind==="doubt")).map(n=>`<span class="pill used">${esc(n)} ${esc(av[n].label||av[n].kind)}</span>`).join(" ");
    const chipRecs=(I.chipRows||[]).filter(c=>c.rec==="CONSIDER").map(c=>esc(c.label)+" (GW"+c.gw+")");
    const ai=D.ai_team&&D.ai_team.plan;
    const aiLine=ai?`AI team ${ai.locked?"locked its GW"+ai.gw+" plan":"locks its GW"+ai.gw+" plan "+esc(aiWhen(ai.lock_at))}`:"";
    const when=u.deadline||(u.deadline_utc?toToronto(u.deadline_utc):"");
    return `<div class="card"><h2>This gameweek · GW${u.gw}</h2><p class="note">Deadline ${esc(when)}</p><ul class="chiplist"><li><span class="who">Captain</span><span><b>${esc(cap?bare(cap):"–")}</b>${vice?` · vice ${esc(bare(vice))}`:""}</span></li><li><span class="who">Transfer</span><span>${transfer}</span></li><li><span class="who">XI fitness</span><span>${flags||"No injury or doubt flags in the XI"}</span></li><li><span class="who">Chips</span><span>${chipRecs.length?chipRecs.join(", "):"No chip play recommended"}</span></li>${aiLine?`<li><span class="who">AI team</span><span>${aiLine}</span></li>`:""}</ul></div>`;
  }catch(e){ return ""; }
}
// Elite ownership (signals.build_elite_ownership): what the best managers hold and captain. FPL only serves the
// first 50 of the overall table, so this is a top-50 sample.
function eliteCard(D){
  const E=D.elite||{}; if(!E.n) return "";
  const mine=new Set(((D.plan||{}).rows||[]).map(r=>r[1]));
  const ownRows=Object.keys(E.own||{}).sort((a,b)=>E.own[b]-E.own[a]).slice(0,12).map(id=>{
    const [name,club,pos]=(E.names||{})[id]||["?","",""];
    const pct=Math.round(100*E.own[id]/E.n);
    return `<tr><td>${esc(name)} <span class="note">${esc(club)}</span></td><td>${esc(pos)}</td><td><b>${pct}%</b></td><td>${mine.has(name)?`<span class="pill used">${W.You} own</span>`:'<span class="note">–</span>'}</td></tr>`;
  }).join("");
  const caps=Object.keys(E.cap||{}).sort((a,b)=>E.cap[b]-E.cap[a]).slice(0,5).map(id=>`${esc(((E.names||{})[id]||["?"])[0])} <b>${Math.round(100*E.cap[id]/E.n)}%</b>`).join(" · ");
  return `<div class="card"><h2>Elite ownership · ${esc(E.label||"")}</h2><ul class="note-list"><li>GW${E.gw} squads of the best managers in the overall table (FPL only publishes the first 50, so this is a small, elite sample)</li><li>Captains: ${caps||"–"}</li></ul><table class="table-compact"><thead><tr><th>Player</th><th>Pos</th><th>Top 50</th><th>${W.You}</th></tr></thead><tbody>${ownRows}</tbody></table></div>`;
}
// Multi-gameweek transfer plan (planner.py): the transfer path with the most expected points over the next few
// gameweeks, hits included, against simply rolling every week.
// Why a move was picked beyond expected points: the news / ownership / price / rivals signals behind it.
function shortReason(r){
  return String(r).replace(/^News \((\d+) sites\): (?:Claude: )?(\w+)/,"news: $2").replace(/^Top-\d+ own (\d+)%/,"top-50 $1%")
    .replace(/^only \d+\/\d+ rivals own him.*/,"differential").replace(/^\d+\/\d+ rivals own him \(covers.*/,"covers rivals")
    .replace(/^\d+\/\d+ rivals own him \(no gain.*/,"no gain on rivals").replace(/^differential adds risk.*/,"risky while leading")
    .replace(/^Takes (\w+)/,"$1").replace(/^Price likely to rise.*/,"price rise likely").replace(/^Price likely to fall.*/,"price fall likely")
    .replace(/^Price may rise.*/,"price may rise").replace(/^Price may fall.*/,"price may fall").replace(/^Price rising.*/,"price rising").replace(/^Price falling.*/,"price falling");
}
// Why a move was picked beyond expected points: one short line (top reasons for the player coming in), the rest folded.
function transferReasons(t){
  const inn=(t.reasons_in||[]), out=(t.reasons_out||[]);
  const hit=t.hit_why?`<div class="detail note" data-keep><b class="neg">${esc(t.hit_why)}</b></div>`:"";
  if(!inn.length&&!out.length) return hit;
  const top=inn.slice(0,3).map(shortReason).join(" · ");
  const all=(inn.length>3||out.length)?`<details class="fold"><summary>All signals${t.adj?` (${t.adj>0?"+":""}${t.adj} pts)`:""}</summary><div class="note">In: ${esc(inn.map(shortReason).join(" · ")||"–")}<br>Out: ${esc(out.map(shortReason).join(" · ")||"–")}</div></details>`:"";
  return `${hit}${top?`<div class="detail note">Why: ${esc(top)}</div>`:""}${all}`;
}
// Plan tab (both pages): one compact line per gameweek (moves + captain); prices, xP, reasons and team xP behind a per-row tap.
function plannerCardCompact(D){
  const P=D.planner||{}; if(!(P.steps||[]).length) return "";
  const rows=P.steps.map(s=>{
    const mv=(s.moves||[]);
    const line=mv.length?mv.map(m=>`${esc(m.out)} → <b>${esc(m.in)}</b>`).join(", "):`<span class="note">Roll${s.ft_after!=null?" · "+s.ft_after+" FT banked":""}</span>`;
    const hit=s.hits?` <b class="neg">−${s.hits*4}</b>`:"";
    const det=mv.map(m=>`<div class="plmove"><b>${esc(m.out)} → ${esc(m.in)}</b> <span class="note">${esc(m.pos)} · £${Number(m.sell).toFixed(1)}→£${Number(m.cost).toFixed(1)} · xP ${(m.xp_out||[])[0]??"–"}→${(m.xp_in||[])[0]??"–"}</span>${transferReasons({reasons_in:m.reasons_in,reasons_out:m.reasons_out,adj:m.adj,hit_why:m.hit_why})}</div>`).join("");
    return `<details class="plrow"><summary><span class="plgw">GW${s.gw}</span><span class="plline">${line}${hit} <span class="plcap">· C ${esc(s.captain)}</span></span></summary><div class="plbody">${det}<div class="note">Team xP ${s.xp??"–"}${s.ft_after!=null?" · "+s.ft_after+" FT after":""}${s.bank!=null?" · bank £"+Number(s.bank).toFixed(1):""}</div></div></details>`;
  }).join("");
  const head=P.recommend==="follow"
    ?`Plan beats rolling by <b class="pos">${sign(P.gain)}</b> expected points (model ${sign(P.gain_model)}, other signals ${sign(P.gain_extra)})`
    :`Rolling is as good as any plan (best found ${sign(P.gain)}) - nothing is worth a move yet`;
  const first=(P.steps[0].moves||[]).length?`This week: ${P.steps[0].moves.map(m=>esc(m.out)+" → "+esc(m.in)).join(", ")}${P.steps[0].hits?` (−${4*P.steps[0].hits} hit)`:""}.`:"This week: roll.";
  return `<div class="card"><h2>Transfer planner · GW${P.gws[0]}-${P.gws[P.gws.length-1]}</h2><ul class="note-list"><li>${head}</li><li>${first} ${P.ft??"–"} FT, bank ${money(P.bank)}</li><li>Tap a gameweek for positions, prices, xP and the reasons behind each move.</li></ul><div class="plrows">${rows}</div></div>`;
}
// Matchday snapshot (live_update.py -> live-data.js, written every ~10 min while matches are in play). The browser
// cannot call FPL's API itself (no CORS), so the page reads that snapshot and refreshes it while it is open.
// The Plan tab's live card is only for a gameweek that is under way: at least one match has kicked off and at least one has not finished.
// Once the last match is over it hides, and it comes back when the next gameweek's first match starts (live-data.js is then rewritten).
function labLiveOn(L){
  if(!L||!(L.games||[]).length) return false;
  const lg=((window.FPL_DATA||{}).deadline||{}).locked_gw;
  if(lg!=null&&L.gw<lg) return false;                 // a snapshot of an earlier gameweek
  return L.games.some(g=>g.started)&&L.games.some(g=>!g.finished);
}
// ---- Live tab (left of Plan): everything for the gameweek under way, from live-data.js (live_update.py)
function labLiveMain(L,team){
  try{
    if(!L) return `<div class="card"><p class="note" data-keep>Loading live data…</p></div>`;
    const Wd=(typeof W!=="undefined")?W:{You:"You",you:"you",Your:"Your"};
    const dl=((window.FPL_DATA||{}).deadline)||{};
    if(!labLiveOn(L)&&dl.passed&&dl.locked_gw!=null&&L.gw<dl.locked_gw) return `<div class="card"><h2>Live · GW${dl.locked_gw}</h2><p class="note" data-keep>GW${dl.locked_gw} is under way but the live snapshot has not started yet (the last one is for GW${L.gw}, ${esc(L.generated_at||"")}). It starts within a few minutes of the next data refresh and this page re-checks every 5 minutes.</p></div>`;
    if(!labLiveOn(L)) return `<div class="card"><h2>Live</h2><p class="note" data-keep>No gameweek is in play. This page fills in when the next gameweek's first match kicks off: ${Wd.Your.toLowerCase()} head to head against the model, the mini-league tables, the prediction tracker and the squad, all updating as the matches go.</p></div>`;
    const ageMin=(Date.now()-new Date(String(L.generated_at).replace(" UTC","Z").replace(" ","T")).getTime())/60000;
    if(!(ageMin<360)) return `<div class="card"><h2>Live</h2><p class="note" data-keep>The live snapshot is more than 6 hours old, so it is not shown as live.</p></div>`;
    const sg=n=>(n>0?"+":"")+n, H=(L.h2h||{})[team], LG=(L.leagues||{})[team]||[], me=Wd.You==="You"?"You":team, mine=Wd.You==="You"?"Your":team+"'s";
    let h="";
    if(H&&H.you&&H.ai) try{
      const d=H.you.pts-H.ai.pts, dt=H.you.total-H.ai.total, lead=d>0?me:d<0?"The model":"Level";
      const col=(t,x)=>`<div><span>${t}</span><b>${x.pts}</b><small>season ${x.total} · C ${esc(x.captain||"")} · ${x.yet} yet to play${x.chip?" · "+esc(x.chip):""}</small></div>`;
      const list=(arr,t)=>arr.length?`<div class="lab-hl"><h4 class="lab-ph4">${t}</h4>${arr.map(a=>`<div class="r${a.played?"":" yet"}"><span>${esc(a.name)} <em>${esc(a.club)}</em>${a.cap?` <i class="b c">C</i>`:""}</span><b>${a.played?a.pts:"–"}</b></div>`).join("")}</div>`:"";
      h+=`<div class="card"><div class="lab-ph"><h2>${me} vs the model · GW${L.gw}</h2><span class="pill free">${d===0?"level":lead+" "+(d>0?"+":"")+d}</span></div>
        <div class="lab-rsum lab-h2h">${col(me,H.you)}${col("Model",H.ai)}<div><span>Season gap</span><b>${sg(dt)}</b><small>${dt>0?me+" ahead":dt<0?"model ahead":"level"}</small></div></div>
        ${H.only_you.length||H.only_ai.length?`<div class="lab-hcols">${list(H.only_you,mine+" players only")}${list(H.only_ai,"Model players only")}</div>`:""}
        <p class="note lab-legend" data-keep>${H.same} players are in both XIs. Points are provisional (bonus so far, no auto-subs yet), net of hits.</p></div>`;
    }catch(e){ h+=`<div class="card"><p class="note" data-keep>Head to head is not available in this snapshot.</p></div>`; }
    else h+=`<div class="card"><p class="note" data-keep>Head to head is not in this snapshot yet; it appears at the next live update.</p></div>`;
    LG.forEach(lg=>{ try{
      const rows=lg.rows.map(r=>{ const mv=r.rank_before-r.rank; return `<tr class="${r.me?"me":""}"><td>${r.rank}</td><td class="nm">${esc(r.team)}</td><td class="mv ${mv>0?"up":mv<0?"dn":""}">${mv>0?"▲"+mv:mv<0?"▼"+(-mv):"–"}</td><td>${r.pts}</td><td>${r.total}</td><td>${r.yet}</td></tr>`; }).join("");
      h+=`<div class="card"><h2>${esc(lg.name)} · live</h2><table class="lab-lt"><thead><tr><th>#</th><th class="nm">Team</th><th></th><th>GW</th><th>Total</th><th>To play</th></tr></thead><tbody>${rows}</tbody></table>
        <p class="note lab-legend" data-keep>Season points before the gameweek plus each manager's provisional points. "To play" counts starters yet to kick off. Arrows show the move since the gameweek began.${lg.missing?` Partial: ${lg.missing} manager${lg.missing>1?"s":""} could not be loaded.`:""}</p></div>`;
    }catch(e){ console.warn("live league",e); h+=`<div class="card"><p class="note" data-keep>${esc((lg&&lg.name)||"A league")}: the live table could not be shown from this snapshot.</p></div>`; } });
    h+=`<div data-predlive>${labSafe("Live predictions",labPredLiveHtml)}</div>`;
    return h;
  }catch(e){ console.warn("live",e); return `<div class="card"><h2>Live</h2><p class="note" data-keep>The live snapshot could not be read. It is retried every 5 minutes.</p></div>`; }
}
function liveBar(L,team){
  try{
    if(!labLiveOn(L)) return "";
    const T=L&&L.teams&&L.teams[team]; if(!T) return "";
    const ageMin=(Date.now()-new Date(String(L.generated_at).replace(" UTC","Z").replace(" ","T")).getTime())/60000;
    if(!(ageMin<360)) return "";           // a stale snapshot (match day long over) is not shown as live
    const D=window.FPL_DATA||{}, rows=((D.plan||{}).rows)||[];
    const clubOf=p=>p.club||((rows.find(r=>r[1]===p.name)||[])[2])||"";
    const card=(p,isBench)=>{
      const c=!isBench&&p.mult>1, v=!isBench&&p.vice&&!c, pts=p.played?p.pts*(p.mult||1):null;
      const cls=!p.played?" yet":(p.pts>=6?" hot":p.pts<=1?" cold":"");
      return `<div class="lab-pk lab-rk${cls}" title="${esc(p.name)}: ${p.played?p.pts+" pts"+(p.mult>1?" ×"+p.mult:"")+(p.bonus?" (+"+p.bonus+" bonus so far)":""):"yet to play"}"><span class="lab-bl">${c?'<i class="b c">C</i>':v?'<i class="b v">V</i>':""}</span>${labShirt(D,{club:clubOf(p),pos:p.pos})}<span class="lab-pn${p.name.length>10?" long":""}">${esc(p.name)}</span><span class="lab-pf lab-pts">${pts==null?"–":pts}${p.played&&p.bonus?` <small>+${p.bonus}b</small>`:""}</span></div>`;};
    const pitch=["GKP","DEF","MID","FWD"].map(pos=>`<div class="lab-prow">${(T.xi||[]).filter(p=>p.pos===pos).map(p=>card(p,false)).join("")}</div>`).join("");
    const bench=(T.bench||[]).map(b=>card(b,true)).join("");
    const games=(L.games||[]).filter(g=>g.started).map(g=>`<span class="lab-gm${g.finished?"":" on"}">${esc(g.home)} ${g.hs??"-"}-${g.as??"-"} ${esc(g.away)}${g.finished?"":" "+(g.minutes||"")+"'"}</span>`).join("");
    return `<div class="card lab-livecard"><div class="lab-ph"><h2>Live · GW${L.gw}</h2><span class="pill free">${L.in_play||0} in play</span></div>
      <div class="lab-rsum"><div><span>Points</span><b>${T.points}</b><small>${T.hits?`incl. −${T.hits} hit`:"provisional"}</small></div><div><span>Yet to play</span><b>${T.yet_to_play}</b><small>of the XI</small></div><div><span>Updated</span><b>${esc(new Date(String(L.generated_at).replace(" UTC","Z").replace(" ","T")).toLocaleTimeString("en-CA",{timeZone:"America/Toronto",hour:"2-digit",minute:"2-digit",hour12:false}))} ET</b><small>${T.chip?esc(T.chip)+" active":"refreshes every 5 min"}</small></div></div>
      ${games?`<div class="lab-games">${games}</div>`:""}
      <div class="lab-pitch"><div class="lab-lines"><i class="box"></i><i class="six"></i><i class="half"></i><i class="circ"></i></div>${pitch}</div>
      <div class="lab-bench">${bench}</div>
      <p class="note lab-legend">Provisional: FPL's live points with bonus so far. Auto-subs and a vice-captain taking over are only applied once the gameweek is settled.</p></div>`;
  }catch(e){ console.warn("live squad",e); return `<div class="card"><p class="note" data-keep>The live squad could not be shown from this snapshot.</p></div>`; }
}
function loadLive(team){
  window.LAB_TEAM=team;
  const $=id=>document.getElementById(id); let last="", at=0;
  // Repaint only when the snapshot (or whether it counts as live) changed: a repaint closes anything opened on the page.
  const paint=()=>{ const L=window.FPL_LIVE, age=(Date.now()-new Date(String((L||{}).generated_at).replace(" UTC","Z").replace(" ","T")).getTime())/60000;
    const lm=$("labLiveMain"), key=[(L||{}).generated_at,labLiveOn(L),age<360,!!lm].join("|"); if(key===last) return; last=key;
    const el=$("liveBar"); if(el) el.innerHTML=liveBar(L,team);
    document.querySelectorAll("#labPredLive,[data-predlive]").forEach(pl=>{pl.innerHTML=labSafe("Live predictions",labPredLiveHtml);});
    if(lm) lm.innerHTML=labLiveMain(L,team);
    try{ if(window.labRepaintAi) window.labRepaintAi(); }catch(e){ console.warn("AI results",e); }
    if(window.labLiveReady&&labLiveOn(L)) window.labLiveReady(); };
  const load=()=>{ at=Date.now(); const s=document.createElement("script"); s.src="live-data.js?t="+at; s.onload=()=>{ s.remove(); paint(); };
    s.onerror=()=>{ s.remove(); const lm=$("labLiveMain"); if(lm&&!window.FPL_LIVE) lm.innerHTML=`<div class="card"><h2>Live</h2><p class="note" data-keep>Live data could not be loaded. It is retried every 5 minutes.</p></div>`; }; document.head.appendChild(s); };
  const EVERY=5*60*1000;
  load(); setInterval(()=>{ if(!document.hidden) load(); },EVERY);      // a hidden tab downloads nothing; it catches up when it is shown again
  document.addEventListener("visibilitychange",()=>{ if(!document.hidden&&Date.now()-at>=EVERY) load(); });
}
// Backtest of the expected-points model (calibrate.py): fitted on last season, graded on a later one it never saw.
function modelAccuracyCard(D){
  const M=D.model_accuracy||{}; const m=M.metrics||{}; if(!m.uncalibrated) return "";
  const row=(l,x)=>`<tr><td>${l}</td><td>${x.mae.toFixed(2)}</td><td>${x.rmse.toFixed(2)}</td><td>${x.pearson.toFixed(2)}</td><td>${x.spearman.toFixed(2)}</td></tr>`;
  return `<div class="card"><h2>How accurate is the model?</h2><ul class="note-list"><li>Expected points per player per gameweek vs what they scored: ${m.uncalibrated.n.toLocaleString()} player-gameweeks, ${esc(M.holdout||"")} (the model never saw them; fitted on ${esc(M.fitted_on||"")})</li><li>Lower error (MAE, RMSE) and higher correlation is better. Football is noisy: even a good model explains only a small part of one week's points</li></ul><table class="table-compact"><thead><tr><th style="width:40%">Predictor</th><th>MAE</th><th>RMSE</th><th>Pearson</th><th>Rank</th></tr></thead><tbody>${row("This model",m.uncalibrated)}${row("Season form (points per game)",m.form_baseline)}${row("Model + linear correction",m.calibrated)}</tbody></table><p class="note">The model is level with or slightly better than plain form. The linear correction barely helps, so it is not applied. Games with bookmaker odds also use the market's clean-sheet and goal expectations.</p></div>`;
}
function renderCaptain(D){
  const g=fn=>{ try{ return fn(); }catch(e){ return `<div class="card"><p class="note" data-keep>Could not render this card.</p></div>`; } };
  let rows=[]; try{ rows=capRows(D); }catch(e){}
  const legend=`<ul class="note-list" data-keep><li>Green ${W.You} = matched or beat the process benchmark; red ${W.You} = fell short of it. ${W.You} is the armband's actual return (captain points × multiplier; the vice if the captain didn't play); AI team is the same for the AI team's own captain</li><li>Process = the starter the model rated highest before the deadline (its saved expected points; points per appearance over the previous 3 GWs when none were saved). Hindsight = the top scorer in ${W.Your.toLowerCase()} XI, which nobody can know in advance. Both are reference lines, not verdicts</li><li>Chips: C captain, VC vice, AI the AI team's captain, P the process pick. Green = good call, red = process miss (knowable before the deadline), yellow = variance (luck), dim = just an option. Hover a name for the model's expected points</li></ul>`;
  const body=rows.length?g(()=>capSummaryCard(rows))+g(()=>capWeekCards(rows)):`<div class="card"><h2>Captain audit</h2><p class="note" data-keep>No finished GW captain audit yet.</p></div>`;
  document.getElementById("captain").innerHTML=body+g(()=>eliteCard(D))+g(()=>predLogCard(D))+g(()=>modelAccuracyCard(D))+legend;
}
// AI team (ai_team.py): a squad the program picks and plays itself, from GW7, with your money and
// your chips. Plan tab = what it will do (locked 12h before the deadline); Results tab = points made.
function aiWhen(iso){
  try{return new Date(iso).toLocaleString("en-CA",{timeZone:"America/Toronto",weekday:"short",day:"numeric",month:"short",hour:"2-digit",minute:"2-digit",hour12:false})+" ET";}catch(e){return iso||"";}
}
function aiCountdown(iso){
  const ms=new Date(iso).getTime()-Date.now();
  if(!(ms>0)) return "now";
  const h=Math.floor(ms/3600000), m=Math.floor(ms%3600000/60000);
  return h>=24?`${Math.floor(h/24)}d ${h%24}h`:`${h}h ${m}m`;
}
const AI_POS_ORDER=["GKP","DEF","MID","FWD"];
function aiPlanCard(D,who){
  const A=D.ai_team, P=A&&A.plan;
  if(!P) return `<div class="card"><h2>AI team</h2><p class="note">Starts with GW7. Its first plan appears on the next refresh.</p></div>`;
  const sq=Object.fromEntries(P.squad.map(p=>[p.id,p]));
  const pill=P.locked?`<span class="pill used">Locked ${esc(aiWhen(P.locked_at))}</span>`:`<span class="pill free">Planned · locks in ${esc(aiCountdown(P.lock_at))}</span>`;
  const moves=P.initial
    ?`<div class="note">Starting squad built from scratch (free): ${money(P.squad_cost)}m spent, ${money(P.bank)}m in the bank</div>`
    :(P.transfers.length?P.transfers.map(t=>{
        const why=(t.reasons_in||[]).slice(0,4).map(r=>`<span class="pill free">${esc(shortReason(r))}</span>`).join(" ");
        const outWhy=(t.reasons_out||[]).length?`<div class="note">Selling: ${esc((t.reasons_out).map(shortReason).join(" · "))}</div>`:"";
        return `<div class="tmove"><div class="tm-top"><b>${esc(t.out)} → ${esc(t.in)}</b><span class="pos">${sign(t.gain)} pts${t.hit?` <span class="neg">· −4 hit</span>`:""}</span></div><div class="note">${money(t.sell)}m → ${money(t.cost_in)}m</div>${t.hit_why?`<div class="note" data-keep><b class="neg">${esc(t.hit_why)}</b></div>`:""}${why?`<div class="tm-why">${why}</div>`:""}${outWhy}</div>`;}).join(""):`<div class="note">No transfers: rolls ${P.ft_before??0} free transfer${P.ft_before===1?"":"s"}</div>`);
  const CN={wildcard:"Wildcard",freehit:"Free Hit",bboost:"Bench Boost","3xc":"Triple Captain"};
  const CW=(P.chip_watch||{}), wl=Object.keys(CW).map(c=>`${CN[c]||c}: +${CW[c].now} this GW (needs ${CW[c].min}+${CW[c].best_later!=null?`; best ahead GW${CW[c].best_gw} +${CW[c].best_later}`:""})`);
  const chips=P.chip&&P.chip_info?`Playing ${P.chip_info.name} · ${P.chip_info.reason}`:(A.chips_available||[]).length?`${(A.chips_available).map(c=>CN[c]||c).join(", ")} available (same as ${who||"you"}) — held${wl.length?": "+wl.join(" · "):""}`:`No chips left (same as ${who||"you"}); they reset at GW20`;
  const insP=new Set((P.transfers||[]).map(t=>t.in_id??t.in));
  const mkP=id=>{const p=sq[id]; return {id:p.id,name:p.name,pos:p.pos,club:p.club,fix:labFix(p.fixture),xp:Number(p.xp||0),inn:insP.has(p.id)||insP.has(p.name)};};
  const pitch=labPitchHtml(D,{xi:P.xi.map(mkP),bench:P.bench.map(mkP),cap:sq[P.captain],vc:sq[P.vice],hits:P.hits||0},false);
  const why=P.squad.map(p=>`<li><span class="who">${esc(p.name)}</span><div class="detail">${esc(p.why||"")}</div></li>`).join("");
  return `<div class="card"><h2>AI team · GW${P.gw} plan ${pill}</h2><div class="aistats"><div><span>Locks</span><b>${esc(aiWhen(P.lock_at))}</b><small>deadline ${esc(aiWhen(P.deadline))}</small></div><div><span>Formation</span><b>${esc(P.formation)}</b><small>expected ${P.xp_xi??"–"} pts</small></div><div><span>Money</span><b>£${((P.sell_value??0)+(P.bank??0)).toFixed(1)}m</b><small>bank £${(P.bank??0).toFixed(1)}m</small></div></div>${(A.chips_available||[]).length?`<p class="note" data-keep>Chips: ${esc(chips)}</p>`:""}<h3>${P.chip==="freehit"?"Free Hit squad · this gameweek only, the old squad comes back":P.chip==="wildcard"?"Wildcard · squad changes (no hit)":`Planned transfers · ${P.ft_before??0} free`}</h3>${moves}</div><div class="card"><h2>GW${P.gw} squad · captain C, vice V</h2>${pitch}<p class="note lab-legend"><i class="b c">C</i> captain <i class="b v">V</i> vice <i class="b in">IN</i> planned transfer in <i class="b star">★</i> top-3 xP <i class="b warn">⚠</i> doubtful <i class="b warn out">✕</i> out · bench in auto-sub order</p><details class="fold"><summary>How this works</summary><ul class="legend-list"><li>Started as a copy of ${who==="you"?"your":esc(who||"your")+"'s"} GW${A.cloned_from_gw??"?"} team (same players at the prices paid, bank, free transfers, chips and points) and plays independently from GW${A.start_gw??"?"} on</li><li>It makes its moves 12h before the deadline and shows them here before then</li><li>xP = expected points for GW${P.gw}: FPL's form/expected points, our xG/xA model, minutes security, the fixture and availability, plus Understat chance volume</li><li>Money follows FPL's rules: players are sold at their purchase price plus half of any profit (rounded down to 0.1m) and bought at today's price; prices are re-read every refresh and the buys lock in at the lock-time price</li><li>Squad score also weights the next gameweek's fixture so it avoids short-lived picks; a free move must add 1.5 expected points; a −4 hit must still be 4 points ahead over three gameweeks after paying for itself (2.5 when it replaces an injured or banned starter)</li></ul></details><details class="fold"><summary><h3>Why each pick</h3></summary><ul class="chiplist">${why}</ul></details></div>`;
}
function aiResultsCard(D,who){
  const A=D.ai_team; if(!A) return `<div class="card"><h2>AI team results</h2><p class="note">Nothing yet.</p></div>`;
  const H=Object.values(A.history||{}).sort((a,b)=>b.gw-a.gw);
  if(!H.length) return `<div class="card"><h2>AI team results</h2><p class="note" data-keep>It starts with the ${A.baseline_points??0} points ${/^you$/i.test(who||"you")?"you":esc(who)} had at GW${A.cloned_from_gw??"?"}. GW${A.plan?A.plan.gw:7} is the first gameweek it plays on its own; points appear once that deadline passes.</p></div>`;
  const tot=A.season_points??A.total_points??0, W2=who||"You";
  // FPL's entry history only gets the open gameweek once it is over, so "You" for a gameweek in play is your live provisional score (same scoring as the AI's)
  const LV=window.FPL_LIVE, LT=LV&&LV.teams&&LV.teams[window.LAB_TEAM||""], liveOk=!!(LT&&typeof labLiveOn==="function"&&labLiveOn(LV));
  const prov=h=>liveOk&&h.gw===LV.gw&&!(h.result||{}).final, uOf=h=>prov(h)?LT.points:h.user_points;
  let you=A.user_season??A.user_total??0; H.forEach(h=>{ if(prov(h)) you+=LT.points-(h.user_points||0); });
  let sel=H[0].gw; try{const k=Number(sessionStorage.getItem("lab:aigw")); if(H.some(h=>h.gw===k)) sel=k;}catch(e){}
  const p=H.find(h=>h.gw===sel)||H[0], r=p.result||{};
  const sq=Object.fromEntries((p.squad||[]).map(x=>[x.id,x]));
  const diff=(r.points??0)-(uOf(p)??0);
  const when=A.generated_at?new Date(A.generated_at).toLocaleString("en-CA",{timeZone:"America/Toronto",month:"short",day:"numeric",hour:"2-digit",minute:"2-digit",hour12:false})+" ET":"";
  const pills=H.map(h=>`<button type="button" data-aigw="${h.gw}" aria-pressed="${h.gw===p.gw}" class="${h.gw===p.gw?"on":""}">GW${h.gw}${(h.result||{}).final?"":" ●"}</button>`).join("");
  const card=(l,isBench)=>{const x=sq[l.id]||{name:l.name,pos:l.pos,club:""};
    const isC=!isBench&&l.mult>1, isV=!isBench&&p.vice===l.id&&!isC&&r.captain&&r.captain!==l.name&&false;
    const pts=l.played?String(l.pts*(l.mult||1)):"–";
    const cls=!l.played?" yet":(l.pts>=6?" hot":l.pts<=1?" cold":"");
    return `<div class="lab-pk lab-rk${cls}" title="${esc(x.name)} ${esc(x.club||"")}: ${l.played?l.pts+" pts"+(l.mult>1?" ×"+l.mult:""):"yet to play / did not play"}"><span class="lab-bl">${isC?`<i class="b c">C</i>`:p.vice===l.id&&!isBench?`<i class="b v">V</i>`:""}${l.sub==="in"?`<i class="b subin" title="came on as an auto-sub">↑</i>`:l.off?`<i class="b subout" title="auto-subbed off">↓</i>`:""}</span>${labShirt(D,{club:x.club,pos:x.pos})}<span class="lab-pn${x.name.length>10?" long":""}">${esc(x.name)}</span><span class="lab-pf lab-pts">${pts}${isC&&l.played?` <small>×${l.mult}</small>`:""}</span></div>`;};
  const rows=["GKP","DEF","MID","FWD"].map(pos=>`<div class="lab-prow">${(r.lines||[]).filter(l=>l.pos===pos).map(l=>card(l,false)).join("")}</div>`).join("");
  const bench=(r.bench_lines||[]).map(l=>card(l,true)).join("");
  const ptsOf=n=>{const l=[...(r.lines||[]),...(r.bench_lines||[])].find(x=>x.name===n); return l?l.pts:0;};
  const subs=(r.autosubs||[]).length?`<p class="note" data-keep>Auto-subs: ${(r.autosubs).map(s=>esc(s.out)+" ↓ → "+esc(s.in)+" ↑ (+"+(ptsOf(s.in)-ptsOf(s.out))+")").join(", ")}</p>`:"";
  // gameweek-by-gameweek: the AI team against you (both net of hits); only settled gameweeks count towards the tally
  const asc=[...H].reverse(), W2c=esc(W2);
  let aiW=0, youW=0, lvl=0;
  const crow=h=>{const a=(h.result||{}).points, u=uOf(h), fin=!!(h.result||{}).final; if(a==null||u==null) return "";
    const df=a-u, who=df>0?"AI":df<0?W2c:"Level"; if(fin){ if(df>0) aiW++; else if(df<0) youW++; else lvl++; }
    return `<tr class="${h.gw===p.gw?"on":""}"><td>GW${h.gw}${fin?"":" ●"}</td><td>${a}</td><td>${u}${prov(h)?"*":""}</td><td class="${df>0?"pos":df<0?"neg":""}">${df>0?"+":""}${df}</td><td>${fin?who:"live"}</td></tr>`;};
  const crows=asc.map(crow).join("");
  const sdiff=tot-you;
  const cmp=crows?`<h3 class="lab-ph3">Week by week · AI vs ${W2c}</h3><table class="lab-tbl lab-cmp"><thead><tr><th>GW</th><th>AI</th><th>${W2c}</th><th>Diff</th><th>Better</th></tr></thead><tbody>${crows}<tr class="tot"><td>Season</td><td>${tot}</td><td>${you}</td><td class="${sdiff>0?"pos":sdiff<0?"neg":""}">${sdiff>0?"+":""}${sdiff}</td><td>${sdiff>0?"AI":sdiff<0?W2c:"Level"}</td></tr></tbody></table><p class="note" data-keep>Settled gameweeks: AI ${aiW} · ${W2c} ${youW}${lvl?` · level ${lvl}`:""}. Both net of transfer hits; season includes the ${A.baseline_points??0} points ${/^you$/i.test(who||"you")?"you":esc(who)} had when the AI copied ${/^you$/i.test(who||"you")?"your":"their"} team at GW${A.cloned_from_gw??"?"}. ● = still being played; * = live score.</p>`:"";
  const state=r.final?`<span class="pill used">Final</span>`:`<span class="pill free">Live · updating</span>`;
  return `<div class="card lab-aires"><h2>AI team results</h2>
    <div class="lab-rsum"><div><span>Season</span><b>AI ${tot}</b><small>${esc(W2)} ${you}</small></div><div><span>GW${p.gw}</span><b>${r.points??"–"}</b><small>${(r.final||prov(p))&&uOf(p)!=null?`${esc(W2)} ${uOf(p)}${prov(p)?" (live)":""} · <i class="${diff>0?"pos":diff<0?"neg":""}">${(diff>0?"+":"")+diff}</i>`:`${esc(W2)} compared once settled`}</small></div><div><span>Bench</span><b>${r.bench_pts??0}</b><small>${r.hits?`−${r.hits} hit`:"no hit"}</small></div></div>
    <p class="note" data-keep>The AI started with the ${A.baseline_points??0} points ${/^you$/i.test(who||"you")?"you":esc(who)} had at GW${A.cloned_from_gw??"?"}. ${state} ${when?`Data as of ${when}.`:""}${r.final?"":" Points show as each match is played; auto-subs and a vice-captain swap are only applied once the gameweek is settled."}</p>
    <div class="lab-stabs" id="labAiGw">${pills}</div>
    <div class="lab-pitch"><div class="lab-lines"><i class="box"></i><i class="six"></i><i class="half"></i><i class="circ"></i></div>${rows}</div>
    <div class="lab-bench">${bench}</div>${subs}${cmp}${aiGapHtml(A,W2,p.gw)}</div>`;
}
// Why you and the AI differ, gameweek by gameweek (vs_ai.split -> history[gw].vs_you, totals in A.vs_you_totals):
// captain (armband's extra multiple), squad (players only one side owned), lineup (both owned, one side started), hits.
function aiGapHtml(A,W2,selGw){
  const T=A.vs_you_totals; const H=Object.values(A.history||{}).filter(h=>h.vs_you).sort((a,b)=>a.gw-b.gw);
  if(!T||!H.length) return "";
  const me=/^you$/i.test(W2), Y=me?"You":esc(W2), yo=me?"you":Y, yp=me?"your":Y+"'s", PARTS=[["captain","Captain"],["squad","Squad"],["lineup","Lineup"],["hits","Hits"]];
  const sg=v=>`<span class="${v>0?"pos":v<0?"neg":""}">${v>0?"+":""}${v}</span>`;
  const hasOther=H.some(h=>h.vs_you.parts.other);
  const row=h=>{const S=h.vs_you; return `<tr class="${h.gw===selGw?"on":""}"><td>GW${h.gw}</td><td><b>${sg(S.gap)}</b></td>${PARTS.map(([k])=>`<td>${sg(S.parts[k]||0)}</td>`).join("")}${hasOther?`<td>${sg(S.parts.other||0)}</td>`:""}</tr>`;};
  const tot=`<tr class="tot"><td>Season</td><td><b>${sg(T.gap)}</b></td>${PARTS.map(([k])=>`<td>${sg(T.parts[k]||0)}</td>`).join("")}${hasOther?`<td>${sg(T.parts.other||0)}</td>`:""}</tr>`;
  const ranked=PARTS.map(([k,l])=>[l,T.parts[k]||0]).filter(x=>x[1]).sort((a,b)=>Math.abs(b[1])-Math.abs(a[1]));
  const says=ranked.length?ranked.map(([l,v])=>`${l.toLowerCase()} ${v>0?yo+" +"+v:"AI +"+(-v)}`).join(" · "):"no difference yet";
  const small=T.n<8?` Only ${T.n} settled gameweek${T.n===1?"":"s"}: a single big haul moves these numbers, so read them as patterns, not proof.`:"";
  const sel=H.find(h=>h.gw===selGw)||H[H.length-1];     // the selected gameweek, or the latest settled one while it is still open
  const what=it=>{const nm=esc(it.name||"?"), pt=`${it.pts} pt${Math.abs(it.pts)===1?"":"s"}`;
    if(it.part==="captain") return `${nm} (${pt}) ${it.you>1&&it.ai>1?"captained by both, different multiple":it.you>1?"captained by "+yo:"captained by the AI"}`;
    if(it.part==="lineup") return `${nm} (${pt}) in both squads, started by ${it.you?yo:"the AI"} only`;
    return `${nm} (${pt}) only in ${it.you?yp:"the AI's"} XI`;};
  const items=sel&&sel.vs_you.items.length?`<p class="note" data-keep><b>GW${sel.gw}</b>: ${sel.vs_you.items.slice(0,6).map(it=>`${what(it)} ${sg(it.d)}`).join("; ")}.</p>`:"";
  return `<h3 class="lab-ph3">Why the gap · ${Y} vs AI</h3><table class="lab-tbl lab-cmp lab-gap"><thead><tr><th>GW</th><th>Gap</th>${PARTS.map(([,l])=>`<th>${l}</th>`).join("")}${hasOther?"<th>Other</th>":""}</tr></thead><tbody>${H.map(row).join("")}${tot}</tbody></table>
<p class="note" data-keep>+ = points ${yo} gained over the AI. Captain = the armband's extra points; Squad = players only one side owned and started; Lineup = players both owned but only one side started; Hits = transfer costs. Settled gameweeks: ${yo} won ${T.won.you}, the AI ${T.won.ai}${T.won.level?`, level ${T.won.level}`:""}. Biggest parts: ${says}.${small}</p>${items}`;
}
function aiDecisionCard(D,who){
  const A=D.ai_team; if(!A) return `<div class="card"><h2>AI decisions</h2><p class="note" data-keep>Nothing yet.</p></div>`;
  const plans=[...(A.plan?[A.plan]:[]),...Object.values(A.history||{}).sort((a,b)=>b.gw-a.gw)];
  const seen=new Set(), list=plans.filter(p=>!seen.has(p.gw)&&seen.add(p.gw));
  let sel=list.length?list[0].gw:null; try{const k=Number(sessionStorage.getItem("lab:aidgw")); if(list.some(h=>h.gw===k)) sel=k;}catch(e){}
  const p=list.find(h=>h.gw===sel); if(!p) return `<div class="card"><h2>AI decisions</h2><p class="note" data-keep>Nothing yet.</p></div>`;
  const R=((A.reviews||{})[String(p.gw)])||null, open=p===A.plan&&!(p.locked);
  const pills=list.map(h=>`<button type="button" data-aidgw="${h.gw}" aria-pressed="${h.gw===p.gw}" class="${h.gw===p.gw?"on":""}">GW${h.gw}${h===A.plan?(h.locked?" 🔒":" ●"):""}</button>`).join("");
  const li=a=>(a||[]).map(x=>`<li>${esc(x)}</li>`).join("");
  const sg=n=>(n>0?"+":"")+n;
  const outcome=d=>{ if(!R) return "";
    if(d.kind==="captain"&&R.captain){ const c=R.captain, e=R.elite;
      return `${esc(c.name)} scored ${c.pts} (×${c.mult}). Best in the XI: ${esc(c.best)} ${c.best_pts}, ranked #${c.best_xp_rank} by the model, so the armband cost ${c.regret} points.`+(e&&e.captain?` Top-50 captain: ${esc(e.captain)} (${Math.round(100*e.captain_share)}%, ${e.captain_pts} pts)${e.agrees?", the same pick":""}.`:""); }
    if(d.kind==="transfer"&&R.transfers){ const t=R.transfers.find(x=>d.title.indexOf(x.in)>=0&&d.title.indexOf(x.out)>=0); if(!t) return "";
      return `${esc(t.in)} ${t.pts_in} pts vs ${esc(t.out)} ${t.pts_out}: ${sg(t.real)} for the week`+(t.pred!=null?` (the model expected ${sg(t.pred)})`:"")+(t.mins_in===0?`; ${esc(t.in)} did not play`:"")+"."; }
    if(d.kind==="xi"&&R.xi){ const x=R.xi, m=(R.misses||[]).map(z=>`${esc(z.name)} ${z.pts} vs ${z.xp} expected (${esc(z.cause)})`).join("; ");
      return `XI scored ${x.pts}; the best possible XI would have scored ${x.hindsight_pts} (${x.regret} left on the table); bench ${x.bench_pts}.`+((x.autosubs||[]).length?` Auto-subs: ${x.autosubs.map(z=>esc(z.out)+" → "+esc(z.in)).join(", ")}.`:"")+(m?` Biggest misses: ${m}.`:""); }
    return ""; };
  const items=(p.decisions||[]).map((d,i)=>{ const o=outcome(d);
    return `<details class="fold" data-keep ${i<3?"open":""}><summary><h3>${esc(d.title)}</h3></summary><ul class="legend-list" data-keep>${li(d.why)}</ul>${(d.alts||[]).length?`<p class="note" data-keep>Next best: ${(d.alts).map(esc).join(" · ")}</p>`:""}${o?`<p class="note lab-outcome" data-keep><b>What happened:</b> ${o}</p>`:""}</details>`; }).join("");
  const none=!(p.decisions||[]).length?`<p class="note" data-keep>The reasons for this gameweek's decisions were not saved (the Decision tab started at GW9).</p>`+(R?[R.captain&&outcome({kind:"captain"}),R.xi&&outcome({kind:"xi"})].filter(Boolean).map(x=>`<p class="note" data-keep>${x}</p>`).join(""):""):"";
  const T=A.review_totals||{}, L=(D.predictions||{}).learning||{}, F=L.factors||{}, ST=(x)=>x&&x.applied?`learned ${labNum(x.factor,2)}`:`${x?x.n:0} of 60 rows${x?`, using ${labNum(x.prior??x.factor,2)}`:""}`;
  const tot=T.gws?`<p class="note" data-keep>Season so far (${T.gws} settled gameweek${T.gws===1?"":"s"}): captain choices cost ${T.captain_regret} points against the best player in the XI; the XI left ${T.xi_regret} points against the best possible XI; transfers delivered ${T.move_real>0?"+":""}${T.move_real} points for the moves compared.${T.elite_n?` The AI captained the same player as the top-50 managers in ${T.elite_agree} of ${T.elite_n} gameweeks.`:""}</p>`:"";
  const learning=`<details class="fold" data-keep><summary><h3>What it is learning from these results</h3></summary><ul class="legend-list" data-keep><li>Rest multiplier: ${ST(F.rest)}</li><li>Minutes-falling multiplier: ${ST(F.minutes)}</li><li>Reported-rotation multiplier: ${ST(F.rotation)}</li><li>Top-rated players (captain pool): ${(L.top||{}).applied?`shifted ${labNum(L.top.shift,2)} pts`:`${(L.top||{}).n||0} of 40 rows, no shift yet`}</li><li>Top-50 managers' ownership bonus: ${(L.elite||{}).own_applied?`learned weight ${labNum(L.elite.own_weight,2)}`:`${(L.elite||{}).own_n||0} of 150 rows, using 0.40`}; captain tie-break: ${(L.elite||{}).cap_applied?`weight ${labNum(L.elite.cap_weight,2)}`:`${(L.elite||{}).cap_n||0} of 60 rows, off`}</li><li>Free-move hurdle: ${(L.transfers||{}).applied?`raised ×${labNum(L.transfers.mult,2)}`:`${(L.transfers||{}).n||0} of 10 moves reviewed, unchanged`}</li></ul><p class="note" data-keep>Every number is pulled towards today's value until enough settled results back it, and bounded, so one bad week cannot swing the AI.</p></details>`;
  return `<div class="card"><h2>AI decisions · GW${p.gw} ${open?'<span class="pill free">open</span>':p.locked?'<span class="pill">locked</span>':""}</h2><div class="lab-stabs" id="labAiDGw">${pills}</div>${tot}${items}${none}${learning}</div>`;
}
// ---------------------------------------------------------------- CHANCE-VOLUME LISTS (Fantasy Football Scout rule; signals._imminent_understat)
function imminentCards(D){
  const IM=((D.xg_signal||{}).imminent)||{};
  const key=r=>r.name+"|"+r.club;
  const pool={}; (((D.targets||{}).pool||{})["1"]||[]).forEach(r=>{pool[key(r)]=r;});
  const reg={}; (((D.regression||{}).rows)||[]).forEach(r=>{reg[r.name+"|"+r.club]=r;});
  const sp={}; (((D.set_pieces||{}).rows)||[]).forEach(c=>[["pens","pens"],["fks","free kicks"],["corners","corners"]].forEach(([k,l])=>(c[k]||[]).forEach(t=>{if(t.status==="out")return;(sp[t.name+"|"+c.club]=sp[t.name+"|"+c.club]||[]).push(l);})));
  const inj={}; (((D.injury_watch||{}).rows)||[]).forEach(r=>{inj[r.name+"|"+r.club]=r;});
  const sg=n=>(n>0?"+":"")+labNum(n,2);
  const chips=(r,kind)=>{
    const k=key(r), out=[], P=pool[k], R=reg[k], S=sp[k], J=inj[k];
    const season=kind==="goal"?r.season_gap_g:r.season_gap_a;
    if(season!=null){
      if(kind==="goal") out.push(season<=-1.5?`<b class="neg">Season-long underfinisher (${sg(season)} vs xG)</b> · not owed a goal`:`Chances good, finishing record fine this season (${sg(season)} vs xG): unlucky`);
      else out.push(season<=-1.5?`<b class="neg">Season-long under-assister (${sg(season)} vs xA)</b>`:`Season assists vs xA ${sg(season)}`);
    }
    if(S) out.push(`Takes ${[...new Set(S)].join(", ")}`);
    if(P&&P.start!=null) out.push(`Starts ~${P.start}%`);
    if(r.mins&&r.gws) out.push(`${Math.round(r.mins/r.gws)} min per appearance${r.mins/r.gws<70?" (often subbed)":""}`);
    if(J&&J.label) out.push(`<b class="neg">FPL flag: ${esc(J.label)}${J.chance!=null&&J.chance<100?" "+J.chance+"%":""}</b>`);
    if(R) out.push(`Season gap: ${esc(R.label)}`);
    out.push(`Next ${esc(r.next||"–")}${r.fdr!=null?" (FDR "+r.fdr+")":""}`);
    return out;
  };
  const row=kind=>r=>{
    const isG=kind==="goal";
    const main=isG?`<td>${sg(r.goal_delta)}</td><td>${r.shots} · ${r.box!=null?r.box:"–"} · ${r.sot}</td><td>${r.big}${r.big_missed!=null?` (${r.big_missed})`:""}</td>`
                  :`<td>${sg(r.assist_delta)}</td><td>${r.cc}</td><td>${r.big_cc}</td>`;
    const det=isG?`${r.mins!=null?r.mins+" min · ":""}${r.goals} goal${r.goals===1?"":"s"} · non-penalty xG ${labNum(r.npxg!=null?r.npxg:r.xg,2)}${r.pens?` · ${r.pens} penalty`:""}`
                 :`${r.mins!=null?r.mins+" min · ":""}${r.assists} assist${r.assists===1?"":"s"} · xA ${labNum(r.xa,2)} · from corners ${r.corner_cc==null?"–":r.corner_cc} · from crosses ${r.cross_cc==null?"–":r.cross_cc}`;
    return `<tr><td class="n"><b>${esc(r.name)}</b> <em>${esc(r.club)} ${esc(r.pos)}</em> <button type="button" class="lab-inf" data-inf="1" aria-label="Show details" aria-expanded="false">i</button></td>${main}</tr><tr class="lab-det" hidden><td colspan="4">${det}<br>${chips(r,kind).join(" · ")}</td></tr>`;
  };
  const table=(kind,title,head,rule)=>{
    const rows=(IM[kind]||[]).map(row(kind)).join("");
    return `<h3 class="lab-ph3">${title}</h3><p class="note" data-keep>${esc(rule)}. Players ${W.ownp} are in the squad table above.</p>${rows?`<table class="lab-atk"><thead><tr><th>Player</th>${head}</tr></thead><tbody>${rows}</tbody></table>`:`<p class="note" data-keep>None meet the rule right now.</p>`}`;
  };
  return `${table("goal","Goals · chance volume, no goal yet","<th>xG Δ</th><th>Shots·box·SoT</th><th>Big (missed)</th>",IM.goal_rule||"")}
    ${table("assist","Assists · chance volume, no assist yet","<th>xA Δ</th><th>Chances</th><th>Big</th>",IM.assist_rule||"")}
    <ul class="legend-list" data-keep><li>Same screen as Fantasy Football Scout's Goals / Assists Imminent. xG Δ = goals minus non-penalty xG (xA Δ = assists minus xA), most negative first. Big = shots worth 0.3+ xG (missed = not scored). Shots·box·SoT = shots, from inside the penalty area, on target. Understat data; its xG differs a little from FPL's.</li>
    <li><b>Not a "due" list.</b> Over two seasons, players who fit this screen scored 0.90x to 0.97x their xG over the next four gameweeks: the chances are real, a goal is not owed. Tap the i for role, minutes, injury flag and the season-long finishing record.</li></ul>`;
}
// ---------------------------------------------------------------- REGRESSION TRACKER (regression.py -> data["regression"])
function regSpark(v){
  if(!v||v.length<2) return "";
  const w=96,h=26,lo=Math.min(0,...v),hi=Math.max(0,...v),sp=(hi-lo)||1, y=x=>(h-2-((x-lo)/sp)*(h-4)).toFixed(1), step=w/(v.length-1);
  const pts=v.map((x,i)=>`${(i*step).toFixed(1)},${y(x)}`).join(" ");
  return `<svg class="lab-spark" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" aria-hidden="true"><line x1="0" x2="${w}" y1="${y(0)}" y2="${y(0)}" class="z"/><polyline points="${pts}" fill="none"/><circle cx="${w}" cy="${y(v[v.length-1])}" r="2.2"/></svg>`;
}
function regressionCard(D,mine){
  const R=D.regression||{}, rows=(R.rows||[]).filter(r=>!!r.yours===!!mine);
  const ttl=mine?"Regression · "+W.players:"Regression tracker · players "+W.notown;
  if(!rows.length) return `<div class="card"><h2>${ttl}</h2><p class="note" data-keep>${mine?"None of "+W.players+" is flagged as over- or underperforming right now.":"Appears once players "+W.notown+" are flagged on the XGA tab and the next refresh has read their gameweek history."}</p></div>`;
  const B=R.baseline||{}, bo=(B.over||B.both&&B.both.over)||{}, bu=(B.under||B.both&&B.both.under)||{};
  const o4=(bo.next4||{}), o8=(bo.next8||{}), u4=(bu.next4||{}), u8=(bu.next8||{});
  const sg=n=>(n>0?"+":"")+labNum(n,2);
  const base=(B.both||B).over?`<p class="note" data-keep><b>What history says.</b> Over two seasons, attackers who reached +${(B.over_at||2)} above their expected goals and assists kept going: over their next 4 gameweeks they scored ${sg(o4.period_gap)} more than expected (and ${sg(o8.period_gap)} over 8), and only ${Math.round(100*(o8.share_moved_toward_zero||0))}% had a smaller gap after 8 gameweeks. Players ${labNum(Math.abs(B.under_at||-1.5),1)}+ below expectation improved only a little (${sg(u4.period_gap)} over 4, ${sg(u8.period_gap)} over 8). So a gap is a watch signal, not a sell or buy order, and the rows below show who is really cooling.</p>`:"";
  const group=(side,title)=>{
    const list=rows.filter(r=>r.side===side).sort((a,b)=>(b.yours-a.yours)||(a.status==="back")-(b.status==="back")||Math.abs(b.gap)-Math.abs(a.gap));
    if(!list.length) return "";
    const card=r=>{
      const unit=r.kind==="luck"?"goals conceded vs xGC":"G+A vs xGI";
      const since=r.status==="back"?`back to the mean since GW${r.back_gw}`:(r.peak_gw&&Math.abs(r.gap)<Math.abs(r.peak)-0.3?`down ${labNum(Math.abs(r.peak)-Math.abs(r.gap),1)} from its GW${r.peak_gw} peak`:`flagged GW${r.flag_gw||"?"}`);
      return `<div class="lab-reg ${r.status}"><div class="top"><span class="n">${esc(r.name)} <em>${esc(r.club||"")} ${esc(r.pos)}</em>${r.yours?` <i class="b you">${W.yours}</i>`:""}</span><span class="pill st-${r.status}">${esc(r.label)}</span></div>
        <div class="mid"><div class="g"><b>${sg(r.gap)}</b><small>${unit}</small></div><div class="l4"><b>${sg(r.last4)}</b><small>last 4 GWs</small></div>${regSpark(r.series)}</div>
        <p class="note" data-keep>${esc(since)}${r.owned_pct?` · ${labNum(r.owned_pct,1)}% owned`:""}</p></div>`;};
    const shown=list.filter((r,i)=>r.yours||i<8), rest=list.filter(r=>!shown.includes(r));
    return `<h3 class="lab-ph3">${title}</h3><div class="lab-regs">${shown.map(card).join("")}</div>${rest.length?`<details class="fold" data-keep><summary><h4 class="lab-ph4">${rest.length} more</h4></summary><div class="lab-regs">${rest.map(card).join("")}</div></details>`:""}`;};
  return `<div class="card"><h2>${ttl} · to GW${R.gw}</h2>
    <p class="note" data-keep>Players flagged as over- or underperforming their expected numbers, with the gap built up gameweek by gameweek. Positive = ahead of expectation (G+A above xGI, or fewer goals conceded than xGC for defenders and keepers). The line is the season gap by gameweek; "last 4 GWs" is how much it moved recently.</p>
    ${base}${group("over","Running ahead of expectation")}${group("under","Running behind expectation")}
    <ul class="legend-list" data-keep><li>Cooling / Warming up: the gap has fallen back by 0.5+ from its recent high (last five gameweeks) or over the last four</li><li>Still running hot / Still cold: the gap widened by 0.5+ in the last four</li><li>Back to the mean: the gap is under 1.0 after having been flagged; it stays listed for 3 gameweeks</li></ul></div>`;
}
function renderRegression(D){ labInto("stratRegress","Regression",()=>regressionCard(D,false)); labInto("revRegress","Regression",()=>regressionCard(D,true)); }
function renderAiTeam(D,who){
  const a=document.getElementById("aiPlan"), r=document.getElementById("aiResults"), dc=document.getElementById("aiDecision");
  const res=()=>{ if(r) r.innerHTML=labSafe("AI team results",()=>aiResultsCard(D,who)); };
  const paint=()=>{ if(a) a.innerHTML=labSafe("AI team plan",()=>aiPlanCard(D,who))+labSafe("AI team changes",()=>aiChangesCard(D.ai_team)); res(); if(dc) dc.innerHTML=labSafe("AI decisions",()=>aiDecisionCard(D,who)); };
  paint(); window.labRepaintAi=res;      // loadLive repaints the results when a live snapshot lands
  if(dc&&!dc.dataset.wired){ dc.dataset.wired="1"; dc.addEventListener("click",e=>{const b=e.target.closest("[data-aidgw]"); if(!b) return; try{sessionStorage.setItem("lab:aidgw",b.dataset.aidgw);}catch(_){} paint();}); }
  if(r&&!r.dataset.wired){
    r.dataset.wired="1";
    r.addEventListener("click",e=>{const b=e.target.closest("[data-aigw]"); if(!b) return; try{sessionStorage.setItem("lab:aigw",b.dataset.aigw);}catch(_){} paint();});
    // keep the results current while the page is open: re-read the data file every 5 minutes and repaint when the AI team moved
    const src=([...document.scripts].find(s=>/(^|\/)(bacalhau-)?data\.js(\?|$)/.test(s.getAttribute("src")||""))||{}).src;
    if(src){ const url=src.split("?")[0]; let last=(D.ai_team||{}).generated_at;
      setInterval(async()=>{ if(document.hidden) return; try{ const t=await (await fetch(url+"?t="+Date.now(),{cache:"no-store"})).text(); const j=JSON.parse(t.slice(t.indexOf("{"),t.lastIndexOf("}")+1));
        if(j.ai_team&&j.ai_team.generated_at!==last){ last=j.ai_team.generated_at; D.ai_team=j.ai_team; if(j.generated_at) D.generated_at=j.generated_at; paint(); } }catch(e){ console.warn("data re-read",e); } },5*60*1000); }
  }
}

// Daily check (refresh.py build_daily_check): injuries, news, price moves and new rotation risks for
// everyone you own plus the AI team, compared with the previous run. Shown on the Season tab.
function dailyCheckCard(D){
  const C=D.daily_check; if(!C) return "";
  const ET=iso=>aiWhen(iso);
  const icon={availability:"🩹",news:"📰",price:"£",rotation:"🔄"};
  const li=c=>`<li><span class="who">${esc(String(c.who||"").replace("your squad",W.squad))}</span> <span class="note">${esc(ET(c.at))}</span><div class="detail">${icon[c.kind]||""} ${esc(c.text)}</div></li>`;
  const now=(C.changes||[]).map(li).join("");
  const earlier=(C.history||[]).filter(c=>c.at!==C.checked_at).slice().reverse().slice(0,25).map(li).join("");
  return `<div class="card"><h2>Daily check</h2><ul class="note-list"><li>Last ran ${esc(ET(C.checked_at))} · watching ${C.watching??"–"} players (${W.squad} and the AI team) for injuries, news, price moves and rotation risk</li><li>The program refreshes at least twice a day, more on match days</li></ul>${now?`<ul class="chiplist">${now}</ul>`:`<p class="note">Nothing new since the last check${C.previous_check?` (${esc(ET(C.previous_check))})`:""}.</p>`}${earlier?`<details class="fold"><summary><h3>Earlier changes</h3></summary><ul class="chiplist">${earlier}</ul></details>`:""}</div>`;
}
function aiChangesCard(A){
  if(!A) return "";
  const icon={risk:"⚠️",swap:"🔁",transfer:"🔁",captain:"©️","after-lock":"🔒",chip:"🎟️"};
  // Oldest first: group consecutive entries sharing the same check time (one refresh = one header).
  const groups=[];
  // Only what CHANGED is listed (the plan card above already says what the plan is): legacy per-player "swap" lines repeat the
  // plan and are dropped.
  (A.changes||[]).filter(c=>c.kind!=="swap").forEach(c=>{const g=groups[groups.length-1];if(g&&g.at===c.at&&g.gw===c.gw)g.items.push(c);else groups.push({at:c.at,gw:c.gw,items:[c]});});
  const key=g=>{const m=[];g.items.forEach(c=>{if(c.kind==="transfer")(c.moves||[]).forEach(x=>m.push(x.out+">"+x.in));});return m.sort().join("|");};
  // A->B->A: the middle check's transfers were undone by the check after it (render only).
  groups.forEach((g,i)=>{
    const k=key(g);
    if(i>=2&&k&&groups[i-2].gw===g.gw&&groups[i-1].gw===g.gw&&key(groups[i-2])===k){
      const mid=groups[i-1], km=key(mid);
      if(km&&km!==k) mid.items.forEach(c=>{if(c.kind==="transfer")c._rev=true;});
    }
  });
  const pill=t=>`<span style="display:inline-block;border-radius:999px;padding:1px 7px;font-size:11px;font-weight:600;background:rgba(128,128,128,.22);color:var(--muted,#999);white-space:nowrap">${esc(t)}</span>`;
  const line=c=>{
    let t=`${icon[c.kind]||""} ${esc(c.text)}`;
    if(c.kind==="transfer"){
      const cause=c.cause?pill(c.cause+(c.cause_ref?" · "+c.cause_ref:"")):"";
      if(c._rev) return `<div class="detail" style="opacity:.6"><s>${t}</s> ${cause} ${pill("reverted")}</div>`;
      t+=cause?" "+cause:"";
    }
    return `<div class="detail">${t}</div>`;
  };
  const rows=groups.slice().reverse().slice(0,5).map(g=>`<li><span class="who">GW${esc(g.gw)} · ${esc(aiWhen(g.at))}</span>${g.items.map(line).join("")}</li>`).join("")||`<li><span class="note">No changes since the plan was first made.</span></li>`;
  return `<div class="card"><h2>AI team · what changed</h2><p class="note">Checked ${esc(aiWhen(A.last_check))} · re-checks every refresh until it locks. Only changes are listed.</p><ul class="chiplist">${rows}</ul></div>`;
}

// Chips tab: Free Hit / Wildcard player-for-player points, previous squad vs new squad (collapsed by default).
function chipCompareFold(c){
  if(!c||!(c.rows||[]).length) return "";
  const cell=x=>x?`${esc(x.name)} <b>${x.pts}</b>`:"–";
  const rows=c.rows.map(r=>`<tr class="${r.kept?"kept":""}"><td>${esc(r.pos)}</td><td>${cell(r.old)}</td><td>${cell(r.new)}</td></tr>`).join("");
  const d=c.new_total-c.old_total, b=c.new_best-c.old_best;
  return `<details class="fold"><summary><span class="foldsum">Player for player · ${c.old_total} vs ${c.new_total} (${sign(d)})</span></summary><table class="table-compact"><thead><tr><th style="width:16%">Pos</th><th style="width:42%">Before</th><th style="width:42%">After</th></tr></thead><tbody>${rows}<tr><td><b>All 15</b></td><td><b>${c.old_total}</b></td><td><b>${c.new_total}</b></td></tr><tr><td><b>Best XI</b></td><td><b>${c.old_best}</b></td><td><b>${c.new_best}</b></td></tr></tbody></table></details>`;
}

// ---- shared by index.html and bacalhau.html (moved out of the pages) ----
function paintTabs(){
  const g=TAB_GROUPS.find(x=>x.id===activeGroup)||TAB_GROUPS[0];
  const groups=TAB_GROUPS.map(x=>`<button class="group ${x.id===activeGroup?"on":""}" data-group="${x.id}" aria-pressed="${x.id===activeGroup}">${x.label}</button>`).join("");
  // A group with only one tab has nothing to switch between, so the pill row
  // is just a lone, oddly-small-looking button — skip it for single-tab
  // groups (e.g. Leagues) instead of rendering a selector with one option.
  const pills=g.tabs.length>1?`<div class="tab-pills">${g.tabs.map(([id,label])=>`<button class="${id===activeTab?"on":""}" data-id="${id}" aria-pressed="${id===activeTab}">${label}</button>`).join("")}</div>`:"";
  document.getElementById("tabs").innerHTML=`<div class="tab-groups">${groups}</div>${pills}`;
  document.querySelectorAll("section").forEach(s=>s.classList.toggle("on",s.id===activeTab));
  saveTab(TAB_KEY,activeTab);
}
function gwTable(){const rows=(D.gameweeks||[]).map(g=>{const chip=g.chip?` <span class="pill used">${esc(g.chip)}</span>`:"";return `<tr><td>GW${g.gw}${chip}</td><td><b>${g.points}</b></td><td>${g.field_avg??"-"}</td><td class="${cls(g.delta)}">${sign(g.delta)}</td><td>${g.bench}</td><td>${g.transfers}</td><td>${fmt(g.rank)}</td></tr>`;}).join("");return `<div class="card"><h2>Gameweek log</h2><div class="table-scroll"><table><thead><tr><th>GW</th><th>Pts</th><th>Field</th><th>d</th><th>Bench</th><th>Tr</th><th>OR</th></tr></thead><tbody>${rows}</tbody></table></div></div>`;}
function chipClass(gw,name){const t=((D.bench_audit&&D.bench_audit[gw]&&D.bench_audit[gw].bench_tags)||{})[name];return t?"chip "+esc(t):"chip sit";}
function bar(label,val,max,klass){const pct=Math.max(4,Math.round(100*val/Math.max(max,1)));return `<div class="barrow"><span>${label}</span><div class="track"><i class="${klass||""}" style="width:${pct}%"></i></div><b>${esc(val)}</b></div>`;}
// A Wildcard is permanent: the squad you kept after it against the one you held before it, gameweek by gameweek
// (chips.wildcard_running). Raw points of all 15 players, bench included, no captain multiplier.
function chipRunning(R){
  if(!R||!(R.rows||[]).length) return "";
  const rows=R.rows.map(r=>`<tr><td>GW${r.gw}</td><td>${r.old}</td><td>${r.new}</td><td class="${cls(r.diff)}">${sign(r.diff)}</td></tr>`).join("");
  return `<details class="fold"><summary>Since the Wildcard · <b class="${cls(R.diff)}">${sign(R.diff)}</b> over ${R.rows.length} GW${R.rows.length===1?"":"s"}</summary><p class="note">The 15 ${W.you} held in GW${R.kept_gw} (kept unchanged) against the 15 ${W.you} actually held each week, raw points, bench included, no captain multiplier.${R.hits?` Hits taken since: -${R.hits}.`:""}</p><table class="table-compact"><thead><tr><th>GW</th><th>Kept</th><th>Actual</th><th>Diff</th></tr></thead><tbody>${rows}<tr><td><b>Total</b></td><td><b>${R.old_total}</b></td><td><b>${R.new_total}</b></td><td class="${cls(R.diff)}"><b>${sign(R.diff)}</b></td></tr></tbody></table></details>`;
}
function chipRow(label,key){const gw=co[key];const used=gw!=null;const net=used&&CHIP_NET[key]?CHIP_NET[key].net:null;const note=used&&CHIP_NET[key]?CHIP_NET[key].note:"";return `<li><span class="who">${esc(label)}</span><span>${used?`<span class="pill used">Used GW${gw}</span>`:`<span class="pill free">Not used</span>`} ${used&&net!=null?`<b class="${net>=0?"pos":"neg"}">${sign(net)}</b> <span class="note">${esc((CHIP_NET[key]||{}).label||"")}</span>`:`<span class="note">—</span>`}</span><div class="detail">${used&&CHIP_NET[key]&&CHIP_NET[key].compare?chipCompareFold(CHIP_NET[key].compare):esc(used?(note||"Result not available yet."):"Still available.")}${used&&CHIP_NET[key]&&CHIP_NET[key].running?chipRunning(CHIP_NET[key].running):""}</div></li>`;}
function srcChips(list){return (list||[]).map(s=>`<span class="pill free">${esc(s)}</span>`).join(" ");}
function fhHead(A){
  const cn=(D.chip_net||{}).freehit;
  if(cn&&cn.net!=null) return `<p class="note">Net <b class="${cls(cn.net)}">${sign(cn.net)}</b> · the Free Hit squad against the one before it, player for player, bench included, no captain multiplier (same as the Chips tab)</p>${cn.compare?chipCompareFold(cn.compare):""}<p class="note">Lineups as actually played, with captain and auto-subs:</p>`;
  return `<p class="note">Net <b class="${cls(A.net)}">${sign(A.net)}</b></p><p class="note">${esc(A.why||"")}</p>`;
}

function benchBlock(key,title,open){
  const b=D.bench_audit&&D.bench_audit[key]; if(!b)return"";
  const max=Math.max(b.you,b.process,b.hindsight,1);
  const xpOf=n=>(b.xp&&b.xp[n]!=null)?` title="${esc(n)}: ${Number(b.xp[n]).toFixed(1)} expected points before the deadline"`:"";
  const yours=(b.your_bench||[]).map(x=>`<div class="${chipClass(key,x[0])}"${xpOf(x[0])}>${esc(x[0])} · ${esc(x[1])}</div>`).join("");
  const should=(b.better_bench||[]).map(x=>`<div class="chip ok">${esc(x[0])} · ${esc(x[1])}</div>`).join("");
  // The first bar is the only judgment: green if the team matched/beat the
  // process benchmark (the best XI knowable pre-deadline), red if it fell
  // short of it. Process/Hindsight are reference lines, not verdicts — in
  // particular Hindsight is pure outcome (unknowable in advance), so coloring
  // it "bad" would imply it should have hit an unhittable target.
  const youKls=b.you>=b.process?"good":"bad", E=esc;
  return `<details class="card fold"${open?" open":""}><summary><h2>${title}</h2><span class="foldsum"><b class="${youKls==="good"?"pos":"neg"}">${W.You} ${E(b.you)}</b> · Process ${E(b.process)} · Hindsight ${E(b.hindsight)}</span></summary>${bar(W.You,b.you,max,"you")}${bar("Process",b.process,max,"proc")}${bar("Hindsight",b.hindsight,max,"hind")}<p class="note">${W.Your} bench</p><div class="xi">${yours}</div><p class="note">Started, but the process XI would have left them out ${b.basis==="xp"?"(judged on the model's expected points before the deadline: minutes, fitness, fixtures, odds; not on points scored)":"(judged on minutes before the deadline, not on points; no saved expected points for this gameweek)"}</p><div class="xi">${should}</div></details>`;
}
function newsCard(title, vs){
  // Own/missing used to be one <li> per player with a full repeated sentence
  // ("X is heavily featured in GW6 coverage — mentioned by N/16 accounts.") —
  // readable for 1-2 names, but this squad-vs-consensus list routinely runs
  // to 8-9 players and that read as a wall of near-identical paragraphs. The
  // structured fields newsVsSquad already carries (mentions/tags) make a
  // table the same information in a fraction of the height.
  const tagTxt=tags=>(tags&&tags.length)?esc(tags.join(", ")):"–";
  const rowHtml=r=>`<tr><td>${nameCell(r.name,r.club)}</td><td>${r.mentions}</td><td>${tagTxt(r.tags)}</td></tr>`;
  const tblHead=`<thead><tr><th style="width:46%">Player</th><th style="width:18%">Mentions</th><th style="width:36%">Tags</th></tr></thead>`;
  const tbl=(rows,empty)=>rows.length?`<table class="table-compact">${tblHead}<tbody>${rows.map(rowHtml).join("")}</tbody></table>`:`<p class="note">${empty}</p>`;
  const fadeLi=vs.fade.length?vs.fade.map(raw=>{const x=esc(raw);return `<li><span class="who">${x.split(" · ")[0]}</span><div class="detail">${x.includes(" · ")?x.split(" · ").slice(1).join(" · "):x}</div></li>`;}).join(""):`<li><span class="note">No fade conflict.</span></li>`;
  const cap=vs.caps[0]?`<p class="note">Captain check: ${esc(vs.caps[0])}</p>`:"";
  return `<div class="card"><h2>${title}</h2><h3>Own and agreed</h3>${tbl(vs.owned,"None of the agreed names are in this squad.")}<h3>Missing and agreed</h3>${tbl(vs.missing,`${W.You} already own the agreed targets, or none were named.`)}<h3>Fade, but ${W.you} still start them</h3><ul class="chiplist">${fadeLi}</ul>${cap}</div>`;
}
function renderTargets(){
  const T=D.targets||{};
  const H=T.horizons||{};
  const scoreCls=s=>s>=5?"pos":s<0?"neg":"";
  const tgtHead=`<thead><tr><th style="width:22%">Player</th><th style="width:9%">Pos</th><th style="width:11%">Cost</th><th style="width:13%">Score</th><th style="width:8%">xP</th><th style="width:12%">Top 50</th><th style="width:25%">Why</th></tr></thead>`;
  const buildCard=key=>{
    const h=H[key]||{};
    const n=h.horizon??Number(key);
    const whyPick=w=>{const arr=w||[], pref=["Reliable DEFCON","Due a return","Kind run"];const top=pref.filter(p=>arr.includes(p));const rest=arr.filter(x=>!top.includes(x)&&x!=="Sell-high risk"&&x!=="Great value"&&x!=="In form"&&x!=="Strong xGI");return (top.length?top:arr.filter(x=>x!=="Sell-high risk")).slice(0,2);};
    const sigPick=s=>{const arr=(s||[]).filter(x=>!/^Top-\d+ own/.test(x)&&!/rivals own/.test(x)&&!/^Price/.test(x));const news=arr.find(x=>/^News/.test(x));const set=arr.find(x=>/penalt|free kick|corner/i.test(x));return [news||set].filter(Boolean).slice(0,1);};
    const list=(h.top||[]).slice().sort((a,b)=>(b.score-a.score)||((b.xp??0)-(a.xp??0))).filter(r=>r.xp==null||r.xp/Math.max(1,n)>=2.5);
    const rows=list.map(r=>{const why=whyPick(r.why), sig=sigPick(r.sig);return `<tr><td>${nameCell(r.name,r.club)}</td><td>${esc(r.pos)}</td><td>${money(r.cost)}</td><td class="${scoreCls(r.score)}"><b>${r.score}</b></td><td>${r.xp!=null?r.xp:"–"}</td><td>${r.elite_pct!=null?r.elite_pct+"%":"–"}</td><td style="white-space:normal">${esc(why.join(" · ")||"–")}${sig.length?`<div class="note">${esc(sig.join(" · "))}</div>`:""}</td></tr>`;}).join("")||`<tr><td colspan="7"><span class="note">No qualifying players yet.</span></td></tr>`;
    const cards=list.map(r=>{const why=whyPick(r.why), sig=sigPick(r.sig);const sub=[...why,...sig].slice(0,2).join(" · ");return `<div class="tgt-card"><div class="tgt-main"><b>${esc(r.name)}</b><div class="tgt-meta"><span class="club">${esc(r.club)}</span> · ${esc(r.pos)}</div>${sub?`<div class="tgt-why">${esc(sub)}</div>`:""}</div><div class="tgt-price">${money(r.cost)}</div><div class="tgt-stat"><span>score</span><b class="${scoreCls(r.score)}">${r.score}</b></div><div class="tgt-stat"><span>xP</span><b>${r.xp!=null?r.xp:"–"}</b></div></div>`;}).join("")||`<div class="note">No qualifying players yet.</div>`;
    return `<div class="card"><h2>Target · next ${n} GW${n===1?"":"s"}</h2><div class="tgt-cards">${cards}</div><ul class="note-list"><li>League-wide shortlist combining Strategy tab signals (form, xGI/90, DEFCON, value, xG/xA regression) with Intel tab's News consensus</li><li>Score is a plain point count, not a hidden formula — see the Why column and legend below. xP is the program's expected points over the horizon (it already includes xG/xA, minutes, fixtures, rotation and fitness); the small grey line is news, top-50 ownership, price and rivals</li><li>Only players ${W.own} — everyone in the current squad is left out</li><li>Excludes anyone FPL itself flags as unavailable (${T.min_minutes??"?"}+ mins played to qualify)</li></ul><table class="table-compact tgt-table">${tgtHead}<tbody>${rows}</tbody></table><ul class="legend-list"><li>In form = FPL form ≥6.0 (+2)</li><li>Strong xGI = xG+xA per 90 ≥0.5, non-GKP (+2)</li><li>Reliable DEFCON = clears the defensive-actions threshold for their position (+1)</li><li>Great value = top 25% points-per-£1m for their position (+1)</li><li>Due a return = underperforming their xGI by 2+ (buy-low signal) (+1) · Sell-high risk = overperforming their xGI by 2+ (-1)</li><li>Kind run = average fixture difficulty ≤2.6 over this horizon (+1)</li><li>News backed = tagged a transfer target in Intel coverage (+1) · Fade signal = tagged fade/sell or injury/doubt (-1)</li><li>Doubt = FPL flags a fitness doubt — shown, never scored</li></ul></div>`;
  };
  labInto("target1","Target",()=>buildCard("1"));
  labInto("target3","Target",()=>buildCard("3"));
  labInto("target6","Target",()=>buildCard("6"));
}

// ---- Intel > News (v1.6.0). One digest per team (data.news_digest, news_digest.py): My squad and Transfer targets, each with confirmed
// injuries, best captain picks, most likely to score and good / bad players. Every figure is the program's own model or FPL's own
// status field; press lines are optional and are already filtered on the Python side (72h, last deadline, same-surname split).
function ndTeamLabel(){return (typeof W!=="undefined"&&W.Squad)||"My squad";}
function ndEt(iso){ // "Dec 29, 11:20 AM ET" from "2026-12-29T16:20Z" (DST handled by Intl, never a fixed offset)
  const d=new Date(iso); if(isNaN(+d)) return "";
  return new Intl.DateTimeFormat("en-US",{timeZone:TZ,month:"short",day:"numeric",hour:"numeric",minute:"2-digit",hour12:true}).format(d)+" ET";
}
// Rows are short on purpose: name, opponent, one figure, one reason. A row with a press line or named sites opens on tap (iOS has no
// hover). Model rows do not repeat "FPL Lab model + time"; the header gives it once. FPL's own flags keep their source and time.
function ndWhy(t){t=String(t||"").replace(/(\(form [^)]*\))\. form [\d.]+/,"$1").replace(/\. form /g," · form ").trim(); return t.charAt(0).toUpperCase()+t.slice(1);}
function ndFx(r){return `${esc(r.club)}${r.fixture&&r.fixture!=="-"?" · "+esc(r.fixture).replace(/ (\([HA]\))/g,"&nbsp;$1"):""}`;}
function ndTags(r,skip){
  const ag=r.agree&&r.agree.label?r.agree:null;
  const tags=(r.tags||[]).filter(t=>!(ag&&/press says/i.test(t))&&!(skip||/^(Keep & start|Avoid)$/).test(t)).map(t=>`<span class="pill ${/^(Sell|Out|Avoid|Flagged|Bench|Sell later)$/.test(t)||/press says sell/i.test(t)?"used":/penalt|Plan|Keep|Trending/i.test(t)?"free":"mid"}">${esc(t.charAt(0).toUpperCase()+t.slice(1))}</span>`);
  if(ag) tags.push(`<span class="pill nd-ag ${ag.fit==="differs"?"mid":ag.fit==="agrees"?"free":"info"}">${ag.fit==="differs"?"But ":""}${esc(ag.label)}</span>`);
  return tags.length?`<div class="nd-t">${tags.join("")}</div>`:"";
}
function ndRow(r){
  const names=(r.agree&&r.agree.label&&r.agree.names)||[], fpl=r.source&&!/FPL Lab model/.test(r.source);
  const press=r.press?`<p class="nd-p">${esc(r.press.text)} <a href="${safeHref(r.press.url)}" target="_blank" rel="noopener">${esc(r.press.source)}</a>${r.press.published?" · "+esc(r.press.published):r.press.at_et?" · checked "+esc(r.press.at_et):""}</p>`:"";
  const more=press+(names.length?`<p class="nd-p">Sites: ${esc(names.join(", "))}</p>`:"");
  const main=`<div class="nd-h"><span class="nd-n"><b>${esc(r.name)}</b> <span class="nd-fx">${ndFx(r)}</span></span><span class="nd-k">${esc(r.key)}</span></div>${ndTags(r)}<div class="nd-w">${esc(ndWhy(r.reason))}${more?' <span class="nd-more"></span>':""}</div>${fpl?`<div class="nd-s">${r.url?`<a href="${safeHref(r.url)}" target="_blank" rel="noopener">${esc(r.source)}</a>`:esc(r.source)}${r.at_et||!r.url?" · "+esc(r.at_et||ndEt(r.at)):""}</div>`:""}`;
  return more?`<li class="nd-row"><details class="nd-d"><summary>${main}</summary>${more}</details></li>`:`<li class="nd-row">${main}</li>`;
}
function ndList(rows,none){return rows&&rows.length?`<ul class="nd-list">${rows.map(ndRow).join("")}</ul>`:`<p class="nd-none" data-keep>${esc(none)}</p>`;}
function ndSec(title,body,tone){return `<div class="nd-sec"><h3 class="nd-st${tone?" "+tone:""}">${esc(title)}</h3>${body}</div>`;}
function ndCaps(rows){
  if(!rows.length) return `<p class="nd-none" data-keep>No fit player with a fixture.</p>`;
  const xp=r=>parseFloat(String(r.key||"").replace(/[^\d.]/g,"")), t=rows[0], gap=rows[1]?xp(t)-xp(rows[1]):NaN;
  const fit=r=>(r.tags||[]).filter(x=>/fit/.test(x)).map(x=>` <span class="pill mid">${esc(x)}</span>`).join("");
  const role=r=>(r.tags||[]).includes("Plan captain")?'<span class="nd-arm">C</span>':(r.tags||[]).includes("Plan vice")?'<span class="nd-arm v">V</span>':"";
  return `<div class="nd-cap"><div class="nd-h"><span class="nd-n">${role(t)}<b>${esc(t.name)}</b> <span class="nd-fx">${ndFx(t)}</span>${fit(t)}</span><span class="nd-k">${esc(t.key)}</span></div><div class="nd-w">${esc(ndWhy(t.reason))}${isFinite(gap)&&gap>=.05?` · ${gap.toFixed(1)} ahead of ${esc(rows[1].name)}`:""}</div>${ndTags(t,/./)}</div>`+
    rows.slice(1).map(r=>`<div class="nd-h nd-alt"><span class="nd-n">${role(r)}<b>${esc(r.name)}</b> <span class="nd-fx">${ndFx(r)}</span>${fit(r)}</span><span class="nd-k">${esc(r.key)}</span></div>`).join("");
}
function ndBars(rows){
  if(!rows.length) return `<p class="nd-none" data-keep>No goal chance worth showing.</p>`;
  return rows.map(r=>{const p=Math.max(0,Math.min(100,parseInt(String(r.key||"").replace(/\D/g,""),10)||0));
    const tg=(r.tags||[]).map(t=>/penalt/i.test(t)?"pens":t.toLowerCase());
    return `<div class="nd-bar"><div class="nd-h"><span class="nd-n"><b>${esc(r.name)}</b> <span class="nd-fx">${ndFx(r)}${tg.length?" · "+esc(tg.join(" · ")):""}</span></span><span class="nd-k">${p}%</span></div><i><u style="width:${p}%"></u></i></div>`;}).join("");
}
function ndTeamNews(T){   // one site is enough here, so the source is always on the row; hidden when there is nothing to say
  if(!T||!((T.rows||[]).length||T.note)) return "";
  return ndSec("Team news",((T.rows||[]).length?ndList(T.rows,""):"")+(T.note?`<p class="nd-none" data-keep>${esc(T.note)}</p>`:""));
}
function ndGroup(G,isSquad){
  const inj=G.injuries||{}, out=inj.out||[], dbt=inj.doubt||[], nOut=inj.n_out||0, nD=inj.n_doubt||0;
  const own=typeof W!=="undefined"&&W.Your?W.Your.toLowerCase():"your";
  const injB=(nOut||nD)?ndList(out.concat(dbt),"")+((nOut>out.length||nD>dbt.length)?`<p class="nd-none" data-keep>First ${INJ_SHOW} of each; the full list is under Injury.</p>`:"")
    :`<p class="nd-ok" data-keep><b>✓</b> FPL flags no one ${isSquad?"in "+esc(own)+" squad":"on the target list"}</p>`;
  const cnt=[nOut?nOut+" out":"",nD?nD+" doubt"+(nD>1?"s":""):""].filter(Boolean).join(", ");
  const good=ndSec(isSquad?"Keep and start":"Buy",ndList(G.good,"No one stands out."),"g"), bad=ndSec(isSquad?"Sell or bench":"Avoid",ndList(G.bad,"No one."),"b");
  return `<div class="card nd-grp">`+
    ndSec("Injuries"+(cnt?" · "+cnt:""),injB,nOut?"b":"")+ndTeamNews(G.team_news)+
    (isSquad?bad+ndSec("Captain",ndCaps(G.captains||[])):good+ndSec("Captain options",ndCaps(G.captains||[])))+
    ndSec("Most likely to score",ndBars(G.scorers||[]))+(isSquad?good:bad)+`</div>`;
}
const INJ_SHOW=6;
function newsDigestHtml(D){
  const ND=D.news_digest;
  if(!ND||ND.error||!ND.groups) return `<div class="card"><h2>News</h2><p class="note" data-keep>The news digest is not available yet${ND&&ND.error?" ("+esc(ND.error)+")":""}. The next data refresh builds it.</p></div>`;
  const t=Date.parse(ND.generated_at||""), ageH=isNaN(t)?null:(Date.now()-t)/3600000;
  const warn=ageH!=null&&ageH>24?`<div class="warn">This digest was built ${Math.round(ageH)}h ago, so injuries may have changed.</div>`:"";
  let sel="squad"; try{if(sessionStorage.getItem("lab:news")==="targets") sel="targets";}catch(e){}
  const tabs=[["squad",ndTeamLabel(),true],["targets","Transfer targets",false]];
  return warn+`<div class="lab-stabs nd-tabs" data-keep>${tabs.map(([k,l])=>`<button type="button" data-ndtab="${k}" class="${k===sel?"on":""}" aria-pressed="${k===sel}">${esc(l)}</button>`).join("")}</div>`+
    tabs.map(([k,,sq])=>`<div class="lab-spane" data-ndpane="${k}"${k===sel?"":" hidden"}>${ndGroup(ND.groups[k]||{},sq)}</div>`).join("");
}
function renderNews(){
  const N=window.FPL_NEWS||D.news||{}, ND=D.news_digest||{};
  const stale=newsStale(N);
  const links=(N.links||[]).map(x=>`<a href="${safeHref(x.url)}" target="_blank" rel="noopener">${esc(x.name)}</a>`).join(" · ");
  const sites=N.sites_checked?`${N.sites_with_articles??"?"} of ${N.sites_checked} sites had fresh articles${N.sites_muted?` · ${N.sites_muted} muted`:""}`:"";
  const X=window.EXA_NEWS||{}, xs=X.status==="capped"||X.status==="paused"?X.status:"";
  const exaLine=xs?`<li>Exa team news is paused (${xs==="capped"?"monthly search limit reached":"Exa is not accepting searches"})${X.reset_at?", resumes "+esc(exaEt(X.reset_at)):""}.</li>`:"";
  const old=stale?`<p class="warn" data-keep>The site scrape is ${newsAgeDays(N)==null?"undated":Math.round(newsAgeHours(N))+" hours old"}, so no press is shown until the next one.</p>`:"";
  const head=`<div class="nd-head"><h2>News · GW${ND.gw||N.gw||""}</h2><span>Updated ${esc(ND.generated_et||"-")}</span></div>${old}`;
  const foot=`<details class="card nd-how" data-keep><summary>How this works</summary><ul><li>Injuries are FPL's own flags. Team news comes from one site at a time and changes no numbers: Scout's predicted line-ups (only when they are about this gameweek) and injury lines FPL has not flagged. Everything else is the program's expected points (xP) and the Plan.</li>${ND.goal_note?`<li>${esc(ND.goal_note)}</li>`:""}<li>"3 sites lean buy" means that many news sites share that view. "But" means they disagree with the section. Tap the row for names and quotes.</li><li>Press is under ${ND.fresh_hours||72} hours old and from after the last deadline${ND.last_deadline_et?" ("+esc(ND.last_deadline_et)+")":""}. ${stale?"":esc(sites)}</li>${exaLine}</ul>${links?`<p>Sources: ${links}</p>`:""}</details>`;
  document.getElementById("news").innerHTML=head+newsDigestHtml(D)+foot;
  const box=document.getElementById("news");
  box.querySelectorAll("[data-ndtab]").forEach(b=>b.addEventListener("click",()=>{
    const k=b.dataset.ndtab; try{sessionStorage.setItem("lab:news",k);}catch(e){}
    box.querySelectorAll("[data-ndtab]").forEach(x=>{const on=x===b; x.classList.toggle("on",on); x.setAttribute("aria-pressed",on);});
    box.querySelectorAll("[data-ndpane]").forEach(x=>{x.hidden=x.dataset.ndpane!==k;});
  }));
}
function exaEt(s){   // "Dec 31, 7:00 PM ET" from a UTC ISO string, DST handled by Intl (never a fixed offset)
  const d=new Date(s); if(isNaN(+d)) return "";
  return new Intl.DateTimeFormat("en-US",{timeZone:TZ,month:"short",day:"numeric",hour:"numeric",minute:"2-digit",hour12:true,timeZoneName:"short"}).format(d).replace(/\b(EST|EDT)\b/,"ET");
}
function exaAge(ms){const h=ms/3600000; return h<48?Math.round(h)+"h":Math.round(h/24)+" days";}
function renderSetPieces(){
  const S=D.set_pieces||{rows:[]};
  // a taker FPL flags (INJ / SUS / DOUBT 50% ...) shows the flag; when he is out his deputy (next in FPL's order) follows
  const flag=p=>p.label?` <span class="${p.status==="out"?"neg":"mid"}">${esc(p.label)}</span>`:"";
  const cell=l=>(l||[]).map(p=>`${p.status==="out"?`<s>${esc(p.name)}</s>`:esc(p.name)}${p.yours?" ★":""}${flag(p)}${p.deputy?` → <b>${esc(p.deputy.name)}</b>${p.deputy.yours?" ★":""}${flag(p.deputy)} <span class="note">deputy</span>`:""}`).join(", ")||"–";
  const rows=(S.rows||[]).map(r=>`<tr><td>${esc(r.club)}</td><td>${cell(r.pens)}</td><td>${cell(r.fks)}</td><td>${cell(r.corners)}</td></tr>`).join("");
  document.getElementById("setPieces").innerHTML=`<div class="card"><h2>Set-piece takers</h2><ul class="note-list"><li>First-choice taker per club from FPL's own order fields (★ = in ${W.Your.toLowerCase()} squad); a taker who is out is struck through and the next in FPL's order is shown as his deputy</li></ul><table class="table-compact"><thead><tr><th style="width:12%">Club</th><th style="width:30%">Penalties</th><th style="width:29%">Free kicks</th><th style="width:29%">Corners</th></tr></thead><tbody>${rows}</tbody></table></div>`;
}

// Scouting rows carry the model's xP and the extra signals behind them (ai_run.enrich_with_model).
function sigNote(r){ return r&&r.xp!=null?`<div class="note">xP ${r.xp}${(r.sig||[]).length?" · "+esc(r.sig.join(" · ")):""}</div>`:""; }

// Keep notes out of the way: explanatory lists and long notes sit behind a small "i" toggle (idempotent, runs after every render).
(function(){
  let busy=false;
  const LONG=70;
  function wrap(el){
    const d=document.createElement("details");d.className="more";
    const s=document.createElement("summary");s.textContent="ⓘ";d.appendChild(s);
    el.parentNode.insertBefore(d,el);d.appendChild(el);
  }
  function minimize(){
    if(busy)return;busy=true;
    try{
      document.querySelectorAll("section .legend-list, section .note-list, section p.note").forEach(el=>{
        if(el.closest("details.more")||el.closest("table")||el.dataset.keep!==undefined)return;
        const isList=el.matches(".legend-list,.note-list");
        if(!isList&&(el.textContent||"").trim().length<LONG)return;
        wrap(el);
      });
    }catch(e){}
    busy=false;
  }
  function start(){minimize();new MutationObserver(minimize).observe(document.body,{childList:true,subtree:true});}
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",start);else start();
})();

// ============================================================================================
// FPL Lab app shell (2026-10 redesign): PLAN / TARGET / MORE. Shared by index.html and bacalhau.html.
// The existing renderers still fill their <section>s exactly as before; the shell builds the two new
// views from the same data and moves every old section, untouched, into MORE so no feature is lost.
// ============================================================================================
const LAB_SVG={
  flask:'<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9 3h6M10 3v6L4.5 18.5A1.7 1.7 0 0 0 6 21h12a1.7 1.7 0 0 0 1.5-2.5L14 9V3"/><path d="M7.5 15h9"/></svg>',
  info:'<svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="12" cy="12" r="9.5"/><path d="M12 11v6M12 7.5v.01"/></svg>',
  live:'<svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="2.2"/><path d="M7.8 7.8a6 6 0 0 0 0 8.4M16.2 7.8a6 6 0 0 1 0 8.4M4.9 4.9a10 10 0 0 0 0 14.2M19.1 4.9a10 10 0 0 1 0 14.2"/></svg>',
  plan:'<svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="5" y="4" width="14" height="17" rx="2"/><path d="M9 4V3h6v1M8.5 10h7M8.5 14h7M8.5 18h4"/></svg>',
  target:'<svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="12" cy="12" r="7.5"/><circle cx="12" cy="12" r="3"/><path d="M12 1.5v3M12 19.5v3M1.5 12h3M19.5 12h3"/></svg>',
  more:'<svg viewBox="0 0 24 24" width="24" height="24" fill="currentColor"><circle cx="5" cy="12" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="19" cy="12" r="2"/></svg>',
  shield:'<svg viewBox="0 0 24 24" width="30" height="30" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"><path d="M12 2.5 4 5.5v6c0 5 3.4 8.6 8 10 4.6-1.4 8-5 8-10v-6z"/><text x="12" y="15.6" text-anchor="middle" font-size="9" font-weight="700" fill="currentColor" stroke="none" font-family="-apple-system,sans-serif">C</text></svg>',
  swap:'<svg viewBox="0 0 24 24" width="30" height="30" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 11a8 8 0 0 0-14.3-4.9L4 8"/><path d="M4 3.5V8h4.5"/><path d="M4 13a8 8 0 0 0 14.3 4.9L20 16"/><path d="M20 20.5V16h-4.5"/></svg>',
  chev:'<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6"/></svg>',
  left:'<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="m15 5-7 7 7 7"/></svg>',
  right:'<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="m9 5 7 7-7 7"/></svg>',
  cal:'<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><rect x="3.5" y="5" width="17" height="15.5" rx="2"/><path d="M3.5 10h17M8 3v4M16 3v4"/></svg>',
  refresh:'<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 11a8 8 0 0 0-14.3-4.9L4 8M4 3.5V8h4.5M4 13a8 8 0 0 0 14.3 4.9L20 16M20 20.5V16h-4.5"/></svg>',
  dots:'<svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor"><circle cx="5" cy="12" r="1.7"/><circle cx="12" cy="12" r="1.7"/><circle cx="19" cy="12" r="1.7"/></svg>',
  bolt:'<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><path d="M13 2 4 14h7l-1 8 9-12h-7z"/></svg>',
  aim:'<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3.5"/></svg>',
  star:'<svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor"><path d="m12 2.8 2.8 5.8 6.3.9-4.6 4.4 1.1 6.3L12 17.2l-5.6 3 1.1-6.3L2.9 9.5l6.3-.9z"/></svg>',
  guard:'<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><path d="M12 2.5 4 5.5v6c0 5 3.4 8.6 8 10 4.6-1.4 8-5 8-10v-6z"/></svg>',
  pound:'<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M17 20H7c2-2 2.5-4 2.5-6.5V8.5a3.5 3.5 0 0 1 6.6-1.6M6.5 13h7"/></svg>',
  flag:'<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M5 21V4M5 4h11l-2 4 2 4H5"/></svg>'
};
const LAB_POSC={GKP:"#f5b83d",DEF:"#a78bfa",MID:"#4ade80",FWD:"#fb923c"};
function labNum(v,d){return v==null||v===""||isNaN(Number(v))?"–":Number(v).toFixed(d);}
// "Today, 7:03 PM" / "Yesterday, ..." / "Wed, Oct 14, ..." in Toronto time
function labWhen(s){
  const m=String(s||"").match(/^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})/); if(!m) return esc(s||"–");
  const d=new Date(m[1]+"T"+m[2]+":00Z"); if(isNaN(+d)) return esc(s);
  const day=x=>new Intl.DateTimeFormat("en-CA",{timeZone:TZ}).format(x);
  const t=new Intl.DateTimeFormat("en-US",{timeZone:TZ,hour:"numeric",minute:"2-digit",hour12:true}).format(d);
  const now=new Date(), y=new Date(Date.now()-864e5);
  if(day(d)===day(now)) return "Today, "+t;
  if(day(d)===day(y)) return "Yesterday, "+t;
  return new Intl.DateTimeFormat("en-US",{timeZone:TZ,weekday:"short",month:"short",day:"numeric"}).format(d)+", "+t;
}
// Is this player in the squad? By FPL id where the row has one, else by name and club (two players can share a web name).
function labMine(D){ const P=D.plan||{}, ids=new Set(P.squad_ids||[]), nc=new Set((P.rows||[]).map(r=>r[1]+"|"+r[2]));
  return r=>r.id!=null&&ids.size?ids.has(r.id):nc.has(r.name+"|"+(r.club||"")); }
// Same player? `c` is a player object, or only a name where the data has nothing more.
const labSame=(p,c)=>!!p&&!!c&&(typeof c==="string"?p.name===c:p.id!=null&&c.id!=null?p.id===c.id:p.name===c.name&&(!p.club||!c.club||p.club===c.club));
// ---------------------------------------------------------------- PLAN view
function labCaptainPanel(D,they){
  const xi=((D.plan||{}).xis||{})["gw"+((D.deadline||{}).next_gw)]||{};
  const strip=n=>String(n||"").replace(/\s*\((?:C|VC)\)$/,"");
  const LG=planMoves(D).lineup||{};                                   // the squad after your logged moves decides the armband when there is one
  const cap=LG.captain||strip((xi.xi||[]).find(n=>/\(C\)$/.test(n)))||((D.planner||{}).steps||[{}])[0].captain||"–";
  const vc=LG.vice||strip((xi.xi||[]).find(n=>/\(VC\)$/.test(n)))||"–";
  const fx={}; ((D.plan||{}).rows||[]).forEach(r=>{fx[r[1]]=r[3];});
  const xp0=(D.planner||{}).xp0||{};
  const starters=new Set((xi.xi||[]).map(strip));
  const ranked=Object.keys(xp0||{}).filter(n=>!starters.size||starters.has(n)).sort((a,b)=>xp0[b]-xp0[a]).slice(0,5);
  const rows=ranked.map((n,i)=>`<tr><td>${i+1}. ${esc(n)}${n===cap?' <span class="lab-pill c">C</span>':n===vc?' <span class="lab-pill vc">VC</span>':""}</td><td class="note">${esc(fx[n]||"")}</td><td><b>${labNum(xp0[n],1)}</b></td></tr>`).join("");
  const ai=(D.ai_team||{}).plan||{}; const aiName=id=>((ai.squad||[]).find(p=>p.id===id)||{}).name;
  return {cap,vc,html:`<p class="note">Captain = the highest expected points (xP) in ${they?"their":"your"} starting XI this gameweek; the vice is the next best from a different club.</p><table class="lab-tbl"><thead><tr><th>Player</th><th>Next</th><th>xP</th></tr></thead><tbody>${rows||'<tr><td colspan="3" class="note">No expected points yet.</td></tr>'}</tbody></table>${ai.captain?`<p class="note">AI team (plays on its own): C ${esc(aiName(ai.captain)||"?")} · VC ${esc(aiName(ai.vice)||"?")}</p>`:""}`};
}
function labTransfer(D){
  const P=D.planner||{}, s0=(P.steps||[])[0]||{}, mv=s0.moves||[];
  const ft=P.ft??(D.strategy||{}).free_transfers??"?";
  const names=mv.length?mv.map(m=>`${esc(m.out)} → <strong>${esc(m.in)}</strong>`).join("<br>")+(s0.hits?` <span class="neg">−${4*s0.hits}</span>`:""):"Roll: bank the transfer";
  const pm=planMoves(D);
  return {ft,names,logged:pm.logged?movesLine(pm.logged):""};
}
// Advisory only (data.chip_windows, chip_windows.py): where blank / double gameweeks fall for each chip still held this half.
// Nothing here feeds the transfer plan or the AI team's chip choice. W (per page) words You/Your.
function chipWindowsCard(D,asCard){
  const C=D&&D.chip_windows; if(!C||!(C.chips||[]).length) return "";
  const wy=(typeof W!=="undefined"&&W.Your)||"Your", own=wy.toLowerCase()+" players";
  const nm=a=>(a||[]).length?" · "+(a||[]).map(esc).join(", "):"";
  const any=C.chips.some(c=>(c.candidates||[]).length);
  const held=C.chips.map(c=>`${esc(c.label)} (${(c.window||{}).status==="upcoming"?"opens GW"+c.window.start:"open to GW"+c.window.stop})`).join(" · ");
  if(!any){
    const quiet=`<h3 data-keep>Blank / double windows <span class="lab-pill">advisory</span></h3><p class="note" data-keep>No blank or double gameweeks in the fixtures known so far (GW${C.from_gw??"–"}-${C.to_gw??"–"}), so nothing to highlight yet. Held: ${held}.</p>`;
    return asCard?`<div class="card"><h2>Chip windows</h2>${quiet}</div>`:quiet;
  }
  const rows=C.chips.map(c=>{
    const w=c.window||{}, soon=w.status==="upcoming";
    const head=`<b>${esc(c.label)}</b> <span class="note">${soon?"opens GW"+w.start:"open to GW"+w.stop}${c.seen_to<w.stop?` · fixtures known to GW${c.seen_to}`:""}</span>`;
    const cs=(c.candidates||[]).map(x=>{
      const bits=[];
      if(x.blank_clubs.length) bits.push(`${x.blank_clubs.length} club${x.blank_clubs.length===1?"":"s"} blank (${x.own_blank} of ${own})`);
      if(x.double_clubs.length) bits.push(`${x.double_clubs.length} club${x.double_clubs.length===1?"":"s"} double (${x.own_double} of ${own})`);
      const play=x.play_gw!=null&&x.play_gw!==x.gw?`play GW${x.play_gw} for GW${x.gw}`:`GW${x.gw}`;
      const who=c.chip==="freehit"?nm(x.own_blank_players):nm(x.own_double_players);
      return `<li class="lab-cw"><span><b>${esc(play)}</b></span><span class="note">${esc(bits.join(" · ")||x.reason)}${who}</span></li>`;
    }).join("");
    return `<li class="lab-cwh">${head}</li>${cs||`<li class="lab-cw"><span class="note" data-keep>No blank or double ${own} in the gameweeks known so far</span></li>`}`;
  }).join("");
  const body=`<h3 data-keep>Blank / double windows <span class="lab-pill">advisory</span></h3><ul class="lab-list col lab-cwl" data-keep>${rows}</ul><p class="note" data-keep>Counts from the fixtures known for GW${C.from_gw??"–"}-${C.to_gw??"–"} against ${wy.toLowerCase()} current squad. It does not change the weekly transfer plan or the AI team's chip decisions.</p>`;
  return asCard?`<div class="card"><h2>Chip windows</h2>${body}</div>`:body;
}
function labChips(D,they){
  const S=(D.strategy||{}).chips||[]; const nxt=(D.deadline||{}).next_gw||0;
  const rows=S.map(c=>{
    const w=(c.windows||[]); const cur=w.find(x=>nxt>=x.start&&nxt<=x.stop)||w[0]||{}; const later=w.find(x=>x.start>nxt);
    let st;
    if(cur.used_gw) st=`<span class="lab-pill used">Used GW${esc(cur.used_gw)}</span>${later?` <span class="note">next from GW${esc(later.start)}</span>`:""}`;
    else st=`<span class="lab-pill ok">Available</span> <span class="note">until GW${esc(cur.stop)}</span>`;
    return `<li><b>${esc(c.label||c.chip)}</b><span>${st}</span></li>`;
  }).join("");
  return `<ul class="lab-list">${rows||'<li class="note">No chip data.</li>'}</ul>${chipWindowsCard(D,false)}<p class="note">Full chip history and strategy: More › Review › Chips and More › Strategy › Chips &amp; Hits.</p>`;
}
function labLeague(D,they){
  const L=D.leagues||{}, out=[];
  for(const lg of (L.mini||[])){
    const t=lg.table||[]; const me=t.find(r=>r.me);
    const keep=t.filter((r,i)=>i<5||r.me);
    const rows=keep.map(r=>`<tr class="${r.me?"lab-me":""}"><td>${r.rank}</td><td>${esc(r.team)}${r.me?(they?" · them":" · you"):""}</td><td><b>${r.pts}</b></td></tr>`).join("");
    const T=lg.tactics||{};
    const rk=(x,d)=>x&&x.rank?"P"+x.rank:d;
    const diffs=(T.you_unique||[]).map(x=>`<span class="chip ok">${esc(x.name)} · ${x.own}%${x.vs_a?" vs "+rk(T.first,"1st"):""}${x.vs_b?" vs "+rk(T.second,"2nd"):""}</span>`).join("");
    const share=(T.they_share||[]).map(x=>`<span class="chip sit">${esc(x.name)} · ${x.count}/${x.n}</span>`).join("");
    const gap=T.gap_to_first;
    out.push(`<div class="lab-lg"><h3>${esc(lg.name)} <span class="note">· ${me?"P"+me.rank:"–"} of ${lg.size||t.length}${gap!=null&&gap>0?" · "+gap+" behind P1":gap!=null&&gap<0?" · "+(-gap)+" ahead":""}</span></h3>${lg.stale_since?`<p class="note" data-keep>FPL's league table did not load. These points are from the last update.</p>`:""}<table class="lab-tbl"><thead><tr><th>#</th><th>Team</th><th>Pts</th></tr></thead><tbody>${rows}</tbody></table>${T.first?`<p class="note">${rk(T.first,"1st")}: <b>${esc(T.first.name)}</b> ${T.first.pts}${rivalExtra(T.first,they?"they":"you")}<br>${T.second?`${rk(T.second,"2nd")}: <b>${esc(T.second.name)}</b> ${T.second.pts}${rivalExtra(T.second,they?"they":"you")}`:""}</p>`:""}${diffs?`<p class="note">${they?"Their":"Your"} differentials vs the rivals above</p><div class="xi">${diffs}</div>`:""}${share?`<p class="note">Both rivals own, ${they?"they don't":"you don't"}</p><div class="xi">${share}</div>`:""}</div>`);
  }
  return (out.join("")||'<p class="note">No mini-league data yet.</p>')+'<p class="note">Locked squads, ownership and the full rival breakdown: More › Leagues.</p>';
}
function labNews(D,they){
  // Plan tab FPL NEWS accordion: the My squad highlights from the same digest as Intel > News (data.news_digest)
  const ND=D.news_digest, G=ND&&ND.groups&&ND.groups.squad;
  const more='<p class="note" data-keep>Full news with targets: More › Intel › News.</p>';
  if(!G) return `<p class="note" data-keep>The news digest is not available yet. The next data refresh builds it.</p>${more}`;
  const line=(r,extra)=>`<li><b>${esc(r.name)}</b> <span class="note">${esc(r.club)}${r.fixture&&r.fixture!=="-"?" · "+esc(r.fixture):""}</span> ·${extra?"":" "+esc(r.key)}${extra||""}<div class="note">${esc(r.reason)}</div><div class="note">${esc(r.source)} · ${esc(r.at_et||"")}</div></li>`;
  const inj=((G.injuries||{}).out||[]).concat((G.injuries||{}).doubt||[]);
  const injH=inj.length?inj.map(r=>line(r,` <span class="lab-pill ${r.kind==="out"?"bad":"warn"}">${esc(r.key)}</span>`)).join(""):`<li class="note">None: FPL flags nobody in ${they?"their":"your"} squad.</li>`;
  const cap=(G.captains||[])[0], sc=(G.scorers||[])[0], bad=(G.bad||[])[0];
  const hi=[];
  if(cap) hi.push(`<li>Captain: <b>${esc(cap.name)}</b> · ${esc(cap.key)} <span class="note">(the Plan's pick)</span></li>`);
  if(sc) hi.push(`<li>Likeliest to score: <b>${esc(sc.name)}</b> · ${esc(sc.key)} chance of a goal</li>`);
  if(bad) hi.push(`<li>Watch: <b>${esc(bad.name)}</b> · ${esc(((bad.tags||[])[0])||"")} <span class="note">${esc(bad.reason)}</span></li>`);
  return `<h3>Confirmed injuries · ${ndTeamLabel()}</h3><ul class="lab-list col">${injH}</ul><h3>Highlights</h3><ul class="lab-list col">${hi.join("")||'<li class="note">None.</li>'}</ul><p class="note" data-keep>Built ${esc(ND.generated_et||"")}.</p>${more}`;
}
// ---------------------------------------------------------------- PREDICTIONS (data.predictions, ai_run.build_predictions)
// ---------------------------------------------------------------- SCORECARD: the model's top 10 vs the Target tab's top 10, graded the same way
// Plan tab (bottom accordion): template and differential picks per league (and overall), from data.leagues, as lists
// the Wildcard room card's layout, for the current squad against one mini-league: ownership count, captained-by, type
function labTemplateTable(lg,they,D){
  const squads=lg.member_squads||[], me=squads.find(m=>m.me), rivals=squads.filter(m=>!m.me);
  if(!me||!rivals.length) return `<p class="note" data-keep>No squad data for this league yet.</p>`;
  const mine=(me.xi||[]).concat(me.bench||[]), n=rivals.length, key=p=>p.name+"|"+p.club;
  const overall={}; (((D||{}).price_radar||{}).squad||[]).forEach(x=>{overall[x.name+"|"+x.club]=x.owned_pct;});
  const own={}, cap={}, info={};
  rivals.forEach(m=>{
    (m.xi||[]).concat(m.bench||[]).forEach(p=>{own[key(p)]=(own[key(p)]||0)+1; info[key(p)]=p;});
    const c=(m.xi||[]).find(p=>p.name===m.captain); if(c) cap[key(c)]=(cap[key(c)]||0)+1;
  });
  const pct=c=>Math.round(100*c/n), diffMax=Math.max(1,Math.floor(n/4));
  const tag=c=>c>=Math.ceil(n/2)?["Template","pos"]:c===0?["Unique","used"]:c<=diffMax?["Differential","mid"]:["Shared",""];
  const rows=mine.map(p=>({p,c:own[key(p)]||0,cc:cap[key(p)]||0})).sort((x,y)=>y.c-x.c).map(({p,c,cc})=>{
    const [t,k]=tag(c), isC=p.name===me.captain, isV=p.name===me.vice&&!isC, ov=overall[key(p)];
    return `<tr><td class="nm"><b>${esc(p.name)}</b>${isC?` <span class="pill used">C</span>`:isV?` <span class="pill free">VC</span>`:""}<br><span class="note">${esc(p.club||"")}</span></td><td>${c}/${n}</td><td>${pct(c)}%</td><td class="cp">${cc||"–"}</td><td>${ov!=null?labNum(ov,ov<10?1:0)+"%":"–"}</td><td><span class="pill ${k}">${t}</span></td></tr>`;}).join("");
  const myKeys=new Set(mine.map(key));
  const missing=Object.keys(own).filter(k=>!myKeys.has(k)&&own[k]>=Math.max(3,Math.ceil(n/3))).sort((x,y)=>own[y]-own[x]).slice(0,8)
    .map(k=>`<li><span class="who">${esc(info[k].name)} (${esc(info[k].club)}) · ${esc(info[k].pos||"")}</span><div class="detail">${own[k]}/${n} rivals (${pct(own[k])}%) own him${cap[k]?` · captained by ${cap[k]}`:""}</div></li>`).join("");
  const nT=mine.filter(p=>(own[key(p)]||0)>=Math.ceil(n/2)).length, nD=mine.filter(p=>(own[key(p)]||0)<=diffMax).length;
  const tp=they?"Their":"Your";
  return `<p class="note" data-keep><b>${nT}</b> of ${mine.length} picks are template (owned by half the league or more) · <b>${nD}</b> are differentials (owned by ${diffMax} or fewer) · against the other ${n} managers' current squads.</p>
    <table class="lab-tpt" data-keep><thead><tr><th>${tp} pick</th><th>Owns</th><th>%</th><th class="cp">Cap</th><th>Overall</th><th>Type</th></tr></thead><tbody>${rows}</tbody></table>
    <p class="note" data-keep>Owns = how many of the other ${n} managers have him · Cap = how many captained him · Overall = owned by that % of all managers.</p>
    ${missing?`<h4 class="lab-tplh">League template ${they?"they're":"you're"} not playing</h4><ul class="chiplist" data-keep>${missing}</ul>`:""}`;
}
function labTemplateBody(D,they,sel){
  const L=D.leagues||{}, leagues=(L.mini||[]);
  const missing=they?"they are":"you are", owns=they?"They own":"You own", lack=they?"they lack":"you lack", Ydiff=they?"Their":"Your";
  const keys=[...leagues.map(l=>"l"+l.id),"all"]; if(!keys.includes(sel)) sel=keys[0];
  const li=(name,detail,cls)=>`<li><span><b>${esc(name)}</b></span><span class="${cls||"note"}">${detail}</span></li>`;
  const list=(title,items,empty)=>`<h4 class="lab-tplh">${title}</h4><ul class="lab-list" data-keep>${items.length?items.join(""):`<li class="note">${empty}</li>`}</ul>`;
  let view;
  if(sel==="all"){
    const sq=(((D||{}).price_radar||{}).squad||[]).slice().sort((x,y)=>(y.owned_pct||0)-(x.owned_pct||0));
    const ot=x=>x>=25?["Template","pos"]:x<=12?["Differential","mid"]:["Shared",""];
    const orows=sq.map(x=>{const [t,k]=ot(x.owned_pct||0); return `<tr><td class="nm"><b>${esc(x.name)}</b><br><span class="note">${esc(x.club||"")}</span></td><td>${labNum(x.owned_pct||0,(x.owned_pct||0)<10?1:0)}%</td><td>£${labNum(x.cost,1)}m</td><td><span class="pill ${k}">${t}</span></td></tr>`;}).join("");
    view=(sq.length?`<table class="lab-tpt" data-keep><thead><tr><th>${Ydiff} pick</th><th>Overall</th><th>Price</th><th>Type</th></tr></thead><tbody>${orows}</tbody></table><p class="note" data-keep>Overall = owned by that % of all managers: template 25% or more, differential 12% or fewer.</p>`:"")
        +list(`Template ${missing} missing (25%+ own it overall)`,(L.overall_template||[]).map(x=>li(x.name,`${labNum(x.own,0)}% own`)),`${owns} the overall template.`);
  }else{
    const lg=leagues.find(l=>"l"+l.id===sel)||{};
    view=(lg.picks_unlocked===false?`<p class="note" data-keep>Rivals' picks unlock after the deadline, so these use the picks from the last locked gameweek.</p>`:"")+labTemplateTable(lg,they,D);
  }
  const pills=keys.map(k=>{const lg=leagues.find(l=>"l"+l.id===k); return `<button type="button" data-tpl="${k}" aria-pressed="${k===sel}" class="${k===sel?"on":""}">${k==="all"?"Overall":esc((lg&&lg.name)||k)}</button>`;}).join("");
  return `<div class="lab-stabs" data-keep>${pills}</div><div data-keep>${view}</div>`;
}
function labTemplateAcc(D,they){
  const L=D.leagues||{}; if(!(L.mini||[]).length&&!(L.overall_template||[]).length&&!(L.overall_diffs||[]).length) return "";
  let sel=""; try{sel=sessionStorage.getItem("lab:tpl")||"";}catch(_){}
  return labAcc("labTpl","TEMPLATE &amp; DIFFERENTIALS",`${they?"Their":"Your"} picks against the league template`,`<div id="labTplBody">${labTemplateBody(D,they,sel)}</div>`);
}
function labTemplateWire(root,D,they){
  const body=root.querySelector("#labTplBody"); if(!body) return;
  body.addEventListener("click",e=>{const b=e.target.closest("button[data-tpl]"); if(!b) return;
    try{sessionStorage.setItem("lab:tpl",b.dataset.tpl);}catch(_){}
    body.innerHTML=labTemplateBody(D,they,b.dataset.tpl);});
}
function labLearning(D){
  const L=(D.predictions||{}).learning;
  const head=`<h3 class="lab-ph3">Model learning</h3>`;
  const intro=`<p class="note" data-keep>Every refresh the model saves its expected points for each player; once the gameweek settles it compares them with the points they scored, per position. From 150 player-gameweeks in a position it nudges that position's numbers towards reality (never more than ±30%, and pulled towards no change), and the corrected number feeds the AI team, Target, Predictions and the Plan. Until then nothing changes.</p>`;
  if(!L) return head+intro+`<p class="note" data-keep>First data after GW8 settles.</p>`;
  const PN={GKP:"Keepers",DEF:"Defenders",MID:"Midfielders",FWD:"Forwards"};
  const rows=["GKP","DEF","MID","FWD"].map(pos=>{const r=(L.per_position||{})[pos]||{}, n=r.n||0, pct=Math.min(100,Math.round(100*n/150));
    const gap=r.mean_xp!=null?r.mean_actual-r.mean_xp:null;
    const bias=gap==null?"–":`${labNum(r.mean_xp,1)} → ${labNum(r.mean_actual,1)} <small class="${gap>0.15?"pos":gap<-0.15?"neg":""}">(${gap>0?"+":""}${labNum(gap,1)})</small>`;
    const st=r.applied?`<b>×${labNum(r.b,2)}${r.a?` ${r.a>0?"+":""}${labNum(r.a,2)}`:""}</b>${r.bridge?` <small title="Fitted on the previous model's numbers; replaced when this position has 150 rows from the current model">old fit · ${n}/150 new</small>`:""}`:`<span class="lab-prog" title="${n} of 150 player-gameweeks"><i style="width:${pct}%"></i></span> <small>${n}/150</small>`;
    return `<tr><td>${PN[pos]}</td><td>${bias}</td><td>${r.mae!=null?labNum(r.mae,2):"–"}</td><td>${st}</td></tr>`;}).join("");
  const gws=(L.by_gw||[]).slice().reverse().map(g=>`<tr><td>GW${g.gw}</td><td>${g.n}</td><td>${labNum(g.xp,2)} → ${labNum(g.actual,2)}</td><td>${labNum(g.mae,2)}</td></tr>`).join("");
  const M=L.misses||{}, mk=(a,sign)=>(a||[]).map(m=>`<div class="lab-pr"><span class="n">${esc(m.name||"")}${m.club?` <em>${esc(m.club)}</em>`:""} <em>${esc(m.pos)}</em></span><span class="v">${labNum(m.xp,1)} → <b>${m.actual}</b></span></div>`).join("");
  const miss=(M.under||[]).length?`<h4 class="lab-ph4">Biggest misses · GW${M.gw} (model → actual points, players who played)</h4><p class="note" data-keep>Scored far more than expected</p><div class="lab-prs">${mk(M.under)}</div><p class="note" data-keep>Scored far less than expected</p><div class="lab-prs">${mk(M.over)}</div>`:"";
  const SK=L.skipped||{}, skip=(SK.gws||[]).length?`<p class="note" data-keep>Learning restarted after the v1.5.0 model update: GW${SK.gws[0]}–GW${SK.gws[SK.gws.length-1]} (${SK.rows} player rows) came from the old numbers and are left out of the new fit. ${Object.keys(L.bridge||{}).length?"The old corrections shown below stay applied until each position has 150 new rows; each is then replaced by its new fit.":"No correction applies until each position has 150 rows of its own."}</p>`:"";
  const foot=skip+(Object.keys(L.bridge||{}).length&&!L.applied?`<p class="note" data-keep>Graded so far under the new model: ${(L.gws||[]).length?"GW"+(L.gws||[]).join(", GW"):"none"}. "Average error" is how many points the model is off per player on average; the bracket on "Model → actual" is how much too low (+) or too high (−) it is on average.</p>`:L.applied?`<p class="note" data-keep>In use from the next refresh: points error ${L.mae_before} → ${L.mae_after} on the gameweeks learned from (GW${(L.gws||[]).join(", GW")}). It re-fits every refresh.</p>`
    :`<p class="note" data-keep>Not applied yet: each position needs 150 player-gameweeks. Graded so far: ${(L.gws||[]).length?"GW"+(L.gws||[]).join(", GW"):"none"}. "Average error" is how many points the model is off per player on average; the bracket on "Model → actual" is how much too low (+) or too high (−) it is on average.</p>`);
  return head+intro+`<table class="lab-rtab"><thead><tr><th>Position</th><th>Model → actual (avg pts)</th><th>Avg error</th><th>Correction</th></tr></thead><tbody>${rows}</tbody></table>${foot}${gws?`<h4 class="lab-ph4">By gameweek</h4><table class="lab-rtab"><thead><tr><th>GW</th><th>Players</th><th>Model → actual</th><th>Avg error</th></tr></thead><tbody>${gws}</tbody></table>`:""}${miss}`;
}
function labPickWhat(r){   // what a graded pick did, from the saved reason ("1 goal, 0 assists" / "90 min, no goal or assist" / "did not play")
  const w=r.why||"", g=r.goal===true?1:Number((w.match(/(\d+) goals?/)||[])[1]||0), a=r.assist===true?1:Number((w.match(/(\d+) assists?/)||[])[1]||0);
  if(g||a) return [g?(g>1?g+" goals":"goal"):"",a?(a>1?a+" assists":"assist"):""].filter(Boolean).join(" + ");
  return /did not play|^only |did not start/.test(w)?"did not play":"no goal or assist";
}
// Probability scores (model_scoring.py -> data.model_scoring): Brier / log loss, skill vs the base rate, calibration buckets, paired SEs by gameweek.
function labChangelog(){
  const C=window.FPL_CHANGELOG; if(!C||!C.releases||!C.releases.length) return '<p class="note" data-keep>No change log loaded.</p>';
  let ticks={}; try{ ticks=JSON.parse(localStorage.getItem("lab:cl")||"{}")||{}; }catch(_){ ticks={}; }
  const total=C.releases.reduce((n,r)=>n+r.changes.length,0);
  const rel=C.releases.map((r,ri)=>{
    const done=r.changes.filter((c,ci)=>ticks[r.version+"/"+ci]).length;
    const rows=r.changes.map((c,ci)=>{ const k=r.version+"/"+ci; return `<li class="lab-cl"><label><input type="checkbox" data-cl="${esc(k)}"${ticks[k]?" checked":""}><span><b>${esc(c.area)}</b> ${esc(c.text)}<br><em>Test: ${esc(c.test)}</em></span></label></li>`; }).join("");
    return `<details class="card fold"${ri===0?" open":""}><summary><h2>v${esc(r.version)}</h2><span class="foldsum">${esc(r.date)} · ${esc(r.title)} · <span data-clc="${esc(r.version)}">${done}/${r.changes.length}</span> checked</span></summary><ul class="lab-cls">${rows}</ul></details>`; }).join("");
  return `<div class="card"><h2>Version <span class="lab-ver">v${esc(C.version)}</span></h2><p class="note" data-keep>Newest first. Each line says where the change is and how to check it. Ticks are kept in this browser only. ${total} changes across ${C.releases.length} releases.</p></div>${rel}`;
}
function labChangelogWire(body){
  body.addEventListener("change",e=>{ const cb=e.target.closest("input[data-cl]"); if(!cb) return;
    let t={}; try{ t=JSON.parse(localStorage.getItem("lab:cl")||"{}")||{}; }catch(_){ t={}; }
    if(cb.checked) t[cb.dataset.cl]=1; else delete t[cb.dataset.cl];
    try{ localStorage.setItem("lab:cl",JSON.stringify(t)); }catch(_){}
    const v=cb.dataset.cl.split("/")[0], det=cb.closest("details"), n=det.querySelectorAll("input[data-cl]").length, d=det.querySelectorAll("input[data-cl]:checked").length;
    const el=det.querySelector('[data-clc="'+v+'"]'); if(el) el.textContent=d+"/"+n; });
}
function labScoring(D){
  const S=D.model_scoring; if(!S) return "";
  const head=`<summary><h3 class="lab-ph3">Probability scores</h3><span class="foldsum">${S.empty?"not enough graded gameweeks yet":`${(S.gws||[]).length?`GW${S.gws[0]}-${S.gws[S.gws.length-1]} · `:""}${S.rows!=null?Number(S.rows).toLocaleString()+" player-gameweeks":""}`}</span></summary>`;
  if(S.empty) return `<details class="card fold lab-sco">${head}<p class="note" data-keep>${esc(S.reason||"Not enough graded gameweeks yet")}. Once two gameweeks have settled this scores every chance the model logged (goal, assist, DEFCON, start, haul) against what happened.</p></details>`;
  const pct=(x,d=1)=>x==null?"–":(100*x).toFixed(d)+"%", sk=x=>x==null?"–":(x>0?"+":"")+(100*x).toFixed(1)+"%";
  const LB={goal:"Goal",assist:"Assist",gi:"Goal or assist",dc:"DEFCON",start:"Starts",haul:"Haul (10+ pts)",p_goals:"Top 10 goals",p_assists:"Top 10 assists",p_gi:"Top 10 goal/assist",p_defcon:"Top 10 DEFCON",p_clean_sheets:"Top 10 clean sheets"};
  // reading: the paired difference in Brier (model minus base rate; negative = better) against its gameweek-clustered standard error
  const read=m=>{ if(m.small) return `<span class="lab-sc-s">n too small</span>`; if(m.diff==null||m.se==null||m.skill==null) return `<span class="lab-sc-s">no base rate</span>`;
    const t=m.diff/m.se, tip=`Brier ${m.diff>0?"+":""}${m.diff} ±${m.se} against the base rate (clustered by gameweek)`;
    if(t<-2) return `<b class="pos" title="${tip}">better</b>`; if(t>2) return `<b class="neg" title="${tip}">worse</b>`; return `<span title="${tip}">same (noise)</span>`; };
  const row=k=>{ const m=(S.players||{})[k]||(S.picks||{})[k]; if(!m) return ""; return `<tr><td>${LB[k]}${m.thin&&!m.small?` <small title="${m.events} events">(few)</small>`:""}</td><td>${m.n!=null?m.n.toLocaleString():"–"}</td><td>${m.brier!=null?labNum(m.brier,3):"–"}</td><td class="${m.skill>0.005?"lab-win":m.skill<-0.005?"neg":""}">${m.small?"–":sk(m.skill)}</td><td>${read(m)}</td></tr>`; };
  const pk=["p_goals","p_assists","p_gi","p_defcon","p_clean_sheets"].filter(k=>(S.picks||{})[k]);
  const main=`<table class="lab-rtab"><thead><tr><th>Forecast</th><th>n</th><th>Brier</th><th>Skill</th><th>Reading</th></tr></thead><tbody>${["goal","assist","gi","dc","start","haul"].map(row).join("")}${pk.length?`<tr><td colspan="5" class="lab-sc-h">Top-10 lists (vs everyone logged)</td></tr>${pk.map(row).join("")}`:""}</tbody></table>`;
  const cal=["goal","assist","gi","dc","start","haul"].filter(k=>(S.players||{})[k]&&S.players[k].bins).map(k=>{const m=S.players[k];
    return m.bins.map((b,i)=>`<tr><td>${i===0?LB[k]:""}</td><td>${pct(b[0],0)}-${pct(b[1],0)}</td><td>${pct(b[3])}</td><td class="${m.small||b[2]<30?"":Math.abs(b[4]-b[3])>0.05?"neg":""}">${pct(b[4])}</td><td>${b[2]}${b[2]<30?" ·":""}</td></tr>`).join("");}).join("");
  const calT=cal?`<h4 class="lab-ph4">Calibration: said vs actual</h4><table class="lab-rtab"><thead><tr><th>Forecast</th><th>Bucket</th><th>Said</th><th>Actual</th><th>n</th></tr></thead><tbody>${cal}</tbody></table><p class="note" data-keep>Rows with a dot have fewer than 30 players: do not read them. Red actual = more than 5 points away from what was said.</p>`:"";
  const X=S.xp||{}; let xpT="";
  if(X.bands&&X.bands.length){
    const vf=X.vs_form, vpm=X.vs_pos_mean;
    const cmp=(l,v)=>v&&v.se!=null?`${l}: ${v.diff<0?"closer by":"further by"} ${labNum(Math.abs(v.diff),2)} pts ±${labNum(v.se,2)}`:"";
    xpT=`<h4 class="lab-ph4">Expected points: average miss</h4><p class="note" data-keep>${X.small?"n too small. ":""}Average miss ${labNum(X.mae,2)} pts per player (model ${X.bias>0?"too high":"too low"} by ${labNum(Math.abs(X.bias),2)} on average). ${[cmp("vs FPL form",vf),cmp("vs position average",vpm)].filter(Boolean).join(" · ")}.</p>
      <table class="lab-rtab"><thead><tr><th>Expected pts</th><th>n</th><th>Said</th><th>Actual</th><th>Miss</th></tr></thead><tbody>${X.bands.map(b=>`<tr><td>${b[1]>=99?b[0]+"+":b[0]+"-"+b[1]}</td><td>${b[2]}</td><td>${labNum(b[3],2)}</td><td>${labNum(b[4],2)}</td><td>${labNum(b[5],2)}</td></tr>`).join("")}${(X.pos||[]).map(b=>`<tr><td>${b[0]}</td><td>${b[1]}</td><td>${labNum(b[2],2)}</td><td>${labNum(b[3],2)}</td><td>${labNum(b[4],2)}</td></tr>`).join("")}</tbody></table>`;
  }
  const V=S.vs_target||{}; let vt="";
  if(V.gi){ const f=(m,ptsMode)=>m.small?"n too small":(m.se==null?"":Math.abs(m.diff)>2*m.se?(m.diff>0?"model ahead":"Target ahead"):"within noise");
    vt=`<p class="note" data-keep>Model top 10 vs Target top 10, same gameweeks: goal or assist ${pct(V.gi.model,0)} vs ${pct(V.gi.target,0)} (${V.gi.diff>0?"+":""}${(100*V.gi.diff).toFixed(0)} pts ±${(100*V.gi.se).toFixed(0)}, ${f(V.gi)})${V.pts?` · attacking points per pick ${labNum(V.pts.model,2)} vs ${labNum(V.pts.target,2)} (${f(V.pts)})`:""}.</p>`; }
  return `<details class="card fold lab-sco">${head}
    <p class="note" data-keep>Brier score = average squared miss of a chance (lower is better). Skill = how much lower it is than always saying the base rate for that position: 0% is no better, minus is worse. "Reading" compares the two with a standard error that treats each gameweek as one block, because players in one gameweek share results. This covers every player the model rated, not only ${W.Your.toLowerCase()} squad.</p>
    ${main}${calT}${xpT}${vt}</details>`;
}
function labScorecard(D){
  const P=D.predictions||{}, R=P.record||{}, T=R.target||{}, M=R.model_same_weeks||{};
  const snap=P.snapshot?`<p class="note">Player snapshots: ${P.snapshot.players} players saved for GW${P.snapshot.gw} (${P.snapshot.saved_gws} gameweek${P.snapshot.saved_gws===1?"":"s"} so far). Each holds the inputs, the model's chances and Target's rank at the deadline, and what the player then did, so the model can be tuned on this season's own data.</p>`:"";
  if(!T.n) return `<p class="note" data-keep>Starts once GW${esc(String((R.pending||[P.gw])[0]||P.gw||""))} is settled. At every deadline the model's top 10 (goals, assists, goal or assist) and the Target tab's top 10 are saved, then both are marked against what players actually did: scored, assisted, or either. After a few gameweeks this shows which one finds scorers better, and whether the two should be blended.</p>${snap}${labSafe("Probability scores",()=>labScoring(D))}${labSafe("Model learning",()=>labLearning(D))}`;
  const pc=(h,n)=>n?Math.round(100*h/n):null, fmt=(h,n)=>n?`${h}/${n} · ${pc(h,n)}%`:"–";
  const rows=[["Goal or assist",M.gi,[T.gi,T.n]],["Scores a goal",M.goals,[T.goal,T.n]],["Makes an assist",M.assists,[T.assist,T.n]]];
  const PT=R.points||{}, ptsRow=(PT.target&&PT.target[1])?`<tr><td>Attacking pts per pick</td><td class="${((PT.ap||[])[0]??0)>(PT.target[0]??0)?"lab-win":""}">${(PT.ap||[])[0]!=null?labNum((PT.ap||[])[0],2):"–"}${(PT.ap||[])[1]?" (points list)":""}</td><td class="${(PT.target[0]??0)>((PT.ap||[])[0]??0)?"lab-win":""}">${labNum(PT.target[0],2)}</td></tr>`:"";
  const body=rows.map(([l,m,t])=>{const mp=m&&m[1]?pc(m[0],m[1]):null, tp=pc(t[0],t[1]); const win=mp!=null&&tp!=null&&mp!==tp?(mp>tp?"m":"t"):""; return `<tr><td>${l}</td><td class="${win==="m"?"lab-win":""}">${m?fmt(m[0],m[1]):"–"}</td><td class="${win==="t"?"lab-win":""}">${fmt(t[0],t[1])}</td></tr>`;}).join("");
  const mg=Object.fromEntries((R.per_gw||[]).map(r=>[r.gw,r]));
  const gws=(T.per_gw||[]).slice().reverse().map(t=>{const m=mg[t.gw]||{}; const c=v=>v&&v[1]!=null?`${v[0]}`:"–"; return `<tr><td>GW${t.gw}</td><td>${c(m.goals)} / ${c(m.assists)} / ${c(m.gi)}</td><td>${t.goal??"–"} / ${t.assist??"–"} / ${t.gi??"–"}</td></tr>`;}).join("");
  const pk=r=>`<div class="lab-pr"><span class="n"><i class="lab-ok ${r.hit?"y":"n"}">${r.hit?"✓":"✗"}</i> ${esc(r.name||"")}${r.club?` <em>${esc(r.club)}</em>`:""}</span><span class="v ${r.hit?"y":""}">${labPickWhat(r)}</span></div>`;
  const plist=(t,a)=>`<h4 class="lab-ph4">${t} · ${(a||[]).filter(r=>r.hit).length} of ${(a||[]).length}</h4><div class="lab-prs">${(a||[]).map(pk).join("")||'<p class="note">Not saved.</p>'}</div>`;
  const byGw=(R.by_gw||[]).slice().reverse().map((g,i)=>`<details class="fold"${i===0?" open":""}><summary><h4 class="lab-ph4">GW${g.gw} players: who was picked and what they did</h4></summary>${plist("Model top 10 (goal or assist)",g.model)}${plist("Target top 10",g.target)}</details>`).join("");
  const gm=pc(T.gi,T.n), mm=M.gi&&M.gi[1]?pc(M.gi[0],M.gi[1]):null;
  const verdict=(T.n<30)?`Only ${T.n} picks each so far: too few to call a winner.`:(mm==null?"":(gm>mm?"Target is ahead on goal or assist.":gm<mm?"The model is ahead on goal or assist.":"Level on goal or assist."));
  return `<p class="note" data-keep>Same gameweeks, same marking, top 10 each. ${verdict}</p>
    <table class="lab-rtab"><thead><tr><th>Top 10 that…</th><th>Model</th><th>Target</th></tr></thead><tbody>${body}${ptsRow}${T.started!=null?`<tr><td>Target picks who started</td><td>–</td><td>${fmt(T.started,T.n)}</td></tr>`:""}</tbody></table>
    <h4 class="lab-ph4">By gameweek (goal / assist / either)</h4>
    <table class="lab-rtab"><thead><tr><th>GW</th><th>Model</th><th>Target</th></tr></thead><tbody>${gws}</tbody></table>${byGw}${snap}${labSafe("Probability scores",()=>labScoring(D))}${labSafe("Model learning",()=>labLearning(D))}`;
}
// ---------------------------------------------------------------- PREDICTIONS: the live gameweek (live-data.js .pred, live_update.pred_live)
function labPredLiveHtml(){
  const L=window.FPL_LIVE; if(!L||!L.pred||!L.pred.cats||!labLiveOn(L)) return "";
  const ageMin=(Date.now()-new Date(String(L.generated_at).replace(" UTC","Z").replace(" ","T")).getTime())/60000; if(!(ageMin<360)) return "";
  const CAT=[["gi","Goal or assist"],["ap","Attacking points"],["goals","Goals"],["assists","Assists"],["clean_sheets","Clean sheets"],["defcon","DEFCON"],["target","Target top 10 (goal or assist)"],["rotation","Predicted rotations"]];
  const shown=CAT.filter(([k])=>((L.pred.cats||{})[k]||[]).length);
  const mark=r=>r.hit?`<i class="lab-ok y">✓</i>`:r.state==="done"?`<i class="lab-ok n">✗</i>`:r.state==="live"?`<i class="lab-ok w">●</i>`:`<i class="lab-ok z">–</i>`;
  const what=(k,r)=>k==="ap"?(r.state==="yet"?"not started":`${r.pts||0} pts (exp ${r.exp!=null?Number(r.exp).toFixed(1):"–"})`):k==="rotation"?(r.state==="yet"?"not started":(r.starts===0?(r.mins>0?`benched, on for ${r.mins}'`:"benched"):`started · ${r.mins}'${r.state==="done"&&r.mins<60?" (off early)":r.state==="done"?(r.mins>=85?" (full game)":" (reduced)"):""}`)):(k==="gi"||k==="target")?(r.state==="yet"?"not started":`${r.g||0} goal${(r.g||0)===1?"":"s"}, ${r.a||0} assist${(r.a||0)===1?"":"s"}`):k==="clean_sheets"?(r.state==="yet"?"not started":`${r.val} conceded${r.state==="live"&&r.mins?` · ${r.mins}'`:""}`):k==="defcon"?(r.state==="yet"?"not started":`${r.val}/${r.need}`):(r.state==="yet"?"not started":`${r.val}`);
  // minutes in brackets after the club: what he has played, or why there is nothing yet
  const mins=(k,r)=>{ if(k==="clean_sheets"||k==="rotation"||r.state==="yet"||r.state==="none") return ""; if(r.mins<=0&&r.state!=="done") return ""; const t=r.mins>0?`${r.mins}'`:"did not start"; return ` <em class="lab-mn">(${t})</em>`; };
  const sec=([k,l])=>{const rows=L.pred.cats[k]; const hits=rows.filter(r=>r.hit).length, done=rows.filter(r=>r.state==="done").length;
    return `<h4 class="lab-ph4">${l} · ${hits} of ${rows.length}${k==="rotation"?" rotated":""}${done<rows.length?` so far (${done} finished)`:""}</h4><div class="lab-prs">${rows.map(r=>`<div class="lab-pr"><span class="n">${mark(r)} ${esc(r.name)}${r.club?` <em>${esc(r.club)}</em>`:""}${mins(k,r)}</span><span class="v ${r.hit?"lab-hitv":""}">${esc(what(k,r))}</span></div>`).join("")}</div>`;};
  const when=L.generated_at?new Date(L.generated_at.replace(" UTC","Z").replace(" ","T")).toLocaleTimeString("en-CA",{timeZone:"America/Toronto",hour:"2-digit",minute:"2-digit",hour12:false})+" ET":"";
  return `<div class="lab-rec lab-live"><h3 class="lab-ph3">Gameweek ${L.gw} live${L.in_play?` <span class="pill free">${L.in_play} match${L.in_play===1?"":"es"} in play</span>`:""}</h3>
    <p class="note" data-keep>${esc(L.pred.source)}. ${when?`Updated ${when}; `:""}this page re-checks every 5 minutes. A pick turns ✓ the moment it happens and ✗ once his match is over.</p>${shown.map(sec).join("")}</div>`;
}
document.addEventListener("click",e=>{const b=e.target.closest&&e.target.closest("[data-inf]"); if(!b) return; const tr=b.closest("tr"); if(tr&&tr.nextElementSibling&&tr.nextElementSibling.classList.contains("lab-det")){const n=tr.nextElementSibling; n.hidden=!n.hidden; b.setAttribute("aria-expanded",String(!n.hidden)); return;} const r=b.closest(".lab-pr"), s=r&&r.querySelector(".s"); if(!s) return; s.hidden=!s.hidden; b.setAttribute("aria-expanded",String(!s.hidden)); r.classList.toggle("open",!s.hidden);});
function labPred(D){
  const P=D.predictions||{}; if(!P.gw) return `<p class="note">Predictions appear on the next refresh.</p>`;
  const R=P.record||{}, CAT=[["gi","Goal or assist"],["goals","Goals"],["assists","Assists"],["clean_sheets","Clean sheets"],["defcon","DEFCON"]];
  const row=(name,club,val,sub,mark)=>`<div class="lab-pr"><span class="n">${mark?`<i class="lab-ok ${mark}">${mark==="y"?"✓":"✗"}</i> `:""}${esc(name)}${club?` <em>${esc(club)}</em>`:""}${sub&&!mark?` <button type="button" class="lab-inf" data-inf="1" aria-label="Show details" aria-expanded="false">i</button>`:""}</span><span class="v">${val}</span>${sub?`<span class="s"${mark?"":" hidden"}>${sub}</span>`:""}</div>`;
  const sec=(t,items,sub)=>`<h3 class="lab-ph3">${t} <span class="lab-gwtag">GW${P.gw}</span></h3>${sub?`<p class="note lab-pnote2">${sub}</p>`:""}<div class="lab-prs">${items.join("")||'<p class="note">Nothing to show yet.</p>'}</div>`;
  const pc=(h,n)=>n?Math.round(100*h/n):null;
  const vol=(r,k)=>{const v=r.vol; if(!v||!v.apps) return ""; const g=`${v.shots} shots (${v.sot} on target)${v.big?`, ${v.big} big`:""}`, a=`${v.cc} chances created${v.big_cc?` (${v.big_cc} big)`:""}`; return ` · last ${v.apps}: ${k==="a"?a:k==="g"?g:g+", "+a}`;};
  // track record
  let rec="";
  if(R.graded){
    const [h,n]=R.overall||[0,0];
    const cal=R.calibration||{};
    const cats=CAT.map(([k,l])=>{const t=(R.total||{})[k]||[0,0]; return `<div class="lab-rc"><span>${l}</span><b>${pc(t[0],t[1])??"–"}%</b><em>${t[0]}/${t[1]}</em></div>`;}).join("");
    const gwRows=(R.per_gw||[]).slice().reverse().map(r=>`<tr><td>GW${r.gw}</td>${CAT.map(([k])=>`<td>${r[k]?`${r[k][0]??"–"}/${r[k][1]??"–"}`:"–"}</td>`).join("")}</tr>`).join("");
    const calLines=CAT.map(([k,l])=>{const c=cal[k]||{}; if(!c.n) return ""; const s=c.scale; return `<li><b>${l}</b>: predicted ${c.mean_p}% on average, came in at ${c.hit_rate}% (${c.n} picks) · ${c.n>=30?(s===1?"no correction needed":`probabilities now ×${s}`):"collecting data before correcting"}</li>`;}).join("");
    const whyLines=CAT.map(([k,l])=>{const w=(R.why||{})[k]||[]; if(!w.length) return ""; return `<li><b>${l}</b> misses: ${w.slice(0,3).map(([t,c])=>`${esc(t)} (${c})`).join(" · ")}</li>`;}).join("");
    rec=`<div class="lab-rec"><h3 class="lab-ph3">Track record · ${R.graded} gameweek${R.graded===1?"":"s"} graded</h3>
      <div class="lab-rbig"><b>${pc(h,n)}%</b><span>of ${n} top-10 picks came off (${h})</span></div>
      <div class="lab-rcs">${cats}${(R.rotation&&R.rotation[1])?`<div class="lab-rc"><span>Rotation</span><b>${pc(R.rotation[0],R.rotation[1])}%</b><em>${R.rotation[0]}/${R.rotation[1]}</em></div>`:""}</div>
      ${(()=>{const nm=R.near||{}; const m=CAT.filter(([k])=>k!=="clean_sheets"&&k!=="defcon").map(([k,l])=>[l,nm[k]||[0,0]]).filter(([,x])=>x[1]); return m.length?`<p class="lab-rl2"><b>Missed but created chances</b>: ${m.map(([l,x])=>`${l} ${x[0]} of ${x[1]} misses had shots on target, big chances or chances created`).join(" · ")}</p>`:"";})()}
      ${(()=>{const K=R.rotation_kinds||{}, nm={fitness:"fitness doubt",news:"reported rotation",minutes:"minutes history",unspecified:"earlier picks"}; const parts=Object.keys(K).filter(k=>K[k][1]).map(k=>`${nm[k]||k} ${K[k][0]}/${K[k][1]}`); return parts.length?`<p class="lab-rl2"><b>Rotation by reason</b>: ${parts.join(" · ")}. A fitness doubt who does not start is FPL's news, not skill: the "minutes history" and "reported rotation" lines show whether it reads managers.</p>`:"";})()}
      ${(R.points&&R.points.ap&&R.points.ap[1])?`<p class="lab-rl2"><b>Attacking points</b>: expected ${R.points.ap_expected!=null?labNum(R.points.ap_expected,1):"–"} per pick, actual ${labNum(R.points.ap[0],1)} (${R.points.ap[1]} picks)</p>`:""}
      <table class="lab-rtab"><thead><tr><th>GW</th>${CAT.map(([,l])=>`<th>${l.replace("Clean sheets","CS").replace("Goal or assist","G/A")}</th>`).join("")}</tr></thead><tbody>${gwRows}</tbody></table>
      ${calLines?`<h4 class="lab-ph4">Recalibration</h4><ul class="lab-rl">${calLines}</ul>`:""}
      ${whyLines?`<h4 class="lab-ph4">Why picks missed</h4><ul class="lab-rl">${whyLines}</ul>`:""}</div>`;
  } else {
    rec=`<p class="note" data-keep>Track record starts once GW${esc(String((R.pending||[P.gw])[0]||P.gw))} is settled: each top-10 is saved before the deadline, marked right or wrong against FPL's final stats, and any bias is corrected in later predictions.</p>`;
  }
  // earlier method: the saved chance-volume goal / assist lists and DEFCON top-10s from before this box existed
  let leg="";
  const LG=R.legacy;
  if(LG&&((LG.goals_assists||[]).length||(LG.defcon||[]).length)){
    const gws=[...new Set([...(LG.goals_assists||[]).map(r=>r.gw),...(LG.defcon||[]).map(r=>r.gw)])].sort((x,y)=>y-x);
    const ga=Object.fromEntries((LG.goals_assists||[]).map(r=>[r.gw,r])), dc=Object.fromEntries((LG.defcon||[]).map(r=>[r.gw,r]));
    const cell=v=>v&&v[1]?`${v[0]}/${v[1]}`:"–";
    const T=LG.total||{}, tp=v=>v&&v[1]?`${v[0]}/${v[1]} (${Math.round(100*v[0]/v[1])}%)`:"–";
    leg=`<div class="lab-rec"><h3 class="lab-ph3">Earlier method · saved before these predictions</h3>
      <p class="lab-rl2"><b>Goals</b> ${tp(T.goals)} · <b>Assists</b> ${tp(T.assists)} · <b>DEFCON</b> ${tp(T.defcon)}</p>
      <table class="lab-rtab"><thead><tr><th>GW</th><th>Goals</th><th>Assists</th><th>DEFCON</th></tr></thead><tbody>${gws.map(g=>`<tr><td>GW${g}${ga[g]&&ga[g].rebuilt?"*":""}</td><td>${cell((ga[g]||{}).goals)}</td><td>${cell((ga[g]||{}).assists)}</td><td>${cell((dc[g]||{}).defcon)}</td></tr>`).join("")}</tbody></table>
      <p class="note">The old chance-volume goal and assist lists and the DEFCON top-10s the program saved (only players who played count). * the goal and assist lists for that week were rebuilt afterwards, not saved at the time. Kept apart from the new hit rate and from the recalibration.${(LG.pending||[]).length?` GW${LG.pending.join(", GW")} will be graded when settled.`:""}</p></div>`;
  }
  // one table for every attacking list: the union of the top 10s, sorted by the chance of a goal or an assist
  const atkTable=(()=>{
    const m={}; const GP={GKP:6,DEF:6,MID:5,FWD:4};
    ["gi","ap","goals","assists"].forEach(k=>(P[k]||[]).forEach(r=>{const o=m[r.id]=m[r.id]||{id:r.id,name:r.name,club:r.club,pos:r.pos,fixture:r.fixture}; ["xg","xa","vol"].forEach(f=>{if(r[f]!=null&&o[f]==null) o[f]=r[f];}); (o.in=o.in||[]).push(k);}));
    const ch=P.chances||{}, cap=x=>Math.min(97,Math.round(x)), pr=x=>100*(1-Math.exp(-x));
    const rows=Object.values(m).map(o=>{
      const c=ch[o.name+"|"+o.club];
      const xg=o.xg!=null?o.xg:c?-Math.log(Math.max(1e-6,1-c[0]/100)):0, xa=o.xa!=null?o.xa:c?-Math.log(Math.max(1e-6,1-c[1]/100)):0;
      return {...o,xg,xa,g:cap(c?c[0]:pr(xg)),a:cap(c?c[1]:pr(xa)),e:cap(c?c[2]:pr(xg+xa)),ap:xg*(GP[o.pos]||4)+xa*3};
    }).sort((x,y)=>y.e-x.e||y.ap-x.ap);
    if(!rows.length) return `<h3 class="lab-ph3">Goals and assists <span class="lab-gwtag">GW${P.gw}</span></h3><p class="note">Nothing to show yet.</p>`;
    const body=rows.map(r=>`<tr><td class="n"><b>${esc(r.name)}</b> <em>${esc(r.club)}</em> <button type="button" class="lab-inf" data-inf="1" aria-label="Show details" aria-expanded="false">i</button></td><td>${r.g}%</td><td>${r.a}%</td><td>${labNum(r.ap,1)}</td><td><b>${r.e}%</b></td></tr><tr class="lab-det" hidden><td colspan="5">${esc(r.fixture)} · ${labNum(r.xg,2)} xG + ${labNum(r.xa,2)} xA${esc(vol(r,"b"))}</td></tr>`).join("");
    return `<h3 class="lab-ph3">Goals and assists <span class="lab-gwtag">GW${P.gw}</span></h3><table class="lab-atk"><thead><tr><th>Player</th><th>G</th><th>A</th><th>AP</th><th>G/A</th></tr></thead><tbody>${body}</tbody></table><p class="note" data-keep><b>G</b> chance of scoring · <b>A</b> chance of an assist · <b>AP</b> expected attacking points (goals ×4-6, assists ×3) · <b>G/A</b> chance of a goal or an assist (sorted by this). Players are the top 10 of any of these lists. Tap <b>i</b> for the fixture, xG/xA and recent shots.</p>`;
  })();
  const lists=atkTable
   +sec("Clean sheets",(P.clean_sheets||[]).map(r=>row(r.club,"",`<b>${r.p}%</b>`,`${esc(r.fixture)} · ${esc((r.who||[]).join(", "))}`)),"Chance the club concedes none")
   +sec("DEFCON",(P.defcon||[]).map(r=>row(r.name,r.club,`<b>${r.p}%</b>`,`${esc(r.fixture)} · ${esc(r.pos)}`)),"Chance of reaching the defensive-contribution bonus")
   +sec("Rotation",(P.rotation||[]).map(r=>row(r.name,r.club,`<b>${r.rotate??(100-r.start)}%</b>`,esc((r.why||[])[0]||""))),"Chance of rotation (not graded)");
  const L=R.last;
  const lastBlock=L?`<h3 class="lab-ph3">How GW${L.gw} went</h3>`+CAT.map(([k,l])=>`<h4 class="lab-ph4">${l}</h4><div class="lab-prs">${((L.picks||{})[k]||[]).map(p=>row(p.name||p.club,p.name?p.club:"",`<b>${p.p}%</b>`,esc(p.why||""),p.hit?"y":"n")).join("")}</div>`).join(""):"";
  return `<div id="labPredLive">${labPredLiveHtml()}</div><p class="note" data-keep>These lists are for GW${P.gw}, the next gameweek, from the program's own model (xG/xA, minutes, fixtures, news).</p>`+rec+leg+lists+lastBlock;
}
// You vs the AI team before the deadline (vs_ai.py -> D.vs_ai): captain gap, players only one side holds, close bench calls
// and the multiplier cuts behind any player's expected points (so a cut you disagree with can be overruled).
function labVsAi(D,they){
  const V=D.vs_ai; if(!V||!V.you) return "";
  const Y=they?"Bacalhau":"You", y=they?"Bacalhau":"you", yr=they?"Bacalhau's":"your", who=p=>p&&p.name?`<b>${esc(p.name)}</b> (${labNum(p.xp,1)} xP)`:"<b>–</b>";
  const nm=r=>`${esc(r.name)} <span class="note">${esc(r.club)} · ${esc(r.fixture||"")}</span>`;
  const callPill=c=>c==="same pick"?'<span class="lab-pill ok">same pick</span>':c==="clear"?'<span class="lab-pill bad">clear call</span>':c==="lean"?'<span class="lab-pill warn">lean</span>':'<span class="lab-pill used">coin flip</span>';
  const A=V.ai||{}, C=V.captain;
  let cap=`<p class="note" data-keep>Captain: ${Y} ${who(V.you.captain)}`;
  if(A.captain&&C) cap+=` · AI ${who(A.captain)} ${callPill(C.call)}${C.same?"":` <span class="note">gap ${labNum(Math.abs(C.gap),1)}</span>`}`;
  cap+=`</p>`;
  if(C&&!C.same) cap+=`<p class="note" data-keep>${C.call==="clear"?"A clear difference: go with the higher one unless you know something the model does not.":C.call==="lean"?"A lean, not a certainty: either is defensible.":"A coin flip on expected points: either is fine. Haul chance below shows who is likelier to reach 10+, but picking on it did not score more over two seasons."}</p>`;
  const pc=x=>x==null?"–":Math.round(100*x)+"%";
  if((V.captains||[]).length) cap+=`<table class="lab-tbl"><thead><tr><th>Armband options</th><th>xP</th><th>Haul</th></tr></thead><tbody>${V.captains.map((r,i)=>`<tr><td>${nm(r)}${i===0?' <span class="lab-pill ok">C</span>':i===1?' <span class="lab-pill vc">V</span>':""}</td><td><b>${labNum(r.xp,1)}</b></td><td>${pc(r.haul)}</td></tr>`).join("")}</tbody></table><p class="note" data-keep>Haul = the model's chance of 10+ points (20+ as captain). Calibrated on two seasons: a figure of 20% happened about 20% of the time. The pick stays on expected points: adding haul chance to it changed captain points by under 0.1 a week.</p>`;
  const list=(rows,flag,lbl)=>rows&&rows.length?`<table class="lab-tbl"><thead><tr><th>Player</th><th>xP</th></tr></thead><tbody>${rows.map(r=>`<tr><td>${nm(r)}${r[flag]?` <span class="lab-pill ok">${lbl}</span>`:""}${r.ai_buy?' <span class="lab-pill vc">AI buy</span>':""}</td><td><b>${labNum(r.xp,1)}</b></td></tr>`).join("")}</tbody></table>`:'<p class="note" data-keep>None.</p>';
  const squads=A.captain!==undefined?`<h3 class="lab-vh">AI holds, ${y} do${they?"es":""}n't</h3>${list(V.ai_only,"ai_xi","AI XI")}<h3 class="lab-vh">${Y} hold${they?"s":""}, the AI doesn't</h3>${list(V.you_only,"you_xi","XI")}`
    :`<p class="note" data-keep>The AI team has no plan for GW${V.gw} yet.</p>`;
  const close=(V.close_calls||[]).length?`<table class="lab-tbl"><thead><tr><th>Start</th><th>Bench</th><th>Gap</th></tr></thead><tbody>${V.close_calls.map(c=>{const st=x=>x.p_start!=null?` · starts ${Math.round(100*x.p_start)}%`:"";
      const lk=c.likelier==="bench"?`<div class="note"><span class="lab-pill warn">${esc(c.bench.name)} likelier to start</span></div>`:c.likelier==="start"?`<div class="note"><span class="lab-pill ok">${esc(c.start.name)} likelier to start</span></div>`:"";
      return `<tr><td>${esc(c.start.name)} <span class="note">${labNum(c.start.xp,1)}${st(c.start)}</span>${lk}</td><td>${esc(c.bench.name)} <span class="note">${labNum(c.bench.xp,1)}${st(c.bench)}</span></td><td>${labNum(c.gap,2)}</td></tr>`;}).join("")}</tbody></table><p class="note" data-keep>Under 0.3 xP apart is a coin flip for the model: use what you know (team news, who is on penalties, home form). "Likelier to start" = 15+ points higher start chance; the AI does not use it to pick its XI (too few past cases to show it helps).</p>`
    :`<p class="note" data-keep>No bench decision is closer than 0.3 xP in ${yr} model lineup.</p>`;
  const lbl={rest:"rest",minutes:"minutes falling",rotation:"rotation news"};
  const cuts=(V.cuts||[]).length?`<table class="lab-tbl"><thead><tr><th>Player</th><th>xP</th></tr></thead><tbody>${V.cuts.map(c=>`<tr><td>${esc(c.name)}${c.mine?"":' <span class="lab-pill vc">AI C</span>'}<div class="note">${c.factors.map(f=>f.label==="cap"?`capped: total ×${labNum(c.mult,2)}`:`${esc(lbl[f.label]||f.label)} ×${labNum(f.factor,2)}${f.why?" ("+esc(f.why)+")":""}`).join(" · ")}</div></td><td>${labNum(c.before,1)} → <b>${labNum(c.after,1)}</b></td></tr>`).join("")}</tbody></table><p class="note" data-keep>The cuts together never go below ×0.85. If you know a cut is wrong (the player is nailed on), add the difference back in your head.</p>`
    :`<p class="note" data-keep>No player in ${yr} squad has his expected points cut by rest, minutes or rotation news this gameweek.</p>`;
  const when=A.lock_at?` · AI ${A.locked?"locked":"locks "+esc(aiWhen(A.lock_at))}`:"";
  return labAcc("labVsAi",they?"BACALHAU VS AI":"YOU VS AI",`GW${V.gw}: where ${y} and the AI team differ${when}`,
    `${cap}${squads}<h3 class="lab-vh">Close bench calls</h3>${close}<h3 class="lab-vh">Why expected points were cut</h3>${cuts}`);
}
function labMovers(D,they){
  const M=D.movers; if(!M) return "";
  const y=they?"Bacalhau":"you", yr=they?"Bacalhau's":"your";
  const pc=x=>(x>0?"+":x<0?"−":"")+Math.trunc(Math.abs(100*x))+"%";
  const net=n=>(n>0?"+":"")+(Math.abs(n)>=1000?Math.round(n/1000)+"k":n);
  const tags=r=>`${r.ai?' <span class="lab-pill vc">AI has</span>':""}${r.strong?' <span class="lab-pill ok">15%+</span>':""}`;
  const nm=r=>`${esc(r.name)} <span class="note">${esc(r.club)} · £${labNum(r.cost,1)} · #${r.rank||"–"} ${esc(r.pos)} by xP</span>`;
  const tbl=(rows,last,cell)=>`<table class="lab-tbl"><thead><tr><th>Player</th><th>xP</th><th>${last}</th></tr></thead><tbody>${rows.map(r=>`<tr><td>${nm(r)}${tags(r)}</td><td><b>${labNum(r.xp,1)}</b></td><td>${cell(r)}</td></tr>`).join("")}</tbody></table>`;
  const buy=(M.buying||[]).length?tbl(M.buying,"Net buys",r=>`${pc(r.crowd)}<div class="note">${net(r.net)}</div>`)+`<p class="note" data-keep>Net transfers since the GW${M.gw-1} deadline as a share of each player's owners (counts restart at every deadline, so early in the week they are small). In two seasons, players bought by 15%+ of their owners scored 0.5-0.8 points more than the model said that week (partly team news the crowd had seen); 5-15% made no difference.</p>`
    :`<p class="note" data-keep>No player the model rates 3+ xP has been bought by 5%+ of his owners since the deadline.</p>`;
  const sell=(M.selling_mine||[]).length?tbl(M.selling_mine,"Net sales",r=>`${pc(r.crowd)}<div class="note">${net(r.net)}</div>`)+`<p class="note" data-keep>Sold by 5%+ of owners: such players scored 0.6-1.1 points below the model that week in two seasons. Check the news before the deadline.</p>`
    :`<p class="note" data-keep>Nobody in ${yr} squad is being sold by 5%+ of his owners.</p>`;
  const rise=(M.rising||[]).length?tbl(M.rising,`GW${M.gw_before} → now`,r=>`${labNum(r.before,1)} → <b>${labNum(r.xp,1)}</b>`)+`<p class="note" data-keep>Expected points up 0.8+ since GW${M.gw_before}. This is where the AI looks next, not a hidden edge: in two seasons a rising xP did not go on to beat the model.</p>`
    :`<p class="note" data-keep>${M.gw_before?`Nobody outside ${yr} squad has risen 0.8+ xP since GW${M.gw_before}.`:"Needs the model's saved figures from two gameweeks ago."}</p>`;
  return labAcc("labMovers","EARLY MOVERS",`GW${M.gw}: who the crowd is buying, what ${y} hold${they?"s":""} that is being sold, who the model is warming to`,
    `<h3 class="lab-vh">Crowd is buying</h3>${buy}<h3 class="lab-vh">${they?"Bacalhau's":"Your"} players being sold</h3>${sell}<h3 class="lab-vh">Model warming to</h3>${rise}`);
}
function labAcc(id,title,sub,body){
  return `<details class="lab-acc" id="${id}"><summary><div><b>${title}</b><span>${sub}</span></div><i>${LAB_SVG.chev}</i></summary><div class="lab-acc-body">${body}</div></details>`;
}
// ---------------------------------------------------------------- TARGET view
function labPool(D,h){
  const mine=labMine(D), out=new Set();
  ((D.injury_watch||{}).rows||[]).forEach(r=>{if(/INJ|SUS|OUT|LEFT/.test(r.label||"")) out.add(r.name+"|"+r.club);});
  Object.values(D.news_players||{}).forEach(r=>{if(["i","s","u"].includes(r.status)) out.add(r.name+"|"+r.club);});
  const M=new Map();
  const add=(r,f)=>{ if(!r||!r.name) return; const k=r.name+"|"+(r.club||""); if(mine(r)||out.has(k)) return;
    const p=M.get(k)||{name:r.name,club:r.club,pos:r.pos||(D.pos_by_name||{})[r.name]};
    f(p,r); if(r.cost!=null) p.cost=r.cost; if(r.owned_pct!=null) p.owned=r.owned_pct; if(!p.pos&&r.pos) p.pos=r.pos; M.set(k,p); };
  const H=(D.targets||{}).horizons||{};
  Object.keys(H).forEach(k=>(H[k].top||[]).forEach(r=>add(r,(p,r)=>{p.form=r.form; p.xgi90=r.xgi_p90; if(r.trend&&(p.trend==null||k===String(h))) p.trend=r.trend; if(k===String(h)){p.xp=r.xp; p.fdr=r.fdr; p.why=r.why; p.sig=r.sig; p.ov=true;}})));
  const T=(H[String(h)]||{}).top||[];
  (((D.targets||{}).pool||{})[String(h)]||[]).forEach((r,i)=>add(r,(p,r)=>{p.pool=true; p.pord=i; p.xp=r.xp; p.fdr=r.fdr; p.why=r.why; p.form=r.form; p.xgi90=r.xgi90; p.cs=r.cs; p.dc=r.dc; p.big=r.big; p.vpm=r.vpm; p.pts=r.pts; p.start=r.start; p.trend=r.trend||p.trend;}));
  const X=D.xg_signal||{};
  ["top","top_over","top_under","notable"].forEach(k=>(X[k]||[]).forEach(r=>add(r,(p,r)=>{p.xg=r.xg; p.xgi=r.xgi; if(!p.pool) p.xgi90=r.xgi_p90; p.goals=r.goals; p.assists=r.assists; p.next=r.next; if(p.fdr==null&&h===1) p.fdr=r.fdr;})));
  (X.top_def_lucky||[]).forEach(r=>add(r,(p,r)=>{p.xgc=r.xgc; p.gc=r.goals_conceded; p.next=r.next; p.mins=r.minutes;}));
  ((D.defcon||{}).top||[]).forEach(r=>add(r,(p,r)=>{p.dc90=r.per90; p.dcthr=r.threshold;}));
  const byPos=(o,f)=>Object.values((o||{}).by_pos||{}).forEach(list=>(list||[]).forEach(r=>add(r,f)));
  byPos(D.form_fdr,(p,r)=>{p.form=p.form??r.form; p.next=p.next||r.fixture; if(h===1&&p.fdr==null) p.fdr=r.fdr;});
  byPos(D.value_board,(p,r)=>{p.vpm=r.value_per_1m; p.pts=r.points;});
  Object.values((D.form_fdr||{}).by_pos||{}).forEach(()=>{});
  const tt=D.transfer_targets||{}; ["xg","defcon"].forEach(k=>(tt[k]||[]).forEach(r=>add(r,(p,r)=>{if(p.xp==null&&h===1) p.xp=r.xp; p.sig=p.sig||r.sig;})));
  ((D.set_pieces||{}).rows||[]).forEach(c=>{[["pens","Pens"],["fks","FKs"],["corners","Corners"]].forEach(([k,l])=>(c[k]||[]).forEach(t0=>{ const t=(t0.status==="out"&&t0.deputy)?t0.deputy:t0; if(t0.status==="out"&&!t0.deputy) return; if(t.yours) return; add({name:t.name,club:c.club,owned_pct:t.owned},(p)=>{p.sp=(p.sp||[]); if(!p.sp.includes(l)) p.sp.push(l);}); }));});
  const order=new Map(T.map((r,i)=>[r.name+"|"+r.club,i]));
  const list=[...M.values()]; list.forEach(p=>{p.ord=order.has(p.name+"|"+p.club)?order.get(p.name+"|"+p.club):999;});
  return list;
}
const LAB_FILTERS=[   // every filter shows the same players (the start-checked pool) and orders them by its own stat, best first
  {id:"overview",label:"Overview",note:"Best to target: expected points over the horizon (minutes, rotation, fitness, fixtures, odds, xG/xA, clean sheets, DEFCON, news and ownership all counted).",pick:p=>p.pool,sort:(a,b)=>a.pord-b.pord,head:()=>[LAB_SVG.bolt,""]},
  {id:"attack",label:"Attack",note:"Forwards, highest expected goals (xG) this season first.",pick:p=>p.pool&&p.pos==="FWD"&&p.big,sort:(a,b)=>(b.big[1]-a.big[1])||(a.pord-b.pord),head:()=>[LAB_SVG.aim,""]},
  {id:"midfield",label:"Midfield",note:"Midfielders, highest expected goal involvement per 90 (xGI) first; rates built on few minutes are pulled towards the average.",pick:p=>p.pool&&p.pos==="MID",sort:(a,b)=>((b.xgi90||0)-(a.xgi90||0))||(a.pord-b.pord),head:()=>[LAB_SVG.star,""]},
  {id:"defence",label:"Defence",note:"Defenders and keepers, highest chance of a clean sheet next gameweek (CS) first. DC = chance of the DEFCON bonus.",pick:p=>p.pool&&(p.pos==="DEF"||p.pos==="GKP")&&p.cs!=null,sort:(a,b)=>((b.cs||0)-(a.cs||0))||((b.dc||0)-(a.dc||0))||(a.pord-b.pord),head:p=>[LAB_SVG.guard,`CS ${p.cs}%${p.dc!=null?` · DC ${p.dc}%`:""}`]},
  {id:"setpieces",label:"Set Pieces",note:"Penalty, free-kick and corner takers (FPL's order): penalty takers first, then highest xGI per 90.",pick:p=>p.pool&&(p.sp||[]).length,sort:(a,b)=>((b.sp.includes("Pens")?1:0)-(a.sp.includes("Pens")?1:0))||((b.xgi90||0)-(a.xgi90||0))||(a.pord-b.pord),head:p=>[LAB_SVG.flag,p.sp.join(" · ")]},
  {id:"form",label:"Form",note:"Highest FPL form first (average points per game over the last 30 days).",pick:p=>p.pool&&p.form!=null,sort:(a,b)=>(b.form-a.form)||(a.pord-b.pord),head:()=>[LAB_SVG.bolt,""]},
  {id:"xgi",label:"xGI",note:"Highest expected goal involvement per 90 first (outfield players); rates built on few minutes are pulled towards the average.",pick:p=>p.pool&&p.pos!=="GKP"&&p.xgi90!=null,sort:(a,b)=>((b.xgi90||0)-(a.xgi90||0))||(a.pord-b.pord),head:p=>[LAB_SVG.star,`${labNum(p.xgi90,2)} xGI per 90`]},
  {id:"fixtures",label:"Fixtures",note:"Easiest fixtures first: lowest average FPL difficulty (FDR) over the horizon.",pick:p=>p.pool&&p.fdr!=null,sort:(a,b)=>(a.fdr-b.fdr)||(a.pord-b.pord),head:(p,n)=>[LAB_SVG.cal,`FDR ${labNum(p.fdr,2)} next ${n} GW${n>1?"s":""}`]},
  {id:"value",label:"Value",note:"Best value first: season points per £1m.",pick:p=>p.pool&&p.vpm!=null,sort:(a,b)=>(b.vpm-a.vpm)||(a.pord-b.pord),head:p=>[LAB_SVG.pound,`${labNum(p.vpm,1)} pts per £1m (${p.pts} pts)`]},
  {id:"diff",label:"Differential",note:"Differentials: players under 10% owned, best expected points first. Useful when you are chasing in a mini-league and need picks most rivals do not have; the model is the same, only the ownership cut differs.",pick:p=>p.pool&&p.owned!=null&&p.owned<10,sort:(a,b)=>((b.xp||0)-(a.xp||0))||(a.pord-b.pord),head:p=>[LAB_SVG.star,`${labNum(p.owned,1)}% owned`]}
];
function labCard(p,f,n,i){
  const [ic,txt]=f.head(p,n); const pc=LAB_POSC[p.pos]||"#8b95a1";
  const big=p.pool&&p.big?[p.big[0],labNum(p.big[1],/^xGI/.test(p.big[0])?2:1)]:p.pos==="FWD"&&p.xg!=null?["xG",labNum(p.xg,1)]:["xGI per 90",labNum(p.xgi90,2)];
  const more=[...(p.why||[]),...(p.sig||[]).map(s=>typeof shortReason==="function"?shortReason(s):s)];
  return `<div class="lab-pc"><div class="lab-pc-h"><i class="dot" style="background:${pc}"></i><b>${esc(p.name)}</b><button class="lab-dots" aria-expanded="false" aria-label="More about ${esc(p.name)}" data-i="${i}">${LAB_SVG.dots}</button></div><div class="lab-pc-c">${esc(p.club||"")} • <span style="color:${pc};font-weight:700">${esc(p.pos||"")}</span></div><div class="lab-pc-t">${(()=>{const t=p.trend&&p.trend.dir; const c=t==="up"||t==="down"?t:"flat"; return `<span class="lab-trend ${c}" title="${esc(((p.trend||{}).why||[]).join(" · ")||"No clear change in the last gameweek")}">${c==="up"?"▲ Trending":c==="down"?"▼ Falling":"● Neutral"}</span>`;})()}</div><div class="lab-pc-s">${txt?`<span style="color:${pc}">${ic}</span>${esc(txt)}`:""}</div><div class="lab-pc-g"><div><span>Form</span><b>${labNum(p.form,1)}</b></div><div><span>xP${n>1?" · "+n+" GW":""}</span><b>${labNum(p.xp,1)}</b></div><div><span>${esc(big[0])}</span><b>${esc(big[1])}</b></div><div><span>Price</span><b class="lab-green">£${labNum(p.cost,1)}m</b></div></div><div class="lab-pc-x" hidden>${p.trend&&(p.trend.why||[]).length?`<div>${p.trend.dir==="up"?"Trending":p.trend.dir==="down"?"Falling":"Neutral"}: ${esc(p.trend.why.join(" · "))}</div>`:""}${p.next?`<div>Next: ${esc(p.next)}</div>`:""}${p.owned!=null?`<div>Owned ${esc(p.owned)}% overall</div>`:""}${more.length?`<div>${esc(more.join(" · "))}</div>`:""}</div></div>`;
}
function labTargetView(D,el,they){
  const H=Object.keys((D.targets||{}).horizons||{}).map(Number).sort((a,b)=>a-b); if(!H.length){el.innerHTML='<div class="card"><p class="note">No target data yet.</p></div>';return;}
  let hi=0, fid="overview";
  const g0=(D.deadline||{}).next_gw||1;
  const paint=()=>{
    const n=H[hi], f=LAB_FILTERS.find(x=>x.id===fid);
    const pool=labPool(D,n).filter(f.pick).sort(f.sort).slice(0,20);
    const label=n===1?`GW ${g0}`:`GW ${g0}–${g0+n-1}`;
    el.innerHTML=`<div class="lab-gw"><button data-d="-1" ${hi===0?"disabled":""} aria-label="Shorter horizon">${LAB_SVG.left}</button><div><b><span class="lab-blue">${LAB_SVG.cal}</span>${label}</b><span>Next ${n} gameweek${n>1?"s":""} · 2026/27 season</span></div><button data-d="1" ${hi===H.length-1?"disabled":""} aria-label="Longer horizon">${LAB_SVG.right}</button></div><div class="lab-filters">${LAB_FILTERS.map(x=>`<button aria-pressed="${x.id===fid}" class="${x.id===fid?"on":""}" data-f="${x.id}">${x.label}</button>`).join("")}</div><p class="note lab-fnote">${esc(f.note)} Players ${they?"Bacalhau owns":"you own"} and injured players are left out.</p><div class="lab-grid${pool.some(p=>f.head(p,n)[1])?"":" nohead"}">${pool.map((p,i)=>labCard(p,f,n,i)).join("")||'<p class="note">No players for this filter.</p>'}</div><div class="lab-end"><span>–</span> End of targets</div>`;
  };
  el.addEventListener("click",e=>{
    const b=e.target.closest("button"); if(!b) return;
    if(b.dataset.d){hi=Math.max(0,Math.min(H.length-1,hi+Number(b.dataset.d))); paint();}
    else if(b.dataset.f){fid=b.dataset.f; paint();}
    else if(b.classList.contains("lab-dots")){const x=b.closest(".lab-pc").querySelector(".lab-pc-x"); x.hidden=!x.hidden; b.classList.toggle("on",!x.hidden); b.setAttribute("aria-expanded",String(!x.hidden));}
  });
  paint();
}
// ---------------------------------------------------------------- PLAN: pitch view
// FPL team codes (shirt images); data.js carries team_codes from refresh.py, this is the fallback
const LAB_TCODE={ARS:3,AVL:7,BOU:91,BRE:94,BHA:36,CHE:8,COV:9,CRY:31,EVE:11,FUL:54,HUL:88,IPS:40,LEE:2,LIV:14,MCI:43,MUN:1,NEW:4,NFO:17,TOT:6,SUN:56,BUR:90,WHU:21,WOL:39,LEI:13,SOU:20};
const LAB_KIT={ARS:"#db0007",AVL:"#7b003a",BOU:"#d71920",BRE:"#e30613",BHA:"#0057b8",CHE:"#034694",COV:"#5ab4e5",CRY:"#1b458f",EVE:"#003399",FUL:"#f2f2f2",HUL:"#f5a12d",IPS:"#0044a9",LEE:"#f2f2f2",LIV:"#c8102e",MCI:"#6cabdd",MUN:"#da291c",NEW:"#241f20",NFO:"#dd0000",TOT:"#f2f2f2",SUN:"#eb172b",BUR:"#6c1d45",WHU:"#7a263a",WOL:"#fdb913",LEI:"#003090",SOU:"#d71920"};
function labFix(s){ // "A NFO" -> "NFO (A)"; "H EVE, A ARS" -> "EVE (H), ARS (A)"
  s=String(s||"").trim(); if(!s) return "–";
  return s.split(/\s*[,+&]\s*/).map(x=>{const m=x.match(/^([HA])\s+(\w+)$/); return m?`${m[2]} (${m[1]})`:x;}).join(", ");
}
function labAvail(D,p){
  const name=p.name, a=((D.plan||{}).availability||{})[name]; if(a&&!(a.id!=null&&p.id!=null&&a.id!==p.id)) return a;
  const w=(((D.injury_watch||{}).rows)||[]).find(r=>labSame(r,p)); if(w) return {status:w.status,chance:w.chance,news:w.label};
  return null;
}
// best legal XI (same rule as ai_team.pick_xi): 1 GK, 3 DEF / 2 MID / 1 FWD minimum, then best xP up to 5/5/3
function labPickXI(players){
  const MIN={DEF:3,MID:2,FWD:1}, MAX={DEF:5,MID:5,FWD:3};
  const by=p=>players.filter(x=>x.pos===p).sort((a,b)=>b.xp-a.xp);
  const xi=[by("GKP")[0]].filter(Boolean), cnt={DEF:0,MID:0,FWD:0};
  for(const p of ["DEF","MID","FWD"]) by(p).slice(0,MIN[p]).forEach(x=>{xi.push(x);cnt[p]++;});
  players.filter(x=>x.pos!=="GKP"&&!xi.includes(x)).sort((a,b)=>b.xp-a.xp).forEach(x=>{if(xi.length<11&&cnt[x.pos]<MAX[x.pos]){xi.push(x);cnt[x.pos]++;}});
  const bench=by("GKP").slice(1).concat(players.filter(x=>x.pos!=="GKP"&&!xi.includes(x)).sort((a,b)=>b.xp-a.xp));
  return {xi,bench};
}
function labSquads(D){
  const P=D.plan||{}, PL=D.planner||{}, xp0=PL.xp0||{}, s0=(PL.steps||[])[0]||{};
  const gw=(D.deadline||{}).next_gw||P.next_gw;
  const strip=n=>String(n||"").replace(/\s*\((?:C|VC)\)$/,"");
  const ids=P.squad_ids||[], idOk=ids.length===(P.rows||[]).length;
  const cur=(P.rows||[]).map((r,i)=>({id:idOk?ids[i]:undefined,name:r[1],pos:r[0],club:r[2],fix:labFix(r[3]),xp:Number(xp0[r[1]]??0)}));
  const lx=(P.xis||{})["gw"+gw]||{};
  // CURRENT: the squad as it stands, lineup and armband as the Plan tab shows them
  const used=new Set(), take=n=>{ const p=cur.find(x=>x.name===n&&!used.has(x)); if(p) used.add(p); return p; };
  let current=null;
  if((lx.xi||[]).length===11){
    const got=lx.xi.map(n=>take(strip(n))), at=re=>got[lx.xi.findIndex(n=>re.test(n))];
    current={xi:got.filter(Boolean),bench:(lx.bench||[]).map(take).filter(Boolean),cap:at(/\(C\)$/),vc:at(/\(VC\)$/)};
  } else { const k=labPickXI(cur); const r=k.xi.slice().sort((a,b)=>b.xp-a.xp); current={...k,cap:r[0],vc:r[1]}; }
  // RECOMMENDED: the planner's moves for this GW applied, XI and bench re-picked on expected points
  const moves=s0.moves||[], isOut=p=>moves.some(m=>labSame(p,{name:m.out,club:m.out_club,id:m.out_id}));
  const rec=cur.filter(p=>!isOut(p)).concat(moves.map(m=>({id:m.in_id,name:m.in,pos:m.pos||(D.pos_by_name||{})[m.in],club:m.in_club,fix:m.fix_in||"–",xp:Number((m.xp_in||[])[0]??0),inn:true})));
  let recommended=null;
  if(rec.length===15){
    const k=labPickXI(rec); const r=k.xi.slice().sort((a,b)=>b.xp-a.xp);
    const cap=(s0.captain&&k.xi.find(p=>p.name===s0.captain))||r[0];
    const vc=(current.vc&&k.xi.find(p=>p!==cap&&labSame(p,current.vc)))||r.find(p=>p!==cap);
    recommended={...k,cap,vc,moves,hits:s0.hits||0};
  }
  // AI: the AI team's own plan for the same gameweek (ai_team.plan), shown the same way
  let ai=null; const AP=(D.ai_team||{}).plan;
  if(AP&&AP.gw===gw&&(AP.xi||[]).length===11){
    const sq={}; (AP.squad||[]).forEach(p=>{sq[p.id]=p;});
    const ins=new Set((AP.transfers||[]).map(t=>t.in_id??t.in));
    const mk=id=>{const p=sq[id]; return p?{id:p.id,name:p.name,pos:p.pos,club:p.club,fix:labFix(p.fixture),xp:Number(p.xp||0),inn:ins.has(p.id)||ins.has(p.name)}:null;};
    const xi=AP.xi.map(mk).filter(Boolean), bench=(AP.bench||[]).map(mk).filter(Boolean);
    if(xi.length===11) ai={xi,bench,cap:sq[AP.captain],vc:sq[AP.vice],moves:(AP.transfers||[]).map(t=>({out:t.out,in:t.in})),hits:AP.hits||0,locked:!!AP.locked};
  }
  return {gw,current,recommended,ai};
}
function labShirt(D,p){
  const code=((D.team_codes||{})[p.club])??LAB_TCODE[p.club];
  const kit=LAB_KIT[p.club]||"#64748b";
  const img=code!=null?`<img src="https://fantasy.premierleague.com/dist/img/shirts/standard/shirt_${code}${p.pos==="GKP"?"_1":""}-110.webp" alt="" loading="lazy" onerror="this.parentNode.classList.add('noimg');this.remove()">`:"";
  return `<span class="lab-shirt${img?"":" noimg"}" style="--kit:${kit}">${img}</span>`;
}
// Short-rest badge on pitch cards: days between the club's previous match and its first match of the pitch gameweek (<= 3 = "≤3d").
// Source: data.rest_days cell for that GW (full rest days + 1), else data.team_recovery when it is for the same GW. Fail-quiet.
const LAB_SHORT_REST=3;
function labRestMap(D){
  if(D.__restMap) return D.__restMap;
  const m={}; D.__restMap=m;
  try{
    const gw=(D.deadline||{}).next_gw||(D.plan||{}).next_gw;
    const RD=D.rest_days||{};
    for(const c of (RD.clubs||[])){ const cell=(c.cells||[]).find(x=>x.gw===gw); if(cell&&!cell.blank&&cell.rest!=null) m[c.club]={d:Number(cell.rest)+1,prev:cell.prev,opp:cell.opp}; }
    const TR=D.team_recovery||{};
    if(TR.target_gw===gw) for(const [k,v] of Object.entries(TR.teams||{})) if(!m[k]&&v&&v.rest_days!=null) m[k]={d:Number(v.rest_days),prev:(v.last_match||{}).competition,opp:(v.next_match||{}).opponent};
  }catch(e){}
  return m;
}
function labRestBadge(D,p){
  const r=labRestMap(D)[p.club]; if(!r||!(r.d<=LAB_SHORT_REST)) return "";
  return `<i class="lab-sr" title="${esc(`Short rest: ${r.d} days after ${r.prev||"his last match"}`)}">≤${LAB_SHORT_REST}d</i>`;
}
function labPCard(D,p,team,star,label){
  const a=labAvail(D,p);
  const ch=a&&a.chance!=null?Number(a.chance):null;
  const out=a&&(ch===0||/^[isun]$/.test(a.status||"")||/^(out|inj|sus|left)/i.test(a.status||""));
  const doubt=a&&!out&&(a.status==="d"||/doubt/i.test(a.status||"")||(ch!=null&&ch<100));
  const cls=out?" out":doubt?" doubt":"";
  const tip=[p.name,p.club,p.fix,"xP "+labNum(p.xp,1),a&&a.news?a.news:(a&&ch!=null?ch+"% chance":"")].filter(Boolean).join(" · ");
  const bl=[labSame(p,team.cap)?'<i class="b c">C</i>':labSame(p,team.vc)?'<i class="b v">V</i>':"",p.inn?'<i class="b in">IN</i>':""].join("");
  const br=[out?`<i class="b warn out" title="${esc(a.news||"Out")}">✕</i>`:doubt?`<i class="b warn" title="${esc(a.news||"Doubtful")}">⚠</i>`:"",star?'<i class="b star" title="Top-3 expected points in the XI">★</i>':""].join("");
  return `<div class="lab-pk${cls}" title="${esc(tip)}">${label?`<span class="lab-pl">${esc(label)}</span>`:""}<span class="lab-bl">${bl}</span><span class="lab-br">${br}</span>${labShirt(D,p)}${labRestBadge(D,p)}<span class="lab-pn${p.name.length>10?" long":""}">${esc(p.name)}</span><span class="lab-pf">${esc(p.fix||"–")}${ch!=null&&ch<100?` · ${ch}%`:""}</span></div>`;
}
function labPitchHtml(D,team,they){
  if(!team) return `<p class="note">No lineup yet.</p>`;
  const top3=new Set(team.xi.slice().sort((a,b)=>b.xp-a.xp).slice(0,3));
  const rows=["GKP","DEF","MID","FWD"].map(pos=>`<div class="lab-prow">${team.xi.filter(p=>p.pos===pos).sort((a,b)=>b.xp-a.xp).map(p=>labPCard(D,p,team,top3.has(p))).join("")}</div>`).join("");
  const bench=team.bench.map(p=>labPCard(D,p,team,false,p.pos)).join("");
  return `<div class="lab-pitch"><div class="lab-lines"><i class="box"></i><i class="six"></i><i class="half"></i><i class="circ"></i></div>${rows}</div><div class="lab-bench">${bench}</div>${team.hits?`<p class="note lab-pnote">These moves cost a <span class="neg">−${4*team.hits}</span> hit.</p>`:""}`;
}
function labPitch(D,they,KEY){
  const S=labSquads(D); if(!S.current) return "";
  const MODES=[["cur","Current",S.current],["rec","Recommended",S.recommended],["ai","AI",S.ai]].filter(m=>m[2]);
  const k=KEY+":pitch"; let mode=(()=>{try{return localStorage.getItem(k)}catch(e){return null}})()||"rec";
  if(!MODES.some(m=>m[0]===mode)) mode=MODES[0][0];
  const mv=t=>(t.moves||[]).map(x=>esc(x.out)+" → "+esc(x.in)).join(", ")||"none";
  const sub=m=>m==="rec"?`${they?"Their":"Your"} squad after the planned move${(S.recommended.moves||[]).length===1?"":"s"} (${mv(S.recommended)}), XI, bench and armband by expected points.`
    :m==="ai"?`The AI team's own plan (${mv(S.ai)}) ${S.ai.locked?"- locked.":"- can still change until it locks."}`
    :`${they?"Their":"Your"} squad as it stands now, with the Plan lineup and armband.`;
  const teamOf=m=>m==="rec"?S.recommended:m==="ai"?S.ai:S.current;
  const legend=`<p class="note lab-legend"><i class="b c">C</i> captain <i class="b v">V</i> vice <i class="b in">IN</i> planned transfer in <i class="b star">★</i> top-3 xP <i class="b warn">⚠</i> doubtful <i class="b warn out">✕</i> out <i class="lab-sr">≤3d</i> short rest</p>`;
  const html=`<div class="lab-pitchcard card" id="labPitch"><div class="lab-ph"><h2>GW${S.gw} TEAM</h2>${MODES.length>1?`<div class="lab-seg" role="group" aria-label="Team view">${MODES.map(m=>`<button data-pm="${m[0]}">${m[1]}</button>`).join("")}</div>`:""}</div><p class="note lab-psub"></p><div class="lab-pbody"></div>${legend}</div>`;
  setTimeout(()=>{
    const el=document.getElementById("labPitch"); if(!el) return;
    const paint=()=>{ el.querySelector(".lab-psub").innerHTML=sub(mode); el.querySelector(".lab-pbody").innerHTML=labSafe("Team",()=>labPitchHtml(D,teamOf(mode),they));
      el.querySelectorAll("[data-pm]").forEach(b=>{b.classList.toggle("on",b.dataset.pm===mode);b.setAttribute("aria-pressed",b.dataset.pm===mode);}); };
    el.addEventListener("click",e=>{const b=e.target.closest("[data-pm]"); if(!b) return; mode=b.dataset.pm; try{localStorage.setItem(k,mode)}catch(_){} paint();});
    paint();
  },0);
  return html;
}
// ---------------------------------------------------------------- Decision log (rec_log.py)
function labSigned(n){n=Number(n)||0; return n>0?"+"+n:n<0?"−"+(-n):"0";}
function labVerdict(s,they){ if(!s) return ""; const d=s.diff; const who=they?"They":"You";
  return d>0?`<span class="lab-v you">${who} +${d}</span>`:d<0?`<span class="lab-v model">Model +${-d}</span>`:`<span class="lab-v same">Same</span>`; }
const LAB_CHIPN={wildcard:"Wildcard",freehit:"Free Hit",bboost:"Bench Boost","3xc":"Triple Captain",manager:"Assistant Manager"};
function labDecLast(D,they){
  const L=D.decision_log||{}; const r=(L.rows||[]).find(x=>x.status==="scored"); if(!r) return "";
  const s=r.score, ok=s.diff>=0;
  return `<button class="lab-last" data-declog="gw${r.gw}"><span>Last GW${r.gw}: <b>${they?"They":"You"} ${s.you}</b> vs <b>Model ${s.model}</b> ${ok?'<i class="ok">✓</i>':'<i class="bad">✗</i>'}</span><span class="note">Decision log ›</span></button>`;
}
// Decision log: the recommended lineup for a gameweek (XI by position with xP and, once scored, points; bench in auto-sub order)
function labLineup(r,they,title){
  const L=r.lineup; if(!L||!(L.xi||[]).length) return "";
  const yl=they?"their":"your", chip=(p,bench)=>{
    const c=!bench&&p.name===L.captain, v=!bench&&p.name===L.vice, pts=p.pts!=null?p.pts*(p.mult||1):null;
    const flag=p.you==="bench"?`${yl} bench`:p.you==="no"?`not in ${yl} squad`:"";
    const tip=`${p.name}${p.xp!=null?" · "+Number(p.xp).toFixed(1)+" xP":""}${pts!=null?" · "+p.pts+" pts"+(p.mult>1?" ×"+p.mult:""):""}${p.off?" · went off, auto-subbed":""}${flag?" · "+flag:""}`;
    return `<div class="lab-lc${flag?" diff":""}${p.off?" off":""}" title="${esc(tip)}"><span class="n">${c?'<i class="b c">C</i>':v?'<i class="b v">V</i>':""}${esc(p.name)}</span><small>${p.xp!=null?Number(p.xp).toFixed(1)+" xP":""}${pts!=null?`${p.xp!=null?" · ":""}<b>${pts}</b>`:""}</small>${flag?`<em>${esc(flag)}</em>`:""}</div>`;};
  const rows=["GKP","DEF","MID","FWD"].map(pos=>{const l=L.xi.filter(p=>p.pos===pos); return l.length?`<div class="lab-lrow">${l.map(p=>chip(p,false)).join("")}</div>`:"";}).join("");
  const bench=(L.bench||[]).length?`<p class="note">Bench, in auto-sub order</p><div class="lab-lrow">${L.bench.map(p=>chip(p,true)).join("")}</div>`:"";
  const sc=(L.xi.some(p=>p.pts!=null))?"xP, then points once the gameweek is scored (captain doubled)":"expected points (xP) when it was saved";
  const hasMine=L.xi.some(p=>p.you);
  return `<div class="lab-dsec"><h4>${esc(title||"Recommended lineup")} <span>${esc(L.formation||"")}</span></h4>${rows}${bench}<p class="note" data-keep>${sc}.${hasMine?` Outlined = ${yl} team did not start him (on ${yl} bench or not owned).`:""}</p></div>`;
}
// Pending Decision-log row: the model's frozen lineup (players you do not start outlined) and, below it, your own lineup after your logged moves
function labLoggedLineups(r,they){
  const V=(window.FPL_DATA||{}).logged_transfers, L=r.lineup;
  if(!V||V.gw!==r.gw||!V.lineup||!(V.moves||[]).length) return labLineup(r,they);
  const mx=new Set((V.lineup.xi||[]).map(p=>p.name)), mb=new Set((V.lineup.bench||[]).map(p=>p.name));
  const tag=p=>({...p,you:mx.has(p.name)?"xi":mb.has(p.name)?"bench":"no"});
  const rec=L?labLineup({...r,lineup:{...L,xi:(L.xi||[]).map(tag),bench:(L.bench||[]).map(tag)}},they):"";
  const Y=they?"Their":"Your", cmp=(V.model_xp!=null)?`<p class="note" data-keep>${Y} logged squad ${Number(V.xp).toFixed(1)} xP · model ${Number(V.model_xp).toFixed(1)} xP (${sign(V.diff_vs_model)})${V.hit_cost?`, after a −${V.hit_cost} hit`:""}.</p>`:"";
  return rec+labLineup({lineup:V.lineup},they,`${Y} lineup after ${they?"their":"your"} logged moves`)+cmp;
}
function labYouLogged(r,they){
  const V=(window.FPL_DATA||{}).logged_transfers; if(!V||V.gw!==r.gw||!(V.moves||[]).length) return "";
  return `<li><span>${they?"They":"You"} logged</span><b>${V.moves.map(m=>esc(m.out)+" → "+esc(m.in)).join(", ")}${V.hit_cost?` <span class="neg">−${V.hit_cost}</span>`:""}</b></li>`;
}
function labDecRow(r,they){
  const Y=they?"They":"You", y=they?"their":"your";
  const mv=t=>(t||[]).length?(t||[]).map(m=>`${esc(m.out)} → ${esc(m.in)}`).join(", "):"Roll";
  const meta=`<p class="note">Saved ${esc(r.saved_at_et||"?")}${r.code_sha?` · code ${esc(String(r.code_sha).slice(0,7))}`:""}${r.backfilled?` · <b>backfilled</b>: ${esc(r.backfill_note||"")}`:""}</p>`;
  if(r.status!=="scored"){
    const body=`<ul class="lab-dl"><li><span>Model transfers</span><b>${mv(r.transfers)}${r.hit_cost?` <span class="neg">−${r.hit_cost}</span>`:""}</b></li><li><span>Model captain / vice</span><b>${esc(r.captain_name||"–")} / ${esc(r.vice_name||"–")}</b></li>${r.xp!=null?`<li><span>Model xP (XI, captain doubled, net of hits)</span><b>${labNum(r.xp,1)}</b></li>`:""}<li><span>Chip</span><b>${r.chip?esc(LAB_CHIPN[r.chip]||r.chip):"None planned"}</b></li>${labYouLogged(r,they)}</ul>${labLoggedLineups(r,they)}${meta}`;
    return `<details class="lab-drow pending" id="declog-gw${r.gw}"><summary><span class="lab-dgw">GW${r.gw}</span><span class="lab-dmain"><b>${r.status==="frozen"?"Recommendation frozen at the deadline":"Recommendation saved"}</b><span class="note">scored after GW finishes · C ${esc(r.captain_name||"–")} · ${mv(r.transfers)}</span></span><i>${LAB_SVG.chev}</i></summary>${body}</details>`;
  }
  const s=r.score, C=s.captain||{}, T=s.transfers||{}, Ln=s.lineup||{};
  const tl=(arr,hits)=>((arr||[]).length?(arr||[]).map(t=>`<li><span>${esc(t.out)} (${t.out_pts}) → ${esc(t.in)} (${t.in_pts})</span><b class="${t.net>0?"pos":t.net<0?"neg":""}">${labSigned(t.net)}</b></li>`).join(""):`<li><span class="note">No transfers</span><b>0</b></li>`)+(hits?`<li><span>Hits</span><b class="neg">−${hits}</b></li>`:"");
  const subs=a=>(a||[]).length?(a||[]).map(x=>`${esc(x.out)}→${esc(x.in)}`).join(", "):"none";
  const chipY=(s.chip||{}).you;
  const body=`<div class="lab-dsec"><h4>Captain <span>${labSigned(C.diff)}</span></h4><ul class="lab-dl"><li><span>${Y}: ${esc(C.you||"–")} ${C.you_pts}×${C.you_mult}</span><b>${C.you_pts*C.you_mult}</b></li><li><span>Model: ${esc(C.model||"–")} ${C.model_pts}×${C.model_mult}</span><b>${C.model_pts*C.model_mult}</b></li></ul></div>
<div class="lab-dsec"><h4>Transfers <span>${labSigned(T.diff)}</span></h4><p class="note">${Y} (in − out this GW, net of hits: ${labSigned(T.you_net)})${chipY&&/wildcard|freehit/.test(chipY)?` · ${esc(LAB_CHIPN[chipY])} week: net change from the previous squad`:""}</p><ul class="lab-dl">${tl(T.you,T.you_hits)}</ul><p class="note">Model (net ${labSigned(T.model_net)})</p><ul class="lab-dl">${tl(T.model,T.model_hits)}</ul></div>
<div class="lab-dsec"><h4>Lineup, bench &amp; chips <span>${labSigned(Ln.diff)}</span></h4><p class="note">The rest of the gap: XI and bench picks, autosubs${chipY?`, ${y} ${esc(LAB_CHIPN[chipY]||chipY)}`:""}. Bench points: ${Y.toLowerCase()} ${Ln.you_bench_pts} · model ${Ln.model_bench_pts}. Model autosubs: ${subs(Ln.model_autosubs)}.</p></div>${labLineup(r,they)}${meta}`;
  return `<details class="lab-drow" id="declog-gw${r.gw}"><summary><span class="lab-dgw">GW${r.gw}</span><span class="lab-dmain"><span class="lab-dsc">${Y} <b>${s.you}</b> · Model <b>${s.model}</b> ${labVerdict(s,they)}${r.backfilled?' <span class="lab-pill used">backfilled</span>':""}</span><span class="note">C ${esc(C.you||"–")} / ${esc(C.model||"–")} · T ${(T.you||[]).length?(T.you.length>2?T.you.length+" moves":mv(T.you)):"roll"}${chipY?" ("+esc(LAB_CHIPN[chipY]||chipY)+")":""} / ${mv(T.model)}</span></span><i>${LAB_SVG.chev}</i></summary>${body}</details>`;
}
// More > Plan > Log: every recommended transfer, and what following it would have scored against what was actually done
function labTransferLog(D,they){
  const rows=((D.decision_log||{}).rows||[]), Y=they?"They":"You", y=they?"they":"you";
  if(!rows.length) return `<p class="note" data-keep>No recommendations saved yet. The next refresh before a deadline saves one.</p>`;
  const sgn=n=>(n>0?"+":"")+n, cl=n=>n>0?"pos":n<0?"neg":"";
  const mv=m=>`<li>${esc(m.out)} → ${esc(m.in)} <b class="${cl(m.net)}">${sgn(m.net)}</b> <small>${m.out_pts} → ${m.in_pts} pts</small></li>`;
  const plain=m=>`<li>${esc(m.out)} → ${esc(m.in)}</li>`;
  let rec=0, you=0, rw=0, yw=0, lv=0, n=0;
  const cards=rows.map(r=>{
    const T=r.score&&r.score.transfers;
    const recL=(r.transfers||[]).length?null:`<li class="note">No transfer recommended</li>`;
    if(!T){
      return `<div class="lab-tl"><div class="lab-tlh"><b>GW${r.gw}</b><span class="note">${r.status==="frozen"?"waiting for the gameweek to finish":"saved before the deadline"}</span></div><div class="lab-tlc"><div><h5>Recommended</h5><ul>${recL||(r.transfers||[]).map(plain).join("")}</ul>${r.hit_cost?`<p class="note">hit −${r.hit_cost}</p>`:""}</div><div><h5>${Y} did</h5><p class="note">shown once the gameweek is settled</p></div></div></div>`;
    }
    const df=T.model_net-T.you_net, chipWk=["wildcard","freehit"].includes((r.score.chip||{}).you);
    if(!chipWk){ n++; rec+=T.model_net; you+=T.you_net; if(df>0) rw++; else if(df<0) yw++; else lv++; }
    const verdict=chipWk?`${r.score.chip.you==="wildcard"?"Wildcard":"Free Hit"} week · not counted`:df>0?`Recommended was better by ${df}`:df<0?`${Y} did better by ${-df}`:"Level";
    return `<div class="lab-tl"><div class="lab-tlh"><b>GW${r.gw}</b><span class="${chipWk?"":cl(df)}">${verdict}</span></div><div class="lab-tlc">
      <div><h5>Recommended</h5><ul>${(T.model||[]).map(mv).join("")||recL||'<li class="note">No transfer</li>'}</ul><p class="lab-tln">Net <b class="${cl(T.model_net)}">${sgn(T.model_net)}</b>${T.model_hits?` <small>after −${T.model_hits} hit</small>`:""}</p></div>
      <div><h5>${Y} did</h5><ul>${(T.you||[]).map(mv).join("")||'<li class="note">No transfer</li>'}</ul><p class="lab-tln">Net <b class="${cl(T.you_net)}">${sgn(T.you_net)}</b>${T.you_hits?` <small>after −${T.you_hits} hit</small>`:""}</p></div></div>${r.backfilled?`<p class="note">Rebuilt from an earlier snapshot: the recommendation is that day's Plan transfer, if there was one.</p>`:""}</div>`;
  }).join("");
  const top=n?`<div class="lab-tlt"><div><span class="note">Followed every recommendation</span><b class="${cl(rec)}">${sgn(rec)}</b></div><div><span class="note">What ${y} did</span><b class="${cl(you)}">${sgn(you)}</b></div><div><span class="note">Difference</span><b class="${cl(rec-you)}">${sgn(rec-you)}</b></div></div><p class="note" data-keep>Over ${n} settled gameweek${n===1?"":"s"}: the recommendation did better in ${rw}, ${y} in ${yw}${lv?`, level in ${lv}`:""}. Each figure is the points scored that gameweek by the players brought in, minus the players taken out, after any hit.</p>`:`<p class="note" data-keep>Nothing settled yet: each recommendation is scored once its gameweek is finished.</p>`;
  return top+cards;
}
function labDecLog(D,they){
  const L=D.decision_log||{}, rows=L.rows||[], t=L.totals||{}; const Y=they?"They":"You";
  if(!rows.length) return `<p class="note">No recommendations saved yet. The next refresh before a deadline saves one.</p>`;
  const dc=t.decisions||{}; const dl=k=>{const x=dc[k]||{};return `<li><span>${k[0].toUpperCase()+k.slice(1)}</span><b>${x.you||0} / ${x.model||0} / ${x.same||0}</b></li>`;};
  const top0=t.gws?`<div class="lab-dtot"><div><span class="note">Season · ${t.gws} GW${t.gws===1?"":"s"} scored</span><b>${Y} ${t.you} · Model ${t.model}</b>${labVerdict({diff:t.diff},they)}</div><p class="note">Gameweeks won: ${Y.toLowerCase()} ${t.you_wins} · model ${t.model_wins} · same ${t.same}</p><ul class="lab-dl"><li><span class="note">Decisions won (${Y.toLowerCase()} / model / same)</span><b></b></li>${dl("captain")}${dl("transfers")}${dl("lineup")}</ul></div>`:"";
  const ex=t.excluded||{}, nz=t.noise||{}, all=t.all||{}, Yl=Y.toLowerCase();
  const exParts=[ex.backfilled?`${ex.backfilled} rebuilt afterwards from old snapshots`:"",ex.chip?`${ex.chip} chip week${ex.chip===1?"":"s"}`:"",ex.known_issue?`${ex.known_issue} saved on code with a known fault`:""].filter(Boolean);
  const fair=`<p class="note" data-keep>Counted: ${t.gws||0} of ${all.gws||0} settled weeks${exParts.length?` (left out: ${exParts.join(", ")})`:""}. For reference, all ${all.gws||0} settled weeks: ${Yl} ${all.you??0} · model ${all.model??0}.</p>`;
  const verdictNoise=!nz.enough?`Only ${nz.n||0} of ${nz.needed||8} like-for-like weeks so far: too few to say who decides better, because a single week's gap is mostly luck.`:(Math.abs(nz.mean)>2*(nz.se||1e9)?`Average gap ${labSigned(nz.mean)} a week (± ${nz.se}): ${nz.mean>0?Yl+" ahead":"the model ahead"}, beyond normal noise.`:`Average gap ${labSigned(nz.mean)} a week (± ${nz.se}): no clear difference yet.`);
  const D2=t.disagree||{}, dn=k=>{const x=D2[k]||{};return x.n?`<li><span>${k[0].toUpperCase()+k.slice(1)}</span><b>${x.n} · ${Yl} ${x.you} / model ${x.model}${x.avg!=null?` · avg ${labSigned(x.avg)}`:""}</b></li>`:""};
  const dis=Object.values(D2).some(x=>x.n)?`<h3 class="lab-ph3">When we disagreed</h3><ul class="lab-dl">${dn("captain")}${dn("transfers")}${dn("lineup")}</ul><p class="note" data-keep>Times ${Yl} and the model chose differently, and who won each (average points, positive = ${Yl}). Counted weeks only.</p>`:"";
  const top=top0+fair+`<p class="note" data-keep><b>${esc(verdictNoise)}</b></p>`+dis;
  return `${top}<p class="note">Each gameweek the lab saves its final pre-deadline recommendation (the Plan tab's transfers, XI, bench, captain), freezes it at the deadline and scores it once FPL finishes the gameweek: the recommended 15 with FPL autosub and captain rules, minus its hits, against ${they?"their":"your"} real points net of hits.</p>${rows.map(r=>labDecRow(r,they)).join("")}`;
}
// ---- Decision log page: three pill tabs (Weeks = the existing view, Form, Fixtures = hindsight rule tests from D.rule_tests)
const LAB_RULES={
  form:{label:"Form",val:"form",unit:"form",rule:"Rule: start the best-form players of the squad and captain the best-form one (FPL form = points per game over the previous 30 days, as it stood at each deadline)."},
  fixtures:{label:"Fixtures",val:"fixtures",unit:"ease",rule:"Rule: start the players with the easiest fixtures and captain the one with the easiest run (ease = 6 minus difficulty per fixture, a double counts twice, a blank gameweek is 0)."}};
function labRn(x,d){ if(x==null||isNaN(x)) return "–"; const s=Number(x).toFixed(d==null?1:d); return s.replace(/\.0+$/,"").replace(/(\.\d)0$/,"$1"); }
function labRs(x){ if(x==null||isNaN(x)) return "–"; const v=Math.round(Number(x)*10)/10; return labSigned(v); }
function labRCls(x){ return x>0?"pos":x<0?"neg":""; }
function labRulePane(D,they,key){
  const R=LAB_RULES[key], Y=they?"They":"You", yl=Y.toLowerCase(), rt=D.rule_tests, sec=rt&&rt[key];
  if(!sec||!Array.isArray(sec.weeks)||!sec.weeks.length||!sec.totals) return `<p class="note" data-keep>Not available yet. This test appears after the next refresh that has settled gameweeks to score.</p>`;
  const t=sec.totals, b=t.both||{}, wk=t.weeks!=null?t.weeks:sec.weeks.length, minw=t.min_weeks||8;
  const parts=[];
  try{
    parts.push(`<p class="note" data-keep>${esc(R.rule)} Scored with ${they?"their":"your"} real squad each week.</p>`);
    parts.push(`<div class="lab-rtot" data-keep><div><span class="note">${Y}</span><b>${labRn(b.you,0)}</b></div><div><span class="note">Rule</span><b>${labRn(b.rule,0)}</b></div><div><span class="note">Difference</span><b class="${labRCls(b.diff)}">${labRs(b.diff)}</b></div></div>`);
    parts.push(`<p class="note" data-keep>Over ${wk} gameweek${wk===1?"":"s"}: the rule did better in ${b.better||0}, ${yl} in ${b.worse||0}${b.same?`, level in ${b.same}`:""}. Rule = rule XI and rule captain.</p>`);
    const small=(lab,x)=>x&&x.n?`<li><span>${lab}</span><b>${Y} ${labRn(x.you,0)} · rule ${labRn(x.rule,0)} · <i class="${labRCls(x.diff)}">${labRs(x.diff)}</i> · ${x.better||0} better / ${x.worse||0} worse (${x.n} wk)</b></li>`:"";
    const sm=small("Bench only",t.bench)+small("Captain only",t.captain);
    if(sm) parts.push(`<ul class="lab-dl lab-rsm" data-keep>${sm}</ul>`);
    const noise=wk<minw?`Only ${wk} of ${minw} weeks so far: too few to say whether the rule beats ${they?"their":"your"} own picks, because a single week's gap is mostly luck.`
      :(b.avg==null||b.se==null?`Not enough spread to measure the noise yet.`
        :(Math.abs(b.avg)<2*b.se?`Average difference ${labRs(b.avg)} a week (± ${labRn(b.se,2)}): within noise, no clear difference.`
          :`Average difference ${labRs(b.avg)} a week (± ${labRn(b.se,2)}): ${b.avg>0?"the rule is ahead":yl+" ahead"}, beyond normal noise.`));
    parts.push(`<p class="note" data-keep><b>${esc(noise)}</b></p>`);
  }catch(e){ parts.push(`<p class="note" data-keep>Could not render the summary.</p>`); }
  try{
    const ws=sec.weeks.slice().sort((p,q)=>(q.gw||0)-(p.gw||0));
    const rows=ws.map(w=>{
      try{
        const diff=w.both==null?null:w.both-w.you, capSame=w.cap_you&&w.cap_rule&&w.cap_you===w.cap_rule;
        const cap=!w.cap_rule&&!w.cap_you?"–":capSame?esc(w.cap_rule):`${esc(w.cap_you||"–")} → ${esc(w.cap_rule||"–")}`;
        const mv=(w.moves||[]).map(m=>`Out: ${esc(m.out)} (${R.unit} ${labRn(m.out_v)}) → In: ${esc(m.in)} (${R.unit} ${labRn(m.in_v)})`).join("<br>")||"No XI swaps";
        const bb=w.chip==="bboost";
        const alt=(lab,v,na)=>`${lab} ${v==null?"–":`${labRn(v,0)} (${labRs(v-w.you)})`}${na?" (not applicable)":""}`;
        const det=`${mv}<br>${w.chip?`Chip: ${esc(LAB_CHIPN[w.chip]||w.chip)}`:"No chip"} · Hits: ${w.hits?"−"+w.hits:"none"}<br>${alt("Bench only:",bb?null:w.bench,bb)} · ${alt("Captain only:",w.captain)}`;
        return `<tr><td class="nm"><b>GW${w.gw}</b> <button type="button" class="lab-inf" data-inf="1" aria-label="Show details" aria-expanded="false">i</button></td><td>${labRn(w.you,0)}</td><td>${labRn(w.both,0)}</td><td><b class="${labRCls(diff)}">${diff==null?"–":labRs(diff)}</b></td><td class="cp">${cap}</td></tr><tr class="lab-det" hidden><td colspan="5">${det}</td></tr>`;
      }catch(_){ return ""; }
    }).join("");
    parts.push(`<table class="lab-lt lab-rtt" data-keep><thead><tr><th>GW</th><th>${Y}</th><th>Rule</th><th>Diff</th><th class="cp">Captain</th></tr></thead><tbody>${rows}</tbody></table>`);
  }catch(e){ parts.push(`<p class="note" data-keep>Could not render the week table.</p>`); }
  const sk=(rt.skipped||[]);
  const skip=sk.length?`<div class="lab-pr" data-keep><span class="n">${sk.length} week${sk.length===1?"":"s"} skipped <button type="button" class="lab-inf" data-inf="1" aria-label="Show details" aria-expanded="false">i</button></span><span class="s" hidden>${sk.map(s=>`GW${s.gw}: ${esc(s.why||"no reason given")}`).join("<br>")}</span></div>`:"";
  const how=key==="form"?`Form is FPL's own form recalculated for each deadline (average points over the previous 30 days).`:`Fixtures use today's difficulty ratings, which can differ slightly from the ratings at the time.`;
  parts.push(`<p class="note" data-keep>A hindsight test on ${they?"their":"your"} own squads, not advice. ${how} Each week is scored with FPL's auto-sub and captain rules; Free Hit and Wildcard weeks use that week's squad. Bench Boost weeks have no bench-only figure.</p>${skip}`);
  return `<div class="lab-rt">${parts.join("")}</div>`;
}
function labDecPage(D,they,sel){
  const tabs=[["weeks","Weeks"],["form","Form"],["fixtures","Fixtures"]];
  if(!tabs.some(t=>t[0]===sel)) sel="weeks";
  const guard=fn=>{ try{ return fn(); }catch(e){ return `<p class="note" data-keep>Could not render this tab.</p>`; } };
  const panes={weeks:guard(()=>labDecLog(D,they)),form:guard(()=>labRulePane(D,they,"form")),fixtures:guard(()=>labRulePane(D,they,"fixtures"))};
  return `<div class="lab-stabs" data-keep>${tabs.map(([k,l])=>`<button type="button" data-dltab="${k}" aria-pressed="${k===sel}" class="${k===sel?"on":""}">${l}</button>`).join("")}</div>`+tabs.map(([k])=>`<div class="lab-spane" data-dlpane="${k}"${k===sel?"":" hidden"}>${panes[k]}</div>`).join("");
}
function labDecWire(body){
  body.addEventListener("click",e=>{ const b=e.target.closest("button[data-dltab]"); if(!b) return; e.stopPropagation();
    const k=b.dataset.dltab; try{sessionStorage.setItem("lab:declog",k);}catch(_){}
    body.querySelectorAll("button[data-dltab]").forEach(x=>{x.classList.toggle("on",x===b); x.setAttribute("aria-pressed",String(x===b));});
    body.querySelectorAll("[data-dlpane]").forEach(p=>{p.hidden=p.dataset.dlpane!==k;}); });
}
// ---- Log my transfers (Plan tab): FPL hides next gameweek's squad until the deadline, so you tell the program what you did.
// Pick who you sold and who replaced them; "Save" opens a pre-filled GitHub issue that log-transfers.yml validates and stores.
const LAB_REPO="s-chuch/fpl-lab";
function labLoggedCard(D,they){
  const V=D.logged_transfers; if(!V||!V.moves||!V.moves.length) return "";
  const Y=they?"Their":"Your", sg=sign;
  const mv=V.moves.map(m=>`<li><span>${esc(m.out)} <small>${Number(m.out_xp).toFixed(1)}</small> → ${esc(m.in)} <em>${esc(m.in_club)}</em> <small>${Number(m.in_xp).toFixed(1)} xP · £${Number(m.in_cost).toFixed(1)}m</small></span><b class="${m.in_xp-m.out_xp>=0?"pos":"neg"}">${sg(+(m.in_xp-m.out_xp).toFixed(1))}</b></li>`).join("");
  const cmp=V.model_xp!=null?`<p class="note" data-keep>Model recommended: ${esc((V.model_moves||[]).join(", ")||"roll")} · ${Number(V.model_xp).toFixed(1)} xP. ${Y} logged squad: ${Number(V.xp).toFixed(1)} xP (<b class="${V.diff_vs_model>=0?"pos":"neg"}">${sg(V.diff_vs_model)}</b>)${V.hit_cost?`, after a −${V.hit_cost} hit`:""}. Without the moves: ${Number(V.xp_if_no_moves).toFixed(1)}.</p>`:`<p class="note" data-keep>${Y} logged squad: ${Number(V.xp).toFixed(1)} xP${V.hit_cost?` after a −${V.hit_cost} hit`:""}; without the moves ${Number(V.xp_if_no_moves).toFixed(1)}.</p>`;
  const fl=(V.flags||[]).length?`<p class="note" data-keep>⚠ ${V.flags.map(esc).join(" · ")}</p>`:"";
  return `<div class="card lab-logged"><h2>${Y} logged moves · GW${V.gw}</h2><ul class="lab-dl">${mv}</ul>${cmp}${fl}${labLineup({lineup:V.lineup},they,"Lineup after the moves")}<p class="note" data-keep>Lineup, bench and captain for the squad after ${they?"their":"your"} moves, on the same expected points as everything else. The real picks replace this after the deadline.</p></div>`;
}
function labLogForm(D,they,team){
  const rows=((D.plan||{}).rows)||[], ids=((D.plan||{}).squad_ids)||[], gw=(D.deadline||{}).next_gw;
  if(!rows.length||rows.length!==ids.length||!gw) return `<p class="note" data-keep>The squad is not loaded yet.</p>`;
  const ft=Number((D.planner||{}).ft??((D.plan||{}).transfer||{}).ft_available??1);
  const pool=(((D.targets||{}).pool||{})["1"])||[];
  const mine=new Set(rows.map(r=>r[1]));
  return `<div id="labLogForm" data-gw="${gw}" data-team="${esc(team)}" data-ft="${ft}"><p class="note" data-keep>Made transfers in FPL? Tap who ${they?"they":"you"} sold, then who ${they?"they":"you"} bought. ${they?"They have":"You have"} ${ft} free transfer${ft===1?"":"s"}.</p>
    <h4 class="lab-ph4">Sold</h4><div class="lab-lrow lab-lsel">${rows.map((r,i)=>`<button type="button" class="lab-lp" aria-pressed="false" data-sell="${i}">${esc(r[1])}<small>${esc(r[0])}</small></button>`).join("")}</div>
    <div id="labLogBuys"></div><div id="labLogOut"></div></div>`;
}
function labLogWire(root,D,they,team){
  const f=root.querySelector("#labLogForm"); if(!f) return;
  const mineP=labMine(D), rows=D.plan.rows, ids=D.plan.squad_ids, gw=Number(f.dataset.gw), ft=Number(f.dataset.ft);
  const pool=((((D.targets||{}).pool||{})["1"])||[]).filter(p=>!mineP(p));
  const sell=new Map();            // squad index -> {id,name} or {name,club} of the replacement
  // Kept in this tab until the moves are logged or the deadline passes, so a trip to the FPL app (or a reload) does not empty the form.
  const SK=`lab:log:${team}:${gw}`, sameLog=()=>{ const V=D.logged_transfers; if(!V||V.gw!==gw||!(V.moves||[]).length||V.moves.length!==sell.size) return false; const key=(o,n)=>o+">"+n, have=new Set(V.moves.map(m=>key(m.out,m.in)));
    return [...sell].every(([i,b])=>b&&have.has(key(rows[i][1],b.name))); };
  const keep=()=>{ try{ if(!sell.size) sessionStorage.removeItem(SK); else sessionStorage.setItem(SK,JSON.stringify([...sell].map(([i,b])=>({out:ids[i],in:b,q:f.dataset["q"+i]||"",club:f.dataset["c"+i]||""})))); }catch(_){} };
  const buys=f.querySelector("#labLogBuys"), out=f.querySelector("#labLogOut");
  const paint=()=>{
    keep();
    const idxs=[...sell.keys()].sort((a,b)=>a-b);
    buys.innerHTML=idxs.map(i=>{const r=rows[i], cur=sell.get(i), cands=pool.filter(p=>p.pos===r[0]).slice(0,60);
      const q=(f.dataset["q"+i]||"").toLowerCase(), shown=(q?cands.filter(p=>(p.name+" "+p.club).toLowerCase().includes(q)):cands).slice(0,8);
      return `<div class="lab-lbuy" data-i="${i}"><h4 class="lab-ph4">Replaced ${esc(r[1])} (${esc(r[0])}) with</h4><div class="lab-lrow lab-lsel">${shown.map(p=>`<button type="button" class="lab-lp${cur&&cur.id===p.id?" on":""}" aria-pressed="${!!(cur&&cur.id===p.id)}" data-buy="${i}" data-id="${p.id}" data-name="${esc(p.name)}">${esc(p.name)}<small>${esc(p.club)} · ${money(p.cost)}m · ${labNum(p.xp,1)} xP</small></button>`).join("")||`<span class="note">No match in the target list.</span>`}</div>
        <div class="lab-lin"><input type="search" placeholder="Search the list, or type another player" data-q="${i}" value="${esc(f.dataset["q"+i]||"")}" autocomplete="off"><input type="text" placeholder="Club (if the name is shared), e.g. TOT" data-club="${i}" value="${esc(cur&&!cur.id?cur.club||"":f.dataset["c"+i]||"")}" autocomplete="off"><button type="button" class="lab-lp" data-use="${i}">Use the typed name</button></div></div>`;}).join("");
    const done=idxs.length&&idxs.every(i=>sell.get(i));
    const moves=idxs.filter(i=>sell.get(i)).map(i=>({out:{id:ids[i]},in:sell.get(i).id?{id:sell.get(i).id}:{name:sell.get(i).name,club:sell.get(i).club||undefined}}));
    const hits=Math.max(0,idxs.length-ft);
    if(!idxs.length){ out.innerHTML=""; return; }
    const body="```json\n"+JSON.stringify({team,gw,moves})+"\n```";
    const url=`https://github.com/${LAB_REPO}/issues/new?title=${encodeURIComponent(`Transfers GW${gw} ${team}`)}&body=${encodeURIComponent(body)}`;
    const names=idxs.map(i=>`${esc(rows[i][1])} → ${sell.get(i)?esc(sell.get(i).name):"…"}`).join(", ");
    out.innerHTML=`<p class="note" data-keep><b>${names}</b>${hits?` · <span class="neg">−${hits*4} hit</span>`:" · no hit"}</p>${done?`<a class="lab-save" href="${url}" target="_blank" rel="noopener">Save to the program (opens GitHub, tap Submit)</a><p class="note" data-keep>Log the full list of this gameweek's moves each time: a new save replaces the last one.</p>`:`<p class="note" data-keep>Choose a replacement for each player ${W.you} sold.</p>`}`;
  };
  f.addEventListener("click",e=>{
    const sb=e.target.closest("[data-sell]"), bb=e.target.closest("[data-buy]"), ub=e.target.closest("[data-use]");
    if(sb){ const i=Number(sb.dataset.sell); if(sell.has(i)){ sell.delete(i); delete f.dataset["q"+i]; delete f.dataset["c"+i]; sb.classList.remove("on"); } else if(sell.size<5){ sell.set(i,null); sb.classList.add("on"); } sb.setAttribute("aria-pressed",String(sell.has(i))); paint(); }
    else if(bb){ sell.set(Number(bb.dataset.buy),{id:Number(bb.dataset.id),name:bb.dataset.name}); paint(); }
    else if(ub){ const i=Number(ub.dataset.use), q=(f.dataset["q"+i]||"").trim(), club=(f.querySelector(`[data-club="${i}"]`)||{}).value||""; if(q){ sell.set(i,{name:q,club:club.trim()}); paint(); } }
  });
  try{ (JSON.parse(sessionStorage.getItem(SK)||"[]")||[]).forEach(x=>{ const i=ids.indexOf(x.out); if(i<0) return; sell.set(i,x.in||null); if(x.q) f.dataset["q"+i]=x.q; if(x.club) f.dataset["c"+i]=x.club; });
    if(sameLog()) sell.clear();
    if(sell.size){ sell.forEach((_,i)=>{ const b=f.querySelector(`[data-sell="${i}"]`); if(b){ b.classList.add("on"); b.setAttribute("aria-pressed","true"); } }); const acc=f.closest("details"); if(acc) acc.open=true; }
    paint(); }catch(e){ console.warn("log form restore",e); }
  f.addEventListener("input",e=>{ const cl=e.target.closest("[data-club]"); if(cl){ f.dataset["c"+cl.dataset.club]=cl.value; keep(); return; }
    const q=e.target.closest("[data-q]"); if(!q) return; const i=q.dataset.q; f.dataset["q"+i]=q.value; const pos=q.selectionStart; paint(); const n=f.querySelector(`[data-q="${i}"]`); if(n){ n.focus(); try{n.setSelectionRange(pos,pos);}catch(_){} } });
}
// ---------------------------------------------------------------- shell
function labShell(D,opt){
  opt=opt||{}; const they=!!opt.they;
  const KEY="fpl-lab:view:"+(opt.key||"x");
  document.body.classList.add("lab"); document.documentElement.classList.add("lab-html");
  const root=document.createElement("div"); root.id="lab";
  const tabs=[["live","Live",LAB_SVG.live],["plan","Plan",LAB_SVG.plan],["target","Target",LAB_SVG.target],["more","More",LAB_SVG.more]];
  const C=labTry("Captain",()=>labCaptainPanel(D,they))||{cap:"–",vc:"–",html:labNote("Captain")}, Tr=labTry("Transfer",()=>labTransfer(D))||{ft:"?",names:"–"};
  const part=(name,fn)=>labSafe(name,fn), team=opt.team||(D.team||{}).name||"";
  const gw=(D.deadline||{}).next_gw;
  root.innerHTML=`<header class="lab-head"><div class="lab-brand"><span>FPL Lab</span>${LAB_SVG.flask}</div><div class="lab-team">${esc((D.team||{}).name||opt.team||"")}</div><button class="lab-ibtn" aria-label="About this page" aria-expanded="false">${LAB_SVG.info}</button></header>
<div class="lab-info" hidden></div>
<main class="lab-main">
<div class="lab-view" id="labLive"><div id="labLiveMain">${part("Live",()=>labLiveMain(window.FPL_LIVE,team))}</div></div>
<div class="lab-view" id="labPlan"><div class="lab-top"></div>
<div class="lab-do card"><h2>DO THIS${gw?` <span class="note">· GW${gw}</span>`:""}</h2><div class="lab-tiles">
<button class="lab-tile cap" data-p="labCap" aria-expanded="false"><span class="lab-ic">${LAB_SVG.shield}</span><span class="lab-tx"><b class="lab-tt">CAPTAIN</b><em>C <strong>${esc(C.cap)}</strong><br>VC ${esc(C.vc)}</em></span></button>
<button class="lab-tile tr" data-p="labTr" aria-expanded="false"><span class="lab-ic">${LAB_SVG.swap}</span><span class="lab-tx"><b class="lab-tt">TRANSFER</b><em>Make up to ${esc(String(Tr.ft))} free transfer${Tr.ft===1?"":"s"}:<br>${Tr.names}</em>${Tr.logged?`<em>${they?"They":"You"} logged:<br>${Tr.logged}</em>`:""}</span></button></div>
<div class="lab-panel" id="labCap" hidden>${C.html}</div><div class="lab-panel" id="labTr" hidden>${((D.plan||{}).transfer||{}).reason?`<p class="note">${esc(D.plan.transfer.reason)}</p>`:""}${part("Transfer plan",()=>plannerCardCompact(D))}</div>${part("Last gameweek",()=>labDecLast(D,they))}</div>
${part("Logged moves",()=>labLoggedCard(D,they))}${labAcc("labLog","LOG MY TRANSFERS",`Tell the program what ${they?"Bacalhau":"you"} changed`,part("Log my transfers",()=>labLogForm(D,they,team)))}
${part("Team",()=>labPitch(D,they,KEY))}
${part(they?"Bacalhau vs AI":"You vs AI",()=>labVsAi(D,they))}
${part("Early movers",()=>labMovers(D,they))}
${labAcc("labChips","CHIPS","View chip status and strategy",part("Chips",()=>labChips(D,they)))}
${labAcc("labLeague","LEAGUE","Current standings and rivals",part("League",()=>labLeague(D,they)))}
${labAcc("labNews","FPL NEWS","Injuries, suspensions &amp; key updates",part("FPL news",()=>labNews(D,they)))}
${part("Template & differentials",()=>labTemplateAcc(D,they))}
</div>
<div class="lab-view" id="labTarget"></div>
<div class="lab-view" id="labMore"></div>
<div class="lab-foot"><i>All times are in ET (Toronto)</i><div>${LAB_SVG.refresh} Last updated: ${labWhen(D.generated_at)}</div></div>
</main>
<nav class="lab-bottom">${tabs.map(([id,l,ic])=>`<button data-v="${id}">${ic}<span>${l.toUpperCase()}</span></button>`).join("")}</nav>`;
  document.body.insertBefore(root,document.body.firstChild);
  try{ labTemplateWire(root,D,they); }catch(e){}
  try{ labLogWire(root,D,they,team); }catch(e){ console.warn("labLogWire",e); }
  // PLAN: live/deadline/chip banners stay at the top
  const top=root.querySelector(".lab-top");
  ["deadlineBanner","chipAlert"].forEach(id=>{const e=document.getElementById(id); if(e) top.appendChild(e);});
  { const lb=document.getElementById("liveBar"), lv=root.querySelector("#labLive"); if(lb&&lv) lv.appendChild(lb); }      // the squad pitch lives on the Live tab
  // info panel: the old header line, KPIs and links
  const info=root.querySelector(".lab-info");
  ["meta","kpis"].forEach(id=>{const e=document.getElementById(id); if(e) info.appendChild(e);});
  const foot=document.getElementById("foot"); if(foot) info.appendChild(foot);
  info.insertAdjacentHTML("afterbegin",`<p class="note">FPL Lab for ${esc((D.team||{}).name||"")}: Plan = what to do before the next deadline, Target = players worth buying, More = every other tool (review, AI team, strategy, intel, leagues). Data refreshes automatically from FPL's public API.</p>`);
  // TARGET
  try{ labTargetView(D,root.querySelector("#labTarget"),they); }catch(e){ console.warn("section failed: Target",e); root.querySelector("#labTarget").innerHTML=labNote("Target"); }
  // MORE: every old section, grouped like the old tabs
  const more=root.querySelector("#labMore");
  const groups=(typeof TAB_GROUPS!=="undefined"?TAB_GROUPS:[]);
  more.innerHTML=`<div class="lab-menu" id="labMenu"></div><div id="labPages"></div>`;
  const menu=more.querySelector("#labMenu"), pages=more.querySelector("#labPages");
  // every More entry is a button that opens its own page (no dropdowns); `subs` = [[label, element]] become pill tabs inside the page
  const addPage=(id,title,sub,build)=>{
    const btn=document.createElement("button"); btn.type="button"; btn.className="lab-mi"; btn.dataset.page=id;
    btn.innerHTML=`<span><b>${esc(title)}</b><em>${sub}</em></span><i>${LAB_SVG.chev}</i>`; menu.appendChild(btn);
    const pg=document.createElement("div"); pg.className="lab-mpage"; pg.id=id; pg.hidden=true;
    pg.innerHTML=`<div class="lab-mhead"><button type="button" class="lab-back" data-back="1">&#8592; More</button><h2>${esc(title)}</h2></div><div class="lab-mbody"></div>`;
    try{ build(pg.querySelector(".lab-mbody")); }catch(e){ pg.querySelector(".lab-mbody").innerHTML='<p class="note" data-keep>Could not render this page.</p>'; } pages.appendChild(pg);
  };
  addPage("more-pred","Predictions",`Goals, assists, clean sheets &amp; rotation for GW${esc(String((D.predictions||{}).gw||""))}`,body=>{ body.innerHTML=labPred(D); });
  if(window.FPL_CHANGELOG) addPage("more-changes","Change log",`v${esc(window.FPL_CHANGELOG.version)} · what changed and how to test it`,body=>{ body.innerHTML=labChangelog(); labChangelogWire(body); });
  addPage("more-score","Scorecard","Model vs Target: who finds scorers better",body=>{ body.innerHTML=part("Scorecard",()=>labScorecard(D)); });
  if(D.decision_log||D.rule_tests) addPage("more-declog","Decision log",`${they?"Their":"Your"} moves vs the model's, scored each GW · Form · Fixtures`,body=>{ let sel="weeks"; try{sel=sessionStorage.getItem("lab:declog")||"weeks";}catch(_){} body.innerHTML=labDecPage(D,they,sel); labDecWire(body); });
  { const pg=groups.find(x=>x.id==="plan");      // a Log tab on the Plan page: recommended transfers against what was done
    if(pg&&D.decision_log&&!pg.tabs.some(t=>t[0]==="planLog")){ const s=document.createElement("section"); s.id="planLog"; s.innerHTML=part("Transfer log",()=>labTransferLog(D,they)); document.body.appendChild(s); pg.tabs=[...pg.tabs,["planLog","Log"]]; } }
  groups.forEach(g=>{
    addPage("more-"+g.id,g.label,esc(g.tabs.map(t=>t[1]).join(" · ")),body=>{
      const subs=g.tabs.map(([id,label])=>[label,document.getElementById(id)]).filter(x=>x[1]);
      if(subs.length===1){ body.appendChild(subs[0][1]); return; }
      const bar=document.createElement("div"); bar.className="lab-stabs";
      const panes=subs.map(([label,s],i)=>{ const pane=document.createElement("div"); pane.className="lab-spane"; pane.hidden=i>0; pane.appendChild(s);
        const bt=document.createElement("button"); bt.type="button"; bt.textContent=label; bt.dataset.sub=String(i); if(i===0) bt.className="on"; bt.setAttribute("aria-pressed",String(i===0)); bar.appendChild(bt); return pane; });
      bar.addEventListener("click",e=>{ const bt=e.target.closest("button[data-sub]"); if(!bt) return; e.stopPropagation();
        bar.querySelectorAll("button").forEach(x=>{x.classList.toggle("on",x===bt); x.setAttribute("aria-pressed",String(x===bt));}); panes.forEach((p,i)=>{p.hidden=String(i)!==bt.dataset.sub;}); });
      body.appendChild(bar); panes.forEach(p=>body.appendChild(p));
    });
  });
  // any section not in a group (future additions) still shows
  document.querySelectorAll("body > section").forEach(s=>{ if(!s.innerHTML.trim()) return; addPage("more-"+s.id,s.id.toUpperCase(),"",body=>body.appendChild(s)); });
  const openPage=id=>{ const pg=document.getElementById(id); if(!pg) return; menu.hidden=true; pages.querySelectorAll(".lab-mpage").forEach(x=>x.hidden=x!==pg); window.scrollTo(0,0); };
  const closePage=()=>{ pages.querySelectorAll(".lab-mpage").forEach(x=>x.hidden=true); menu.hidden=false; window.scrollTo(0,0); };
  // view switching (top tabs and bottom nav)
  const show=(v,keep)=>{ if(!["live","plan","target","more"].includes(v)) v="plan";
    root.querySelectorAll(".lab-view").forEach(x=>x.classList.toggle("on",x.id==="lab"+v[0].toUpperCase()+v.slice(1)));
    root.querySelectorAll("[data-v]").forEach(b=>{b.classList.toggle("on",b.dataset.v===v); b.setAttribute("aria-current",b.dataset.v===v?"page":"false");});
    if(!keep) try{localStorage.setItem(KEY,v);}catch(e){} };
  root.addEventListener("click",e=>{
    const b=e.target.closest("button"); if(!b||!root.contains(b)) return;
    window.labLiveReady=null;                                         // you have moved on: do not jump back to Live
    if(b.dataset.page){ openPage(b.dataset.page); }
    else if(b.dataset.back){ closePage(); }
    else if(b.dataset.v){ if(b.dataset.v==="more"&&more.classList.contains("on")) closePage(); show(b.dataset.v); window.scrollTo(0,0); }
    else if(b.dataset.p){ const p=root.querySelector("#"+b.dataset.p); const open=p.hidden; root.querySelectorAll(".lab-panel").forEach(x=>x.hidden=true); root.querySelectorAll(".lab-tile").forEach(x=>x.setAttribute("aria-expanded","false")); p.hidden=!open; b.setAttribute("aria-expanded",String(open)); }
    else if(b.dataset.declog){ show("more"); openPage("more-declog"); const wb=document.querySelector('#more-declog button[data-dltab="weeks"]'); if(wb&&!wb.classList.contains("on")) wb.click(); const r=document.getElementById("declog-"+b.dataset.declog); if(r){ r.open=true; setTimeout(()=>r.scrollIntoView({block:"start"}),30);} }
    else if(b.classList.contains("lab-ibtn")){ info.hidden=!info.hidden; b.setAttribute("aria-expanded",String(!info.hidden)); }
  });
  let v="plan"; try{v=localStorage.getItem(KEY)||"plan";}catch(e){}
  // An empty Live tab is not where to land. The snapshot loads after this runs, so Plan shows first, the stored choice is kept, and
  // loadLive moves to Live once it knows a match is on (unless a button was tapped meanwhile).
  let liveY=0;
  const waitLive=v==="live"&&!labLiveOn(window.FPL_LIVE);
  if(waitLive) window.labLiveReady=()=>{ window.labLiveReady=null; show("live"); setTimeout(()=>window.scrollTo(0,liveY),60); };
  show(waitLive?"plan":v,waitLive);
  // a phone browser can keep a backgrounded tab (with its old code and data) for hours: when it comes back after 10+ minutes, reload and
  // return to the same More page and scroll position
  const loadedAt=Date.now();
  try{ const r=JSON.parse(sessionStorage.getItem("lab:resume")||"null"); sessionStorage.removeItem("lab:resume");
    if(r&&r.page) openPage(r.page); if(r&&r.y){ if(waitLive) liveY=r.y; else setTimeout(()=>window.scrollTo(0,r.y),60); } }catch(_){}
  document.addEventListener("visibilitychange",()=>{
    if(document.visibilityState!=="visible"||Date.now()-loadedAt<10*60*1000) return;
    if(/^(INPUT|TEXTAREA|SELECT)$/.test((document.activeElement||{}).tagName||"")) return;
    try{ const open=pages.querySelector(".lab-mpage:not([hidden])"); sessionStorage.setItem("lab:resume",JSON.stringify({page:open&&root.querySelector("#labMore").classList.contains("on")?open.id:"",y:window.scrollY})); }catch(_){}
    location.reload();
  });
}
