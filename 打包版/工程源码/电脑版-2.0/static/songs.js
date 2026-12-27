import {S, audio, track, liked, qualityNames, qualityTags, esc, source, icon, btn, ib, cover,
  commands, keyAttr, spec, fileKey, qualityOf, save, pop, modal, emit, on, sizeText, toast,
  canChoose, onlineChoices, technicalInfo} from "./core.js";

export function singerLinks(t) {
  const credits=t.artists?.length?t.artists:t.artist?[t.artist]:[];
  if (credits.length) return credits.map((a,i)=>`<button data-do="artist" data-idx="${i}"
    title="查看${esc(a.name)}的${esc(source(a.source||t.source)?.short)}主页">${esc(a.name)}</button>`).join(" / ");
  return t.singers && t.singers!=="未知歌手"
    ? `<button data-do="find-artist" title="搜索歌手">${esc(t.singers)}</button>` : "未知歌手";
}
export const favoriteButton = t => ib("like",liked(t.fav_key)?"取消收藏":"收藏",liked(t.fav_key)?"liked":"heart",
  `aria-pressed="${liked(t.fav_key)}"`,liked(t.fav_key)?"liked":"");

function sizeBadge(t) {
  const choice=qualityOf(t);
  const info=spec(t);
  const local=info.local;
  const clickable=canChoose(t);
  const tag=info.actual ? (info.ext||"文件") : qualityTags[choice] || "自动";
  const key=fileKey(t.fav_key,choice);
  const err=S.errors.get(key);
  const caption=local ? ["本地",local.bits?local.bits+" bit":"",local.sample_rate?local.sample_rate/1000+" kHz":""].filter(Boolean).join(" · ")
    :info.actual?"实际文件":info.reference?"曲库参考"+(info.ext?" · "+info.ext:""):"大小待确认";
  const tip=err || [local?"本地文件 · "+technicalInfo(local):info.actual?"本次返回的文件":
    info.reference?"曲库参考值，实际文件可能更大或更小":"平台未提供大小",
    clickable?local?"点击切换本地版本":"点击选择音质":""].filter(Boolean).join(" · ");
  const element=clickable?"button":"div";
  return `<${element} class="quality-cell ${err?"has-error":""}" title="${esc(tip)}" ${clickable?'data-do="quality" aria-label="选择音质或版本"':""}>
    <span class="quality-line"><span class="quality-badge" data-level="${esc(local?.bits>=24?"hires":choice)}">${esc(tag)}${clickable?icon("down",11):""}</span>
      <span class="size">${esc(info.text)}</span></span>
    <small class="quality-note truncate">${esc(caption)}</small></${element}>`;
}
function row(t,n) {
  const k=t.fav_key, sid=t.source, platform=source(sid);
  const active=S.playing?.key===k;
  const file=fileKey(k,qualityOf(t));
  const busy=S.resolving.has(file)||S.loading===k;
  const playing=active && !audio.paused;
  const saving=S.downloadJobs.has(file);
  const downloaded=spec(t).local;
  const problem=S.errors.get(file);
  return `<article class="song-row ${active?"active":""}" ${keyAttr(t)} data-n="${n}">
    <div class="song-main">
      <button class="play-cover" data-do="play" title="${playing?"暂停":"播放"} · ${esc(t.song_name)}">
        ${cover(t)}
        <span class="play-film ${busy||playing?"visible":""}">${busy?'<span class="spinner"></span>':icon(playing?"pause":"play",17)}</span>
      </button>
      <div class="song-text">
        <div class="song-top"><button class="song-title truncate" data-do="versions" title="${esc(t.song_name)} · 查找其他平台版本">${esc(t.song_name)}</button>
          ${problem ? `<span class="warning" title="${esc(problem)}">!</span>` : ""}
          ${downloaded?`<span class="local-tick" title="已保存在本地">${icon("check",12)}</span>`:""}
        </div>
        <div class="song-by truncate" title="${esc(t.singers)}">${singerLinks(t)}</div>
      </div>
    </div>
    <span class="album truncate" title="${esc(t.album)}">${esc(t.album || "单曲")}</span>
    <span class="platform" data-platform="${esc(sid)}" title="${esc(platform?.label||t.source_label)}">${esc(t.source_label||"本地")}</span>
    ${sizeBadge(t)}
    <time>${esc(S.files.get(file)?.duration || t.duration || "--:--")}</time>
    <div class="song-actions">
      ${favoriteButton(t)}
      ${t.source==="LocalMusicClient"?ib("show-file","定位文件","folder"):saving?'<span class="spinner"></span>':ib("download",downloaded?"查看已下载的文件":"下载",downloaded?"folder":"download")}
      ${ib("more","更多操作","more")}
    </div>
  </article>`;
}
export function songList(items, offset=0) {
  return `<section class="song-list" aria-label="歌曲列表">
    <div class="song-head"><span>歌曲 / 歌手</span><span class="album">专辑</span><span>平台</span>
      <span>音质 / 大小</span><span>时长</span><span>操作</span></div>
    ${items.map((t,i)=>row(t,i+offset)).join("")}</section>`;
}
export function playButtons(items) {
  if (!items.length) return "";
  return `<div class="action-group">${btn("play-all","播放全部","play","","btn primary")}
    ${ib("add-all","全部加入队列","add","","bordered")}</div>`;
}
export function visibleSongs() {
  return Array.from(document.querySelectorAll("#content .song-row")).map(x=>track(x.dataset.key)).filter(Boolean);
}
on("track",key=>{
  for (const el of document.querySelectorAll("#content .song-row")) {
    if (!key || el.dataset.key===key) {
      const t=track(el.dataset.key);
      if (t) el.outerHTML=row(t,Number(el.dataset.n));
    }
  }
});

commands["audio-info"]=(_,t)=>{
  const info=spec(t), local=info.local;
  const label=local?"本地文件":info.actual?"实际文件":"曲库参考";
  const details=[["歌曲",t.song_name],["来源",t.source_label],["格式",info.ext],
    [label+"大小",info.text],["时长",local?.duration||t.duration],
    ["位深",local?.bits?local.bits+" bit":""],["采样率",local?.sample_rate?local.sample_rate/1000+" kHz":""],
    ["平均码率",local?.kbps?"约 "+local.kbps+" kbps":""],["文件",local?.filename]];
  const note=local?"位深和采样率取自文件头。":info.actual?"文件保存后可能因标签和封面略有变化。":
    "曲库参考值仅供估算。自动模式使用平台实际返回的文件，大小可能更大或更小。";
  modal(label+"信息",details.filter(([,v])=>v).map(([k,v])=>
    `<div class="setting-row"><small>${k}</small><strong class="truncate" title="${esc(v)}">${esc(v)}</strong></div>`).join("")+
    `<p class="note">${esc(note)}</p>`,"file-dialog");
};

function optionRow(value,label,description,size,selected,t,action="choose-quality") {
  return `<button class="quality-option" data-do="${action}" ${keyAttr(t)} data-quality="${esc(value)}" aria-pressed="${selected===value}">
    <span class="choice-caption"><b>${esc(label)}</b><small class="truncate" title="${esc(description)}">${esc(description)}</small></span>
    <span class="choice-size">${esc(size)}</span>${selected===value?icon("check",15):'<i></i>'}</button>`;
}
commands.quality=(el,t)=>{
  t ||= track(S.playing?.key || S.library.current);
  if (!canChoose(t)) return;
  const files=S.localVersions.get(t.fav_key);
  let rows;
  if (files?.length>1) {
    const selected=S.downloaded.get(t.fav_key).id;
    rows=files.map(f=>optionRow(f.id,technicalInfo(f),f.filename,sizeText(f.total),selected,t,"choose-local")).join("");
  } else {
    const selected=qualityOf(t), auto=spec(t,"auto");
    rows=optionRow("auto","自动",auto.actual?"本次返回的文件":"按平台实际返回为准",auto.actual?auto.text:"",selected,t)
      +onlineChoices(t).reverse().map(q=>optionRow(q.id,q.label,technicalInfo(q),sizeText(q.bytes),selected,t)).join("");
  }
  pop(el,`<div class="pop-title"><b>${files?"切换本地版本":"选择音质"}</b><small>${esc(t.source_label)}</small></div>
    <p class="pop-song truncate">${esc(t.song_name)}</p>${rows}`,"quality-pop");
};

commands.selectLocal=(t,file,replay=true)=>{
  if (!file || file.fav_key!==t.fav_key || !S.localVersions.get(t.fav_key)?.includes(file))return;
  S.library.local_choices[t.fav_key]=file.id;
  S.downloaded.set(t.fav_key,file);
  save();
  emit("track",t.fav_key);
  if(!replay)return;
  if(S.playing?.key===t.fav_key && S.playing.actual?.id!==file.id)commands.replayQuality(t);
  else toast(technicalInfo(file)+" · "+sizeText(file.total));
};
commands["choose-local"]=(el,t)=>commands.selectLocal(t,S.localVersions.get(t.fav_key)?.find(f=>f.id===el.dataset.quality));
commands["choose-quality"]=(el,t)=>{
  const q=el.dataset.quality;
  if (!canChoose(t) || (q!=="auto" && !onlineChoices(t).some(v=>v.id===q)))return;
  const before=qualityOf(t);
  if (q==="auto")delete S.library.overrides[t.fav_key];
  else S.library.overrides[t.fav_key]=q;
  const after=qualityOf(t);
  save();
  emit("track",t.fav_key);
  if ((S.playing?.key===t.fav_key || S.loading===t.fav_key) && (before!==after || S.playing?.quality!==after)) {
    commands.replayQuality(t);
  } else toast(`${t.song_name} · ${qualityNames[after]}`);
};
commands.more=(el,t)=>{
  const key=keyAttr(t);
  const entry=(a,text,ic,cls="")=>btn(a,text,ic,key,"menu-item "+cls);
  pop(el,`${entry("play-next","下一首播放","next")}${entry("add-queue","加入播放队列","add")}
    ${entry("to-list","添加到歌单","list")}<hr>${entry("lyrics","查看歌词","lyrics")}
    ${entry("audio-info","音质与文件信息","sound")}
    ${entry("versions","查找其他平台版本","source")}${entry("find-artist","搜索歌手","mic")}
    ${S.tab==="playlist"?'<hr>'+entry("remove-from-list","从歌单移除","trash","danger"):""}
    ${S.tab==="local"?'<hr>'+entry("forget-file","从本地曲库移除","trash","danger"):""}`);
};
