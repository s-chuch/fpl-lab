// Free Hit planner, shared by index.html (Shaaland) and bacalhau.html (Bacalhau).
// Reads D.freehit_planner (written by refresh.py through freehit_planner.py): the lab model's own
// projected points for every player in each of the next 6 open gameweeks, plus this team's Free Hit budget.
(function(){
const FH_NEED={GKP:2,DEF:5,MID:5,FWD:3};
const FH_POS=["GKP","DEF","MID","FWD"];
const FH_POS_LABEL={GKP:"Goalkeepers",DEF:"Defenders",MID:"Midfielders",FWD:"Forwards"};
const FH_POOL_N={GKP:4,DEF:8,MID:10,FWD:6};
const FH_T=p=>Math.round(Number(p&&p.cost||0)*10);
const FH_M=t=>"£"+(t/10).toFixed(1)+"m";
const fhXp=(p,gi)=>Number(((p&&p.xp)||[])[gi]||0);

function fhBestXI(ids,byId,gi){
  const xp=id=>fhXp(byId[id],gi);
  const by={}; FH_POS.forEach(p=>by[p]=ids.filter(i=>byId[i]&&byId[i].pos===p).sort((a,b)=>xp(b)-xp(a)));
  if(!by.GKP.length) return {xi:[],bench:[],cap:null,vice:null,pts:0,benchXp:0};
  const MIN={DEF:3,MID:2,FWD:1}, MAX={DEF:5,MID:5,FWD:3};
  const xi=[by.GKP[0]], cnt={DEF:0,MID:0,FWD:0};
  ["DEF","MID","FWD"].forEach(p=>by[p].slice(0,MIN[p]).forEach(i=>{xi.push(i);cnt[p]++;}));
  const rest=["DEF","MID","FWD"].flatMap(p=>by[p].filter(i=>!xi.includes(i))).sort((a,b)=>xp(b)-xp(a));
  for(const i of rest){ if(xi.length>=11) break; const p=byId[i].pos; if(cnt[p]<MAX[p]){xi.push(i);cnt[p]++;} }
  const bench=[...by.GKP.slice(1),...ids.filter(i=>!xi.includes(i)&&byId[i].pos!=="GKP").sort((a,b)=>xp(b)-xp(a))];
  const ranked=xi.slice().sort((a,b)=>xp(b)-xp(a));
  return {xi,bench,cap:ranked[0],vice:ranked[1],pts:xi.reduce((s,i)=>s+xp(i),0)+(ranked.length?xp(ranked[0]):0),benchXp:bench.reduce((s,i)=>s+xp(i),0)};
}
const fhCost=(ids,byId)=>ids.reduce((s,i)=>s+FH_T(byId[i]),0);
function fhClubs(ids,byId){const c={}; ids.forEach(i=>{const k=byId[i].club; c[k]=(c[k]||0)+1;}); return c;}
const fhClubsOk=(ids,byId)=>Object.values(fhClubs(ids,byId)).every(v=>v<=3);
function fhScore(ids,byId,gi){const s=fhBestXI(ids,byId,gi); return s.pts+1e-4*s.benchXp-1e-7*fhCost(ids,byId);}
function fhPoolFor(players,gi){
  const TOP={GKP:12,DEF:24,MID:28,FWD:14};
  return FH_POS.flatMap(pos=>{
    const all=players.filter(p=>p.pos===pos&&FH_T(p)>0);
    const top=all.slice().sort((a,b)=>fhXp(b,gi)-fhXp(a,gi)).slice(0,TOP[pos]);
    const cheap=all.slice().sort((a,b)=>FH_T(a)-FH_T(b)).slice(0,8);
    return [...new Set([...top,...cheap])];
  });
}
function fhClimb(squad,POOL,byId,gi,B,LK){
  LK=LK||new Set();
  let improved=true, it=0;
  while(improved&&it<60){
    improved=false; it++;
    let bm=null, bv=fhScore(squad,byId,gi);
    for(const out of squad) for(const inn of POOL){
      if(LK.has(out)||inn.pos!==byId[out].pos||squad.includes(inn.id)) continue;
      const ns=squad.map(i=>i===out?inn.id:i);
      if(fhCost(ns,byId)>B||!fhClubsOk(ns,byId)) continue;
      const v=fhScore(ns,byId,gi); if(v>bv+1e-12){bv=v;bm=ns;}
    }
    if(!bm){
      outer:
      for(let a=0;a<squad.length;a++) for(let b=a+1;b<squad.length;b++){
        const oA=squad[a],oB=squad[b],pA=byId[oA].pos,pB=byId[oB].pos;
        if(LK.has(oA)||LK.has(oB)) continue;
        const base=squad.filter(i=>i!==oA&&i!==oB), bc=fhCost(base,byId);
        const cA=POOL.filter(p=>p.pos===pA&&!base.includes(p.id)), cB=POOL.filter(p=>p.pos===pB&&!base.includes(p.id));
        for(const ia of cA) for(const ib of cB){
          if(ia.id===ib.id||bc+FH_T(ia)+FH_T(ib)>B) continue;
          const ns=base.concat([ia.id,ib.id]); if(!fhClubsOk(ns,byId)) continue;
          const v=fhScore(ns,byId,gi); if(v>bv+1e-12){bv=v;bm=ns;}
        }
        if(bm) break outer;
      }
    }
    if(bm){squad=bm;improved=true;}
  }
  return squad;
}
function fhCheapest(players,byId,LK){
  let squad=[...(LK||[])].filter(i=>byId[i]);
  FH_POS.forEach(pos=>{
    const cheap=players.filter(p=>p.pos===pos&&FH_T(p)>0&&!squad.includes(p.id)).sort((a,b)=>FH_T(a)-FH_T(b));
    for(const p of cheap){ if(squad.filter(i=>byId[i].pos===pos).length>=FH_NEED[pos]) break; const ids=squad.concat([p.id]); if(fhClubsOk(ids,byId)) squad=ids; }
  });
  return squad;
}
// Lock / Exclude feasibility (mirror of freehit_planner.check_constraints): "" when a legal squad can exist.
function fhCheck(players,B,locked,excluded){
  const byId={}; players.forEach(p=>byId[p.id]=p);
  for(const i of locked) if(excluded.has(i)) return (byId[i]?byId[i].name:"A player")+" is both locked and excluded.";
  const L=[...locked].filter(i=>byId[i]);
  for(const pos of FH_POS) if(L.filter(i=>byId[i].pos===pos).length>FH_NEED[pos]) return "More than "+FH_NEED[pos]+" locked "+pos+" players.";
  const c=fhClubs(L,byId);
  for(const k in c) if(c[k]>3) return "More than 3 locked players from "+k+".";
  const rest=players.filter(p=>!excluded.has(p.id));
  const ids=fhCheapest(rest,byId,L);
  for(const pos of FH_POS) if(ids.filter(i=>byId[i].pos===pos).length<FH_NEED[pos]) return "Not enough "+pos+" players left after the exclusions.";
  if(fhCost(ids,byId)>B) return "Locked players leave too little budget for a legal squad.";
  return "";
}
// Best-found 15: start from the cheapest legal squad, climb by 1- and 2-player swaps, then a few
// deterministic ruin-and-recreate restarts. Checked against an exact MILP solution for GW18-23.
function fhOptimize(players,gi,budget,locked,excluded){
  const LK=new Set(locked||[]); const EX=excluded||new Set();
  players=players.filter(p=>!EX.has(p.id));
  const byId={}; players.forEach(p=>byId[p.id]=p);
  const B=Math.round(budget*10);
  const POOL=fhPoolFor(players,gi);
  let squad=fhClimb(fhCheapest(players,byId,LK),POOL,byId,gi,B,LK);
  let seed=12345; const rnd=()=>{seed=(seed*1103515245+12345)%2147483648; return seed/2147483648;};
  let bv=fhScore(squad,byId,gi);
  for(let k=0;k<6;k++){
    let s=squad.slice();
    const drops=2+Math.floor(rnd()*2);
    for(let d=0;d<drops;d++){ const free=s.filter(i=>!LK.has(i)); if(!free.length) break; s.splice(s.indexOf(free[Math.floor(rnd()*free.length)]),1); }
    let guard=0;
    while(s.length<15&&guard++<200){
      const miss=FH_POS.filter(pos=>s.filter(i=>byId[i].pos===pos).length<FH_NEED[pos]);
      const pos=miss[Math.floor(rnd()*miss.length)];
      const c=POOL.filter(p=>p.pos===pos&&!s.includes(p.id)).sort((a,b)=>fhXp(b,gi)-fhXp(a,gi));
      const pick=c[Math.floor(rnd()*Math.min(4,c.length))];
      if(!pick) break;
      if(fhClubsOk(s.concat([pick.id]),byId)) s=s.concat([pick.id]);
    }
    if(s.length!==15) continue;
    let g2=0;
    while(fhCost(s,byId)>B&&g2++<60){
      let best=null, bl=-1e9; const s0=fhScore(s,byId,gi);
      for(const out of s) for(const inn of POOL){
        if(LK.has(out)||inn.pos!==byId[out].pos||s.includes(inn.id)||FH_T(inn)>=FH_T(byId[out])) continue;
        const ns=s.map(i=>i===out?inn.id:i); if(!fhClubsOk(ns,byId)) continue;
        const ratio=-(s0-fhScore(ns,byId,gi))/(FH_T(byId[out])-FH_T(inn));
        if(ratio>bl){bl=ratio;best=ns;}
      }
      if(!best) break; s=best;
    }
    if(fhCost(s,byId)>B) continue;
    s=fhClimb(s,POOL,byId,gi,B,LK);
    const v=fhScore(s,byId,gi);
    if(v>bv+1e-12){bv=v;squad=s;}
  }
  return squad;
}

function fhDoubt(p,gi){
  if(gi!==0||!p) return "";
  const st=p.status||"a";
  if(st==="d") return "DOUBT"+(p.chance!=null?" "+p.chance+"%":"");
  if(st==="i") return "INJ";
  if(st==="s") return "SUS";
  if(st==="u"||st==="n") return "OUT";
  return "";
}
function fhChipNote(D,gw){
  const co=D.chips_official||{};
  const second=gw>=20;
  const used=second?co.freehit_h2:co.freehit;
  const half=second?"second half":"first half";
  if(used!=null) return "Free Hit ("+half+") already used in GW"+used+".";
  return "Free Hit ("+half+") still available.";
}

window.fhOptimize=fhOptimize; window.fhCheck=fhCheck;
const fhState={};
window.renderFreeHitPlanner=function(D,hostId){
  const host=document.getElementById(hostId); if(!host) return;
  let box=document.getElementById(hostId+"Planner");
  if(!box){ box=document.createElement("div"); box.id=hostId+"Planner"; host.appendChild(box); }
  const F=D.freehit_planner||{};
  const players=F.players||[];
  if(!players.length||!(F.gws||[]).length){
    box.innerHTML='<div class="card"><h2>Free Hit planner</h2><p class="note">No Free Hit projections saved yet. They arrive with the next data refresh.</p></div>';
    return;
  }
  const byId={}; players.forEach(p=>byId[p.id]=p);
  const st=fhState[hostId]||(fhState[hostId]={gi:0,squads:{},sel:null,opt:{},msg:""});
  const SKEY="fh:lock:"+hostId+":"+location.pathname;
  if(!st.lk){
    st.lk=new Set(); st.ex=new Set();
    try{ const v=JSON.parse(sessionStorage.getItem(SKEY)||"{}");
      (v.l||[]).forEach(i=>byId[i]&&st.lk.add(Number(i))); (v.x||[]).forEach(i=>byId[i]&&st.ex.add(Number(i))); }catch(e){}
    if(fhCheck(players,Math.round(Number(F.budget||100)*10),st.lk,st.ex)){ st.lk=new Set(); st.ex=new Set(); }
  }
  function saveLocks(){ try{ sessionStorage.setItem(SKEY,JSON.stringify({l:[...st.lk],x:[...st.ex]})); }catch(e){} }
  const budgetT=Math.round(Number(F.budget||100)*10);
  let gi=Math.min(st.gi,F.gws.length-1);
  let gw=F.gws[gi].gw;

  function optimal(){
    if(!st.opt[gi]){
      const pre=((F.optimal||{})[String(F.gws[gi].gw)]||[]).filter(id=>byId[id]);
      const shape=pre.length===15&&FH_POS.every(pos=>pre.filter(id=>byId[id].pos===pos).length===FH_NEED[pos]);
      const ok=shape&&fhCost(pre,byId)<=budgetT&&fhClubsOk(pre,byId);
      const cons=!pre.some(id=>st.ex.has(id))&&[...st.lk].every(id=>pre.includes(id));
      if(ok&&cons) st.opt[gi]=pre.slice();
      else {
        let r=fhOptimize(players,gi,budgetT/10,st.lk,st.ex);
        const good=r.length===15&&fhCost(r,byId)<=budgetT&&fhClubsOk(r,byId)&&[...st.lk].every(id=>r.includes(id));
        if(!good){ const rest=players.filter(p=>!st.ex.has(p.id)); r=fhCheapest(rest,byId,st.lk); }
        st.opt[gi]=r;
      }
    }
    return st.opt[gi];
  }
  function squad(){ if(!st.squads[gi]) st.squads[gi]=optimal().slice(); return st.squads[gi]; }

  function draw(){
    gi=Math.min(st.gi,F.gws.length-1); gw=F.gws[gi].gw;
    const sq=squad();
    const X=fhBestXI(sq,byId,gi);
    const spent=fhCost(sq,byId), left=budgetT-spent;
    const clubs=fhClubs(sq,byId);
    const over=Object.keys(clubs).filter(c=>clubs[c]>3);
    const counts={}; FH_POS.forEach(p=>counts[p]=sq.filter(i=>byId[i].pos===p).length);
    const shape=FH_POS.every(p=>counts[p]===FH_NEED[p])&&sq.length===15;
    const valid=left>=0&&!over.length&&shape;
    const opt=optimal();
    const optPts=fhBestXI(opt,byId,gi).pts;
    const edited=sq.length!==opt.length||sq.some(i=>!opt.includes(i));
    const clubLine=Object.keys(clubs).sort((a,b)=>clubs[b]-clubs[a]||a.localeCompare(b)).map(c=>`<span class="pill ${clubs[c]>3?"used":clubs[c]===3?"mid":"free"}">${esc(c)} ${clubs[c]}</span>`).join(" ");
    const gwBtns=F.gws.map((g,k)=>`<button type="button" class="fh-gw${k===gi?" on":""}" data-fh-gw="${k}" aria-pressed="${k===gi}">GW${g.gw}</button>`).join("");
    const lockBtns=p=>{ const l=st.lk.has(p.id), x=st.ex.has(p.id);
      return `<span class="fh-lx"><button type="button" class="fh-lk${l?" on":""}" data-fh-lock="${p.id}" aria-pressed="${l}" aria-label="${l?"Unlock":"Lock"} ${esc(p.name)}">${l?"Locked":"Lock"}</button><button type="button" class="fh-lk fh-exc${x?" on":""}" data-fh-ex="${p.id}" aria-pressed="${x}" aria-label="${x?"Include":"Exclude"} ${esc(p.name)}">${x?"Excluded":"Exclude"}</button></span>`; };
    const nameHtml=(p,tag)=>`<span class="fh-name">${esc(p.name)}</span>${tag?` <span class="pill ${tag==="C"?"used":"free"}">${tag}</span>`:""}<br><span class="fh-club">(${esc(p.club)})</span>${fhDoubt(p,gi)?`<br><span class="pill mid">${esc(fhDoubt(p,gi))}</span>`:""}<br>${lockBtns(p)}`;
    const row=(id,bench)=>{
      const p=byId[id]; const tag=id===X.cap?"C":id===X.vice?"VC":"";
      return `<tr class="fh-row${st.sel===id?" fh-sel":""}${bench?" fh-bench":""}" data-fh-out="${id}"><td>${nameHtml(p,tag)}</td><td>${esc(p.pos)}</td><td>${esc((p.fix||[])[gi]||"")}</td><td>${FH_M(FH_T(p))}</td><td>${fhXp(p,gi).toFixed(1)}</td></tr>`;
    };
    const order=(a,b)=>FH_POS.indexOf(byId[a].pos)-FH_POS.indexOf(byId[b].pos)||fhXp(byId[b],gi)-fhXp(byId[a],gi);
    const xiRows=X.xi.slice().sort(order).map(i=>row(i,false)).join("");
    const benchRows=X.bench.map(i=>row(i,true)).join("");
    const selP=st.sel!=null?byId[st.sel]:null;
    const poolHtml=FH_POS.map(pos=>{
      const list=players.filter(p=>p.pos===pos).slice().sort((a,b)=>fhXp(b,gi)-fhXp(a,gi)||FH_T(a)-FH_T(b)).slice(0,FH_POOL_N[pos]);
      const rows=list.map(p=>{
        const inSq=sq.includes(p.id);
        let action="", note="";
        if(st.ex.has(p.id)){ action='<span class="pill used">Excluded</span>'; }
        else if(inSq){ action='<span class="pill free">In squad</span>'; }
        else if(selP&&selP.pos===pos){
          const ns=sq.map(i=>i===selP.id?p.id:i);
          const nl=budgetT-fhCost(ns,byId); const nc=fhClubs(ns,byId);
          const badClub=Object.keys(nc).filter(c=>nc[c]>3);
          if(nl<0){ action='<button type="button" class="fh-swap" disabled>Swap</button>'; note=`<span class="neg">over by ${FH_M(-nl)}</span>`; }
          else if(badClub.length){ action='<button type="button" class="fh-swap" disabled>Swap</button>'; note=`<span class="neg">4th ${esc(badClub[0])}</span>`; }
          else { action=`<button type="button" class="fh-swap" data-fh-in="${p.id}">Swap</button>`; note=`<span class="pos">${FH_M(nl)} left</span>`; }
        } else if(selP){ action='<span class="note">&mdash;</span>'; }
        else { action=`<span class="note">pick a ${pos} above</span>`; }
        return `<tr><td>${nameHtml(p,"")}</td><td>${esc((p.fix||[])[gi]||"")}</td><td>${FH_M(FH_T(p))}</td><td>${fhXp(p,gi).toFixed(1)}</td><td>${action}${note?`<br>${note}`:""}</td></tr>`;
      }).join("");
      return `<h3>${FH_POS_LABEL[pos]} &middot; top ${FH_POOL_N[pos]}</h3><table class="table-compact fh-pool"><thead><tr><th style="width:30%">Player</th><th style="width:18%">Fixture</th><th style="width:16%">Price</th><th style="width:12%">xP</th><th style="width:24%">Swap</th></tr></thead><tbody>${rows}</tbody></table>`;
    }).join("");
    const nm=id=>byId[id]?byId[id].name:id;
    const lxChips=[...[...st.lk].map(i=>[i,"Locked"]),...[...st.ex].map(i=>[i,"Excluded"])].map(([i,k])=>`<button type="button" class="fh-lk on" data-fh-clear="${i}" aria-label="Remove ${k.toLowerCase()} ${esc(nm(i))}">${k}: ${esc(nm(i))} &times;</button>`).join(" ");
    const lxLine=lxChips?`<div class="fh-lxbar" data-keep>${lxChips} <button type="button" class="fh-lk" data-fh-clearall="1">Clear all</button></div>`:"";
    const status=valid
      ? `<span class="pos">Valid</span> &middot; ${FH_M(left)} left`
      : `<span class="neg">Invalid</span>${left<0?` &middot; over budget by ${FH_M(-left)}`:""}${over.length?` &middot; more than 3 from ${over.map(esc).join(", ")}`:""}${!shape?" &middot; squad shape broken":""}`;
    box.innerHTML=`<div class="card fh-planner"><h2>Free Hit planner &middot; GW${gw}</h2>
<p class="note" data-keep>Deadline ${esc(F.gws[gi].deadline_et||"?")} &middot; ${esc(fhChipNote(D,gw))}</p>
<div class="fh-gws" role="group" aria-label="Gameweek">${gwBtns}</div>
<p class="note" data-keep>Budget <b>${FH_M(budgetT)}</b> (sell value ${FH_M(Math.round(Number(F.sell_value||0)*10))} + bank ${FH_M(Math.round(Number(F.bank||0)*10))}) &middot; spent <b>${FH_M(spent)}</b> &middot; ${status}</p>
<p class="note" data-keep>Projected XI + captain: <b>${X.pts.toFixed(1)}</b>${edited?` &middot; best possible ${optPts.toFixed(1)} (${(X.pts-optPts).toFixed(1)})`:""} &middot; xP is the lab model's projection for this GW</p>
<div class="fh-clubs">${clubLine}</div>
<p class="note" data-keep>Lock keeps a player in the squad, Exclude keeps him out; the best squad is re-found around your choices (choices last for this browser session).</p>${lxLine}
<p class="note" data-keep>${selP?`Swapping out <b>${esc(selP.name)}</b> (${esc(selP.pos)}). Choose a ${esc(selP.pos)} from the pool below.`:"Tap a squad player, then swap in someone from the same position in the pool."}${edited?` <button type="button" class="fh-swap" data-fh-reset="1">Reset to best</button>`:""}</p>
${st.msg?`<p class="note neg" data-keep role="status">${esc(st.msg)}</p>`:""}
<h3>Starting XI</h3><table class="table-compact fh-squad"><thead><tr><th style="width:32%">Player</th><th style="width:12%">Pos</th><th style="width:22%">Fixture</th><th style="width:18%">Price</th><th style="width:16%">xP</th></tr></thead><tbody>${xiRows}</tbody></table>
<h3>Bench</h3><table class="table-compact fh-squad"><thead><tr><th style="width:32%">Player</th><th style="width:12%">Pos</th><th style="width:22%">Fixture</th><th style="width:18%">Price</th><th style="width:16%">xP</th></tr></thead><tbody>${benchRows}</tbody></table>
</div>
<div class="card"><h2>Player pool &middot; GW${gw}</h2><p class="note">Top projected players by position for this GW. Swap buttons check budget and the 3-per-club limit before allowing a swap.</p>${poolHtml}</div>`;
  }

  box.onclick=e=>{
    const b=e.target.closest("[data-fh-gw],[data-fh-out],[data-fh-in],[data-fh-reset],[data-fh-lock],[data-fh-ex],[data-fh-clear],[data-fh-clearall]");
    if(!b||!box.contains(b)) return;
    st.msg="";
    if(b.dataset.fhGw!=null){ st.gi=Number(b.dataset.fhGw); st.sel=null; draw(); return; }
    if(b.dataset.fhReset){ st.squads[gi]=optimal().slice(); st.sel=null; draw(); return; }
    if(b.dataset.fhLock!=null||b.dataset.fhEx!=null||b.dataset.fhClear!=null||b.dataset.fhClearall){
      const lk=new Set(st.lk), ex=new Set(st.ex);
      if(b.dataset.fhClearall){ lk.clear(); ex.clear(); }
      else if(b.dataset.fhClear!=null){ const id=Number(b.dataset.fhClear); lk.delete(id); ex.delete(id); }
      else if(b.dataset.fhLock!=null){ const id=Number(b.dataset.fhLock); if(lk.has(id)) lk.delete(id); else { lk.add(id); ex.delete(id); } }
      else { const id=Number(b.dataset.fhEx); if(ex.has(id)) ex.delete(id); else { ex.add(id); lk.delete(id); } }
      const why=fhCheck(players,budgetT,lk,ex);
      if(why){ st.msg="Can't do that: "+why; draw(); return; }
      const oL=st.lk,oX=st.ex,oO=st.opt,oS=st.squads;
      st.lk=lk; st.ex=ex; st.opt={}; st.squads={}; st.sel=null;
      const r=optimal();
      const good=r.length===15&&fhCost(r,byId)<=budgetT&&fhClubsOk(r,byId)&&[...lk].every(i=>r.includes(i))&&![...ex].some(i=>r.includes(i));
      if(!good){ st.lk=oL; st.ex=oX; st.opt=oO; st.squads=oS; st.msg="Can't build a legal Free Hit squad with those choices."; draw(); return; }
      saveLocks(); draw(); return;
    }
    if(b.dataset.fhOut){ const id=Number(b.dataset.fhOut);
      if(st.lk.has(id)){ st.msg=byId[id].name+" is locked; unlock him to swap him out."; draw(); return; } st.sel=st.sel===id?null:id; draw(); return; }
    if(b.dataset.fhIn){
      const inId=Number(b.dataset.fhIn); const sq=squad(); const selP=byId[st.sel];
      if(!selP){ st.msg="Tap a squad player first."; draw(); return; }
      const p=byId[inId];
      if(p.pos!==selP.pos){ st.msg=`${p.name} is a ${p.pos}; pick a ${selP.pos}.`; draw(); return; }
      const ns=sq.map(i=>i===st.sel?inId:i);
      const nc=fhClubs(ns,byId);
      const nl=budgetT-fhCost(ns,byId);
      const bad=Object.keys(nc).filter(c=>nc[c]>3);
      if(nl<0){ st.msg=`That swap goes over budget by ${FH_M(-nl)}.`; draw(); return; }
      if(bad.length){ st.msg=`That swap would make 4 ${bad.join(", ")} players.`; draw(); return; }
      st.squads[gi]=ns; st.sel=null; draw();
    }
  };
  draw();
};
})();
