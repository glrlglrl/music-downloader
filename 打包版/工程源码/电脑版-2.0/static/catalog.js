import {S, $,id,screen,viewport,track,remember,allTracks,source,icon,btn,ib,esc,norm,api,post,
  commands,cover,keyAttr,empty,loading,spec,toast,modal,pop,closePop,emit} from "./core.js";
import {songList,playButtons} from "./songs.js";

const input=id("searchInput");
let running=null, mode="song", artistFilter="";
const platforms=()=>S.sources.filter(s=>s.artists);
const short=s=>source(s)?.short || "";
const label=s=>source(s)?.label || "";
const artistChoices=()=>[{id:"",short:"全部平台"},...platforms()];
const title=(text,sub="",actions="")=>`<div class="heading"><div><h1>${esc(text)}</h1>${sub?`<p>${esc(sub)}</p>`:""}</div>${actions}</div>`;

function toolbar() {
  const artist=mode==="artist";
  id("searchKind").innerHTML=(artist?"歌手":"歌曲")+icon("down",13);
  id("searchKind").title=artist?"正在搜歌手，点击切换":"正在搜歌曲，点击切换";
  input.placeholder=artist?"输入歌手名":"搜索歌曲、歌手";
  const total=S.sources.filter(s=>s.selected).length;
  const scope=artist?short(artistFilter)||"全部平台":total===S.sources.length?"全部音源":total+" 个音源";
  id("sources").innerHTML=icon("source",16)+`<span>${esc(scope)}</span>`+icon("down",13);
  id("clear").hidden=!input.value;
  const stop=!!running && input.value.trim()===running.input;
  id("searchBtn").innerHTML=icon(stop?"stop":"search");
  id("searchBtn").title=stop?"停止搜索":"搜索";
}
export function syncToolbar(p) {
  if(p.tab==="search") {
    mode=p.mode==="artist"||p.mode==="profile"?"artist":"song";
    input.value=p.mode==="profile"?p.artist.name:p.q||"";
    if(p.mode==="artist") artistFilter=p.sourceId || "";
    if(p.mode==="profile") artistFilter=p.artist.source;
  }
  toolbar();
}

function changeMode(kind) {
  const changed=mode!==kind;
  mode=kind;toolbar();
  if(changed && input.value.trim()) newSearch(input.value);
  else {input.focus();input.select();}
}
commands.kind=el=>pop(el,["song","artist"].map(k=>btn("select-kind",k==="song"?"歌曲":"歌手",k==="song"?"disc":"mic",
  `data-kind="${k}"`,"menu-item "+(k===mode?"accent":""))).join(""),"small-pop");
commands["select-kind"]=el=>changeMode(el.dataset.kind);
commands.clear=()=>{input.value="";toolbar();input.focus();};
commands.sources=el=>{
  if(mode==="artist") {
    return pop(el,`<div class="pop-title">歌手平台</div>${artistChoices().map(s=>
      btn("platform",s.short,artistFilter===s.id?"check":"mic",`data-source="${s.id}"`,"menu-item "+(artistFilter===s.id?"accent":""))).join("")}`);
  }
  pop(el,`<div class="pop-title"><b>搜索音源</b><button class="link" id="selectAll">全选</button></div>
    ${S.sources.map(s=>`<label class="source-option"><input type="checkbox" value="${s.id}" ${s.selected?"checked":""}>${esc(s.label)}</label>`).join("")}
    <hr><button class="btn primary wide" data-do="use-sources">${S.page.mode==="song"?"应用并重新搜索":"应用"}</button>`,"sources-pop");
  if(id("selectAll"))id("selectAll").onclick=()=>document.querySelectorAll("#popover input").forEach(n=>n.checked=true);
  const button=$('#popover [data-do="use-sources"]');
  if(button)button.onclick=()=>{button.dataset.ids=[...document.querySelectorAll("#popover input:checked")].map(n=>n.value).join(",");};
};
commands["use-sources"]=async el=>{
  const ids=(el.dataset.ids||"").split(",").filter(Boolean);
  if(!ids.length)return toast("至少保留一个音源");
  const data=await post("sources",{sources:ids});
  S.sources.forEach(s=>s.selected=data.sources.includes(s.id));
  toolbar();
  if(S.tab==="search" && S.page.mode==="song")newSearch(S.page.q);
};
commands.platform=el=>{
  mode="artist";artistFilter=el.dataset.source;toolbar();
  if(input.value.trim())newSearch(input.value);
  else input.focus();
};
function newSearch(raw,kind=mode,sid=artistFilter) {
  const q=(raw||"").trim();
  if(!q){input.focus();return toast(kind==="artist"?"请输入歌手名":"请输入歌名或歌手");}
  commands.go({tab:"search",mode:kind,q,sourceId:kind==="artist"?sid:"",pageNo:1,needsLoad:true});
}
commands.lookup=el=>newSearch(el.dataset.q,el.dataset.kind||"song",el.dataset.source||"");
commands.versions=(_,t)=>commands.go({tab:"search",mode:"versions",q:t.song_name,original:t,needsLoad:true});
commands["find-artist"]=(_,t)=>{
  const artists=t.artists?.length?t.artists:t.artist?[t.artist]:[];
  if(artists.length===1)return profile(artists[0]);
  newSearch(t.singers?.split(/[,，&、]/)[0],"artist",source(t.source)?.artists?t.source:"");
};
commands.artist=(el,t)=>profile(t.artists?.[+el.dataset.idx] || t.artist);
commands.profile=el=>profile(S.page.artists[+el.dataset.i]);
commands.hit=el=>profile(S.page.hits[+el.dataset.i]);
function profile(a) {
  if(!a)return;
  commands.go({tab:"search",mode:"profile",artist:a,pageNo:1,q:a.name,needsLoad:true});
}

export function cancelCatalog(pause=true) {
  if (S.page?.expanding) {
    S.page.expanding.abort();
    S.page.expanding=null;
  }
  if(!running)return;
  const task=running;
  running=null;
  task.abort.abort();
  task.events?.close();
  if(task.events)post("search/cancel?id="+encodeURIComponent(task.id)).catch(()=>{});
  cancelAnimationFrame(task.frame);
  task.page.busy=false;
  task.page.needsLoad=pause;
  if(!pause) {
    task.page.error="已停止搜索";
    for(const stat of Object.values(task.page.status))if(stat.count==null&&!stat.message)stat.message="已停止";
    renderCatalog();
  }
  toolbar();
}
function finish(task,error="") {
  if(running!==task)return;
  const p=task.page;
  task.events?.close();
  cancelAnimationFrame(task.frame);
  running=null;
  p.busy=false;
  p.error=error;
  if(!error && task.events && Object.values(p.status).length && Object.values(p.status).every(x=>x.message)) {
    p.error="所选平台暂时都无法连接";
  }
  toolbar();renderCatalog();
  if(p.mode==="song"||p.mode==="artist")api("history").then(data=>S.history=data.history).catch(()=>{});
}
function compare(a,b,p) {
  const name=norm(p.q);
  const score=t=>{
    const singer=norm(t.singers), title=norm(t.song_name);
    if(p.original) {
      const split=s=>norm(s).split(/[,，、&/]/).filter(Boolean);
      const target=split(p.original.singers), here=split(singer);
      const match=target.filter(x=>here.includes(x)).length;
      return (match===target.length&&match===here.length?0:match?2:4)+(name===title?0:1);
    }
    if([title,singer,singer+title,title+singer].includes(name))return 0;
    return title.includes(name)||singer.includes(name)?1:2;
  };
  return score(a)-score(b)||a.source_rank-b.source_rank||p.sourceIds.indexOf(a.source)-p.sourceIds.indexOf(b.source)||a.fav_key.localeCompare(b.fav_key);
}
function merge(p) {
  if(p.mode==="artist") {
    const ranked=p.sourceIds.flatMap(sid=>(p.status[sid]?.artists||[]).map((a,i)=>({a,i,exact:norm(a.name)===norm(p.q)})));
    ranked.sort((x,y)=>y.exact-x.exact || x.i-y.i);
    p.artists=ranked.map(x=>x.a);
  } else {
    p.songs.sort((a,b)=>compare(a,b,p));
  }
}
function stream(task,refresh) {
  const p=task.page;
  const params=new URLSearchParams({q:p.q,kind:p.mode,id:task.id,sources:p.sourceIds.join(",")});
  if(refresh)params.set("refresh","1");
  if(p.original) {
    params.set("exclude",p.original.source);
    if(p.original.singers && p.original.singers!=="未知歌手")params.set("singer",p.original.singers.split(/[,、，&/]/)[0].trim());
  }
  const es=task.events=new EventSource("/api/search?"+params);
  const paint=()=>{
    task.frame=null;
    if(running!==task)return;
    merge(p);
    renderCatalog();
  };
  for (const name of ["source_done","source_error","result"]) {
    es.addEventListener(name,e=>{
      if(running!==task)return;
      const data=JSON.parse(e.data);
      if(name==="result")p.songs.push(remember(data));
      else p.status[data.source]=data;
      if(!task.frame)task.frame=requestAnimationFrame(paint);
    });
  }
  es.addEventListener("done",()=>{merge(p);finish(task);});
  es.onerror=()=>{merge(p);finish(task,"搜索连接中断，请点击刷新");};
}
export async function loadCatalog(p,refresh=false) {
  cancelCatalog();
  const task=running={page:p,input:input.value.trim(),abort:new AbortController(),id:crypto.randomUUID()};
  Object.assign(p,{needsLoad:false,busy:true,songs:[],artists:[],listing:null,status:{},error:"",filter:""});
  p.sourceIds=S.sources.filter(s=>p.mode==="artist"?s.artists:p.original?s.id!==p.original.source:s.selected).map(s=>s.id);
  const paginated=p.mode==="profile"||p.mode==="artist"&&p.sourceId;
  if(!paginated)for(const sid of p.sourceIds)p.status[sid]={};
  viewport.scrollTop=0;toolbar();renderCatalog();
  if(!paginated)return stream(task,refresh);
  const params=new URLSearchParams({source:p.artist?.source||p.sourceId,page:p.pageNo});
  if(refresh)params.set("refresh","1");
  const path=p.artist?"artists/"+encodeURIComponent(p.artist.id):"artists";
  if(p.artist && (!p.detail||refresh)) {
    p.infoLoading=true;
    p.infoError="";
    const request=p.infoRequest=crypto.randomUUID();
    api(`${path}/info?${params}`).then(data=>{
      if(request===p.infoRequest)p.detail=data;
    }).catch(e=>{if(request===p.infoRequest)p.infoError=e.message;}).finally(()=>{
      if(request!==p.infoRequest)return;
      p.infoLoading=false;
      if(S.page===p && id("profileHead"))id("profileHead").innerHTML=profileHead(p);
    });
  }
  if(!p.artist)params.set("q",p.q);
  try {
    const data=await api(`${path}${p.artist?"/songs":""}?${params}`,{signal:task.abort.signal});
    if(running!==task)return;
    p.listing=data;p.songs=(data.tracks||[]).map(t=>remember(t));p.artists=data.artists||[];
    finish(task);
  } catch(e){if(running===task)finish(task,e.message);}
}
commands.refresh=()=>loadCatalog(S.page,true);
commands.page=el=>goPage(+el.dataset.page);
function goPage(n) {
  const p=S.page;
  if(!Number.isInteger(n)||n<1||n>Math.ceil(p.listing.total/p.listing.size)||n===p.pageNo)return;
  p.pageNo=n;
  loadCatalog(p);
}
function pager(p) {
  if(!p.listing)return "";
  const {total,size,page}=p.listing;
  const pages=Math.ceil(total/size);
  if(pages<2)return "";
  return `<form class="pager"><span>${(page-1)*size+1}–${Math.min(page*size,total)} / ${total}</span>
    ${ib("page","上一页","left",`data-page="${page-1}" ${page===1?"disabled":""}`)}
    <label><input aria-label="页码" type="number" min="1" max="${pages}" required value="${page}"> / ${pages} 页</label>
    <button type="submit">跳转</button>${ib("page","下一页","right",`data-page="${page+1}" ${page===pages?"disabled":""}`)}</form>`;
}
commands.filter=el=>{S.page.filter=el.dataset.source;renderCatalog();};
function status(p) {
  if(p.mode==="artist" || !p.sourceIds.length)return "";
  return `<div class="filters">${btn("filter","全部 "+p.songs.length,"",'data-source=""',"chip "+(!p.filter?"active":""))}
    ${p.sourceIds.map(sid=>{
      const stat=p.status[sid]||{};
      const detail=stat.message|| (stat.count==null?"…":stat.count);
      return `<button data-do="filter" data-source="${sid}" class="chip ${p.filter===sid?"active":""} ${stat.message?"fail":""}"
        title="${esc(stat.message || (stat.suggested?"完整搜索暂不可用，显示平台搜索建议":stat.cached?"来自缓存":label(sid)))}" ${stat.message?"disabled":""}>${esc(short(sid))}
        <small>${stat.message?"暂不可用":(stat.suggested?"建议 ":"")+esc(detail)}</small></button>`;
    }).join("")}</div>`;
}
function hits(p) {
  const matched=new Map();
  for(const t of p.songs) {
    if(p.filter && p.filter!==t.source)continue;
    if(t.source_rank>=3)continue;
    for(const a of t.artists||[])if(norm(a.name)===norm(p.q)&&!matched.has(a.source))matched.set(a.source,a);
  }
  p.hits=[...matched.values()];
  if(!p.hits.length)return "";
  const a=p.hits.find(x=>x.cover)||p.hits[0];
  return `<div class="match">${cover(a,"round")}<div><b>${esc(a.name)}</b><small>查看歌手简介与歌曲</small></div>
    <div class="match-links">${p.hits.map((x,i)=>btn("hit",short(x.source),"",`data-i="${i}"`,"chip")).join("")}</div></div>`;
}

function moreSources(p) {
  return p.sourceIds.filter(s=>(!p.filter||s===p.filter)&&p.status[s]?.next_page);
}
commands["load-more"]=async()=>{
  const p=S.page;
  if(p.busy||p.expanding)return;
  const abort=p.expanding=new AbortController();
  const sources=moreSources(p);
  const button=$('[data-do="load-more"]');
  button.disabled=true;
  button.textContent="正在加载…";
  const batches=await Promise.allSettled(sources.map(s=>api("search/more?"+new URLSearchParams({
    source:s, q:p.q, page:p.status[s].next_page
  }),{signal:abort.signal})));
  if(abort.signal.aborted || S.page!==p)return;
  const before=p.songs.length;
  const seen=new Set(p.songs.map(t=>t.fav_key));
  const errors=[];
  const added=[];
  for(const [i,result] of batches.entries()) {
    const sid=sources[i];
    if(result.status==="rejected") {errors.push(short(sid));continue;}
    const data=result.value;
    for(const item of data.tracks) {
      if(seen.has(item.fav_key))continue;
      seen.add(item.fav_key);
      added.push(remember(item));
    }
    p.status[sid].next_page=data.next_page;
  }
  p.songs.push(...added.sort((a,b)=>compare(a,b,p)));
  for(const s of sources)p.status[s].count=p.songs.filter(t=>t.source===s).length;
  p.expanding=null;
  renderCatalog();
  if(errors.length)toast(errors.join("、")+"暂时不可用，已保留原结果");
  else if(before===p.songs.length)toast("本页没有新的歌曲");
};
function profileHead(p) {
  const d=p.detail||{},a=p.artist;
  const desc=d.bio || (p.infoLoading?"正在读取歌手资料…":p.infoError||"平台暂未收录歌手简介");
  const facts=(d.facts||[]).map(f=>f.label+" "+f.value);
  return `${cover(d.cover?d:a,"round")}
    <div class="profile-desc"><div class="profile-name"><h1 class="truncate">${esc(d.name||a.name)}</h1>
    <span>${esc(label(a.source))}</span></div>
    <p class="truncate">${esc([d.alias,...facts].filter(Boolean).join(" · "))}</p>
    <div class="bio-line"><span class="truncate">${esc(desc)}</span>
    ${d.bio?btn("bio","歌手简介 ›",null,"","link"):p.infoError?btn("refresh","重试",null,"","link"):""}</div></div>`;
}
commands.bio=()=>{
  const d=S.page.detail;
  modal("歌手简介",`<div class="identity">${cover(d,"round")}<div><h3>${esc(d.name)}</h3>
    <p>${esc([label(d.source),d.alias].filter(Boolean).join(" · "))}</p></div></div>
    <div class="facts">${d.facts.map(f=>`<span>${esc(f.label)} <b>${esc(f.value)}</b></span>`).join("")}</div>
    <div class="full-bio">${esc(d.bio)}</div>`,"bio-dialog");
};

function artistTabs(p) {
  return `<div class="filters">${artistChoices().map(s=>{
    const stat=p.status[s.id];
    const suffix=stat?(stat.message?" · 暂不可用":stat.count!=null?" "+stat.count:" …"):"";
    return btn("platform",s.short+suffix,"",`data-source="${s.id}"`,"chip "+(p.sourceId===s.id?"active":""));
  }).join("")}</div>`;
}
function artistCards(p) {
  return `<div class="artists">${p.artists.map((a,i)=>`<button data-do="profile" class="artist-card" data-i="${i}" data-platform="${esc(a.source)}">
    ${cover(a,"round")}<span class="artist-name"><b class="truncate">${esc(a.name)}</b>
    <small class="truncate">${esc(label(a.source))}${a.count?" · 约 "+a.count+" 首":""}</small></span>${icon("right",16)}</button>`).join("")}</div>`;
}
const sorts={default:"综合排序",name:"按歌名排序",size:"文件从大到小",small:"文件从小到大",duration:"时长从短到长"};
export function sortButton(sort) {
  return btn("sort",sorts[sort]||sorts.default,"sort","","btn sort");
}
export function sortTracks(items,key) {
  const sorters={
    name:(a,b)=>a.song_name.localeCompare(b.song_name,"zh-CN"),
    size:(a,b)=>spec(b).bytes-spec(a).bytes,
    small:(a,b)=>(spec(a).bytes||Infinity)-(spec(b).bytes||Infinity),
    duration:(a,b)=>(+a.seconds||Infinity)-(+b.seconds||Infinity)
  };
  return sorters[key]?[...items].sort(sorters[key]):items;
}
commands.sort=el=>pop(el,Object.entries(sorts).map(([key,text])=>btn("set-sort",text,key===(S.page.sort||"default")?"check":"",
  `data-sort="${key}"`,"menu-item")).join(""));
commands["set-sort"]=el=>{S.page.sort=el.dataset.sort;emit("render");};

function home() {
  const recent=allTracks(S.library.recent.slice(0,6));
  const downloads=S.downloads.filter(x=>x.exists&&x.status==="done").slice(0,6).map(x=>track(x.fav_key)).filter(Boolean);
  const liked=allTracks(S.favorites.slice(0,6));
  const items=recent.length?recent:downloads.length?downloads:liked;
  const dest=recent.length?"recent":downloads.length?"downloads":"favorites";
  const history=S.history.slice(0,7);
  return `<section class="hero">
    <div><div class="hero-flag">${icon("sound",17)} 听澜音乐</div>
      <h1>${items.length?"继续听喜欢的歌":"从一首歌开始"}</h1>
      <p>${items.length?"从最近的音乐中选择，或搜索新的歌曲和歌手。":"在多个音乐平台搜歌，收进你的第一张歌单。"}</p>
      <div>${items.length?btn("play-all","播放全部","play","","btn hero-btn"):btn("focus","搜索音乐","search","","btn hero-btn")}
      ${btn("artist-focus","找歌手","mic","","btn hero-ghost")}</div></div>
    <div class="record" aria-hidden="true"><div></div></div>
    <svg class="grooves" viewBox="0 0 840 212" preserveAspectRatio="none" aria-hidden="true">
      ${Array.from({length:20},(_,i)=>`<path d="M 0 ${198+i*4} C 290 ${260+i*3} 350 ${-65+i*10} 640 ${140+i*6} S 755 ${164+i*4} 860 ${60+i*5}" />`).join("")}
    </svg>
  </section>
  ${history.length?`<div class="home-label"><h2>最近搜索</h2>${btn("nav","查看全部 ›",null,'data-tab="history"',"link muted")}</div>
    <div class="recent-searches">${history.map(h=>`<button class="chip truncate" data-do="lookup" data-kind="${h.kind==="artist"?"artist":"song"}"
    data-source="${esc(h.source||"")}" data-q="${esc(h.keyword)}">${icon(h.kind==="artist"?"mic":"history",14)}<span class="truncate">${esc(h.keyword)}</span></button>`).join("")}</div>`:""}
  ${items.length?`<div class="home-label"><h2>${recent.length?"最近播放":downloads.length?"最近下载":"我的收藏"}</h2>
    ${btn("nav","查看全部 ›",null,`data-tab="${dest}"`,"link muted")}</div>${songList(items)}`:
    `<div class="home-label"><h2>快捷入口</h2></div><div class="shortcuts">
    ${[["artist-focus","mic","找歌手","查看简介和全部歌曲"],["new-list","list","创建歌单","收藏你喜欢的版本"],["settings","settings","播放设置","音质、外观与快捷键"]].map(([action,ic,text,note])=>
      `<button data-do="${action}">${icon(ic,23)}<strong>${text}</strong><small>${note}</small></button>`).join("")}</div>`}`;
}
commands.focus=()=>{input.focus();input.select();};
commands["artist-focus"]=()=>{mode="artist";artistFilter="";input.value="";toolbar();input.focus();};

export function renderCatalog() {
  const p=S.page;
  if(S.tab!=="search")return;
  if(p.mode==="home"){screen.innerHTML=home();return;}
  const profile=p.mode==="profile", artists=p.mode==="artist";
  const items=sortTracks(p.filter?p.songs.filter(t=>t.source===p.filter):p.songs,p.sort);
  const count=p.listing?.total??(artists?p.artists.length:items.length);
  const refresh=ib(p.busy?"cancel":"refresh",p.busy?"停止":"刷新",p.busy?"stop":"refresh");
  const pages=pager(p);
  const desc=p.original?`${p.original.singers} · 已排除${p.original.source_label}，同歌手版本优先`:
    artists && !p.sourceId?"各平台优先匹配，选择单个平台可查看更多":p.mode==="song"?"点击歌名查找其他版本，点击歌手查看主页":"";
  const head=profile?`<section class="profile" id="profileHead">${profileHead(p)}</section>`:
    title((p.original?"其他版本 · ":artists?"歌手 · ":"搜索结果 · ")+p.q,desc,
      `<div class="action-group">${refresh}${artists?"":playButtons(items)}</div>`);
  const tabs=artists?artistTabs(p):profile?"":status(p);
  const summary=`<div class="summary"><h2>${profile?"全部歌曲":artists?"匹配歌手":"歌曲"} <small>${count}</small></h2>
    ${p.busy?'<span class="spinner"></span>':""}
    ${profile?refresh:""}${!profile&&!artists&&items.length?sortButton(p.sort):""}
    ${profile?playButtons(items):""}${pages}</div>`;
  const err=p.error;
  const content=(artists?p.artists.length:items.length)?(artists?artistCards(p):songList(items,profile?(p.pageNo-1)*30:0)):
    p.busy?loading():empty(artists?"mic":"disc",err||"未找到匹配结果",err?"请重试，或换一个平台":"请更换关键词或平台",
      err?btn("refresh","重新加载","refresh"):"");
  const more=p.mode==="song"&&!p.busy&&moreSources(p).length ? `<div class="more-songs">
    ${btn("load-more",p.expanding?"正在加载…":"加载更多歌曲","down",p.expanding?"disabled":"")}</div>`:"";
  screen.innerHTML=head+tabs+(p.mode==="song"?hits(p):"")+summary+content+more+(pages?`<div class="pager-bottom">${pages}</div>`:"");
}
commands.cancel=()=>cancelCatalog(false);
export function initCatalog() {
  input.oninput=toolbar;
  id("searchForm").onsubmit=e=>{
    e.preventDefault();closePop();
    if(running&&input.value.trim()===running.input)cancelCatalog(false);
    else newSearch(input.value);
  };
  screen.addEventListener("submit",e=>{
    if(e.target.matches(".pager")){
      e.preventDefault();goPage(Number(e.target.querySelector("input").value));
    }
  });
  toolbar();
}
