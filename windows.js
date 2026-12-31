/* Buy/Sell fixture windows + rest-days rotation flags. Club-level cards (no player names).
   Needs esc() from dashboard-common.js (falls back to a local one).
   Usage: host.innerHTML = buySellCard(D) + restDaysCard(D); */
(function(){
  const E=(typeof esc==="function")?esc:s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const f1=v=>v==null?"-":Number(v).toFixed(1);
  const LABEL={Buy:["free","Buy"],Prepare:["mid","Prepare"],Hold:["","Hold"],Sell:["used","Sell"],Avoid:["used","Avoid"]};
  const bac=()=>typeof W!=="undefined"&&W.You!=="You";      // Bacalhau's page words ownership in the third person
  const own=()=>bac()?"Bacalhau owns":"you own";
  const LABEL_NOTE={
    Buy:"easy run of 2+ GWs starts now",
    Prepare:"easy run starts in the next 1-2 GWs",
    Hold:"mixed fixtures, no clear window",
    Sell:()=>own()+" them and fixtures turn hard",
    Avoid:"hard fixtures and not worth buying"
  };
  const EASE_BG=e=>e==null?"":e<=2.0?"rgba(61,220,151,.45)":e<=2.6?"rgba(61,220,151,.22)":e<3.5?"rgba(230,195,92,.25)":e<4.3?"rgba(232,93,76,.30)":"rgba(232,93,76,.55)";
  const GRID=(cols,min)=>`display:grid;grid-template-columns:repeat(${cols},minmax(${min}px,1fr));gap:4px;align-items:stretch`;
  const LBL='font-size:9px;color:var(--muted);text-align:center;letter-spacing:.02em';
  const OWN="box-shadow:inset 3px 0 0 var(--teal);";
  const ownTag=n=>n?` <span class="pill free" title="Players from this club in the squad">${own()} ${E(n)}</span>`:"";
  const plainPill=(cls,txt)=>`<span class="pill ${cls}"${cls?"":' style="border:1px solid var(--line)"'}>${E(txt)}</span>`;

  function fxCell(x){
    if(!x)return "<div></div>";
    if(x.blank)return `<div style="color:var(--muted);text-align:center;font-weight:700">BLANK</div>`;
    const box=x.run?"outline:2px solid var(--ink);outline-offset:-2px;":"";
    const t=`${(x.fx||[]).join(", ")} · ease ${f1(x.ease)}${x.run?" · part of an easy run":""}`;
    return `<div title="${E(t)}" style="background:${EASE_BG(x.ease)};${box}border-radius:4px;text-align:center;line-height:1.25;padding:3px 1px;font-size:11px;white-space:nowrap">${(x.fx||[]).map(E).join("<br>")}<div style="font-size:9px;opacity:.75">${f1(x.ease)}${x.double?" DGW":""}</div></div>`;
  }

  window.buySellCard=function(D){
    const W=D&&D.fixture_windows;
    if(!W||!(W.clubs||[]).length)return "";
    const gws=W.gws||[];
    const groups=(W.labels||["Buy","Prepare","Hold","Sell","Avoid"]).map(l=>{
      const rows=(W.clubs||[]).filter(c=>c.label===l);
      const items=rows.map(c=>`<li style="${c.own?OWN+"padding-left:8px":""}"><span class="who">${E(c.club)}${ownTag(c.own)}</span><span style="font-size:12px;color:var(--muted)">${E(c.why||"")}</span></li>`).join("")
        ||`<li><span class="note">None this week</span></li>`;
      const cls=(LABEL[l]||[""])[0];
      return `<h3>${plainPill(cls,l)} <span style="font-weight:400;font-size:12px;color:var(--muted)">${E((n=>typeof n==="function"?n():n||"")(LABEL_NOTE[l]))}</span></h3><ul class="chiplist">${items}</ul>`;
    }).join("");
    const body=(W.clubs||[]).map(c=>{
      const cls=(LABEL[c.label]||[""])[0];
      return `<div style="${c.own?OWN:""}background:rgba(255,255,255,.04);border:1px solid var(--line);border-radius:12px;padding:8px 10px;margin:0 0 8px">
<div style="display:flex;align-items:center;gap:8px;margin-bottom:6px"><b style="font-size:14px">${E(c.club)}</b>${c.own?`<span style="color:var(--teal);font-weight:700">&bull;${E(c.own)}</span>`:""}${plainPill(cls,c.label)}</div>
<div style="${GRID(gws.length,46)}">${gws.map(g=>`<div style="${LBL}">GW${E(g)}</div>`).join("")}${gws.map((g,i)=>fxCell((c.cells||[])[i])).join("")}</div></div>`;
    }).join("");
    return `<div class="card" data-buysell="1"><h2>Buy / Sell windows${W.gw?` · from GW${E(W.gw)}`:""}</h2>
<p class="note">Fixture-ease runs for the next ${gws.length} gameweeks, from the lab's own fixture ratings (1 easiest – 5 hardest). A boxed run is 2+ easy gameweeks (ease ${E(W.easy_max??2.6)} or lower) in a row. A double counts both matches and a blank counts as hard.</p>
${groups}
<h3>All clubs</h3>
<div class="bs-grid" style="overflow-x:auto;-webkit-overflow-scrolling:touch">${body}</div>
<ul class="legend-list"><li>Buy: an easy run starts this gameweek. Prepare: an easy run starts within the next 2 gameweeks.</li><li>Sell: a club ${own()} whose fixtures turn hard (hard on average over the next 3). Avoid: the same fixtures for a club ${bac()?"Bacalhau doesn't":"you don't"} own.</li><li>Hold: mixed fixtures with no clear window. Clubs ${own()} are marked &bull;n and highlighted.</li></ul></div>`;
  };

  const REST_BG={"dark-green":"rgba(22,120,70,.75)","light-green":"rgba(61,220,151,.32)",yellow:"rgba(230,195,92,.40)",red:"rgba(232,93,76,.50)"};
  const REST_FG={"dark-green":"#fff"};
  function restCell(x){
    if(!x)return "<div></div>";
    if(x.blank)return `<div style="color:var(--muted);text-align:center;font-weight:700">BLANK</div>`;
    const bg=REST_BG[x.band]||"transparent", fg=REST_FG[x.band]||"inherit";
    const cup=x.prev&&x.prev!=="Premier League";
    const t=`${x.opp||""} · ${x.kickoff_et||""} · ${x.rest==null?"?":x.rest} full days' rest${x.prev?` since last match (${x.prev})`:""}${x.after!=null?` · next match ${x.after} full days later`:""}`;
    return `<div title="${E(t)}" style="background:${bg};color:${fg};border-radius:4px;text-align:center;line-height:1.2;padding:3px 1px;font-size:12px;white-space:nowrap;${x.flag?"font-weight:700":""}">${x.rest==null?"–":E(x.rest)+"d"}${x.flag?` <span title="Rotation risk">&#9888;</span>`:""}<div style="font-size:9px;opacity:.8;font-weight:400">${E((x.opp||"").split(" (")[0])}${cup?` <span title="${E("after "+x.prev)}">*</span>`:""}</div></div>`;
  }

  window.restDaysCard=function(D){
    const R=D&&D.rest_days;
    if(!R||!(R.clubs||[]).length)return "";
    const gws=R.gws||[];
    const body=(R.clubs||[]).map(c=>`<div style="${c.own?OWN:""}background:rgba(255,255,255,.04);border:1px solid var(--line);border-radius:12px;padding:8px 10px;margin:0 0 8px">
<div style="display:flex;align-items:center;gap:8px;margin-bottom:6px"><b style="font-size:14px">${E(c.club)}</b>${c.own?`<span style="color:var(--teal);font-weight:700">&bull;${E(c.own)}</span>`:""}</div>
<div style="${GRID(gws.length,40)}">${gws.map(g=>`<div style="${LBL}">GW${E(g)}</div>`).join("")}${gws.map((g,i)=>restCell((c.cells||[])[i])).join("")}</div></div>`).join("");
    const byGw=gws.map(g=>{
      const fl=(R.flags||[]).filter(f=>f.gw===g);
      if(!fl.length)return "";
      return `<li><span class="who">GW${E(g)}</span><span style="font-size:12px">${fl.map(f=>`<span class="pill ${f.rest<=2?"used":"mid"}" style="margin:0 3px 3px 0;display:inline-block">${E(f.club)} ${E(f.rest)}d${f.own?" &bull;":""}</span>`).join("")}</span></li>`;
    }).join("");
    const src=R.calendar==="cup_calendar.json"?`Premier League kickoffs plus ${E(R.calendar_matches||0)} European, EFL Cup and FA Cup matches from cup_calendar.json`:"Premier League kickoffs only (cup calendar unavailable)";
    return `<div class="card" data-restdays="1"><h2>Rest days &amp; rotation flags${R.gw?` · from GW${E(R.gw)}`:""}</h2>
<p class="note">Full days' rest before each club's first match of the gameweek, counting every competition. &#9888; marks a rotation risk: 3 or fewer full days' rest.</p>
<div class="rd-grid">${body}</div>
<div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:8px;font-size:11px">${[["dark-green","5+ days"],["light-green","4 days"],["yellow","3 days"],["red","2 days or fewer"]].map(([b,t])=>`<span style="background:${REST_BG[b]};color:${REST_FG[b]||"inherit"};border-radius:4px;padding:1px 7px">${t}</span>`).join("")}</div>
<h3>Rotation-risk flags (&le;3 days' rest)</h3>
<ul class="chiplist">${byGw||`<li><span class="note">No club is on 3 or fewer days' rest in this window.</span></li>`}</ul>
<ul class="legend-list"><li>Full days' rest = days between the previous match and this one, minus 1 (Sat to Tue = 2).</li><li>* = the previous match was a European or cup tie. &bull; after a club = ${own()} players there.</li><li>Source: ${src}.</li></ul></div>`;
  };
})();
