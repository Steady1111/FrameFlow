'use strict';
const $ = id => document.getElementById(id);
let source, reference, isRef=false, page=0, clips=[], pos=-1, past=[], future=[], dragging;
let draftState={draft:null,items:[],work:'',pos:-1};
let toastTimer;
function notify(message){
  $('status').textContent=message;
  $('toast').textContent=message;
  $('toast').showPopover();
  clearTimeout(toastTimer);
  toastTimer=setTimeout(()=>$('toast').hidePopover(),4500);
}
function action(id, fn){
  $(id).onclick=async()=>{try{await fn()}catch(e){notify(e.message)}};
}
async function api(cmd, data, title){
  const begin=Date.now();
  $('task').textContent=title;
  $('clock').textContent='请稍候…';
  $('toast').hidePopover();
  $('busy').showModal();
  const timer=setInterval(()=>$('clock').textContent='已用 '+Math.floor((Date.now()-begin)/1000)+' 秒 · 请保持窗口打开',1000);
  try{
    const res=await fetch(cmd,{method:'POST',headers:{'Content-Type':'application/json','X-Studio':'1'},body:JSON.stringify(data)});
    if(!res.ok)throw Error('请检查本地服务是否运行');
    const r=await res.json();
    if(r.error)throw Error(r.error);
    return r;
  }finally{clearInterval(timer);$('busy').close()}
}
$('busy').oncancel=e=>e.preventDefault();
for(const dialog of document.querySelectorAll('dialog:not(#busy)')){
  const close=document.createElement('button');
  close.className='close';close.textContent='×';close.title='关闭';
  close.onclick=()=>dialog.close();dialog.prepend(close);
}
for(const b of document.querySelectorAll('[data-dialog]'))b.onclick=()=>{
  if(b.dataset.dialog==='planBox')$('json').value=JSON.stringify(plan(),null,2);
  $(b.dataset.dialog).showModal();
};
for(const b of document.querySelectorAll('[data-dir],[data-file],[data-out]'))b.onclick=async()=>{
  try{
    const kind=Object.keys(b.dataset)[0];
    const r=await api('choose',{kind},'请在系统窗口中选择');
    if(r.path)$(b.dataset[kind]).value=r.path;
  }catch(e){notify(e.message)}
};
function fields(...keys){return Object.fromEntries(keys.map(k=>[k,$(k).value.trim()]))}
const time=n=>[Math.floor(n/60),Math.floor(n%60)].map(x=>String(x).padStart(2,'0')).join(':');
const total=()=>clips.reduce((s,c)=>s+c.duration,0);
const plan=()=>({size:$('size').value.split('×').map(Number),clips});
function payload(p=plan()){return {folder:source?.folder,plan:p,...fields('audio','fps','codec')}}
function requireClips(){if(!clips.length)throw Error('请先用 ＋ 将候选镜头加入序列')}
function save(){
  if(!source)return;
  try{
    localStorage.setItem('draft:'+source.folder,JSON.stringify({...plan(),...fields('fps','audio')}));
    $('save').textContent='草稿已存于本机';
  }catch{$('save').textContent='请手动保存剪辑单'}
}
function show(url,caption){
  const v=$('video');v.pause();v.hidden=!url;$('empty').hidden=!!url;
  if(url){v.src=url;v.play().catch(()=>{})}
  else{v.removeAttribute('src');v.load()}
  $('caption').textContent=caption;
}
$('video').onerror=()=>{if($('video').hasAttribute('src'))notify('无法播放预览，请使用支持 H.264 的浏览器')};
function viewTab(ref){
  isRef=ref;page=0;$('filter').value='';$('search').value='';
  $('raw').classList.toggle('active',!ref);$('ref').classList.toggle('active',ref);cards();
}
action('raw',()=>viewTab(false));action('ref',()=>viewTab(true));
action('ingest',async()=>{
  const r=await api('ingest',{...fields('source','work'),resume:$('resume').checked},'正在登记素材');
  $('stats').textContent='新增 '+r.indexed+' · 复用 '+r.reused+' · 失败 '+r.failed;
});
async function importMedia(cmd,ref){
  const r=await api(cmd,{...fields('source','work','folder','step','config'),ref,force:$('force').checked,resume:$('resume').checked,verbose:$('verbose').checked},cmd==='open'?'正在打开':cmd==='selects'?'自动拉片 · 分析并合成审片串片':'正在生成候选拼图');
  document.body.classList.remove('start');
  if(ref)reference=r;
  else{
    $('music').value='';$('output').value='';
    source=r;source.map=new Map(r.items.map(item=>[item.id,item]));
    $('folder').value=r.folder;localStorage.setItem('lastFolder',r.folder);
    $('project').textContent=r.items[0].name+'  /  '+r.folder.split(/[\\/]/).pop();$('project').title=r.folder;
    $('prompt').value='';past=[];future=[];clips=[];pos=-1;
    const saved=localStorage.getItem('draft:'+r.folder);
    if(saved){
      const draft=JSON.parse(saved);
      if(draft.clips.every(c=>source.map.has(c.id))){
        $('fps').value=draft.fps||'30';$('audio').value=draft.audio||'keep';clips=draft.clips;$('size').value=draft.size.join('×');pos=clips.length-1;
      }
    }
    draw();
  }
  $('importer').close();viewTab(ref);
  if(r.report){
    const stats=r.report;
    clips=r.items.filter(i=>i.status==='selected').map(i=>({id:i.id,offset:0,duration:i.length}));
    pos=clips.length-1;draw();save();
    const summary='精选 '+stats.selected_duration_s+' / '+stats.total_duration_s+' 秒 · 待复核 '+stats.status_counts.review+' · 失败 '+(stats.failed_assets+stats.ingest_failed_assets);
    show(r.reel,'审片串片 · '+summary);
    $('reel').title=r.review;
    notify(summary+' · 审片文件 '+r.review);return;
  }
  notify('已载入 '+r.items.length+' 个候选镜头');
  await previewItem(r.items[0],ref);
}
action('selects',()=>importMedia('selects',false));
action('reel',()=>show(source.reel,'审片串片 · '+source.review));
$('filter').onchange=()=>{page=0;cards()};
action('scan',()=>importMedia('scan',false));action('reference',()=>importMedia('reference',true));
action('open',()=>importMedia('open',false));action('openRef',()=>importMedia('open',true));
function thumb(item,label){
  const b=document.createElement('button');b.className='thumb';b.title=item.name+' · '+item.start.toFixed(2)+'s';
  if(item.board){
    b.style.backgroundImage='url('+item.board+')';
    b.style.backgroundSize='331.25% 622.222%';
    b.style.backgroundPosition='56.76% '+(item.row*224/1128*100)+'%';
  }
  if(item.thumb){
    const img=new Image();img.loading='lazy';img.alt='';img.src=item.thumb;b.append(img);
    b.title=item.relpath+' · '+item.reason;
  }
  const id=document.createElement('span');id.textContent='#'+item.id;
  const info=document.createElement('small');info.textContent=label;b.append(id,info);return b;
}
function cards(){
  const pool=isRef?reference:source;
  const q=$('search').value.toLowerCase().trim();
  $('filter').hidden=!pool?.items[0]?.status;$('reel').hidden=!pool?.reel;
  const items=(pool?.items||[]).filter(i=>(!$('filter').value||i.status===$('filter').value)&&(!q||(i.relpath||i.name).toLowerCase().includes(q)||'#'+i.id===q));
  const root=$('cards');root.replaceChildren();$('total').textContent=items.length+' 个候选';
  $('boards').disabled=!pool?.boards.length;
  $('pages').hidden=items.length<=36;$('prev').disabled=!page;$('next').disabled=(page+1)*36>=items.length;
  $('page').textContent=(page+1)+' / '+Math.ceil(items.length/36);
  if(!items.length){
    const empty=document.createElement('p');empty.textContent=pool?'没有匹配的镜头':isRef?'导入满意的成片，按秒查看参考画面':'导入视频后，在这里挑选镜头';root.append(empty);
  }
  for(const item of items.slice(page*36,page*36+36)){
    const card=document.createElement('div');card.className='card';
    const b=thumb(item,item.length.toFixed(1)+'s');
    b.onclick=()=>previewItem(item,isRef).catch(e=>notify(e.message));
    const title=document.createElement('small');title.textContent=time(item.start)+'　'+item.name;
    if(item.status){
      const label={selected:'精选',review:'复核',rejected:'排除'}[item.status]||item.status;
      title.textContent=label+' · '+time(item.start)+' '+item.relpath;
      title.title=item.reason;
    }
    card.append(b,title);
    if(!isRef){
      const bar=document.createElement('div');bar.className='bar';
      const plus=document.createElement('button');plus.textContent='+';plus.className='plus';plus.title='加入下方旧剪辑序列';
      plus.onclick=()=>change([...clips,{id:item.id,offset:0,duration:item.length}],clips.length);
      bar.append(plus);
      if(draftState.draft&&item.asset_id){
        const rp=document.createElement('button');rp.textContent='替换';rp.title='替换当前选中的草稿镜头';
        rp.onclick=()=>replaceOrInsert(item,'replace').catch(e=>notify(e.message));
        const ip=document.createElement('button');ip.textContent='插入';ip.title='插入到当前选中的草稿镜头之后';
        ip.onclick=()=>replaceOrInsert(item,'insert').catch(e=>notify(e.message));
        bar.append(rp,ip);
      }
      card.append(bar);
    }
    root.append(card);
  }
}
$('search').oninput=()=>{page=0;cards()};
action('prev',()=>{page--;cards()});action('next',()=>{page++;cards()});
action('boards',()=>{
  $('images').replaceChildren();
  for(const url of (isRef?reference:source).boards){
    const img=new Image();img.loading='lazy';img.src=url;
    const a=document.createElement('a');a.href=url;a.download='board_'+url.slice(6)+'.jpg';a.append(img);$('images').append(a);
  }
  $('gallery').showModal();
});
async function previewItem(item,ref=false,clip=null){
  const r=await api('clip',{folder:(ref?reference:source).folder,ref,plan:{clips:[clip||{id:item.id,duration:item.length}]}},'准备镜头预览');
  if(item.reason)notify(item.reason);
  show(r.url,(ref?'参考片':'镜头')+' #'+item.id+' · '+item.name+' · '+time(item.start+(clip?.offset||0)));
}
function change(next,selection){
  if(dragging!==undefined)dragging=null;
  past.push({clips,pos});if(past.length>80)past.shift();future=[];
  clips=next;pos=selection;draw();save();
}
function historyMove(from,to){
  to.push({clips,pos});({clips,pos}=from.pop());draw();save();
}
action('undo',()=>historyMove(past,future));action('redo',()=>historyMove(future,past));
action('clear',()=>change([],-1));
function move(from,to){
  if(from===to||to<0||to>=clips.length)return;
  const next=clips.slice();next.splice(to,0,...next.splice(from,1));change(next,to);
}
action('left',()=>move(pos,pos-1));action('right',()=>move(pos,pos+1));
action('remove',()=>change(clips.filter((_,i)=>i!==pos),Math.min(pos,clips.length-2)));
function draw(){
  $('summary').textContent=clips.length+' 个镜头　·　'+total().toFixed(2)+' 秒';
  $('undo').disabled=!past.length;$('redo').disabled=!future.length;$('clear').disabled=!clips.length;
  $('track').replaceChildren();
  clips.forEach((clip,i)=>{
    const item=source.map.get(clip.id), b=thumb(item,clip.duration.toFixed(2)+'s');
    b.draggable=true;b.classList.toggle('selected',pos===i);
    b.ondragstart=e=>{dragging=i;e.dataTransfer.setData('text/plain',String(i))};b.ondragover=e=>e.preventDefault();
    b.ondrop=e=>{e.preventDefault();if(Number.isInteger(dragging))move(dragging,i)};
    b.ondragend=()=>{dragging=null};
    b.onclick=()=>{pos=i;draw();previewItem(item,false,clip).catch(e=>notify(e.message))};
    $('track').append(b);
  });
  if(pos>=0){const track=$('track'), item=track.children[pos];
    const offset=item.getBoundingClientRect().left-track.getBoundingClientRect().left;
    if(offset<0||offset+item.offsetWidth>track.clientWidth)track.scrollLeft+=offset-8;
  }
  $('format').textContent=$('size').value+' · '+$('fps').value+' FPS';
  $('trim').hidden=pos<0;$('none').hidden=pos>=0;$('number').textContent=pos>=0?'第 '+(pos+1)+' 段':'';
  if(pos<0)return;
  const c=clips[pos],item=source.map.get(c.id);
  $('clipName').textContent='#'+c.id+' · '+item.name;
  $('range').textContent='原片 '+item.start.toFixed(2)+'s 起 · 可用 '+item.length.toFixed(3)+'s';
  for(const id of ['start','end','inSlider','outSlider'])$(id).max=item.length;
  $('start').value=$('inSlider').value=c.offset;
  $('end').value=$('outSlider').value=Number((c.offset+c.duration).toFixed(5));
  $('left').disabled=!pos;$('right').disabled=pos===clips.length-1;
}
for(const [a,b] of [['start','inSlider'],['end','outSlider']]){
  $(a).oninput=()=>$(b).value=$(a).value;$(b).oninput=()=>$(a).value=$(b).value;
}
action('reset',()=>{$('start').value=$('inSlider').value=0;$('end').value=$('outSlider').value=$('end').max});
action('apply',async()=>{
  const offset=$('start').valueAsNumber,end=$('end').valueAsNumber;
  if(!(offset>=0&&end>offset&&end<=Number($('end').max)))throw Error('请检查入点和出点，范围必须位于镜头内');
  const clip={id:clips[pos].id,offset,duration:end-offset};
  change(clips.map((c,i)=>i===pos?clip:c),pos);
  await previewItem(source.map.get(clip.id),false,clip);
});
$('audio').onchange=$('fps').onchange=$('size').onchange=()=>{draw();save()};
action('play',async()=>{
  requireClips();const r=await api('preview',{...payload(),...fields('music')},'正在合成整片预览');
  show(r.url,'整片预览 · '+total().toFixed(2)+' 秒');
});
action('brief',async()=>{
  if(!source)throw Error('请先扫描素材');
  const r=await api('brief',{folder:source.folder,...fields('request','template')},'生成本地提示词');
  $('prompt').value=r.prompt;
});
action('copy',async()=>{await navigator.clipboard.writeText($('prompt').value);notify('提示词已复制')});
$('jsonFile').onchange=async e=>{if(e.target.files[0])$('json').value=await e.target.files[0].text()};
action('load',async()=>{
  if(!source)throw Error('请先扫描素材');
  const p=JSON.parse($('json').value);
  await api('validate',payload(p),'校验剪辑单');
  $('size').value=(p.size||[1080,1920]).join('×');
  change(p.clips.map(c=>({id:String(c.id),offset:Number(c.offset??0),duration:Number(c.duration)})),0);
  $('planBox').close();notify('已导入剪辑单');
});
action('download',()=>{
  requireClips();const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob([JSON.stringify(plan(),null,2)],{type:'application/json'}));
  a.download='plan.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
});
action('check',async()=>{
  requireClips();await api('validate',payload(),'校验剪辑单');notify('校验通过 · '+clips.length+' 个镜头');
});
action('export',()=>{
  requireClips();$('spec').textContent=$('size').value+' · '+$('fps').value+' FPS · '+total().toFixed(2)+' 秒';
  $('outputBox').showModal();
});
action('render',async()=>{
  const r=await api('render',{...payload(),...fields('output','music')},'正在导出成片');
  $('outputBox').close();show(r.url,'成片 · '+r.output);notify('已导出 '+r.output);
});
$('folder').value=localStorage.getItem('lastFolder')||'';
$('restore').open=!!$('folder').value;
cards();draw();

// ---------- M2/M3 草稿工作流：一键粗剪、版本化编辑、补找与正式导出 ----------
const workDir=()=>$('work').value.trim();
const tc=us=>{const s=Math.max(0,us)/1e6;return time(s)+'.'+String(Math.floor(s%1*1000)).padStart(3,'0')};
const draftVideo=$('draftVideo');
function resetDraftVideo(){
  closeStrip();
  draftVideo.pause();delete draftVideo.dataset.candidate;
  draftVideo.onloadedmetadata=draftVideo.ontimeupdate=null;
  draftVideo.removeAttribute('src');draftVideo.load();draftVideo.hidden=true;
  $('draftCaption').textContent='';
}
$('draftBox').addEventListener('close',resetDraftVideo);
function previewClip(at){
  resetDraftVideo();
  $('adjustPanel').hidden=false;$('playDraft').hidden=false;
  $('playDraft').textContent='返回整片';
  const {draft,items,pos}=draftState,c=draft.clips[pos],item=items[pos];
  if(!item?.url){notify('原片缺失或离线：'+(item?.relpath||c.asset_id));return}
  const v=draftVideo,start=c.in_us/1e6,end=c.out_us/1e6;
  $('video').pause();
  $('draftCaption').textContent='当前镜头 '+c.clip_id+' · '+tc(c.in_us)+' – '+tc(c.out_us);
  v.hidden=false;
  v.onloadedmetadata=()=>{v.currentTime=at==null?start:at/1e6;v.play().catch(()=>{})};
  v.ontimeupdate=()=>{
    if(v.currentTime>=end){v.pause();if(v.currentTime>end)v.currentTime=end}
    else if(v.currentTime<start-0.001)v.currentTime=start;
  };
  v.src=item.url;
}
async function loadDraft(work,keepPos=-1){
  const r=await api('draft',{work},'正在读取草稿');
  resetDraftVideo();
  $('adjustPanel').hidden=true;$('playDraft').hidden=true;
  $('resumeDraft').hidden=!r.draft;
  $('resumeDraft').title=work;
  if(work!==draftState.work||!draftState.draft){
    if(r.draft){
      $('draftSize').value=r.draft.profile.size.join('×');
      $('draftFps').value=String(r.draft.profile.fps_num);
    }
    $('findList').replaceChildren();$('findList').hidden=true;$('draftOutput').value='';
  }
  draftState={draft:r.draft,items:r.items||[],work,pos:-1};
  if(r.draft&&keepPos>=0&&r.draft.clips.length)draftState.pos=Math.min(keepPos,r.draft.clips.length-1);
  localStorage.setItem('ff.work',work);
  recordRecent(work);
  renderDraft();
  cards();
}
$('resumeDraft').hidden=!localStorage.getItem('ff.work');
async function resumeReview(){
  const work=workDir()||localStorage.getItem('ff.work');
  if(!work){$('projectBox').showModal();renderRecent();return}
  await loadDraft(work);
  $('draftBox').showModal();
  if(draftState.draft?.clips.length)await playWhole();
}
action('openDraft',resumeReview);
action('resumeDraft',resumeReview);

function currentAnchor(){
  const {draft,pos,playback}=draftState;
  const us=Math.max(0,Math.round((draftVideo.currentTime||0)*1e6));
  if(pos>=0){
    const c=draft.clips[pos];
    return [pos,Math.max(c.in_us,Math.min(us,c.out_us-1))];
  }
  if(!playback)return anchorAt(draft,us);
  const frame=Math.floor(draftVideo.currentTime*playback.fps_num/playback.fps_den);
  const seg=playback.segments.find(s=>frame<s.end_frame)||playback.segments.at(-1);
  const i=draft.clips.findIndex(c=>c.clip_id===seg.clip_id);
  if(i<0)throw Error('当前预览与草稿不一致，请重新打开');
  const offset=Math.round(Math.max(0,frame-seg.first_frame)*1e6*playback.fps_den/playback.fps_num);
  return [i,Math.min(draft.clips[i].out_us-1,seg.src_in_us+offset)];
}
async function playWhole(result=null,focusId=null){
  const state=draftState;
  if(!state.draft?.clips.length)return;
  const candidate=result?.report?.saved_as==='candidate';
  resetDraftVideo();$('video').pause();
  state.pos=-1;state.playback=null;
  $('adjustPanel').hidden=true;$('findList').hidden=true;
  $('exportSettings').open=false;
  renderDraft();
  $('playDraft').hidden=false;
  $('playDraft').textContent='重试预览';
  $('draftCaption').textContent='预览不可用时可重试，或点击「调整这里」检查镜头。';
  const r=result||await api('preview_draft',{work:state.work,revision:state.draft.revision},'正在准备整片预览');
  if(state!==draftState||!$('draftBox').open)return;
  if(!candidate&&r.revision!==state.draft.revision)throw Error('草稿已更新，请重新打开');
  state.playback=r;
  if(candidate){
    draftVideo.dataset.candidate='1';
    for(const id of ['original','adjustHere','draftExport','draftUndo','draftRedo'])$(id).disabled=true;
  }
  $('playDraft').hidden=!candidate;
  $('playDraft').textContent=candidate?'返回已保存的草稿':'返回整片';
  $('draftCaption').textContent=candidate?'候选稿试看 · 已保存的草稿保持不变。返回草稿后可编辑和导出。':'正在审片 · 播放到想改的地方，点「看原片」或「调整这里」。';
  const seg=r.segments.find(s=>s.clip_id===focusId);
  draftVideo.hidden=false;
  draftVideo.onloadedmetadata=()=>{
    if(seg)draftVideo.currentTime=seg.first_frame*r.fps_den/r.fps_num;
    draftVideo.play().catch(()=>{});
  };
  draftVideo.src=r.preview;
}
action('playDraft',()=>playWhole(null,draftState.draft?.clips[draftState.pos]?.clip_id));
action('adjustHere',()=>{
  const [i,at]=currentAnchor();
  $('adjustPanel').hidden=false;draftState.pos=i;renderDraft();previewClip(at);
  $('draftTrack').children[i].scrollIntoView({block:'nearest',inline:'center'});
});
function renderDraft(){
  const d=draftState.draft,box=$('draftTrack');box.replaceChildren();
  $('draftInfo').textContent=d?('草稿修订 r'+d.revision+' · '+d.clips.length+' 段 · '+
    (d.clips.reduce((s,c)=>s+c.out_us-c.in_us,0)/1e6).toFixed(2)+' 秒 · '+d.profile.size.join('×')+
    ' @'+d.profile.fps_num+'fps'):'尚未生成草稿，请先点击「一键生成粗剪」。';
  $('original').disabled=!d?.clips.length;
  $('draftUndo').disabled=!d;$('draftRedo').disabled=!d;
  $('draftExport').disabled=$('draftFind').disabled=$('adjustHere').disabled=!d?.clips.length;
  $('draftEditor').hidden=draftState.pos<0;
  if(!d||$('adjustPanel').hidden)return;
  d.clips.forEach((c,i)=>{
    const b=document.createElement('button');b.className='thumb'+(draftState.pos===i?' selected':'');
    const item=draftState.items[i]||{};
    b.draggable=true;
    b.textContent=(c.clip_id||('c'+(i+1)))+' '+(item.relpath||c.asset_id).split(/[\\/]/).pop()+
      (c.locked?' 🔒':'')+' · '+(c.section||'');
    if(item.thumb){
      const img=new Image();img.loading='lazy';img.src=item.thumb;img.alt='';img.draggable=false;
      const title=document.createElement('small');title.textContent=b.textContent;
      b.replaceChildren(img,title);
    }
    b.title=(c.reason||'')+' · 原片 '+tc(c.in_us)+' - '+tc(c.out_us)+'（可拖拽排序）';
    b.onclick=()=>{draftState.pos=i;renderDraft();previewClip()};
    b.ondragstart=e=>{e.dataTransfer.setData('text/plain',String(i))};
    b.ondragover=e=>{e.preventDefault()};
    b.ondrop=async e=>{
      e.preventDefault();
      const from=Number(e.dataTransfer.getData('text/plain'));
      if(!(from>=0&&from<d.clips.length)||from===i)return;
      const moving=d.clips[from];
      const extra=from<i?{after:c.clip_id}:{before:c.clip_id};
      draftOp('move',{clip_id:moving.clip_id,...extra}).catch(err=>notify(err.message));
    };
    box.append(b);
  });
  const valid=draftState.pos>=0&&draftState.pos<d.clips.length;
  $('dLeft').disabled=!valid||draftState.pos===0;
  $('dRight').disabled=!valid||draftState.pos>=d.clips.length-1;
  if(!valid){draftState.pos=-1;$('draftEditor').hidden=true;return}
  const c=d.clips[draftState.pos],item=draftState.items[draftState.pos]||{};
  $('dLock').textContent=c.locked?'解锁':'锁定';
  $('draftEditor').hidden=false;
  $('draftClipInfo').textContent=(c.clip_id||'')+' · '+(item.relpath||'')+' · 原片 '+tc(c.in_us)+' - '+tc(c.out_us)+' · '+(c.reason||'');
  $('dIn').value=0;$('dOut').value=((c.out_us-c.in_us)/1e6).toFixed(3);
  $('dIn').max=$('dOut').max=((c.out_us-c.in_us)/1e6).toFixed(3);
}
async function draftOp(op,extra={}){
  if(!draftState.draft)throw Error('请先一键生成粗剪');
  const r=await api('edit',{work:draftState.work,revision:draftState.draft.revision,operation:op,...extra},'正在保存编辑');
  const id=extra.clip_id||draftState.draft.clips[draftState.pos]?.clip_id;
  const fromOriginal=!!strip;
  const updatedPos=r.draft.clips.findIndex(c=>c.clip_id===id);
  await loadDraft(draftState.work,updatedPos);
  if($('draftBox').open){
    if(fromOriginal||updatedPos<0)await playWhole(null,id);
    else{$('adjustPanel').hidden=false;renderDraft();previewClip()}
  }
  notify('已保存修订 r'+r.revision);
}
async function replaceOrInsert(item,mode){
  if(!draftState.draft)throw Error('请先生成或打开草稿');
  if(draftState.pos<0||draftState.pos>=draftState.draft.clips.length)
    throw Error('请先在「草稿审片」里点选一个当前镜头');
  const cur=draftState.draft.clips[draftState.pos];
  if(mode==='replace'&&cur.locked)throw Error('请先解锁当前镜头再替换');
  const s=Number(item.start_us??Math.round(item.start*1e6));
  const e=Number(item.end_us??(s+Math.round(item.length*1e6)));
  if(mode==='replace'){
    await draftOp('replace',{clip_id:cur.clip_id,asset_id:item.asset_id,in_us:s,out_us:e,reason:'手动替换镜头'});
  }else{
    await draftOp('insert',{asset_id:item.asset_id,in_us:s,out_us:e,after:cur.clip_id,reason:'手动插入镜头'});
  }
}
async function ensureWork(){
  if(!workDir()){
    const r=await api('new_work',fields('source'),'正在创建本地项目');
    $('work').value=r.work;
  }
  return workDir();
}
async function runOneClick(){
  const src=$('source').value.trim();
  if(!src&&!workDir()){
    if(!$('importer').open)$('importer').showModal();
    $('source').focus();throw Error('请选择视频或素材文件夹');
  }
  const work=await ensureWork();
  if(src){
    save();
    const r=await api('selects',{source:src,work,resume:$('resume').checked,
      config:$('config').value,force:$('force').checked,verbose:$('verbose').checked},
      '正在扫描素材 → 分析画面 → 排除重复镜头 → 生成精选串片');
    // 自动粗剪与手动序列分开保存，避免旧镜头编号套用到新素材。
    source=r;source.map=new Map(r.items.map(item=>[item.id,item]));
    clips=[];past=[];future=[];pos=-1;draw();
    $('folder').value=r.folder;localStorage.setItem('lastFolder',r.folder);
    viewTab(false);
    notify('精选完成：'+r.report.selected_duration_s+' / '+r.report.total_duration_s+' 秒 · 缓存 '+r.report.cached_assets+' 个');
  }
  const r=await api('rough',{work,config:$('config').value.trim(),target_seconds:Number($('targetSeconds').value)||600,
    size:$('size').value.split('×').map(Number),fps:Number($('fps').value)||60,
    template:$('roughTemplate').value.trim()},'正在编排三段式粗剪 → 生成预览');
  await loadDraft(work);
  if($('importer').open)$('importer').close();
  $('draftBox').showModal();
  await playWhole(r);
  if(r.report.saved_as==='candidate')
    notify('检测到已有草稿（未覆盖）：本次自动编排另存为候选稿，预览为候选稿效果');
  else
    notify('一键粗剪完成：'+r.report.clips+' 段 / '+r.report.duration_s+' 秒 · 耗时 '+r.report.elapsed_s+' 秒');
}
action('oneClick',runOneClick);
action('oneClickModal',runOneClick);
async function runEnvCheck(){
  const r=await api('env',{},'正在检查运行环境');
  $('envInfo').textContent=JSON.stringify(r,null,2);
  $('cfgFfmpeg').value=r.ffmpeg||'';$('cfgFfprobe').value=r.ffprobe||'';
  if(!$('envBox').open)$('envBox').showModal();
}
action('envCheck',runEnvCheck);
action('refreshEnv',runEnvCheck);
action('saveTools',async()=>{
  const r=await api('set_tools',{ffmpeg:$('cfgFfmpeg').value.trim(),ffprobe:$('cfgFfprobe').value.trim()},'正在验证并保存 FFmpeg 路径');
  $('envInfo').textContent=JSON.stringify(r,null,2);
  notify(r.ok?'FFmpeg 环境已就绪并保存':'路径已保存，仍缺少：'+r.missing.join('、'));
});
api('env',{},'正在检查运行环境').then(r=>{
  if(!r.ok){
    $('cfgFfmpeg').value=r.ffmpeg||'';$('cfgFfprobe').value=r.ffprobe||'';
    $('envInfo').textContent='未自动检测到 FFmpeg/ffprobe，请在下方选择后保存。\n\n'+JSON.stringify(r,null,2);
    $('envBox').showModal();
  }
}).catch(()=>{});
action('draftUndo',async()=>{
  const r=await api('undo',{work:draftState.work,revision:draftState.draft.revision},'正在撤销');
  await loadDraft(draftState.work);await playWhole();notify('已撤销至修订 r'+r.revision);
});
action('draftRedo',async()=>{
  const r=await api('redo',{work:draftState.work,revision:draftState.draft.revision},'正在重做');
  await loadDraft(draftState.work);await playWhole();notify('已重做至修订 r'+r.revision);
});

action('dTrim',async()=>{
  const c=draftState.draft.clips[draftState.pos];
  const start=$('dIn').valueAsNumber,end=$('dOut').valueAsNumber;
  if(!(start>=0&&end>start))throw Error('请检查入点和出点');
  await draftOp('trim',{clip_id:c.clip_id,in_us:Math.round(c.in_us+start*1e6),out_us:Math.round(c.in_us+end*1e6)});
});
action('dLeft',async()=>{
  const d=draftState.draft,i=draftState.pos;
  await draftOp('move',{clip_id:d.clips[i].clip_id,before:d.clips[i-1].clip_id});
});
action('dRight',async()=>{
  const d=draftState.draft,i=draftState.pos;
  await draftOp('move',{clip_id:d.clips[i].clip_id,after:d.clips[i+1].clip_id});
});
action('dLock',async()=>{
  const c=draftState.draft.clips[draftState.pos];
  await draftOp(c.locked?'unlock':'lock',{clip_id:c.clip_id});
});
action('dRemove',async()=>{
  const c=draftState.draft.clips[draftState.pos];
  await draftOp('remove',{clip_id:c.clip_id});draftState.pos=-1;renderDraft();
});
action('draftFind',async()=>{
  const {draft,pos}=draftState;
  let at=Math.round((draftVideo.currentTime||0)*1e6);
  if(pos>=0){
    const c=draft.clips[pos];
    const offset=Math.max(0,Math.min(at-c.in_us,c.out_us-c.in_us-1));
    at=draft.clips.slice(0,pos).reduce((sum,x)=>sum+x.out_us-x.in_us,offset);
  }else if(draftVideo.dataset.candidate){
    throw Error('请先在原稿中选中要补找的镜头');
  }
  const r=await api('quickfind',{work:draftState.work,at_us:at},'正在查找附近未入选镜头');
  const box=$('findList');box.replaceChildren();box.hidden=false;
  const title=document.createElement('h3');title.textContent='附近补找 · '+r.total+' 个候选';
  box.append(title);
  if(!r.candidates.length){const p=document.createElement('p');p.textContent='附近没有可补入镜头，可扩大播放位置重试';box.append(p)}
  for(const c of r.candidates.slice(0,20)){
    const row=document.createElement('div');row.className='bar';
    const label=document.createElement('small');
    label.textContent=c.relpath.split(/[\\/]/).pop()+' · '+tc(c.start_us)+' · '+c.status+(c.same_group?' · 同组':'');
    label.title=c.reason;
    const ins=document.createElement('button');ins.textContent='插入其后';
    ins.onclick=()=>replaceOrInsert(c,'insert').catch(e=>notify(e.message));
    const rep=document.createElement('button');rep.textContent='替换当前';rep.className='lime';
    rep.onclick=()=>replaceOrInsert(c,'replace').catch(e=>notify(e.message));
    row.append(label,ins,rep);box.append(row);
  }
});
action('draftExport',async()=>{
  const output=$('draftOutput').value.trim() ||
    (await api('choose',{kind:'out'},'请选择成片保存位置')).path;
  if(!output)return;
  const size=$('draftSize').value.split('×').map(Number),fps=Number($('draftFps').value)||60;
  const r=await api('export_draft',{work:draftState.work,revision:draftState.draft.revision,output,fps,size,
    audio:$('draftAudio').value,codec:$('draftCodec').value},'正在从原片导出成片');
  $('draftOutput').value='';
  notify('已导出 '+r.report.output+' · 复用片段 '+r.report.reused_parts);
});

// ---------- 项目管理：最近项目、多根目录与移动硬盘重定位 ----------
function recentList(){
  try{return JSON.parse(localStorage.getItem('ff.recentWorks')||'[]')}catch{return[]}
}
function recordRecent(work){
  if(!work)return;
  const list=[work,...recentList().filter(w=>w!==work)].slice(0,8);
  localStorage.setItem('ff.recentWorks',JSON.stringify(list));
}
async function refreshRoots(work){
  const box=$('rootList'),sel=$('relocateRootId');box.replaceChildren();
  const r=await api('roots',{work},'正在读取素材根目录');
  sel.value='';
  if(!r.roots.length){const p=document.createElement('p');p.textContent='尚未登记素材根目录';box.append(p);return}
  r.roots.forEach((root,idx)=>{
    const row=document.createElement('div');row.className='bar';
    const b=document.createElement('button');b.textContent=root.root_id.slice(0,8)+' · '+root.path;
    b.onclick=()=>{sel.value=root.root_id;$('rootNewPath').value=root.path};
    row.append(b);box.append(row);
  });
  sel.value=r.roots[0].root_id;
  $('rootNewPath').value=r.roots[0].path;
}
function renderRecent(){
  const box=$('recentWorks');box.replaceChildren();
  const list=recentList();
  if(!list.length){box.textContent='暂无最近项目';return}
  list.forEach(w=>{
    const b=document.createElement('button');b.textContent=w;b.style.marginRight='6px';
    b.onclick=()=>{$('projWork').value=w;openProject(w)};box.append(b);
  });
}
async function openProject(work){
  work=String(work||'').trim();
  if(!work)throw Error('请填写工作目录');
  if(work!==workDir())$('source').value='';
  if(workDir()!==work)$('work').value=work;
  $('projWork').value=work;
  await loadDraft(work);
  recordRecent(work);renderRecent();
  await refreshRoots(work);
  notify(draftState.draft?'已打开项目，恢复草稿修订 r'+draftState.draft.revision:'已打开工作目录（尚未生成草稿）');
}
document.getElementById('openProjectBox').addEventListener('click',()=>{
  $('projWork').value=workDir();renderRecent();
  if(workDir())refreshRoots(workDir()).catch(()=>{});
});
action('projOpen',()=>openProject($('projWork').value));
action('projEnv',async()=>{await runEnvCheck()});
action('projAddRoot',async()=>{
  const work=$('projWork').value.trim(),src=$('projRootPath').value.trim();
  if(!work||!src)throw Error('请先打开项目并填写要添加的素材目录');
  if(work!==workDir())throw Error('请先打开所填项目再添加素材');
  await api('ingest',{source:src,work,resume:true},'正在索引新增的素材目录');
  await refreshRoots(work);notify('已添加素材目录');
});
action('rootRelocate',async()=>{
  const work=workDir(),rid=$('relocateRootId').value,np=$('rootNewPath').value.trim();
  if(work!==$('projWork').value.trim())throw Error('请先打开所填项目再重定位');
  if(!rid)throw Error('请先选择要重定位的根目录');
  await api('relocate',{work,root_id:rid,path:np},'正在重定位素材根目录');
  await refreshRoots(work);notify('素材根目录已重定位，asset_id 保持不变');
});

// Browse a small neighborhood of the actual source, not the filtered selects.
let strip=null, stripRequest=0, scrubTimer;
function closeStrip(){
  strip=null;stripRequest++;clearTimeout(scrubTimer);
  $('originalPane').hidden=true;$('originalTrack').replaceChildren();
  draftVideo.onerror=null;
  $('draftBox').classList.remove('peek');
  $('pickOriginal').hidden=true;
  $('backDraft').textContent='返回粗剪';
}
function anchorAt(draft,us){
  for(let i=0;i<draft.clips.length;i++){
    const c=draft.clips[i],length=c.out_us-c.in_us;
    if(us<length||i===draft.clips.length-1)return [i,c.in_us+Math.min(us,length-1)];
    us-=length;
  }
}
async function stripRequestJSON(cmd, data){
  const response=await fetch(cmd,{method:'POST',headers:{'Content-Type':'application/json','X-Studio':'1'},body:JSON.stringify(data)});
  const result=await response.json();
  if(result.error)throw Error(result.error);
  return result;
}
function previewOriginal(item){
  const state=strip;
  state.choice=item;
  const video=draftVideo, start=item.start_us/1e6, end=item.end_us/1e6;
  video.pause();video.hidden=false;
  $('draftCaption').textContent='原片 · '+tc(item.start_us)+' – '+tc(item.end_us);
  $('originalHint').textContent=state.peek?'正在试看':'正在试看 · 不会自动修改粗剪';
  $('useOriginal').disabled=state.clip.locked;$('addOriginal').disabled=false;
  if(state.clip.locked)$('originalHint').textContent='当前镜头已锁定，解锁后可替换';
  $('scrub').value=item.start_us;
  $('originalInfo').textContent=state.name+' · '+tc(item.start_us)+' / '+tc(Number($('scrub').max)+1);
  for(const b of $('originalTrack').children)b.classList.toggle('selected',Number(b.dataset.index)===item.index);
  const active=()=>state===strip&&state.choice===item;
  const begin=()=>{
    if(!active())return;
    video.currentTime=start;
    video.play().catch(()=>{});
  };
  video.ontimeupdate=()=>{
    if(active()&&video.currentTime>=end){video.pause();video.ontimeupdate=null}
  };
  video.onerror=async()=>{
    if(!active())return;
    video.onerror=video.onloadedmetadata=video.ontimeupdate=null;
    $('originalHint').textContent='正在生成兼容预览…';
    try{
      const r=await stripRequestJSON('original_proxy',{url:state.url,index:item.index});
      if(!active())return;
      $('originalHint').textContent='兼容预览 · 导出仍使用原片';
      video.src=r.url;video.play().catch(()=>{});
    }catch(e){if(active())notify(e.message)}
  };
  if(video.getAttribute('src')===state.url&&video.readyState>=1)begin();
  else{video.onloadedmetadata=begin;video.src=state.url}
}
async function browseAt(at){
  const state=strip, request=++stripRequest;
  if(!state)return;
  clearTimeout(scrubTimer);
  $('addOriginal').disabled=$('useOriginal').disabled=true;
  state.choice=null;
  draftVideo.pause();
  let r;
  try{r=await stripRequestJSON('original_windows',{url:state.url,at_us:at})}
  catch(e){if(request===stripRequest)notify(e.message);return}
  if(request!==stripRequest)return;
  const first=r.items[0],last=r.items.at(-1);
  $('originalInfo').textContent=state.name+' · '+tc(at)+' / '+tc(r.duration);
  $('originalInfo').title=state.name;
  $('earlier').disabled=first.index===0;$('later').disabled=last.index===r.count-1;
  $('earlier').onclick=()=>browseAt(Math.max(0,first.start_us-9000000));
  $('later').onclick=()=>browseAt(Math.min(r.duration-1,last.end_us+9000000));
  $('scrub').max=r.duration-1;$('scrub').value=at;
  const row=$('originalTrack');row.replaceChildren();
  for(const item of r.items){
    const b=document.createElement('button');b.className='thumb';b.dataset.index=item.index;
    const image=new Image();image.alt='';image.src=item.thumb;
    b.title=tc(item.start_us)+' – '+tc(item.end_us);
    image.onerror=()=>{image.remove();b.prepend('点击试看')};
    const label=document.createElement('span');label.textContent=time(item.start_us/1e6);
    b.append(image,label);row.append(b);
    b.onclick=()=>{if(request===stripRequest)previewOriginal(item)};
    if(item.index===r.center)b.classList.add('selected');
  }
  const selected=row.querySelector('.selected');
  row.scrollLeft=selected.offsetLeft-row.firstElementChild.offsetLeft-(row.clientWidth-selected.clientWidth)/2;
  $('originalHint').textContent=state.peek?'点击画面试看，拖动滑条快速定位':'点击任意画面试看，粗剪保持不变';
}
$('scrub').oninput=()=>{
  clearTimeout(scrubTimer);
  const at=Number($('scrub').value);
  stripRequest++;strip.choice=null;$('useOriginal').disabled=$('addOriginal').disabled=true;
  $('originalInfo').textContent=strip.name+' · '+tc(at);
  scrubTimer=setTimeout(()=>browseAt(at),120);
};
action('original',async()=>{
  if(strip){$('backDraft').click();return}
  if(draftVideo.dataset.candidate)throw Error('正在看候选稿，请先在已保存的草稿中点选镜头');
  const {draft,items,pos}=draftState;
  const [i,at]=currentAnchor();
  if(!items[i]?.url)throw Error('原片离线，请先在项目管理中重新定位');
  draftState.pos=i;
  $('useOriginal').disabled=$('addOriginal').disabled=true;
  strip={url:items[i].url,clip:draft.clips[i],name:items[i].relpath,
         previous:draftVideo.getAttribute('src'),previousTime:draftVideo.currentTime,previousPos:pos,
         caption:$('draftCaption').textContent};
  draftVideo.pause();draftVideo.onloadedmetadata=draftVideo.ontimeupdate=null;
  $('originalPane').hidden=false;
  await browseAt(at);
});
action('backDraft',()=>{
  const state=strip;
  if(!state)return;
  if(state.peek){$('draftBox').close();return}
  resetDraftVideo();draftState.pos=state.previousPos;renderDraft();
  $('draftCaption').textContent=state.caption;
  if(state.previous){
    if(state.previousPos>=0){previewClip();draftVideo.pause()}
    else{draftVideo.hidden=false;draftVideo.src=state.previous}
    draftVideo.onloadedmetadata=()=>{draftVideo.currentTime=state.previousTime;draftVideo.pause()};
  }
});
action('addOriginal',()=>replaceOrInsert(strip.choice,'insert'));
action('useOriginal',()=>replaceOrInsert(strip.choice,'replace'));

async function peekFile(){
  const picker=$('pickOriginal'),id=picker.value;
  const state={peek:true,clip:{},name:picker.selectedOptions[0].textContent};
  strip=state;stripRequest++;clearTimeout(scrubTimer);
  draftVideo.pause();draftVideo.onerror=draftVideo.ontimeupdate=draftVideo.onloadedmetadata=null;
  draftVideo.hidden=true;
  $('originalPane').hidden=true;$('draftCaption').textContent='读取原片…';
  try{
    const r=await stripRequestJSON('browse_file',{id});
    if(strip!==state)return;
    state.url=r.url;
    $('draftCaption').textContent='';$('originalPane').hidden=false;
    await browseAt(0);
    if(strip===state)$('originalTrack').firstElementChild?.click();
  }catch(e){if(strip===state)$('draftCaption').textContent='此原片无法读取，请更换文件 · '+e.message}
}
$('pickOriginal').onchange=peekFile;
action('peek',async()=>{
  if(!$('source').value.trim())throw Error('请选择视频或素材文件夹');
  await ensureWork();
  const r=await api('browse',fields('source','work'),'正在查找视频');
  resetDraftVideo();$('video').pause();
  $('draftBox').classList.add('peek');
  $('backDraft').textContent='返回导入';
  $('pickOriginal').replaceChildren(...r.files.map(f=>new Option(f.name,f.id)));
  $('pickOriginal').hidden=r.files.length===1;
  $('draftBox').showModal();
  await peekFile();
});
