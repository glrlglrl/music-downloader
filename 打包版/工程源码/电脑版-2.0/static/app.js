import {iconsInit} from "./icons.js";
import {S,$,id,viewport,screen,api,commands,wire,remember,theme,closePop,dialog,empty,
  btn,toast,flush,on,emit} from "./core.js";
import {initCatalog,renderCatalog,cancelCatalog,syncToolbar,loadCatalog} from "./catalog.js";
import {mergeDownloads,refreshDownloads,renderLibrary,renderNav} from "./library.js";
import {initPlayer,hideQueue} from "./player.js";
import {renderLyrics,stopLyrics} from "./lyrics.js";

const back=[],forward=[];
const home=()=>({tab:"search",mode:"home"});
let searchPage=home();
function render(){
  if(S.tab==="search")renderCatalog();
  else if(S.tab==="lyrics")renderLyrics();
  else renderLibrary();
}
function enter(page) {
  closePop();hideQueue();stopLyrics();
  if(dialog.open)dialog.close();
  if(S.page)S.page.scroll=viewport.scrollTop;
  if(S.page!==page)cancelCatalog();
  S.page=page;S.tab=page.tab;S.listId=page.id||"";
  if(page.tab==="search")searchPage=page;
  screen.className=page.tab==="lyrics"?"lyrics-view":"";
  id("back").disabled=back.length===0;
  id("forward").disabled=forward.length===0;
  renderNav();syncToolbar(page);
  if(page.tab==="search"&&page.needsLoad)loadCatalog(page);
  else render();
  viewport.scrollTop=page.scroll||0;
  if(page.tab==="downloads")refreshDownloads().catch(e=>toast(e.message));
  if(page.tab==="history")api("history").then(data=>{
    S.history=data.history;
    if(S.page===page)renderLibrary();
  }).catch(e=>toast(e.message));
}
commands.go=page=>{
  if(S.page===page)return;
  if(S.page)back.push(S.page);
  if(back.length>35)back.shift();
  forward.length=0;
  enter(page);
};
commands.nav=el=>{
  const {tab,id}=el.dataset;
  if(tab==="search")return commands.go(S.tab==="search"?home():searchPage);
  if(tab===S.tab&&id===S.page.id){viewport.scrollTop=0;return;}
  commands.go({tab,id});
};
commands.back=()=>{if(back.length){forward.push(S.page);enter(back.pop());}};
commands.forward=()=>{if(forward.length){back.push(S.page);enter(forward.pop());}};
commands.close=async()=>{
  commands.checkpoint();
  await flush();
  if(window.pywebview?.api)await window.pywebview.api.close();
  else window.close();
};
commands.minimize=()=>window.pywebview?.api?.minimize();
commands.maximize=()=>window.pywebview?.api?.toggle_maximize();
on("render",render);

function shortcuts() {
  document.addEventListener("keydown",e=>{
    if(e.defaultPrevented||e.isComposing||dialog.open||!S.ready)return;
    const k=e.key.toLowerCase();
    const ctrl=e.ctrlKey||e.metaKey;
    const editing=e.target.matches('input,select,textarea,[contenteditable="true"]');
    let name="";
    if(k==="escape") {
      if(!id("overlay").hidden)hideQueue();
      else if(editing) e.target.blur();
      else if(S.tab==="lyrics")commands.back();
      return;
    }
    if(k==="k"&&ctrl)name="focus";
    else if(e.altKey && k==="arrowleft")name="back";
    else if(e.altKey && k==="arrowright")name="forward";
    else if(editing)return;
    else if(ctrl&&k==="arrowleft")name="previous";
    else if(ctrl&&k==="arrowright")name="next";
    else if(!ctrl&&!e.altKey)name=({" ":"toggle",l:"lyrics",m:"mute",q:"queue"})[k];
    if(!name||!commands[name])return;
    if(k===" " && e.target.matches("button:focus-visible"))return;
    e.preventDefault();
    if(!e.repeat)commands[name]();
  });
  $(".drag-strip").ondblclick=commands.maximize;
}

async function boot(){
  iconsInit();
  wire();
  try {
    const data=await api("bootstrap");
    S.sources=data.sources;
    S.downloadDir=data.download_dir;
    S.history=data.history;
    S.library=data.library;
    S.locals=data.locals||[];
    for (const t of Object.values(S.library.tracks))remember(t,true);
    delete S.library.tracks;
    S.favorites=data.favorites.map(t=>remember(t,true)?.fav_key).filter(Boolean);
    mergeDownloads(data.downloads);
    S.ready=true;
    theme();initCatalog();initPlayer();shortcuts();enter(searchPage);
    if(S.downloadJobs.size)await refreshDownloads();
  } catch(err) {
    console.error(err);
    screen.innerHTML=empty("refresh","暂时无法打开曲库",err.message,btn("retry-app","重新加载","refresh"));
    commands["retry-app"]=()=>location.reload();
  }
}
boot();
