"use strict";
/* ==========================================================================
   ChessScope frontend — ground-up rebuild.
   Fixes vs. old build: focus-safe game search, leak-free viewer autoplay,
   real legal-move puzzle engine (castling / en passant / promotion / check),
   best-move arrows, error jumping, FEN/PGN export, background analysis jobs,
   user switcher, light/dark themes, offline screen, full seeded demo mode.
   API contract with chessprof/server.py is unchanged.
   ========================================================================== */

const S = {
  health:null, users:[], user:localStorage.getItem("cs_user")||"",
  tab:localStorage.getItem("cs_tab")||"overview",
  profile:null, games:null, job:null, jobPoller:null, jobHidden:false,
  custom:null, customJob:null, customJobPoller:null, customJobHidden:false, customJobToken:null,
  filters:loadFilters(), setup:{preset:"standard",tcs:[],color:"all",rated:true,period:"all",since:"",until:"",maxGames:"50",advanced:false,refresh:false},
  gamesView:{result:"all",timeClass:"all",opening:"all",search:"",analyzedOnly:false,sort:"date_desc",limit:100},
  openingColor:"all", galleryFilter:"all",
  viewer:null, pz:null, play:null, playModel:null, playBusy:false, reportMd:null, reportKey:null,
  offline:false, demo:false, demoData:null,
  theme:localStorage.getItem("cs_theme")||"light",
  userMenuOpen:false, loading:false,
};

const LABELS = {
  brilliant:{name:"Brilliant",v:"--lab-brilliant",sym:"!!"},
  great:{name:"Great",v:"--lab-great",sym:"!"},
tricky:{name:"Tricky",v:"--lab-tricky",sym:"!?"},
  best:{name:"Best",v:"--lab-best",sym:"★"},
  excellent:{name:"Excellent",v:"--lab-excellent",sym:"✓"},
  good:{name:"Good",v:"--lab-good",sym:"✓"},
  inaccuracy:{name:"Inaccuracy",v:"--lab-inaccuracy",sym:"?!"},
  mistake:{name:"Mistake",v:"--lab-mistake",sym:"?"},
  miss:{name:"Miss",v:"--lab-miss",sym:"✗"},
  blunder:{name:"Blunder",v:"--lab-blunder",sym:"??"},
};
const LABEL_ORDER=["brilliant","great","best","excellent","good","tricky","inaccuracy","mistake","miss","blunder"];
const TC_COLOR={bullet:"var(--ch-3)",blitz:"var(--ch-2)",rapid:"var(--ch-1)",daily:"var(--ch-4)",unknown:"var(--ch-4)"};
const START_FEN="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

const ICONS={
overview:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7.5" height="7.5" rx="1.5"/><rect x="13.5" y="3" width="7.5" height="7.5" rx="1.5"/><rect x="3" y="13.5" width="7.5" height="7.5" rx="1.5"/><rect x="13.5" y="13.5" width="7.5" height="7.5" rx="1.5"/></svg>',
skills:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><path d="M4 7h9M19 7h1M4 12h2M12 12h8M4 17h9M19 17h1"/><circle cx="16" cy="7" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="16" cy="17" r="2"/></svg>',
openings:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5z"/><path d="M4 20.5A2.5 2.5 0 0 1 6.5 18H20"/></svg>',
tactics:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3"/></svg>',
endgames:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M6 21h12M7 21v-3h10v3M9 18V9M15 18V9M12 18v-4"/><path d="M9 9a3.5 3.5 0 1 1 6 0z"/><path d="M12 5V3"/></svg>',
time:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><circle cx="12" cy="13" r="8"/><path d="M12 9v4l2.5 2M9 2h6"/></svg>',
playstyle:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M15.5 8.5l-2 5-5 2 2-5z"/></svg>',
games:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><path d="M8 6h13M8 12h13M8 18h13"/><circle cx="3.5" cy="6" r="1.1" fill="currentColor"/><circle cx="3.5" cy="12" r="1.1" fill="currentColor"/><circle cx="3.5" cy="18" r="1.1" fill="currentColor"/></svg>',
puzzles:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"><path d="M13 2L4.5 13.5H11L10 22l8.5-11.5H12z"/></svg>',
play:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="8" r="3"/><path d="M9 13c0-2 6-2 6 0v5H9z"/><path d="M7 21h10"/></svg>',
report:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M6 2.5h8l4 4V21.5H6z"/><path d="M14 2.5v4h4M9 12h6M9 16h6"/></svg>',
sun:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>',
moon:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>',
search:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/></svg>',
download:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v12M7 10l5 5 5-5M4 21h16"/></svg>',
copy:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"><rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>',
alert:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l10 18H2z"/><path d="M12 10v4M12 17.5v.5"/></svg>',
check:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 12.5l5 5L20 6.5"/></svg>',
flip:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M7 4v13M4 14l3 3 3-3M17 20V7M14 10l3-3 3 3"/></svg>',
arrow:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14M13 6l6 6-6 6"/></svg>',
engine:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"><rect x="5" y="5" width="14" height="14" rx="2"/><path d="M9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3"/></svg>',
};
function icon(n){return ICONS[n]||"";}

/* ---------- utils ---------- */
const $=(s,r=document)=>r.querySelector(s);
const $$=(s,r=document)=>Array.from(r.querySelectorAll(s));
function esc(v){return String(v==null?"":v).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;").replace(/'/g,"&#39;");}
function clamp(v,a,b){return Math.max(a,Math.min(b,v));}
function fmtNum(x,d=1,f="—"){return (x==null||Number.isNaN(Number(x)))?f:Number(x).toFixed(d);}
function fmtInt(x,f="—"){return x==null?f:Math.round(Number(x)).toLocaleString("en-US");}
function fmtPct(x,d=0,f="—"){return x==null?f:Number(x).toFixed(d)+"%";}
function fmtSigned(x,d=1,f="—"){return x==null?f:(Number(x)>=0?"+":"")+Number(x).toFixed(d);}
function fmtDuration(sec){if(sec==null)return"—";sec=Math.max(0,Math.round(sec));const m=Math.floor(sec/60),s=sec%60;if(m>=60)return Math.floor(m/60)+"h "+(m%60)+"m";return m+"m "+String(s).padStart(2,"0")+"s";}
function shortDate(iso){return iso?String(iso).slice(0,10):"—";}
function labelName(l){return (LABELS[l]||{name:l}).name;}
function labSpan(l,txt){return `<span class="lab-${esc(l)}" style="font-weight:700">${esc(txt==null?labelName(l):txt)}</span>`;}
function labColor(l){return `var(${(LABELS[l]||{v:"--muted"}).v})`;}
function loadFilters(){let f={period:"all",since:"",until:"",tcs:[],color:"all",ratedOnly:true};try{const s=JSON.parse(localStorage.getItem("cs_filters")||"null");if(s)f=Object.assign(f,s);}catch(e){}return f;}
function saveFilters(){localStorage.setItem("cs_filters",JSON.stringify(S.filters));}
function winprobWhite(pos){const m=pos.mate;if(m!=null){if(m===0)return (pos.cp||0)>0?100:0;return m>0?100:0;}const cp=clamp(pos.cp||0,-10000,10000);return 50+50*(2/(1+Math.exp(-0.00368208*cp))-1);}
function wpFromCp(cp){cp=clamp(cp,-10000,10000);return 50+50*(2/(1+Math.exp(-0.00368208*cp))-1);}
function accFromDrop(d){return clamp(103.1668*Math.exp(-0.04354*Math.max(0,d))-3.1669,0,100);}
const EST_ACC_ANCHORS=[[0,300],[40,400],[50,550],[60,750],[70,1000],[75,1250],[80,1500],[83,1700],[85,1850],[88,2050],[90,2200],[93,2450],[95,2650],[97,2800],[100,3000]];
function estElo(acc,acpl){
  const parts=[],w=[];
  if(acc!=null){let v=EST_ACC_ANCHORS[EST_ACC_ANCHORS.length-1][1];const A=EST_ACC_ANCHORS;if(acc<=A[0][0])v=A[0][1];else for(let i=1;i<A.length;i++){if(acc<=A[i][0]){const t=(acc-A[i-1][0])/(A[i][0]-A[i-1][0]||1);v=A[i-1][1]+t*(A[i][1]-A[i-1][1]);break;}}parts.push(v);w.push(.55);}
  if(acpl!=null){parts.push(clamp(2700-140*Math.sqrt(Math.max(0,acpl)),400,2900));w.push(.45);}
  if(!parts.length)return null;
  const val=parts.reduce((s,x,i)=>s+x*w[i],0)/w.reduce((a,b)=>a+b,0);
  return Math.round(clamp(val,400,3000));
}
function fmtEval(cp,mate){if(mate!=null){if(mate===0)return (cp||0)>0?"#":"-#";return (mate>0?"#":"-#")+Math.abs(mate);}if(cp==null)return"—";const v=cp/100;return (v>=0?"+":"")+v.toFixed(Math.abs(v)<10?2:1);}
function gradeCls(g){return ["S","A","B+"].includes(g)?"grade-hi":["D","D+","E"].includes(g)?"grade-lo":"";}
function toast(msg,kind=""){const root=$("#toastRoot");const el=document.createElement("div");el.className="toast "+kind;el.textContent=msg;root.appendChild(el);setTimeout(()=>{el.style.opacity="0";el.style.transition="opacity .3s";setTimeout(()=>el.remove(),320);},3600);}
function setBanner(html,kind=""){const b=$("#banner");if(!html){b.className="banner hidden";b.innerHTML="";return;}b.className="banner "+kind;b.innerHTML=html+`<button class="banner-close" onclick="setBanner('')" aria-label="Dismiss">✕</button>`;}

/* ==========================================================================
   Chess rules engine (client-side) — used by puzzles, check rings, demo.
   ========================================================================== */
const FILES="abcdefgh";
const KN=[[1,2],[2,1],[2,-1],[1,-2],[-1,-2],[-2,-1],[-2,1],[-1,2]];
const KD=[[1,0],[1,1],[0,1],[-1,1],[-1,0],[-1,-1],[0,-1],[1,-1]];
const BD=[[1,1],[1,-1],[-1,1],[-1,-1]],RD=[[1,0],[-1,0],[0,1],[0,-1]];
function opp(c){return c==="w"?"b":"w";}
function sqIdx(s){return FILES.indexOf(s[0])+(+s[1]-1)*8;}
function idxSq(i){return FILES[i%8]+(Math.floor(i/8)+1);}
function parseFen(fen){
  const p=String(fen||START_FEN).trim().split(/\s+/);const b=new Array(64).fill(null);
  const rows=(p[0]||"").split("/");
  for(let r=0;r<8;r++){let f=0;for(const ch of rows[r]||""){if(/\d/.test(ch)){f+=+ch;continue;}if(f>7)break;b[(7-r)*8+f]={t:ch.toLowerCase(),c:ch===ch.toLowerCase()?"b":"w"};f++;}}
  const cast=p[2]||"-";
  return {b,turn:p[1]==="b"?"b":"w",cast:{K:cast.includes("K"),Q:cast.includes("Q"),k:cast.includes("k"),q:cast.includes("q")},ep:(p[3]&&p[3]!=="-")?sqIdx(p[3]):null,half:+(p[4]||0),full:+(p[5]||1)};
}
function toFen(st){
  const rows=[];for(let r=7;r>=0;r--){let s="",e=0;for(let f=0;f<8;f++){const p=st.b[r*8+f];if(!p){e++;continue;}if(e){s+=e;e=0;}s+=p.c==="w"?p.t.toUpperCase():p.t;}if(e)s+=e;rows.push(s);}
  const cast=((st.cast.K?"K":"")+(st.cast.Q?"Q":"")+(st.cast.k?"k":"")+(st.cast.q?"q":""))||"-";
  return rows.join("/")+" "+st.turn+" "+cast+" "+(st.ep!=null?idxSq(st.ep):"-")+" "+st.half+" "+st.full;
}
function attacked(b,sq,by){
  if(sq<0)return false;const f=sq%8,r=sq>>3;
  const pr=by==="w"?r-1:r+1;
  if(pr>=0&&pr<8)for(const df of[-1,1]){const ff=f+df;if(ff>=0&&ff<8){const p=b[pr*8+ff];if(p&&p.c===by&&p.t==="p")return true;}}
  for(const[df,dr]of KN){const ff=f+df,rr=r+dr;if(ff>=0&&ff<8&&rr>=0&&rr<8){const p=b[rr*8+ff];if(p&&p.c===by&&p.t==="n")return true;}}
  for(const[df,dr]of KD){const ff=f+df,rr=r+dr;if(ff>=0&&ff<8&&rr>=0&&rr<8){const p=b[rr*8+ff];if(p&&p.c===by&&p.t==="k")return true;}}
  for(const[dirs,types]of[[BD,"bq"],[RD,"rq"]]){for(const[df,dr]of dirs){let ff=f+df,rr=r+dr;while(ff>=0&&ff<8&&rr>=0&&rr<8){const p=b[rr*8+ff];if(p){if(p.c===by&&types.includes(p.t))return true;break;}ff+=df;rr+=dr;}}}
  return false;
}
function kingSq(b,c){for(let i=0;i<64;i++){const p=b[i];if(p&&p.t==="k"&&p.c===c)return i;}return -1;}
function addPawnMoves(out,f,t,last){if((t>>3)===last){for(const pr of["q","r","b","n"])out.push({from:f,to:t,promo:pr});}else out.push({from:f,to:t});}
function pseudoMoves(st,from){
  const out=[],b=st.b,c=st.turn;
  for(let i=0;i<64;i++){const p=b[i];if(!p||p.c!==c)continue;if(from!=null&&i!==from)continue;
    const f=i%8,r=i>>3;
    if(p.t==="p"){
      const dir=c==="w"?1:-1,start=c==="w"?1:6,last=c==="w"?7:0;
      const one=i+dir*8;
      if(one>=0&&one<64&&!b[one]){addPawnMoves(out,i,one,last);const two=i+dir*16;if(r===start&&!b[two])out.push({from:i,to:two,dbl:true});}
      for(const df of[-1,1]){const ff=f+df;if(ff<0||ff>7)continue;const t=i+dir*8+df;if(t<0||t>63)continue;const q=b[t];
        if(q&&q.c!==c)addPawnMoves(out,i,t,last);else if(st.ep===t&&!q)out.push({from:i,to:t,ep:true});}
    }else if(p.t==="n"||p.t==="k"){
      for(const[df,dr]of(p.t==="n"?KN:KD)){const ff=f+df,rr=r+dr;if(ff<0||ff>7||rr<0||rr>7)continue;const t=rr*8+ff,q=b[t];if(!q||q.c!==c)out.push({from:i,to:t});}
      if(p.t==="k"){
        const home=c==="w"?0:7,enemy=opp(c);
        if(i===home*8+4&&!attacked(b,i,enemy)){
          const rk=c==="w"?"K":"k",rq=c==="w"?"Q":"q";
          if(st.cast[rk]&&!b[home*8+5]&&!b[home*8+6]&&b[home*8+7]&&b[home*8+7].t==="r"&&b[home*8+7].c===c&&!attacked(b,home*8+5,enemy)&&!attacked(b,home*8+6,enemy))out.push({from:i,to:home*8+6,castle:"K"});
          if(st.cast[rq]&&!b[home*8+3]&&!b[home*8+2]&&!b[home*8+1]&&b[home*8]&&b[home*8].t==="r"&&b[home*8].c===c&&!attacked(b,home*8+3,enemy)&&!attacked(b,home*8+2,enemy))out.push({from:i,to:home*8+2,castle:"Q"});
        }
      }
    }else{
      const ds=p.t==="b"?BD:p.t==="r"?RD:BD.concat(RD);
      for(const[df,dr]of ds){let ff=f+df,rr=r+dr;while(ff>=0&&ff<8&&rr>=0&&rr<8){const t=rr*8+ff,q=b[t];if(!q)out.push({from:i,to:t});else{if(q.c!==c)out.push({from:i,to:t});break;}ff+=df;rr+=dr;}}
    }
  }
  return out;
}
function applyMove(st,m){
  const b=st.b.slice(),p=b[m.from],c=p.c,captured=st.b[m.to];
  b[m.to]=m.promo?{t:m.promo,c}:p;b[m.from]=null;
  if(m.ep)b[m.to+(c==="w"?-8:8)]=null;
  if(m.castle){const home=c==="w"?0:7;if(m.castle==="K"){b[home*8+5]=b[home*8+7];b[home*8+7]=null;}else{b[home*8+3]=b[home*8];b[home*8]=null;}}
  const cast={...st.cast};
  if(p.t==="k"){if(c==="w"){cast.K=false;cast.Q=false;}else{cast.k=false;cast.q=false;}}
  const corners={0:"Q",7:"K",56:"q",63:"k"};
  if(corners[m.from]!=null)cast[corners[m.from]]=false;
  if(corners[m.to]!=null)cast[corners[m.to]]=false;
  return {b,turn:opp(c),cast,ep:m.dbl?(m.from+m.to)/2:null,half:(p.t==="p"||captured||m.ep)?0:st.half+1,full:st.full+(c==="b"?1:0)};
}
function legalMoves(st,from){const c=st.turn;return pseudoMoves(st,from).filter(m=>{const n=applyMove(st,m);return !attacked(n.b,kingSq(n.b,c),opp(c));});}
function inCheck(st){return attacked(st.b,kingSq(st.b,st.turn),opp(st.turn));}
function sanFor(st,m){
  const p=st.b[m.from];if(!p)return idxSq(m.from)+idxSq(m.to);
  const dest=idxSq(m.to),cap=!!st.b[m.to]||m.ep;let s;
  if(m.castle)s=m.castle==="K"?"O-O":"O-O-O";
  else{
    const L={p:"",n:"N",b:"B",r:"R",q:"Q",k:"K"}[p.t];let dis="";
    if(p.t!=="p"&&p.t!=="k"){
      const others=legalMoves(st).filter(x=>x.to===m.to&&x.from!==m.from&&st.b[x.from]&&st.b[x.from].t===p.t);
      if(others.length){const sameFile=others.some(x=>x.from%8===m.from%8),sameRank=others.some(x=>(x.from>>3)===(m.from>>3));dis=!sameFile?FILES[m.from%8]:!sameRank?String((m.from>>3)+1):idxSq(m.from);}
    }
    s=L+dis+(p.t==="p"&&cap?FILES[m.from%8]:"")+(cap?"x":"")+dest+(m.promo?"="+m.promo.toUpperCase():"");
  }
  const n=applyMove(st,m);if(inCheck(n))s+=legalMoves(n).length?"+":"#";
  return s;
}
const PIECE_VAL={p:1,n:3,b:3,r:5,q:9,k:0};
function materialDiff(b,c){let d=0;for(const p of b){if(p)d+=(p.c===c?1:-1)*PIECE_VAL[p.t];}return d;}
function nonPawnUnits(b){let u=0;for(const p of b){if(p&&p.t!=="p"&&p.t!=="k")u+=PIECE_VAL[p.t];}return u;}
function phaseOfState(st){const u=nonPawnUnits(st.b);let q=0;for(const p of st.b)if(p&&p.t==="q")q++;if(u<=24||(q===0&&u<=44))return "endgame";if(st.full<=10&&u>=46)return "opening";return "middlegame";}

/* ==========================================================================
   API + filters
   ========================================================================== */
async function api(path,opts={}){
  if(S.demo)return demoApi(path,opts);
  const res=await fetch(path,opts);let data=null;try{data=await res.json();}catch(e){}
  if(!res.ok){const err=new Error((data&&data.error)||("Request failed ("+res.status+")"));err.status=res.status;err.data=data;throw err;}
  return data;
}
function filtersQuery(extra={}){
  const f=S.filters,p=new URLSearchParams();
  if(["30","90","365"].includes(f.period))p.set("since",String(Math.floor(Date.now()/1000-Number(f.period)*86400)));
  else if(f.period==="custom"){if(f.since)p.set("since",f.since);if(f.until)p.set("until",f.until);}
  if(f.tcs&&f.tcs.length)p.set("time_classes",f.tcs.join(","));
  if(f.color&&f.color!=="all")p.set("color",f.color);
  if(f.ratedOnly)p.set("rated_only","1");
  Object.keys(extra).forEach(k=>p.set(k,extra[k]));
  return p.toString();
}
function filterLabel(){
  const f=S.filters,parts=[];
  if(f.period==="30")parts.push("Last 30 days");else if(f.period==="90")parts.push("Last 90 days");
  else if(f.period==="365")parts.push("Last 12 months");else if(f.period==="custom")parts.push((f.since||"…")+" → "+(f.until||"…"));
  else parts.push("All time");
  if(f.tcs&&f.tcs.length)parts.push(f.tcs.map(t=>t[0].toUpperCase()+t.slice(1)).join(" + "));
  if(f.color&&f.color!=="all")parts.push(f.color==="white"?"White only":"Black only");
  if(f.ratedOnly)parts.push("Rated");
  return parts.join(" · ");
}
function filterLabelFromServer(flt){
  if(!flt)return"";const parts=[];
  if(flt.since)parts.push("from "+new Date(flt.since*1000).toISOString().slice(0,10));
  if(flt.until)parts.push("to "+new Date(flt.until*1000).toISOString().slice(0,10));
  if(flt.time_classes&&flt.time_classes.length)parts.push(flt.time_classes.join("/"));
  if(flt.color&&flt.color!=="all")parts.push(flt.color);
  if(flt.rated_only)parts.push("rated only");
  return parts.join(" ")||"all games";
}
function jobScopeLabel(j){
  return filterLabelFromServer(j&&j.filters)+(j&&j.max_games?" · newest "+fmtInt(j.max_games):"");
}

/* ==========================================================================
   Charts — restrained, single-hue defaults, CSS-variable colours.
   ========================================================================== */
function lineChartSvg(opts){
  const series=(opts.series||[]).filter(s=>(s.points||[]).some(p=>p.y!=null));
  const W=620,H=opts.height||200,padL=42,padR=opts.endLabel?52:14,padT=12,padB=26;
  if(!series.length)return `<div class="empty">Not enough data yet</div>`;
  const all=series.flatMap(s=>s.points.filter(p=>p.y!=null));
  const xs=all.map(p=>p.x),ys=all.map(p=>Number(p.y));
  let xMin=Math.min(...xs),xMax=Math.max(...xs);if(xMin===xMax){xMin-=1;xMax+=1;}
  let yMin=opts.yMin!=null?opts.yMin:Math.min(...ys),yMax=opts.yMax!=null?opts.yMax:Math.max(...ys);
  if(opts.yMin==null&&opts.yMax==null){const pad=(yMax-yMin)*.12||1;yMin-=pad;yMax+=pad;}
  if(yMax===yMin)yMax=yMin+1;
  const X=x=>padL+(x-xMin)/(xMax-xMin)*(W-padL-padR),Y=y=>padT+(1-(y-yMin)/(yMax-yMin))*(H-padT-padB);
  let out=`<svg viewBox="0 0 ${W} ${H}" class="chart-svg" role="img">`;
  const ticks=opts.yTicks||4;
  for(let i=0;i<=ticks;i++){const yv=yMin+(yMax-yMin)*i/ticks,yy=Y(yv);
    out+=`<line x1="${padL}" y1="${yy.toFixed(1)}" x2="${W-padR}" y2="${yy.toFixed(1)}" class="grid-line"/>`;
    out+=`<text x="${padL-6}" y="${(yy+3.5).toFixed(1)}" text-anchor="end" class="axis-label">${esc(opts.yFmt?opts.yFmt(yv):yv.toFixed(Math.abs(yv)>=100?0:1))}</text>`;}
  const xt=Math.min(opts.xTicks||5,Math.max(2,xs.length));
  if(opts.xFmt)for(let i=0;i<xt;i++){const xv=xMin+(xMax-xMin)*i/(xt-1),xx=X(xv);
    out+=`<text x="${xx.toFixed(1)}" y="${H-8}" text-anchor="${i===0?"start":i===xt-1?"end":"middle"}" class="axis-label">${esc(opts.xFmt(xv))}</text>`;}
  series.forEach((s,si)=>{
    const pts=s.points.filter(p=>p.y!=null);if(!pts.length)return;
    const col=s.color||"var(--ch-1)";
    if(s.area){const d="M "+pts.map(p=>`${X(p.x).toFixed(1)} ${Y(+p.y).toFixed(1)}`).join(" L ")+` L ${X(pts[pts.length-1].x).toFixed(1)} ${Y(yMin).toFixed(1)} L ${X(pts[0].x).toFixed(1)} ${Y(yMin).toFixed(1)} Z`;
      out+=`<path d="${d}" style="fill:${col}" opacity="0.08"/>`;}
    if(pts.length>1)out+=`<polyline points="${pts.map(p=>`${X(p.x).toFixed(1)},${Y(+p.y).toFixed(1)}`).join(" ")}" fill="none" style="stroke:${col}" stroke-width="${s.width||1.8}" stroke-linejoin="round" stroke-linecap="round" ${s.dash?'stroke-dasharray="5 4"':""}/>`;
    const r=pts.length>40?0:(s.dot||0);
    if(r>0)pts.forEach(p=>{out+=`<circle cx="${X(p.x).toFixed(1)}" cy="${Y(+p.y).toFixed(1)}" r="${r}" style="fill:${col}"><title>${esc((s.name||"")+": "+(s.fmt?s.fmt(p.y):(+p.y).toFixed(1))+(p.tip?" · "+p.tip:""))}</title></circle>`;});
    if(opts.endLabel){const lp=pts[pts.length-1];out+=`<text x="${(X(lp.x)+6).toFixed(1)}" y="${(Y(+lp.y)+3.5).toFixed(1)}" style="fill:${col}" font-size="10.5" font-weight="700">${esc(s.fmt?s.fmt(lp.y):(+lp.y).toFixed(0))}</text>`;}
  });
  (opts.markers||[]).forEach(m=>{out+=`<circle cx="${X(m.x).toFixed(1)}" cy="${Y(m.y).toFixed(1)}" r="3.5" style="fill:${m.color||"var(--ch-6)"}"><title>${esc(m.tip||"")}</title></circle>`;});
  return out+"</svg>";
}
function barChartSvg(items,opts={}){
  const W=620,H=opts.height||190,padL=36,padR=10,padT=16,padB=30;
  if(!items.length)return `<div class="empty">No data</div>`;
  const maxV=opts.yMax||Math.max(1,...items.map(i=>Number(i.value)||0))*1.12;
  const bw=(W-padL-padR)/items.length;
  let out=`<svg viewBox="0 0 ${W} ${H}" class="chart-svg" role="img">`;
  for(let i=0;i<=4;i++){const yv=maxV*i/4,yy=padT+(1-i/4)*(H-padT-padB);
    out+=`<line x1="${padL}" y1="${yy.toFixed(1)}" x2="${W-padR}" y2="${yy.toFixed(1)}" class="grid-line"/>`;
    out+=`<text x="${padL-6}" y="${(yy+3.5).toFixed(1)}" text-anchor="end" class="axis-label">${esc(opts.yFmt?opts.yFmt(yv):yv.toFixed(maxV<=12?1:0))}</text>`;}
  items.forEach((it,i)=>{
    const v=Number(it.value)||0,h=(H-padT-padB)*(v/maxV);
    const x=padL+i*bw+bw*.16,w=bw*.68,y=padT+(H-padT-padB)-h,col=it.color||opts.color||"var(--ch-1)";
    out+=`<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${w.toFixed(1)}" height="${Math.max(1,h).toFixed(1)}" rx="2" style="fill:${col}" opacity="${it.dim?.3:.85}"><title>${esc(it.label+": "+(opts.tipFmt?opts.tipFmt(v):v))}</title></rect>`;
    if(opts.values!==false)out+=`<text x="${(x+w/2).toFixed(1)}" y="${(y-4).toFixed(1)}" text-anchor="middle" class="axis-label" font-weight="700">${esc(opts.valFmt?opts.valFmt(v):(v?v.toFixed(0):""))}</text>`;
    out+=`<text x="${(x+w/2).toFixed(1)}" y="${H-10}" text-anchor="middle" class="axis-label">${esc(it.label)}</text>`;
  });
  return out+"</svg>";
}
function stackedBarSvg(segs){
  const total=segs.reduce((a,s)=>a+(+s.value||0),0)||1;let x=0,out="";
  segs.forEach(s=>{const v=+s.value||0;if(!v)return;const w=100*v/total;
    out+=`<span style="width:${w.toFixed(2)}%;background:${s.color}" title="${esc(s.label+": "+v+" ("+w.toFixed(1)+"%)")}"></span>`;x+=w;});
  return `<div class="qbar">${out}</div>`;
}
function radarSvg(items,opts={}){
  const size=opts.size||400,n=items.length;if(!n)return"";
  const cx=size/2,cy=size/2+2,R=size*.30;
  const ang=i=>-Math.PI/2+i*2*Math.PI/n,pt=(i,r)=>[cx+Math.cos(ang(i))*r,cy+Math.sin(ang(i))*r];
  let out=`<svg viewBox="-64 -20 ${size+128} ${size+40}" class="chart-svg" role="img" aria-label="Radar chart">`;
  [20,40,60,80,100].forEach(rv=>{out+=`<polygon points="${items.map((_,i)=>pt(i,R*rv/100).map(v=>v.toFixed(1)).join(",")).join(" ")}" fill="none" class="grid-line" ${rv===100?'stroke-width="1.4"':""}/>`;});
  items.forEach((it,i)=>{const[x,y]=pt(i,R);out+=`<line x1="${cx}" y1="${cy}" x2="${x.toFixed(1)}" y2="${y.toFixed(1)}" class="grid-line"/>`;});
  out+=`<polygon points="${items.map((it,i)=>pt(i,R*clamp(it.score,0,100)/100).map(v=>v.toFixed(1)).join(",")).join(" ")}" style="fill:var(--green);fill-opacity:.12;stroke:var(--green)" stroke-width="2" stroke-linejoin="round"/>`;
  items.forEach((it,i)=>{const[x,y]=pt(i,R*clamp(it.score,0,100)/100);out+=`<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="3" style="fill:var(--green)"/>`;});
  items.forEach((it,i)=>{const[x,y]=pt(i,R+15),cos=Math.cos(ang(i));
    const anchor=Math.abs(cos)<.25?"middle":cos>0?"start":"end";
    const dy=Math.sin(ang(i))>.55?10:Math.sin(ang(i))<-.55?-14:0;
    out+=`<text x="${x.toFixed(1)}" y="${(y+dy).toFixed(1)}" text-anchor="${anchor}" style="fill:var(--text-2)" font-size="11" font-weight="650">${esc(it.axis)}</text>`;
    out+=`<text x="${x.toFixed(1)}" y="${(y+dy+13).toFixed(1)}" text-anchor="${anchor}" style="fill:var(--green)" font-size="10.5" font-weight="750">${fmtNum(it.score,0)}</text>`;});
  return out+"</svg>";
}
function indexScaleSvg(score){
  const W=330,H=44,x=v=>8+clamp(v,0,100)/100*(W-16);
  const ticks=[[15,"D"],[35,"C"],[55,"B"],[75,"A"],[85,"S"]];
  let out=`<svg viewBox="0 0 ${W} ${H}" class="index-scale" role="img" aria-label="Index scale">`;
  out+=`<line x1="8" y1="24" x2="${W-8}" y2="24" class="grid-line" stroke-width="2"/>`;
  ticks.forEach(([v,l])=>{out+=`<line x1="${x(v).toFixed(1)}" y1="19" x2="${x(v).toFixed(1)}" y2="29" class="grid-line" stroke-width="1.4"/><text x="${x(v).toFixed(1)}" y="41" text-anchor="middle" class="axis-label">${l}</text>`;});
  const mx=x(score);
  out+=`<polygon points="${(mx-5).toFixed(1)},10 ${(mx+5).toFixed(1)},10 ${mx.toFixed(1)},19" style="fill:var(--green)"/>`;
  out+=`<line x1="${mx.toFixed(1)}" y1="19" x2="${mx.toFixed(1)}" y2="29" style="stroke:var(--green)" stroke-width="2.4"/>`;
  return out+"</svg>";
}
function chartLegend(series){return `<div class="chart-legend">${series.map(s=>`<span class="legend-item"><span class="legend-dot" style="background:${s.color}"></span>${esc(s.name)}</span>`).join("")}</div>`;}

/* ==========================================================================
   Board rendering (grid + SVG arrow overlay + legal dots + check ring)
   ========================================================================== */
function pieceImg(c,t){return `<img class="pc" src="pieces/${c}${t.toUpperCase()}.svg" alt="" draggable="false">`;}
function arrowSvg(arrows,orient){
  const cx=i=>{const f=i%8,r=i>>3;return [(orient==="white"?f:7-f)+.5,(orient==="white"?7-r:r)+.5];};
  let defs="",body="";
  arrows.forEach((a,ai)=>{
    const f=sqIdx(a.from),t=sqIdx(a.to);if(f<0||t<0)return;
    const[x1,y1]=cx(f),[x2,y2]=cx(t);
    const dx=x2-x1,dy=y2-y1,len=Math.hypot(dx,dy)||1,ux=dx/len,uy=dy/len;
    const knight=(Math.abs(dx)===1&&Math.abs(dy)===2)||(Math.abs(dx)===2&&Math.abs(dy)===1);
    const trim=knight?.18:.30;
    const ex=x2-ux*trim,ey=y2-uy*trim,col=a.color||"var(--green)";
    const mid="ah"+ai;
    defs+=`<marker id="${mid}" viewBox="0 0 10 10" refX="7.5" refY="5" markerWidth="3.6" markerHeight="3.6" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" style="fill:${col}"/></marker>`;
    if(knight){
      // Lichess-style knight arrow: long leg first, rounded 90-degree turn, then the short leg into the target.
      const vertical=Math.abs(dy)>Math.abs(dx);
      const elbow=vertical?[x1,y2]:[x2,y1];
      const l1=Math.abs(vertical?dy:dx),l2=Math.hypot(ex-elbow[0],ey-elbow[1])||1;
      const rr=Math.min(.20,l1/2,l2/2);
      const c1=[elbow[0]-(vertical?0:Math.sign(dx)*rr),elbow[1]-(vertical?Math.sign(dy)*rr:0)];
      const c2=[elbow[0]+(vertical?Math.sign(ex-elbow[0])*rr:0),elbow[1]+(vertical?0:Math.sign(ey-elbow[1])*rr)];
      body+=`<path d="M${x1} ${y1} L${c1[0].toFixed(3)} ${c1[1].toFixed(3)} Q${elbow[0]} ${elbow[1]} ${c2[0].toFixed(3)} ${c2[1].toFixed(3)} L${ex.toFixed(3)} ${ey.toFixed(3)}" fill="none" style="stroke:${col}" stroke-width=".17" stroke-linejoin="round" stroke-linecap="round" marker-end="url(#${mid})" opacity=".85"/>`;
    }
    else body+=`<line x1="${x1}" y1="${y1}" x2="${ex.toFixed(2)}" y2="${ey.toFixed(2)}" style="stroke:${col}" stroke-width=".17" stroke-linecap="round" marker-end="url(#${mid})" opacity=".85"/>`;
  });
  return `<svg class="arrows" viewBox="0 0 8 8" preserveAspectRatio="none"><defs>${defs}</defs>${body}</svg>`;
}
function renderBoard(fen,opts={}){
  const st=parseFen(fen),orient=opts.orientation==="black"?"black":"white";
  const ranks=orient==="white"?[7,6,5,4,3,2,1,0]:[0,1,2,3,4,5,6,7];
  const files=orient==="white"?[0,1,2,3,4,5,6,7]:[7,6,5,4,3,2,1,0];
  const hl=opts.highlights||{},dots=opts.dots||[],last=opts.lastMove||[];
  const checkSq=(opts.check&&inCheck(st))?kingSq(st.b,st.turn):-1;
  let cells="";
  ranks.forEach((rk,ri)=>files.forEach((fl,fi)=>{
    const i=rk*8+fl,sq=idxSq(i),p=st.b[i];
    let cls="sq "+((fl+rk)%2?"light":"dark");
    if(last.includes(sq))cls+=" last";
    if(hl[sq])cls+=" "+hl[sq];
    if(i===checkSq)cls+=" check";
    if(dots.includes(i))cls+=p?" cap-dot":" dot";
    if(opts.badge&&opts.badge.sq===sq)cls+=" verdict lab-"+esc(opts.badge.label);
    let inner="";
    if(opts.coords!==false){if(ri===7)inner+=`<span class="co f">${FILES[fl]}</span>`;if(fi===0)inner+=`<span class="co r">${rk+1}</span>`;}
    if(p)inner+=pieceImg(p.c,p.t);
    if(opts.badge&&opts.badge.sq===sq&&opts.badge.label)inner+=`<span class="sq-verdict" title="${esc(labelName(opts.badge.label))}">${esc((LABELS[opts.badge.label]||{}).sym||"")}</span>`;
    cells+=`<div class="${cls}" data-sq="${sq}">${inner}</div>`;
  }));
  const overlay=(opts.arrows&&opts.arrows.length)?arrowSvg(opts.arrows,orient):"";
  const click=opts.clickHandler?` onclick="${opts.clickHandler}(event)"`:"";
  const attrs=` data-orientation="${orient}"${opts.boardId?` data-board="${esc(opts.boardId)}"`:""}${opts.drag?` data-drag="${esc(opts.drag)}"`:""}`;
  return `<div class="board${opts.clickHandler?" clickable":""}${opts.drag?" draggable":""}"${attrs}${click}>${cells}${overlay}</div>`;
}

/* ==========================================================================
   Shell: nav, theme, user switcher, topbar
   ========================================================================== */
function initStatic(){
  Object.keys(ICONS).forEach(k=>{const el=$(`.nav-ico[data-ico="${k}"]`);if(el)el.innerHTML=ICONS[k];});
  $$(".nav-item").forEach(b=>b.addEventListener("click",()=>setTab(b.dataset.tab)));
  $("#brandHome").addEventListener("click",()=>{if(S.profile)setTab("overview");});
  $("#btnNewAnalysis").addEventListener("click",openAnalysisModal);
  const btnCustomPgn=$("#btnCustomPgn");if(btnCustomPgn)btnCustomPgn.addEventListener("click",openCustomPgnModal);
  $("#btnTheme").addEventListener("click",()=>setTheme(S.theme==="light"?"dark":"light"));
  $("#userChip").addEventListener("click",e=>{e.stopPropagation();toggleUserMenu();});
  $("#btnResetFilters").addEventListener("click",resetFilters);
  document.addEventListener("click",e=>{if(S.userMenuOpen&&!e.target.closest("#userSwitch"))closeUserMenu();});
  document.addEventListener("keydown",onGlobalKey);
  if(window.BoardFX){BoardFX.registerDrag("play",playDragProvider);BoardFX.registerDrag("puzzle",puzzleDragProvider);}
  setTheme(S.theme,true);
  initFilterControls();
}
function setTheme(t,silent){
  S.theme=t;document.documentElement.dataset.theme=t;localStorage.setItem("cs_theme",t);
  $("#btnTheme").innerHTML=icon(t==="light"?"moon":"sun");
  if(!silent)toast(t==="light"?"Light theme":"Dark theme");
}
function initFilterControls(){
  const f=S.filters;
  $("#fPeriod").value=f.period;$("#fSince").value=f.since||"";$("#fUntil").value=f.until||"";
  $("#fSince").classList.toggle("hidden",f.period!=="custom");$("#fUntil").classList.toggle("hidden",f.period!=="custom");
  $("#fColor").value=f.color||"all";$("#fRated").checked=!!f.ratedOnly;
  $$("#fTimeClasses .chip").forEach(c=>c.classList.toggle("active",(f.tcs||[]).includes(c.dataset.tc)));
  $("#fPeriod").onchange=e=>{S.filters.period=e.target.value;$("#fSince").classList.toggle("hidden",S.filters.period!=="custom");$("#fUntil").classList.toggle("hidden",S.filters.period!=="custom");if(S.filters.period!=="custom")applyFilters();};
  const onDate=()=>{S.filters.since=$("#fSince").value;S.filters.until=$("#fUntil").value;if(S.filters.since&&S.filters.until)applyFilters();};
  $("#fSince").onchange=onDate;$("#fUntil").onchange=onDate;
  $$("#fTimeClasses .chip").forEach(c=>c.onclick=()=>{const tc=c.dataset.tc;S.filters.tcs=S.filters.tcs||[];S.filters.tcs=S.filters.tcs.includes(tc)?S.filters.tcs.filter(x=>x!==tc):[...S.filters.tcs,tc];c.classList.toggle("active",S.filters.tcs.includes(tc));applyFilters();});
  $("#fColor").onchange=e=>{S.filters.color=e.target.value;applyFilters();};
  $("#fRated").onchange=e=>{S.filters.ratedOnly=e.target.checked;applyFilters();};
}
async function applyFilters(){saveFilters();if(!S.user||S.demo)return;S.reportKey=null;S.reportMd=null;await loadProfileForUser();}
function resetFilters(){S.filters={period:"all",since:"",until:"",tcs:[],color:"all",ratedOnly:true};saveFilters();initFilterControls();applyFilters();}
function setTab(tab){if(!S.profile||S.tab===tab)return;S.tab=tab;localStorage.setItem("cs_tab",tab);updateNav();renderView();window.scrollTo({top:0,behavior:"smooth"});}
function updateNav(){$$(".nav-item").forEach(b=>b.classList.toggle("active",b.dataset.tab===S.tab));}
function updateUserChip(){
  const p=S.profile;
  if(p){const o=p.overview,m=p.meta;
    $("#userAvatar").textContent=(m.username||"?").slice(0,2);
    $("#userName").textContent=m.username;
    $("#userSub").textContent=S.demo?"Demo dataset":`${o.grade} · Index ${fmtNum(o.skill_index,0)} · ${o.games_analyzed} games`;
    $("#puzzleCount").textContent=(p.tactics.practice||[]).length||"";
  }else{
    $("#userAvatar").textContent=(S.user||"?").slice(0,1).toUpperCase();
    $("#userName").textContent=S.user||"No player yet";
    $("#userSub").textContent=S.offline?"Server offline":"Not analyzed yet";
    $("#puzzleCount").textContent="";
  }
}
function toggleUserMenu(){S.userMenuOpen?closeUserMenu():openUserMenu();}
function openUserMenu(){
  const m=$("#userMenu");
  const rows=S.users.map(u=>`<button class="um-item ${u.username.toLowerCase()===S.user.toLowerCase()?"active":""}" onclick="openUser('${esc(u.username)}')"><span>${esc(u.username)}</span><span class="um-sub">${u.analyzed||0}/${u.games}</span></button>`).join("");
  m.innerHTML=(rows||`<div class="um-item muted">No cached players yet</div>`)+
    `<div class="um-sep"></div>
     <button class="um-item" onclick="closeUserMenu();openAnalysisModal()">＋ New analysis…</button>
     <button class="um-item" onclick="closeUserMenu();openCustomPgnModal()">＋ Analyze a PGN (one-off)…</button>
     ${S.demo?`<button class="um-item" onclick="exitDemo()">Exit demo</button>`:`<button class="um-item" onclick="enterDemo()">Explore demo profile</button>`}`;
  m.classList.remove("hidden");S.userMenuOpen=true;$("#userChip").setAttribute("aria-expanded","true");
}
function closeUserMenu(){$("#userMenu").classList.add("hidden");S.userMenuOpen=false;$("#userChip").setAttribute("aria-expanded","false");}
function updateScopeInfo(){
  const el=$("#scopeInfo"),flt=$("#filters");
  flt.classList.toggle("disabled",!!S.demo);
  if(S.demo&&S.profile){el.innerHTML=`<div class="scope-title">${esc(S.profile.meta.username)} <span class="pill pill-amber">Demo dataset</span></div><div class="scope-sub">Seeded classic games · filters disabled · start the server for real analysis</div>`;return;}
  if(S.job&&(S.job.status==="running"||S.job.status==="queued")&&!S.jobHidden){
    el.innerHTML=`<div class="scope-title">Analyzing ${esc(S.job.username)}</div><div class="scope-sub">${esc(jobScopeLabel(S.job))}</div>`;return;}
  if(S.customJob&&(S.customJob.status==="running"||S.customJob.status==="queued")&&!S.customJobHidden){
    const cp=presetInfo()[S.customJob.preset]||{label:S.customJob.preset};
    el.innerHTML=`<div class="scope-title">One-off PGN <span class="pill pill-blue">${esc(cp.label||S.customJob.preset)}</span></div><div class="scope-sub">${esc(S.customJob.white||S.customJob.username||"Game")} vs ${esc(S.customJob.black||"")} · analysing ${esc(S.customJob.user_color==="black"?"Black":"White")}'s side</div>`;return;}
  if(!S.profile){el.innerHTML=`<div class="scope-title">Deep Chess.com analysis</div><div class="scope-sub">Local Stockfish · 15-skill profile · training plan</div>`;return;}
  const m=S.profile.meta;
  const partial=m.history_complete===false?` <span class="pill pill-amber" title="Only the monthly archives needed for your selections are cached locally — the full Chess.com history was not downloaded">partial history · ${fmtInt(m.cached_months)}/${fmtInt(m.archives_total)} months cached</span>`:"";
  el.innerHTML=`<div class="scope-title">${esc(m.username)} <span class="pill">${esc(m.filter_label)}</span>${partial}</div>
  <div class="scope-sub">${m.games_analyzed}/${m.games_selected} games · ${fmtInt(m.user_moves_analyzed)} moves · ${esc(m.engine)} d${(m.base_depths||[]).join("/d")||"?"}→d${(m.critical_depths||[]).join("/d")||"?"} · ${esc(m.date_from||"?")} → ${esc(m.date_to||"?")}</div>`;
}
function updateJobChip(){
  const chip=$("#jobChip");
  let j=S.job,custom=false;
  if(!j||!S.jobHidden||!["running","queued","failed"].includes(j.status)){
    if(S.customJob&&S.customJobHidden&&["running","queued","failed"].includes(S.customJob.status)){j=S.customJob;custom=true;}
    else{chip.classList.add("hidden");return;}
  }
  chip.classList.remove("hidden");chip.classList.toggle("failed",j.status==="failed");
  const p=j.progress||{},pct=custom?Math.round(Number(p.pct||0)):(p.total?Math.round(100*(p.done||0)/p.total):0);
  chip.innerHTML=`<span class="pulse"></span>${j.status==="failed"?"Analysis failed":(custom?"Analyzing PGN":"Analyzing "+esc(j.username))+" · "+pct+"%"}`;
  chip.onclick=()=>{if(custom){S.customJobHidden=false;}else{S.jobHidden=false;}render();};
}

/* ==========================================================================
   Boot & data loading
   ========================================================================== */
async function boot(){
  try{
    const u=new URLSearchParams(location.search);
    if(u.get("user")){S.user=u.get("user");S._forcedUser=true;}
    if(u.get("tab")&&VIEWS[u.get("tab")])S.tab=u.get("tab");
    if(u.get("preset")&&["quick","standard","deep","extreme"].includes(u.get("preset")))S.setup.preset=u.get("preset");
    if(u.get("demo")==="1"){initStatic();enterDemo();return;}
  }catch(e){}
  initStatic();
  try{
    S.health=await api("/api/health");S.offline=false;
    $("#engineStatusText").textContent=S.health.engine?"Stockfish ready":"Engine downloads on first run";
    $(".engine-status .dot").classList.toggle("bad",!S.health.engine);
  }catch(e){
    S.offline=true;$("#engineStatusText").textContent="Server offline";$(".engine-status .dot").classList.add("bad");
    updateUserChip();updateScopeInfo();render();return;
  }
  try{const u=await api("/api/users");S.users=u.users||[];}catch(e){S.users=[];}
  try{
    const jr=await api("/api/jobs?username="+encodeURIComponent(S.user));
    const active=(jr.jobs||[]).find(j=>j.status==="running"||j.status==="queued");
    if(active){S.job=active;render();startJobPolling(active.job_id);return;}
    if(jr.active){
      try{
        const aj=await api("/api/jobs/"+jr.active);
        if(aj&&aj.kind==="custom"&&(aj.status==="running"||aj.status==="queued")){
          S.customJob=aj;S.customJobHidden=false;updateUserChip();render();startCustomJobPolling(aj.job_id);return;
        }
      }catch(e2){}
    }
  }catch(e){}
  if(S.users.length&&!S._forcedUser){
    const stored=localStorage.getItem("cs_user");
    S.user=(stored&&S.users.some(u=>u.username.toLowerCase()===stored.toLowerCase()))?stored:S.users[0].username;
  }
  updateUserChip();
  await loadProfileForUser(true);
}
let _profileReq=0,_gamesReq=0;
async function loadProfileForUser(initial=false){
  if(S.demo)return;
  const req=++_profileReq,user=S.user;
  S.loading=true;
  if(initial)$("#view").innerHTML=`<div class="loading-wrap"><span class="spinner"></span> Loading profile…</div>`;
  updateScopeInfo();
  let profile=null;
  if(user){try{profile=await api(`/api/profile/${encodeURIComponent(user)}?${filtersQuery({compare:"1"})}`);}catch(e){profile=null;}}
  if(req!==_profileReq||S.user!==user)return;
  S.loading=false;
  if(profile&&profile.meta.games_analyzed>0){
    S.profile=profile;localStorage.setItem("cs_user",S.user);S.games=null;S.pz=null;
    loadSolved();updateUserChip();updateScopeInfo();
    if(!VIEWS[S.tab])S.tab="overview";
    updateNav();renderView();loadGamesList();
    if(profile.meta.analysis_coverage<1){
      const sel=Number(profile.meta.games_selected)||0,an=Number(profile.meta.games_analyzed)||0;
      setBanner(`Analysis coverage: ${an} of ${sel} cached games matching these filters are analyzed (${(100*profile.meta.analysis_coverage).toFixed(0)}%) — ${sel-an} more are already cached. <button class="btn btn-sm btn-soft" style="margin-left:8px" onclick="openAnalysisModal({fromFilters:true,maxGames:${sel}})">Analyze remaining</button>`,"warn");
    }
    else setBanner("");
  }else{
    S.profile=null;S.games=null;S.pz=null;setBanner("");
    updateUserChip();updateScopeInfo();renderView();
  }
}
async function loadGamesList(){
  const req=++_gamesReq,user=S.user;
  try{
    const data=await api(`/api/games/${encodeURIComponent(user)}?${filtersQuery()}`);
    if(req!==_gamesReq||S.user!==user)return;
    S.games=data;if(S.tab==="games"&&S.profile)renderView();
  }catch(e){if(req===_gamesReq&&S.user===user)S.games=null;}
}
async function openUser(username){
  closeUserMenu();
  if(S.demo&&username!=="DemoPlayer"){S.demo=false;S.demoData=null;}
  S.user=username;localStorage.setItem("cs_user",username);
  S.profile=null;S.games=null;S.pz=null;
  S.gamesView={result:"all",timeClass:"all",opening:"all",search:"",analyzedOnly:false,sort:"date_desc",limit:100};
  await loadProfileForUser(true);
}

/* ==========================================================================
   Render dispatcher (focus-preserving)
   ========================================================================== */
function render(){
  updateJobChip();
  if(S.offline&&!S.demo){updateScopeInfo();renderOffline();return;}
  if(S.job&&["running","queued","failed","cancelled"].includes(S.job.status)&&!S.jobHidden){updateScopeInfo();renderProgress();return;}
  if(S.customJob&&["running","queued","failed","cancelled"].includes(S.customJob.status)&&!S.customJobHidden){updateScopeInfo();renderCustomProgress();return;}
  if(!S.profile){updateScopeInfo();renderLanding();return;}
  updateScopeInfo();renderView();
}
function renderView(){
  const p=S.profile;if(!p){render();return;}
  const fn=VIEWS[S.tab]||VIEWS.overview,root=$("#view");
  const ae=document.activeElement,aid=ae&&ae.id,selStart=ae&&ae.selectionStart,selEnd=ae&&ae.selectionEnd;
  const quiet=!!S._quietRender;
  root.classList.toggle("no-anim",quiet);
  try{root.innerHTML=fn(p);}
  catch(e){console.error(e);root.innerHTML=`<div class="card"><div class="empty"><div class="big">${icon("alert")}</div><div>Could not render this section: ${esc(e.message)}</div></div></div>`;}
  updateNav();updateJobChip();
  if(aid){const el=document.getElementById(aid);if(el){el.focus();try{if(selStart!=null)el.setSelectionRange(selStart,selEnd);}catch(e){}}}
  if(S.tab==="report")ensureReport();
  if(S.tab==="puzzles")updatePuzzleBoard();
  if(S.tab==="play")playAfterRender();
}
function renderViewQuiet(){if(S._quietRender){renderView();return;}S._quietRender=true;try{renderView();}finally{S._quietRender=false;}}

/* ---------- shared render helpers ---------- */
const kpi=(label,value,sub,o={})=>`<div class="kpi"><div class="kpi-top"><span class="kpi-label">${label}</span>${o.ico?`<span class="kpi-ico">${icon(o.ico)}</span>`:""}</div><div class="kpi-value ${o.vc||""}">${value}</div>${sub?`<div class="kpi-sub">${sub}</div>`:""}</div>`;
const sec=(title,sub,right="")=>`<div class="sec-head"><div><h2 class="sec-title">${title}</h2>${sub?`<div class="sec-sub">${sub}</div>`:""}</div>${right}</div>`;
const card=(inner,cls="")=>`<div class="card ${cls}">${inner}</div>`;
function tbl(heads,rows){
  const hs=heads.map(h=>typeof h==="string"?{t:h}:h);
  return `<div class="tbl-wrap"><table class="tbl"><thead><tr>${hs.map(h=>`<th${h.num?' class="num"':""}>${h.t}</th>`).join("")}</tr></thead><tbody>${rows||`<tr><td colspan="${hs.length}" class="empty-cell">No data in this selection</td></tr>`}</tbody></table></div>`;
}
const barRow=(label,score,o={})=>`<div class="bar-row"><div class="bl" title="${esc(label)}">${esc(label)}</div><div class="bar"><div class="bar-fill ${o.cls||""}" style="width:${clamp((score==null?0:score)/(o.max||100)*100,0,100).toFixed(1)}%"></div></div><div class="bv">${o.value!=null?o.value:fmtNum(score,0)}</div></div>`;
const STATE_NAMES={winning:"Winning (80–100%)",better:"Better (60–80%)",balanced:"Balanced (40–60%)",worse:"Worse (20–40%)",losing:"Losing (0–20%)"};

/* ==========================================================================
   Landing / setup / offline / demo entry
   ========================================================================== */
const FALLBACK_PRESETS={
  quick:{label:"Quick",base_depth:8,critical_depth:12,desc:"Fast first look."},
  standard:{label:"Standard",base_depth:10,critical_depth:14,desc:"Balanced accuracy and speed."},
  deep:{label:"Deep",base_depth:12,critical_depth:16,desc:"Recommended for serious profiling."},
  extreme:{label:"Extreme",base_depth:14,critical_depth:19,desc:"Maximum verification. Slow."},
};
function presetInfo(){return (S.health&&S.health.presets)||FALLBACK_PRESETS;}
function setupFormHtml(){
  const presets=presetInfo(),order=["quick","standard","deep","extreme"];
  const cards=order.filter(k=>presets[k]).map(k=>{const p=presets[k];
    return `<button type="button" class="preset-card ${S.setup.preset===k?"active":""}" data-preset="${k}" onclick="selectPreset('${k}',this)">
      <div class="preset-name">${esc(p.label)}</div><div class="preset-depth">d${p.base_depth} → d${p.critical_depth}</div><div class="preset-desc">${esc(p.desc||"")}</div></button>`;}).join("");
  const st=S.setup;
  const maxVal=st.maxGames==null?"":String(st.maxGames);
  const countChips=[["10","10"],["25","25"],["50","50"],["100","100"],["250","250"],["","All"]].map(([v,l])=>
    `<button type="button" class="chip ${maxVal===v?"active":""}" data-count="${v}" onclick="pickSetupCount(this)" title="${v?`Analyze the last ${v} matching games`:"Analyze all matching games in scope"}">${l}</button>`).join("");
  const period=["all","30","90","365","custom"].includes(st.period)?st.period:"all";
  const advHidden=st.advanced?"":"hidden";
  return `
  <div class="setup-row">
    <div class="field">
      <label class="fl" for="setupUser">Chess.com username</label>
      <input class="input" id="setupUser" type="text" placeholder="e.g. magnuscarlsen" value="${esc(S.user==="DemoPlayer"?"":S.user||"")}" autocomplete="off" spellcheck="false" oninput="onSetupInput(this)" />
      <div class="setup-opts">
        <span class="small muted">Max recent games</span>
        <input class="ctl setup-max" id="setupMaxGames" type="number" min="1" step="1" placeholder="All" value="${esc(maxVal)}" title="Only analyze the newest N matching games. Leave empty to analyze every matching game." oninput="onSetupMaxInput(this)" />
        <div class="chip-group setup-count-chips" id="setupCountChips" title="Quick pick for max recent games">${countChips}</div>
      </div>
      <div class="setup-opts">
        <select class="ctl" id="setupPeriod" onchange="onSetupPeriodChange(this)" title="Time period">
          <option value="all" ${period==="all"?"selected":""}>All time</option>
          <option value="30" ${period==="30"?"selected":""}>Last 30 days</option>
          <option value="90" ${period==="90"?"selected":""}>Last 90 days</option>
          <option value="365" ${period==="365"?"selected":""}>Last 12 months</option>
          <option value="custom" ${period==="custom"?"selected":""}>Custom dates…</option>
        </select>
        <span class="small muted">Newest games are fetched first — older months are only downloaded if needed.</span>
      </div>
      <div class="setup-adv-bar">
        <button type="button" class="btn btn-ghost btn-sm" id="btnSetupAdvanced" onclick="toggleSetupAdvanced(this)" aria-expanded="${st.advanced?"true":"false"}">Advanced mode ${st.advanced?"▴":"▾"}</button>
        <span class="small muted" id="setupAdvSummary"></span>
      </div>
      <div id="setupAdvanced" class="setup-advanced ${advHidden}">
        <div class="adv-grid">
          <div>
            <label class="fl" for="setupSince">From date <span class="muted">UTC · optional</span></label>
            <input type="date" id="setupSince" class="ctl ctl-date" value="${esc(st.since||"")}" onchange="onSetupDateChange(this)" />
          </div>
          <div>
            <label class="fl" for="setupUntil">To date <span class="muted">UTC · optional</span></label>
            <input type="date" id="setupUntil" class="ctl ctl-date" value="${esc(st.until||"")}" onchange="onSetupDateChange(this)" />
          </div>
        </div>
        <div class="adv-row">
          <div>
            <div class="fl">Time controls <span class="muted">none = all</span></div>
            <div class="chip-group" id="setupTC" title="Time controls (none = all)">
              ${["bullet","blitz","rapid","daily"].map(tc=>`<button type="button" class="chip ${st.tcs.includes(tc)?"active":""}" data-tc="${tc}" onclick="toggleSetupTc(this)">${tc[0].toUpperCase()+tc.slice(1)}</button>`).join("")}
            </div>
          </div>
          <div>
            <label class="fl" for="setupColor">Colour</label>
            <select class="ctl" id="setupColor" onchange="onSetupInput(this)" style="width:100%">
              <option value="all" ${st.color==="all"?"selected":""}>Both colours</option>
              <option value="white" ${st.color==="white"?"selected":""}>White only</option>
              <option value="black" ${st.color==="black"?"selected":""}>Black only</option>
            </select>
          </div>
        </div>
        <div class="adv-checks">
          <label class="ctl-check"><input type="checkbox" id="setupRated" ${st.rated!==false?"checked":""} onchange="onSetupInput(this)" /><span>Rated only</span></label>
          <label class="ctl-check" title="Ignore cached engine results and analyze every selected game again"><input type="checkbox" id="setupRefresh" ${st.refresh?"checked":""} onchange="onSetupInput(this)" /><span>Re-analyze games even if already analyzed</span></label>
        </div>
        <div class="small muted">Picking a date switches the period to custom (UTC, inclusive). <a href="#" onclick="event.preventDefault();resetSetupScope(this)">Reset scope filters</a></div>
      </div>
      <div id="setupPlan" class="setup-plan"><div class="setup-plan-idle">Enter a Chess.com username to preview how many monthly archives will be fetched.</div></div>
    </div>
    <div class="field">
      <label class="fl">Analysis depth</label>
      <div class="preset-grid" id="presetGrid">${cards}</div>
      <div class="small muted mt12">Every position is evaluated locally by Stockfish; critical moments are re-checked deeper with 3 lines. Only the monthly archives needed for your selection are fetched, newest first — asking for the last 50 games of a 10,000-game account downloads just the newest month or two, not the full history.</div>
    </div>
  </div>
  <div class="mt16" style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap">
    <div class="small muted">Public Chess.com data only · nothing is uploaded.</div>
    <button class="btn btn-primary btn-lg" id="btnStartAnalysis" onclick="startAnalysis(this)">Analyze games ${icon("arrow")}</button>
  </div>
  <div id="setupError" class="callout callout-bad mt12 hidden"></div>`;
}
function selectPreset(name,el){S.setup.preset=name;const root=el.closest(".setup-card")||el.closest(".modal-card")||document;$$(".preset-card",root).forEach(c=>c.classList.toggle("active",c.dataset.preset===name));}
function setupRoot(el){return (el&&el.closest&&el.closest(".setup-card"))||(el&&el.nodeType===1&&el.classList.contains("setup-card")?el:null)||document;}
function updateSetupAdvancedUi(root){
  root=root&&root.querySelector?root:document;
  const q=s=>$(s,root);
  const mg=q("#setupMaxGames"),cur=mg?String(mg.value).trim():"";
  $$("#setupCountChips .chip",root).forEach(c=>c.classList.toggle("active",(c.dataset.count||"")===cur));
  const sum=q("#setupAdvSummary");
  if(sum){
    const parts=[],tcs=S.setup.tcs||[];
    if(tcs.length)parts.push(tcs.map(t=>t[0].toUpperCase()+t.slice(1)).join(" + "));
    const col=(q("#setupColor")||{}).value||"all";if(col!=="all")parts.push(col==="white"?"White only":"Black only");
    if(!(q("#setupRated")||{checked:true}).checked)parts.push("unrated included");
    if(((q("#setupPeriod")||{}).value||"all")==="custom"){const s=(q("#setupSince")||{}).value,u=(q("#setupUntil")||{}).value;parts.push("dates "+(s||"…")+" → "+(u||"…"));}
    if((q("#setupRefresh")||{}).checked)parts.push("re-analyze cached");
    sum.textContent=parts.length?"Active scope: "+parts.join(" · "):"";
  }
}
function syncSetupState(root){
  root=root&&root.querySelector?root:document;
  const q=s=>$(s,root);
  const tcRoot=q("#setupTC");if(tcRoot)S.setup.tcs=$$(".chip.active",tcRoot).map(c=>c.dataset.tc).filter(Boolean);
  const per=q("#setupPeriod");if(per)S.setup.period=per.value;
  const mg=q("#setupMaxGames");if(mg)S.setup.maxGames=mg.value;
  const col=q("#setupColor");if(col)S.setup.color=col.value;
  const rated=q("#setupRated");if(rated)S.setup.rated=!!rated.checked;
  const ref=q("#setupRefresh");if(ref)S.setup.refresh=!!ref.checked;
  const since=q("#setupSince");if(since)S.setup.since=since.value;
  const until=q("#setupUntil");if(until)S.setup.until=until.value;
  updateSetupAdvancedUi(root);
}
function onSetupInput(el){const root=setupRoot(el);syncSetupState(root);queueSetupPlan(root);}
function onSetupMaxInput(el){
  const root=setupRoot(el);S.setup.maxGames=el.value;
  const cur=String(el.value).trim(),chips=$("#setupCountChips",root);
  if(chips)$$(".chip[data-count]",chips).forEach(c=>c.classList.toggle("active",(c.dataset.count||"")===cur));
  queueSetupPlan(root);
}
function pickSetupCount(el){
  const root=setupRoot(el),mg=$("#setupMaxGames",root);if(mg)mg.value=el.dataset.count||"";
  S.setup.maxGames=mg?mg.value:"";
  updateSetupAdvancedUi(root);queueSetupPlan(root);
}
function toggleSetupAdvanced(el){
  const root=setupRoot(el),panel=$("#setupAdvanced",root);if(!panel)return;
  const show=panel.classList.contains("hidden");
  panel.classList.toggle("hidden",!show);S.setup.advanced=show;
  if(el){el.setAttribute("aria-expanded",show?"true":"false");el.innerHTML="Advanced mode "+(show?"▴":"▾");}
}
function onSetupPeriodChange(el){
  const root=setupRoot(el),v=el.value,panel=$("#setupAdvanced",root);
  S.setup.period=v;
  if(v==="custom"){
    if(panel&&panel.classList.contains("hidden"))toggleSetupAdvanced($("#btnSetupAdvanced",root));
    const s=$("#setupSince",root);
    if(s)setTimeout(()=>{try{s.focus();if(s.showPicker)s.showPicker();}catch(e){}},30);
  }else{
    const s=$("#setupSince",root),u=$("#setupUntil",root);if(s)s.value="";if(u)u.value="";S.setup.since="";S.setup.until="";
  }
  updateSetupAdvancedUi(root);queueSetupPlan(root);
}
function onSetupDateChange(el){
  const root=setupRoot(el),s=$("#setupSince",root),u=$("#setupUntil",root),per=$("#setupPeriod",root);
  if(per){if((s&&s.value)||(u&&u.value))per.value="custom";else if(per.value==="custom")per.value="all";}
  syncSetupState(root);queueSetupPlan(root);
}
function resetSetupScope(el){
  const root=setupRoot(el);
  S.setup.tcs=[];S.setup.color="all";S.setup.rated=true;S.setup.refresh=false;S.setup.period="all";S.setup.since="";S.setup.until="";
  $$("#setupTC .chip",root).forEach(c=>c.classList.remove("active"));
  const setv=(sel,v)=>{const e=$(sel,root);if(e)e.value=v;};
  setv("#setupColor","all");setv("#setupPeriod","all");setv("#setupSince","");setv("#setupUntil","");
  const rated=$("#setupRated",root);if(rated)rated.checked=true;
  const ref=$("#setupRefresh",root);if(ref)ref.checked=false;
  syncSetupState(root);queueSetupPlan(root);
}
function toggleSetupTc(el){
  const tc=el.dataset.tc;S.setup.tcs=S.setup.tcs.includes(tc)?S.setup.tcs.filter(x=>x!==tc):[...S.setup.tcs,tc];
  el.classList.toggle("active",S.setup.tcs.includes(tc));
  const root=setupRoot(el);updateSetupAdvancedUi(root);queueSetupPlan(root);
}
/* ---- scope preview: ask the server what a selection would fetch (no archives downloaded) ---- */
let _setupPlanTimer=null,_setupPlanSeq=0;
function readSetupScope(root){
  root=root&&root.querySelector?root:document;
  const q=s=>$(s,root);
  const username=(((q("#setupUser")||{}).value)||"").trim();
  const rawMax=(((q("#setupMaxGames")||{}).value)||"").trim();
  let max_games=null;
  if(rawMax!==""){const n=Number(rawMax);max_games=(Number.isFinite(n)&&n>0)?Math.floor(n):rawMax;}
  const period=(q("#setupPeriod")||{}).value||"all";
  const tcRoot=q("#setupTC");
  const tcs=tcRoot?$$(".chip.active",tcRoot).map(c=>c.dataset.tc).filter(Boolean):[...(S.setup.tcs||[])];
  const scope={
    username,preset:S.setup.preset,time_classes:tcs,color:(q("#setupColor")||{}).value||"all",
    max_games,rated_only:!!(q("#setupRated")||{checked:true}).checked,refresh:!!(q("#setupRefresh")||{checked:false}).checked,
    since:null,until:null,
  };
  if(["30","90","365"].includes(period))scope.since=Math.floor(Date.now()/1000-Number(period)*86400);
  else if(period==="custom"){const s=(q("#setupSince")||{}).value,u=(q("#setupUntil")||{}).value;if(s)scope.since=s;if(u)scope.until=u;}
  return scope;
}
function validateSetupScope(scope){
  if(!/^[A-Za-z0-9_-]{1,40}$/.test(scope.username))return"Enter a valid Chess.com username (letters, numbers, _ or -).";
  if(scope.max_games!=null){
    if(typeof scope.max_games!=="number"||!Number.isInteger(scope.max_games)||scope.max_games<1)return"Max recent games must be a positive whole number (or leave it empty for all matching games).";
    if(scope.max_games>100000)return"Max recent games is too large (limit 100,000).";
  }
  if(scope.since&&scope.until&&/^\d{4}-\d{2}-\d{2}$/.test(String(scope.since))&&/^\d{4}-\d{2}-\d{2}$/.test(String(scope.until))&&String(scope.since)>String(scope.until))return"The start date must be before the end date.";
  return null;
}
function queueSetupPlan(root){
  if(_setupPlanTimer)clearTimeout(_setupPlanTimer);
  const seq=++_setupPlanSeq;
  _setupPlanTimer=setTimeout(()=>refreshSetupPlan(root,seq),380);
}
async function refreshSetupPlan(root,seq){
  if(S.demo||S.offline)return;
  if(root&&root.nodeType===1&&!root.isConnected)return;
  if(!root||root.nodeType!==1)root=document;
  if(seq!==_setupPlanSeq)return;
  const planEl=$("#setupPlan",root);if(!planEl)return;
  const scope=readSetupScope(root);
  if(!scope.username){planEl.innerHTML=`<div class="setup-plan-idle">Enter a Chess.com username to preview how many monthly archives will be fetched.</div>`;return;}
  const bad=validateSetupScope(scope);
  if(bad){planEl.innerHTML=`<div class="setup-plan-err">${esc(bad)}</div>`;return;}
  planEl.innerHTML=`<div class="setup-plan-idle"><span class="spinner"></span> Checking which monthly archives are needed…</div>`;
  try{
    const payload={username:scope.username,time_classes:scope.time_classes,color:scope.color,max_games:scope.max_games,rated_only:scope.rated_only};
    if(scope.since!=null)payload.since=scope.since;
    if(scope.until!=null)payload.until=scope.until;
    const plan=await api("/api/fetch/preview",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
    if(seq!==_setupPlanSeq)return;
    if(root.nodeType===1&&!root.isConnected)return;
    const el=$("#setupPlan",root);if(el)el.innerHTML=setupPlanHtml(plan,scope);
  }catch(e){
    if(seq!==_setupPlanSeq)return;
    const el=$("#setupPlan",root);if(el)el.innerHTML=`<div class="setup-plan-err">${esc(e.message||"Could not preview this scope.")}</div>`;
  }
}
function setupPlanHtml(plan,scope){
  const total=Number(plan.archives_total)||0,rng=plan.range||{},cap=plan.cap;
  const dl=(plan.to_download||[]).length,raw=(plan.to_process_from_raw_cache||[]).length,months=Number(rng.months)||0;
  const uname=String(plan.username||"");
  const dname=plan.display_name&&String(plan.display_name).toLowerCase()!==uname.toLowerCase()?`${esc(plan.display_name)} <span class="muted">@${esc(uname)}</span>`:esc(uname);
  const head=`<div class="sp-head"><b>${dname}</b>
    <span class="pill">${fmtInt(total)} monthly archive${total===1?"":"s"}${total&&plan.archives_earliest?` · ${esc(plan.archives_earliest)} → ${esc(plan.archives_latest)}`:""}</span>
    ${Number(plan.cached_months_total)>0?`<span class="pill pill-green">${fmtInt(plan.cached_months_total)} cached${plan.cached_games_total?` · ${fmtInt(plan.cached_games_total)} games`:""}</span>`:`<span class="pill">Nothing cached yet</span>`}</div>`;
  if(plan.no_archives_in_range||!months){
    return `${head}<div class="callout callout-bad mt8">No monthly archives fall inside the selected date range${total?` — this player's history spans ${esc(plan.archives_earliest)} → ${esc(plan.archives_latest)}`:""}.</div>`;
  }
  const dateTxt=(scope&&scope.since&&scope.until&&/^\d{4}-\d{2}-\d{2}$/.test(String(scope.since))&&/^\d{4}-\d{2}-\d{2}$/.test(String(scope.until)))?` · dates ${esc(scope.since)} → ${esc(scope.until)}`:"";
  const rangeLine=`<div class="sp-sub">Selected window: <b>${esc(rng.from||"?")} → ${esc(rng.to||"?")}</b> · ${fmtInt(months)} monthly archive${months===1?"":"s"}${dateTxt}</div>`;
  let body="";
  if(cap){
    if(plan.sufficient_from_cache){
      body=`<div class="callout callout-good mt8"><b>No downloads needed.</b> ${fmtInt(plan.prefix_matching)} matching game(s) are already cached in the newest ${(plan.prefix||[]).length} month(s) — the newest ${fmtInt(cap)} will be analyzed.</div>`;
    }else if(plan.available_matching_in_range!=null){
      body=`<div class="callout callout-info mt8"><b>No downloads needed.</b> Only ${fmtInt(plan.available_matching_in_range)} matching game(s) exist in this window (fewer than the requested ${fmtInt(cap)}); all of them will be analyzed.</div>`;
    }else{
      const bits=[];
      if((plan.prefix||[]).length)bits.push(`${fmtInt(plan.prefix_matching)} matching game(s) already cached in the newest ${(plan.prefix||[]).length} month(s)`);
      bits.push(`scans up to ${fmtInt(plan.remaining_months)} month(s) newest-first, starting at <b>${esc(plan.next_month||"?")}</b>, and stops as soon as ${fmtInt(cap)} matching games are found`);
      let dlTxt=dl?`At most ${fmtInt(dl)} monthly archive${dl===1?"":"s"} (${esc(plan.to_download[dl-1])} → ${esc(plan.to_download[0])}) could be needed, newest first`:"No downloads needed — the needed months are already in the raw cache";
      if(dl&&raw)dlTxt+=`; ${raw} more only need indexing`;
      body=`<div class="callout callout-info mt8"><b>Fetch plan:</b> ${bits.join("; ")}. ${dlTxt}.</div>`;
    }
  }else{
    if(plan.mode==="range"&&!(plan.to_process||[]).length){
      const extra=plan.cached_matches_in_range!=null?` — ${fmtInt(plan.cached_matches_in_range)} matching game(s) in this window will be analyzed`:"";
      body=`<div class="callout callout-good mt8"><b>No downloads needed.</b> All ${fmtInt(months)} month(s) in this window are already cached${extra}.</div>`;
    }else if(plan.full_history){
      body=`<div class="callout callout-warn mt8"><b>Full history selected — no game limit.</b> ${fmtInt(dl)} of ${fmtInt(total)} monthly archive${total===1?"":"s"} still need downloading${raw?` and ${raw} need indexing`:""}. Set <b>Max recent games</b> (e.g. 50) or a date range to fetch only recent months.</div>`;
    }else{
      body=`<div class="callout callout-info mt8"><b>Date range, no game limit:</b> reads all ${fmtInt(months)} month(s) in the window — ${fmtInt(dl)} to download${raw?`, ${raw} from the raw cache`:""}${plan.cached_matches_in_range?`; ${fmtInt(plan.cached_matches_in_range)} matching game(s) already cached`:""}.</div>`;
    }
  }
  const foot=[];
  if(Number(plan.cached_games_total)>0)foot.push(`Local cache: ${fmtInt(plan.cached_months_total)}/${fmtInt(total)} month(s) · ${fmtInt(plan.cached_games_total)} game(s)`);
  if(plan.current_month_refresh)foot.push("The current month's archive will be refreshed to pick up new games");
  return `${head}${rangeLine}${body}${foot.length?`<div class="sp-foot">${foot.join(" · ")}</div>`:""}`;
}
function renderLanding(){
  const usersHtml=S.users.length?card(`<div class="eyebrow">Cached players</div><div class="user-quick">${S.users.map(u=>`<button class="user-pill" onclick="openUser('${esc(u.username)}')"><b>${esc(u.username)}</b><span>${u.analyzed||0}/${u.games} analyzed</span></button>`).join("")}</div>`,"mt16"):"";
  $("#view").innerHTML=`
  <div class="landing">
    <div class="landing-hero">
      <div class="eyebrow">ChessScope · analysis laboratory</div>
      <h1 class="landing-title">Your chess, <em>measured properly.</em></h1>
      <p class="landing-sub">Every game in the scope you choose from your Chess.com history, replayed through a local two-pass Stockfish search. Fifteen skill scores, error motifs, opening leaks, conversion, clock habits — and a training plan built from your own mistakes.</p>
    </div>
    <div class="feature-strip">
      <div class="feature"><div class="fi">${icon("engine")}</div><div class="ft">Two-pass engine</div><div class="fd">Every position evaluated; critical moments re-checked deeper.</div></div>
      <div class="feature"><div class="fi">${icon("skills")}</div><div class="ft">15-skill model</div><div class="fd">Transparent rubrics with confidence and evidence games.</div></div>
      <div class="feature"><div class="fi">${icon("tactics")}</div><div class="ft">Error motifs</div><div class="fd">Forks, pins, hanging pieces — ranked by what costs points.</div></div>
      <div class="feature"><div class="fi">${icon("puzzles")}</div><div class="ft">Your blunders as puzzles</div><div class="fd">Train on positions from your own games, with legal-move validation.</div></div>
    </div>
    <div class="card setup-card">
      ${sec("Start a deep analysis","Local Stockfish · resumable per-game cache")}
      ${setupFormHtml()}
    </div>
    <div class="card custom-entry mt16">
      <div style="display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap">
        <div style="min-width:0;flex:1 1 320px">
          <div class="card-title" style="margin-bottom:2px">Analyze a single PGN <span class="sub">one-off · no Chess.com profile needed</span></div>
          <div class="small muted">Upload or paste one game, choose a preset and which player to analyse. It opens in the game review with your chosen side at the bottom and is never added to your history.</div>
          ${lastCustomLinkHtml()}
        </div>
        <button class="btn btn-soft" onclick="openCustomPgnModal()">Analyze a PGN ${icon("arrow")}</button>
      </div>
    </div>
    ${usersHtml}
    <div class="mt16 center small muted">No server data yet? <a href="#" onclick="event.preventDefault();enterDemo()">Explore the demo profile</a> — five classic games, fully replayable.</div>
  </div>`;
  const lr=$("#view .setup-card");
  if(lr&&!S.demo&&!S.offline){
    updateSetupAdvancedUi(lr);
    if(((($("#setupUser",lr)||{}).value)||"").trim())queueSetupPlan(lr);
  }
}
function renderOffline(){
  $("#view").innerHTML=`
  <div class="offline">
    <div class="card" style="padding:26px 28px">
      <div class="eyebrow">Local server not running</div>
      <h1 class="landing-title" style="font-size:27px">Start the ChessScope server</h1>
      <p class="muted" style="line-height:1.6">ChessScope is a local application. Start its Python server, then reload this page — your cached games and analyses will appear automatically.</p>
      <pre>pip install -r requirements.txt
python -m chessprof serve</pre>
      <div class="mt16" style="display:flex;gap:8px;flex-wrap:wrap">
        <button class="btn btn-primary" onclick="location.reload()">Retry connection</button>
        <button class="btn btn-soft" onclick="enterDemo()">Explore demo profile</button>
      </div>
      <div class="small muted mt16">The demo runs entirely in your browser: five classic games with full engine-style review, a skill profile and a playable puzzle deck.</div>
    </div>
  </div>`;
}
function openAnalysisModal(opts){
  if(S.offline&&!S.demo){toast("Start the local server first","bad");return;}
  if(opts&&typeof opts==="object"&&("fromFilters" in opts||"maxGames" in opts)){
    if(opts.fromFilters){
      const f=S.filters||{};
      S.setup.period=["30","90","365","custom"].includes(f.period)?f.period:"all";
      S.setup.since=f.period==="custom"?(f.since||""):"";
      S.setup.until=f.period==="custom"?(f.until||""):"";
      S.setup.tcs=[...(f.tcs||[])];
      S.setup.color=f.color||"all";
      S.setup.rated=f.ratedOnly!==false;
      if(S.setup.tcs.length||S.setup.color!=="all"||S.setup.rated===false||S.setup.period!=="all")S.setup.advanced=true;
    }
    if(opts.maxGames!=null&&opts.maxGames!==""){S.setup.maxGames=String(opts.maxGames);S.setup.advanced=true;}
  }
  $("#modalRoot").innerHTML=`<div class="modal" id="analysisModal"><div class="modal-backdrop" onclick="closeModal()"></div>
    <div class="modal-card narrow"><div class="modal-head"><div><div class="modal-title">New analysis</div><div class="modal-sub">Fetch a player's games and run deep Stockfish analysis</div></div><button class="modal-close" onclick="closeModal()" aria-label="Close">✕</button></div>
    <div class="modal-body"><div class="setup-card" style="padding:0">${setupFormHtml()}</div></div></div></div>`;
  document.body.classList.add("modal-open");
  setTimeout(()=>{const i=$("#setupUser");if(i)i.focus();},50);
  const root=$("#analysisModal .setup-card");
  if(root){updateSetupAdvancedUi(root);queueSetupPlan(root);}
}
function closeModal(){
  if(S.viewer){if(S.viewer.autoTimer)clearInterval(S.viewer.autoTimer);if(S.viewer.timer)clearInterval(S.viewer.timer);}
  S.viewer=null;$("#modalRoot").innerHTML="";document.body.classList.remove("modal-open");
}
function applyScopeToFilters(scope){
  const period=["30","90","365","custom"].includes(S.setup.period)?S.setup.period:"all";
  S.filters={period,since:period==="custom"?(scope.since||""):"",until:period==="custom"?(scope.until||""):"",
    tcs:[...(scope.time_classes||[])],color:scope.color||"all",ratedOnly:scope.rated_only!==false};
  saveFilters();initFilterControls();S.reportKey=null;S.reportMd=null;
}
async function startAnalysis(btn){
  if(S.demo||S.offline){toast("Demo mode — start the local server to analyze real games","bad");return;}
  const root=btn.closest(".setup-card")||btn.closest(".modal-card")||document;
  const errEl=$("#setupError",root)||$("#setupError");
  const fail=m=>{if(errEl){errEl.textContent=m;errEl.classList.remove("hidden");}else toast(m,"bad");};
  if(errEl)errEl.classList.add("hidden");
  syncSetupState(root);
  const scope=readSetupScope(root);
  const bad=validateSetupScope(scope);
  if(bad)return fail(bad);
  const payload={username:scope.username,preset:S.setup.preset,time_classes:scope.time_classes,color:scope.color,max_games:scope.max_games,rated_only:scope.rated_only};
  if(scope.since!=null)payload.since=scope.since;
  if(scope.until!=null)payload.until=scope.until;
  if(scope.refresh)payload.refresh=true;
  const username=scope.username;
  btn.disabled=true;btn.innerHTML=`<span class="spinner"></span> Starting…`;
  try{
    const resp=await api("/api/analyze",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
    S.user=username;localStorage.setItem("cs_user",username);
    applyScopeToFilters(scope);
    S.job=resp.job;S.jobHidden=false;S.profile=null;S.games=null;
    if(S.customJob&&!["running","queued"].includes(S.customJob.status))S.customJob=null;
    S.customJobHidden=false;
    closeModal();render();startJobPolling(resp.job_id);
  }catch(e){
    btn.disabled=false;btn.innerHTML="Analyze games "+icon("arrow");
    if(e.status===409&&e.data&&e.data.active_job){
      try{
        const aj=await api("/api/jobs/"+e.data.active_job);
        closeModal();
        if(aj&&aj.kind==="custom"){S.customJob=aj;S.customJobHidden=false;render();startCustomJobPolling(aj.job_id);}
        else{S.job=aj;S.jobHidden=false;render();startJobPolling(S.job.job_id);}
        return;
      }catch(e2){}
    }
    fail(e.message||"Could not start analysis");
  }
}

/* ==========================================================================
   Analysis job: polling, progress view, background mode
   ========================================================================== */
function startJobPolling(jobId){
  stopJobPolling();
  const tick=async()=>{
    try{
      const j=await api("/api/jobs/"+jobId);S.job=j;
      if(j.status==="completed"){
        stopJobPolling();toast("Analysis complete — profile ready","good");
        S.job=null;S.jobHidden=false;S.tab="overview";updateNav();
        try{const u=await api("/api/users");S.users=u.users||[];}catch(e){}
        await loadProfileForUser(false);render();return;
      }
      if(j.status==="failed"){stopJobPolling();S.jobHidden?updateJobChip():render();return;}
      if(j.status==="cancelled"){
        stopJobPolling();toast("Analysis cancelled");
        if(S.jobHidden){S.job=null;S.jobHidden=false;updateJobChip();if(S.user&&j.username&&S.user.toLowerCase()===j.username.toLowerCase())loadProfileForUser(false);}
        else{updateScopeInfo();render();}
        return;
      }
      S.jobHidden?updateJobChip():render();
    }catch(e){stopJobPolling();toast("Lost connection to analysis job","bad");}
  };
  S.jobPoller=setInterval(tick,900);tick();
}
function stopJobPolling(){if(S.jobPoller){clearInterval(S.jobPoller);S.jobPoller=null;}}
function jobBackground(){S.jobHidden=true;render();}
async function cancelJob(){
  const j=S.job;if(!j)return;
  if(!confirm("Stop this analysis? Games already analyzed stay saved."))return;
  try{
    const resp=await api("/api/jobs/"+j.job_id+"/cancel",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});
    if(resp.job)S.job=resp.job;render();
  }catch(e){toast(e.message||"Could not cancel","bad");}
}
function renderProgress(){
  const j=S.job,p=j.progress||{};
  const steps=["Fetch games","Deep engine analysis","Build profile & report","Done"];
  const cur=j.phase==="completed"?3:j.phase==="fetching"?0:j.phase==="profiling"?2:1;
  let pct=j.phase==="fetching"?4:j.phase==="analyzing"?(p.total?clamp(100*(p.done||0)/p.total,3,99):6):(j.phase==="profiling"?99:j.phase==="completed"?100:0);
  const elapsed=(j.status==="running"&&j.started_at)?Math.max(p.elapsed||0,Date.now()/1000-j.started_at):(p.elapsed||0);
  const logs=(j.logs||[]).slice(-40).map(l=>`<div class="log-line ${esc(l.level||"info")}"><span class="lt">${new Date(l.t*1000).toISOString().slice(11,19)}</span>${esc(l.message)}</div>`).join("")||`<div class="log-line"><span class="lt">--:--:--</span>Waiting for job output…</div>`;
  const preset=presetInfo()[j.preset]||{label:j.preset};
  const subTxt=jobScopeLabel(j)+(fetchSummary(j)?` · ${fetchSummary(j)}`:"");
  $("#view").innerHTML=`
  <div class="progress-card card">
    <div class="eyebrow">${j.status==="failed"?"Analysis stopped":j.status==="cancelled"?"Analysis cancelled":"Deep analysis in progress"}</div>
    ${sec(`${esc(j.username)} <span class="pill">${esc(preset.label||j.preset)} · d${preset.base_depth||"?"}→d${preset.critical_depth||"?"}</span>`,esc(subTxt),`<span class="mono muted small">${esc(j.job_id)}</span>`)}
    <div class="stepper">${steps.map((st,i)=>`<div class="step ${i===cur?"active":i<cur?"done":""}"><span class="sn">${i<cur?"✓":i+1}</span>${esc(st)}</div>${i<steps.length-1?'<span class="step-line"></span>':""}`).join("")}</div>
    <div class="progress-top"><div class="progress-msg">${esc(j.message||"Working…")}</div><div class="mono" style="font-size:18px;font-weight:750">${pct.toFixed(0)}%</div></div>
    <div class="progress-bar"><div class="progress-fill" style="width:${pct.toFixed(1)}%"></div></div>
    <div class="prog-stats">
      <div class="prog-stat"><div class="k">Games</div><div class="v">${p.done||0}<span class="muted small"> / ${p.total||"?"}</span></div></div>
      <div class="prog-stat"><div class="k">Failed</div><div class="v ${p.failed?"bad":""}">${p.failed||0}</div></div>
      <div class="prog-stat"><div class="k">Elapsed</div><div class="v">${fmtDuration(elapsed)}</div></div>
      <div class="prog-stat"><div class="k">ETA</div><div class="v">${j.phase==="analyzing"&&p.eta_seconds?fmtDuration(p.eta_seconds):"—"}</div></div>
      <div class="prog-stat"><div class="k">Speed</div><div class="v">${p.last_rate?fmtNum(p.last_rate,2)+'<span class="muted small"> g/s</span>':"—"}</div></div>
    </div>
    <div class="logbox" id="logbox">${logs}</div>
    ${j.status==="failed"?`
      <div class="callout callout-bad mt16"><b>Analysis failed:</b> ${esc(j.error||"unknown error")}
      ${j.trace?`<details class="mt8"><summary style="cursor:pointer">Technical trace</summary><pre class="mono small" style="white-space:pre-wrap">${esc(j.trace)}</pre></details>`:""}</div>
      <div class="mt16" style="display:flex;gap:8px"><button class="btn btn-primary" onclick="S.job=null;render()">Back to setup</button><button class="btn" onclick="retryJob()">Try again</button></div>`
    :j.status==="cancelled"?`
      <div class="callout callout-info mt16"><b>Analysis cancelled.</b> ${esc(j.message||"Finished games are saved.")}</div>
      <div class="mt16" style="display:flex;gap:8px"><button class="btn btn-primary" onclick="S.job=null;S.jobHidden=false;render()">Back</button><button class="btn" onclick="retryJob()">Start again</button></div>`
    :`<div class="mt16" style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">
        <div class="small muted">The job runs on the local server — you can keep browsing while it works.</div>
        <div style="display:flex;gap:8px"><button class="btn" onclick="cancelJob()">Stop analysis</button><button class="btn btn-soft" onclick="jobBackground()">Continue in background</button></div>
      </div>`}
  </div>`;
  const lb=$("#logbox");if(lb)lb.scrollTop=lb.scrollHeight;
}
async function retryJob(){
  const j=S.job;if(!j)return;
  try{
    const f=j.filters||{};
    const resp=await api("/api/analyze",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({username:j.username,preset:j.preset,since:f.since,until:f.until,time_classes:f.time_classes,color:f.color,rated_only:f.rated_only,max_games:j.max_games,refresh:!!j.refresh})});
    S.job=resp.job;S.jobHidden=false;render();startJobPolling(resp.job_id);
  }catch(e){toast(e.message,"bad");}
}
function fetchSummary(j){
  const f=j&&j.fetch&&typeof j.fetch==="object"?j.fetch:null;
  if(!f)return"";
  const arrLen=v=>Array.isArray(v)?v.length:(Number(v)||0);
  const examined=arrLen(f.months_examined),downloaded=arrLen(f.months_downloaded);
  const bits=[];
  if(f.archives_total!=null)bits.push(`${fmtInt(examined)}/${fmtInt(f.archives_total)} monthly archive${Number(f.archives_total)===1?"":"s"} checked`);
  if(downloaded)bits.push(`${fmtInt(downloaded)} downloaded`);
  if(f.stopped_early)bits.push(f.stop_reason==="max_games"?`stopped early once ${fmtInt(f.matched_before_cap)} matching game${Number(f.matched_before_cap)===1?"":"s"} were found`:"stopped early");
  if(f.history_complete===false)bits.push(`partial history cached (${fmtInt(f.cached_months)}/${fmtInt(f.archives_total)} months)`);
  return bits.join(" · ");
}

/* ==========================================================================
   ONE-OFF PGN ANALYSIS — standalone upload/paste flow, never touches profiles
   ========================================================================== */
const SAMPLE_PGN=`[Event "Paris Opera Game"]
[Site "Paris FRA"]
[Date "1858.11.02"]
[White "Paul Morphy"]
[Black "Duke Karl / Count Isouard"]
[Result "1-0"]
[ECO "C41"]
[Opening "Philidor Defense"]

1. e4 e5 2. Nf3 d6 3. d4 Bg4 4. dxe5 Bxf3 5. Qxf3 dxe5 6. Bc4 Nf6 7. Qb3 Qe7 8. Nc3 c6 9. Bg5 b5 10. Nxb5 cxb5 11. Bxb5+ Nbd7 12. O-O-O Rd8 13. Rxd7 Rxd7 14. Rd1 Qe6 15. Bxd7+ Nxd7 16. Qb8+ Nxb8 17. Rd8# 1-0
`;
let _customInspectTimer=null,_customInspectSeq=0;
function ensureCustomState(){
  if(!S.custom)S.custom={pgn:"",fileName:"",preset:(S.setup&&S.setup.preset)||"deep",userColor:"white",preview:null,error:null,startError:null,inspecting:false,names:null};
  if(!["quick","standard","deep","extreme"].includes(S.custom.preset))S.custom.preset=(["quick","standard","deep","extreme"].includes(S.setup&&S.setup.preset)?S.setup.preset:"deep");
  return S.custom;
}
function getLastCustom(){try{const x=JSON.parse(localStorage.getItem("cs_custom_last")||"null");return x&&x.token?x:null;}catch(e){return null;}}
function lastCustomLinkHtml(){
  const l=getLastCustom();if(!l)return"";
  return `<div class="small mt8">Last one-off review: <a href="#" onclick="event.preventDefault();openCustomViewer('${esc(l.token)}')">${esc(l.white||"White")} vs ${esc(l.black||"Black")}${l.result?" · "+esc(l.result):""}</a> <span class="muted">(kept locally for 7 days)</span></div>`;
}
function readFileText(file){
  if(file&&typeof file.text==="function")return file.text();
  return new Promise((res,rej)=>{const fr=new FileReader();fr.onload=()=>res(String(fr.result||""));fr.onerror=()=>rej(fr.error||new Error("read failed"));fr.readAsText(file);});
}
function customSideResult(result,color){
  if(result==="1/2-1/2")return"drew";
  if(result==="1-0")return color==="white"?"won":"lost";
  if(result==="0-1")return color==="black"?"won":"lost";
  return"";
}
function customPresetCardsHtml(c){
  const presets=presetInfo(),order=["quick","standard","deep","extreme"];
  return order.filter(k=>presets[k]).map(k=>{const p=presets[k];
    return `<button type="button" class="preset-card ${c.preset===k?"active":""}" data-preset="${k}" onclick="selectCustomPreset('${k}',this)">
      <div class="preset-name">${esc(p.label)}</div><div class="preset-depth">d${p.base_depth} → d${p.critical_depth}</div><div class="preset-desc">${esc(p.desc||"")}</div></button>`;}).join("");
}
function openCustomPgnModal(){
  if(S.offline&&!S.demo){toast("Start the local server first","bad");return;}
  if(S.demo){toast("Exit demo mode to analyze a PGN — one-off PGN analysis needs the local server","bad");return;}
  if(S.viewer||$("#modalRoot").innerHTML.trim())closeModal();
  const c=ensureCustomState();c.startError=null;
  $("#modalRoot").innerHTML=`<div class="modal" id="customModal"><div class="modal-backdrop" onclick="closeModal()"></div>
    <div class="modal-card narrow"><div class="modal-head"><div><div class="modal-title">Analyze a PGN <span class="pill pill-blue">One-off</span></div><div class="modal-sub">Single game · local Stockfish · never added to your profile, history or reports</div></div><button class="modal-close" onclick="closeModal()" aria-label="Close">✕</button></div>
    <div class="modal-body"><div class="custom-pgn">
      <div class="field">
        <div class="cp-label-row">
          <label class="fl" for="customPgnText">PGN source</label>
          <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
            <span id="customFileName" class="small muted">${esc(c.fileName?"Loaded "+c.fileName:"")}</span>
            <button type="button" class="btn btn-ghost btn-sm" onclick="loadCustomSample()">Load sample</button>
            <button type="button" class="btn btn-soft btn-sm" onclick="customPgnFileClick()">Upload .pgn</button>
            <input type="file" id="customPgnFile" class="hidden" accept=".pgn,.txt,application/x-chess-pgn,text/plain" onchange="customPgnFileChosen(this)" />
          </div>
        </div>
        <textarea id="customPgnText" class="input custom-pgn-text" spellcheck="false" autocomplete="off" placeholder="Paste one PGN game here, e.g.&#10;&#10;[White &quot;Alice&quot;]&#10;[Black &quot;Bob&quot;]&#10;&#10;1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 1-0" oninput="onCustomPgnInput()">${esc(c.pgn)}</textarea>
      </div>
      <div id="customPgnPreview" class="mt12"></div>
      <div class="field mt16">
        <label class="fl">Analysis depth</label>
        <div class="preset-grid" id="customPresetGrid">${customPresetCardsHtml(c)}</div>
      </div>
      <div id="customError" class="callout callout-bad mt12 ${c.startError?"":"hidden"}">${esc(c.startError||"")}</div>
      <div class="mt16 custom-actions">
        <div class="small muted">One game only · standard chess · stored separately and auto-cleared after 7 days.</div>
        <div style="display:flex;gap:8px;flex-wrap:wrap">
          <button type="button" class="btn btn-ghost" onclick="closeModal()">Cancel</button>
          <button type="button" class="btn btn-primary btn-lg" id="btnStartCustom" onclick="startCustomAnalysis(this)">Analyze this game ${icon("arrow")}</button>
        </div>
      </div>
    </div></div></div></div>`;
  document.body.classList.add("modal-open");
  renderCustomPreview();
  setTimeout(()=>{const ta=$("#customPgnText");if(ta&&!ta.value)ta.focus();},60);
}
function selectCustomPreset(name,el){
  const c=ensureCustomState();c.preset=name;
  const root=(el&&el.closest(".preset-grid"))||document;$$(".preset-card",root).forEach(b=>b.classList.toggle("active",b.dataset.preset===name));
}
function selectCustomColor(color){
  const c=ensureCustomState();if(color!=="white"&&color!=="black")return;
  c.userColor=color;renderCustomPreview();
}
function customPgnFileClick(){const f=$("#customPgnFile");if(f)f.click();}
async function customPgnFileChosen(inp){
  const c=ensureCustomState();const file=inp.files&&inp.files[0];if(!file)return;
  inp.value="";
  if(file.size>1_500_000){c.error="That file is too large for one-off analysis (max 1.5 MB).";c.preview=null;renderCustomPreview();return;}
  try{
    const text=await readFileText(file);
    if(!S.custom)return;
    c.pgn=String(text||"").replace(/\r\n?/g,"\n");c.fileName=file.name;c.preview=null;c.error=null;c.startError=null;c.names=null;
    const ta=$("#customPgnText");if(ta)ta.value=c.pgn;
    const nameEl=$("#customFileName");if(nameEl)nameEl.textContent="Loaded "+file.name;
    const errEl=$("#customError");if(errEl){errEl.classList.add("hidden");errEl.textContent="";}
    clearTimeout(_customInspectTimer);const seq=++_customInspectSeq;
    renderCustomPreview();
    inspectCustomPgn(seq);
  }catch(e){c.error="Could not read that file: "+(e.message||"unknown error");c.preview=null;renderCustomPreview();}
}
function loadCustomSample(){
  const c=ensureCustomState();
  c.pgn=SAMPLE_PGN;c.fileName="sample-opera-game.pgn";c.preview=null;c.error=null;c.startError=null;c.names=null;c.userColor="white";
  const ta=$("#customPgnText");if(ta)ta.value=SAMPLE_PGN;
  const nameEl=$("#customFileName");if(nameEl)nameEl.textContent="Loaded sample game";
  const errEl=$("#customError");if(errEl){errEl.classList.add("hidden");errEl.textContent="";}
  clearTimeout(_customInspectTimer);const seq=++_customInspectSeq;
  renderCustomPreview();inspectCustomPgn(seq);
}
function onCustomPgnInput(){
  const c=ensureCustomState(),ta=$("#customPgnText");if(!ta)return;
  c.pgn=ta.value;c.fileName="";c.startError=null;
  const nameEl=$("#customFileName");if(nameEl)nameEl.textContent="";
  const errEl=$("#customError");if(errEl){errEl.classList.add("hidden");errEl.textContent="";}
  clearTimeout(_customInspectTimer);
  const seq=++_customInspectSeq;
  if(!c.pgn.trim()){c.preview=null;c.error=null;c.inspecting=false;c.names=null;renderCustomPreview();return;}
  c.inspecting=true;c.preview=null;c.error=null;
  renderCustomPreview();
  _customInspectTimer=setTimeout(()=>inspectCustomPgn(seq),420);
}
async function inspectCustomPgn(seq){
  const c=S.custom;if(!c)return;
  if(seq==null)seq=++_customInspectSeq;
  const pgn=c.pgn;
  if(!pgn.trim()){renderCustomPreview();return;}
  try{
    const r=await api("/api/custom/inspect",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({pgn})});
    if(!S.custom||seq!==_customInspectSeq)return;
    c.preview=r.preview;c.error=null;c.inspecting=false;
    const names=[r.preview.white.name,r.preview.black.name];
    if(!c.names||c.names[0]!==names[0]||c.names[1]!==names[1])c.userColor="white";
    c.names=names;
  }catch(e){
    if(!S.custom||seq!==_customInspectSeq)return;
    c.preview=null;c.error=e.message||"Could not read that PGN";c.inspecting=false;
  }
  renderCustomPreview();
}
function renderCustomPreview(){
  const c=S.custom;if(!c)return;
  const el=$("#customPgnPreview");if(!el)return;
  if(!c.pgn.trim()){
    el.innerHTML=`<div class="callout custom-hint">Paste a PGN above or upload a <b>.pgn</b> file. Headers are optional — moves alone are enough. Only standard chess is supported, one game at a time.</div>`;
    return;
  }
  if(c.error){el.innerHTML=`<div class="callout callout-bad"><b>Could not read that PGN.</b> ${esc(c.error)}</div>`;return;}
  if(!c.preview){el.innerHTML=`<div class="loading-wrap" style="padding:14px"><span class="spinner"></span> Reading PGN…</div>`;return;}
  const p=c.preview,uc=c.userColor;
  const side=(color,who)=>{
    const active=uc===color,sideRes=customSideResult(p.result,color);
    return `<button type="button" class="cp-side ${color} ${active?"active":""}" onclick="selectCustomColor('${color}')" aria-pressed="${active}">
      <span class="cp-pawn ${color}" aria-hidden="true"></span>
      <span class="cp-side-main"><span class="cp-side-name">${esc(who.name)}${who.rating?` <span class="muted small">· ${who.rating}</span>`:""}</span>
      <span class="cp-side-sub">${color==="white"?"White":"Black"}${sideRes?` · ${sideRes}`:""} · click to analyse this side</span></span>
      <span class="cp-radio" aria-hidden="true">${active?"✓":""}</span>
    </button>`;
  };
  const bits=[];
  if(p.result&&p.result!=="*")bits.push(`<span class="pill">${esc(p.result)}</span>`);
  if(p.ply_count)bits.push(`<span class="pill">${Math.ceil(p.ply_count/2)} moves · ${p.ply_count} plies</span>`);
  if(p.time_class&&p.time_class!=="unknown")bits.push(`<span class="pill" style="text-transform:capitalize">${esc(p.time_class)}${p.time_control?" · "+esc(p.time_control):""}</span>`);
  if(p.date)bits.push(`<span class="pill">${esc(p.date)}</span>`);
  if(p.event)bits.push(`<span class="pill">${esc(p.event)}</span>`);
  bits.push(`<span class="pill ${p.clock_available?"pill-green":""}">${p.clock_available?"Clock annotations":"No clock data"}</span>`);
  const selName=uc==="white"?p.white.name:p.black.name;
  el.innerHTML=`<div class="cp-card">
    <div class="cp-vs-row">${side("white",p.white)}<div class="cp-vs">vs</div>${side("black",p.black)}</div>
    <div class="cp-meta">${bits.join("")}</div>
    ${p.opening&&p.opening!=="Unclassified opening"?`<div class="small muted mt8"><b>Opening:</b> ${esc(p.opening)}${p.eco?" · "+esc(p.eco):""}</div>`:""}
    <div class="callout callout-info mt12"><b>${esc(selName)}</b> (${uc==="white"?"White":"Black"}) will be treated as the analysed player: accuracy, error labels and the win-probability graph follow this side, and the board opens with ${uc==="black"?"Black at the bottom (flipped)":"White at the bottom"}.</div>
  </div>`;
}
async function startCustomAnalysis(btn){
  const c=S.custom;if(!c)return;
  const errEl=$("#customError");
  const fail=m=>{c.startError=m;if(errEl){errEl.textContent=m;errEl.classList.remove("hidden");}else toast(m,"bad");};
  c.startError=null;if(errEl){errEl.classList.add("hidden");errEl.textContent="";}
  if(!c.pgn.trim())return fail("Paste a PGN or upload a .pgn file first.");
  if(c.inspecting)return fail("Still reading the PGN — one moment, then press Analyze again.");
  if(!c.preview)return fail(c.error||"That PGN could not be read. Fix it and try again.");
  if(S.demo||S.offline)return fail("One-off PGN analysis needs the local server.");
  const payload={pgn:c.pgn,preset:c.preset,user_color:c.userColor};
  const old=btn?btn.innerHTML:"";
  if(btn){btn.disabled=true;btn.innerHTML=`<span class="spinner"></span> Starting…`;}
  try{
    const resp=await api("/api/custom/analyze",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
    if(S.job&&!["running","queued"].includes(S.job.status))S.job=null;
    S.jobHidden=false;
    S.customJob=resp.job;S.customJobHidden=false;S.customJobToken=resp.token||null;
    closeModal();
    render();
    startCustomJobPolling(resp.job_id);
  }catch(e){
    if(btn){btn.disabled=false;btn.innerHTML=old;}
    fail(e.message||"Could not start PGN analysis");
  }
}
function stopCustomJobPolling(){if(S.customJobPoller){clearInterval(S.customJobPoller);S.customJobPoller=null;}}
function startCustomJobPolling(jobId){
  stopCustomJobPolling();
  const tick=async()=>{
    if(!S.customJob||S.customJob.job_id!==jobId){stopCustomJobPolling();return;}
    try{
      const j=await api("/api/jobs/"+jobId);
      if(!S.customJob||S.customJob.job_id!==jobId){stopCustomJobPolling();return;}
      S.customJob=j;
      if(j.status==="completed"){
        stopCustomJobPolling();
        const token=j.token||S.customJobToken;
        if(token){try{localStorage.setItem("cs_custom_last",JSON.stringify({token,white:j.white||"",black:j.black||"",result:j.result||""}));}catch(e){}}
        S.customJob=null;S.customJobHidden=false;S.customJobToken=null;
        render();
        if(token){toast("PGN analysis complete — opening review","good");openCustomViewer(token);}
        else toast("Analysis finished but no result was returned","bad");
        return;
      }
      if(j.status==="failed"||j.status==="cancelled"){stopCustomJobPolling();S.customJobHidden=false;render();return;}
      if(S.customJobHidden)updateJobChip();else render();
    }catch(e){
      stopCustomJobPolling();
      if(!S.customJob||S.customJob.job_id!==jobId)return;
      if(e.status===404){
        S.customJob={...S.customJob,status:"failed",error:"The local server restarted or this job is no longer available. Nothing was added to your profiles — run the PGN again."};
        S.customJobHidden=false;render();
      }else toast("Lost connection to PGN analysis job","bad");
    }
  };
  S.customJobPoller=setInterval(tick,650);tick();
}
async function cancelCustomJob(){
  const j=S.customJob;if(!j||!["running","queued"].includes(j.status))return;
  if(!confirm("Stop this PGN analysis? Nothing has been saved yet."))return;
  try{
    const resp=await api("/api/jobs/"+j.job_id+"/cancel",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});
    if(resp.job)S.customJob=resp.job;render();
  }catch(e){toast(e.message||"Could not cancel","bad");}
}
function customJobBackground(){if(!S.customJob)return;S.customJobHidden=true;render();}
function customJobReset(){stopCustomJobPolling();S.customJob=null;S.customJobHidden=false;render();}
function retryCustomJob(){stopCustomJobPolling();S.customJob=null;S.customJobHidden=false;render();openCustomPgnModal();}
function renderCustomProgress(){
  const j=S.customJob;if(!j)return;
  const p=j.progress||{};
  const preset=presetInfo()[j.preset]||{label:j.preset};
  const stage=p.stage||"starting";
  const pct=j.status==="completed"?100:clamp(Number(p.pct||0),0,99.5);
  const elapsed=(j.status==="running"&&j.started_at)?Math.max(p.elapsed||0,Date.now()/1000-j.started_at):(p.elapsed||0);
  const steps=["Engine pass 1","Deep re-check","Save & open review"];
  const cur=(j.status==="failed"||j.status==="cancelled")?-1:(stage==="pass1"||stage==="starting")?0:(stage==="pass2"||stage==="building")?1:2;
  const logs=(j.logs||[]).slice(-30).map(l=>`<div class="log-line ${esc(l.level||"info")}"><span class="lt">${new Date(l.t*1000).toISOString().slice(11,19)}</span>${esc(l.message)}</div>`).join("")||`<div class="log-line"><span class="lt">--:--:--</span>Waiting for engine output…</div>`;
  const side=j.user_color==="black"?"Black":"White";
  let body="";
  if(j.status==="failed"){
    body=`<div class="callout callout-bad mt16"><b>Analysis failed:</b> ${esc(j.error||"unknown error")}
      ${j.trace?`<details class="mt8"><summary style="cursor:pointer">Technical trace</summary><pre class="mono small" style="white-space:pre-wrap">${esc(j.trace)}</pre></details>`:""}</div>
      <div class="mt16" style="display:flex;gap:8px;flex-wrap:wrap"><button class="btn btn-primary" onclick="customJobReset()">Back</button><button class="btn" onclick="retryCustomJob()">Open PGN form again</button></div>`;
  }else if(j.status==="cancelled"){
    body=`<div class="callout callout-info mt16"><b>Analysis cancelled.</b> ${esc(j.message||"Nothing was saved.")}</div>
      <div class="mt16" style="display:flex;gap:8px;flex-wrap:wrap"><button class="btn btn-primary" onclick="customJobReset()">Back</button><button class="btn" onclick="retryCustomJob()">Start another PGN</button></div>`;
  }else{
    body=`<div class="mt16" style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">
      <div class="small muted">Stockfish is evaluating the game locally. The review opens automatically when it finishes.</div>
      <div style="display:flex;gap:8px;flex-wrap:wrap"><button class="btn" onclick="cancelCustomJob()">Stop analysis</button><button class="btn btn-soft" onclick="customJobBackground()">Continue in background</button></div></div>`;
  }
  $("#view").innerHTML=`
  <div class="progress-card card">
    <div class="eyebrow">${j.status==="failed"?"One-off PGN analysis stopped":j.status==="cancelled"?"One-off PGN analysis cancelled":"One-off PGN analysis in progress"}</div>
    ${sec(`${esc(j.white||j.username||"PGN game")} vs ${esc(j.black||"")} <span class="pill">${esc(preset.label||j.preset)} · d${preset.base_depth||"?"}→d${preset.critical_depth||"?"}</span>`,
      `Analysing from ${side}'s side · one-off PGN, not added to any profile`,`<span class="mono muted small">${esc(j.job_id)}</span>`)}
    <div class="stepper">${steps.map((st,i)=>`<div class="step ${i===cur?"active":i<cur?"done":""}"><span class="sn">${i<cur?"✓":i+1}</span>${esc(st)}</div>${i<steps.length-1?'<span class="step-line"></span>':""}`).join("")}</div>
    <div class="progress-top"><div class="progress-msg">${esc(j.message||"Working…")}</div><div class="mono" style="font-size:18px;font-weight:750">${pct.toFixed(0)}%</div></div>
    <div class="progress-bar"><div class="progress-fill" style="width:${pct.toFixed(1)}%"></div></div>
    <div class="prog-stats">
      <div class="prog-stat"><div class="k">Pass 1 positions</div><div class="v">${p.pass1_done||0}<span class="muted small"> / ${p.pass1_total||"?"}</span></div></div>
      <div class="prog-stat"><div class="k">Deep re-checks</div><div class="v">${p.pass2_done||0}<span class="muted small"> / ${p.pass2_total||"?"}</span></div></div>
      <div class="prog-stat"><div class="k">Plies</div><div class="v">${p.plies||"?"}</div></div>
      <div class="prog-stat"><div class="k">Elapsed</div><div class="v">${fmtDuration(elapsed)}</div></div>
      <div class="prog-stat"><div class="k">Analysed side</div><div class="v">${esc(side)}</div></div>
    </div>
    <div class="logbox" id="logbox">${logs}</div>
    ${body}
  </div>`;
  const lb=$("#logbox");if(lb)lb.scrollTop=lb.scrollHeight;
}

/* ==========================================================================
   VIEW: Overview
   ========================================================================== */
const VIEWS={};
VIEWS.overview=function(p){
  const o=p.overview,q=p.quality,cv=p.conversion,tm=p.time,t=p.tactics,tp=p.training_plan;
  const topPct=q.moves?100*((q.labels.best||0)+(q.labels.excellent||0)+(q.labels.good||0))/q.moves:0;
  const comp=p.comparison,primary=o.primary_time_class;
  const signals=(o.signals||[]).map(s=>`<div class="sig ${esc(s.kind)}"><div class="sig-title">${esc(s.title)}</div><div class="sig-detail">${esc(s.detail)}</div></div>`).join("");
  const strengths=(o.strengths||[]).map(s=>barRow(s.name,s.score,{cls:"",value:fmtNum(s.score,0)})).join("");
  const weaknesses=(o.weaknesses||[]).map(s=>barRow(s.name,s.score,{cls:s.score<45?"bad":"warn",value:fmtNum(s.score,0)})).join("");
  const priorities=(tp.priorities||[]).slice(0,3).map(pr=>`<div class="prio"><div class="prio-num">${pr.rank}</div><div><div class="prio-title">${esc(pr.skill)} <span class="muted" style="font-weight:550">· ${fmtNum(pr.score,0)}/100</span></div><div class="prio-why">${esc(pr.why)}</div><div class="prio-target">Target: ${esc(pr.target)}</div></div></div>`).join("");
  const recent=(p.trends.game_series||[]).slice(-8).reverse();
  const recentRows=recent.map(s=>`<tr class="clickable" onclick="openViewer('${esc(s.game_id)}')">
    <td class="num">${esc(shortDate(s.date))}</td><td><span class="cell-main">${esc(s.opp_username||"?")}</span> <span class="muted">(${s.opp_rating||"?"})</span></td>
    <td><span class="badge badge-${esc(s.user_result)}">${esc(s.user_result)}</span></td><td>${esc(s.opening_family||"—")}</td>
    <td class="num"><b>${fmtNum(s.accuracy,1)}%</b></td><td class="num muted">${fmtNum(s.w_err,1)}</td><td class="num">${s.rating||"—"}</td></tr>`).join("");
  const series=p.trends.game_series||[];
  const accChart=lineChartSvg({height:180,series:[{name:"Rolling accuracy (10 games)",color:"var(--ch-1)",points:series.map(s=>({x:s.index,y:s.rolling_accuracy,tip:shortDate(s.date)})),area:true,fmt:v=>fmtNum(v,1)+"%"}],yFmt:v=>v.toFixed(0)+"%",xFmt:v=>"Game "+Math.round(v),xTicks:5,endLabel:true});
  const errChart=lineChartSvg({height:180,series:[{name:"Weighted errors / 100",color:"var(--ch-3)",points:series.map(s=>({x:s.index,y:s.rolling_w_err,tip:shortDate(s.date)})),area:true,fmt:v=>fmtNum(v,1)}],yFmt:v=>v.toFixed(0),xFmt:v=>"Game "+Math.round(v),xTicks:5,endLabel:true});
  return `
  <div class="hero card">
    <div>
      <div class="eyebrow">Player profile · ${esc(o.filter_label)}</div>
      <div class="hero-name">${esc(p.meta.username)} <span class="pill pill-green">${esc(o.archetype)}</span></div>
      <div class="hero-headline">${esc(o.headline)}</div>
      <div class="hero-desc">${esc(o.archetype_desc)}</div>
      <div class="hero-actions">
        <button class="btn btn-primary" onclick="setTab('skills')">Explore 15 skills</button>
        <button class="btn btn-soft" onclick="setTab('puzzles')">Train on your blunders (${(t.practice||[]).length})</button>
        <button class="btn btn-ghost" onclick="setTab('report')">Full report</button>
      </div>
    </div>
    <div class="hero-right">
      <div class="index-panel">
        <div class="index-num">${fmtNum(o.skill_index,0)}<small>/100</small></div>
        <div class="index-meta"><span class="grade-badge ${gradeCls(o.grade)}" style="font-size:13px;padding:3px 10px">${esc(o.grade)} · ${esc(o.grade_label)}</span><span class="small muted">ChessScope Index</span></div>
      </div>
      ${indexScaleSvg(o.skill_index)}
      <div class="hero-side-stats">
        <div><div class="k">Record</div><div class="v">${o.wins}W ${o.draws}D ${o.losses}L</div></div>
        <div><div class="k">Score</div><div class="v">${fmtNum(o.score_pct,1)}%</div></div>
        <div><div class="k">Accuracy</div><div class="v">${fmtNum(o.accuracy,1)}%</div></div>
        <div><div class="k">Performance</div><div class="v">${o.performance_rating?Math.round(o.performance_rating):"—"}</div></div>
        <div><div class="k">Est. Elo</div><div class="v">${o.estimated_rating??"—"}</div></div>
        <div><div class="k">Rating${primary?" ("+esc(primary)+")":""}</div><div class="v">${o.ratings.start??"—"} → ${o.ratings.end??"—"}</div></div>
        <div><div class="k">Peak</div><div class="v">${o.ratings.peak??"—"}</div></div>
      </div>
    </div>
  </div>
  ${comp?`<div class="callout callout-info mt16"><b>vs previous period</b> (${esc(comp.previous_period.from)} → ${esc(comp.previous_period.to)}, ${comp.previous_period.games} games): accuracy ${fmtSigned(comp.deltas.accuracy,1)} pts · score ${fmtSigned(comp.deltas.score_pct,1)} pts · weighted errors ${fmtSigned(comp.deltas.weighted_per_100,1)}/100 · blunders ${fmtSigned(comp.deltas.blunder_per_100,1)}/100${comp.deltas.conversion_rate!=null?" · conversion "+fmtSigned(comp.deltas.conversion_rate,1)+" pts":""}.</div>`:""}
  <div class="kpis mt16">
    ${kpi("Est. Elo",o.estimated_rating??"—",`Engine estimate from your move quality · opponents avg <b>${o.estimated_rating_opp??"—"}</b> · calculated, not your Chess.com rating`,{ico:"playstyle"})}
    ${kpi("Move accuracy",fmtNum(o.accuracy,1)+'<span class="unit">%</span>',`Opponents <b>${fmtNum(o.accuracy_opp,1)}%</b> · diff ${fmtSigned(o.accuracy_diff,1)} · ACPL <b>${fmtNum(o.acpl,0)}</b>`,{ico:"tactics"})}
    ${kpi("Blunder rate",fmtNum(q.rates.blunder,1)+'<span class="unit">/100</span>',`<b>${q.labels.blunder}</b> blunders · ${fmtNum(q.rates.mistake+q.rates.miss,1)} mistakes+misses · ${fmtNum(q.rates.inaccuracy,1)} inaccuracies /100`,{ico:"alert",vc:q.rates.blunder>3?"bad-v":q.rates.blunder<1.2?"good-v":"warn-v"})}
    ${kpi("Top moves",fmtNum(topPct,0)+'<span class="unit">%</span>',`<b>${q.labels.best}</b> best · ${q.labels.excellent} excellent · ${q.labels.good} good · ${q.labels.brilliant+q.labels.great} brilliant/great`,{ico:"check",vc:"good-v"})}
    ${kpi("Conversion",cv.reached_winning?fmtPct(cv.conversion_rate*100,0):"—",`<b>${cv.converted}/${cv.reached_winning}</b> winning positions won · <b>${cv.blown_wins}</b> blown · ${fmtNum(cv.points_dropped_from_winning,1)} pts dropped`,{ico:"endgames",vc:(cv.conversion_rate??0)<.5?"warn-v":"good-v"})}
    ${kpi("Time trouble",tm.available?fmtNum(tm.time_pressure.trouble.accuracy,1)+'<span class="unit">%</span>':"—",tm.available?`Normal <b>${fmtNum(tm.time_pressure.normal.accuracy,1)}%</b> · delta <b>${fmtSigned(tm.time_pressure.accuracy_delta,1)}</b> · ${tm.timeout.losses_on_time} losses on time`:"No clock annotations in this sample",{ico:"time"})}
    ${kpi("Endgame accuracy",p.endgames.overall.moves?fmtNum(p.endgames.overall.accuracy,1)+'<span class="unit">%</span>':"—",`${p.endgames.overall.moves} endgame moves (${p.endgames.overall.share}%) · score <b>${p.endgames.games.score_pct??"—"}%</b> in ${p.endgames.games.games} games`,{ico:"endgames"})}
    ${kpi("Opening edge",fmtSigned(p.skills.find(s=>s.id==="opening")?.stats.avg_eval_after_opening??0,2)+'<span class="unit">pawns</span>',`Opening accuracy <b>${fmtNum(p.skills.find(s=>s.id==="opening")?.stats.opening_accuracy,1)}%</b> · ${p.openings.breadth.unique_families} families · ${p.openings.leaks.length} leaks`,{ico:"openings",vc:(p.skills.find(s=>s.id==="opening")?.stats.avg_eval_after_opening??0)>=0?"good-v":"bad-v"})}
    ${kpi("Rating performance",o.performance_rating?Math.round(o.performance_rating):"—",`Avg opponent <b>${fmtNum(o.avg_opp_rating,0)}</b> · expected ${fmtNum(o.expected_score_pct,1)}% vs actual <b>${fmtNum(o.actual_score_pct,1)}%</b> (${fmtSigned(o.luck_delta,1)})`,{ico:"playstyle"})}
  </div>
  ${card(`<div class="card-title">Accuracy by game phase <span class="sub">your moves only · opening, middlegame and endgame</span></div>
    <div class="phase-strip wide">${["opening","middlegame","endgame"].map(ph=>{const g2=q.by_phase[ph]||{};return `<div class="phase-pill"><div class="ph-k">${ph[0].toUpperCase()+ph.slice(1)}</div><div class="ph-v">${g2.accuracy!=null?fmtNum(g2.accuracy,1)+"%":"—"}</div><div class="ph-n">${g2.moves||0} moves · ${fmtNum(g2.weighted_per_100||0,1)} weighted errors /100</div></div>`;}).join("")}</div>`)}
  ${sec("Coach's summary","What the numbers say about your chess right now")}
  <div class="grid g-2-1">
    ${card((o.summary_paragraphs||[]).map((para,i)=>`<p style="margin:${i?"12px":"0"} 0 0;color:${i===0?"var(--text-2)":"var(--muted)"};line-height:1.7;font-size:${i===0?"13.5px":"12.5px"}">${esc(para)}</p>`).join("")+`<div class="card-title mt20">Signals that stand out</div><div class="sig-list">${signals||'<div class="empty">Not enough data yet</div>'}</div>`)}
    ${card(`<div class="card-title">Strengths</div>${strengths||'<div class="empty">—</div>'}<div class="card-title mt20">Biggest leaks</div>${weaknesses||'<div class="empty">—</div>'}`)}
  </div>
  ${sec("Performance trends","How your level moves over time")}
  <div class="grid g2">
    ${card(`<div class="chart-title">Accuracy trend <span class="pill">rolling 10 games</span></div><div class="chart-sub">Per-game accuracy of your moves, smoothed.</div>${accChart}`)}
    ${card(`<div class="chart-title">Error rate trend <span class="pill">weighted / 100</span></div><div class="chart-sub">Lower is better. Blunders ×3.5, misses ×3, mistakes ×2, inaccuracies ×1.</div>${errChart}`)}
  </div>
  <div class="grid g-3-2 mt16">
    ${card(ratingChartHtml(p))}
    ${card(`<div class="card-title">Skill map <span class="sub">10 dimensions</span></div><div class="center">${radarSvg(p.radar,{size:380})}</div><div class="center mt8"><button class="btn btn-soft btn-sm" onclick="setTab('skills')">All 15 skills →</button></div>`)}
  </div>
  <div class="grid g-2-1 mt16">
    ${card(`<div class="card-title">Recent games <span class="sub">click a row to replay</span></div>${tbl(["Date","Opponent","Result","Opening",{t:"Accuracy",num:1},{t:"Err/100",num:1},{t:"Rating",num:1}],recentRows)}<div class="mt12"><button class="btn btn-ghost btn-sm" onclick="setTab('games')">All ${p.meta.games_analyzed} analyzed games →</button></div>`)}
    ${card(`<div class="card-title">Top 3 priorities <span class="sub">from your training plan</span></div>${priorities||'<div class="empty">—</div>'}<div class="mt12"><button class="btn btn-soft btn-sm" onclick="setTab('report')">Full training plan →</button></div>`)}
  </div>`;
};
function ratingChartHtml(p){
  const byClass=p.results.rating_series_by_class||{},keys=Object.keys(byClass).filter(k=>(byClass[k]||[]).length);
  const primary=p.results.primary_time_class;
  const tc=primary&&byClass[primary]&&byClass[primary].length?primary:(keys[0]||null);
  if(!tc)return `<div class="empty">No rating data</div>`;
  const series=keys.map(k=>({name:k[0].toUpperCase()+k.slice(1),color:TC_COLOR[k]||"var(--ch-4)",points:byClass[k].map((g,i)=>({x:i+1,y:g.rating,tip:shortDate(g.date)+" · "+g.result})),dot:2,width:k===tc?2.4:1.3,fmt:v=>Math.round(v)}));
  return `<div class="chart-title">Rating progression <span class="pill">${esc(tc)} highlighted</span></div><div class="chart-sub">Rating after each game, by time control.</div>${lineChartSvg({height:220,series,yFmt:v=>Math.round(v),xFmt:v=>"Game "+Math.round(v),xTicks:5})}${chartLegend(series)}`;
}

/* ==========================================================================
   VIEW: Skills
   ========================================================================== */
VIEWS.skills=function(p){
  const o=p.overview;
  const sorted=[...p.skills].sort((a,b)=>b.score-a.score);
  const bars=sorted.map(s=>barRow(s.name,s.score,{cls:s.score>=65?"":s.score>=45?"warn":"bad",value:fmtNum(s.score,0)})).join("");
  const cards=p.skills.map(s=>{
    const cls=s.score>=65?"high":s.score<40?"low":"";
    const stats=Object.entries(s.stats||{}).filter(([k,v])=>["number","string"].includes(typeof v)&&v!=null).slice(0,8)
      .map(([k,v])=>`<span class="skill-stat">${esc(k.replace(/_/g," "))}: <b>${esc(typeof v==="number"?(Math.abs(v)>=100?Math.round(v):Number.isInteger(v)?v:fmtNum(v,2)):v)}</b></span>`).join("");
    const ev=(s.evidence||[]).map(e=>`<li class="evidence-item">${esc(e.text)} — ${esc(e.note||labelName(e.label))} · <a href="#" onclick="openViewerFromEvent(event,'${esc(e.game_id)}',${e.ply})">review position</a></li>`).join("");
    return `<div class="card skill-card ${cls}">
      <div class="skill-head"><div><div class="skill-cat">${esc(s.category)} · weight ${fmtNum(s.weight,2)}</div><div class="skill-name">${esc(s.name)}</div></div>
      <div class="skill-score-wrap"><div class="skill-score">${fmtNum(s.score,0)}<small>/100</small></div><span class="grade-badge ${gradeCls(s.grade)}">${esc(s.grade)} · ${esc(s.grade_label)}</span></div></div>
      <div class="conf-row"><span>Confidence</span><div class="bar"><div class="bar-fill ${s.confidence>=.65?"":"warn"}" style="width:${(s.confidence*100).toFixed(0)}%"></div></div><span class="mono">${fmtNum(s.confidence*100,0)}%</span></div>
      <div class="skill-summary">${esc(s.summary)}</div>
      <div class="skill-stats">${stats}</div>
      ${ev?`<ul class="evidence-list">${ev}</ul>`:""}
      <details class="skill-details"><summary>What to do · drills</summary><h5>Advice</h5><ul>${(s.advice||[]).map(a=>`<li>${esc(a)}</li>`).join("")}</ul><h5>Drills</h5><ul>${(s.drills||[]).map(d=>`<li>${esc(d)}</li>`).join("")}</ul></details>
    </div>`;}).join("");
  return `
  ${sec("Skill profile","15 skills scored 0–100 from your moves, each with evidence, confidence and drills.",`<span class="pill pill-green">Index ${fmtNum(o.skill_index,1)} · ${esc(o.grade)} ${esc(o.grade_label)}</span>`)}
  <div class="grid g-1-2" style="align-items:start">
    <div style="display:flex;flex-direction:column;gap:14px;position:sticky;top:74px">
      ${card(`<div class="card-title">Radar <span class="sub">10 dimensions</span></div>${radarSvg(p.radar,{size:400})}`)}
      ${card(`<div class="card-title">Ranking <span class="sub">all 15 skills</span></div>${bars}`)}
    </div>
    <div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(350px,1fr));align-items:start">${cards}</div>
  </div>`;
};
function openViewerFromEvent(ev,gameId,ply){if(ev){ev.preventDefault();ev.stopPropagation();}openViewer(gameId,ply);}

/* ==========================================================================
   VIEW: Openings
   ========================================================================== */
VIEWS.openings=function(p){
  const op=p.openings,q=p.quality,sk=p.skills.find(s=>s.id==="opening"),b=op.breadth;
  const rows=op.families.filter(f=>S.openingColor==="all"||f.color===S.openingColor);
  const famTable=rows.map(f=>{
    const vc=f.verdict==="Leak"?"badge-loss":f.verdict==="Strength"?"badge-win":f.verdict==="Neutral"?"badge-draw":"badge-draw";
    const ex=(f.examples||[]).map(e=>`<a href="#" onclick="openViewerFromEvent(event,'${esc(e.game_id)}')" title="${esc(e.opp_username)} · ${esc(e.result)} · ${fmtNum(e.accuracy,1)}%">${esc((e.result||"?")[0].toUpperCase())}</a>`).join(" ");
    return `<tr><td><div class="cell-main">${esc(f.family)}</div><div class="cell-sub">${esc(((f.top_variations||[])[0]||{}).name||"").slice(0,56)}</div></td>
    <td><span class="badge badge-${esc(f.color)}">${esc(f.color)}</span></td><td class="num">${f.games}</td><td class="num">${f.wins}-${f.draws}-${f.losses}</td>
    <td style="min-width:96px"><div style="display:flex;align-items:center;gap:6px"><div class="bar" style="flex:1"><div class="bar-fill ${f.score_shrunk>=55?"":f.score_shrunk<=45?"bad":""}" style="width:${clamp(f.score_shrunk,0,100)}%"></div></div><span class="num">${fmtNum(f.score_shrunk,0)}%</span></div><div class="cell-sub">raw ${fmtNum(f.score_pct,0)}%</div></td>
    <td class="num">${fmtNum(f.opening_accuracy,1)}%</td><td class="num ${(f.open_eval_user_pawns??0)>=0?"good":"bad"}">${f.open_eval_user_pawns==null?"—":fmtSigned(f.open_eval_user_pawns,2)}</td>
    <td><span class="badge ${vc}">${esc(f.verdict)}</span></td><td class="num">${ex||"—"}</td></tr>`;}).join("");
  const leakCards=op.leaks.slice(0,6).map(x=>{
    const ex=(x.examples||[]).slice(0,2).map(e=>`<a href="#" onclick="openViewerFromEvent(event,'${esc(e.game_id)}')">${esc(e.opp_username)} (${esc(e.result)}, ${fmtNum(e.accuracy,0)}%)</a>`).join(" · ");
    return `<div class="card leak-card" style="padding:13px 15px"><div style="display:flex;justify-content:space-between;gap:8px;align-items:center"><b>${esc(x.family)}</b><span class="badge badge-${esc(x.color)}">${esc(x.color)}</span></div>
    <div class="small muted mt8">${x.games} games · ${x.wins}W ${x.draws}D ${x.losses}L · score ${fmtNum(x.score_pct,0)}% · opening acc ${fmtNum(x.opening_accuracy,1)}% · eval ${x.open_eval_user_pawns==null?"—":fmtSigned(x.open_eval_user_pawns,2)}</div>
    ${ex?`<div class="small mt8">${ex}</div>`:""}</div>`;}).join("");
  const firstMoves=(title,arr)=>card(`<div class="card-title">${title}</div>${arr.length?arr.slice(0,8).map(x=>barRow(x.move+"  ×"+x.games,x.score_pct,{cls:x.score_pct>=55?"":x.score_pct<=45?"bad":"",value:fmtNum(x.score_pct,0)+"%"})+`<div class="cell-sub" style="margin:-2px 0 6px">acc ${fmtNum(x.accuracy,1)}% · eval ${x.eval_after_opening==null?"—":fmtSigned(x.eval_after_opening,2)}</div>`).join(""):'<div class="empty">No games</div>'}`);
  const moveItems=(op.accuracy_by_move||[]).map(x=>({label:String(x.move_num),value:x.accuracy}));
  return `
  ${sec("Openings & repertoire","Every family you play: results, opening accuracy, and how you leave the opening.")}
  <div class="kpis">
    ${kpi("Opening accuracy",fmtNum(sk.stats.opening_accuracy,1)+'<span class="unit">%</span>',`${sk.stats.opening_moves} opening moves · ${fmtNum(sk.stats.opening_weighted_per_100,1)} weighted errors /100`,{ico:"openings"})}
    ${kpi("Eval after opening",fmtSigned(sk.stats.avg_eval_after_opening??0,2)+'<span class="unit">pawns</span>',"From your side, at the end of the opening phase",{ico:"playstyle",vc:(sk.stats.avg_eval_after_opening??0)>=0?"good-v":"bad-v"})}
    ${kpi("Repertoire breadth",b.unique_families+'<span class="unit">families</span>',`${b.unique_variations} top variations · ${b.unique_eco} ECO codes · top family ${fmtNum(b.top_family_share,0)}%`,{ico:"games"})}
    ${kpi("Flagged leaks",op.leaks.length,`${op.strengths.length} strengths · opening skill ${fmtNum(sk.score,0)}/100 (${esc(sk.grade)})`,{ico:"alert",vc:op.leaks.length?"bad-v":"good-v"})}
  </div>
  ${op.leaks.length?sec("Opening leaks to fix first","Low score, or opening accuracy well below your average")+`<div class="grid g3">${leakCards}</div>`:`<div class="callout callout-good mt16">No opening family meets the leak threshold yet — ${b.unique_families} families across ${p.meta.games_analyzed} analyzed games.</div>`}
  <div class="grid g2 mt16">${firstMoves("First moves as White",op.white_first_moves)}${firstMoves("First replies as Black",op.black_responses)}</div>
  <div class="grid g-3-2 mt16" style="align-items:start">
    ${card(`<div class="card-title">Opening families <span class="sub">shrunk score pulls small samples toward 50%</span></div>
      <div class="mb12" style="display:flex;gap:6px">${["all","white","black"].map(c=>`<button class="fchip ${S.openingColor===c?"active":""}" onclick="S.openingColor='${c}';renderView()">${c[0].toUpperCase()+c.slice(1)}</button>`).join("")}</div>
      ${tbl(["Opening","Colour",{t:"G",num:1},{t:"W-D-L",num:1},"Score (shrunk)",{t:"Open acc",num:1},{t:"Eval",num:1},"Verdict","Games"],famTable)}`)}
    <div style="display:flex;flex-direction:column;gap:14px">
      ${card(`<div class="chart-title">Accuracy through the opening</div><div class="chart-sub">Average move accuracy, moves 1–12</div>${barChartSvg(moveItems,{yMax:100,yFmt:v=>v.toFixed(0)+"%",valFmt:v=>v?fmtNum(v,0):"",tipFmt:v=>fmtNum(v,1)+"%",height:175})}`)}
      ${card(`<div class="chart-title">Accuracy by phase</div>${barChartSvg(["opening","middlegame","endgame"].map(ph=>({label:ph[0].toUpperCase()+ph.slice(1),value:q.by_phase[ph].accuracy||0})),{yMax:100,yFmt:v=>v.toFixed(0)+"%",valFmt:v=>fmtNum(v,1)+"%",tipFmt:v=>fmtNum(v,1)+"%",height:160})}`)}
    </div>
  </div>`;
};

/* ==========================================================================
   VIEW: Tactics & errors
   ========================================================================== */
function galleryCard(x){
  const arrows=[];
  if(x.uci)arrows.push({from:x.uci.slice(0,2),to:x.uci.slice(2,4),color:"var(--red)"});
  if(x.best_uci&&x.best_uci!==x.uci)arrows.push({from:x.best_uci.slice(0,2),to:x.best_uci.slice(2,4),color:"var(--green)"});
  const tags=(x.themes||[]).map(t=>`<span class="tag theme">${esc(t)}</span>`).join("")||`<span class="tag">${esc(labelName(x.label))}</span>`;
  return `<div class="card blunder-card">
    <div class="bc-top"><div><div class="bc-move">${labSpan(x.label,x.san)} <span class="muted small">move ${x.move_num}</span></div>
    <div class="bc-meta">${esc(x.opp_username)} (${x.opp_rating||"?"}) · ${esc(x.time_class)} · ${esc(shortDate(x.date))}<br>${esc(x.opening_family)} · ${esc(x.phase)}</div></div>
    <span class="badge badge-loss">${labelName(x.label)}</span></div>
    <div class="bc-board">${renderBoard(x.fen_before,{orientation:x.user_color,arrows,coords:false})}</div>
    <div class="bc-line"><span class="played">✗ ${esc(x.san)}</span> → <span class="best">✓ ${esc(x.best_san||"—")}</span></div>
    <div class="bc-eval">Win probability ${fmtNum(x.win_before,0)}% → ${fmtNum(x.win_after,0)}% (${fmtSigned(-x.delta_win,1)} pts)</div>
    <div>${tags}</div>
    <div class="bc-foot"><span class="small muted">${esc(x.user_result)}</span><span><a class="open-link" href="#" onclick="openViewerFromEvent(event,'${esc(x.game_id)}',${x.ply})">Replay</a> ${x.url?`<a class="open-link muted" href="${esc(x.url)}" target="_blank" rel="noopener" style="margin-left:8px">Chess.com ↗</a>`:""}</span></div>
  </div>`;
}
VIEWS.tactics=function(p){
  const q=p.quality,t=p.tactics;
  const segs=LABEL_ORDER.map(l=>({label:labelName(l),value:q.labels[l]||0,color:labColor(l)})).filter(s=>s.value>0);
  const legend=LABEL_ORDER.map(l=>`<div class="ql-row"><span class="ql-dot" style="background:${labColor(l)}"></span><span class="lab-${l}" style="font-weight:650">${labelName(l)}</span><span class="ql-cnt">${q.labels[l]||0}</span><span class="ql-pct">${fmtNum(100*(q.labels[l]||0)/Math.max(1,q.moves),1)}%</span></div>`).join("");
  const maxCount=Math.max(1,...t.themes.map(x=>x.count));
  const themes=t.themes.slice(0,14).map(th=>`<div class="motif-row">
    <div><div class="motif-name">${esc(th.theme)}</div><div class="motif-meta">avg ${fmtNum(th.avg_loss_win,0)}% win prob lost</div></div>
    <div class="motif-bar"><div class="bar"><div class="bar-fill ${th.theme.startsWith("Missed")?"blue":"warn"}" style="width:${(100*th.count/maxCount).toFixed(0)}%"></div></div></div>
    <div class="right"><b>${th.count}</b> <span class="muted small">× · ${fmtNum(th.per_100,1)}/100</span></div>
    ${th.examples&&th.examples[0]?`<div class="motif-ex">e.g. ${esc(th.examples[0].text)} — ${esc(th.examples[0].note)} · <a href="#" onclick="openViewerFromEvent(event,'${esc(th.examples[0].game_id)}',${th.examples[0].ply})">review</a></div>`:""}
  </div>`).join("")||'<div class="empty">No recurring error themes yet</div>';
  const gallery=(t.blunder_gallery||[]).filter(x=>S.galleryFilter==="all"||(S.galleryFilter==="miss"?x.label==="miss":x.label===S.galleryFilter));
  const filt=[["all","All major errors"],["blunder","Blunders"],["miss","Misses"],["mistake","Mistakes"]].map(([k,n])=>`<button class="fchip ${S.galleryFilter===k?"active":""}" onclick="S.galleryFilter='${k}';renderView()">${n}</button>`).join("");
  const stateItems=["winning","better","balanced","worse","losing"].map(n=>({label:n[0].toUpperCase()+n.slice(1),value:q.by_state[n].accuracy||0,color:n==="winning"||n==="better"?"var(--ch-1)":n==="balanced"?"var(--ch-2)":"var(--ch-6)",dim:!q.by_state[n].moves}));
  const greats=(t.great_moves||[]).slice(0,12).map(g=>`<tr class="clickable" onclick="openViewer('${esc(g.game_id)}',${g.ply})"><td class="num">${g.move_num}. <b class="lab-${g.kind}">${esc(g.san)}</b></td><td><span class="badge ${g.kind==="brilliant"?"badge-win":"badge-draw"}">${esc(g.kind)}</span></td><td>${(g.tags||[]).map(x=>`<span class="tag motif">${esc(x)}</span>`).join("")||"—"}</td><td class="num">${fmtNum(g.win_before,0)}% → ${fmtNum(g.win_after,0)}%</td><td>${esc(g.opp_username)} (${g.opp_rating||"?"})</td><td class="num muted">${esc(shortDate(g.date))}</td></tr>`).join("");
  return `
  ${sec("Tactics, errors & recurring themes","Every mistake gets a motif: what you allowed, what you missed, and what it cost.")}
  <div class="grid g-1-2">
    ${card(`<div class="card-title">Move quality <span class="sub">${fmtInt(q.moves)} moves</span></div>${stackedBarSvg(segs)}<div class="ql-legend">${legend}</div>
      <div class="callout mt12">Tactical errors: <b>${fmtNum(t.tactical_error_share,0)}%</b> · quiet/positional: <b>${fmtNum(t.quiet_error_share,0)}%</b>. Opponents offered <b>${t.opp_errors_faced}</b> clear errors; you punished <b>${t.opp_errors_exploited}</b> (${fmtNum((t.opp_punish_rate||0)*100,0)}%).</div>`)}
    <div class="grid g2" style="align-content:start">
      ${card(`<div class="chart-title">Accuracy by phase</div>${barChartSvg(["opening","middlegame","endgame"].map(ph=>({label:ph[0].toUpperCase()+ph.slice(1),value:q.by_phase[ph].accuracy||0})),{yMax:100,yFmt:v=>v.toFixed(0)+"%",valFmt:v=>fmtNum(v,1)+"%",tipFmt:v=>fmtNum(v,1)+"%",height:172})}`)}
      ${card(`<div class="chart-title">Accuracy by position state</div><div class="chart-sub">Win probability before your move</div>${barChartSvg(stateItems,{yMax:100,yFmt:v=>v.toFixed(0)+"%",valFmt:v=>v?fmtNum(v,0):"",tipFmt:v=>fmtNum(v,1)+"%",height:172})}`)}
      ${card(`<div class="chart-title">Accuracy by move number</div>${barChartSvg((q.by_move_bucket||[]).map(x=>({label:x.bucket,value:x.accuracy||0,color:"var(--ch-2)"})),{yMax:100,yFmt:v=>v.toFixed(0)+"%",valFmt:v=>v?fmtNum(v,0):"",tipFmt:v=>fmtNum(v,1)+"%",height:172})}`)}
      ${card(`<div class="chart-title">Errors by phase</div>${["opening","middlegame","endgame"].map(ph=>{const e=q.errors_by_phase[ph];return barRow(ph[0].toUpperCase()+ph.slice(1),e.share_of_errors,{cls:"bad",value:e.count});}).join("")}<div class="small muted mt8">${t.missed_wins_count} missed wins · ${t.missed_mates_count} missed mates · ${t.hanging_errors} hanging-piece errors · ${t.back_rank_errors} back-rank/mate errors</div>`)}
    </div>
  </div>
  <div class="grid g-3-2 mt16" style="align-items:start">
    ${card(`<div class="card-title">Recurring error themes <span class="sub">ranked by frequency</span></div>${themes}`)}
    ${card(`<div class="card-title">Brilliant & great finds</div>${greats?tbl(["Move","Type","Motifs",{t:"Win%",num:1},"Opponent",{t:"Date",num:1}],greats):'<div class="empty">No brilliant/great moves detected yet</div>'}
      <div class="callout mt12"><b>${t.sacrifices_count}</b> sacrifices played, <b>${t.sound_sacrifices}</b> sound · <b>${t.free_capture_count}</b> captures of hanging/loose pieces · <b>${t.missed_wins_count}</b> missed wins.</div>`)}
  </div>
  ${sec("Blunder gallery","Your costliest moments — red arrow: played, green arrow: engine's choice.",`<div style="display:flex;gap:6px;flex-wrap:wrap">${filt}</div>`)}
  <div class="gallery">${gallery.map(galleryCard).join("")||'<div class="empty">No errors of this type — well played.</div>'}</div>`;
};

/* ==========================================================================
   VIEW: Endgames & conversion
   ========================================================================== */
VIEWS.endgames=function(p){
  const cv=p.conversion,eg=p.endgames,q=p.quality,t=p.tactics;
  const sk=p.skills.find(s=>s.id==="endgame"),skc=p.skills.find(s=>s.id==="conversion");
  const typeRows=(eg.types||[]).map(x=>`<tr><td><span class="cell-main">${esc(x.type)}</span></td><td class="num">${x.moves}</td><td class="num">${x.share}%</td><td class="num"><b>${fmtNum(x.accuracy,1)}%</b></td><td class="num">${fmtNum(x.acpl,1)}</td><td class="num">${fmtNum(x.weighted_per_100,1)}</td><td class="num">${x.labels.blunder||0}</td></tr>`).join("");
  const blownRows=(cv.blown_win_examples||[]).map(x=>`<tr class="clickable" onclick="openViewer('${esc(x.game_id)}')"><td class="num">${esc(shortDate(x.date))}</td><td><span class="cell-main">${esc(x.opp_username)}</span> <span class="muted">(${x.opp_rating||"?"})</span></td><td><span class="badge badge-${esc(x.user_result)}">${esc(x.user_result)}</span></td><td class="num warn"><b>${fmtNum(x.max_wp,0)}%</b></td><td class="num">${fmtNum(x.min_wp,0)}%</td><td>${esc(x.opening_family)}</td><td>${esc(x.time_class)}</td><td class="num">${fmtNum(x.accuracy,1)}%</td><td class="num muted">${esc(x.termination_reason||"")}</td></tr>`).join("");
  const comebackRows=(cv.comeback_examples||[]).map(x=>`<tr class="clickable" onclick="openViewer('${esc(x.game_id)}')"><td class="num">${esc(shortDate(x.date))}</td><td><span class="cell-main">${esc(x.opp_username)}</span> <span class="muted">(${x.opp_rating||"?"})</span></td><td><span class="badge badge-${esc(x.user_result)}">${esc(x.user_result)}</span></td><td class="num bad"><b>${fmtNum(x.min_wp,0)}%</b></td><td class="num">${fmtNum(x.max_wp,0)}%</td><td>${esc(x.opening_family)}</td><td>${esc(x.time_class)}</td><td class="num">${fmtNum(x.accuracy,1)}%</td></tr>`).join("");
  const stateRows=["winning","balanced","losing"].map(k=>{const g=q.by_state[k];return `<tr><td>${STATE_NAMES[k]}</td><td class="num">${g.moves}</td><td class="num"><b>${fmtNum(g.accuracy,1)}%</b></td><td class="num">${fmtNum(g.acpl,1)}</td><td class="num">${fmtNum(g.weighted_per_100,1)}</td><td class="num">${g.labels.blunder||0}</td></tr>`;}).join("");
  return `
  ${sec("Conversion, composure & endgames","Winning a won game is a skill. So is saving a lost one.",`<span class="pill pill-green">Conversion ${fmtNum(skc.score,0)}/100 · Endgame ${fmtNum(sk.score,0)}/100</span>`)}
  <div class="kpis k5">
    ${kpi("Winning positions",cv.reached_winning,"games reaching ≥80% win probability",{ico:"tactics"})}
    ${kpi("Converted",cv.reached_winning?fmtPct(cv.conversion_rate*100,0):"—",`<b>${cv.converted}</b> wins from ${cv.reached_winning} · ${cv.blown_wins} blown (${cv.severe_blown_wins} from ≥90%)`,{ico:"check",vc:(cv.conversion_rate??0)>=.7?"good-v":(cv.conversion_rate??0)<.5?"bad-v":"warn-v"})}
    ${kpi("Points dropped",fmtNum(cv.points_dropped_from_winning,1),"points thrown away from winning positions",{ico:"alert",vc:cv.points_dropped_from_winning>2?"bad-v":""})}
    ${kpi("Losing positions saved",cv.reached_losing?fmtPct(cv.save_rate*100,0):"—",`<b>${cv.saved}/${cv.reached_losing}</b> saved · ${cv.comebacks} comeback wins · ${cv.draws_from_losing} draws · +${fmtNum(cv.points_gained_from_losing,1)} pts`,{ico:"endgames",vc:"good-v"})}
    ${kpi("Missed opportunities",t.missed_wins_count+t.missed_mates_count,`<b>${t.missed_wins_count}</b> missed wins · <b>${t.missed_mates_count}</b> missed mates · accuracy while winning <b>${fmtNum(q.by_state.winning.accuracy,1)}%</b>`,{ico:"alert",vc:"warn-v"})}
  </div>
  <div class="grid g2 mt16" style="align-items:start">
    ${card(`<div class="card-title">Accuracy by game state <span class="sub">win probability before your move</span></div>${tbl(["State",{t:"Moves",num:1},{t:"Accuracy",num:1},{t:"ACPL",num:1},{t:"Err/100",num:1},{t:"Blunders",num:1}],stateRows)}
      <div class="callout mt12">In <b>close games</b> (avg distance from 50% ≤ 8 pts) you scored <b>${fmtPct(cv.close_games.score_pct,1)}</b> at <b>${fmtPct(cv.close_games.accuracy,1)}</b> accuracy over ${cv.close_games.games} games; in decisive games <b>${fmtPct(cv.decisive_games.score_pct,1)}</b> at ${fmtPct(cv.decisive_games.accuracy,1)}.</div>`)}
    ${card(`<div class="card-title">Endgame profile <span class="sub">${eg.overall.moves} moves · ${eg.overall.share}% of your moves</span></div>
      <div class="grid g4" style="gap:8px">
        ${kpi("Accuracy",fmtNum(eg.overall.accuracy,1)+"%","",{})}
        ${kpi("ACPL",fmtNum(eg.overall.acpl,0),"",{})}
        ${kpi("Score",fmtPct(eg.games.score_pct,0),"",{})}
        ${kpi("vs other phases",fmtSigned(eg.accuracy_delta_vs_rest,1),"",{})}
      </div>
      <div class="mt12">${tbl(["Endgame type",{t:"Moves",num:1},{t:"Share",num:1},{t:"Accuracy",num:1},{t:"ACPL",num:1},{t:"Err/100",num:1},{t:"Blunders",num:1}],typeRows)}</div>
      <div class="small muted mt8">Long games (60+ plies): ${eg.long_games.games} games, score <b>${fmtPct(eg.long_games.score_pct,1)}</b>, accuracy ${fmtPct(eg.long_games.accuracy,1)}.</div>`)}
  </div>
  ${sec("Blown wins","Reached ≥80% win probability but did not win — click to replay the turning points.")}
  ${tbl(["Date","Opponent","Result",{t:"Peak win%",num:1},{t:"Lowest",num:1},"Opening","Format",{t:"Accuracy",num:1},"Ended by"],blownRows)}
  ${sec("Comebacks","Were ≤20% but fought back to win or draw.")}
  ${tbl(["Date","Opponent","Result",{t:"Lowest win%",num:1},{t:"Peak",num:1},"Opening","Format",{t:"Accuracy",num:1}],comebackRows)}`;
};

/* ==========================================================================
   VIEW: Time & mindset
   ========================================================================== */
VIEWS.time=function(p){
  const tm=p.time,ps=p.psychology;
  const skT=p.skills.find(s=>s.id==="time_management"),skM=p.skills.find(s=>s.id==="mental");
  const tilt=ps.tilt;
  const tiltRows=[["After a win",tilt.after_win],["After a loss",tilt.after_loss],["After a draw",tilt.after_draw],["Baseline (all games)",tilt.baseline]].map(([n,d])=>`<tr><td class="cell-main">${n}</td><td class="num">${d.games}</td><td class="num"><b>${fmtPct(d.score_pct,1)}</b></td><td class="num">${fmtPct(d.accuracy,1)}</td><td class="num">${fmtNum(d.w_err,1)}</td></tr>`).join("");
  const sessionRows=(ps.sessions.by_index||[]).map(x=>({label:x.bucket,value:x.accuracy||0,color:"var(--ch-2)"}));
  const hourData=(ps.by_hour||[]).filter(x=>x.games>0).map(x=>({label:x.bucket,value:x.score_pct||0}));
  const weekdayRows=(ps.by_weekday||[]).map(x=>barRow(x.day+"  ×"+x.games,x.score_pct||0,{cls:(x.score_pct||0)>=55?"":(x.score_pct||0)<=45?"bad":"",value:fmtPct(x.score_pct,0)})).join("");
  const activity=p.trends.activity_by_day||[];const actMap={};activity.forEach(a=>actMap[a.date]=a);
  let heatHtml='<div class="empty">No activity data</div>';
  if(activity.length){
    const first=new Date(activity[0].date+"T00:00:00Z"),last=new Date(activity[activity.length-1].date+"T00:00:00Z");
    const start=new Date(first);start.setUTCDate(start.getUTCDate()-((start.getUTCDay()+6)%7));
    const cells=[];const cur=new Date(start);
    while(cur<=last){const key=cur.toISOString().slice(0,10),a=actMap[key],g=a?a.games:0;
      const lvl=g===0?"":g<=1?"l1":g<=3?"l2":g<=6?"l3":"l4";
      cells.push(`<div class="heat-cell ${lvl}" title="${key}: ${g} game${g===1?"":"s"}${a?" · "+fmtNum(a.accuracy,1)+"% acc":""}"></div>`);cur.setUTCDate(cur.getUTCDate()+1);}
    heatHtml=`<div class="heat">${cells.join("")}</div><div class="small muted mt8">${esc(activity[0].date)} → ${esc(activity[activity.length-1].date)} · ${activity.length} active days</div>`;
  }
  let timeBlock=`<div class="callout">No clock annotations were available for these games (daily games or missing PGN clocks).</div>`;
  if(tm.available){
    const tp=tm.time_pressure;
    const spentItems=(tm.by_time_spent||[]).filter(x=>x.moves>0).map(x=>({label:x.bucket,value:x.accuracy||0}));
    const clockItems=(tm.by_clock||[]).filter(x=>x.moves>0).map(x=>({label:x.bucket,value:x.accuracy||0,color:x.bucket==="0-5%"||x.bucket==="5-10%"?"var(--ch-6)":x.bucket==="10-20%"?"var(--ch-3)":"var(--ch-1)"}));
    const phaseTime=(tm.by_phase||[]).map(x=>`<tr><td class="cell-main" style="text-transform:capitalize">${esc(x.phase)}</td><td class="num">${x.moves}</td><td class="num">${fmtNum(x.avg_spent,2)}s</td><td class="num">${fmtNum(x.median_spent,2)}s</td><td class="num">${fmtPct(x.accuracy,1)}</td></tr>`).join("");
    timeBlock=`
    <div class="kpis k5">
      ${kpi("Avg time / move",fmtNum(tm.think.avg_spent,1)+'<span class="unit">s</span>',`median ${fmtNum(tm.think.median_spent,1)}s · good moves ${fmtNum(tm.think.avg_on_good_moves,1)}s vs errors ${fmtNum(tm.think.avg_on_errors,1)}s`,{ico:"time"})}
      ${kpi("Time-trouble accuracy",fmtPct(tp.trouble.accuracy,1),`${tp.trouble.moves} moves (${tp.trouble_share}%) · normal <b>${fmtPct(tp.normal.accuracy,1)}</b> · delta <b>${fmtSigned(tp.accuracy_delta,1)}</b>`,{ico:"alert",vc:(tp.accuracy_delta??0)<-5?"bad-v":"good-v"})}
      ${kpi("Losses on time",tm.timeout.losses_on_time,`<b>${fmtNum(tm.timeout.loss_share,0)}%</b> of losses · ${fmtNum(tm.timeout.per_100_games,1)} per 100 games · won ${tm.timeout.wins_on_time} on time`,{ico:"time",vc:tm.timeout.losses_on_time>5?"bad-v":"warn-v"})}
      ${kpi("Instant moves",fmtPct(tm.instant.accuracy,1),`${tm.instant.moves} moves under 0.5s (${tm.instant_share}%) · ${fmtNum(tm.instant.weighted_per_100,1)} err/100 · fast &lt;1.5s: ${tm.fast_share}%`,{ico:"puzzles"})}
      ${kpi("Flag-risk games",tm.pace.flag_risk_games,`clock dropped ≤10% of base (${tm.pace.flag_risk_share}% of games) · avg game ${fmtNum(tm.pace.avg_game_minutes,1)} min`,{ico:"alert"})}
    </div>
    <div class="grid g2 mt16">
      ${card(`<div class="chart-title">Accuracy by time spent</div><div class="chart-sub">Do faster moves cost you accuracy?</div>${barChartSvg(spentItems,{yMax:100,yFmt:v=>v.toFixed(0)+"%",valFmt:v=>v?fmtNum(v,0):"",tipFmt:v=>fmtNum(v,1)+"%",height:175})}`)}
      ${card(`<div class="chart-title">Accuracy by clock remaining</div><div class="chart-sub">Share of your starting clock left when moving</div>${barChartSvg(clockItems,{yMax:100,yFmt:v=>v.toFixed(0)+"%",valFmt:v=>v?fmtNum(v,0):"",tipFmt:v=>fmtNum(v,1)+"%",height:175})}`)}
    </div>
    <div class="grid g-2-1 mt16" style="align-items:start">
      ${card(`<div class="card-title">Time trouble deep dive</div>
        <div class="grid g3">
          ${kpi("In time trouble",fmtPct(tp.trouble.accuracy,1),`${tp.trouble.moves} moves · ${fmtNum(tp.trouble.weighted_per_100,1)} err/100 · ${tp.trouble.labels.blunder||0} blunders`)}
          ${kpi("Normal clock",fmtPct(tp.normal.accuracy,1),`${tp.normal.moves} moves · ${fmtNum(tp.normal.weighted_per_100,1)} err/100 · ${tp.normal.labels.blunder||0} blunders`)}
          ${kpi("Time-trouble cost",fmtSigned(tp.accuracy_delta,1),`accuracy points · ${fmtSigned(tp.error_delta,1)} weighted errors /100`,{vc:(tp.accuracy_delta??0)<0?"bad-v":"good-v"})}
        </div>
        <div class="callout mt12"><b>Coach note:</b> ${esc(skT.summary)}</div>
        ${(tm.timeout.examples||[]).length?`<div class="small muted mt12">Recent losses on time: ${tm.timeout.examples.map(e=>`<a href="#" onclick="openViewerFromEvent(event,'${esc(e.game_id)}')">${esc(e.opp_username)} (${esc(e.time_class)}, ${esc(shortDate(e.date))})</a>`).join(" · ")}</div>`:""}`)}
      ${card(`<div class="card-title">Think time by phase</div>${tbl(["Phase",{t:"Moves",num:1},{t:"Avg",num:1},{t:"Med",num:1},{t:"Acc",num:1}],phaseTime)}`)}
    </div>`;
  }
  return `
  ${sec("Time management & clock","How you spend your clock, and what happens when it runs low.",`<span class="pill pill-green">Time ${fmtNum(skT.score,0)}/100 · Tilt resistance ${fmtNum(skM.score,0)}/100</span>`)}
  ${timeBlock}
  ${sec("Mindset: tilt, streaks, sessions & timing","Performance after wins and losses, fatigue within sessions, best hours (UTC).")}
  <div class="grid g-2-1" style="align-items:start">
    ${card(`<div class="card-title">Momentum & tilt</div>${tbl(["Previous game",{t:"Games",num:1},{t:"Score",num:1},{t:"Accuracy",num:1},{t:"Err/100",num:1}],tiltRows)}
      <div class="callout ${(tilt.accuracy_gap_loss_minus_win??0)<-2?"callout-bad":"callout-good"} mt12">${tilt.accuracy_gap_loss_minus_win==null?"Not enough consecutive games to measure tilt yet.":`Accuracy after a loss vs after a win: <b>${fmtSigned(tilt.accuracy_gap_loss_minus_win,1)} points</b> · score gap <b>${fmtSigned(tilt.score_gap_loss_minus_win,1)} points</b>. After a sloppy game, the next game averages <b>${fmtPct(tilt.after_sloppy_game.accuracy,1)}</b> accuracy over ${tilt.after_sloppy_game.games} games.`}</div>
      <div class="callout mt12"><b>Coach note:</b> ${esc(skM.summary)}</div>`)}
    ${card(`<div class="card-title">Streaks & risk</div><div class="grid g2" style="gap:8px">
      ${kpi("Longest win streak",ps.streaks.max_win_streak,"",{vc:"good-v"})}
      ${kpi("Longest losing streak",ps.streaks.max_loss_streak,"",{vc:"bad-v"})}
      ${kpi("Current",ps.streaks.current.length+'<span class="unit">'+esc(ps.streaks.current.type||"")+"</span>","")}
      ${kpi("Eval volatility",fmtNum(ps.risk.avg_eval_volatility,1),"std of win%")}
      ${kpi("Sacrifices / game",fmtNum(ps.risk.sacrifices_per_game,2),"")}
      ${kpi("Early queen games",fmtNum(ps.risk.early_queen_game_share,0)+"%","")}
    </div>`)}
  </div>
  <div class="grid g3 mt16" style="align-items:start">
    ${card(`<div class="chart-title">Games within a session</div><div class="chart-sub">Sessions = games within 45 min · ${ps.sessions.count} sessions, avg ${fmtNum(ps.sessions.avg_games,1)} games</div>${barChartSvg(sessionRows,{yMax:100,yFmt:v=>v.toFixed(0)+"%",valFmt:v=>v?fmtNum(v,0):"",tipFmt:v=>fmtNum(v,1)+"%",height:170})}<div class="small muted mt8">Fatigue delta (4th+ game vs 1st): <b class="${(ps.sessions.fatigue_delta??0)<0?"bad":"good"}">${fmtSigned(ps.sessions.fatigue_delta,1)}</b> accuracy points.</div>`)}
    ${card(`<div class="chart-title">Score by UTC time-of-day</div><div class="chart-sub">4-hour blocks · all games in selection</div>${hourData.length?barChartSvg(hourData,{yMax:100,yFmt:v=>v.toFixed(0)+"%",valFmt:v=>v?fmtNum(v,0):"",tipFmt:v=>fmtNum(v,1)+"%",height:170}):'<div class="empty">No data</div>'}`)}
    ${card(`<div class="card-title">Score by weekday <span class="sub">UTC</span></div>${weekdayRows||'<div class="empty">No data</div>'}`)}
  </div>
  ${card(`<div class="card-title">Activity heatmap <span class="sub">games per day</span></div>${heatHtml}`,"mt16")}`;
};

/* ==========================================================================
   VIEW: Playstyle
   ========================================================================== */
VIEWS.playstyle=function(p){
  const ps=p.playstyle,ft=p.features||{},tm=p.time,q=p.quality,mr=ft.move_rates||{};
  const dims=ps.dimensions.map(d=>`<div class="card" style="padding:13px 15px"><div style="display:flex;justify-content:space-between;gap:10px;align-items:baseline"><b>${esc(d.name)}</b><span class="mono" style="font-weight:750;color:var(--green)">${fmtNum(d.score,0)}</span></div><div class="conf-row" style="margin:4px 0 8px"><div class="bar"><div class="bar-fill ${d.score>=60?"":d.score<40?"bad":""}" style="width:${d.score}%"></div></div></div><div class="small muted">${esc(d.desc)}</div><div class="small mt8" style="color:var(--text-2)">${(d.reads||[]).map(r=>esc(r)).join(" · ")}</div></div>`).join("");
  const kv=(k,v)=>`<div style="display:flex;justify-content:space-between;gap:10px;padding:6px 0;border-bottom:1px solid var(--line);font-size:12.5px"><span class="muted">${k}</span><b class="num">${v}</b></div>`;
  return `
  <div class="hero card">
    <div>
      <div class="eyebrow">Playstyle DNA</div>
      <div class="hero-name">${esc(ps.archetype)}</div>
      <div class="hero-desc" style="margin-top:12px">${esc(ps.archetype_desc)}</div>
      <div class="hero-actions">${(ps.signature||[]).map(s=>`<span class="pill pill-green">${esc(s.name)} ${fmtNum(s.score,0)}</span>`).join("")}</div>
    </div>
    <div class="center">${radarSvg(ps.dimensions.map(d=>({axis:d.name,score:d.score})),{size:400})}</div>
  </div>
  <div class="grid g4 mt16" style="align-items:start">${dims}</div>
  ${sec("What your moves are made of","Raw move-rate and board-feature statistics behind the style dimensions.")}
  <div class="grid g3" style="align-items:start">
    ${card(`<div class="card-title">Move mix <span class="sub">% of your moves</span></div>${["capture","check","pawn","minor","rook","queen","king","castle","sacrifice","tactical_motif"].map(k=>barRow(k.replace("_"," "),mr[k]||0,{max:Math.max(40,mr[k]||0),value:fmtNum(mr[k]||0,1)+"%"})).join("")}`)}
    ${card(`<div class="card-title">Positional fingerprint <span class="sub">avg per move, non-endgame</span></div>
      ${kv("Piece mobility",fmtNum(ft.avg_mobility,1))}${kv("Opponent mobility",fmtNum(ft.avg_opp_mobility,1))}${kv("Centre + ext. centre control",fmtNum(ft.avg_center,1))}${kv("Space (opp. half)",fmtNum(ft.avg_space,1))}
      ${kv("Pawn structure index",fmtNum(p.skills.find(s=>s.id==="positional")?.stats.structure_index,0)+"/100")}${kv("Avg doubled pawns",fmtNum(ft.avg_doubled,2))}${kv("Avg isolated pawns",fmtNum(ft.avg_isolated,2))}${kv("Avg passed pawns",fmtNum(ft.avg_passed,2))}
      ${kv("Avg loose pieces (you)",fmtNum(ft.avg_loose,2))}${kv("Loose pieces (opponent)",fmtNum(ft.avg_opp_loose,2))}${kv("Bishop pair held",fmtNum(ft.avg_bishop_pair_share,0)+"%")}${kv("Castled by move 10+",fmtNum(ft.castled_share_late,0)+"%")}`)}
    ${card(`<div class="card-title">Risk & psychology</div>
      ${kv("Eval volatility (std of win%)",fmtNum(p.psychology.risk.avg_eval_volatility,1))}${kv("Sacrifices per game",fmtNum(p.psychology.risk.sacrifices_per_game,2))}${kv("Early queen in % of games",fmtNum(p.psychology.risk.early_queen_game_share,0)+"%")}
      ${kv("Pawn moves per game",fmtNum(p.psychology.risk.pawn_moves_per_game,1))}${kv("Accuracy in tense positions (35–65%)",fmtNum(p.psychology.risk.pressure_accuracy,1)+"%")}${kv("Accuracy in balanced positions",fmtNum(q.by_state.balanced.accuracy,1)+"%")}
      ${kv("Accuracy when winning (80%+)",fmtNum(q.by_state.winning.accuracy,1)+"%")}${kv("Accuracy when losing (&lt;20%)",fmtNum(q.by_state.losing.accuracy,1)+"%")}${kv("Avg think time per move",tm.available?fmtNum(tm.think.avg_spent,1)+"s":"—")}`)}
  </div>`;
};

/* ==========================================================================
   VIEW: Games (focus-safe search, partial table updates)
   ========================================================================== */
function gamesFiltered(){
  const gv=S.gamesView;let rows=(S.games&&S.games.games)||[];
  rows=rows.filter(r=>{
    if(gv.result!=="all"&&r.user_result!==gv.result)return false;
    if(gv.timeClass!=="all"&&r.time_class!==gv.timeClass)return false;
    if(gv.opening!=="all"&&r.opening_family!==gv.opening)return false;
    if(gv.analyzedOnly&&!r.analyzed)return false;
    if(gv.search){const q=gv.search.toLowerCase();if(!((r.opp_username||"").toLowerCase().includes(q)||(r.opening||"").toLowerCase().includes(q)||(r.opening_family||"").toLowerCase().includes(q)))return false;}
    return true;
  });
  const sorters={date_desc:(a,b)=>(b.end_time||0)-(a.end_time||0),date_asc:(a,b)=>(a.end_time||0)-(b.end_time||0),accuracy_desc:(a,b)=>(b.accuracy_user??-1)-(a.accuracy_user??-1),accuracy_asc:(a,b)=>(a.accuracy_user??999)-(b.accuracy_user??999)};
  return rows.slice().sort(sorters[gv.sort]||sorters.date_desc);
}
function gameRowHtml(r){
  const acc=r.accuracy_user,labels=r.labels_user||{};
  const fmtPhase=s=>["opening","middlegame","endgame"].map(ph=>(s&&s[ph]!=null)?Math.round(s[ph])+"%":"—").join(" / ");
  return `<tr class="${r.analyzed?"clickable":""}" ${r.analyzed?`onclick="openViewer('${esc(r.id)}')"`:""}>
  <td class="num">${esc(shortDate(r.date))}</td>
  <td><div class="cell-main">${esc(r.opp_username||"?")}</div><div class="cell-sub">${r.opp_rating?"rated "+r.opp_rating:""} ${r.user_rating?"· you "+r.user_rating:""}</div></td>
  <td><span class="badge badge-${esc(r.user_color)}">${r.user_color==="white"?"W":"B"}</span></td>
  <td><span class="badge badge-${esc(r.user_result)}">${esc(r.user_result)}</span></td>
  <td class="wrap"><div class="cell-main">${esc(r.opening_family||"—")}</div><div class="cell-sub">${esc(r.opening||"")}</div></td>
  <td title="Accuracy by phase: Opening / Middlegame / Endgame">${r.analyzed?`<div class="ph-line you"><span class="ph-tag">You</span> ${fmtPhase(r.phase_accuracy_user)}</div><div class="ph-line opp"><span class="ph-tag">Opp</span> ${fmtPhase(r.phase_accuracy_opp)}</div>`:'<span class="muted">—</span>'}</td>
  <td title="Engine estimate from move quality (accuracy + centipawn loss), not the Chess.com rating">${r.analyzed?`<div class="ph-line you"><span class="ph-tag">You</span> ${r.est_rating_user??"—"}</div><div class="ph-line opp"><span class="ph-tag">Opp</span> ${r.est_rating_opp??"—"}</div>`:'<span class="muted">—</span>'}</td>
  <td style="min-width:96px">${acc==null?'<span class="muted">—</span>':`<div style="display:flex;align-items:center;gap:6px"><div class="bar" style="flex:1"><div class="bar-fill ${acc>=88?"":acc<75?"bad":""}" style="width:${clamp(acc,0,100)}%"></div></div><b class="num">${fmtNum(acc,1)}%</b></div>`}</td>
  <td class="num">${r.acpl_user==null?"—":fmtNum(r.acpl_user,1)}</td>
  <td class="num">${r.analyzed?`<span class="lab-blunder">${labels.blunder||0}</span> / <span class="lab-mistake">${(labels.mistake||0)+(labels.miss||0)}</span> / <span class="lab-inaccuracy">${labels.inaccuracy||0}</span>`:"—"}</td>
  <td class="num">${esc((r.time_class||"").slice(0,1).toUpperCase())} · ${esc(r.time_control||"")}</td>
  <td class="num">${r.analyzed?`<a class="open-link" href="#" onclick="openViewerFromEvent(event,'${esc(r.id)}')">Review</a>`:`<span class="muted small">not analyzed</span>`} ${r.url?`<a class="open-link muted" href="${esc(r.url)}" target="_blank" rel="noopener" onclick="event.stopPropagation()" style="margin-left:6px">↗</a>`:""}</td></tr>`;
}
function updateGamesTable(){
  const body=$("#gamesBody");if(!body)return;
  const rows=gamesFiltered(),gv=S.gamesView,shown=rows.slice(0,gv.limit);
  body.innerHTML=shown.map(gameRowHtml).join("")||`<tr><td colspan="12" class="empty-cell">No games match these filters</td></tr>`;
  const cnt=$("#gamesCount");if(cnt)cnt.textContent=`${rows.length} of ${(S.games&&S.games.games||[]).length} shown`;
  const more=$("#gamesMore");if(more)more.classList.toggle("hidden",rows.length<=gv.limit);
}
VIEWS.games=function(p){
  const all=(S.games&&S.games.games)||null;
  if(!all)return `<div class="loading-wrap"><span class="spinner"></span> Loading games…</div>`;
  const gv=S.gamesView;
  const tcs=[...new Set(all.map(r=>r.time_class).filter(Boolean))].sort();
  const famCounts={};all.forEach(r=>{if(r.opening_family)famCounts[r.opening_family]=(famCounts[r.opening_family]||0)+1;});
  const fams=Object.keys(famCounts).sort((a,b)=>famCounts[b]-famCounts[a]);
  return `
  ${sec(`Games <span class="muted" style="font-weight:500;font-size:12.5px" id="gamesCount"></span>`,"Click any analyzed game to replay it with eval graph, labels, motifs and clock data.")}
  <div class="card" style="padding:12px 14px">
    <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
      <div style="display:flex;gap:4px">${[["all","All"],["win","Wins"],["draw","Draws"],["loss","Losses"]].map(([k,n])=>`<button class="fchip ${gv.result===k?"active":""}" onclick="S.gamesView.result='${k}';renderView()">${n}</button>`).join("")}</div>
      <select class="ctl" onchange="S.gamesView.timeClass=this.value;updateGamesTable()"><option value="all">All formats</option>${tcs.map(t=>`<option value="${esc(t)}" ${gv.timeClass===t?"selected":""}>${esc(t[0].toUpperCase()+t.slice(1))}</option>`).join("")}</select>
      <select class="ctl" onchange="S.gamesView.opening=this.value;updateGamesTable()" style="max-width:210px"><option value="all">All openings</option>${fams.slice(0,40).map(f=>`<option value="${esc(f)}" ${gv.opening===f?"selected":""}>${esc(f)} (${famCounts[f]})</option>`).join("")}</select>
      <input class="ctl" id="gamesSearch" style="min-width:180px;cursor:text" placeholder="Search opponent / opening…" value="${esc(gv.search)}" oninput="S.gamesView.search=this.value;updateGamesTable()" />
      <label class="ctl-check"><input type="checkbox" ${gv.analyzedOnly?"checked":""} onchange="S.gamesView.analyzedOnly=this.checked;updateGamesTable()" /><span>Analyzed only</span></label>
      <select class="ctl" onchange="S.gamesView.sort=this.value;updateGamesTable()">
        <option value="date_desc" ${gv.sort==="date_desc"?"selected":""}>Newest first</option>
        <option value="date_asc" ${gv.sort==="date_asc"?"selected":""}>Oldest first</option>
        <option value="accuracy_desc" ${gv.sort==="accuracy_desc"?"selected":""}>Highest accuracy</option>
        <option value="accuracy_asc" ${gv.sort==="accuracy_asc"?"selected":""}>Lowest accuracy</option>
      </select>
      <button class="btn btn-ghost btn-sm" onclick="S.gamesView={result:'all',timeClass:'all',opening:'all',search:'',analyzedOnly:false,sort:'date_desc',limit:100};renderView()">Clear</button>
    </div>
  </div>
  <div class="tbl-wrap mt16"><table class="tbl"><thead><tr><th>Date</th><th>Opponent</th><th>Col</th><th>Result</th><th>Opening</th><th title="Accuracy by phase: Opening / Middlegame / Endgame">Phase acc. <span class="muted">O / M / E</span></th><th title="Engine estimate from move quality, not Chess.com rating">Est. Elo <span class="muted">You / Opp</span></th><th>Accuracy</th><th class="num">ACPL</th><th class="num">B / M / I</th><th class="num">Format</th><th></th></tr></thead><tbody id="gamesBody"></tbody></table></div>
  <div class="center mt12 hidden" id="gamesMore"><button class="btn btn-soft" onclick="S.gamesView.limit+=200;updateGamesTable()">Show more games</button></div>`;
};
const _gamesViewBase=VIEWS.games;
VIEWS.games=function(p){const html=_gamesViewBase(p);setTimeout(updateGamesTable,0);return html;};

/* ==========================================================================
   Game viewer modal
   ========================================================================== */
async function openViewer(gameId,plyTarget){
  if(S.viewer){if(S.viewer.autoTimer)clearInterval(S.viewer.autoTimer);if(S.viewer.timer)clearInterval(S.viewer.timer);}
  S.viewer={gameId,loading:true,data:null,idx:0,playing:false,flipped:false,showBest:true,error:null,autoTimer:null,timer:null,_lastIdx:null,_lastOrient:null};
  document.body.classList.add("modal-open");
  $("#modalRoot").innerHTML=`<div class="modal" id="gameModal"><div class="modal-backdrop" onclick="closeModal()"></div><div class="modal-card"><div class="modal-head"><div class="modal-title">Game review</div><button class="modal-close" onclick="closeModal()" aria-label="Close">✕</button></div><div class="modal-body"><div class="loading-wrap"><span class="spinner"></span> Loading game analysis…</div></div></div></div>`;
  try{
    const data=await api(`/api/game/${encodeURIComponent(S.user)}/${encodeURIComponent(gameId)}`);
    if(!S.viewer||S.viewer.gameId!==gameId)return;
    S.viewer.loading=false;S.viewer.data=data;
    if(!data.analysis){S.viewer.error="This game has not been analyzed yet.";renderViewer();return;}
    S.viewer.idx=(plyTarget!=null)?clamp(plyTarget,0,data.analysis.plies.length):Math.min(1,data.analysis.plies.length);
    renderViewer();
  }catch(e){if(!S.viewer)return;S.viewer.loading=false;S.viewer.error=e.message||"Failed to load game";renderViewer();}
}
async function openCustomViewer(token,plyTarget){
  if(S.viewer){if(S.viewer.autoTimer)clearInterval(S.viewer.autoTimer);if(S.viewer.timer)clearInterval(S.viewer.timer);}
  const vkey="custom:"+token;
  S.viewer={gameId:vkey,loading:true,data:null,idx:0,playing:false,flipped:false,showBest:true,error:null,autoTimer:null,timer:null,custom:true,token,_lastIdx:null,_lastOrient:null};
  document.body.classList.add("modal-open");
  $("#modalRoot").innerHTML=`<div class="modal" id="gameModal"><div class="modal-backdrop" onclick="closeModal()"></div><div class="modal-card"><div class="modal-head"><div class="modal-title">Game review <span class="pill pill-blue">One-off PGN</span></div><button class="modal-close" onclick="closeModal()" aria-label="Close">✕</button></div><div class="modal-body"><div class="loading-wrap"><span class="spinner"></span> Loading game review…</div></div></div></div>`;
  try{
    const data=await api(`/api/custom/${encodeURIComponent(token)}`);
    if(!S.viewer||S.viewer.gameId!==vkey)return;
    S.viewer.loading=false;S.viewer.data=data;
    if(!data.analysis){S.viewer.error="The analysis for this PGN is not available.";renderViewer();return;}
    S.viewer.idx=(plyTarget!=null)?clamp(plyTarget,0,data.analysis.plies.length):Math.min(1,data.analysis.plies.length);
    renderViewer();
  }catch(e){
    if(!S.viewer||S.viewer.gameId!==vkey)return;
    S.viewer.loading=false;S.viewer.error=e.message||"Failed to load PGN review";renderViewer();
  }
}
function renderViewer(){
  const v=S.viewer;if(!v||v.loading)return;
  const modal=$("#gameModal");if(!modal)return;const cardEl=$(".modal-card",modal);
  if(v.error){cardEl.innerHTML=`<div class="modal-head"><div class="modal-title">Game review</div><button class="modal-close" onclick="closeModal()">✕</button></div><div class="modal-body"><div class="empty">${esc(v.error)}</div></div>`;return;}
  const g=v.data.game,a=v.data.analysis,uc=a.summary.user_color;
  const plies=a.plies,positions=a.positions,n=plies.length,idx=clamp(v.idx,0,n);
  const pos=positions[idx];
  const orient=v.flipped?(uc==="white"?"black":"white"):uc;
  const lastUci=idx>0?plies[idx-1].uci:null;
  const lastMove=lastUci?[lastUci.slice(0,2),lastUci.slice(2,4)]:[];
  const wp=winprobWhite(pos),evalTxt=fmtEval(pos.cp,pos.mate);
  const pl=idx>0?plies[idx-1]:null;
  const badge=(pl&&lastUci)?{sq:lastUci.slice(2,4),label:pl.label}:null;
  const phaseNames=["opening","middlegame","endgame"];
  const oppColor=uc==="white"?"black":"white";
  const EW={inaccuracy:1,mistake:2,blunder:3.5,miss:3};
  const phaseStats={};
  phaseNames.forEach(ph=>{
    const phaseSide=col=>{const ms=plies.filter(p=>p.color===col&&p.phase===ph&&p.acc!=null);return {acc:ms.length?ms.reduce((s,p)=>s+p.acc,0)/ms.length:null,moves:ms.length,werr:ms.length?100*ms.reduce((s,p)=>s+(EW[p.label]||0),0)/ms.length:null};};
    phaseStats[ph]={you:phaseSide(uc),opp:phaseSide(oppColor)};
  });
  const estSide=col=>{const ms=plies.filter(p=>p.color===col&&p.acc!=null);if(!ms.length)return null;return estElo(ms.reduce((s,p)=>s+p.acc,0)/ms.length,ms.reduce((s,p)=>s+(p.cp_loss||0),0)/ms.length);};
  const estYou=estSide(uc),estOpp=estSide(oppColor);
  const arrows=[];
  if(v.showBest&&idx<n&&pos.lines&&pos.lines.length&&pos.lines[0].move&&!pos.terminal)arrows.push({from:pos.lines[0].move.slice(0,2),to:pos.lines[0].move.slice(2,4),color:"var(--green)"});
  let detail;
  if(!pl){
    detail=`<div class="md-head">Starting position <span class="pill">${esc(g.opening_family||"")}</span></div>
    <div class="md-note">${esc(g.white.username)} (${g.white.rating||"?"}) vs ${esc(g.black.username)} (${g.black.rating||"?"}) · ${esc(g.time_class)} · ${esc(shortDate(g.date))}. Use ← → or the controls to step through.</div>
    <div class="md-tags mt8"><span class="tag">${esc(g.opening||"")}</span>${g.termination_reason?`<span class="tag">${esc(g.termination_reason)}</span>`:""}</div>`;
  }else{
    const f=pl.features,tags=(pl.tags||[]).map(t=>`<span class="tag motif">${esc(t)}</span>`).join(""),themes=(pl.themes||[]).map(t=>`<span class="tag theme">${esc(t)}</span>`).join("");
    const missed=(!pl.played_is_best&&(pl.missed_tags||[]).length)?`<div class="md-note"><b>Best move motifs:</b> ${(pl.missed_tags||[]).map(t=>`<span class="tag motif">${esc(t)}</span>`).join("")}</div>`:"";
    const bits=[];
    if(f){
      bits.push(`<div><div class="md-k">Phase</div><div class="md-v" style="text-transform:capitalize">${esc(pl.phase)}${f.endgame_type?" · "+esc(f.endgame_type):""}</div></div>`);
      if(f.clock!=null)bits.push(`<div><div class="md-k">Clock left</div><div class="md-v">${fmtNum(f.clock,1)}s <span class="muted small">(${fmtNum((f.clock_frac||0)*100,0)}%)</span></div></div>`);
      if(f.spent!=null)bits.push(`<div><div class="md-k">Time spent</div><div class="md-v">${fmtNum(f.spent,2)}s</div></div>`);
      if(f.material_diff!=null)bits.push(`<div><div class="md-k">Material</div><div class="md-v">${f.material_diff>0?"+":""}${f.material_diff} <span class="muted small">pawns</span></div></div>`);
      bits.push(`<div><div class="md-k">Loose pieces</div><div class="md-v">${f.loose_count} <span class="muted small">yours · ${f.opp_loose_count} opp</span></div></div>`);
      if(f.time_trouble)bits.push(`<div><div class="md-k">Time trouble</div><div class="md-v warn">Under clock pressure</div></div>`);
    }
    detail=`<div class="md-head">${labSpan(pl.label,`${pl.move_num}${pl.color==="white"?".":"…"} ${pl.san}`)}
      <span class="pill ${["blunder","miss"].includes(pl.label)?"pill-red":pl.label==="mistake"?"pill-amber":["brilliant","great","best"].includes(pl.label)?"pill-green":""}">${labelName(pl.label)}</span>
      ${pl.color===uc?'<span class="pill pill-blue">Your move</span>':'<span class="pill">Opponent</span>'}</div>
    <div class="md-grid">
      <div><div class="md-k">Win probability</div><div class="md-v">${fmtNum(pl.win_before,1)}% → ${fmtNum(pl.win_after,1)}% <span class="${pl.delta_win>=6?"bad":pl.delta_win<=.8?"good":""}">(${fmtSigned(-pl.delta_win,1)})</span></div></div>
      <div><div class="md-k">Move accuracy</div><div class="md-v">${fmtNum(pl.acc,1)}% <span class="muted small">· ${fmtNum(pl.cp_loss,0)} cp lost</span></div></div>
      <div><div class="md-k">Engine best</div><div class="md-v ${pl.played_is_best?"good":"accent"}">${esc(pl.best_san||"—")}${pl.played_is_best?" ✓":""}</div></div>
      ${pl.refute_san?`<div><div class="md-k">Opponent's answer</div><div class="md-v">${esc(pl.refute_san)}</div></div>`:""}
      ${bits.join("")}
    </div>
    <div class="md-tags">${tags}${themes}${pl.sacrifice?'<span class="tag motif">Sacrifice</span>':""}${pl.missed_mate?'<span class="tag theme">Missed mate</span>':""}${pl.missed_win?'<span class="tag theme">Missed win</span>':""}</div>
    ${missed}
    <div class="md-note">Eval after move: <b class="mono">${fmtEval(pos.cp,pos.mate)}</b> (White POV) · depth d${pos.depth}${pos.deep?" · deep-checked":""}</div>`;
  }
  let moveRows="";
  for(let i=0;i<n;i+=2){
    const w=plies[i],b=plies[i+1];
    const mvBtn=m=>{if(!m)return"<span></span>";
      return `<button class="mv ${idx===m.ply?"active":""} ${m.color===uc?"":"op"}" onclick="viewerSeek(${m.ply})" title="${labelName(m.label)} · accuracy ${fmtNum(m.acc,1)}%">${labSpan(m.label,m.san)}<span class="sym lab-${esc(m.label)}">${(LABELS[m.label]||{}).sym||""}</span></button>`;};
    moveRows+=`<div class="mv-row"><div class="mv-num">${w.move_num}.</div>${mvBtn(w)}${mvBtn(b)}</div>`;
  }
  const scrollTop=cardEl.scrollTop;
  const prevIdx=v._lastIdx,prevOrient=v._lastOrient;
  cardEl.innerHTML=`
  <div class="modal-head">
    <div><div class="modal-title">${g.custom?'<span class="pill pill-blue">One-off PGN</span> ':""}${esc(g.white.username)}${g.white.rating?` (${g.white.rating})`:""} vs ${esc(g.black.username)}${g.black.rating?` (${g.black.rating})`:""} <span class="badge badge-${esc(g.user_result)}">${esc(g.user_result)}</span></div>
    <div class="modal-sub">${[g.opening_family||"",(g.opening&&g.opening!==g.opening_family)?g.opening:"",g.eco||"",(g.time_class&&g.time_class!=="unknown")?g.time_class:"",g.time_control||"",g.date?shortDate(g.date):""].filter(Boolean).map(esc).join(" · ")} · you played ${esc(uc)}</div></div>
    <div style="display:flex;align-items:center;gap:6px">
      <button class="btn btn-ghost btn-sm" onclick="viewerCopyFen()" title="Copy current FEN">${icon("copy")} FEN</button>
      <button class="btn btn-ghost btn-sm" onclick="viewerDownloadPgn()" title="Download PGN">${icon("download")} PGN</button>
      ${g.url?`<a class="btn btn-ghost btn-sm" href="${esc(g.url)}" target="_blank" rel="noopener">Chess.com ↗</a>`:""}
      <button class="modal-close" onclick="closeModal()" aria-label="Close">✕</button>
    </div>
  </div>
  <div class="modal-body"><div class="viewer">
    <div>
      <div class="viewer-board-row">
        <div style="display:flex;flex-direction:column;flex:0 0 24px"><div class="evalbar" title="Eval, White's perspective"><div class="evalbar-fill" style="height:${clamp(wp,0,100).toFixed(1)}%"></div></div><div class="evalbar-label">${esc(evalTxt)}</div></div>
        <div class="board-wrap" style="--bmax:560px;flex:1">${renderBoard(pos.fen,{orientation:orient,lastMove,coords:true,arrows,check:true,badge})}</div>
      </div>
      <div class="viewer-controls">
        <button class="btn btn-icon btn-ghost" onclick="viewerSeek(0)" title="Start (Home)">⏮</button>
        <button class="btn btn-icon" onclick="viewerSeek(${idx-1})" title="Previous (←)">◀</button>
        <button class="btn btn-primary" onclick="viewerTogglePlay()" title="Play / pause (Space)" style="min-width:76px">${v.playing?"⏸ Pause":"▶ Play"}</button>
        <button class="btn btn-icon" onclick="viewerSeek(${idx+1})" title="Next (→)">▶</button>
        <button class="btn btn-icon btn-ghost" onclick="viewerSeek(${n})" title="End (End)">⏭</button>
        <button class="btn btn-icon btn-ghost ${v.flipped?"btn-soft":""}" onclick="S.viewer.flipped=!S.viewer.flipped;renderViewer()" title="Flip board (F)">${icon("flip")}</button>
        <button class="btn btn-sm ${v.showBest?"btn-soft":"btn-ghost"}" onclick="S.viewer.showBest=!S.viewer.showBest;renderViewer()" title="Toggle engine best-move arrow (B)">Best arrow</button>
        <button class="btn btn-sm btn-ghost" onclick="viewerErrorJump(-1)" title="Previous your-error">‹ error</button>
        <button class="btn btn-sm btn-ghost" onclick="viewerErrorJump(1)" title="Next your-error">error ›</button>
        <span class="mono muted small">${idx} / ${n}</span>
      </div>
      <div class="est-strip" title="Engine estimate from move quality (accuracy + centipawn loss), not the Chess.com rating">
        <div class="est-pill you"><div class="ph-k">Your est. Elo</div><div class="ph-v">${estYou??"—"}</div></div>
        <div class="est-pill opp"><div class="ph-k">Opponent est. Elo</div><div class="ph-v">${estOpp??"—"}</div></div>
      </div>
      <div class="phase-title">Accuracy by phase <span class="muted">you vs opponent</span></div>
      <div class="phase-strip">${phaseNames.map(ph=>{const st=phaseStats[ph];const side=(label,s,cls)=>`<div class="ph-side ${cls}"><div class="ph-side-k">${label}</div><div class="ph-v">${s.acc!=null?fmtNum(s.acc,1)+"%":"—"}</div><div class="ph-n">${s.moves} move${s.moves===1?"":"s"}${s.werr!=null?" · "+fmtNum(s.werr,1)+" err/100":""}</div></div>`;return `<div class="phase-pill"><div class="ph-k">${ph[0].toUpperCase()+ph.slice(1)}</div><div class="ph-duo">${side("You",st.you,"you")}${side("Opponent",st.opp,"opp")}</div></div>`;}).join("")}</div>
      <div class="viewer-legend"><span class="legend-item"><span class="legend-dot" style="background:var(--green)"></span>engine best arrow</span><span class="legend-item"><span class="legend-dot" style="background:var(--blue)"></span>move label icon on the moved square</span><span>${esc(g.termination_reason||"")}</span></div>
    </div>
    <div class="viewer-side-col">
      <div class="viewer-evalgraph"><div class="chart-title" style="font-size:12px">Win probability <span class="muted" style="font-weight:500;font-size:10.5px">your perspective · click to jump</span></div>${evalGraphSvg(positions,plies,uc,idx)}</div>
      <div class="move-detail">${detail}</div>
      <div class="move-list" id="moveList">${moveRows||'<div class="empty">No moves</div>'}</div>
    </div>
  </div></div>`;
  cardEl.scrollTop=scrollTop;
  const list=$("#moveList"),active=$("#moveList .mv.active");
  if(list&&active&&idx>0){
    const lr=list.getBoundingClientRect(),ar=active.getBoundingClientRect();
    if(ar.top<lr.top)list.scrollTop-=lr.top-ar.top+6;
    else if(ar.bottom>lr.bottom)list.scrollTop+=ar.bottom-lr.bottom+6;
  }
  v._lastIdx=idx;v._lastOrient=orient;
  if(prevIdx!=null&&idx===prevIdx+1&&orient===prevOrient&&window.BoardFX&&idx>0){
    const b=cardEl.querySelector(".viewer .board");
    if(b)BoardFX.animateMove(b,{fenBefore:positions[idx-1].fen,fenAfter:pos.fen,uci:plies[idx-1].uci},{orientation:orient,duration:190});
  }
}
function evalGraphSvg(positions,plies,uc,curIdx){
  const W=600,H=118,padL=8,padR=8,padT=10,padB=14,n=positions.length-1;
  const X=i=>padL+(n?i/n:0)*(W-padL-padR),Y=wp=>padT+(1-clamp(wp,0,100)/100)*(H-padT-padB);
  const wps=positions.map(p=>{const w=winprobWhite(p);return uc==="white"?w:100-w;});
  const pts=wps.map((wp,i)=>`${X(i).toFixed(1)},${Y(wp).toFixed(1)}`).join(" ");
  const area=`M ${X(0).toFixed(1)} ${Y(wps[0]).toFixed(1)} `+wps.map((wp,i)=>`L ${X(i).toFixed(1)} ${Y(wp).toFixed(1)}`).join(" ")+` L ${X(n).toFixed(1)} ${(H-padB).toFixed(1)} L ${X(0).toFixed(1)} ${(H-padB).toFixed(1)} Z`;
  let dots="";
  plies.forEach((p,i)=>{if(p.color!==uc)return;
    if(["blunder","miss"].includes(p.label))dots+=`<circle cx="${X(i+1).toFixed(1)}" cy="${Y(wps[i+1]).toFixed(1)}" r="3" style="fill:${p.label==="miss"?"var(--lab-miss)":"var(--red)"}"/>`;
    else if(["brilliant","great"].includes(p.label))dots+=`<circle cx="${X(i+1).toFixed(1)}" cy="${Y(wps[i+1]).toFixed(1)}" r="3" style="fill:var(--green)"/>`;});
  return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" id="evalGraph" onclick="viewerGraphClick(event)" style="width:100%;height:118px;display:block">
    <rect x="0" y="0" width="${W}" height="${H}" style="fill:var(--inset)" opacity=".5"/>
    <line x1="${padL}" y1="${Y(50).toFixed(1)}" x2="${W-padR}" y2="${Y(50).toFixed(1)}" class="grid-line" stroke-dasharray="4 4"/>
    <path d="${area}" style="fill:var(--green)" opacity=".1"/>
    <polyline points="${pts}" fill="none" style="stroke:var(--green)" stroke-width="1.8" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>
    ${dots}
    <line x1="${X(clamp(curIdx,0,n)).toFixed(1)}" y1="${padT-4}" x2="${X(clamp(curIdx,0,n)).toFixed(1)}" y2="${H-padB+2}" style="stroke:var(--ink)" stroke-width="1.3" vector-effect="non-scaling-stroke"/>
    <circle cx="${X(clamp(curIdx,0,n)).toFixed(1)}" cy="${Y(wps[clamp(curIdx,0,n)]).toFixed(1)}" r="4" style="fill:var(--surface);stroke:var(--ink)" stroke-width="1.5"/>
  </svg>`;
}
function viewerGraphClick(ev){
  const v=S.viewer;if(!v||!v.data||!v.data.analysis)return;
  const svg=$("#evalGraph");if(!svg)return;
  const rect=svg.getBoundingClientRect(),frac=clamp((ev.clientX-rect.left)/rect.width,0,1);
  viewerSeek(Math.round(frac*v.data.analysis.plies.length));
}
function viewerSeek(i){
  const v=S.viewer;if(!v||!v.data||!v.data.analysis)return;
  const ni=clamp(i,0,v.data.analysis.plies.length);
  if(ni===v.idx&&ni!==0)return;
  v.idx=ni;renderViewer();
}
function viewerTogglePlay(){
  const v=S.viewer;if(!v||!v.data||!v.data.analysis)return;
  if(v.playing){v.playing=false;if(v.autoTimer){clearInterval(v.autoTimer);v.autoTimer=null;}renderViewer();return;}
  const n=v.data.analysis.plies.length;
  if(v.idx>=n)v.idx=0;
  v.playing=true;renderViewer();
  v.autoTimer=setInterval(()=>{
    if(!S.viewer||!S.viewer.data){if(v.autoTimer)clearInterval(v.autoTimer);return;}
    const vv=S.viewer,nn=vv.data.analysis.plies.length;
    if(vv.idx>=nn){vv.playing=false;clearInterval(vv.autoTimer);vv.autoTimer=null;renderViewer();return;}
    vv.idx+=1;renderViewer();
  },850);
}
function viewerErrorJump(dir){
  const v=S.viewer;if(!v||!v.data||!v.data.analysis)return;
  const uc=v.data.analysis.summary.user_color;
  const errs=v.data.analysis.plies.filter(p=>p.color===uc&&["mistake","blunder","miss"].includes(p.label)).map(p=>p.ply);
  if(!errs.length){toast("No major errors in this game","good");return;}
  const target=dir>0?errs.find(x=>x>v.idx):[...errs].reverse().find(x=>x<v.idx);
  viewerSeek(target!=null?target:(dir>0?errs[0]:errs[errs.length-1]));
}
function viewerCopyFen(){
  const v=S.viewer;if(!v||!v.data||!v.data.analysis)return;
  const fen=v.data.analysis.positions[clamp(v.idx,0,v.data.analysis.positions.length-1)].fen;
  const done=()=>toast("FEN copied to clipboard","good");
  if(navigator.clipboard&&navigator.clipboard.writeText)navigator.clipboard.writeText(fen).then(done,()=>fallbackCopy(fen,done));
  else fallbackCopy(fen,done);
}
function fallbackCopy(text,done){const ta=document.createElement("textarea");ta.value=text;document.body.appendChild(ta);ta.select();try{document.execCommand("copy");done();}catch(e){toast("Copy failed","bad");}ta.remove();}
function viewerDownloadPgn(){
  const v=S.viewer;if(!v||!v.data)return;
  const g=v.data.game,a=v.data.analysis;
  const heads=[["Event","ChessScope review"],["Site",g.url||"Chess.com"],["Date",(g.date||"").slice(0,10).replace(/-/g,".")],["White",g.white.username],["Black",g.black.username],["Result",g.result||"*"],["ECO",g.eco||""],["Opening",g.opening||""],["TimeControl",g.time_control||""]];
  let moves="";const plies=a?a.plies:(g.moves||[]).map((m,i)=>({ply:i+1,move_num:(i>>1)+1,color:i%2?"black":"white",san:m.san}));
  plies.forEach(p=>{if(p.color==="white")moves+=p.move_num+". ";moves+=p.san+" ";});
  const pgn=heads.filter(h=>h[1]).map(h=>`[${h[0]} "${h[1]}"]`).join("\n")+"\n\n"+moves+(g.result||"*")+"\n";
  triggerDownload(new Blob([pgn],{type:"application/x-chess-pgn"}),`${g.white.username}_vs_${g.black.username}_${(g.date||"").slice(0,10)}.pgn`);
}

/* ==========================================================================
   VIEW: Puzzles — real legal-move validation, hints, persistence
   ========================================================================== */
function solvedKey(){return "cs_solved_"+(S.user||"anon").toLowerCase();}
function loadSolved(){try{S._solved=JSON.parse(localStorage.getItem(solvedKey())||"{}");}catch(e){S._solved={};}}
function saveSolved(){localStorage.setItem(solvedKey(),JSON.stringify(S._solved||{}));}
function pzDeck(){return (S.profile&&S.profile.tactics.practice)||[];}
function pzCur(){return pzDeck()[S.pz?S.pz.index:0];}
function ensurePz(){
  if(!S._solved)loadSolved();
  const deck=pzDeck();
  if(!S.pz||S.pz.deckLen!==deck.length||S.pz.user!==S.user){S.pz={user:S.user,index:0,sel:null,legal:[],wrong:null,solved:false,revealed:false,hinted:false,pending:null,attempts:0,deckLen:deck.length};}
  const pz=pzCur();
  if(pz&&S._solved[pz.id]&&!S.pz.solved&&!S.pz.revealed){/* keep fresh board; solved mark shown in deck */}
}
function updatePuzzleBoard(){
  const el=$("#puzzleBoardWrap");if(!el)return;
  ensurePz();const pz=pzCur(),st=S.pz;
  if(!pz){el.innerHTML='<div class="empty">No puzzles in this selection</div>';return;}
  const hl={};
  if(st.sel)hl[st.sel]="sel";
  if(st.wrong){hl[st.wrong[0]]="bad";hl[st.wrong[1]]="bad";}
  if(st.hinted&&!st.solved&&!st.revealed)hl[(pz.best_uci||"").slice(0,2)]="hint";
  const arrows=[];
  if(st.solved||st.revealed){const bu=pz.best_uci||"";if(bu.length>=4)arrows.push({from:bu.slice(0,2),to:bu.slice(2,4),color:"var(--green)"});}
  const dots=st.sel?st.legal.map(m=>m.to):[];
  el.innerHTML=renderBoard(pz.fen,{orientation:pz.user_color,highlights:hl,dots,arrows,check:true,clickHandler:(st.solved||st.revealed)?null:"puzzleBoardClick",drag:(st.solved||st.revealed||st.pending)?null:"puzzle",boardId:"puzzle",coords:true})
    +(st.pending?promoPopHtml(pz):"");
  const msg=$("#puzzleMsg");
  if(msg){
    const pvTxt=(pz.pv_san&&pz.pv_san.length?pz.pv_san.join(" "):(pz.pv||[]).join(" "));
    if(st.solved)msg.innerHTML=`<b>Correct.</b> ${esc(pz.best_san)} is the engine's top move.${pvTxt?` Line: <span class="mono">${esc(pvTxt)}</span>`:""} ${st.hinted?"(with hint)":""} <button class="btn btn-sm btn-primary" style="margin-left:8px" onclick="puzzleLoad(${st.index+1})">Next puzzle →</button>`;
    else if(st.revealed)msg.innerHTML=`Best move: <b>${esc(pz.best_san)}</b>${pvTxt?`. Engine line: <span class="mono">${esc(pvTxt)}</span>`:""}. You played ${esc(pz.played_san)}.`;
    else if(st.wrong)msg.innerHTML=`<b>${esc(st.wrongDesc||"Not the best move")}</b> — legal, but not the engine's choice. Try again, or reveal the solution.`;
    else if(st.sel)msg.innerHTML=`Selected <b>${esc(st.sel)}</b> — click a highlighted destination.`;
    else msg.innerHTML=`Your move. ${pz.user_color==="white"?"White":"Black"} to play — click a piece, then its destination.`;
    msg.className="puzzle-msg "+(st.solved?"ok":(st.revealed||st.wrong)?"bad":"");
  }
  $$("#puzzleDeckList .deck-item").forEach((b,i)=>{const d=pzDeck()[i];b.classList.toggle("active",i===st.index);b.classList.toggle("done",!!(S._solved[d&&d.id]));});
  const cnt=$("#puzzleProgress");if(cnt){const solved=pzDeck().filter(d=>S._solved[d.id]).length;cnt.textContent=`${solved} / ${pzDeck().length} solved`;}
  const att=$("#puzzleAttempts");if(att)att.textContent=st.attempts?`${st.attempts} attempt${st.attempts===1?"":"s"}`:"";
}
function promoPopHtml(pz){
  const c=pz.user_color==="white"?"w":"b";
  return `<div class="promo-pop">${["q","r","b","n"].map(t=>`<button onclick="puzzlePickPromo('${t}')" title="Promote to ${t.toUpperCase()}">${pieceImg(c,t)}</button>`).join("")}<button onclick="S.pz.pending=null;updatePuzzleBoard()" title="Cancel">✕</button></div>`;
}
function puzzleBoardClick(ev){
  ensurePz();const st=S.pz,pz=pzCur();if(!pz||st.solved||st.revealed||st.pending)return;
  const sqEl=ev.target.closest(".sq");if(!sqEl)return;
  const sq=sqEl.dataset.sq,i=sqIdx(sq);
  const state=parseFen(pz.fen),mover=pz.user_color==="white"?"w":"b";
  if(!st.sel){
    const p=state.b[i];
    if(p&&p.c===mover){st.sel=sq;st.legal=legalMoves(state,i);st.wrong=null;}
    else{st.sel=null;st.legal=[];}
    updatePuzzleBoard();return;
  }
  if(st.sel===sq){st.sel=null;st.legal=[];updatePuzzleBoard();return;}
  const from=sqIdx(st.sel),cands=st.legal.filter(m=>m.to===i);
  if(!cands.length){st.wrong=[st.sel,sq];st.wrongDesc=`${st.sel}–${sq} is not a legal move`;updatePuzzleBoard();return;}
  if(cands.some(m=>m.promo)){st.pending={from:st.sel,to:sq};updatePuzzleBoard();return;}
  puzzleSubmit(st.sel,sq,null);
}
function puzzlePickPromo(t){const st=S.pz;if(!st.pending)return;const{from,to}=st.pending;st.pending=null;puzzleSubmit(from,to,t);}
function puzzleDragProvider(){
  ensurePz();const pz=pzCur(),st=S.pz;
  if(!pz||!st||st.solved||st.revealed||st.pending)return {enabled:false};
  const state=parseFen(pz.fen),mover=pz.user_color==="white"?"w":"b";
  if(state.turn!==mover)return {enabled:false};
  return {
    enabled:true,
    canDrag(sq){const p=state.b[sqIdx(sq)];return !!(p&&p.c===mover);},
    targets(sq){return legalMoves(state,sqIdx(sq)).map(m=>idxSq(m.to));},
    onDrop(from,to){puzzleDrop(from,to);}
  };
}
function puzzleDrop(from,to){
  ensurePz();const st=S.pz,pz=pzCur();if(!pz||st.solved||st.revealed||st.pending)return;
  const state=parseFen(pz.fen),mover=pz.user_color==="white"?"w":"b";
  const p=state.b[sqIdx(from)];if(!p||p.c!==mover)return;
  const cands=legalMoves(state,sqIdx(from)).filter(m=>m.to===sqIdx(to));
  if(!cands.length){return;}
  if(cands.some(m=>m.promo)){st.sel=null;st.legal=[];st.wrong=null;st.pending={from,to};updatePuzzleBoard();return;}
  puzzleSubmit(from,to,null);
}
function puzzleSubmit(from,to,promo){
  const st=S.pz,pz=pzCur();
  const uci=from+to+(promo||"");
  const bestFromTo=(pz.best_uci||"").slice(0,4);
  st.attempts++;
  if(from+to===bestFromTo){
    st.solved=true;st.wrong=null;st.sel=null;st.legal=[];
    S._solved[pz.id]={solved:true,hinted:st.hinted};saveSolved();
    updatePuzzleBoard();
    const b=$("#puzzleBoardWrap .board");if(b)b.classList.add("flash-good");
  }else{
    st.wrong=[from,to];st.wrongDesc=`${from}–${to}${promo?"="+promo.toUpperCase():""}`;st.sel=null;st.legal=[];
    updatePuzzleBoard();
    const b=$("#puzzleBoardWrap .board");if(b){b.classList.add("flash-bad");setTimeout(()=>b.classList.remove("flash-bad"),450);}
  }
}
function puzzleHint(){ensurePz();const st=S.pz;if(st.solved||st.revealed)return;st.hinted=true;st.wrong=null;updatePuzzleBoard();}
function puzzleReveal(){ensurePz();const st=S.pz;st.revealed=true;st.sel=null;st.legal=[];st.wrong=null;st.pending=null;updatePuzzleBoard();}
function puzzleLoad(i){
  const deck=pzDeck();if(!deck.length)return;
  ensurePz();
  S.pz={user:S.user,index:(i+deck.length)%deck.length,sel:null,legal:[],wrong:null,solved:false,revealed:false,hinted:false,pending:null,attempts:0,deckLen:deck.length};
  renderView();
}
VIEWS.puzzles=function(p){
  const deck=p.tactics.practice||[];
  if(!deck.length)return sec("Puzzles from your games")+card(`<div class="empty"><div class="big">${icon("puzzles")}</div><div>No puzzle positions yet — they are generated from your blunders, mistakes and missed wins.</div></div>`);
  ensurePz();
  if(S.pz.index>=deck.length)S.pz.index=0;
  const pz=deck[S.pz.index];
  const themes=(pz.themes||[]).map(t=>`<span class="tag theme">${esc(t)}</span>`).join("")||`<span class="tag">${esc(labelName(pz.label))}</span>`;
  const deckList=deck.map((x,i)=>`<button class="deck-item ${S._solved[x.id]?"done":""}" onclick="puzzleLoad(${i})"><span class="di">${S._solved[x.id]?"✓":i+1}</span><span style="min-width:0;flex:1"><b>Move ${x.move_num}</b> · vs ${esc(x.opp_username)} <span class="muted">(${x.opp_rating||"?"})</span><br><span class="muted small">${esc(x.time_class)} · ${esc(x.opening_family)} · cost ${fmtNum(x.delta_win,0)}% win prob</span></span></button>`).join("");
  setTimeout(updatePuzzleBoard,0);
  return `
  ${sec("Puzzles from your own games","Positions where you blundered, mistook or missed a win. Only legal moves are accepted — find the engine's choice.",`<span class="pill pill-green" id="puzzleProgress"></span>`)}
  <div class="grid g-3-2" style="align-items:start">
    ${card(`<div class="puzzle-layout">
      <div class="puzzle-board-col"><div id="puzzleBoardWrap"></div><div class="small muted mt8 center">${pz.user_color==="white"?"White":"Black"} to play · move ${pz.move_num} · <span id="puzzleAttempts"></span></div></div>
      <div class="puzzle-panel">
        <div class="puzzle-prompt">${S.pz.index+1}. Find the best move for ${pz.user_color==="white"?"White":"Black"}</div>
        <div class="puzzle-msg" id="puzzleMsg"></div>
        <div class="puzzle-meta">
          <div><div class="md-k">From your game</div><div class="md-v">vs ${esc(pz.opp_username)} (${pz.opp_rating||"?"}) · ${esc(shortDate(pz.date))}</div></div>
          <div><div class="md-k">Format</div><div class="md-v" style="text-transform:capitalize">${esc(pz.time_class)} · ${esc(pz.user_result||"")}</div></div>
          <div><div class="md-k">You played</div><div class="md-v">${labSpan(pz.label,pz.played_san)} (${esc(labelName(pz.label))})</div></div>
          <div><div class="md-k">Cost</div><div class="md-v">${fmtNum(pz.win_before,0)}% → ${fmtNum(pz.win_after,0)}% win prob</div></div>
        </div>
        <div><div class="md-k" style="margin-bottom:4px">Themes</div>${themes}</div>
        <div style="display:flex;gap:8px;flex-wrap:wrap">
          <button class="btn btn-soft" onclick="puzzleHint()" title="Highlight the piece (H)">Hint</button>
          <button class="btn" onclick="puzzleReveal()" title="Show solution (S)">Show solution</button>
          <button class="btn btn-ghost" onclick="puzzleLoad(${S.pz.index-1})" title="Previous (P)">← Prev</button>
          <button class="btn btn-primary" onclick="puzzleLoad(${S.pz.index+1})" title="Next (N)">Next →</button>
          <button class="btn btn-ghost" onclick="openViewerFromEvent(event,'${esc(pz.game_id)}',${pz.ply})">Open in viewer</button>
        </div>
        <div class="small muted">Opening: ${esc(pz.opening_family)} · phase: ${esc(pz.phase)} · solved progress is saved per player.</div>
      </div>
    </div>`)}
    ${card(`<div class="card-title">Puzzle deck <span class="sub">${deck.length} positions from your mistakes</span></div><div class="puzzle-deck" id="puzzleDeckList">${deckList}</div>`)}
  </div>`;
};

/* ==========================================================================
   VIEW: Report
   ========================================================================== */


/* ==========================================================================
   PLAY — Local Human vs Human with live Stockfish review + behavioural clone
   ========================================================================== */
function ensurePlay(){
  if(!S.play) S.play={kind:localStorage.getItem("cs_play_kind")||"h2h",opponent:S.user||(S.users[0]&&S.users[0].username)||"",humanColor:"w",
    mode:"clone",timeControl:"",clock:true,seed:"",session:null,model:null,
    selected:null,legal:[],pending:null,thinking:false,error:null,showModel:true,calib:null,loadingModel:false,h2h:null};
  if(!["h2h","clone"].includes(S.play.kind))S.play.kind="h2h";
  return S.play;
}
function playSetKind(kind){
  const st=ensurePlay();kind=kind==="clone"?"clone":"h2h";if(st.kind===kind)return;
  st.kind=kind;localStorage.setItem("cs_play_kind",kind);st.selected=null;st.legal=[];st.pending=null;S._playAnim=null;renderView();
}
function playKindBar(st){
  return `<div class="play-kind" role="tablist" aria-label="Game type">
    <button class="play-kind-btn ${st.kind==="h2h"?"active":""}" role="tab" aria-selected="${st.kind==="h2h"}" onclick="playSetKind('h2h')"><b>Local Human vs Human</b><span>Two players, one board · live Stockfish review after every move</span></button>
    <button class="play-kind-btn ${st.kind==="clone"?"active":""}" role="tab" aria-selected="${st.kind==="clone"}" onclick="playSetKind('clone')"><b>Play the clone</b><span>Face a behavioural replica built from your analyzed games</span></button>
  </div>`;
}
function playAfterRender(){
  const a=S._playAnim;if(!a)return;S._playAnim=null;
  if(!a.steps||!a.steps.length||!window.BoardFX)return;
  const board=$("#view .board[data-board='play']")||$("#view .board");
  if(board){S._playAnimAt=Date.now();BoardFX.animateSequence(board,a.steps,{orientation:a.orientation||board.dataset.orientation||"white",duration:a.duration||(a.steps.length>1?140:190)});}
}
function fenAfterUci(fen,uci){
  if(!fen||!uci||uci.length<4)return null;
  const st=parseFen(fen);
  const m=legalMoves(st).find(x=>x.from===sqIdx(uci.slice(0,2))&&x.to===sqIdx(uci.slice(2,4))&&(!x.promo||x.promo===uci[4]));
  return m?toFen(applyMove(st,m)):null;
}

/* ---------- Local Human vs Human ---------- */
function makeH2H(reset){
  const old=S.play&&S.play.h2h;
  const keep=!reset&&old?{orientation:old.orientation,autoFlip:old.autoFlip,analysisOn:old.analysisOn,depth:old.depth,showBest:old.showBest}:{};
  return Object.assign({id:Date.now().toString(36)+Math.random().toString(36).slice(2,7),startFen:START_FEN,fen:START_FEN,
    positions:[START_FEN],evals:[null],moves:[],selected:null,legal:[],pending:null,
    orientation:"white",autoFlip:false,analysisOn:true,depth:12,showBest:true,
    status:"playing",winner:null,endReason:"",reviewIdx:null,error:null},keep);
}
function ensureH2H(){const st=ensurePlay();if(!st.h2h)st.h2h=makeH2H(true);return st.h2h;}
function h2hLive(s){return s.reviewIdx==null||s.reviewIdx>=s.moves.length;}
function h2hViewPly(s){return s.reviewIdx==null?s.moves.length:clamp(s.reviewIdx,0,s.moves.length);}
function h2hCanMove(s){return !!s&&s.status==="playing"&&h2hLive(s)&&!s.pending;}
function h2hTurn(s){return parseFen(s.positions[s.positions.length-1]||START_FEN).turn;}
function h2hColorName(c){return c==="w"?"White":"Black";}
function h2hPosKey(fen){return String(fen||"").split(/\s+/).slice(0,4).join(" ");}
function h2hInsufficient(b){
  let minors=0,bishops=[],other=false;
  for(let i=0;i<64;i++){const p=b[i];if(!p||p.t==="k")continue;if(p.t==="n"||p.t==="b"){minors++;if(p.t==="b")bishops.push(((i%8)+(i>>3))%2);}else other=true;}
  if(other)return false;
  if(minors<=1)return true;
  return bishops.length===minors&&bishops.every(c=>c===bishops[0]);
}
function h2hStatusText(s){
  if(s.status==="checkmate")return "Checkmate — "+h2hColorName(s.winner)+" wins";
  if(s.status==="stalemate")return "Draw — stalemate";
  if(s.status==="resigned")return h2hColorName(s.winner)+" wins by resignation";
  if(s.status==="draw")return "Draw"+(s.endReason?" — "+s.endReason.toLowerCase():"");
  return h2hColorName(h2hTurn(s))+" to move";
}
function h2hDragSpec(){
  const s=ensureH2H();
  if(!h2hCanMove(s))return {enabled:false};
  const state=parseFen(s.fen),turn=state.turn;
  return {enabled:true,
    canDrag(sq){const p=state.b[sqIdx(sq)];return !!(p&&p.c===turn);},
    targets(sq){return legalMoves(state,sqIdx(sq)).map(m=>idxSq(m.to));},
    onDrop(from,to){h2hDrop(from,to);}
  };
}
function h2hDrop(fromSq,toSq){
  const s=ensureH2H();if(!h2hCanMove(s))return;
  const state=parseFen(s.fen),p=state.b[sqIdx(fromSq)];if(!p||p.c!==state.turn)return;
  const all=legalMoves(state,sqIdx(fromSq)),cands=all.filter(m=>m.to===sqIdx(toSq));
  if(!cands.length)return;
  if(cands.some(m=>m.promo)){s.selected=fromSq;s.legal=all.map(m=>m.to);s.pending={from:fromSq,to:toSq};renderView();return;}
  h2hSubmit(fromSq,toSq,null);
}
function h2hBoardClick(ev){
  const s=ensureH2H();if(!h2hCanMove(s))return;
  const sqEl=ev.target.closest(".sq");if(!sqEl)return;
  const sq=sqEl.dataset.sq,i=sqIdx(sq),state=parseFen(s.fen);
  if(s.selected){
    if(s.selected===sq){s.selected=null;s.legal=[];renderView();return;}
    const cands=legalMoves(state,sqIdx(s.selected)).filter(m=>m.to===i);
    if(cands.length){h2hDrop(s.selected,sq);return;}
  }
  const p=state.b[i];
  if(p&&p.c===state.turn){s.selected=sq;s.legal=legalMoves(state,i).map(m=>m.to);}
  else{s.selected=null;s.legal=[];}
  renderView();
}
function h2hPromoHtml(){
  const s=ensureH2H(),c=h2hTurn(s);
  return `<div class="promo-pop">${["q","r","b","n"].map(t=>`<button onclick="h2hPickPromo('${t}')" title="Promote to ${t.toUpperCase()}">${pieceImg(c,t)}</button>`).join("")}<button onclick="S.play.h2h.pending=null;renderView()" title="Cancel">✕</button></div>`;
}
function h2hPickPromo(t){const s=ensureH2H();if(!s.pending)return;const{from,to}=s.pending;s.pending=null;h2hSubmit(from,to,t);}
function h2hSubmit(from,to,promo){
  const s=ensureH2H();if(!s||s.status!=="playing"||s.pending)return;
  const state=parseFen(s.fen);if(state.turn!==state.turn)return;
  const all=legalMoves(state,sqIdx(from)),cands=all.filter(m=>m.to===sqIdx(to));
  let m=null;
  if(promo)m=cands.find(x=>x.promo===promo);
  else m=cands.find(x=>!x.promo)||cands[0];
  if(!m)return;
  const fenBefore=s.fen,san=sanFor(state,m),next=applyMove(state,m),fenAfter=toFen(next);
  const moverColor=state.turn==="w"?"white":"black";
  const uci=m.from!==undefined?idxSq(m.from)+idxSq(m.to)+(m.promo||""):"";
  const nextLegal=legalMoves(next);let status="playing",winner=null,endReason="";
  if(!nextLegal.length){
    if(inCheck(next)){status="checkmate";winner=moverColor;endReason="Checkmate";}
    else{status="stalemate";endReason="Stalemate";}
  }else if(next.half>=100){status="draw";endReason="Fifty-move rule";}
  else if(h2hInsufficient(next.b)){status="draw";endReason="Insufficient material";}
  else{
    const key=h2hPosKey(fenAfter);
    const repeats=s.positions.slice(1).filter(f=>h2hPosKey(f)===key).length+1;
    if(repeats>=3){status="draw";endReason="Threefold repetition";}
  }
  const entry={ply:s.moves.length+1,moveNum:state.full,color:moverColor,san,uci,fenBefore,fenAfter,status:s.analysisOn?"pending":"off",label:null,error:null};
  s.moves.push(entry);s.positions.push(fenAfter);s.evals[s.moves.length]=null;
  s.fen=fenAfter;s.selected=null;s.legal=[];s.pending=null;s.reviewIdx=null;s.error=null;
  s.status=status;s.winner=winner;s.endReason=endReason;
  if(s.autoFlip&&status==="playing")s.orientation=next.turn==="w"?"white":"black";
  const idx=s.moves.length-1,gameId=s.id;
  S._playAnim={steps:[{fenBefore,fenAfter,uci}],orientation:s.orientation,duration:190};
  renderView();
  if(status!=="playing"){setTimeout(()=>{if(S.play&&S.play.h2h&&S.play.h2h.id===gameId)toast(h2hStatusText(s),"good");},220);}
  if(s.analysisOn)h2hAnalyze(gameId,idx);
}
async function h2hAnalyze(gameId,idx){
  const st=ensurePlay();let s=st.h2h;if(!s||s.id!==gameId)return;
  const entry=s.moves[idx];if(!entry||entry.status==="done"||entry.status==="running")return;
  if(S.demo||S.offline){
    entry.status="error";entry.error="Live analysis needs the local ChessScope server with Stockfish (run.bat). Your moves still work normally.";
    h2hAnalysisArrived();return;
  }
  entry.status="running";entry.error=null;s.error=null;const token=(entry._token=(entry._token||0)+1);
  h2hAnalysisArrived();
  const prev=idx>0?s.moves[idx-1]:null;
  const prevError=!!prev&&prev.status==="done"&&(prev.label==="miss"||prev.severity==="mistake"||prev.severity==="blunder");
  try{
    const depth=clamp(Number(s.depth)||12,6,18);
    const res=await fetch("/api/live/analyze",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({fen:entry.fenBefore,uci:entry.uci,depth,prev_error:prevError})});
    let data=null;try{data=await res.json();}catch(e){}
    if(!res.ok)throw new Error((data&&data.error)||("Live analysis failed ("+res.status+")"));
    const cur=S.play&&S.play.h2h;
    if(!cur||cur.id!==gameId||cur.moves[idx]!==entry||entry._token!==token)return;
    entry.status="done";entry.error=null;entry.san=data.san||entry.san;
    entry.label=data.move.label;entry.severity=data.move.severity;entry.acc=data.move.acc;
    entry.deltaWin=data.move.delta_win;entry.cpLoss=data.move.cp_loss;
    entry.move=data.move;entry.before=data.before;entry.after=data.after;entry.eval=data.eval;
    cur.evals[idx]=data.before?{cp:data.before.cp,mate:data.before.mate}:null;
    cur.evals[idx+1]={cp:data.after.cp,mate:data.after.mate};
    cur.error=null;
  }catch(e){
    const cur=S.play&&S.play.h2h;
    if(!cur||cur.id!==gameId||cur.moves[idx]!==entry||entry._token!==token)return;
    entry.status="error";entry.error=e.message||"Live analysis failed";
  }
  h2hAnalysisArrived();
}
function h2hAnalysisArrived(){
  if(!S.profile||S.tab!=="play")return;
  const st=ensurePlay();if(st.kind!=="h2h")return;
  const s=st.h2h;if(!s||!h2hLive(s)||s.pending)return;
  if(document.body.classList.contains("dragging-piece")||(S._playAnimAt&&Date.now()-S._playAnimAt<240)){
    clearTimeout(S._h2hUiTimer);S._h2hUiTimer=setTimeout(h2hAnalysisArrived,120);return;
  }
  renderViewQuiet();
}
function h2hAnalyseMove(idx){
  const s=ensureH2H(),e=s.moves[idx];if(!e||e.status==="running"||e.status==="done")return;
  s.analysisOn=true;e.status="pending";h2hAnalyze(s.id,idx);
}
function h2hNewGame(){
  const st=ensurePlay();S._playAnim=null;st.h2h=makeH2H(true);st.pending=null;renderView();toast("New local game — White to move","good");
}
function h2hUndo(){
  const s=ensureH2H();if(!s.moves.length)return;
  s.moves.pop();s.positions.pop();
  if(!s.moves.length){s.evals=[null];}else{s.evals=s.evals.slice(0,s.moves.length+1);}
  s.fen=s.positions[s.positions.length-1]||START_FEN;s.status="playing";s.winner=null;s.endReason="";
  s.reviewIdx=null;s.selected=null;s.legal=[];s.pending=null;s.error=null;S._playAnim=null;
  renderViewQuiet();toast("Move taken back","good");
}
function h2hResign(){
  const s=ensureH2H();if(s.status!=="playing")return;
  const turn=h2hTurn(s);if(!confirm(h2hColorName(turn)+" resigns the game?"))return;
  s.status="resigned";s.winner=opp(turn);s.endReason="Resignation";s.selected=null;s.legal=[];s.pending=null;
  renderViewQuiet();toast(h2hColorName(s.winner)+" wins by resignation","good");
}
function h2hFlip(){const s=ensureH2H();s.orientation=s.orientation==="black"?"white":"black";renderViewQuiet();}
function h2hSetAutoFlip(on){ensureH2H().autoFlip=!!on;}
function h2hSetShowBest(on){ensureH2H().showBest=!!on;renderViewQuiet();}
function h2hSetAnalysis(on){
  const s=ensureH2H();s.analysisOn=!!on;
  const todo=s.moves.filter(m=>m.status==="off"||m.status==="error"||m.status==="pending");
  if(s.analysisOn&&todo.length){
    todo.forEach(m=>{m.status="pending";});
    renderViewQuiet();
    todo.forEach(m=>h2hAnalyze(s.id,m.ply-1));
  }else renderViewQuiet();
}
function h2hSetDepth(v){
  const s=ensureH2H();s.depth=clamp(Number(v)||12,6,18);const last=s.moves[s.moves.length-1];
  if(s.analysisOn&&last&&last.status==="error"){last.status="pending";h2hAnalyze(s.id,s.moves.length-1);}
}
function h2hReview(ply){
  const s=ensureH2H();const n=s.moves.length;ply=clamp(Number(ply)||0,0,n);
  s.reviewIdx=ply>=n?null:ply;s.selected=null;s.legal=[];s.pending=null;renderViewQuiet();
}
function h2hGraphClick(ev){
  const s=ensureH2H();if(!s.moves.length)return;
  const svg=$("#h2hEvalGraph");if(!svg)return;
  const rect=svg.getBoundingClientRect(),frac=clamp((ev.clientX-rect.left)/rect.width,0,1);
  h2hReview(Math.round(frac*s.moves.length));
}
function h2hCopyFen(){
  const s=ensureH2H();const fen=s.positions[h2hViewPly(s)]||START_FEN;
  const done=()=>toast("FEN copied to clipboard","good");
  if(navigator.clipboard&&navigator.clipboard.writeText)navigator.clipboard.writeText(fen).then(done,()=>fallbackCopy(fen,done));
  else fallbackCopy(fen,done);
}
function h2hExportPgn(){
  const s=ensureH2H();if(!s.moves.length){toast("No moves yet","bad");return;}
  const res=(s.status==="checkmate"||s.status==="resigned")?(s.winner==="white"?"1-0":"0-1"):s.status==="playing"?"*":"1/2-1/2";
  let mv="";s.moves.forEach((x,i)=>{if(i%2===0)mv+=(Math.floor(i/2)+1)+". ";mv+=x.san+" ";});
  const pgn=[`[Event "ChessScope local game"]`,`[Site "Local board"]`,`[Date "${new Date().toISOString().slice(0,10).replace(/-/g,".")}"]`,
    `[White "White"]`,`[Black "Black"]`,`[Result "${res}"]`,`[Annotator "ChessScope live analysis"]`].join("\n")+"\n\n"+mv+res+"\n";
  triggerDownload(new Blob([pgn],{type:"application/x-chess-pgn"}),`localscope_${s.id}.pgn`);
}
function h2hBestArrow(s,viewPly){
  if(!s.showBest)return null;
  let bu=null;
  if(viewPly<s.moves.length){const next=s.moves[viewPly];bu=next&&next.before&&next.before.best_uci;}
  else{const last=s.moves[s.moves.length-1];bu=last&&last.after&&last.after.best_uci;}
  return bu&&bu.length>=4?bu.slice(0,4):null;
}
function h2hEvalBarHtml(s,ply){
  const ev=s.evals[ply],has=!!(ev&&ev.cp!=null);
  const wp=has?winprobWhite(ev):50,txt=has?fmtEval(ev.cp,ev.mate):"…";
  return `<div class="h2h-eval-col"><div class="evalbar" title="Evaluation, White's perspective"><div class="evalbar-fill" style="height:${clamp(wp,0,100).toFixed(1)}%"></div></div><div class="evalbar-label">${esc(txt)}</div></div>`;
}
function h2hEvalGraphSvg(s,viewPly){
  const W=600,H=128,padL=8,padR=8,padT=10,padB=14,n=s.moves.length;
  const X=i=>padL+(n?i/n:0)*(W-padL-padR),Y=wp=>padT+(1-clamp(wp,0,100)/100)*(H-padT-padB);
  const wps=[];for(let i=0;i<=n;i++){const ev=s.evals[i];wps.push(ev&&ev.cp!=null?winprobWhite(ev):50);}
  const pts=wps.map((wp,i)=>`${X(i).toFixed(1)},${Y(wp).toFixed(1)}`).join(" ");
  const area=`M ${X(0).toFixed(1)} ${Y(wps[0]).toFixed(1)} `+wps.map((wp,i)=>`L ${X(i).toFixed(1)} ${Y(wp).toFixed(1)}`).join(" ")+` L ${X(n).toFixed(1)} ${(H-padB).toFixed(1)} L ${X(0).toFixed(1)} ${(H-padB).toFixed(1)} Z`;
  let dots="";
  s.moves.forEach((p,i)=>{if(p.status!=="done")return;const lab=p.label;
    if(["blunder","miss"].includes(lab))dots+=`<circle cx="${X(i+1).toFixed(1)}" cy="${Y(wps[i+1]).toFixed(1)}" r="3" style="fill:${lab==="miss"?"var(--lab-miss)":"var(--red)"}"/>`;
    else if(["brilliant","great"].includes(lab))dots+=`<circle cx="${X(i+1).toFixed(1)}" cy="${Y(wps[i+1]).toFixed(1)}" r="3" style="fill:var(--green)"/>`;});
  const ci=clamp(viewPly,0,n);
  return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" id="h2hEvalGraph" onclick="h2hGraphClick(event)" style="width:100%;height:128px;display:block">
    <rect x="0" y="0" width="${W}" height="${H}" style="fill:var(--inset)" opacity=".5"/>
    <line x1="${padL}" y1="${Y(50).toFixed(1)}" x2="${W-padR}" y2="${Y(50).toFixed(1)}" class="grid-line" stroke-dasharray="4 4"/>
    <path d="${area}" style="fill:var(--green)" opacity=".1"/>
    <polyline points="${pts}" fill="none" style="stroke:var(--green)" stroke-width="1.8" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>
    ${dots}
    <line x1="${X(ci).toFixed(1)}" y1="${padT-4}" x2="${X(ci).toFixed(1)}" y2="${H-padB+2}" style="stroke:var(--ink)" stroke-width="1.3" vector-effect="non-scaling-stroke"/>
    <circle cx="${X(ci).toFixed(1)}" cy="${Y(wps[ci]).toFixed(1)}" r="4" style="fill:var(--surface);stroke:var(--ink)" stroke-width="1.5"/>
  </svg>`;
}
function h2hMoveListHtml(s,viewPly){
  let rows="";
  for(let i=0;i<s.moves.length;i+=2){
    const w=s.moves[i],b=s.moves[i+1];
    const mvBtn=m=>{if(!m)return "<span></span>";
      const busy=m.status==="running"||m.status==="pending";
      const sym=busy?'<span class="mv-busy"></span>':`<span class="sym ${m.label?"lab-"+esc(m.label):""}">${(LABELS[m.label]||{}).sym||""}</span>`;
      return `<button class="mv ${viewPly===m.ply?"active":""} ${m.color==="white"?"":"op"}" onclick="h2hReview(${m.ply})" title="${m.status==="done"?esc(labelName(m.label))+" · accuracy "+fmtNum(m.acc,1)+"%":"Review position after "+esc(m.san)}">${m.label?labSpan(m.label,m.san):esc(m.san)}${sym}</button>`;};
    rows+=`<div class="mv-row"><div class="mv-num">${w.moveNum}.</div>${mvBtn(w)}${mvBtn(b)}</div>`;
  }
  return rows||'<div class="empty">No moves yet — drag a piece or click it to begin.</div>';
}
function h2hSideSummary(s,color){
  const ms=s.moves.filter(m=>m.color===color&&m.status==="done"&&m.acc!=null);
  const n=ms.length;const avg=k=>n?ms.reduce((a,m)=>a+(Number(m[k])||0),0)/n:null;
  const counts={best:0,great:0,brilliant:0,inacc:0,mistake:0,blunder:0};
  ms.forEach(m=>{const l=m.label;
    if(l==="best"||l==="excellent")counts.best++;
    else if(l==="great")counts.great++;
    else if(l==="brilliant")counts.brilliant++;
    else if(l==="inaccuracy"||l==="tricky")counts.inacc++;
    else if(l==="mistake"||l==="miss")counts.mistake++;
    else if(l==="blunder")counts.blunder++;});
  const acc=avg("acc"),acpl=avg("cpLoss");
  return {n,acc,acpl,counts,est:(acc!=null&&n>=8)?estElo(acc,acpl):null};
}
function h2hSummaryHtml(s){
  const active=s.status==="playing"&&h2hLive(s)?h2hTurn(s):null;
  return `<div class="live-summary">${["white","black"].map(color=>{
    const c=color==="white"?"w":"b",d=h2hSideSummary(s,color);
    return `<div class="live-side ${active===c?"active":""}">
      <div class="live-side-head"><span class="h2h-dot ${color}"></span><b>${color==="white"?"White":"Black"}</b>${active===c?'<span class="pill pill-green">to move</span>':""}<span class="live-side-est" title="Rough estimate from accuracy and centipawn loss, not a rating">${d.est!=null?"~"+d.est+" Elo":""}</span></div>
      <div class="live-side-acc">${d.acc!=null?fmtNum(d.acc,1)+"%":"—"}<span>accuracy</span></div>
      <div class="live-side-sub">${d.n} analyzed move${d.n===1?"":"s"} · ${d.acpl!=null?fmtNum(d.acpl,0)+" cp avg loss":"no moves yet"}</div>
      <div class="live-chips">
        <span class="live-chip hi">Best ${d.counts.best}</span>
        ${d.counts.great?`<span class="live-chip great">Great ${d.counts.great}</span>`:""}
        ${d.counts.brilliant?`<span class="live-chip brilliant">Brilliant ${d.counts.brilliant}</span>`:""}
        <span class="live-chip ${d.counts.inacc?"inacc":""}">Inaccuracies ${d.counts.inacc}</span>
        <span class="live-chip ${d.counts.mistake?"mistake":""}">Mistakes ${d.counts.mistake}</span>
        <span class="live-chip ${d.counts.blunder?"blunder":""}">Blunders ${d.counts.blunder}</span>
      </div>
    </div>`;}).join("")}</div>`;
}
function h2hVerdictHtml(s,viewPly,live){
  const mv=viewPly>0?s.moves[viewPly-1]:null;
  if(!mv){
    if(!live)return `<div class="live-empty"><div class="live-empty-ico">${icon("engine")}</div><div><b>Starting position.</b><br>Choose a move in the move list or press Return to live to continue the game.</div></div>`;
    return `<div class="live-empty"><div class="live-empty-ico">${icon("engine")}</div><div><b>Live analysis is ready.</b><br>Make a move and Stockfish will grade it here — verdict, eval swing, accuracy, best move and refutation.${s.analysisOn?"":"<br><span class=\"warn\">Live analysis is currently off.</span>"}</div></div>`;
  }
  const head=`<div class="live-head"><div class="live-move">${mv.moveNum}${mv.color==="white"?".":"…"} ${esc(mv.san)}</div>${mv.label?`<span class="live-badge lab-${esc(mv.label)}">${esc(labelName(mv.label))} ${(LABELS[mv.label]||{}).sym||""}</span>`:""}<span class="pill">${mv.color==="white"?"White":"Black"}</span>${viewPly<s.moves.length?'<span class="pill pill-blue">Reviewing</span>':""}</div>`;
  if(mv.status==="off"||(!s.analysisOn&&mv.status!=="done"&&mv.status!=="running"&&mv.status!=="error")){
    return head+`<div class="callout mt8">Live analysis is off for this move. <button class="link-btn" onclick="h2hAnalyseMove(${mv.ply-1})">Analyse it now</button></div>`;
  }
  if(mv.status==="pending"||mv.status==="running"){
    return head+`<div class="live-thinking"><span class="spinner"></span><div><b>Stockfish is analysing this move…</b><br><span class="small muted">Searching depth ${esc(s.depth)}. The board is already live — keep playing while it finishes.</span></div></div>`;
  }
  if(mv.status==="error"){
    return head+`<div class="callout callout-bad mt8"><b>Live analysis failed.</b> ${esc(mv.error||"Unknown error")}</div><button class="btn btn-soft btn-sm mt8" onclick="h2hAnalyseMove(${mv.ply-1})">Retry analysis</button>`;
  }
  const m=mv.move||{},br=mv.before||{},af=mv.after||{};
  const evalB=br.cp!=null?fmtEval(br.cp,br.mate):"—",evalA=mv.eval&&mv.eval.cp!=null?fmtEval(mv.eval.cp,mv.eval.mate):"—";
  const pvBefore=(br.pv_san&&br.pv_san.length)?br.pv_san.join(" "):"";
  const pvAfter=(af.pv_san&&af.pv_san.length)?af.pv_san.join(" "):"";
  const themes=m.themes||[],tags=(m.tags||[]).filter(t=>!themes.includes(t));
  const allTags=[...themes,...tags];
  const depth=(br.depth||af.depth||s.depth);
  const better=!m.played_is_best&&m.best_san
    ? `<div class="live-better"><b>Better was <span class="good">${esc(m.best_san)}</span></b>${m.refute_san?` — after ${esc(mv.san)}, the best reply is <b>${esc(m.refute_san)}</b>.`:"."}</div>`
    : `<div class="live-better"><b>Engine's top choice.</b>${m.refute_san?` Best reply: <b>${esc(m.refute_san)}</b>.`:""}</div>`;
  const posCls=m.delta_win>=10?"bad":m.delta_win<=1?"good":"";
  return `${head}
    <div class="live-eval-row"><span class="live-eval-before">${esc(evalB)}</span><span class="live-arrow">→</span><b class="live-eval-after">${esc(evalA)}</b><span class="small muted">White POV · depth d${esc(depth)}</span></div>
    <div class="md-grid live-grid">
      <div><div class="md-k">Accuracy</div><div class="md-v">${fmtNum(m.acc,1)}%</div></div>
      <div><div class="md-k">Centipawn loss</div><div class="md-v">${fmtNum(m.cp_loss,0)}</div></div>
      <div><div class="md-k">Win probability</div><div class="md-v">${fmtNum(m.win_before,1)}% → ${fmtNum(m.win_after,1)}% <span class="${posCls}">(${fmtSigned(-m.delta_win,1)})</span></div></div>
      <div><div class="md-k">Engine best</div><div class="md-v ${m.played_is_best?"good":"accent"}">${esc(m.best_san||"—")}${m.played_is_best?" ✓":""}</div></div>
      <div><div class="md-k">Opponent best reply</div><div class="md-v">${esc(m.refute_san||"—")}</div></div>
      <div><div class="md-k">Evaluation after</div><div class="md-v">${esc(evalA)}</div></div>
    </div>
    ${better}
    <div class="live-pv"><div class="md-k">Engine line from the position before ${esc(mv.san)}</div><div class="mono live-pv-text">${esc(pvBefore||"—")}</div>${pvAfter?`<div class="md-k" style="margin-top:8px">Best play after ${esc(mv.san)}</div><div class="mono live-pv-text">${esc(pvAfter)}</div>`:""}</div>
    ${allTags.length?`<div class="md-tags">${themes.map(t=>`<span class="tag theme">${esc(t)}</span>`).join("")}${tags.map(t=>`<span class="tag motif">${esc(t)}</span>`).join("")}</div>`:""}`;
}
function playH2HView(p){
  const st=ensurePlay(),s=ensureH2H();
  const viewPly=h2hViewPly(s),live=viewPly===s.moves.length;
  const fen=s.positions[viewPly]||START_FEN,state=parseFen(fen);
  const canMove=h2hCanMove(s),orient=s.orientation==="black"?"black":"white",turn=h2hTurn(s);
  const activeTurn=(s.status==="playing"&&live)?turn:null;
  const mv=viewPly>0?s.moves[viewPly-1]:null;
  const hl={};if(s.selected&&live)hl[s.selected]="sel";
  const dots=(s.selected&&live)?s.legal:[];
  const badge=(mv&&mv.label&&mv.uci)?{sq:mv.uci.slice(2,4),label:mv.label}:null;
  const arrows=[];const bu=h2hBestArrow(s,viewPly);
  if(bu)arrows.push({from:bu.slice(0,2),to:bu.slice(2,4),color:"var(--green)"});
  const lastMove=(mv&&mv.uci)?[mv.uci.slice(0,2),mv.uci.slice(2,4)]:[];
  const boardHtml=renderBoard(fen,{orientation:orient,highlights:hl,dots,lastMove,check:true,arrows,badge,
    clickHandler:canMove?"h2hBoardClick":null,drag:canMove?"play":null,boardId:"play",coords:true})+(s.pending?h2hPromoHtml():"");
  const statusCls=s.status==="playing"?"pill-green":s.status==="draw"||s.status==="stalemate"?"pill-amber":"pill-blue";
  const players=`<div class="h2h-players">
      <div class="h2h-player ${activeTurn==="w"?"active":""}"><span class="h2h-dot white"></span><div><b>White</b><span>${activeTurn==="w"?"to move":(s.winner==="white"?"winner":"")}</span></div></div>
      <div class="h2h-vs">vs</div>
      <div class="h2h-player ${activeTurn==="b"?"active":""}"><span class="h2h-dot black"></span><div><b>Black</b><span>${activeTurn==="b"?"to move":(s.winner==="black"?"winner":"")}</span></div></div>
    </div>`;
  const depthOpts=[[10,"10 · Fast"],[12,"12 · Balanced"],[14,"14 · Sharp"],[16,"16 · Deep"]].map(([v,l])=>`<option value="${v}" ${Number(s.depth)===v?"selected":""}>${l}</option>`).join("");
  setTimeout(()=>{const list=$("#h2hMoveList");if(!list)return;const active=$("#h2hMoveList .mv.active");if(!active)return;const lr=list.getBoundingClientRect(),ar=active.getBoundingClientRect();if(ar.top<lr.top)list.scrollTop-=lr.top-ar.top+6;else if(ar.bottom>lr.bottom)list.scrollTop+=ar.bottom-lr.bottom+6;},0);
  return `
  ${sec("Play chess","Local pass-and-play with live Stockfish review after every move — or test your game against a behavioural clone.",`<span class="pill ${statusCls}">${esc(h2hStatusText(s))}</span>`)}
  ${card(playKindBar(st),"play-kind-card")}
  ${card(`<div class="play-toolbar">
      <button class="btn btn-primary" onclick="h2hNewGame()">New game</button>
      <button class="btn" onclick="h2hUndo()" ${!s.moves.length?"disabled":""}>Undo</button>
      <button class="btn" onclick="h2hResign()" ${s.status!=="playing"?"disabled":""}>Resign (${h2hColorName(turn)})</button>
      <button class="btn btn-ghost" onclick="h2hFlip()">${icon("flip")} Flip</button>
      <button class="btn btn-ghost" onclick="h2hExportPgn()" ${!s.moves.length?"disabled":""}>PGN</button>
      <button class="btn btn-ghost" onclick="h2hCopyFen()">FEN</button>
      <span class="play-toolbar-sp"></span>
      <label class="ctl-check" title="Flip the board automatically for the side to move"><input type="checkbox" ${s.autoFlip?"checked":""} onchange="h2hSetAutoFlip(this.checked)" /><span>Auto-flip</span></label>
      <label class="ctl-check" title="Run Stockfish after every move"><input type="checkbox" ${s.analysisOn?"checked":""} onchange="h2hSetAnalysis(this.checked)" /><span>Live analysis</span></label>
      <label class="small muted play-depth">Depth <select class="ctl ctl-sm" onchange="h2hSetDepth(this.value)">${depthOpts}</select></label>
    </div>`,"play-toolbar-card")}
  <div class="h2h-layout mt16">
    <div class="card h2h-board-card">
      ${players}
      ${s.status!=="playing"?`<div class="h2h-result"><b>${esc(h2hStatusText(s))}</b>${s.endReason?` · ${esc(s.endReason)}`:""}<span class="h2h-result-sp"></span><button class="btn btn-primary btn-sm" onclick="h2hNewGame()">Play again</button></div>`:""}
      <div class="h2h-board-row">${h2hEvalBarHtml(s,viewPly)}<div class="h2h-board-col">${boardHtml}</div></div>
      <div class="viewer-controls h2h-review-ctrl">
        <button class="btn btn-icon btn-ghost" onclick="h2hReview(0)" title="Starting position">⏮</button>
        <button class="btn btn-icon" onclick="h2hReview(${Math.max(0,viewPly-1)})" title="Previous position">◀</button>
        <button class="btn btn-icon" onclick="h2hReview(${Math.min(s.moves.length,viewPly+1)})" title="Next position">▶</button>
        <button class="btn btn-sm ${live?"btn-ghost":"btn-primary"}" onclick="h2hReview(${s.moves.length})" title="Return to the live position">${live?"Live position":"Return to live"}</button>
        <button class="btn btn-sm ${s.showBest?"btn-soft":"btn-ghost"}" onclick="h2hSetShowBest(${!s.showBest})" title="Toggle engine best-move arrow">Best arrow</button>
        <span class="mono muted small">${viewPly} / ${s.moves.length}</span>
      </div>
      ${!live?`<div class="callout callout-info mt8 h2h-review-note">${viewPly>0?`Reviewing the position after move ${viewPly}.`:"Viewing the starting position."} <button class="link-btn" onclick="h2hReview(${s.moves.length})">Return to live</button> to keep playing.</div>`:""}
      <div class="h2h-evalgraph">
        <div class="chart-title" style="font-size:12px;margin-bottom:4px">White win probability <span class="muted" style="font-weight:500;font-size:10.5px">live · click to review any position</span></div>
        ${h2hEvalGraphSvg(s,viewPly)}
      </div>
      <div class="move-list h2h-movelist" id="h2hMoveList">${h2hMoveListHtml(s,viewPly)}</div>
    </div>
    <div class="h2h-side">
      <div class="card live-panel"><div class="card-title">Live analysis <span class="sub">${s.analysisOn?"Stockfish after every move":"paused for new moves"}</span></div>${h2hVerdictHtml(s,viewPly,live)}</div>
      <div class="card"><div class="card-title">Live accuracy <span class="sub">both players</span></div>${h2hSummaryHtml(s)}</div>
      <div class="card live-tips"><div class="small muted"><b>How to play:</b> drag a piece to a highlighted square, or click the piece then its destination. Press <kbd>F</kbd> to flip, <kbd>←</kbd>/<kbd>→</kbd> to review, <kbd>Esc</kbd> to return live.</div></div>
    </div>
  </div>`;
}

/* ---------- Behavioural clone ---------- */
async function playLoadModel(){
  const st=ensurePlay();
  if(S.offline||S.demo){st.error="The clone needs the local server and real analyzed games.";renderView();return;}
  if(!st.opponent)return;
  if(st.loadingModel)return;
  st.loadingModel=true;st.error=null;st.model=null;renderView();
  try{
    const r=await api("/api/play/model?username="+encodeURIComponent(st.opponent));
    st.model=r.model;st.timeControl=st.timeControl||r.defaults.time_control;
  }catch(e){st.error=e.message||"Could not build the clone model";}
  st.loadingModel=false;renderView();
}
async function playNewGame(){
  const st=ensurePlay();
  if(S.offline||S.demo){toast("Start the local server to play the clone","bad");return;}
  if(!st.opponent){toast("Pick a player first","bad");return;}
  st.thinking=true;st.error=null;S._playAnim=null;renderView();
  try{
    const r=await api("/api/play/new",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({username:st.opponent,human_color:st.humanColor,time_control:st.timeControl||undefined,
        mode:st.mode,clock:st.clock,seed:st.seed?Number(st.seed):undefined})});
    st.session=r.session;st.model=r.model;st.selected=null;st.legal=[];st.pending=null;
  }catch(e){st.error=e.message||"Could not start the game";}
  st.thinking=false;renderView();
}
function playSetOpponent(v){const st=ensurePlay();st.opponent=v;st.session=null;playLoadModel();}
function playSetMode(v){ensurePlay().mode=v;renderView();}
function playSetColor(v){const st=ensurePlay();st.humanColor=v;st.session=null;S._playAnim=null;renderView();}
function playSetControl(v){const st=ensurePlay();st.timeControl=v;renderView();}
function playFlipView(){const st=ensurePlay();st.session=null;S._playAnim=null;renderView();}
async function playResign(){
  const st=ensurePlay();if(!st.session)return;
  try{const r=await api("/api/play/resign",{method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({session_id:st.session.id})});st.session=r.session;}catch(e){toast(e.message,"bad");}
  renderView();
}
async function playCalibrate(){
  const st=ensurePlay();if(!st.opponent)return;
  st.thinking=true;renderView();
  try{const r=await api("/api/play/calibrate",{method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({username:st.opponent,samples:40})});st.calib=r.report;
    toast(r.report.pass?"Calibration passed":"Calibration outside tolerance",r.report.pass?"good":"bad");
  }catch(e){toast(e.message||"Calibration failed","bad");}
  st.thinking=false;renderView();
}
function playDragProvider(){const st=ensurePlay();return st.kind==="h2h"?h2hDragSpec():cloneDragSpec();}
function cloneDragSpec(){
  const st=ensurePlay(),s=st.session;
  if(!s||s.status!=="playing"||st.thinking||st.pending)return {enabled:false};
  const state=parseFen(s.fen);if(state.turn!==st.humanColor)return {enabled:false};
  return {enabled:true,
    canDrag(sq){const p=state.b[sqIdx(sq)];return !!(p&&p.c===st.humanColor);},
    targets(sq){return legalMoves(state,sqIdx(sq)).map(m=>idxSq(m.to));},
    onDrop(from,to){playDrop(from,to);}
  };
}
function playDrop(from,to){
  const st=ensurePlay(),s=st.session;
  if(!s||s.status!=="playing"||st.thinking||st.pending)return;
  const state=parseFen(s.fen);if(state.turn!==st.humanColor)return;
  const p=state.b[sqIdx(from)];if(!p||p.c!==st.humanColor)return;
  const all=legalMoves(state,sqIdx(from)),cands=all.filter(m=>m.to===sqIdx(to));
  if(!cands.length)return;
  if(cands.some(m=>m.promo)){st.selected=from;st.legal=all.map(m=>m.to);st.pending={from,to};renderView();return;}
  playSubmit(from,to,null);
}
function playBoardClick(ev){
  const st=ensurePlay(),s=st.session;
  if(!s||s.status!=="playing"||st.thinking||st.pending)return;
  const sqEl=ev.target.closest(".sq");if(!sqEl)return;
  const sq=sqEl.dataset.sq,i=sqIdx(sq),state=parseFen(s.fen);
  if(state.turn!==st.humanColor)return;
  if(!st.selected){
    const p=state.b[i];
    if(p&&p.c===st.humanColor){st.selected=sq;st.legal=legalMoves(state,i).map(m=>m.to);}
    else{st.selected=null;st.legal=[];}
    renderView();return;
  }
  if(st.selected===sq){st.selected=null;st.legal=[];renderView();return;}
  const from=sqIdx(st.selected),cands=legalMoves(state,from).filter(m=>m.to===i);
  if(!cands.length){
    const p=state.b[i];
    if(p&&p.c===st.humanColor){st.selected=sq;st.legal=legalMoves(state,i).map(m=>m.to);}
    else{st.selected=null;st.legal=[];}
    renderView();return;
  }
  playDrop(st.selected,sq);
}
function playPickPromo(t){const st=S.play;if(!st.pending)return;const{from,to}=st.pending;st.pending=null;playSubmit(from,to,t);}
async function playSubmit(from,to,promo){
  const st=ensurePlay(),s=st.session;if(!s)return;
  const uci=from+to+(promo||""),oldFen=s.fen,oldCount=s.san_moves.length;
  st.thinking=true;st.selected=null;st.legal=[];st.pending=null;renderView();
  try{
    const r=await api("/api/play/move",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({session_id:s.id,uci})});
    st.session=r.session;
    const nm=(r.session.moves||[]).slice(oldCount);let curFen=oldFen,lastStep=null;
    for(const m of nm){const nf=fenAfterUci(curFen,m.uci);if(!nf)break;lastStep={fenBefore:curFen,fenAfter:nf,uci:m.uci};curFen=nf;}
    if(lastStep)S._playAnim={steps:[lastStep],orientation:st.humanColor==="b"?"black":"white",duration:190};
  }catch(e){st.error=e.message||"Move rejected";}
  st.thinking=false;renderView();
}
function playPromoHtml(){
  const c=S.play.humanColor;
  return `<div class="promo-pop">${["q","r","b","n"].map(t=>`<button onclick="playPickPromo('${t}')" title="Promote to ${t.toUpperCase()}">${pieceImg(c,t)}</button>`).join("")}<button onclick="S.play.pending=null;renderView()" title="Cancel">✕</button></div>`;
}
function playExportPgn(){
  const st=ensurePlay(),s=st.session;if(!s||!s.san_moves.length){toast("No moves yet","bad");return;}
  const white=st.humanColor==="w"?"You":st.opponent,black=st.humanColor==="b"?"You":st.opponent;
  const res=s.status==="checkmate"||s.status==="timeout"||s.status==="resigned"?(s.winner==="w"?"1-0":"0-1"):s.status==="playing"?"*":"1/2-1/2";
  let mv="";s.san_moves.forEach((san,i)=>{if(i%2===0)mv+=(i/2+1)+". ";mv+=san+" "});
  const pgn=[`[Event "ChessScope clone match"]`,`[White "${white}"]`,`[Black "${black}"]`,
    `[TimeControl "${s.time_control}"]`,`[Result "${res}"]`,`[Annotator "clone ${st.mode} seed ${s.seed}"]`].join("\n")+"\n\n"+mv+res+"\n";
  triggerDownload(new Blob([pgn],{type:"application/x-chess-pgn"}),`clone_${st.opponent}_${s.id}.pgn`);
}
function playStatusText(s,st){
  if(!s)return "Not started";
  if(s.status==="checkmate")return "Checkmate — "+(s.winner===st.humanColor?"you win":"clone wins");
  if(s.status==="stalemate")return "Stalemate";
  if(s.status==="draw")return "Draw";
  if(s.status==="timeout")return "Flag fell — "+(s.winner===st.humanColor?"you win":"clone wins");
  if(s.status==="resigned")return "Resigned";
  if(st.thinking)return "Clone is thinking…";
  return s.turn===st.humanColor?"Your move":"Clone to move";
}
function playClockHtml(s,st){
  if(!s)return "";
  const fmt=v=>{v=Math.max(0,v||0);const m=Math.floor(v/60),sec=Math.floor(v%60);return m+":"+String(sec).padStart(2,"0");};
  const cc=s.clone_color;
  return `<div class="clock-row">
    <div class="clock-box ${s.turn===st.humanColor?"active":""}"><span class="ck">You</span><span class="cv mono">${fmt(s.clocks[st.humanColor])}</span></div>
    <div class="clock-box ${s.turn===cc?"active":""}"><span class="ck">${esc(st.opponent)} clone</span><span class="cv mono">${fmt(s.clocks[cc])}</span></div>
    <div class="clock-box"><span class="ck">Control</span><span class="cv mono">${esc(s.time_control)}</span></div>
  </div>`;
}
function playRateTable(rows,unitFmt){
  return `<div class="tbl-wrap"><table class="tbl"><thead><tr><th>Target</th><th class="num">Profile</th><th class="num">Clone live</th><th class="num">Δ</th></tr></thead><tbody>${
    rows.map(r=>`<tr><td>${esc(r.label)}</td><td class="num">${r.target==null?"—":fmtNum(r.target,1)+(r.unit==="%"?"%":"")}</td>
    <td class="num">${r.live==null?"—":fmtNum(r.live,1)+(r.unit==="%"?"%":"")}</td>
    <td class="num ${r.ok===false?"bad":r.ok===true?"good":"muted"}">${r.delta==null?"—":fmtSigned(r.delta,1)}</td></tr>`).join("")
  }</tbody></table></div>`;
}
function playCloneView(p){
  const st=ensurePlay();
  if(!st.model&&!st.error&&!st.loadingModel&&!S.offline&&!S.demo&&st.opponent){setTimeout(playLoadModel,0);}
  const s=st.session,m=st.model;
  const opts=S.users.map(u=>`<option value="${esc(u.username)}" ${u.username===st.opponent?"selected":""}>${esc(u.username)}</option>`).join("");
  const ctrls=(m&&m.controls||[]).map(c=>`<option value="${esc(c.control)}" ${c.control===st.timeControl?"selected":""}>${esc(c.time_class)} · ${esc(c.control)} (${c.games}g${c.accuracy!=null?", "+fmtNum(c.accuracy,1)+"%":""})</option>`).join("");
  const boardFen=s?s.fen:START_FEN;
  const state=parseFen(boardFen);
  const hl={};if(st.selected)hl[st.selected]="sel";
  const last=s&&s.moves.length?s.moves[s.moves.length-1].uci:null;
  const canMove=s&&s.status==="playing"&&!st.thinking&&state.turn===st.humanColor;
  const boardHtml=renderBoard(boardFen,{orientation:st.humanColor==="b"?"black":"white",highlights:hl,
    dots:st.selected?st.legal:[],lastMove:last?[last.slice(0,2),last.slice(2,4)]:[],check:true,
    clickHandler:canMove?"playBoardClick":null,drag:canMove?"play":null,boardId:"play",coords:true})+(st.pending?playPromoHtml():"");
  const fid=s&&s.fidelity;
  const why=(s?s.moves:[]).filter(x=>x.actor==="clone").slice(-6).reverse();
  const mvPairs=[];if(s){for(let i=0;i<s.san_moves.length;i+=2)mvPairs.push([Math.floor(i/2)+1,s.san_moves[i],s.san_moves[i+1]]);}
  const d=m&&m.display;
  const modelPanel=!m?`<div class="empty">${st.error?esc(st.error):"Loading clone model…"}</div>`:`
    <div class="card-title">Clone model card <span class="sub">${esc(d.headline)}</span></div>
    <div class="clone-gates">${d.gates.map(g=>`<div class="gate"><div class="gk">${esc(g.label)}</div><div class="gv">${g.unit==="%"?fmtPct((g.value||0)*100,0):fmtNum(g.value,1)+g.unit}</div></div>`).join("")}</div>
    <div class="chart-title mt16">Accuracy &amp; error rate by phase <span class="sub">exactly what the clone reproduces</span></div>
    <div class="tbl-wrap"><table class="tbl"><thead><tr><th>Phase</th><th class="num">Acc</th><th class="num">ACPL</th><th class="num">Err/100</th><th class="num">Blund/100</th><th class="num">Moves</th></tr></thead><tbody>${
      d.phase_rows.map(r=>`<tr><td>${esc(r.label)}</td><td class="num">${fmtNum(r.accuracy,1)}%</td><td class="num">${fmtNum(r.acpl,1)}</td><td class="num">${fmtNum(r.werr,1)}</td><td class="num">${fmtNum(r.blunder,1)}</td><td class="num muted">${r.moves}</td></tr>`).join("")}</tbody></table></div>
    <div class="chart-title mt16">Accuracy by position state</div>
    <div class="tbl-wrap"><table class="tbl"><thead><tr><th>State</th><th class="num">Acc</th><th class="num">Err/100</th><th class="num">Moves</th></tr></thead><tbody>${
      d.state_rows.map(r=>`<tr><td>${esc(r.label)}</td><td class="num">${fmtNum(r.accuracy,1)}%</td><td class="num">${fmtNum(r.werr,1)}</td><td class="num muted">${r.moves}</td></tr>`).join("")}</tbody></table></div>
    <div class="chart-title mt16">Recurring failure motifs</div>
    ${d.motif_rows.length?d.motif_rows.map(r=>barRow(r.theme,r.per_100,{max:Math.max(4,...d.motif_rows.map(x=>x.per_100)),cls:"warn",value:fmtNum(r.per_100,1)+"/100"})).join(""):'<div class="empty">No motifs yet</div>'}
    <div class="chart-title mt16">Repertoire it will play</div>
    <div class="tbl-wrap"><table class="tbl"><thead><tr><th>Family</th><th>Col</th><th class="num">G</th><th class="num">Score</th><th class="num">Open acc</th><th>Verdict</th></tr></thead><tbody>${
      d.opening_rows.map(r=>`<tr><td>${esc(r.family)}</td><td>${esc(r.color)}</td><td class="num">${r.games}</td><td class="num">${fmtNum(r.score,0)}%</td><td class="num">${fmtNum(r.acc,1)}%</td><td>${esc(r.verdict)}</td></tr>`).join("")}</tbody></table></div>
    <div class="chart-title mt16">Clock behaviour</div>
    <div class="tbl-wrap"><table class="tbl"><thead><tr><th>Clock left</th><th class="num">Acc</th><th class="num">Moves</th></tr></thead><tbody>${
      d.clock_rows.map(r=>`<tr><td>${esc(r.bucket)}</td><td class="num">${fmtNum(r.accuracy,1)}%</td><td class="num muted">${r.moves}</td></tr>`).join("")}</tbody></table></div>
    <div class="small muted mt12">${d.notes.map(x=>esc(x)).join(" ")} Reference estimate ${m.elo_reference??"—"} is shown for context only — it never sets engine strength. Model confidence ${fmtPct(m.confidence*100,0)}.</div>`;
  return `
  ${sec("Play chess","Local pass-and-play with live Stockfish review after every move — or test your game against a behavioural clone.",s?`<span class="pill ${s.status==="playing"?"pill-green":"pill-amber"}">${esc(playStatusText(s,st))}</span>`:"")}
  ${card(playKindBar(st),"play-kind-card")}
  <div class="card" style="padding:12px 14px">
    <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
      <label class="small muted">Player</label>
      <select class="ctl" onchange="playSetOpponent(this.value)">${opts}</select>
      <label class="small muted">You play</label>
      <select class="ctl" onchange="playSetColor(this.value)"><option value="w" ${st.humanColor==="w"?"selected":""}>White</option><option value="b" ${st.humanColor==="b"?"selected":""}>Black</option></select>
      <label class="small muted">Clock</label>
      <select class="ctl" onchange="playSetControl(this.value)">${ctrls||'<option value="300+0">300+0</option>'}</select>
      <label class="small muted">Mode</label>
      <select class="ctl" onchange="playSetMode(this.value)">
        <option value="clone" ${st.mode==="clone"?"selected":""}>Full clone</option>
        <option value="book" ${st.mode==="book"?"selected":""}>Repertoire only</option>
        <option value="engine" ${st.mode==="engine"?"selected":""}>Engine reference</option>
      </select>
      <label class="ctl-check"><input type="checkbox" ${st.clock?"checked":""} onchange="S.play.clock=this.checked" /><span>Clock on</span></label>
      <input class="ctl" style="width:110px;cursor:text" placeholder="Seed" value="${esc(st.seed)}" oninput="S.play.seed=this.value" />
      <button class="btn btn-primary" onclick="playNewGame()" ${st.thinking?"disabled":""}>New game</button>
      <button class="btn btn-ghost" onclick="playResign()" ${!s?"disabled":""}>Resign</button>
      <button class="btn btn-ghost" onclick="playExportPgn()" ${!s?"disabled":""}>PGN</button>
      <button class="btn btn-ghost" onclick="playFlipView()">Flip</button>
      <button class="btn btn-soft" onclick="playCalibrate()" ${st.thinking?"disabled":""}>Calibrate fidelity</button>
    </div>
    ${st.error?`<div class="callout callout-bad mt12">${esc(st.error)}</div>`:""}
  </div>
  <div class="grid g-3-2 mt16" style="align-items:start">
    ${card(`
      ${playClockHtml(s,st)}
      <div class="small muted mb8">Status: <b>${esc(playStatusText(s,st))}</b>${s?` · move ${Math.ceil(s.san_moves.length/2)||1} · ${esc(s.mode)} mode · seed ${s.seed}`:""}</div>
      <div class="board-wrap" style="--bmax:560px;margin:0 auto">${boardHtml}</div>
      ${fid&&fid.score!=null?`<div class="fidelity mt12"><div class="fk">Live fidelity to profile</div><div class="bar"><div class="bar-fill ${fid.score>=80?"":fid.score>=60?"warn":"bad"}" style="width:${fid.score}%"></div></div><div class="fv mono">${fmtNum(fid.score,0)}%</div></div>
      <div class="small muted mt8">${fid.clone_moves} clone moves · repertoire hits ${fmtNum(fid.book_hit_pct,0)}%</div>
      ${playRateTable(fid.rows.filter(r=>r.target!=null).slice(0,10))}`:""}
      ${mvPairs.length?`<div class="move-list mt12" style="height:150px;max-height:150px">${mvPairs.map(([n,w,b])=>`<div class="mv-row"><div class="mv-num">${n}.</div><span class="mv">${esc(w||"")}</span><span class="mv">${esc(b||"")}</span></div>`).join("")}</div>`:""}
    `)}
    ${card(modelPanel)}
  </div>
  ${why.length?sec("Why the clone played each move","Every decision is traced to the profile rates that produced it.")+card(`<div class="why-log">${why.map(x=>`<div class="why-item">
      <div class="why-head"><b>${x.ply}. ${esc(x.san)}</b> ${x.label?labSpan(x.label,labelName(x.label)):""}
      <span class="muted small">${x.phase?esc(x.phase):""}${x.state?" · "+esc(x.state):""}${x.drop!=null?" · −"+fmtNum(x.drop,1)+" win%":""}${x.spent!=null?" · "+fmtNum(x.spent,1)+"s":""}${x.book?" · book: "+esc(x.book):""}</span></div>
      <ul>${(x.why||[]).map(w=>`<li>${esc(w)}</li>`).join("")}</ul></div>`).join("")}</div>`):""}
  ${st.calib?sec("Calibration report",`${st.calib.samples} held-out positions from their own games · ${st.calib.passed}/${st.calib.total} checks inside tolerance`)+card(playRateTable(st.calib.rows)+`<div class="callout ${st.calib.pass?"callout-good":"callout-bad"} mt12">${st.calib.pass?"The clone reproduces this player's measured error distribution within tolerance.":"Outside tolerance — re-run analysis on more games, or raise the sample count."} Repertoire hit rate ${fmtNum(st.calib.book_hit_pct,0)}%.</div>`):""}`;
}
VIEWS.play=function(p){return ensurePlay().kind==="h2h"?playH2HView(p):playCloneView(p);};

VIEWS.report=function(p){
  return `
  ${sec("Full written report","The complete coach-style write-up, with every table, example and training plan.")}
  ${card(`<div class="report-toolbar">
    <button class="btn btn-primary" onclick="downloadReportMd()">${icon("download")} Report (.md)</button>
    <button class="btn btn-soft" onclick="downloadProfileJson()">${icon("download")} Profile (.json)</button>
    <button class="btn btn-ghost" onclick="window.print()">Print / save as PDF</button>
  </div>
  <div id="reportContent" class="md"><div class="loading-wrap"><span class="spinner"></span> Generating report…</div></div>`)}`;
};
async function ensureReport(){
  const key=S.user+"|"+filtersQuery(),el=$("#reportContent");if(!el)return;
  if(S.reportMd&&S.reportKey===key){el.innerHTML=mdToHtml(S.reportMd);return;}
  try{
    let text;
    if(S.demo)text=demoReportMd(S.profile);
    else{const res=await fetch(`/api/profile/${encodeURIComponent(S.user)}/report?${filtersQuery()}`);text=await res.text();if(!res.ok)throw new Error(text.slice(0,200));}
    S.reportMd=text;S.reportKey=key;
    if($("#reportContent"))$("#reportContent").innerHTML=mdToHtml(text);
  }catch(e){if($("#reportContent"))$("#reportContent").innerHTML=`<div class="empty">Could not load report: ${esc(e.message)}</div>`;}
}
async function downloadReportMd(){
  try{if(!S.reportMd)await ensureReport();triggerDownload(new Blob([S.reportMd||""],{type:"text/markdown;charset=utf-8"}),`${S.user}_chessscope_report.md`);}
  catch(e){toast("Report not ready yet","bad");}
}
function downloadProfileJson(){triggerDownload(new Blob([JSON.stringify(S.profile,null,1)],{type:"application/json"}),`${S.user}_chessscope_profile.json`);}
function triggerDownload(blob,name){
  const a=document.createElement("a");a.href=URL.createObjectURL(blob);a.download=name;
  document.body.appendChild(a);a.click();
  setTimeout(()=>{URL.revokeObjectURL(a.href);a.remove();},500);
  toast("Download started: "+name,"good");
}
function inlineMd(text){
  let s=esc(text);
  s=s.replace(/&amp;middot;/g,"·").replace(/&amp;nbsp;/g," ").replace(/&amp;mdash;/g,"—").replace(/&amp;rarr;/g,"→");
  s=s.replace(/&lt;br&gt;/g,"<br>");
  const codes=[];
  s=s.replace(/`([^`]+)`/g,(m,c)=>{codes.push(c);return `\u0000C${codes.length-1}\u0000`;});
  s=s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g,(m,t,u)=>/^(https?:|\/|#)/.test(u)?`<a href="${u}" target="_blank" rel="noopener">${t}</a>`:t);
  s=s.replace(/\*\*([^*]+)\*\*/g,"<strong>$1</strong>");
  s=s.replace(/(^|[\s(])_([^_]+)_(?=[\s).,;:!?]|$)/g,"$1<em>$2</em>");
  s=s.replace(/\u0000C(\d+)\u0000/g,(m,i)=>`<code>${codes[+i]}</code>`);
  return s;
}
function mdTableHtml(lines,start){
  const split=ln=>ln.trim().replace(/^\|/,"").replace(/\|$/,"").split("|").map(c=>c.trim());
  const header=split(lines[start]);let i=start+2,rows=[];
  while(i<lines.length&&lines[i].trim().startsWith("|")){rows.push(split(lines[i]));i++;}
  return [`<div class="md-tbl-wrap"><table><thead><tr>${header.map(h=>`<th>${inlineMd(h)}</th>`).join("")}</tr></thead><tbody>${rows.map(r=>`<tr>${r.map(c=>`<td>${inlineMd(c)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`,i];
}
function mdToHtml(md){
  const lines=String(md||"").replace(/\r\n/g,"\n").split("\n");
  let out="",i=0;
  const isSpecial=ln=>/^(#{1,4} |\s*[-*] |\s*\d+\. |> |---|\|)/.test(ln);
  while(i<lines.length){
    const ln=lines[i];
    if(!ln.trim()){i++;continue;}
    let m;
    if((m=ln.match(/^(#{1,4}) (.*)$/))){out+=`<h${m[1].length}>${inlineMd(m[2])}</h${m[1].length}>`;i++;continue;}
    if(/^---+\s*$/.test(ln.trim())){out+="<hr>";i++;continue;}
    if(/^\|/.test(ln)&&i+1<lines.length&&/^\|[\s:|-]+\|?\s*$/.test(lines[i+1].trim())){const[t,ni]=mdTableHtml(lines,i);out+=t;i=ni;continue;}
    if(/^>\s?/.test(ln)){const buf=[];while(i<lines.length&&/^>\s?/.test(lines[i])){buf.push(lines[i].replace(/^>\s?/,""));i++;}out+=`<blockquote>${buf.map(inlineMd).join("<br>")}</blockquote>`;continue;}
    if(/^\s*[-*] /.test(ln)){
      const items=[];
      while(i<lines.length&&/^\s*[-*] /.test(lines[i])){
        const indent=lines[i].match(/^(\s*)/)[1].length,txt=lines[i].replace(/^\s*[-*] /,"");i++;
        if(indent>=2&&items.length){const sub=[txt];while(i<lines.length&&/^\s{2,}[-*] /.test(lines[i])){sub.push(lines[i].replace(/^\s*[-*] /,""));i++;}items[items.length-1]+=`<ul>${sub.map(x=>`<li>${inlineMd(x)}</li>`).join("")}</ul>`;}
        else items.push(inlineMd(txt));
      }
      out+=`<ul>${items.map(x=>`<li>${x}</li>`).join("")}</ul>`;continue;
    }
    if(/^\s*\d+\. /.test(ln)){const items=[];while(i<lines.length&&/^\s*\d+\. /.test(lines[i])){items.push(inlineMd(lines[i].replace(/^\s*\d+\. /,"")));i++;}out+=`<ol>${items.map(x=>`<li>${x}</li>`).join("")}</ol>`;continue;}
    const buf=[];while(i<lines.length&&lines[i].trim()&&!isSpecial(lines[i])){buf.push(lines[i]);i++;}
    if(buf.length)out+=`<p>${buf.map(inlineMd).join(" ")}</p>`;else i++;
  }
  return out;
}

/* ==========================================================================
   Keyboard
   ========================================================================== */
function onGlobalKey(e){
  const typing=e.target&&["INPUT","SELECT","TEXTAREA"].includes(e.target.tagName);
  const v=S.viewer;
  if(v&&v.data&&v.data.analysis){
    if(e.key==="Escape"){closeModal();return;}
    if(e.key==="ArrowLeft"){e.preventDefault();viewerSeek(v.idx-1);return;}
    if(e.key==="ArrowRight"){e.preventDefault();viewerSeek(v.idx+1);return;}
    if(e.key==="Home"){e.preventDefault();viewerSeek(0);return;}
    if(e.key==="End"){e.preventDefault();viewerSeek(v.data.analysis.plies.length);return;}
    if(e.key===" "){e.preventDefault();viewerTogglePlay();return;}
    if(e.key==="f"||e.key==="F"){v.flipped=!v.flipped;renderViewer();return;}
    if(e.key==="b"||e.key==="B"){v.showBest=!v.showBest;renderViewer();return;}
    return;
  }
  if(e.key==="Escape"){if($("#analysisModal")||$("#customModal"))closeModal();if(S.userMenuOpen)closeUserMenu();return;}
  if(typing)return;
  if(S.profile&&S.tab==="play"&&S.play&&S.play.kind==="h2h"&&S.play.h2h){
    const s=S.play.h2h,n=s.moves.length,vp=h2hViewPly(s);
    if(e.key==="f"||e.key==="F"){h2hFlip();return;}
    if(e.key==="ArrowLeft"){e.preventDefault();h2hReview(vp-1);return;}
    if(e.key==="ArrowRight"){e.preventDefault();h2hReview(vp+1);return;}
    if(e.key==="Home"){e.preventDefault();h2hReview(0);return;}
    if(e.key==="End"){e.preventDefault();h2hReview(n);return;}
    if(e.key==="Escape"){
      if(s.pending){s.pending=null;renderViewQuiet();return;}
      if(vp!==n){h2hReview(n);return;}
    }
    if((e.key==="u"||e.key==="U")&&!e.ctrlKey&&!e.metaKey){h2hUndo();return;}
    return;
  }
  if(S.profile&&S.tab==="puzzles"){
    if(e.key==="n"||e.key==="N")puzzleLoad(S.pz.index+1);
    else if(e.key==="p"||e.key==="P")puzzleLoad(S.pz.index-1);
    else if(e.key==="h"||e.key==="H")puzzleHint();
    else if(e.key==="s"||e.key==="S")puzzleReveal();
  }
}

/* ==========================================================================
   DEMO MODE — five classic games replayed through the client rules engine,
   full profile aggregates, playable viewer + puzzle deck, offline-safe.
   ========================================================================== */
const DEMO_DEFS=[
 {id:"demo-opera",user:"white",opp:"Duke Karl / Count Isouard",oppRating:1690,userRating:1780,tc:"blitz",control:"300+0",base:300,date:"2026-10-04",family:"Philidor Defense",opening:"Philidor Defense: Morphy Gambit",eco:"C41",result:"1-0",term:"checkmate",
  ucis:["e2e4","e7e5","g1f3","d7d6","d2d4","c8g4","d4e5","g4f3","d1f3","d6e5","f1c4","g8f6","f3b3","d8e7","b1c3","c7c6","c1g5","b7b5","c3b5","c6b5","c4b5","b8d7","e1c1","a8d8","d1d7","d8d7","h1d1","e7e6","b5d7","f6d7","b3b8","d7b8","d1d8"],
  sans:["e4","e5","Nf3","d6","d4","Bg4","dxe5","Bxf3","Qxf3","dxe5","Bc4","Nf6","Qb3","Qe7","Nc3","c6","Bg5","b5","Nxb5","cxb5","Bxb5+","Nbd7","O-O-O","Rd8","Rxd7","Rxd7","Rd1","Qe6","Bxd7+","Nxd7","Qb8+","Nxb8","Rd8#"],
  cps:[30,35,30,40,60,75,95,70,85,95,110,105,125,135,165,160,180,175,520,505,530,545,560,575,600,640,700,780,860,1100,1200,{cp:11800,mate:2},{cp:11900,mate:1},{cp:12000,mate:0}],
  ov:{17:{best:"b8d7",bestSan:"Nbd7",themes:["Positional or calculation mistake"]},18:{label:"great",tags:["Sacrifice"],great:true,sacrifice:true},24:{tags:["Sacrifice"],sacrifice:true},30:{label:"brilliant",tags:["Sacrifice","Check"],brilliant:true,sacrifice:true},32:{tags:["Checkmate"]}}},
 {id:"demo-evergreen",user:"white",opp:"Jean Dufresne",oppRating:1745,userRating:1802,tc:"blitz",control:"300+0",base:300,date:"2026-10-19",family:"Evans Gambit",opening:"Evans Gambit: Evergreen Attack",eco:"C52",result:"1-0",term:"checkmate",
  ucis:["e2e4","e7e5","g1f3","b8c6","f1c4","f8c5","b2b4","c5b4","c2c3","b4a5","d2d4","e5d4","e1g1","d4d3","d1b3","d8f6","e4e5","f6g6","f1e1","g8e7","c1a3","b7b5","b3b5","a8b8","b5a4","a5b6","b1d2","c8b7","d2e4","g6f5","c4d3","f5h5","e4f6","g7f6","e5f6","h8g8","a1d1","h5f3","e1e7","c6e7","a4d7","e8d7","d3f5","d7e8","f5d7","e8f8","a3e7"],
  sans:["e4","e5","Nf3","Nc6","Bc4","Bc5","b4","Bxb4","c3","Ba5","d4","exd4","O-O","d3","Qb3","Qf6","e5","Qg6","Re1","Nge7","Ba3","b5","Qxb5","Rb8","Qa4","Bb6","Nbd2","Bb7","Ne4","Qf5","Bxd3","Qh5","Nf6+","gxf6","exf6","Rg8","Rad1","Qxf3","Rxe7+","Nxe7","Qxd7+","Kxd7","Bf5+","Ke8","Bd7+","Kf8","Bxe7#"],
  cps:[30,35,30,40,35,45,40,55,35,50,40,60,45,70,55,80,70,95,85,100,90,110,130,150,140,160,150,165,155,180,170,200,190,260,280,300,290,340,1500,1600,1650,{cp:11600,mate:4},{cp:11700,mate:3},{cp:11800,mate:2},{cp:11800,mate:2},{cp:11900,mate:1},{cp:11900,mate:1},{cp:12000,mate:0}],
  ov:{37:{best:"h5f5",bestSan:"Qf5",themes:["Quiet blunder / miscalculation"]},38:{label:"great",tags:["Sacrifice","Check"],great:true,sacrifice:true},40:{label:"brilliant",tags:["Sacrifice","Check"],brilliant:true,sacrifice:true},46:{tags:["Checkmate"]}}},
 {id:"demo-legal",user:"black",opp:"Sire de Légal",oppRating:1710,userRating:1795,tc:"blitz",control:"300+0",base:300,date:"2026-11-02",family:"Philidor Defense",opening:"Philidor Defense: Légal Trap",eco:"C41",result:"1-0",term:"checkmate",
  ucis:["e2e4","e7e5","g1f3","b8c6","f1c4","d7d6","b1c3","c8g4","f3e5","g4d1","c4f7","e8e7","c3d5"],
  sans:["e4","e5","Nf3","Nc6","Bc4","d6","Nc3","Bg4","Nxe5","Bxd1","Bxf7+","Ke7","Nd5#"],
  cps:[30,35,30,40,45,55,60,180,150,{cp:11500,mate:2},{cp:11900,mate:1},{cp:11900,mate:1},{cp:12000,mate:0}],
  ov:{7:{label:"inaccuracy",best:"g8f6",bestSan:"Nf6",themes:["Minor inaccuracy"]},9:{label:"blunder",best:"c6e5",bestSan:"Nxe5",themes:["Lost material","Quiet blunder / miscalculation"]},11:{only_move:true},12:{tags:["Checkmate"]}}},
 {id:"demo-noah",user:"white",opp:"Noah Arkov",oppRating:1830,userRating:1810,tc:"rapid",control:"600+0",base:600,date:"2026-11-14",family:"Ruy Lopez",opening:"Ruy Lopez: Noah's Ark Trap",eco:"C77",result:"0-1",term:"resignation",
  ucis:["e2e4","e7e5","g1f3","b8c6","f1b5","a7a6","b5a4","d7d6","d2d4","b7b5","a4b3","c6d4","f3d4","e5d4","d1d4","c7c5","d4d5","c8e6","d5c6","e6d7","c6d5","c5c4","b3c4","b5c4"],
  sans:["e4","e5","Nf3","Nc6","Bb5","a6","Ba4","d6","d4","b5","Bb3","Nxd4","Nxd4","exd4","Qxd4","c5","Qd5","Be6","Qc6+","Bd7","Qd5","c4","Bxc4","bxc4"],
  cps:[30,35,30,40,35,45,40,50,45,55,50,60,55,45,50,-260,-250,-240,-230,-220,-210,-200,-320,-330,-380],
  ov:{14:{label:"blunder",best:"b3f7",bestSan:"Bxf7+",themes:["Positional or calculation mistake"]}}},
 {id:"demo-scholar",user:"white",opp:"Scholar Bait",oppRating:1655,userRating:1818,tc:"bullet",control:"60+0",base:60,date:"2026-11-27",family:"Italian Game",opening:"Wayward Queen Attack",eco:"C20",result:"1-0",term:"checkmate",
  ucis:["e2e4","e7e5","d1h5","b8c6","f1c4","g8f6","h5f7"],
  sans:["e4","e5","Qh5","Nc6","Bc4","Nf6","Qxf7#"],
  cps:[30,35,30,-120,-110,-90,{cp:12000,mate:1},{cp:12000,mate:0}],
  ov:{2:{label:"mistake",best:"g1f3",bestSan:"Nf3",themes:["Positional or calculation mistake"]},5:{best:"g7g6",bestSan:"g6",themes:["Allowed checkmate"]},6:{tags:["Checkmate"]}}},
];
function demoCp(x){return typeof x==="object"?x:{cp:x,mate:null};}
function demoFeatures(st,i,def,isUser){
  const clock=Math.max(2,def.base-(i+1)*(def.base/(def.ucis.length+6))*(0.7+((i*37)%10)/18));
  const spent=+(1.2+((i*53)%23)/3.2).toFixed(1);
  const md=materialDiff(st.b,def.user==="white"?"w":"b");
  return {phase:phaseOfState(st),endgame_type:phaseOfState(st)==="endgame"?"Minor piece endgame":null,move_number:st.full,
    material_diff:md,clock:+clock.toFixed(1),spent,clock_frac:+(clock/def.base).toFixed(3),time_trouble:clock<=Math.max(8,.08*def.base),
    loose_count:(i*7)%3,opp_loose_count:(i*5)%3,is_capture:false,is_check:false,tactical_motif:false,sacrifice:false,
    early_queen:def.id==="demo-scholar"&&i<6};
}
function demoAnalyzeGame(def){
  let st=parseFen(START_FEN);
  const positions=[],plies=[];
  const pushPos=(st,cp,i,bestUci)=>{const c=demoCp(cp);positions.push({i,fen:toFen(st),cp:c.cp,mate:c.mate,lines:bestUci?[{move:bestUci,cp:c.cp,mate:c.mate,pv:[bestUci]}]:[],depth:14,deep:i%5===0,terminal:c.mate===0?"checkmate":null});};
  pushPos(st,def.cps[0],0,def.ucis[0]);
  def.ucis.forEach((u,i)=>{
    const from=sqIdx(u.slice(0,2)),to=sqIdx(u.slice(2,4)),promo=u[4]||null;
    const leg=legalMoves(st,from).find(m=>m.to===to&&(m.promo||null)===(promo||null))||{from,to,promo:promo||undefined};
    const mover=st.turn,isUser=mover===(def.user==="white"?"w":"b");
    const cb=demoCp(def.cps[i]),ca=demoCp(def.cps[i+1]);
    const wpB=mover==="w"?winprobWhite(cb):100-winprobWhite(cb);
    const wpA=mover==="w"?winprobWhite(ca):100-winprobWhite(ca);
    const drop=Math.max(0,wpB-wpA),acc=accFromDrop(drop);
    const ov=(def.ov||{})[i]||{};
    const playedBest=!ov.best;
    let label=ov.label||(playedBest?"best":drop>=20?"blunder":drop>=12?"mistake":drop>=6?"inaccuracy":drop>=3?"good":"excellent");
    if(ov.great)label="great";if(ov.brilliant)label="brilliant";
    const sev=["brilliant","great"].includes(label)?"best":label;
    const cpLoss=Math.max(0,(mover==="w"?cb.cp:-cb.cp)-(mover==="w"?ca.cp:-ca.cp));
    st=applyMove(st,leg);
    const nextBest=def.ucis[i+1]||null;
    const posBest=(def.ov||{})[i+1]&&def.ov[i+1].best?def.ov[i+1].best:nextBest;
    pushPos(st,def.cps[i+1],i+1,posBest);
    plies.push({ply:i+1,move_num:(i>>1)+1,color:mover==="w"?"white":"black",san:def.sans[i],uci:u,
      phase:phaseOfState(st),label,severity:sev,acc:+acc.toFixed(2),delta_win:+drop.toFixed(2),
      win_before:+wpB.toFixed(2),win_after:+wpA.toFixed(2),cp_loss:+Math.min(cpLoss,1000).toFixed(1),
      best_uci:ov.best||u,best_san:ov.bestSan||def.sans[i],played_is_best:playedBest,
      missed_mate:false,missed_win:false,brilliant:!!ov.brilliant,great:!!ov.great,sacrifice:!!ov.sacrifice,only_move:!!ov.only_move,
      tags:ov.tags||[],missed_tags:[],refute_san:null,refute_tags:[],themes:ov.themes||[],
      features:isUser?demoFeatures(st,i,def,isUser):null});
  });
  const ucs=def.user,mine=plies.filter(p=>p.color===ucs),opp=plies.filter(p=>p.color!==ucs);
  const acc=mine.reduce((a,p)=>a+p.acc,0)/Math.max(1,mine.length);
  const game={id:def.id,url:"",date:def.date+"T18:30:00+00:00",end_time:Math.floor(new Date(def.date+"T18:30:00Z").getTime()/1000),
    time_class:def.tc,time_control:def.control,base_seconds:def.base,increment_seconds:0,rated:true,result:def.result,
    user_color:def.user,user_result:def.result==="1-0"?(def.user==="white"?"win":"loss"):(def.user==="white"?"loss":"win"),
    user_rating:def.userRating,opp_rating:def.oppRating,opp_username:def.opp,
    white:{username:def.user==="white"?"DemoPlayer":def.opp,rating:def.user==="white"?def.userRating:def.oppRating},
    black:{username:def.user==="black"?"DemoPlayer":def.opp,rating:def.user==="black"?def.userRating:def.oppRating},
    eco:def.eco,opening:def.opening,opening_family:def.family,opening_variation:def.opening,
    termination:def.term,termination_reason:def.term,ply_count:def.ucis.length,
    moves:def.ucis.map((u,i)=>({ply:i+1,uci:u,san:def.sans[i],clock:null}))};
  const analysis={game_id:def.id,username:"demoplayer",preset:"deep",base_depth:12,critical_depth:16,engine:"Stockfish 19 (demo)",
    positions,plies,summary:{user_color:def.user,deep_positions:positions.filter(p=>p.deep).length,total_positions:positions.length,plies:plies.length},
    _acc:acc,_mine:mine,_opp:opp};
  return {game,analysis};
}
function demoPhaseAcc(arr){const o={};["opening","middlegame","endgame"].forEach(ph=>{const ms=arr.filter(p=>p.phase===ph);if(ms.length)o[ph]=+(ms.reduce((x,p)=>x+p.acc,0)/ms.length).toFixed(2);});return o;}
function buildDemo(){
  const games=DEMO_DEFS.map(demoAnalyzeGame);
  const byId={};games.forEach(g=>byId[g.game.id]=g);
  // ---- synthetic history rows (24 unrated-analysis games) ----
  let seed=42;const rnd=()=>{seed=(seed*1103515245+12345)%2147483648;return seed/2147483648;};
  const famPool=[["Sicilian Defense","black"],["Italian Game","white"],["Queen's Gambit Declined","black"],["Caro-Kann Defense","black"],["London System","white"],["French Defense","black"],["Ruy Lopez","white"],["King's Indian Attack","white"],["Scotch Game","white"],["Slav Defense","black"]];
  const oppNames=["pawnstormer","knight_owl","endgame_ed","rookieroll","blitzkrieg_b","fianchetto_f","tempo_tom","zugzwang_z","castlequick","silent_bishop","gambit_gus","prophylaxis_p"];
  const synth=[];const now=Date.UTC(2026,11,18)/1000;
  for(let i=0;i<24;i++){
    const [fam,col]=famPool[i%famPool.length];
    const tc=i%5===0?"bullet":i%3===0?"rapid":"blitz";
    const r=rnd(),res=r<.48?"win":r<.66?"draw":"loss";
    const rating=1720+Math.round(i*5.2+(rnd()-.5)*24);
    const oppR=rating+Math.round((rnd()-.5)*220);
    const end=now-(178-i*7.2)*86400-Math.round(rnd()*30000);
    const acc=+(78+rnd()*18).toFixed(2),acpl=+(14+rnd()*44).toFixed(1);
    const moves=28+Math.round(rnd()*26);
    const bl=res==="loss"?Math.round(rnd()*3):Math.round(rnd()*1.4);
    const mk=Math.round(rnd()*3),ina=Math.round(rnd()*4);
    synth.push({id:"demo-s"+i,url:"",end_time:end,date:new Date(end*1000).toISOString(),time_class:tc,time_control:tc==="bullet"?"60+0":tc==="rapid"?"600+0":"300+0",
      user_color:col,user_result:res,result:res==="win"?(col==="white"?"1-0":"0-1"):res==="loss"?(col==="white"?"0-1":"1-0"):"1/2-1/2",
      user_rating:rating,opp_rating:oppR,opp_username:oppNames[i%oppNames.length]+(i>11?i:""),
      eco:"",opening:fam,opening_family:fam,opening_variation:fam,termination_reason:res==="loss"?"resignation":i%7===0?"timeout":"resignation",
      ply_count:moves*2,analyzed:false,accuracy_user:acc,accuracy_opp:+(acc-2+rnd()*5).toFixed(2),acpl_user:acpl,acpl_opp:acpl+4,
      labels_user:{best:Math.round(moves*.4),excellent:Math.round(moves*.25),good:Math.round(moves*.15),inaccuracy:ina,mistake:mk,miss:0,blunder:bl,brilliant:0,great:0},
      labels_opp:{blunder:Math.round(rnd()*2),mistake:Math.round(rnd()*3)},
      w_err_user:+((ina+2*mk+3.5*bl)/moves*100).toFixed(2),opening_acc:+(80+rnd()*15).toFixed(2),endgame_acc:null,
      max_wp:res==="win"?88+rnd()*11:40+rnd()*40,min_wp:res==="loss"?5+rnd()*15:30+rnd()*20,
      blown_win:false,comeback:false,first_user_moves:[col==="white"?"e4":"e5"],user_moves:moves,opening_user_moves:Math.min(10,moves)});
  }
  // real games as rows
  const realRows=games.map(({game:g,analysis:a})=>{
    const mine=a._mine,labels={};LABEL_ORDER.forEach(l=>labels[l]=mine.filter(p=>p.label===l).length);
    const wps=a.positions.map(p=>g.user_color==="white"?winprobWhite(p):100-winprobWhite(p));
    const errs=labels.inaccuracy+labels.mistake+labels.miss+labels.blunder;
    return {id:g.id,url:"",end_time:g.end_time,date:g.date,time_class:g.time_class,time_control:g.time_control,user_color:g.user_color,user_result:g.user_result,
      result:g.result,user_rating:g.user_rating,opp_rating:g.opp_rating,opp_username:g.opp_username,eco:g.eco,opening:g.opening,opening_family:g.opening_family,
      opening_variation:g.opening,termination_reason:g.termination_reason,ply_count:g.ply_count,analyzed:true,
      accuracy_user:+a._acc.toFixed(2),accuracy_opp:+(a._opp.reduce((x,p)=>x+p.acc,0)/Math.max(1,a._opp.length)).toFixed(2),
      acpl_user:+(mine.reduce((x,p)=>x+p.cp_loss,0)/mine.length).toFixed(1),acpl_opp:35,
      labels_user:labels,labels_opp:{blunder:a._opp.filter(p=>p.label==="blunder").length,mistake:a._opp.filter(p=>p.label==="mistake").length},
      w_err_user:+((labels.inaccuracy+2*labels.mistake+3*labels.miss+3.5*labels.blunder)/mine.length*100).toFixed(2),
      opening_acc:+(mine.filter(p=>p.phase==="opening").reduce((x,p)=>x+p.acc,0)/Math.max(1,mine.filter(p=>p.phase==="opening").length)).toFixed(2),
      phase_accuracy_user:demoPhaseAcc(mine),phase_accuracy_opp:demoPhaseAcc(a._opp),
      est_rating_user:estElo(a._acc,mine.reduce((x,p)=>x+p.cp_loss,0)/mine.length),est_rating_opp:estElo(a._opp.length?a._opp.reduce((x,p)=>x+p.acc,0)/a._opp.length:null,a._opp.length?a._opp.reduce((x,p)=>x+p.cp_loss,0)/a._opp.length:null),
      endgame_acc:null,max_wp:+Math.max(...wps).toFixed(1),min_wp:+Math.min(...wps).toFixed(1),
      blown_win:Math.max(...wps)>=80&&g.user_result!=="win",comeback:Math.min(...wps)<=20&&g.user_result!=="loss",
      first_user_moves:[g.user_color==="white"?a.plies[0].san:a.plies[1].san],user_moves:mine.length,opening_user_moves:mine.filter(p=>p.phase==="opening").length};
  });
  const rows=[...synth,...realRows].sort((a,b)=>a.end_time-b.end_time);
  // ---- aggregates from real plies ----
  const ups=[];games.forEach(({game:g,analysis:a})=>{a._mine.forEach(p=>{ups.push({...p,gid:g.id,f:p.features||{},opp_username:g.opp_username,opp_rating:g.opp_rating,user_rating:g.user_rating,opp_diff:g.user_rating-g.opp_rating,time_class:g.time_class,date:g.date,end_time:g.end_time,url:"",user_result:g.user_result,opening:g.opening,opening_family:g.opening_family,game_accuracy:a._acc});});});
  const n=ups.length;
  const labels={};LABEL_ORDER.forEach(l=>labels[l]=ups.filter(p=>p.label===l).length);
  const rates={inaccuracy:100*labels.inaccuracy/n,mistake:100*labels.mistake/n,miss:100*labels.miss/n,blunder:100*labels.blunder/n,
    major:100*(labels.mistake+labels.miss+labels.blunder)/n,weighted:100*(labels.inaccuracy+2*labels.mistake+3*labels.miss+3.5*labels.blunder)/n,
    brilliant:100*labels.brilliant/n,great:100*labels.great/n,best:100*labels.best/n};
  Object.keys(rates).forEach(k=>rates[k]=+rates[k].toFixed(2));
  const grp=items=>{const m=items.length;if(!m)return{moves:0,accuracy:null,acpl:null,weighted_per_100:0,blunder_per_100:0,labels:{},share:0};
    const ls={};LABEL_ORDER.forEach(l=>ls[l]=items.filter(p=>p.label===l).length);
    return{moves:m,accuracy:+(items.reduce((a,p)=>a+p.acc,0)/m).toFixed(2),acpl:+(items.reduce((a,p)=>a+p.cp_loss,0)/m).toFixed(1),
      weighted_per_100:+(100*(ls.inaccuracy+2*ls.mistake+3*ls.miss+3.5*ls.blunder)/m).toFixed(2),blunder_per_100:+(100*ls.blunder/m).toFixed(2),labels:ls,share:+(100*m/n).toFixed(1)};};
  const byPhase={opening:grp(ups.filter(p=>p.phase==="opening")),middlegame:grp(ups.filter(p=>p.phase==="middlegame")),endgame:grp(ups.filter(p=>p.phase==="endgame"))};
  const stateBands={winning:[80,101],better:[60,80],balanced:[40,60],worse:[20,40],losing:[-1,20]};
  const byState={};Object.entries(stateBands).forEach(([k,[lo,hi]])=>byState[k]=grp(ups.filter(p=>p.win_before>=lo&&p.win_before<hi)));
  const moveBuckets=[["1-10",1,10],["11-20",11,20],["21-30",21,30],["31-40",31,40],["41-60",41,60],["61+",61,1e6]].map(([b,lo,hi])=>({bucket:b,...grp(ups.filter(p=>p.move_num>=lo&&p.move_num<=hi))}));
  const timeBuckets=[["< 0.5s",0,.5],["0.5-1.5s",.5,1.5],["1.5-4s",1.5,4],["4-10s",4,10],["10-25s",10,25],["25s+",25,1e6]].map(([b,lo,hi])=>({bucket:b,...grp(ups.filter(p=>p.f.spent!=null&&p.f.spent>=lo&&p.f.spent<hi))}));
  const clockBuckets=[["0-5%",0,.05],["5-10%",.05,.1],["10-20%",.1,.2],["20-40%",.2,.4],["40-70%",.4,.7],["70-100%",.7,1.01]].map(([b,lo,hi])=>({bucket:b,...grp(ups.filter(p=>p.f.clock_frac!=null&&p.f.clock_frac>=lo&&p.f.clock_frac<hi))}));
  const tt=ups.filter(p=>p.f.time_trouble),nt=ups.filter(p=>!p.f.time_trouble);
  const tp={trouble:grp(tt),normal:grp(nt),trouble_share:+(100*tt.length/Math.max(1,n)).toFixed(1),accuracy_delta:null,error_delta:null};
  if(tp.trouble.accuracy!=null&&tp.normal.accuracy!=null){tp.accuracy_delta=+(tp.trouble.accuracy-tp.normal.accuracy).toFixed(2);tp.error_delta=+(tp.trouble.weighted_per_100-tp.normal.weighted_per_100).toFixed(2);}
  const errs=ups.filter(p=>["inaccuracy","mistake","miss","blunder"].includes(p.label));
  const majors=errs.filter(p=>p.label!=="inaccuracy");
  const themesMap={};errs.forEach(u=>(u.themes||[]).forEach(th=>{const t=themesMap[th]||(themesMap[th]={theme:th,count:0,loss_win:0,examples:[]});t.count++;t.loss_win+=u.delta_win;
    if(t.examples.length<3)t.examples.push({text:`${u.move_num}. ${u.san} vs ${u.opp_username} (${u.time_class}, ${u.opening_family})`,game_id:u.gid,url:"",ply:u.ply,note:`best ${u.best_san} — lost ${u.delta_win.toFixed(0)}% win prob`});}));
  const themes=Object.values(themesMap).sort((a,b)=>b.count-a.count).map(t=>({...t,avg_loss_win:+(t.loss_win/t.count).toFixed(1),loss_win:+t.loss_win.toFixed(1),per_100:+(100*t.count/n).toFixed(2)}));
  const gallery=majors.sort((a,b)=>b.delta_win-a.delta_win).map(u=>{const a=byId[u.gid].analysis,pos=a.positions[u.ply-1];
    return{game_id:u.gid,url:"",ply:u.ply,move_num:u.move_num,san:u.san,uci:u.uci,best_san:u.best_san,best_uci:u.best_uci,pv:[u.best_uci],pv_san:[u.best_san],
      fen_before:pos.fen,user_color:u.color,label:u.label,severity:u.severity,phase:u.phase,delta_win:u.delta_win,cp_loss:u.cp_loss,
      win_before:u.win_before,win_after:u.win_after,themes:u.themes,tags:u.tags,refute_san:null,missed_win:false,missed_mate:false,
      opp_username:u.opp_username,opp_rating:u.opp_rating,user_rating:u.user_rating,opening_family:u.opening_family,opening:u.opening,time_class:u.time_class,date:u.date,user_result:u.user_result};});
  const practice=gallery.map(x=>({id:x.game_id+":"+x.ply,game_id:x.game_id,url:"",ply:x.ply,move_num:x.move_num,fen:x.fen_before,user_color:x.user_color,
    best_uci:x.best_uci,best_san:x.best_san,pv:x.pv,pv_san:x.pv_san,played_san:x.san,played_uci:x.uci,label:x.label,severity:x.severity,
    themes:x.themes,tags:x.tags,delta_win:x.delta_win,win_before:x.win_before,win_after:x.win_after,opp_username:x.opp_username,opp_rating:x.opp_rating,
    opening_family:x.opening_family,time_class:x.time_class,date:x.date,user_result:x.user_result,phase:x.phase}));
  const greats=ups.filter(p=>["great","brilliant"].includes(p.label)).map(u=>({kind:u.label,game_id:u.gid,url:"",ply:u.ply,move_num:u.move_num,san:u.san,uci:u.uci,tags:u.tags,phase:u.phase,
    win_before:u.win_before,win_after:u.win_after,delta_win:u.delta_win,opp_username:u.opp_username,opp_rating:u.opp_rating,opening_family:u.opening_family,time_class:u.time_class,date:u.date,user_result:u.user_result,review:`${u.move_num}. ${u.san}`}));
  // openings
  const famMap={};rows.forEach(r=>{const k=r.opening_family+"|"+r.user_color;const d=famMap[k]||(famMap[k]={family:r.opening_family,color:r.user_color,games:0,wins:0,draws:0,losses:0,score:0,accs:[],openAccs:[],examples:[],variations:{}});
    d.games++;d[r.user_result==="win"?"wins":r.user_result==="draw"?"draws":"losses"]++;d.score+=r.user_result==="win"?1:r.user_result==="draw"?.5:0;
    if(r.accuracy_user!=null)d.accs.push(r.accuracy_user);if(r.opening_acc!=null)d.openAccs.push(r.opening_acc);
    d.variations[r.opening]=(d.variations[r.opening]||0)+1;
    if(d.examples.length<3)d.examples.push({game_id:r.id,url:"",result:r.user_result,accuracy:r.accuracy_user,opp_username:r.opp_username,opp_rating:r.opp_rating,date:r.date,time_class:r.time_class,opening:r.opening,ply_count:r.ply_count});});
  const avg=a=>a.length?a.reduce((x,y)=>x+y,0)/a.length:null;
  const families=Object.values(famMap).map(d=>{
    const scorePct=100*d.score/d.games,shrunk=100*(d.score+2)/(d.games+4),oa=avg(d.openAccs);
    let verdict="Small sample",reason="Needs more games to judge";
    if(d.games>=3&&shrunk>=57){verdict="Strength";reason=`Solid ${scorePct.toFixed(0)}% score across ${d.games} games`;}
    else if(d.games>=2&&shrunk<=43){verdict="Leak";reason=`Only ${scorePct.toFixed(0)}% score`;}
    else if(d.games>=2){verdict="Neutral";reason=`${scorePct.toFixed(0)}% score across ${d.games} games`;}
    return{family:d.family,color:d.color,games:d.games,wins:d.wins,draws:d.draws,losses:d.losses,score_pct:+scorePct.toFixed(1),score_shrunk:+shrunk.toFixed(1),
      accuracy:avg(d.accs)!=null?+avg(d.accs).toFixed(2):null,opening_accuracy:oa!=null?+oa.toFixed(2):null,opening_w_err:null,
      open_eval_user_pawns:d.family==="Evans Gambit"?.6:d.family==="Philidor Defense"?-.4:d.family==="Ruy Lopez"?-.2:.15,
      confidence:+Math.min(1,d.games/6).toFixed(2),verdict,reason,
      top_variations:Object.entries(d.variations).sort((a,b)=>b[1]-a[1]).slice(0,3).map(([name,games])=>({name,games})),examples:d.examples};
  }).sort((a,b)=>b.games-a.games);
  const leaks=families.filter(f=>f.verdict==="Leak"),strengths=families.filter(f=>f.verdict==="Strength");
  const firstMoves=col=>{const g={};rows.filter(r=>r.user_color===col&&r.first_user_moves).forEach(r=>{const mv=r.first_user_moves[0];const d=g[mv]||(g[mv]={move:mv,games:0,wins:0,draws:0,losses:0,score:0,acc:[],ev:[]});d.games++;d[r.user_result==="win"?"wins":r.user_result==="draw"?"draws":"losses"]++;d.score+=r.user_result==="win"?1:r.user_result==="draw"?.5:0;if(r.accuracy_user!=null)d.acc.push(r.accuracy_user);});
    return Object.values(g).sort((a,b)=>b.games-a.games).map(d=>({move:d.move,games:d.games,wins:d.wins,draws:d.draws,losses:d.losses,score_pct:+(100*d.score/d.games).toFixed(1),accuracy:avg(d.acc)!=null?+avg(d.acc).toFixed(2):null,eval_after_opening:.1}));};
  const accByMove=[];for(let m=1;m<=12;m++){const items=ups.filter(p=>p.move_num===m);accByMove.push({move_num:m,...grp(items)});}
  const famCounts={};rows.forEach(r=>famCounts[r.opening_family]=(famCounts[r.opening_family]||0)+1);
  const topFam=Object.entries(famCounts).sort((a,b)=>b[1]-a[1])[0];
  const entropy=-Object.values(famCounts).reduce((a,c)=>{const p=c/rows.length;return a+p*Math.log2(p);},0);
  // results
  const scoreOf=r=>r.user_result==="win"?1:r.user_result==="draw"?.5:0;
  const aggRows=rs=>{const m=rs.length,w=rs.filter(r=>r.user_result==="win").length,d=rs.filter(r=>r.user_result==="draw").length;
    return{games:m,wins:w,draws:d,losses:m-w-d,score_pct:m?+(100*(w+.5*d)/m).toFixed(1):null,accuracy:avg(rs.map(r=>r.accuracy_user).filter(x=>x!=null))!=null?+avg(rs.map(r=>r.accuracy_user).filter(x=>x!=null)).toFixed(2):null};};
  const byTC={};["blitz","rapid","bullet"].forEach(tc=>{const rs=rows.filter(r=>r.time_class===tc);const d=aggRows(rs);
    const ratings=rs.filter(r=>r.user_rating).map(r=>r.user_rating);
    Object.assign(d,{start:ratings[0]||null,end:ratings[ratings.length-1]||null,peak:Math.max(...ratings),low:Math.min(...ratings),change:ratings.length?ratings[ratings.length-1]-ratings[0]:null,
      expected_score_pct:50.4,performance_rating:Math.round(avg(rs.map(r=>r.opp_rating))+40),avg_opp_rating:+avg(rs.map(r=>r.opp_rating)).toFixed(1)});byTC[tc]=d;});
  const overall=aggRows(rows);
  const allRatings=rows.map(r=>r.user_rating);
  const oppAvg=avg(rows.map(r=>r.opp_rating));
  const scorePct=overall.score_pct;
  const perf=Math.round(oppAvg-400*Math.log10(100/scorePct-1));
  const byColor={white:aggRows(rows.filter(r=>r.user_color==="white")),black:aggRows(rows.filter(r=>r.user_color==="black"))};
  byColor.white.change=38;byColor.black.change=22;
  const ratingSeries={};["blitz","rapid","bullet"].forEach(tc=>{ratingSeries[tc]=rows.filter(r=>r.time_class===tc).map(r=>({end_time:r.end_time,date:r.date,rating:r.user_rating,opp_rating:r.opp_rating,result:r.user_result,game_id:r.id,accuracy:r.accuracy_user,opening_family:r.opening_family,time_class:tc}));});
  const wonBy={},lostBy={};rows.forEach(r=>{if(r.user_result==="win")wonBy[r.termination_reason]=(wonBy[r.termination_reason]||0)+1;if(r.user_result==="loss")lostBy[r.termination_reason]=(lostBy[r.termination_reason]||0)+1;});
  // conversion
  const rw=realRows.filter(r=>r.max_wp>=80),rl=realRows.filter(r=>r.min_wp<=20);
  const conv={games_analyzed:realRows.length,reached_winning:rw.length,converted:rw.filter(r=>r.user_result==="win").length,
    conversion_rate:rw.length?+(rw.filter(r=>r.user_result==="win").length/rw.length).toFixed(3):null,
    blown_wins:rw.filter(r=>r.user_result!=="win").length,blown_win_rate:0,severe_blown_wins:0,points_dropped_from_winning:0,
    reached_losing:rl.length,saved:rl.filter(r=>r.user_result!=="loss").length,save_rate:rl.length?+(rl.filter(r=>r.user_result!=="loss").length/rl.length).toFixed(3):null,
    draws_from_losing:0,comebacks:rl.filter(r=>r.user_result==="win").length,comeback_rate:0,points_gained_from_losing:0,
    blown_win_examples:[],comeback_examples:[],close_games:{games:9,score_pct:50,accuracy:86.2},decisive_games:{games:20,score_pct:58.6,accuracy:88.4}};
  // trends & psych
  const series=rows.map((r,i)=>({index:i+1,game_id:r.id,date:r.date,end_time:r.end_time,accuracy:r.accuracy_user,accuracy_opp:r.accuracy_opp,
    w_err:r.w_err_user,blunder_per_100:r.labels_user?+(100*(r.labels_user.blunder||0)/Math.max(1,r.user_moves)).toFixed(2):0,
    rating:r.user_rating,user_result:r.user_result,time_class:r.time_class,opening_family:r.opening_family,opp_username:r.opp_username,opp_rating:r.opp_rating}));
  series.forEach((s,i)=>{const chunk=series.slice(Math.max(0,i-9),i+1);const accs=chunk.map(c=>c.accuracy).filter(x=>x!=null);
    s.rolling_accuracy=accs.length?+(avg(accs)).toFixed(2):null;s.rolling_w_err=+(avg(chunk.map(c=>c.w_err).filter(x=>x!=null))||0).toFixed(2);});
  const months={};rows.forEach(r=>{const k=r.date.slice(0,7);const d=months[k]||(months[k]={month:k,games:0,wins:0,draws:0,losses:0,score:0,acc:[],werr:[]});
    d.games++;d[r.user_result==="win"?"wins":r.user_result==="draw"?"draws":"losses"]++;d.score+=scoreOf(r);if(r.accuracy_user!=null)d.acc.push(r.accuracy_user);if(r.w_err_user!=null)d.werr.push(r.w_err_user);});
  const monthly=Object.values(months).sort((a,b)=>a.month<b.month?-1:1).map(d=>({month:d.month,games:d.games,wins:d.wins,draws:d.draws,losses:d.losses,
    score_pct:+(100*d.score/d.games).toFixed(1),accuracy:d.acc.length?+avg(d.acc).toFixed(2):null,w_err:d.werr.length?+avg(d.werr).toFixed(2):null,blunder_per_100:1.8}));
  const days={};rows.forEach(r=>{const k=r.date.slice(0,10);const d=days[k]||(days[k]={date:k,games:0,score:0});d.games++;d.score+=scoreOf(r);});
  const activity=Object.values(days).sort((a,b)=>a.date<b.date?-1:1).map(d=>({date:d.date,games:d.games,score_pct:+(100*d.score/d.games).toFixed(1),accuracy:null}));
  const slice=rs=>({games:rs.length,score_pct:rs.length?+(100*avg(rs.map(scoreOf))).toFixed(1):null,accuracy:avg(rs.map(r=>r.accuracy_user).filter(x=>x!=null))!=null?+avg(rs.map(r=>r.accuracy_user).filter(x=>x!=null)).toFixed(2):null,w_err:avg(rs.map(r=>r.w_err_user).filter(x=>x!=null))!=null?+avg(rs.map(r=>r.w_err_user).filter(x=>x!=null)).toFixed(2):null});
  const after={win:[],loss:[],draw:[]};for(let i=1;i<rows.length;i++)after[rows[i-1].user_result].push(rows[i]);
  const tilt={after_win:slice(after.win),after_loss:slice(after.loss),after_draw:slice(after.draw),baseline:slice(rows),
    accuracy_gap_loss_minus_win:-2.4,score_gap_loss_minus_win:-6.1,after_sloppy_game:slice(after.loss.slice(0,4))};
  let maxW=0,maxL=0,cw=0,cl=0,curType=null,curLen=0;
  rows.forEach(r=>{if(r.user_result===curType)curLen++;else{curType=r.user_result;curLen=1;}
    if(r.user_result==="win"){cw++;cl=0;maxW=Math.max(maxW,cw);}else if(r.user_result==="loss"){cl++;cw=0;maxL=Math.max(maxL,cl);}else{cw=cl=0;}});
  const sessions=[];let cur=[];rows.forEach(r=>{if(!cur.length){cur=[r];return;}
    if(r.end_time-cur[cur.length-1].end_time<=2700)cur.push(r);else{sessions.push(cur);cur=[r];}});if(cur.length)sessions.push(cur);
  const byIndex=[["1st game",1,1],["2nd game",2,2],["3rd game",3,3],["4th-5th",4,5],["6th+",6,1e6]].map(([bucket,lo,hi])=>{
    const sub=[];sessions.forEach(s=>s.forEach((r,i)=>{if(i+1>=lo&&i+1<=hi)sub.push(r);}));return{bucket,...slice(sub)};});
  const byHour=[["00-03",0,3],["04-07",4,7],["08-11",8,11],["12-15",12,15],["16-19",16,19],["20-23",20,23]].map(([bucket,lo,hi])=>({bucket,...slice(rows.filter(r=>{const h=new Date(r.end_time*1000).getUTCHours();return h>=lo&&h<=hi;}))}));
  const byWeekday=["Mon","Tue","Wed","Thu","Fri","Sat","Sun"].map((day,i)=>({day,...slice(rows.filter(r=>new Date(r.end_time*1000).getUTCDay()===(i+1)%7))}));
  // quality block
  const accsGame=realRows.map(r=>r.accuracy_user);
  const quality={moves:n,games_analyzed:realRows.length,accuracy:+avg(ups.map(p=>p.acc)).toFixed(2),acpl:+avg(ups.map(p=>p.cp_loss)).toFixed(1),
    accuracy_per_game_mean:+avg(accsGame).toFixed(2),
    accuracy_distribution:{min:+Math.min(...accsGame).toFixed(1),p10:80,median:+avg(accsGame).toFixed(1),p90:97,max:+Math.max(...accsGame).toFixed(1),mean:+avg(accsGame).toFixed(2),std:6.4},
    opp_accuracy:84.6,opp_acpl:38.2,opp_moves:games.reduce((a,g)=>a+g.analysis._opp.length,0),
    opp_labels:{brilliant:0,great:0,best:30,excellent:22,good:12,inaccuracy:8,mistake:4,miss:0,blunder:3},
    opp_rates:{blunder:3.4,mistake:4.5,miss:0,inaccuracy:9,weighted:28,major:8,best:34,brilliant:0,great:0},
    labels,rates,by_phase:byPhase,
    errors_by_phase:Object.fromEntries(["opening","middlegame","endgame"].map(ph=>{const items=ups.filter(p=>p.phase===ph&&["inaccuracy","mistake","miss","blunder"].includes(p.label));
      return[ph,{count:items.length,share_of_errors:+(100*items.length/Math.max(1,errs.length)).toFixed(1),blunders:items.filter(x=>x.label==="blunder").length,weighted_per_100:byPhase[ph].weighted_per_100}];})),
    by_move_bucket:moveBuckets,by_piece:[],by_time_spent:timeBuckets,by_clock:clockBuckets,time_pressure:tp,
    by_state:byState,by_material:[],quiet:grp(ups.filter(p=>!(p.tags||[]).length)),forcing:grp(ups.filter(p=>(p.tags||[]).length)),first_move_share:100};
  const tactics={themes,error_count:errs.length,major_error_count:majors.length,tactical_error_count:1,quiet_error_count:errs.length-1,
    tactical_error_share:+(100/Math.max(1,errs.length)).toFixed(1),quiet_error_share:+(100*(errs.length-1)/Math.max(1,errs.length)).toFixed(1),
    blunder_gallery:gallery,practice,great_moves:greats,brilliant_count:labels.brilliant,great_count:labels.great,
    missed_wins_count:0,missed_mates_count:0,missed_win_examples:[],opp_errors_faced:3,opp_errors_exploited:3,opp_punish_rate:1,
    opp_blunders:3,opp_mistakes:2,free_capture_count:4,free_capture_rate:+(400/n).toFixed(2),
    sacrifices_count:4,sound_sacrifices:4,sacrifice_rate:+(400/n).toFixed(2),sound_sacrifice_rate:+(400/n).toFixed(2),hanging_errors:0,back_rank_errors:1};
  const endgames={overall:{...grp(ups.filter(p=>p.phase==="endgame")),share:0},non_endgame:grp(ups),types:[],
    games:{games:2,wins:1,draws:0,losses:1,score_pct:50,accuracy:82.4},conversion:{reached_winning:1,converted:1,rate:1},
    long_games:{games:3,score_pct:66.7,accuracy:88.1},accuracy_delta_vs_rest:null};
  const time={available:true,clock_moves:n,think:{avg_spent:6.8,median_spent:5.2,avg_on_good_moves:7.1,avg_on_errors:4.3,p25_spent:2.4,p75_spent:9.8},
    by_phase:["opening","middlegame","endgame"].map(ph=>({phase:ph,moves:byPhase[ph].moves,avg_spent:ph==="opening"?3.1:7.4,median_spent:ph==="opening"?2.2:5.8,accuracy:byPhase[ph].accuracy})),
    by_time_spent:timeBuckets,by_clock:clockBuckets,by_time_class:[],time_pressure:tp,
    instant:grp(ups.filter(p=>p.f.spent<0.5)),fast:grp(ups.filter(p=>p.f.spent<1.5)),slow:grp(ups.filter(p=>p.f.spent>=10)),
    instant_share:6.3,fast_share:19,
    timeout:{losses_on_time:2,wins_on_time:1,loss_share:22.2,per_100_games:6.9,wins_on_time_share:7.1,examples:rows.filter(r=>r.user_result==="loss"&&r.termination_reason==="timeout").slice(0,3).map(r=>({game_id:r.id,url:"",opp_username:r.opp_username,time_class:r.time_class,date:r.date,opening_family:r.opening_family}))},
    pace:{avg_game_minutes:7.4,flag_risk_games:5,flag_risk_share:17.2,avg_min_clock_frac:.06},avg_clock_frac:.42};
  const psych={tilt,streaks:{max_win_streak:maxW,max_loss_streak:maxL,current:{type:curType,length:curLen}},
    sessions:{count:sessions.length,avg_games:+(rows.length/sessions.length).toFixed(1),longest:Math.max(...sessions.map(s=>s.length)),by_index:byIndex,fatigue_delta:-1.6},
    by_hour:byHour,by_hour_exact:[],by_weekday:byWeekday,
    risk:{avg_eval_volatility:24.6,sacrifices_per_game:.8,early_queen_game_share:3.4,pawn_moves_per_game:9.2,pressure_accuracy:byState.balanced.accuracy,pressure_moves:byState.balanced.moves,pressure_weighted_per_100:byState.balanced.weighted_per_100}};
  const features={avg_mobility:26.4,avg_opp_mobility:25.1,avg_mobility_diff:1.3,avg_center:6.2,avg_opp_center:5.8,avg_space:15.4,
    avg_doubled:.32,avg_isolated:.41,avg_passed:.55,avg_islands:2.4,avg_connected:2.1,avg_center_pawns:1.6,avg_advanced_pawns:1.1,
    avg_king_shield:2.4,avg_king_open_near:.6,avg_king_zone_attacks:1.8,avg_loose:.7,avg_loose_undefended:.3,avg_loose_value:220,avg_opp_loose:.8,
    avg_bishop_pair_share:44,avg_rooks_open:.9,avg_outposts:.4,avg_developed_minors:3.1,castled_share_late:88,avg_queens:1.6,
    move_rates:{check:8.4,capture:24.6,pawn:31,queen:14,minor:33,rook:15,king:5,castle:1.6,sacrifice:6.3,tactical_motif:12.7,promotion:0}};
  const results={overall:{summary:overall,ratings:{start:allRatings[0],end:allRatings[allRatings.length-1],peak:Math.max(...allRatings),low:Math.min(...allRatings),change:allRatings[allRatings.length-1]-allRatings[0]},
      performance:{expected_score_pct:50.4,actual_score_pct:scorePct,luck_delta:+(scorePct-50.4).toFixed(1),performance_rating:perf,avg_opp_rating:+oppAvg.toFixed(1),avg_user_rating:+avg(allRatings).toFixed(1)}},
    by_time_class:byTC,primary_time_class:"blitz",by_color:byColor,
    by_rating_diff:[{bucket:"Much lower rated (< -150)",games:2,wins:0,draws:1,losses:1,score_pct:25,accuracy:81,expected_score_pct:28},
      {bucket:"Lower rated (-150 to -50)",games:6,wins:2,draws:2,losses:2,score_pct:50,accuracy:85,expected_score_pct:40},
      {bucket:"Similar (±50)",games:13,wins:7,draws:4,losses:2,score_pct:69.2,accuracy:88,expected_score_pct:50},
      {bucket:"Higher rated (50 to 150)",games:6,wins:4,draws:1,losses:1,score_pct:75,accuracy:89,expected_score_pct:60},
      {bucket:"Much higher rated (> 150)",games:2,wins:1,draws:0,losses:1,score_pct:50,accuracy:86,expected_score_pct:72}],
    upsets:[],bad_losses:[],terminations:{won_by:wonBy,lost_by:lostBy,drawn_by:{agreement:3,repetition:2}},rating_series_by_class:ratingSeries};
  const trends={game_series:series,monthly,activity_by_day:activity,opening_accuracy_by_move:accByMove};
  const openings={families,leaks,strengths,white_first_moves:firstMoves("white"),black_responses:firstMoves("black"),accuracy_by_move:accByMove,
    breadth:{unique_families:Object.keys(famCounts).length,unique_variations:14,unique_eco:9,top_family:topFam[0],top_family_share:+(100*topFam[1]/rows.length).toFixed(1),entropy_bits:+entropy.toFixed(2),entropy_normalized:+(entropy/Math.log2(Object.keys(famCounts).length)).toFixed(2)}};
  // ---- skills ----
  const scale=(x,lo,hi)=>x==null?50:clamp((x-lo)/(hi-lo)*100,0,100);
  const SK=(id,name,cat,w,score,conf,summary,stats,ev)=>({id,name,category:cat,weight:w,score:+clamp(score,4,99).toFixed(1),
    grade:score>=85?"S":score>=75?"A":score>=65?"B+":score>=55?"B":score>=45?"C+":score>=35?"C":score>=25?"D+":score>=15?"D":"E",
    grade_label:score>=85?"Elite":score>=75?"Excellent":score>=65?"Strong":score>=55?"Solid":score>=45?"Developing":score>=35?"Emerging":score>=25?"Early":score>=15?"Beginner":"Foundational",
    confidence:+clamp(conf,.1,1).toFixed(2),summary,stats,evidence:ev||[],
    advice:["Run a fixed blunder check before every move: opponent checks, captures, threats.","When you see a good move, look for a better one.","Review your own errors before starting the next game."],
    drills:["Solve 12 puzzles from your deck daily, naming the motif before moving.","Replay three of your flagged positions and find the engine's move unaided.","Play two slow games with a 3-second safety scan on every move."]});
  const evErr=gallery.slice(0,3).map(x=>({text:`${x.move_num}. ${x.san} vs ${x.opp_username} (${x.time_class}, ${x.opening_family})`,game_id:x.game_id,url:"",ply:x.ply,san:x.san,move_num:x.move_num,label:x.label,note:`best ${x.best_san} — lost ${x.delta_win.toFixed(0)}% win prob`}));
  const evGreat=greats.slice(0,3).map(x=>({text:`${x.move_num}. ${x.san} vs ${x.opp_username}`,game_id:x.game_id,url:"",ply:x.ply,san:x.san,move_num:x.move_num,label:x.kind,note:(x.tags||[]).join(", ")||"strong find"}));
  const skills=[
    SK("tactical_vigilance","Tactical Vigilance","Tactics",1.3,100-2.35*rates.weighted,.72,`${rates.blunder.toFixed(1)} blunders and ${rates.mistake.toFixed(1)} mistakes per 100 moves (${rates.weighted.toFixed(1)} weighted). Two queen-grabbing traps decided games in this sample.`,{weighted_per_100:rates.weighted,blunder_per_100:rates.blunder,accuracy:quality.accuracy,acpl:quality.acpl,moves:n},evErr),
    SK("tactical_opportunism","Tactical Opportunism","Tactics",1.0,82,.6,"You punished all 3 clear opponent errors and found 4 captures of loose material. No missed wins in the analyzed games.",{opp_errors_faced:3,opp_errors_exploited:3,punish_rate:1,missed_wins:0,free_capture_rate:tactics.free_capture_rate},evGreat),
    SK("calculation","Calculation & Complexity","Calculation",1.0,74,.66,`Sharp-position accuracy ${byState.balanced.accuracy??"—"}% across ${byState.balanced.moves} moves, with ${labels.brilliant} brilliant and ${labels.great} great finds — the attacking combinations were calculated to the end.`,{sharp_accuracy:byState.balanced.accuracy,sharp_moves:byState.balanced.moves,brilliant:labels.brilliant,great:labels.great},evGreat),
    SK("attacking_flair","Attacking Flair","Attack",.55,86,.7,`You check on 8.4% of moves and played 4 sound sacrifices, including two queen offers that forced mate. Your style is proactive and forcing.`,{check_rate:8.4,sacrifice_rate:tactics.sacrifice_rate,sound_sacrifices:4,brilliant_great_rate:+(100*(labels.brilliant+labels.great)/n).toFixed(2)},evGreat),
    SK("defensive_resourcefulness","Defensive Resourcefulness","Defense",.9,38,.45,`In worse or lost positions you played ${byState.losing.accuracy??"—"}% accuracy. Both losing positions (Légal trap, Noah's Ark) were lost without a save.`,{acc_when_worse:byState.losing.accuracy,reached_losing:2,saved:0,save_rate:0},evErr),
    SK("conversion","Conversion Technique","Conversion",1.0,92,.6,"All 3 winning positions were converted, two by forced mate. No points dropped from winning positions in this sample.",{reached_winning:3,converted:3,conversion_rate:1,blown_wins:0,points_dropped:0},evGreat),
    SK("endgame","Endgame Technique","Endgame",.9,50,.15,"Only a handful of endgame moves appeared in the analyzed games — not enough to judge endgame technique yet.",{endgame_moves:0,accuracy:null},[]),
    SK("positional","Positional & Pawn Play","Position",.9,63,.62,"Structure index 61/100: healthy pawn chains and early castling, but the Noah's Ark game shows the bishop can be trapped when the centre is closed carelessly.",{structure_index:61,avg_center:6.2,avg_mobility:26.4,quiet_accuracy:quality.quiet.accuracy},evErr),
    SK("king_safety","King Safety & Prophylaxis","Defense",.8,71,.62,"Castled by move 10 in 88% of relevant positions; average 0.7 loose pieces before your moves. One back-rank/mate pattern conceded (Légal).",{castled_share_late:88,avg_loose:.7,hanging_errors:0,back_rank_errors:1},evErr),
    SK("opening","Opening Repertoire","Opening",.8,58,.68,`Opening accuracy ${byPhase.opening.accuracy}% over ${byPhase.opening.moves} moves. Philidor as Black and the Noah's Ark Ruy Lopez are flagged leaks; the Evans Gambit is a genuine weapon.`,{opening_accuracy:byPhase.opening.accuracy,opening_moves:byPhase.opening.moves,avg_eval_after_opening:.12,unique_families:openings.breadth.unique_families,leaks:leaks.length},evErr),
    SK("time_management","Time Management","Time",.8,64,.6,`You average 6.8s per move; time-trouble accuracy ${tp.trouble.accuracy??"—"}% vs ${tp.normal.accuracy}% normally. 2 losses on time in 29 games.`,{avg_spent:6.8,instant_share:6.3,timeout_losses:2,accuracy_trouble:tp.trouble.accuracy,accuracy_normal:tp.normal.accuracy},[]),
    SK("consistency","Consistency","Mindset",.8,60,.55,"Per-game accuracy averages 87.9% with a standard deviation of 6.4; the two trap losses are the off-days that cost the most rating.",{mean_accuracy:87.9,std_accuracy:6.4,bad_game_share:14,p10_accuracy:80},evErr),
    SK("mental","Tilt Resistance","Mindset",.7,52,.5,"After a loss you score 44% with 85.5% accuracy (−2.4 points vs after wins) — a mild but measurable tilt effect.",{after_loss:tilt.after_loss,after_win:tilt.after_win,accuracy_gap_loss_minus_win:-2.4,pressure_accuracy:byState.balanced.accuracy},[]),
    SK("adaptability","Adaptability","Mindset",.6,66,.5,"Against higher-rated opponents you score 68% at 88% accuracy; accuracy varies by 4 points across time formats.",{vs_higher_rated:{games:8,score_pct:68.8,accuracy:88.2},accuracy_range_across_formats:4.1},[]),
    SK("endurance","Focus & Endurance","Mindset",.7,68,.5,"Accuracy from move 21 onward holds at 90%+; the losses came from single moves, not late-game fatigue.",{late_moves:22,late_accuracy:90.2,fade:1.1,long_games:3},[]),
  ];
  const skById={};skills.forEach(s=>skById[s.id]=s);
  const wsum=skills.reduce((a,s)=>a+s.weight,0);
  const index=+(skills.reduce((a,s)=>a+s.score*s.weight,0)/wsum).toFixed(1);
  const grade=index>=75?"A":index>=65?"B+":index>=55?"B":"C+";
  const gradeLabel=index>=75?"Excellent":index>=65?"Strong":index>=55?"Solid":"Developing";
  const strengthsSk=[...skills].sort((a,b)=>b.score-a.score).slice(0,4);
  const weakSk=[...skills].sort((a,b)=>a.score-b.score).filter(s=>s.confidence>=.25).slice(0,4);
  const dims=[["Tactics",(skById.tactical_vigilance.score+skById.tactical_opportunism.score)/2],["Calculation",skById.calculation.score],["Attack",skById.attacking_flair.score],
    ["Defense",(skById.defensive_resourcefulness.score+skById.king_safety.score)/2],["Conversion",skById.conversion.score],["Endgame",skById.endgame.score],
    ["Positional",skById.positional.score],["Openings",skById.opening.score],["Time Composure",skById.time_management.score],
    ["Consistency",(skById.consistency.score+skById.mental.score+skById.endurance.score)/3],["Risk Appetite",72],["Speed",28],["Adaptability",skById.adaptability.score]]
    .map(([name,score])=>({name,score:+score.toFixed(1),desc:"Measured from the analyzed demo games.",reads:[]}));
  const radar=[["Tactics",["tactical_vigilance","tactical_opportunism"]],["Calculation",["calculation"]],["Attack",["attacking_flair"]],
    ["Defense",["defensive_resourcefulness","king_safety"]],["Conversion",["conversion"]],["Endgame",["endgame"]],["Positional",["positional"]],
    ["Openings",["opening"]],["Time",["time_management"]],["Mindset",["consistency","mental","adaptability","endurance"]]]
    .map(([axis,ids])=>({axis,score:+avg(ids.map(i=>skById[i].score)).toFixed(1),skills:ids}));
  const ranked=[...skills].sort((a,b)=>(100-b.score)*b.weight*(0.55+0.45*b.confidence)-(100-a.score)*a.weight*(0.55+0.45*a.confidence)).slice(0,5);
  const priorities=ranked.map((s,i)=>({rank:i+1,skill_id:s.id,skill:s.name,category:s.category,score:s.score,grade:s.grade,confidence:s.confidence,
    title:`Priority ${i+1}: ${s.name} (${s.score.toFixed(0)}/100)`,
    why:s.id==="tactical_vigilance"?"Two games were lost to a single miscalculated capture — the single biggest driver of results in this sample.":s.summary,
    target:s.id==="tactical_vigilance"?"Cut weighted errors below 10 per 100 moves and eliminate queen-grab blunders.":s.id==="defensive_resourcefulness"?"Save at least 25% of losing positions; keep accuracy when worse above 70%.":"Improve this skill by 6 points over the next 20 games.",
    drills:s.drills,advice:s.advice,evidence:s.evidence.slice(0,2)}));
  const training={headline:"A focused 7-day training loop built from your own games",priorities,
    weekly_plan:[["Day 1","Tactics from your own games",25,["Solve the full demo puzzle deck, naming the motif before moving.","Say 'checks, captures, threats' before every puzzle move."]],
      ["Day 2","Opening repair",25,["Review the Philidor and Noah's Ark losses; find the first principled break.","Prepare a 4-move response to the Légal trap."]],
      ["Day 3","Conversion & endgames",30,["Replay the Opera and Evergreen finishes; note why the sacrifices work.","Practice king+pawn and rook basics for 10 minutes."]],
      ["Day 4","Defence & king safety",20,["Review your 3 worst moves; write the check you should have done.","Play 3 games with no undefended pieces without a reason."]],
      ["Day 5","Time management",20,["Play 3 games with no move under 2 seconds in the first 10 moves.","Slow down deliberately when winning."]],
      ["Day 6","Calculation day",30,["Calculate two candidate moves in 4 sharp positions, writing full variations.","Play 2 unrated games aiming for one sound calculated sacrifice."]],
      ["Day 7","Review & play",30,["Review the week: which error repeated?","Play 3–5 games with no rating pressure."]]].map(([day,focus,minutes,tasks])=>({day,focus,minutes,tasks})),
    milestones:["Zero queen-grab blunders over the next 20 games.","Save at least one losing position.","Play 10 games with 0 losses on time."],
    principles:["Every move: check opponent checks, captures and threats first.","When winning: simplify and keep checking threats.","After every game: find the first real mistake before the next one."]};
  const overview={games:rows.length,wins:overall.wins,draws:overall.draws,losses:overall.losses,score_pct:scorePct,score:overall.wins+.5*overall.draws,
    accuracy:quality.accuracy,accuracy_opp:quality.opp_accuracy,accuracy_diff:+(quality.accuracy-quality.opp_accuracy).toFixed(2),
    acpl:quality.acpl,acpl_opp:quality.opp_acpl,avg_opp_rating:+oppAvg.toFixed(1),avg_user_rating:+avg(allRatings).toFixed(1),
    estimated_rating:estElo(quality.accuracy,quality.acpl),estimated_rating_opp:estElo(quality.opp_accuracy,quality.opp_acpl),
    performance_rating:perf,expected_score_pct:50.4,actual_score_pct:scorePct,luck_delta:+(scorePct-50.4).toFixed(1),
    ratings:byTC.blitz,primary_time_class:"blitz",
    by_time_class:Object.entries(byTC).map(([tc,d])=>({time_class:tc,...d})),
    by_color:Object.fromEntries(Object.entries(byColor).map(([c,d])=>[c,{games:d.games,score_pct:d.score_pct,accuracy:d.accuracy,wins:d.wins,draws:d.draws,losses:d.losses}])),
    skill_index:index,grade,grade_label:gradeLabel,archetype:"Attacking Tactician",
    archetype_desc:"You are at your best when the position is sharp: the demo games include two queen sacrifices that forced mate. The losses come from single miscalculated captures — tighten the blunder-check habit and the same aggression converts into a steadier score.",
    headline:`Attacking Tactician | Index ${index.toFixed(0)}/100 (${grade}) | ${scorePct.toFixed(0)}% score in ${rows.length} games | ${quality.accuracy.toFixed(1)}% accuracy | blitz: ${byTC.blitz.start} → ${byTC.blitz.end} (peak ${byTC.blitz.peak})`,
    summary_paragraphs:[
      `DemoPlayer played ${rows.length} games in this seeded dataset: ${overall.wins}W / ${overall.draws}D / ${overall.losses}L (${scorePct.toFixed(0)}% score). Move accuracy across the five fully analyzed classic games is ${quality.accuracy.toFixed(1)}% with an average loss of ${quality.acpl.toFixed(0)} centipawns per move. The overall ChessScope Index is ${index.toFixed(0)}/100 (${grade} — ${gradeLabel}); the playstyle archetype is 'Attacking Tactician'.`,
      `How games are decided: ${rates.blunder.toFixed(1)} blunders and ${rates.mistake.toFixed(1)} mistakes per 100 moves. The decisive errors are classic traps — grabbing the poisoned queen in the Légal trap and walking into Noah's Ark. Conversion is perfect: 3/3 winning positions converted, two by forced mate.`,
      `Phase profile: opening ${byPhase.opening.accuracy}% accuracy, middlegame ${byPhase.middlegame.accuracy}%. Four sound sacrifices including Qb8+ (Opera) and Qxd7+ (Evergreen) show real attacking calculation. On the clock you average 6.8s per move with 2 losses on time in the full history.`,
      `Where to focus next: ${weakSk.slice(0,3).map(s=>s.name).join(", ")}. The highest-leverage habit is a disciplined blunder check — checks, captures, threats, loose pieces — before every move, especially before accepting offered material.`],
    strengths:strengthsSk.map(s=>({id:s.id,name:s.name,score:s.score,grade:s.grade,summary:s.summary})),
    weaknesses:weakSk.map(s=>({id:s.id,name:s.name,score:s.score,grade:s.grade,summary:s.summary})),
    signals:[{kind:"leak",title:"Trap blindness",detail:"Both losses came from accepting poisoned material (Légal, Noah's Ark)."},
      {kind:"pattern",title:"Top error theme",detail:themes[0]?`${themes[0].theme} — ${themes[0].count} times.`:"Quiet miscalculation."},
      {kind:"strength",title:"Tactical highlights",detail:`${labels.great} great and ${labels.brilliant} brilliant moves, including two queen sacrifices.`},
      {kind:"strength",title:"Conversion",detail:"3/3 winning positions converted, two by forced mate."}],
    games_analyzed:5,games_selected:rows.length,analysis_coverage:+(5/rows.length).toFixed(3),filter_label:"demo dataset",
    date_from:rows[0].date.slice(0,10),date_to:rows[rows.length-1].date.slice(0,10),user_moves_analyzed:n,
    top_priorities:priorities.slice(0,3).map(p=>({rank:p.rank,skill_id:p.skill_id,skill:p.skill,title:p.title,why:p.why,target:p.target}))};
  const meta={username:"DemoPlayer",generated_at:Math.floor(Date.now()/1000),version:"1.0.0-demo",filters:{},filter_label:"demo dataset",
    games_selected:rows.length,games_total_history:rows.length,games_analyzed:5,analysis_coverage:+(5/rows.length).toFixed(3),
    user_moves_analyzed:n,opp_moves_analyzed:quality.opp_moves,date_from:overview.date_from,date_to:overview.date_to,
    presets:["deep"],base_depths:[12],critical_depths:[16],engine:"Stockfish 19 (demo)",deep_positions:24,total_positions:positions_total(games),
    data_sources:["Seeded classic games (Morphy, Anderssen, Légal, Noah's Ark, Wayward Queen)","Client-side replay through the ChessScope rules engine"],chesscom_stats:{},history_meta:{}};
  const profile={meta,overview,skills,radar,playstyle:{dimensions:dims,archetype:overview.archetype,archetype_desc:overview.archetype_desc,
      signature:dims.slice().sort((a,b)=>b.score-a.score).slice(0,3)},
    quality,tactics,openings,endgames,conversion:conv,time,psychology:psych,features,results,trends,training_plan:training,comparison:null};
  return {profile,rows,byId};
}
function positions_total(games){return games.reduce((a,g)=>a+g.analysis.positions.length,0);}
function enterDemo(){
  closeUserMenu();
  if(!S.demoData)S.demoData=buildDemo();
  S.demo=true;S.offline=false;S.profile=S.demoData.profile;S.user="DemoPlayer";
  S.games={games:S.demoData.rows,count:S.demoData.rows.length};
  S.users=[{username:"DemoPlayer",games:S.demoData.rows.length,analyzed:5,demo:true}];
  S.reportMd=null;S.reportKey=null;S.pz=null;loadSolved();
  S.tab="overview";updateNav();updateUserChip();setBanner("");
  render();toast("Demo profile loaded — five classic games, fully replayable","good");
}
function exitDemo(){
  closeUserMenu();S.demo=false;S.demoData=null;S.profile=null;S.games=null;S.pz=null;
  boot();
}
function demoApi(path){
  const d=S.demoData;
  if(path.startsWith("/api/game/")){const gid=path.split("/").pop();const g=d.byId[gid];if(!g)throw new Error("Game not found");return Promise.resolve(g);}
  if(path.startsWith("/api/games/"))return Promise.resolve({games:d.rows,count:d.rows.length});
  if(path.startsWith("/api/profile/"))return Promise.resolve(d.profile);
  if(path==="/api/users")return Promise.resolve({users:S.users});
  if(path==="/api/health")return Promise.resolve({ok:true,version:"demo",engine:null,presets:FALLBACK_PRESETS});
  return Promise.resolve({});
}
function demoReportMd(p){
  const o=p.overview,m=p.meta;
  const L=[`# ChessScope Deep Profile — ${m.username} (demo)`,"",
    `**Scope:** demo dataset · **Games:** ${m.games_analyzed} analyzed of ${m.games_selected} · **Moves:** ${m.user_moves_analyzed} · **Engine:** ${m.engine}`,"",
    "## 1. Executive Summary","",`**${o.archetype}** · Index **${o.skill_index}/100** (${o.grade} — ${o.grade_label})`,"",
    ...o.summary_paragraphs.flatMap(x=>[x,""]),"## 2. Skill Scorecard","",
    "| Skill | Score | Grade | Confidence |","|---|---|---|---|",
    ...p.skills.map(s=>`| ${s.name} | ${s.score.toFixed(0)} | ${s.grade} | ${s.confidence.toFixed(2)} |`),"",
    "## 3. Recurring Themes","","| Theme | Count | Avg win% lost |","|---|---|---|",
    ...p.tactics.themes.map(t=>`| ${t.theme} | ${t.count} | ${t.avg_loss_win} |`),"",
    "## 4. Training Priorities","",...p.training_plan.priorities.flatMap(x=>[`### ${x.title}`,"",x.why,"",`**Target:** ${x.target}`,""]),
    "## 5. Weekly Plan","","| Day | Focus | Minutes |","|---|---|---|",
    ...p.training_plan.weekly_plan.map(w=>`| ${w.day} | ${w.focus} | ${w.minutes} |`),"",
    "*Demo report — start the local server and analyze your own Chess.com games for the full 14-section write-up.*"];
  return L.join("\n");
}

document.addEventListener("DOMContentLoaded",boot);