import {S,$,id,screen,commands,track,allTracks,remember,esc,norm,icon,btn,ib,keyAttr,
  cover,modal,dialog,ask,save,api,post,emit,on,toast,empty,liked,qualityOf,fileKey,
  spec,resolve,sizeText,technicalInfo,theme,flush} from "./core.js";
import {playButtons,songList} from "./songs.js";
import {sortButton,sortTracks} from "./catalog.js";

const tabs=[
  ["search","音乐搜索","search"],["recent","最近播放","history"],
  ["favorites","我的收藏","heart"],["local","本地音乐","disc"],["downloads","下载管理","download"],["history","搜索历史","time"]
];
const listById=k=>S.library.playlists.find(v=>v.id===k);
const head=(title,n,actions="")=>`<div class="heading"><div><h1>${esc(title)} <small>${n}</small></h1></div><div class="action-group">${actions}</div></div>`;
function libraryNav(){
  const counts={favorites:S.favorites.length,local:S.locals.length,downloads:S.downloads.filter(x=>x.exists&&x.status==="done").length};
  id("nav").innerHTML=tabs.map(([name,label,ic])=>`<button class="nav ${name===S.tab?"active":""}" data-do="nav" data-tab="${name}">
    ${icon(ic,19)}<span>${label}</span>${counts[name]?`<small>${counts[name]}</small>`:""}</button>`).join("");
  id("playlists").innerHTML=S.library.playlists.map(v=>`<button class="nav ${S.tab==="playlist"&&v.id===S.listId?"active":""}"
    data-do="nav" data-tab="playlist" data-id="${esc(v.id)}" title="${esc(v.name)}">
    ${icon("list",18)}<span class="truncate">${esc(v.name)}</span><small>${v.keys.length}</small></button>`).join("")||
    '<button class="create-empty" data-do="new-list">＋ 新建歌单</button>';
}
export function renderNav(){ libraryNav(); }

function filtered(t,word) {
  return !word||norm([t.song_name,t.singers,t.album,t.source_label].join(" ")).includes(word);
}
function resultsForLibrary(items, p) {
  const shown=sortTracks(items.filter(t=>filtered(t,norm(p.word))),p.sort);
  if(!shown.length)return empty("search","没有找到歌曲","请尝试其他歌名、歌手或专辑");
  return songList(shown);
}
export function renderLibrary() {
  const p=S.page;
  if(S.tab==="history")return renderHistory();
  if(S.tab==="downloads")return renderDownloads();
  const list=listById(p.id);
  const custom=S.tab==="playlist",recent=S.tab==="recent";
  if(custom&&!list){screen.innerHTML=empty("list","这张歌单已移除","",btn("nav","查看收藏",null,'data-tab="favorites"'));return;}
  const local=S.tab==="local";
  const name=local?"本地音乐":recent?"最近播放":custom?list.name:"我的收藏";
  const tracks=allTracks(local?S.locals.map(x=>x.fav_key):recent?S.library.recent:custom?list.keys:S.favorites);
  const ops=local?btn("import-files","添加音乐","plus","","btn primary"):recent&&tracks.length?btn("clear-recent","清空记录","trash"):custom?
    ib("rename","重命名","edit")+ib("delete-list","删除歌单","trash"):"";
  const find=btn("focus","搜索歌曲","search","","btn primary");
  const details=tracks.length?`<div class="summary library-summary">${playButtons(tracks)}<div class="spacer"></div>
    <label class="filter-input">${icon("search",15)}<input id="libraryFilter" placeholder="在列表中查找" type="search" value="${esc(p.word)}"></label>
    ${sortButton(p.sort)}</div><div id="filteredList">${resultsForLibrary(tracks,p)}</div>`:
    local?empty("disc","把电脑上的音乐加入曲库","可多选 MP3、FLAC、WAV 等文件，支持同名 LRC 歌词。只在本机读取。"):
    empty(recent?"history":custom?"list":"heart",recent?"还没有播放记录":custom?"歌单里还没有歌曲":"还没有收藏",
      recent?"听过的歌曲会保留在这里":custom?"在歌曲的更多菜单中选择“添加到歌单”":"点击歌曲旁的爱心即可收藏",find);
  screen.innerHTML=head(name,tracks.length,ops)+details;
  if(id("libraryFilter"))id("libraryFilter").oninput=e=>{
    p.word=e.target.value;
    id("filteredList").innerHTML=resultsForLibrary(tracks,p);
  };
}

const liking=new Set();
commands.like=async (el,t)=>{
  const k=t.fav_key;
  if(liking.has(k))return;
  liking.add(k);
  try {
    const data=await post("favorites/toggle",{token:t.token,fav_key:k});
    S.favorites=data.favorites.map(x=>x.fav_key);
    save();
    emit("favorite",k);emit("track",k);
    libraryNav();
    if(S.tab==="favorites"||S.page.mode==="home")emit("render");
    toast(liked(k)?"已加入收藏":"已取消收藏");
  } finally {liking.delete(k);}
};
function editList(list,initial) {
  if(!list&&S.library.playlists.length>=60)return toast("最多可以创建 60 张歌单");
  modal(list?"重命名歌单":"创建歌单",`<form id="listForm">
   <input class="field" placeholder="歌单名称" maxlength="40" required autofocus autocomplete="off" value="${esc(list?.name)}">
   <div class="dialog-actions">${btn("dismiss","取消")}<button type="submit" class="btn primary">${list?"保存":"创建"}</button></div>
  </form>`,"small-dialog");
  const field=$("#listForm input");field.focus();field.select();
  id("listForm").onsubmit=e=>{
    e.preventDefault();
    const name=field.value.trim();
    if(!name)return field.focus();
    if(S.library.playlists.some(x=>x!==list&&norm(x.name)===norm(name))) {
      field.setCustomValidity("已有同名歌单");field.reportValidity();return;
    }
    if(list)list.name=name;
    else {
      const created={id:crypto.randomUUID(),name,keys:initial?[initial.fav_key]:[]};
      S.library.playlists.unshift(created);
      if(!initial)commands.go({tab:"playlist",id:created.id});
    }
    dialog.close();save();libraryNav();
    if(S.tab==="playlist")renderLibrary();
    toast(initial?"已加入歌单 · "+name:list?"已重命名":"已创建歌单");
  };
  field.oninput=()=>field.setCustomValidity("");
}
commands["new-list"]=(_,t)=>editList(null,t);
commands.rename=()=>editList(listById(S.listId));
commands["delete-list"]=()=>{
  const k=S.listId;
  ask("删除歌单？","只会移除这张歌单，已收藏的歌曲和本地文件都会保留。","删除",()=>{
    S.library.playlists=S.library.playlists.filter(x=>x.id!==k);
    save();commands.go({tab:"favorites"});
  });
};
commands["to-list"]=(_,t)=>{
  modal("添加到歌单",`<div class="list-picker">${btn("new-list","新建歌单","plus",keyAttr(t),"menu-item accent")}
  ${S.library.playlists.map(v=>{
    const has=v.keys.includes(t.fav_key);
    return `<button class="menu-item" ${has?"disabled":""} ${keyAttr(t)} data-do="pick-list" data-id="${v.id}">
     ${icon(has?"check":"list",18)}<span class="truncate">${esc(v.name)}</span><small>${has?"已添加":v.keys.length+" 首"}</small></button>`;
  }).join("")}</div>`,"small-dialog");
};
commands["pick-list"]=(el,t)=>{
  const list=listById(el.dataset.id);
  if(!list)return;
  if(list.keys.length>=500)return toast("一张歌单最多可添加 500 首歌曲");
  if(!list.keys.includes(t.fav_key))list.keys.unshift(t.fav_key);
  save();libraryNav();dialog.close();
  if(S.tab==="playlist")renderLibrary();
  toast("已加入歌单 · "+list.name);
};
commands["remove-from-list"]=(_,t)=>{
  const list=listById(S.listId);
  list.keys=list.keys.filter(k=>k!==t.fav_key);
  save();libraryNav();renderLibrary();toast("已从歌单移除");
};
commands["clear-recent"]=()=>ask("清空最近播放？","收藏、播放队列和歌单会保留。","清空",()=>{
  S.library.recent=[];save();renderLibrary();
});
on("recent",()=>{
  if(S.tab==="recent")renderLibrary();
});

function renderHistory() {
  screen.innerHTML=head("搜索历史",S.history.length,S.history.length?btn("clear-history","清空历史","trash"):"")+
    (S.history.length?`<div class="history-list">${S.history.map(h=>`<div class="history-row">
      <button data-do="lookup" data-q="${esc(h.keyword)}" data-kind="${h.kind==="artist"?"artist":"song"}" data-source="${esc(h.source)}">
      ${icon(h.kind==="artist"?"mic":"search")}<b class="truncate">${esc(h.keyword)}</b>
      <small>${h.kind==="artist"?"歌手":"歌曲"} · ${Number(h.count)||0} 条</small><time>${esc(h.time_str)}</time></button>
      ${ib("erase-history","移除此条记录","x",`data-q="${esc(h.keyword)}"`)}</div>`).join("")}</div>`:
     empty("history","暂无搜索历史","点击搜索记录可以快速再次搜索"));
}
async function removeHistory(keyword) {
  S.history=(await api("history"+(keyword?"?keyword="+encodeURIComponent(keyword):""),{method:"DELETE"})).history;
  if(S.tab==="history")renderHistory();
}
commands["clear-history"]=()=>ask("清空搜索历史？","这项操作无法撤销。","清空",()=>removeHistory(""));
commands["erase-history"]=el=>removeHistory(el.dataset.q);

function localRank(a,b) {
  // Prefer measured technical properties to download order or cover art size.
  const lossless=f=>["FLAC","WAV","ALAC","APE"].includes(f.ext);
  return Number(lossless(b))-Number(lossless(a)) || (b.bits||0)-(a.bits||0) ||
    (b.sample_rate||0)-(a.sample_rate||0) || (b.kbps||0)-(a.kbps||0) || (b.total||0)-(a.total||0);
}
export function mergeDownloads(list) {
  S.downloads=list;
  S.downloaded.clear();
  S.localVersions.clear();
  S.downloadJobs.clear();
  for(const file of S.locals) {
    const row=remember(file,true);
    Object.assign(row,file);
    if(file.exists)S.downloaded.set(file.fav_key,file);
  }
  for(const d of list) {
    const k=d.fav_key;
    if(!k)continue;
    remember(d,true);
    if(d.status==="done" && d.exists && d.total>0) {
      if(!S.localVersions.has(k))S.localVersions.set(k,[]);
      const files=S.localVersions.get(k);
      if(!files.some(x=>x.id===d.id || (d.path && x.path===d.path)))files.push(d);
    }
    if(d.status==="downloading")S.downloadJobs.add(fileKey(k,d.quality||"auto"));
  }
  for(const [key,files] of S.localVersions) {
    files.sort(localRank);
    const chosen=files.find(d=>d.id===S.library.local_choices?.[key]);
    S.downloaded.set(key,chosen||files[0]);
  }
}
function renderDownloads() {
  const active=S.downloads.filter(d=>d.status==="downloading").length;
  const dirs=btn("dir-change","更改目录","settings")+btn("dir-open","打开目录","folder","","btn primary");
  screen.innerHTML=head("下载管理",S.downloads.length,dirs)+
    `<div class="download-path"><span class="truncate" title="${esc(S.downloadDir)}">${esc(S.downloadDir)}</span>
      ${active?`<b>${active} 首下载中</b>`:""}</div>`+
    (S.downloads.length?S.downloads.map(d=>{
      const busy=d.status==="downloading";
      const info=busy?`下载中 ${d.progress||0}% · ${d.speed?sizeText(d.speed)+"/s":"准备中"}`:
        d.status==="error"?d.message:d.exists? [d.source_label, technicalInfo(d), d.file_size,d.created_at].filter(Boolean).join("  ·  "):"本地文件已移动或删除";
      return `<div class="dl-row" ${keyAttr(d)} data-id="${esc(d.id)}">
        ${cover(d)}<div class="dl-info"><button class="truncate song-title" data-do="versions">${esc(d.song_name)} · ${esc(d.singers)}</button>
        <small class="truncate" title="${esc(info)}">${esc(info)}</small>
        ${busy?`<progress max="100" value="${Number(d.progress)||0}"></progress>`:""}</div>
        <div class="action-group">${!busy&&d.exists&&d.status==="done"?
          ib("local","播放本地文件","play")+ib("lyrics","歌词","lyrics")+ib("reveal","定位文件","folder"):""}
        ${d.status==="error"?ib("retry-dl","重新下载","refresh"):""}
        ${!busy?ib("remove-dl","移除记录，保留文件","x"):""}</div></div>`;
    }).join(""):empty("download","暂无下载记录","点击歌曲旁的下载按钮，保存平台允许下载的文件"));
}
let pollTimer, pollSerial=0;
export async function refreshDownloads() {
  const serial=++pollSerial;
  const data=await api("downloads");
  if(serial!==pollSerial)return;
  const previous=new Set(S.downloadJobs);
  const priorFiles=new Map(S.downloaded);
  mergeDownloads(data.downloads);
  S.downloadDir=data.download_dir;
  if(S.tab==="downloads")renderDownloads();
  for(const key of new Set([...priorFiles.keys(),...S.downloaded.keys()])) {
    const old=priorFiles.get(key), now=S.downloaded.get(key);
    if(old?.id!==now?.id || old?.total!==now?.total)emit("track",key);
  }
  emit("preferences");
  for(const d of S.downloads) {
    const k=fileKey(d.fav_key,d.quality||"auto");
    if(previous.has(k)&&!S.downloadJobs.has(k)&&!d.reported) {
      toast(d.status==="done"?"已下载 · "+d.song_name:d.message);
      previous.delete(k);
      emit("track",d.fav_key);
    }
  }
  libraryNav();
  clearTimeout(pollTimer);
  if(S.downloadJobs.size)pollTimer=setTimeout(()=>refreshDownloads().catch(e=>toast(e.message)),800);
}
const getDl=el=>S.downloads.find(d=>d.id===el.closest("[data-id]").dataset.id);
commands.local=(el,t)=>{
  const d=getDl(el);
  if(S.localVersions.get(t.fav_key)?.length>1)commands.selectLocal(t,d,false);
  return commands.playLocal(el,t,d);
};
commands.reveal=el=>post("reveal-file/"+encodeURIComponent(getDl(el).id));
commands["remove-dl"]=async el=>{
  const rec=getDl(el);
  await api("download/"+encodeURIComponent(rec.id),{method:"DELETE"});
  await refreshDownloads();
  toast("已移除记录，文件仍在本地");
};
commands["dir-open"]=()=>post("open-folder");
commands["dir-change"]=async()=>{
  if(window.pywebview?.api?.choose_download_dir) {
    const folder=await window.pywebview.api.choose_download_dir();
    if(folder)await refreshDownloads();
    return;
  }
  modal("更改下载目录",`<form id="dirForm"><input type="text" class="field" required value="${esc(S.downloadDir)}">
    <div class="dialog-actions">${btn("dismiss","取消")}<button class="btn primary">保存</button></div></form>`);
  id("dirForm").onsubmit=async e=>{
    e.preventDefault();
    try {await post("download-dir",{path:$("#dirForm input").value});dialog.close();await refreshDownloads();}
    catch(err){$("#dirForm input").setCustomValidity(err.message);$("#dirForm input").reportValidity();}
  };
  $("#dirForm input").oninput=e=>e.target.setCustomValidity("");
};
const starting=new Set();
commands["import-files"]=async el=>{
  if(!window.pywebview?.api?.choose_audio)return toast("请在桌面版中选择本地文件");
  el.disabled=true;
  try {
    const result=await window.pywebview.api.choose_audio();
    if(!result)return;
    S.locals=result.files;
    mergeDownloads(S.downloads);
    libraryNav();
    if(S.tab==="local")renderLibrary();
    toast(`新增 ${result.added} 首${result.errors?"，"+result.errors+" 个文件无法读取":""}`);
  } finally{el.disabled=false;}
};
commands["forget-file"]=(_,t)=>ask("从本地曲库移除？","这首歌将从收藏、歌单和播放队列移除，磁盘上的音频和歌词会保留。","移除",async()=>{
  const k=t.fav_key;
  await flush();
  await api("local-files/"+encodeURIComponent(t.id),{method:"DELETE"});
  S.locals=S.locals.filter(x=>x.fav_key!==k);
  S.favorites=S.favorites.filter(x=>x!==k);
  commands.forgetTrack(k);
  S.library.recent=S.library.recent.filter(x=>x!==k);
  S.library.playlists.forEach(list=>list.keys=list.keys.filter(x=>x!==k));
  S.downloaded.delete(k);
  S.tracks.delete(k);
  save();libraryNav();emit("render");
});
commands["show-file"]=(_,t)=>post("reveal-file/"+encodeURIComponent(t.id));
async function download(t,quality) {
  const k=fileKey(t.fav_key,quality);
  const d=spec(t,quality).local;
  if(d)return post("reveal-file/"+encodeURIComponent(d.id));
  if(starting.has(k)||S.downloadJobs.has(k))return toast("正在下载这首歌曲");
  starting.add(k);
  try {
    const actual=await resolve(t,quality);
    await post("download",{token:actual.token,quality});
    toast("开始下载 · "+t.song_name);
    S.downloadJobs.add(k);
    emit("track",t.fav_key);
    await refreshDownloads();
  } finally{starting.delete(k);}
}
commands.download=(_,t)=>download(t,qualityOf(t));
commands["retry-dl"]=(_,t)=>download(t,qualityOf(t));

commands.settings=()=>{
  const l=S.library;
  const opt=(key,title,active)=>`<option value="${key}" ${active===key?"selected":""}>${esc(title)}</option>`;
  const custom=Object.values(l.overrides).some(v=>v!=="auto") || Object.keys(l.local_choices||{}).length;
  modal("播放设置",`<div class="setting-row"><div><strong>自动音质</strong>
    <p>优先使用本地文件。有多种可用音质时，歌曲旁会显示下拉箭头。</p></div>
    ${custom?btn("reset-qualities","恢复自动"):""}</div>
    <p class="note">≈ 为曲库参考大小。播放或下载后显示实际大小，文件可能比参考值更大或更小。</p>
    <label class="setting-row"><div><strong>记住播放位置</strong><p>重启后按播放继续收听，不会自动播放。</p></div>
    <input id="resumeChoice" type="checkbox" ${l.resume?"checked":""}></label>
    <div class="setting-row"><strong>界面外观</strong><select id="themeChoice" aria-label="界面外观">
    ${[["light","浅色"],["dark","深色"],["system","跟随系统"]].map(([k,v])=>opt(k,v,l.theme)).join("")}</select></div>
    <div class="keys"><h3>快捷键</h3>${[["播放 / 暂停","空格"],["定位搜索框","Ctrl + K"],
       ["上一首 / 下一首","Ctrl + ← / →"],["歌词","L"],["静音","M"],["播放队列","Q"]].map(([text,key])=>
         `<span>${text} <kbd>${key}</kbd></span>`).join("")}</div>
    <div class="dialog-actions">${btn("dismiss","完成",null,"","btn primary")}</div>`,"settings-dialog");
  id("themeChoice").onchange=e=>{l.theme=e.target.value;theme();save();};
  id("resumeChoice").onchange=e=>{l.resume=e.target.checked;if(!l.resume)l.position=0;save();emit("preferences");};
};
commands["reset-qualities"]=el=>{
  S.library.overrides={};S.library.local_choices={};S.library.quality="auto";
  mergeDownloads(S.downloads);
  save();emit("preferences");emit("track");
  el.disabled=true;el.textContent="已恢复自动";
};
commands.theme=()=>{
  S.library.theme=document.documentElement.dataset.theme==="dark"?"light":"dark";
  theme();save();
};
