'use strict';
const $ = id => document.getElementById(id);
const articles = Array.from(document.querySelectorAll('article'));
const photos = articles.filter(a => a.dataset.file);
const label = a => [a.closest('.group').querySelector('h2').textContent,a.querySelector('.row b').textContent,a.querySelector('h3').textContent].join(' · ');
const draft = a => a.querySelector('.prompt').textContent;
const source = $('source'), mode=$('mode'), count=$('count'), series=$('series');
const inputs = {written:$('brief'), random:$('direction'), revise:$('change')};
const output = {written:'text',random:'photo',revise:'text',series:'text'};
const preferences={written:{count:'1'},random:{count:'3'}};
let local;
const presetText=n=>'夏日街头，'+(n===4?'四个场景各一人，人物与动作各有不同':'每个场景一人')+'，手机自然出镜。自由选择简洁有辨识度的室内外场地，让一处现场变化牵动光线、表情和动作，缩成小图也看得清人物怎样用手机。';
let route='written', styleShot, cue, shown, timer, preset='', lastSource, lastPhoto=photos[0];
const edits=new Map();
const task = () => route==='written' && series.checked ? 'series' : route;
const lines = () => $('brief').value.split(/\r?\n/).map(line=>line.trim()).filter(Boolean);
const current = () => source.value==='own' ? local : articles[Number(source.value)];
const titleOf = a => a===local ? a.dataset.file : a.querySelector('h3').textContent;
const number = () => count.value==='custom' ? $('custom').valueAsNumber : Number(count.value);
const validNumber = n => Number.isSafeInteger(n) && n>0;
const total = () => task()==='series' ? lines().length : (route==='revise'?1:number()*(route==='random'?1:lines().length));
const value = () => inputs[route].value.trim();
const oneScenePerBrief = () => task()==='written' && number()===1 && mode.value==='text';

function message(text) {
  clearTimeout(timer);
  $('notice').textContent=text;
  timer=setTimeout(()=>$('notice').textContent='',2600);
}
async function copyText(text,ok='已复制指令') {
  try { await navigator.clipboard.writeText(text) }
  catch {
    const field=$('manual').querySelector('textarea');
    field.value=text;
    $('manual').showModal();
    field.select();
    try { if(!document.execCommand('copy')) return } catch { return }
    $('manual').close();
  }
  message(ok);
}

function styleCue(a) {
  if(a===local) return '另附风格参考图「'+a.dataset.file+'」。只借光色，不沿用旧动作。若没收到图片，请先索取对应参考图。';
  const note=a.querySelector('.pick-note')?.textContent;
  const sample=note?'\n'+note:(a.dataset.file?'请另附对应的参考图。':'');
  if(a.querySelector('.pick.composition')) return '构图参考「'+label(a)+'」。只借构图关系，人物、动作、场地和光色按本次文案另选。'+sample;
  return '风格参考「'+label(a)+'」。只借光色，不沿用旧动作或机型。'+(sample||'\n'+draft(a));
}
const master=$('master').textContent;
const rules=master.split(/\r?\n/);
const modelRule=rules.find(line=>line.startsWith('· 生图模型。'));
const adRule=rules.find(line=>line.startsWith('· 广告取景。'));
function wantsCandid(text) {
  return /(?:不要|不用|不想要|别|去掉|减少|减弱|弱化|降低|淡化|去除|太像)[^，。\n]{0,6}(?:广告(?!牌)|商拍|商业摄影|大片)|(?:广告感|商拍感|商业摄影感|大片感)(?:太|过于|有点)强|(?:自然|日常|纪实|平视|只要|改成|换成|纯)(?:随手拍|随拍|纪实|抓拍)|朋友随手拍/.test(text);
}
function appendReferences(parts) {
  if (styleShot) parts.push(styleCue(styleShot));
  if (cue) parts.push('采用以下穿搭配色，按本次动作调整机位。',cue.textContent);
  if (styleShot||cue) parts.push('忽略样片中的汗珠、湿发和旧握姿。人物保持干爽，逐镜按本次动作决定握姿与手机朝向。免手持时手机可竖靠谱架、立在支架上或平放，按场景确定屏幕朝向。无界面要求时允许深色玻璃自然反光，指定界面和相机取景按本次文案处理。');
}
function revisionRules(change) {
  // 按本次指定的修改分别引用母指令，原词和要求保留的部分不触发规则。
  const clauses=change.split(/[，,。；;\n]/).filter(s=>!/^\s*(保留|别改|不要改|不改)|不动|不变|保持原样/.test(s));
  const edits=clauses.join('\n');
  const topics=[];
  if (clauses.some(s=>!wantsCandid(s) && /广告感|广告大片|商拍感|商业摄影感|大片感|视觉冲击力|更像广告|(?:不够|更有|更像|拍成|拍出|像)大片/.test(s))) {
    topics.push('广告取景');
  }
  if (/汗|干爽/.test(edits)) topics.push('干爽');
  const portrait = /(?:人物|人像|模特)(?:的)?质感/.test(edits);
  if (portrait || /(?:皮肤|脸部|面部)(?:的)?质感|肤质|肤理|磨皮|痘印|毛孔/.test(edits)) topics.push('人物质感');
  if (/(?:手机|机身|机背|镜片|镜圈|银边|边框|相机台).{0,5}(?:质感|材质|反光|反射|光泽|灰暗|太灰|死黑|塑料感)/.test(edits)) topics.push('机身质感');
  if (portrait) topics.push('人物状态');
  // 尺寸描述要修饰手本身，不能把“手机太大”“笨重的手表”当成手型反馈。
  const handEdits=edits.replace(/手(?:表|环|链|套|提包|袋)/g,'…').replace(/[ \t]/g,'');
  const handSize=/手[部掌背腕]?的?(?:整体|比例|看起来|看上去|看着|显得?|拍得|感觉|有点|有些|偏|太|很|过于?){0,3}(?:大(?!概|约)|宽|厚|粗|笨重|臃肿|纤细)/.test(handEdits)
    || /(?:笨重|粗大|厚重|纤细)的手(?!机)/.test(handEdits);
  if (handSize || /手型|手形|指甲|手指|指长|指节|指腹/.test(edits)) topics.push('手部造型');
  if (/手臂|胳膊|[三四34]只手|(?:多|少|缺|多余).{0,4}只手|手的?数量|(?:腿上|膝上|桌边|多余).{0,5}手(?!机|指)/.test(edits)) topics.push('手臂与手');
  if (/臂长|臂展|(?:胳膊|[手上前大小]臂).{0,8}(?:比例|长|短|粗|细|失调|不协调|透视)|(?:缩短|拉长|加长|太长|太短|比例不对).{0,4}(?:胳膊|[手上前大小]臂)/.test(edits)) topics.push('手臂比例');
  // “把手持改成免手持”只采用目标动作的规则。
  const action=clauses.map(s=>s.split(/(?:改|换)[成为]/).pop()).join('\n');
  const speech=/语音|免提|外放|唤醒|(?:手机|助手|助理).{0,4}(?:说(?!明)|讲话|对话|聊天|提问|追问)|对话.{0,5}手机/.test(action);
  const free=/免手持|免持|免提|(?:远距|隔空|远处).{0,6}唤醒/.test(action) ||
    (speech && /离手|不用手拿|不拿手机|桌上|放在桌面|台面|支架|谱架|琴架|放下手机/.test(action));
  const grip=/人机工[程学]|握姿|握法|握持|持机|握机|拿手机|托手机|手势|手机.{0,5}手(?!机)|手(?!机).{0,5}手机|手机朝向/.test(handEdits);
  const movement=/手部?的?(?:动作|姿势)|反手|[翻反]腕|摊掌|指尖悬托|手掌.{0,4}托盘|(?:手腕|拇指).{0,6}(?:反折|反转|直角|扭|硬够|够不到|底栏|过伸|不自然)/.test(edits);
  if (free) topics.push('语音远距唤醒');
  else if (speech && !/贴耳/.test(action)) topics.push('手机与人','语音对话');
  else if (grip || movement || /单手(?:只读|读屏|看屏|看消息)/.test(action)) topics.push('手机与人');
  if (/视频通话|视频对话|视频聊天|视频交流|竖拍|横拍|拍照|取景/.test(action)) topics.push('视频与拍摄');
  if (/主屏|(?:手机|默认)桌面|桌面图标|屏幕内容|常规屏幕|手机界面/i.test(action)) topics.push('屏幕内容');
  if (/(?:背景|场景|环境|东西|道具|陈设|杂物|布景).{0,15}(?:乱|杂|多|挤|不够干净|不干净|简洁|干净|精简)|(?:精简|简化|清理|清空|收掉|移除|去掉).{0,6}(?:背景|场景|道具|杂物)/.test(edits)) topics.push('场景减法');
  if (/弯腰|弓背|驼背|含胸|探头|伸颈|耸肩|低头|前倾|俯身|坐姿|站姿|读屏姿态|脖子前伸|肩膀|肩颈|扣肩|缩脖|肘部|手肘|舒展/.test(edits)) topics.push('读屏姿态');
  if (/(?:人物|人像|模特|表情|眼神|笑容|皮肤|脸|人看起来).{0,10}(?:假|僵|呆|自然|塑料|蜡|真实|AI感)|眼神涣散|视线|肤质|肤理|摆拍|磨皮|网红脸|假笑|千人一面|人物状态/i.test(edits)) topics.push('人物状态');
  if (!topics.length) return [];
  return ['仅在本次要求修改的范围内应用以下规则。',
    ...rules.filter(line=>topics.some(topic=>line.startsWith('· '+topic+'。')))];
}
function instruction() {
  const n=total(), text=value();
  if (route==='revise') {
    const a=current();
    const target=a===local?'本地底图 '+a.dataset.file:label(a)+(a.dataset.file?'　底图文件 '+a.dataset.file:'');
    const send=mode.value==='edit';
    return ['仅处理这一个镜头，其他镜头保持不动。',target,
      ...(a===local?['以随附照片为准，若未收到图片请索取对应底图。']:['独立摄影词',draft(a)]),'本次修改',text,
      '要求换为默认手机时，统一使用'+$('device').textContent+'。未要求换机则保留原设备。',
      ...revisionRules(text),
      ...(send && modelRule ? [modelRule] : []),
      '以本次修改为先。除指定改动及相关的反光、投影和接触关系，保留其余设定。保留原画幅'+(a.dataset.ratio?' '+a.dataset.ratio:'')+'。',
      send?'请基于对应原图返修，只出一张独立照片。找不到对应原图时先索要底图。出图后附一条独立重拍词，另列需原图的实际编辑指令，各用一个可复制代码块。':'本次只改词，不生成图片。给一条改完即可单独使用的完整摄影提示词。'].join('\n');
  }
  const skipAd=wantsCandid(text);
  const parts=[rules.filter(line=>line!==modelRule && !(skipAd && line===adRule)).join('\n')];
  if (route==='written'&&!text) {
    parts[0]=master;
    appendReferences(parts);
    return parts.join('\n');
  }
  const ratio=$('ratio').value;
  const framing=ratio==='自动'?(series.checked||n>1?'为整组自动选择一个统一画幅':'按场景自动选择画幅'):'画幅比例为 '+ratio;
  parts.push('','本次任务',framing+'。');
  if (mode.value!=='text' && modelRule) parts.push(modelRule);
  if (route==='random') {
    parts.push('随机来一组。一共创作 '+n+' 个'+(n===1?'':'不同的')+'手机生活场景，每个场景只写 1 条可独立复制的中文摄影提示词，共 '+n+' 条。');
    if(text) parts.push('整组的场景方向（不按行拆分）',text);
  } else {
    const briefs=lines();
    parts.push('文案原文',briefs.join('\n'),'按非空行依次处理，共 '+briefs.length+' 条文案。');
    if(oneScenePerBrief()){
      parts.push('文案中明确指定的数量、随机选景或出图要求优先。默认每条文案只选 1 个最合适的场景，先用一句话描述场景，再给 1 条可独立复制的中文摄影提示词。');
    } else {
      parts.push((series.checked?'每行一个场景，每个场景':'每条文案给 '+number()+' 个方案，每个方案')+
        '只写 1 条可独立复制的中文摄影提示词。共 '+n+' 条提示词。');
    }
  }
  if (series.checked) parts.push('同系列。整组统一穿搭配色、光影、画幅和手机外观，每条独立写明约束。沿用共同风格，指定景别时保持景别，变化视角与动作，未指定时可变化景别。');
  if (n>1) parts.push('成组默认统一摄影风格，不同场景默认用不同模特，连续故事或指定同人时保持身份。文案指定的动作、风格和数量优先。');
  appendReferences(parts);
  if (mode.value==='photo') parts.push('每张新图都从零生成，不把旧作、样片或同组前一张作为编辑底图。');
  parts.push('新图默认使用'+$('device').textContent+'。每条独立注明机型和颜色。文案另有指定或无手机时遵从文案。');
  if (oneScenePerBrief()) parts.push('默认共 '+n+' 个场景、'+n+' 条中文摄影提示词。未明确要求出图时，只给文字，不生成草图或照片。');
  else if (mode.value==='text') parts.push('本次只写提示词，不生成草图或照片。');
  else if(mode.value==='draft') parts.push('每条文案仅画一张主镜头草图，共 '+lines().length+' 张草图，不出写实照片。');
  else parts.push('按每条提示词分别生成 1 张写实摄影参考图，共 '+n+' 张独立单幅图，与提示词逐一对应。不画草图，不做拼版或多格图。出图后按编号逐张附上完整中文提示词，每条单独一个可复制代码块。');
  return parts.join('\n');
}

function update() {
  const editing=route==='revise', random=route==='random', batch=task()==='series';
  const n=total(), valid=validNumber(n) && (editing || batch || validNumber(number()));
  const a=current();
  if (random && preset && value()===preset) {
    preset=presetText(n);
    $('direction').value=preset;
  }
  for(const [name,field] of Object.entries(inputs)){
    $(name).setAttribute('aria-pressed',String(name===route));
    field.hidden=name!==route;
  }
  $('editSource').hidden=!editing;
  for(const id of ['presets','seriesRow','ratioLabel']) $(id).hidden=editing;
  $('countLabel').hidden=batch||editing;
  $('customLabel').hidden=batch||editing||count.value!=='custom';
  $('seriesHint').textContent=random?'统一光色，默认每景换人。':'每行一景，统一光色，默认换人。';
  $('quantity').textContent=random?'数量':'每条';
  for(const o of count.options) o.textContent=o.value==='custom'?'自定':o.value+(random?' 个场景':' 个方案');
  $('applied').hidden=editing||!(styleShot||cue);
  $('chosenStyle').hidden=!styleShot;
  $('chosenCue').hidden=!cue;
  if(styleShot) $('chosenStyle').querySelector('span').textContent=(styleShot===local?'请另附 · ':'参考 · ')+titleOf(styleShot);
  if(cue) $('chosenCue').querySelector('span').textContent='配色 · '+cue.closest('.swatch-card').querySelector('h3').textContent;
  if(editing) $('fileHint').textContent=a.dataset.file?'原图文件　'+a.dataset.file+'。返修照片时请附上这张原图。':'这条仅有文字或草图，可先修改提示词。';
  const options=editing?[['text','只改词'],...(a.dataset.file?[['edit','返修 1 张照片']]:[])]:
    [['text',task()==='written'&&number()===1?'场景 + 中文提示词':'仅提示词'],...(task()==='written'?[['draft','提示词 + 1 张草图 / 条']]:[]),['photo',random&&valid?n+' 条提示词 + '+n+' 张参考图':'提示词 + 写实照片']];
  const key=JSON.stringify(options);
  if (mode.dataset.options!==key) {
    mode.replaceChildren(...options.map(([id,title])=>new Option(title,id)));
    mode.dataset.options=key;
  }
  mode.value=output[task()];
  const blank=route==='written'&&!value();
  const problem=editing&&!value()?'填写想改的地方。':(!blank&&!valid?'请输入有效的正整数。':'');
  $('total').textContent=problem||(blank?(styleShot||cue?'已选参考。填入文案，或先复制带参考的母指令。':
    oneScenePerBrief()?'每条文案选 1 个场景，写 1 条中文摄影提示词。留空可复制母指令。':'填写文案后可查看数量。留空只复制通用母指令。'):
    editing?(mode.value==='text'?'只改这一条提示词，不出图。':'只返修这一张照片，保留其他镜头。'):
    oneScenePerBrief()?'默认 '+n+' 个场景、'+n+' 条中文摄影提示词，不出图。':
    '本次共 '+n+' 条提示词'+(mode.value==='text'?'，不出图。':mode.value==='photo'?'，'+n+' 张独立照片。':'，'+lines().length+' 张主镜头草图。'));
  $('assemble').textContent=blank?(styleShot||cue?'复制带参考的母指令':'复制通用母指令'):editing?'复制返修指令':random?'复制随机指令':'复制创作指令';
  $('preview').disabled=$('assemble').disabled=!!problem;
}
function setRoute(next){
  if (next!==route && route!=='revise'){
    preferences[route]={count:count.value, custom:$('custom').value, ratio:$('ratio').value,series:series.checked};
  }
  if(next!==route && next!=='revise'){
    const saved=preferences[next];
    count.value=saved.count;
    $('custom').value=saved.custom??'5';
    $('ratio').value=saved.ratio||'自动';
    series.checked=saved.series||false;
  }
  route=next;
  if(next==='revise') {
    if (lastSource!==source.value){
      if(lastSource!==undefined) edits.set(lastSource,$('change').value);
      lastSource=source.value;
      $('change').value=edits.get(lastSource)||'';
    }
    output.revise='text';show(current());
  } else show(lastPhoto);
  update();
}
const canReuse = a => a===local || !!a.querySelector('button[data-use="style"]');
function show(a){
  shown=a;
  const img=a?.dataset.file && (a===local?a.img:a.querySelector('img.image'));
  $('look').hidden=!img;
  $('start').classList.toggle('plain',!img);
  if(!img)return;
  if(route!=='revise') lastPhoto=a;
  const copy=img.cloneNode();
  copy.loading='eager';
  $('look').querySelector('.hero').replaceChildren(copy);
  $('lookTitle').textContent=titleOf(a);
  $('lookCaption').textContent=route==='revise'?'当前返修底图':a===local?'本地参考图':!canReuse(a)?'仅供复盘':(a.querySelector('.pick')?.textContent||'可选风格参考');
  $('applyLook').hidden=route==='revise'||!canReuse(a);
  $('applyLook').textContent=a!==local && a.querySelector('.pick.composition')?'沿用构图':'沿用风格';
  $('thumbs').hidden=route==='revise';
  $('thumbs').querySelectorAll('button').forEach((b,i)=>b.setAttribute('aria-pressed',String(photos[i]===a)));
}
function focusEditor(){
  $('start').scrollIntoView({block:'start'});
  inputs[route].focus({preventScroll:true});
}
function pickStyle(a) {
  if (!canReuse(a)) return;
  styleShot=a;
  if(route==='revise')setRoute('written');
  if(a.dataset.file)show(a);
  update();focusEditor();
}
function enlarge(img){
  const copy=$('zoom').querySelector('img');
  copy.src=img.src; copy.alt=img.alt;
  $('saveImage').href=img.src;
  const origin=img.closest('article')||shown;
  $('saveImage').download=(origin?.dataset.file||'').split('/').pop()||img.alt+'.png';
  $('zoom').showModal();
}
articles.forEach((a,i)=>{
  source.add(new Option(label(a),String(i)));
  if(!a.dataset.file)return;
  const btn=document.createElement('button'),thumb=a.querySelector('img.image').cloneNode();
  btn.setAttribute('aria-label',label(a));
  btn.onclick=()=>show(a);
  btn.append(thumb);
  $('thumbs').append(btn);
});
show(photos[0]);
for(const name of Object.keys(inputs)) $(name).onclick=()=>setRoute(name);
source.onchange=()=>setRoute('revise');
mode.onchange=()=>{output[task()]=mode.value;update()};
$('start').addEventListener('input',e=>{if(e.target!==mode && e.target!==source)update()});
$('start').addEventListener('change',e=>{if(e.target!==mode && e.target!==source)update()});
$('start').onkeydown=e=>{if((e.ctrlKey||e.metaKey)&&e.key==='Enter'&&!e.isComposing){e.preventDefault();$('assemble').click()}};
$('summer').onclick=()=>{
  setRoute('random');
  count.value='4';$('ratio').value='3:2';series.checked=true;output.random='photo';
  preset=presetText(4);
  $('direction').value=preset;
  update();
};
$('wordsOnly').onclick=()=>{setRoute('written');series.checked=true;output.series='text';update();$('brief').focus()};
$('applyLook').onclick=()=>pickStyle(shown);
$('preview').onclick=()=>{$('inspect').querySelector('textarea').value=instruction();$('inspect').showModal()};
$('copyView').onclick=()=>{$('inspect').close();copyText(instruction())};
$('saveText').onclick=()=>{
  const url=URL.createObjectURL(new Blob([instruction()],{type:'text/plain;charset=utf-8'}));
  const link=document.createElement('a');
  link.href=url;link.download='半秒-'+(route==='revise'?titleOf(current()):'创作指令')+'.txt';
  link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
};
$('assemble').onclick=()=>copyText(instruction());
function filter(){
  const term=$('search').value.trim().toLowerCase();
  const active=document.querySelector('[data-filter][aria-pressed="true"]')?.dataset.filter||'all';
  let visible=0;
  for(const group of document.querySelectorAll('.group')){
    const cards=group.querySelectorAll('article');
    for(const a of cards) a.hidden=(active!=='all'&&group.id!==active)||!(label(a)+' '+draft(a)).toLowerCase().includes(term);
    const n=group.querySelectorAll('article:not([hidden])').length;
    visible+=n;group.hidden=!n;
    group.querySelector('button[data-copy=prompt]').textContent=term?'复制匹配的 '+n+' 条':'复制本组';
  }
  $('empty').hidden=!!visible;
  if($('bulk')){$('bulk').hidden=active!=='all'||!visible;$('bulk').textContent=term?'复制匹配的 '+visible+' 条':'复制全部提示词'}
}
$('search').oninput=filter;
document.addEventListener('click',e=>{
  const b=e.target.closest('button');
  if(!b)return;
  const a=b.closest('article');
  const d=b.dataset;
  if (d.filter){
    document.querySelectorAll('[data-filter]').forEach(el=>el.setAttribute('aria-pressed',String(el===b)));filter()
  } else if(d.copy){
    const scope=b.closest('.group')||document;
    const texts=Array.from(scope.querySelectorAll('p.'+d.copy)).filter(el=>!el.closest('[hidden]')&&(d.index===undefined||el.dataset.index===d.index)).sort((x,y)=>x.dataset.index-y.dataset.index);
    copyText(texts.map(x=>x.textContent).join('\n\n'),'已复制 '+texts.length+' 条');
  } else if(d.use==='style') pickStyle(a);
  else if(d.use==='edit'||d.use==='suggest'){
    source.value=String(articles.indexOf(a)); setRoute('revise');
    if(d.use==='suggest'){
      $('change').value=a.querySelector('.edit-word').textContent;
      update();
    }
    focusEditor();
  }
  else if(d.palette!==undefined){cue=b.closest('.swatch-card').querySelector('.cue');if(route==='revise')setRoute('written');update();focusEditor()}
  else if(d.clear){if(d.clear==='style')styleShot=null;else cue=null;update()}
  else if('close' in d)b.closest('dialog').close();
});
document.querySelectorAll('article img').forEach(img=>{
 const b=document.createElement('button');b.className='zoomButton';
 b.setAttribute('aria-label','放大'+img.alt);img.replaceWith(b);b.append(img);b.onclick=()=>enlarge(img)
});
$('zoom').querySelector('img').onclick=()=>$('zoom').close();
$('look').querySelector('.hero').onclick=()=>enlarge(shown===local?local.img:shown.querySelector('img.image'));
$('ownStyle').onclick=$('ownEdit').onclick=()=>$('local').click();
$('local').onchange=async e=>{
  const file=e.target.files[0];
  if(!file)return;
  e.target.value='';
  if(!['image/jpeg','image/png','image/webp'].includes(file.type))return message('请选择 JPG、PNG 或 WebP 图片');
  const img=new Image();
  img.src=URL.createObjectURL(file);img.alt=file.name;img.className='image';
  try{await img.decode()}catch{URL.revokeObjectURL(img.src);return message('无法读取图片，请重新选择')}
  if(local){
    if(styleShot===local)styleShot=null;
    if(lastPhoto===local)lastPhoto=photos[0];
    URL.revokeObjectURL(local.img.src);
    source.querySelector('[value=own]').remove();
    edits.delete('own');
    if(lastSource==='own'){lastSource=undefined;$('change').value=''}
  }
  local={img,dataset:{file:file.name}};
  source.add(new Option('本地照片 · '+file.name,'own'));
  if(route==='revise'){source.value='own';setRoute('revise');focusEditor()}
  else pickStyle(local);
  message('已在本地预览，使用指令时请另附这张图片');
};
update();
