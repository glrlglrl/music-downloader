import {S,$,id,commands,audio,track,cover,keyAttr,btn,ib,icon,empty,esc,fmtTime,save,toast,
  on,emit,qualityOf,qualityTags,qualityNames,spec,resolve,closePop,ask} from "./core.js";
import {visibleSongs, favoriteButton} from "./songs.js";

let intent=0, seeking=false, resumeVolume=.75;
let shuffleBag=[], played=[];
const overlay=id("overlay");
const queue=()=>S.library.queue;
const nowKey=()=>S.playing?.key || S.library.current;
const now=()=>track(nowKey());
const currentTime=()=>Number.isFinite(audio.currentTime)?audio.currentTime:0;
function checkpoint(force=false) {
  const l=S.library;
  if (!S.playing || l.current!==S.playing.key || !audio.duration || !l.resume || audio.seeking) return;
  const next=audio.ended || audio.duration-currentTime()<2 ? 0 : Math.floor(currentTime());
  if (next!==l.position && (force || Math.abs(next-l.position)>=45)) {
    l.position=next;
    save();
  }
}
commands.checkpoint=()=>checkpoint(true);
const fill=(slider,n)=>slider.style.setProperty("--fill",Math.min(100,Math.max(0,n))+"%");
function setVolume(v) {
  audio.volume=Math.max(0,Math.min(1,v));
  if(audio.volume>0) resumeVolume=audio.volume;
  id("volume").value=audio.volume;
  fill(id("volume"),audio.volume*100);
  id("mute").innerHTML=icon(audio.volume?"volume":"muted");
  id("mute").title=audio.volume?"静音 · M":"取消静音 · M";
  S.library.volume=audio.volume;
}
function updateClock() {
  if (seeking) return;
  const total=Number.isFinite(audio.duration)?audio.duration:0;
  const elapsed=total ? currentTime():(!S.playing && S.library.resume ? S.library.position : 0);
  const length=total || Number(now()?.seconds);
  const pct=length?elapsed*100/length:0;
  id("elapsed").textContent=fmtTime(elapsed);
  id("duration").textContent=total?fmtTime(total):(now()?.duration||"00:00");
  id("seek").value=pct;
  id("seek").disabled=!total;
  fill(id("seek"),pct);
}
function paintPlayer() {
  const t=now();
  const actual=S.playing?.actual;
  const quality=t?(S.playing?.quality||qualityOf(t)):"auto";
  const choice=actual?.actual_quality || quality;
  const label=actual?.ext || qualityTags[choice] || "自动";
  const display=t?.source==="LocalMusicClient"?t.ext:actual?.actual_quality?qualityTags[choice]:label;
  id("current").innerHTML=t?`<div class="mini-info" ${keyAttr(t)}>
    <button class="mini-art" data-do="lyrics" title="查看歌词">${cover(t)}</button>
    <div><button class="mini-title truncate" data-do="versions" title="${esc(t.song_name)} · 查找其他版本">${esc(t.song_name)}</button>
    <button class="mini-artist truncate" data-do="find-artist">${esc(t.singers)}</button></div>
    ${favoriteButton(t)}</div>`:
    `<div class="mini-info">${cover({},"silent")}<div><b>尚未播放</b><small>选择一首歌曲开始</small></div></div>`;
  id("currentQuality").textContent=t?display:qualityTags[S.library.quality];
  id("currentQuality").title=t?[qualityNames[quality],actual?.ext,actual?.file_size].filter(Boolean).join(" · "):"设置默认音质";
  id("lyricsButton").disabled=!t;
  id("toggle").innerHTML=S.loading?'<span class="spinner"></span>':icon(audio.paused?"play":"pause",19);
  id("toggle").title=S.loading?"停止加载":!S.playing&&S.library.position?
    "从 "+fmtTime(S.library.position)+" 继续播放":audio.paused?"播放 · 空格":"暂停 · 空格";
  id("queueButton").querySelector("small").textContent=queue().length;
  const repeat=$('[data-do="repeat"]'), shuffle=$('[data-do="shuffle"]');
  const mode=S.library.repeat;
  repeat.innerHTML=icon(mode==="one"?"one":mode==="all"?"repeat":"sequence");
  repeat.title={off:"顺序播放",all:"列表循环",one:"单曲循环"}[mode];
  repeat.classList.toggle("accent",mode!=="off");
  shuffle.classList.toggle("accent",S.library.shuffle);
  shuffle.setAttribute("aria-pressed",S.library.shuffle);
  shuffle.title=S.library.shuffle?"关闭随机播放":"随机播放";
  $('#player [data-do="previous"]').disabled=!queue().length;
  $('#player [data-do="next"]').disabled=!queue().length;
  if (!overlay.hidden) drawQueue();
  updateClock();
  emit("player");
}

function add(keys, next=false) {
  const q=queue(), unique=[...new Set(keys.filter(k=>!!track(k)))];
  if (next) {
    const k=unique[0];
    if(!k || k===nowKey()) return 0;
    if(q.includes(k)) q.splice(q.indexOf(k),1);
    if(q.length>=500) return 0;
    q.splice(q.indexOf(nowKey())+1,0,k);
    if(S.library.shuffle) shuffleBag=[k,...shuffleBag.filter(x=>x!==k)];
    save();paintPlayer();return 1;
  }
  const add=unique.filter(k=>!q.includes(k)).slice(0,500-q.length);
  q.push(...add);
  if (add.length) {shuffleBag=[];save();paintPlayer();}
  return add.length;
}
function rememberPlayed(t) {
  const key=t.fav_key;
  S.library.current=key;
  S.library.recent=[key,...S.library.recent.filter(v=>v!==key)].slice(0,100);
  save();
  emit("recent");
}

async function start(t, opts={}) {
  if (!t) return;
  if(t.source==="LocalMusicClient" && !S.downloaded.has(t.fav_key))return toast("本地文件已移动或删除，请重新添加");
  const key=t.fav_key;
  const quality=qualityOf(t);
  const seq=++intent;
  const old=S.playing;
  const wasLoading=S.loading;
  S.loading=key;
  paintPlayer();
  if(wasLoading)emit("track",wasLoading);
  emit("track",key);
  try {
    const local=opts.local || spec(t,quality).local;
    const actual=local || await resolve(t,quality);
    if(seq!==intent) return;
    const same=old?.key===key;
    const saved=!old && S.library.resume && S.library.current===key && !opts.restart ? S.library.position : 0;
    const resume=opts.keepTime && same ? currentTime():saved;
    const playOnReady=!opts.keepTime || !same || !audio.paused;
    const url=local?"/api/local-audio/"+encodeURIComponent(local.id):
      `/api/stream/${encodeURIComponent(actual.token)}?quality=${quality}`;
    if(!queue().includes(key) && queue().length>=500) queue().shift();
    if(!queue().includes(key)) {queue().push(key);shuffleBag=[];}
    S.playing={key,url,quality,actual};
    S.library.current=key;
    S.library.position=resume;
    S.loading="";
    seeking=false;
    audio.src=url;
    if(resume>0)audio.addEventListener("loadedmetadata",()=>{
      if(seq===intent && Number.isFinite(audio.duration) && resume<audio.duration-1)audio.currentTime=resume;
    },{once:true});
    if(playOnReady) {
      try {await audio.play();}
      catch (e) {
        if(seq===intent && e.name!=="AbortError") toast("播放失败，请换一个音质或版本");
        return;
      }
    }
    if(seq!==intent)return;
    save();
    emit("track",old?.key||key);
  } catch(e) {
    if(seq!==intent)return;
    if (opts.keepTime && old?.key===key) {
      S.library.overrides[key]=old.quality;
      save();
      toast(e.message+"，已保留原音质");
    } else toast(e.message);
  } finally {
    if(seq===intent) {
      S.loading="";
      paintPlayer();
      emit("track",key);
      if(old && old.key!==key)emit("track",old.key);
    }
  }
}
function cancelLoading() {
  const k=S.loading;
  ++intent;
  S.loading="";
  paintPlayer();
  if(k)emit("track",k);
}
function stop() {
  const old=nowKey();
  ++intent;
  S.loading="";
  S.playing=null;
  S.library.current="";
  S.library.position=0;
  seeking=false;
  audio.pause();
  audio.removeAttribute("src");
  audio.load();
  paintPlayer();
  emit("track",old);
  save();
}
async function toggle() {
  if(S.loading)return cancelLoading();
  if(!S.playing||audio.error) {
    const t=now() || track(queue()[0]) || visibleSongs()[0];
    if(t) return start(t);
    return toast("先搜索歌曲，或从收藏和歌单中选择");
  }
  if(!audio.paused)audio.pause();
  else {
    try {await audio.play();}
    catch {toast("无法继续播放，请切换其他版本");}
  }
}
function advance(direction, automatic=false) {
  if(!queue().length)return;
  if(automatic&&S.library.repeat==="one") {
    audio.currentTime=0;
    audio.play().catch(()=>toast("无法重复播放"));
    return;
  }
  if(automatic&&S.loading)return;
  const current=nowKey(), keys=queue();
  let index=keys.indexOf(current);
  let next;
  if(S.library.shuffle && keys.length>1) {
    if(direction<0) next=played.pop();
    if(!keys.includes(next)) {
      if(!shuffleBag.length) {
        shuffleBag=keys.filter(k=>k!==current);
        for(let i=shuffleBag.length-1;i>0;--i) {
          const j=Math.floor(Math.random()*(i+1));
          [shuffleBag[i],shuffleBag[j]]=[shuffleBag[j],shuffleBag[i]];
        }
      }
      next=shuffleBag.shift();
      if(current) played=[...played.slice(-499),current];
    }
  } else {
    index+=direction;
    if(automatic && index>=keys.length && S.library.repeat==="off")return;
    next=keys[(index+keys.length)%keys.length];
  }
  return start(track(next));
}

function drawQueue() {
  const list=queue().map(track).filter(Boolean);
  const y=id("queueRows")?.scrollTop||0;
  id("drawer").innerHTML=`<div class="drawer-top"><h2>播放队列 <small>${list.length}</small></h2>
    ${list.length?btn("clear-queue","清空",null,"","link"):""}${ib("queue","关闭队列","x")}</div>
    <div id="queueRows">${list.length ? list.map((t,i)=>`<div class="q-row ${t.fav_key===nowKey()?"active":""}" ${keyAttr(t)}>
      <button class="q-play" data-do="play">${cover(t)}
      <span><strong class="truncate">${esc(t.song_name)}</strong><small class="truncate">${esc(t.singers)} · ${esc(t.source_label)}</small></span></button>
      ${ib("move-up","上移","up",i===0?"disabled":"")}
      ${ib("move-down","下移","down",i===list.length-1?"disabled":"")}
      ${ib("take-out","移出队列","x")}</div>`).join(""):empty("queue","队列是空的","在歌曲的更多菜单中加入队列")}</div>`;
  id("queueRows").scrollTop=y;
}
export function hideQueue(){overlay.hidden=true;}
commands.queue=()=>{
  if(!overlay.hidden)return hideQueue();
  closePop();overlay.hidden=false;
  drawQueue();
  $("#queueRows .active")?.scrollIntoView({block:"nearest"});
};
function reorder(t,delta) {
  const q=queue(), i=q.indexOf(t.fav_key);
  if(i<0||i+delta<0||i+delta>=q.length)return;
  q.splice(i,1);q.splice(i+delta,0,t.fav_key);
  drawQueue();save();
}
commands["move-up"]=(_,t)=>reorder(t,-1);
commands["move-down"]=(_,t)=>reorder(t,1);
commands["take-out"]=(_,t)=>{
  const q=queue(),i=q.indexOf(t.fav_key);
  if(i<0)return;
  q.splice(i,1);
  shuffleBag=[];played=[];
  if (t.fav_key===S.loading)cancelLoading();
  if (t.fav_key===nowKey()) {
    const active=!audio.paused;
    stop();
    if (q.length && active) start(track(q[i%q.length]));
  }
  paintPlayer();save();
};
commands.forgetTrack=k=>{
  if(S.loading===k || nowKey()===k)stop();
  S.library.queue=queue().filter(key=>key!==k);
  shuffleBag=[];played=[];
  paintPlayer();
};
commands["clear-queue"]=()=>ask("清空播放队列？","当前播放也会停止，歌单和收藏会保留。","清空",()=>{
  S.library.queue=[];shuffleBag=[];played=[];stop();
});
commands["play-all"]=()=>{
  const songs=visibleSongs();
  if(!songs.length)return;
  S.library.queue=[...new Set(songs.map(t=>t.fav_key))].slice(0,500);
  shuffleBag=[];played=[];
  save();start(songs[0],{restart:true});
};
commands["add-all"]=()=>{
  const n=add(visibleSongs().map(t=>t.fav_key));
  toast(n?`已加入 ${n} 首歌曲`:queue().length>=500?"队列已满":"歌曲已在队列中");
};
commands["add-queue"]=(_,t)=>toast(add([t.fav_key])?"已加入播放队列":queue().length>=500?"队列已满":"歌曲已在队列中");
commands["play-next"]=(_,t)=>toast(add([t.fav_key],true)?"已设为下一首":queue().length>=500?"队列已满":"正在播放这首歌");
commands.play=(_,t)=>t.fav_key===S.loading?cancelLoading():S.playing?.key===t.fav_key?toggle():start(t);
commands.playLocal=(_,t,record)=>S.playing?.actual?.id===record.id?toggle():start(t,{local:record});
commands.replayQuality=t=>start(t,{keepTime:true});
commands.toggle=toggle;
commands.previous=()=>advance(-1);
commands.next=()=>advance(1);
commands.repeat=()=>{
  S.library.repeat={off:"all",all:"one",one:"off"}[S.library.repeat];
  save();paintPlayer();toast($('[data-do="repeat"]').title);
};
commands.shuffle=()=>{
  S.library.shuffle=!S.library.shuffle;shuffleBag=[];played=[];
  save();paintPlayer();toast(S.library.shuffle?"随机播放已开启":"随机播放已关闭");
};
commands.mute=()=>{setVolume(audio.volume?0:resumeVolume);save();};

export function initPlayer() {
  setVolume(S.library.volume);
  paintPlayer();
  overlay.onclick=e=>{if(e.target===overlay)hideQueue();};
  id("volume").oninput=e=>{setVolume(+e.target.value);save();};
  id("seek").oninput=e=>{
    seeking=true;
    fill(e.target,e.target.value);
    id("elapsed").textContent=fmtTime(audio.duration*e.target.value/100);
  };
  id("seek").onchange=e=>{
    if(Number.isFinite(audio.duration))audio.currentTime=audio.duration*e.target.value/100;
    seeking=false;
    updateClock();
  };
  id("seek").onpointercancel=()=>{seeking=false;updateClock();};
  audio.ontimeupdate=()=>{updateClock();checkpoint();};
  audio.addEventListener("seeked",()=>checkpoint(true));
  audio.addEventListener("pause",()=>checkpoint(true));
  audio.onloadedmetadata=updateClock;
  audio.onplay=audio.onpause=()=>{
    paintPlayer();
    if(nowKey())emit("track",nowKey());
  };
  audio.onplaying=()=>{if(now()){rememberPlayed(now());emit("playing-track",now());}};
  audio.onended=()=>advance(1,true);
  audio.onerror=()=>{
    if(!S.playing)return;
    toast("当前文件无法播放，请尝试其他音质或版本");
    paintPlayer();
  };
  on("favorite",paintPlayer);
  on("preferences",paintPlayer);
}
