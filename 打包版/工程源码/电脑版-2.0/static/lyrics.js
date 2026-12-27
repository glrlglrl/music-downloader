import {S,$,id,audio,screen,commands,track,emit,on,ensure,esc,api,keyAttr,cover,btn,ib,
  fmtTime,toast,loading,empty} from "./core.js";
import {favoriteButton,singerLinks} from "./songs.js";

let index=-1, delay=0, request;
function sync(force=false) {
  if(S.tab!=="lyrics"||!id("lines"))return;
  const p=S.page, box=id("lines");
  const current=S.playing?.key===p.item.fav_key;
  const playing=current&&!audio.paused;
  const target=current&&p.lines?.[0]?.time!=null?p.lines.findLastIndex(l=>l.time<=audio.currentTime):-1;
  if(!force && target===index)return;
  box.children[index]?.classList.remove("sung");
  index=target;
  const line=box.children[index];
  if(line) {
    line.classList.add("sung");
    if(performance.now()>=delay)box.scrollTo({
      top:line.offsetTop+(line.offsetHeight-box.clientHeight)/2,
      behavior:force||!playing?"instant":"smooth"
    });
  }
}
function actions() {
  if(S.tab!=="lyrics"||!id("lyricsControls"))return;
  const t=S.page.item;
  const playing=S.playing?.key===t.fav_key&&!audio.paused;
  id("lyricsControls").innerHTML=btn("play",S.loading===t.fav_key?"停止加载":playing?"暂停":"播放",playing?"pause":"play","","btn primary")+
    favoriteButton(t)+ib("more","更多","more");
  sync();
}
export function stopLyrics() {
  request?.abort();
  request=null;
}
export async function renderLyrics(refresh=false) {
  stopLyrics();
  const p=S.page, t=p.item;
  const abort=request=new AbortController();
  index=-1;delay=0;
  screen.innerHTML=`<div class="lyrics-top">${btn("back","返回","left","","link")}<b>歌词</b>${ib("reload-lyrics","重新加载歌词","refresh")}</div>
    <div class="lyrics-layout" ${keyAttr(t)}>
    <section class="lyric-album">${cover(t,"big")}
      <button class="lyric-title truncate" data-do="versions" title="查找其他平台版本">${esc(t.song_name)}</button>
      <p class="truncate">${singerLinks(t)}</p>
      <small class="truncate">${esc(t.album)} · ${esc(t.source_label)}</small>
      <div class="action-group" id="lyricsControls"></div>
      ${btn("versions","查找其他平台版本",null,"","link")}</section>
    <div id="lines" tabindex="0" aria-label="歌词内容">${loading("正在查找歌词…")}</div></div>`;
  actions();
  const box=id("lines");
  try {
    if(!p.lines || refresh) {
      if(!t.token && !S.downloaded.get(t.fav_key) && !S.favorites.includes(t.fav_key))await ensure(t);
      const data=await api("lyrics?"+new URLSearchParams({key:t.fav_key,refresh:+refresh}),{signal:abort.signal});
      if(abort.signal.aborted)return;
      p.lines=data.lines;
    }
    if(!p.lines?.length) {
      box.innerHTML=empty("lyrics","此版本暂无歌词","可以尝试其他平台版本");
      return;
    }
    box.classList.add("has-lines");
    box.innerHTML=p.lines.map((l,i)=>l.time==null?`<p>${esc(l.text)}</p>`:
      `<button data-do="seek-to" data-i="${i}" title="跳转至 ${fmtTime(l.time)}">${esc(l.text)}</button>`).join("");
    for(const type of ["wheel","touchstart","pointerdown"])box.addEventListener(type,()=>delay=performance.now()+4200,{passive:true});
    sync(true);
  }catch(e){if(!abort.signal.aborted)box.innerHTML=empty("lyrics","歌词加载失败",e.message,btn("reload-lyrics","重试"));}
}
commands["seek-to"]=el=>{
  if(S.playing?.key!==S.page.item.fav_key||!audio.duration)return toast("请先播放这首歌，再点击歌词跳转");
  delay=0;audio.currentTime=Math.min(audio.duration,S.page.lines[+el.dataset.i].time);
  sync(true);
};
commands["reload-lyrics"]=()=>renderLyrics(true);
commands.lyrics=(_,t)=>{
  t ||= track(S.playing?.key||S.library.current);
  if(!t)return toast("请先选择一首歌曲");
  if(S.tab==="lyrics"&&S.page.item===t)return commands.back();
  commands.go({tab:"lyrics",item:t,follow:t.fav_key===(S.playing?.key||S.library.current)});
};
on("playing-track",t=>{
  if(S.tab!=="lyrics")return;
  const p=S.page;
  if(p.item.fav_key===t.fav_key){p.follow=true;return;}
  if(!p.follow)return;
  p.item=t;
  p.lines=null;
  renderLyrics();
});
on("player",actions);
on("favorite",actions);
audio.addEventListener("timeupdate",()=>sync());
audio.addEventListener("seeked",()=>sync(true));
window.addEventListener("resize",()=>sync(true));
