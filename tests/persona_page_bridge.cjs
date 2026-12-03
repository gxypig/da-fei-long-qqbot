const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const source=fs.readFileSync(process.argv[2],'utf8');
class Element{
 constructor(){this.children=[];this.textContent='';this.value='';this.disabled=false;this.className='';}
 append(...items){this.children.push(...items);}
 replaceChildren(...items){this.children=items;}
 showModal(){this.open=true;}
 close(){this.open=false;}
}
const nodes=new Map();const el=id=>{if(!nodes.has(id))nodes.set(id,new Element());return nodes.get(id);};
const state={revision:2,source_fingerprint:'source',draft:'服务端草稿',active:'version-1',versions:[],sources:[],jobs:[]};
const base={name:'日常',language:'natural',character:'',expression:'短句',review:'自然',scenes:{},fallbacks:{}};
state.style_presets={revision:0,active:'daily',items:{daily:base}};
let readFail=false,saveFail=false,timer;const events=[];
const bridge={ready:async()=>{},apiGet:async(name,params)=>{
 if(readFail)throw Error('Network Error');
 return {data:params?state:{people:[{persona_id:'龙娘'}],selected_persona_id:'龙娘'}};
},apiPost:async(name,body)=>{
 if(saveFail)throw Error('来源冲突，请先检查差异');
 if(!body.action.startsWith('preset_'))return {data:state};
 const catalog=state.style_presets;
 if(body.preset_revision!==catalog.revision)throw Error('预设已更新');
 const key=body.action==='preset_add'?'custom':body.key;
 if(body.action==='preset_select')catalog.active=key;
 else catalog.items[key]=body.preset;
 catalog.revision++;
 return {data:{key,active:catalog.active,revision:catalog.revision}};
}};
vm.runInNewContext(source,{document:{getElementById:el,createElement:()=>new Element(),hidden:false,addEventListener(){}},
 window:{AstrBotPluginView:bridge,addEventListener(){},dispatchEvent:e=>events.push(e)},
 CustomEvent:class{constructor(name,options){this.type=name;this.detail=options.detail;}},
 crypto:{randomUUID:()=> 'test-request'},setTimeout:f=>{timer=f;return 1;},clearTimeout(){},console});
const settle=()=>new Promise(r=>setImmediate(r));
(async()=>{
 await settle();await settle();assert.equal(el('master').value,'服务端草稿');
 el('master').value='未保存本地修改';el('master').oninput();
 readFail=true;await timer();assert.equal(el('notice').textContent,'Network Error');
 readFail=false;await el('refresh').onclick();
 assert.equal(el('notice').textContent,'已重新连接，草稿保持不变');assert.equal(el('notice').className,'');
 assert.equal(el('master').value,'未保存本地修改');assert.match(el('dirty').textContent,/未保存/);
 saveFail=true;await el('save').onclick();assert.match(el('notice').textContent,/来源冲突/);
 await timer();assert.match(el('notice').textContent,/来源冲突/);assert.equal(el('notice').className,'error');
 assert.equal(el('master').value,'未保存本地修改');assert.equal(events.at(-1).detail,true);
 saveFail=false;el('preset-add').onclick();
 assert.equal(el('preset-editor').open,true);
 el('preset-name').value='夜雨';el('preset-language').value='classical';
 el('preset-scenes').value='{"image":"山水"}';
 const submit=()=>el('preset-form').onsubmit({preventDefault(){}});
 await submit();assert.equal(el('preset-editor').open,false);
 assert.equal(el('preset').value,'custom');assert.equal(state.style_presets.active,'daily');
 assert.equal(state.style_presets.items.custom.scenes.image,'山水');
 await el('preset-use').onclick();assert.equal(state.style_presets.active,'custom');
 el('preset-edit').onclick();el('preset-name').value='夜雨听风';
 el('preset-scenes').value='invalid json';await submit();
 assert.equal(el('preset-editor').open,true);assert.equal(el('preset-name').value,'夜雨听风');
 el('preset-scenes').value='{}';state.style_presets.revision++;
 await el('refresh').onclick();await submit();
 assert.equal(el('preset-error').textContent,'预设已更新');assert.equal(el('preset-editor').open,true);
 el('preset-cancel').onclick();el('preset-edit').onclick();el('preset-name').value='疏雨';
 await submit();assert.equal(state.style_presets.items.custom.name,'疏雨');
 assert.equal(el('master').value,'未保存本地修改');
 console.log('Persona reconnect clears only read errors; draft and write conflicts retained');
})().catch(e=>{console.error(e);process.exitCode=1;});
