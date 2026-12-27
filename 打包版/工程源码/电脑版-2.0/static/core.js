import {icon} from "./icons.js";
export {icon};

export const $ = selector => document.querySelector(selector);
export const id = key => document.getElementById(key);
export const esc = (v) => String(v ?? "").replace(/[&<>"']/g, c => ({
  "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"
})[c]);
export const norm = t => String(t || "").normalize("NFKC").toLowerCase().replace(/\s+/g,"");
export const fmtTime = seconds => {
  if (!Number.isFinite(+seconds) || +seconds < 0) return "00:00";
  const t = Math.floor(+seconds);
  const parts = [Math.floor(t / 60) % 60, t % 60];
  if (t >= 3600) parts.unshift(Math.floor(t / 3600));
  return parts.map(n=>String(n).padStart(2,"0")).join(":");
};
export function sizeText(bytes) {
  if (!bytes || bytes < 0) return "待确认";
  if (bytes >= 1073741824) return (bytes/1073741824).toFixed(2) + " GB";
  return bytes >= 1048576 ? (bytes/1048576).toFixed(2) + " MB" : Math.ceil(bytes/1024) + " KB";
}
export const audio = id("audio");
export const viewport = id("viewport");
export const screen = id("content");
export const commands = Object.create(null);
export const S = {
  sources:[], library:{}, tracks:new Map(), favorites:[], downloads:[], downloaded:new Map(), locals:[],
  downloadDir:"", history:[], resolving:new Map(), files:new Map(), tab:"search", listId:"",
  playing:null, loading:"", downloadJobs:new Set(), errors:new Map(), ready:false,
  localVersions:new Map(), unavailable:new Set()
};
export const source = sid => S.sources.find(o => o.id === sid);
export const track = key => S.tracks.get(key);
export const liked = key => S.favorites.includes(key);
export const qualityNames = {auto:"自动", standard:"标准", high:"高品质", lossless:"无损", hires:"Hi-Res"};
export const qualityTags = {auto:"自动", standard:"标准", high:"HQ", lossless:"SQ", hires:"Hi-Res"};

export function remember(t, saved=false) {
  if (!t?.fav_key) return;
  const key=t.fav_key;
  const row=track(key)||{};
  const platform=t.source || key.split(":")[0];
  const values={...t, source:platform, source_label:t.source_label||source(platform)?.short||"本地"};
  if (saved) {
    delete values.token;
    delete values.selectable_qualities;
    Object.assign(row, {...values, ...row});
  } else Object.assign(row, values);
  S.tracks.set(key, row);
  return row;
}
export const allTracks = keys => keys.map(track).filter(Boolean);
export const fileKey = (key, quality) => key+"#"+quality;
export function onlineChoices(t) {
  if (!t.token || S.downloaded.has(t.fav_key)) return [];
  return (t.qualities||[]).filter(q=>t.selectable_qualities?.includes(q.id)
    && !S.unavailable.has(fileKey(t.fav_key,q.id)));
}
export function canChoose(t) {
  if (!t) return false;
  return (S.localVersions.get(t.fav_key)?.length||0)>1 || onlineChoices(t).length>1;
}
export function qualityOf(t) {
  const level=S.library.overrides[t.fav_key];
  if (!level || level==="auto") return "auto";
  const choices=onlineChoices(t);
  return choices.length>1 && choices.some(q=>q.id===level) ? level : "auto";
}
export function technicalInfo(file) {
  return [file.ext,file.bits?file.bits+" bit":"",file.sample_rate?(file.sample_rate/1000)+" kHz":"",
    file.kbps && !file.bits ? file.kbps+" kbps":""].filter(Boolean).join(" · ");
}
export function spec(t, level=qualityOf(t)) {
  const local = S.downloaded.get(t.fav_key);
  if (local && level==="auto") {
    return {bytes:local.total, text:sizeText(local.total), ext:local.ext,
      id:local.actual_quality || "", local, actual:true};
  }
  const cached=S.files.get(fileKey(t.fav_key,level));
  const actual=cached || (level==="auto" && t.token && t.pending===false && t.requested_quality==="auto" ? t:null);
  if (actual) {
    return {bytes:actual.file_size_bytes, ext:actual.ext, text:actual.file_size_bytes ? sizeText(actual.file_size_bytes) : actual.file_size || "待确认",
      id:actual.actual_quality, actual:true};
  }
  const opts = t.qualities || [];
  const ref = level === "auto" ? opts.reduce((best,q)=>!best||q.bytes>best.bytes?q:best,null) : opts.find(x=>x.id===level);
  if (ref) return {...ref, reference:true, text:(level==="auto"||ref.estimated ? "≈" : "") + sizeText(ref.bytes)};
  if (t.file_size_bytes && t.source==="LocalMusicClient") return {text:sizeText(t.file_size_bytes), bytes:t.file_size_bytes, ext:t.ext};
  return {text:"待确认",bytes:0,ext:""};
}
export function cover(t, cls="") {
  let url = t.cover_proxy || "";
  if (!url && (t.cover || t.cover_url)) url="/api/cover?url="+encodeURIComponent(t.cover||t.cover_url);
  if (!url.startsWith("/api/cover?")&&!url.startsWith("/api/artwork/local-")) url="";
  return `<span class="art ${cls}">${icon("disc",22)}${url?`<img alt="" decoding="async" data-art="${esc(url)}">`:""}</span>`;
}

// Leave connections available for search, lyrics and player commands, even
// when a long list of covers is loading from the same loopback host.
function watchArt() {
  const waiting=new Set(), loaded=new Set();
  let active=0;
  function pump() {
    for (const img of waiting) {
      if(active>=3)return;
      waiting.delete(img);
      if(!img.isConnected)continue;
      ++active;
      const finish=()=>{
        if(img.naturalWidth) {
          if(loaded.size>300)loaded.delete(loaded.values().next().value);
          loaded.add(img.dataset.art);
        }
        --active;
        img.onload=img.onerror=null;
        pump();
      };
      img.onload=img.onerror=finish;
      img.src=img.dataset.art;
    }
  }
  const observer=new IntersectionObserver(entries=>{
    for(const {target:img,isIntersecting} of entries){
      if(isIntersecting){
        observer.unobserve(img);
        if(loaded.has(img.dataset.art))img.src=img.dataset.art;
        else waiting.add(img);
      }
    }
    pump();
  },{rootMargin:"100px 0px"});
  const visit=(node,add)=>{
    if(node.nodeType!==1)return;
    const images=node.matches("img[data-art]")?[node]:node.querySelectorAll("img[data-art]");
    for(const img of images){
      if(add&&!img.hasAttribute("src")){
        if(loaded.has(img.dataset.art))img.src=img.dataset.art;
        else observer.observe(img);
      } else if(!add){
        observer.unobserve(img);
        waiting.delete(img);
      }
    }
  };
  new MutationObserver(changes=>{
    for(const {addedNodes,removedNodes} of changes) {
      for(const node of removedNodes)visit(node,false);
      for(const node of addedNodes)visit(node,true);
    }
  }).observe(document.body,{childList:true,subtree:true});
}
export function btn(action,label,ic="",attr="",cls="btn") {
  return `<button type="button" class="${cls}" data-do="${action}" ${attr}>${ic?icon(ic,16):""}${esc(label)}</button>`;
}
export const ib = (action,label,ic,attr="",cls="") =>
  `<button type="button" title="${esc(label)}" aria-label="${esc(label)}" class="icon-btn ${cls}" data-do="${action}" ${attr}>${icon(ic)}</button>`;
export const keyAttr = t => `data-key="${esc(t.fav_key)}"`;
export const empty = (ic, heading, desc="", action="") => `<div class="empty"><span>${icon(ic,32)}</span>
  <strong>${esc(heading)}</strong><p>${esc(desc)}</p>${action}</div>`;
export const loading = (msg="正在加载…") => `<div class="placeholder"><span class="spinner"></span>${esc(msg)}</div>`;
export const emit = (name, detail) => document.dispatchEvent(new CustomEvent("tl:"+name, {detail}));
export const on = (name, fn) => document.addEventListener("tl:"+name, e=>fn(e.detail));

let toastTimer;
export function toast(msg) {
  const box=id("toast");
  box.textContent=String(msg || "操作失败");
  box.hidden=false;
  clearTimeout(toastTimer);
  toastTimer=setTimeout(()=>box.hidden=true,3100);
}

export async function api(url, options={}) {
  const r=await fetch("/api/"+url,options);
  let data;
  try {data=await r.json();} catch {throw new Error("服务连接异常，请稍后重试");}
  if (!r.ok) {
    const err=new Error(data.error || "请求失败");
    err.status=r.status;
    err.code=data.code;
    throw err;
  }
  return data;
}
export const post = (endpoint,data={},extra={}) => api(endpoint,{
  method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data), ...extra
});
let pending=false, timer, saving;
export function save() {
  if (!S.ready) return;
  pending=true;
  clearTimeout(timer);
  timer=setTimeout(flush,100);
}
export async function flush() {
  if (saving) await saving;
  if (!pending || !S.ready) return;
  pending=false;
  saving=post("library",S.library).catch(err=>{
    pending=true;
    toast("保存失败 · "+err.message);
  }).finally(()=>saving=null);
  await saving;
}
export function theme() {
  const dark=S.library.theme==="dark" || (S.library.theme==="system" && matchMedia("(prefers-color-scheme:dark)").matches);
  document.documentElement.dataset.theme=dark?"dark":"light";
  id("theme").innerHTML=icon(dark?"sun":"moon");
  id("theme").title=dark?"切换浅色":"切换深色";
}
export async function ensure(t) {
  if (t.token) return t;
  return remember(await post("reopen",{key:t.fav_key}));
}
export async function resolve(t, quality=qualityOf(t)) {
  const k=fileKey(t.fav_key,quality);
  if (!S.resolving.has(k)) {
    S.errors.delete(k);
    const task=(async()=>{
      await ensure(t);
      const lookup=()=>post(`resolve/${encodeURIComponent(t.token)}?quality=${quality}`);
      let result;
      try {result=await lookup();}
      catch (err) {
        if (err.status!==404) throw err;
        delete t.token;
        await ensure(t);
        result=await lookup();
      }
      S.files.set(k,result);
      return result;
    })().catch(e=>{
      if (quality!=="auto" && (e.code==="quality_unavailable" || e.status===422)) {
        S.unavailable.add(k);
        S.files.delete(k);
        if (!canChoose(t) || S.library.overrides[t.fav_key]===quality) {
          delete S.library.overrides[t.fav_key];
          save();
        }
      }
      S.errors.set(k,e.message);
      throw e;
    }).finally(()=>{
      S.resolving.delete(k);
      emit("track",t.fav_key);
    });
    S.resolving.set(k,task);
    emit("track",t.fav_key);
  }
  return S.resolving.get(k);
}

const popup=id("popover");
let anchor;
export const dialog=id("dialog");
export function closePop() {
  popup.hidden=true;
  popup.replaceChildren();
  anchor?.removeAttribute("aria-expanded");
  anchor=null;
}
export function pop(target, html, className="") {
  id("toast").hidden=true;
  const rect=target.getBoundingClientRect();
  const same=target===anchor;
  closePop();
  if (same) return;
  anchor=target;
  target.setAttribute("aria-expanded","true");
  popup.className=className;
  popup.innerHTML=html;
  popup.hidden=false;
  const box=popup.getBoundingClientRect();
  const left=Math.max(8,Math.min(innerWidth-box.width-9,rect.right-box.width));
  const top=rect.bottom+box.height+10<innerHeight ? rect.bottom+6 : Math.max(6,rect.top-box.height-6);
  Object.assign(popup.style,{left:left+"px",top:top+"px"});
}
export function modal(title,html,cls="") {
  closePop();
  dialog.className=cls;
  dialog.innerHTML=`<div class="dialog-top"><h2>${esc(title)}</h2>${ib("dismiss","关闭","x")}</div>${html}`;
  if (!dialog.open) dialog.showModal();
}
export function ask(title, note, label, ok) {
  modal(title,`<p class="note">${esc(note)}</p><div class="dialog-actions">${btn("dismiss","取消")}
    <button id="accept" class="btn primary">${esc(label)}</button></div>`,"small-dialog");
  id("accept").onclick=()=>{
    dialog.close();
    Promise.resolve(ok()).catch(e=>toast(e.message));
  };
}
commands.dismiss=()=>dialog.close();
export function wire() {
  watchArt();
  document.addEventListener("error",e=>{
    if(e.target instanceof HTMLImageElement) e.target.remove();
  },true);
  document.addEventListener("click",e=>{
    const target=e.target.closest("[data-do]");
    if (!popup.hidden && target!==anchor && (!popup.contains(e.target) || target)) closePop();
    if (!target || target.disabled) return;
    const fn=commands[target.dataset.do];
    if (!fn) return;
    const key=target.closest("[data-key]")?.dataset.key;
    Promise.resolve().then(()=>fn(target,track(key),e)).catch(err=>{if(err.name!=="AbortError") toast(err.message);});
  });
  window.addEventListener("resize",closePop);
  viewport.addEventListener("scroll",closePop,{passive:true});
  document.addEventListener("keydown",e=>{
    if(e.key==="Escape"&&!popup.hidden){e.preventDefault();closePop();}
  });
  dialog.addEventListener("click",e=>{
    if(e.target===dialog && (e.clientX<dialog.offsetLeft || e.clientX>dialog.offsetLeft+dialog.offsetWidth ||
      e.clientY<dialog.offsetTop || e.clientY>dialog.offsetTop+dialog.offsetHeight))dialog.close();
  });
  matchMedia("(prefers-color-scheme:dark)").addEventListener("change",theme);
  window.addEventListener("pagehide",()=>{
    if(pending && S.ready) navigator.sendBeacon("/api/library",new Blob([JSON.stringify(S.library)],{type:"application/json"}));
  });
}
