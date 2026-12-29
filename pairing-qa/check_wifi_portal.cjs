'use strict';
// Offline DOM and HTTP simulation. Run with Node 18+ from any directory.
const {readFileSync}=require('node:fs');
const {join}=require('node:path');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const html=readFileSync(join(__dirname,'../universal_c6_components/pairing_portal/portal.html'),'utf8');
const script=new vm.Script(html.split('<script>')[1].split('</script>')[0],{filename:'portal.html'});
assert.ok(html.includes('id="wifi-form"')&&html.indexOf('id="wifi-form"')<html.indexOf('id="qr-block"'));
assert.doesNotMatch(html,/指示燈全暗|指示燈暫時熄滅|設定熱點已開啟，或已連上|5[～~-]7|10 分鐘|等設定熱點關閉|家中 Wi-Fi 可同時連線|按住 BOOT 10 秒/);
for(const note of ['連線成功後熱點會關閉','設定熱點開啟時也會亮綠燈','紅燈表示已連上家中 Wi-Fi','60 秒','15 分鐘','短按 BOOT 5 下','短按 BOOT 10 下','長按 10 秒','米家模組','解除所有 Matter 平台','固定配對碼'])assert(html.includes(note),note);
const flush=()=>new Promise(resolve=>setImmediate(resolve));
const token='test-token', url='http://alefa-climate-test.local/', code='simulated-code';
function load(ap){
  const nodes=new Map(), posts=[];
  for(const [tag,id] of html.matchAll(/<[^<>]*\bid="([^"]+)"[^<>]*>/g)){
    assert.ok(!nodes.has(id),'duplicate id '+id);
    const classes=new Set();
    nodes.set(id,{
      hidden:/\shidden\b/.test(tag),disabled:/\sdisabled\b/.test(tag),
      textContent:'',value:'',options:[],dataset:{},
      classList:{toggle(k,on){if(on)classes.add(k);else classes.delete(k)},contains:k=>classes.has(k)},
      add(opt){this.options.push(opt)},
      get selectedOptions(){return this.options.filter(o=>o.value===this.value)},
      querySelectorAll:()=>[],querySelector:()=>null,
      removeAttribute(k){delete this[k]},setAttribute(k,v){this[k]=v},focus(){}
    });
  }
  const el=id=>{assert.ok(nodes.has(id),'missing id '+id);return nodes.get(id)};
  const state={ready:true,open:true,paired:false,setup:ap,wifi:!ap,ip:ap?'':'192.0.2.8',
    appliance:{locked:true,online:true,status:'connected',type:'air_conditioner',protocol:'TaiSEIA',
      target:25,energy_raw:123,speed:0,mode:3,power:true,return_air_temperature:27.5}};
  let poll,offline=false,confirmation=null,resetError=false;
  const prompts=[];
  const env={
    URLSearchParams,TextEncoder,AbortController,
    window:{prompt(message){prompts.push(message);return confirmation}},
    document:{getElementById:el,querySelectorAll:()=>[],activeElement:null},
    setInterval:fn=>{poll=fn},setTimeout:()=>0,clearTimeout(){},
    Option:class{constructor(text,value){Object.assign(this,{text,value,dataset:{}})}},
    async fetch(path,opts){
      if(offline)throw new Error('simulated disconnect');
      let result;
      if(opts.method==='POST'){
        posts.push({path,...Object.fromEntries(opts.body)});
        if(path==='/matter/reset'&&resetError)return {ok:false,status:403,text:async()=>''};
        result={ok:true};
      }else if(path==='/status')result=state;
      else if(path==='/config')result={setup_ap:ap,token,url,ip:state.ip,manual_code:code};
      else if(path==='/networks')result=[{ssid:'Test',rssi:-60,secure:true},{ssid:'Test',rssi:-80,secure:true}];
      else throw new Error('unexpected request: '+path);
      return {status:200,ok:true,json:async()=>structuredClone(result)};
    }
  };
  script.runInNewContext(env,{timeout:2000});
  assert.equal(typeof poll,'function');
  return {state,posts,el,prompts,answer(value,error=false){confirmation=value;resetError=error},async refresh(changes={},disconnect=false){
    offline=disconnect;Object.assign(state,changes);await poll();await flush();
    assert.equal(el('connection-note').hidden,!disconnect);
  }};
}
function hiddenCode(el){
  assert.equal(el('qr-block').hidden,true);
  assert.ok(!el('qr-image').src);
  assert.equal(el('manual-code').textContent,'');
}
function shownCode(el){
  assert.equal(el('qr-block').hidden,false);
  assert.match(el('qr-image').src,/^\/matter\/qr\.svg/);
  assert.equal(el('manual-code').textContent,code);
  assert.equal(el('reopen-pairing').hidden,true);
}
async function main(){
  // Simulate a stale open flag and a non-empty code even on the setup AP.
  const ap=load(true);await flush();
  hiddenCode(ap.el);
  assert.equal(ap.el('wifi-fields').disabled,false);
  assert.equal(ap.el('nearby').hidden,false);
  const list=ap.el('net-list');
  assert.equal(list.options.filter(x=>x.dataset.name==='Test').length,1);
  list.value=list.options.find(x=>x.dataset.name==='Test').value;list.onchange();
  assert.equal(ap.el('ssid').value,'Test');
  const submit=()=>ap.el('wifi-form').onsubmit({preventDefault(){}});
  ap.el('psk').value='short';await submit();assert.equal(ap.posts.length,0);
  ap.el('psk').value='fake-test';await submit();await flush();
  assert.deepEqual(ap.posts,[{path:'/wifi',token,ssid:'Test',psk:'fake-test'}]);
  assert.equal(ap.el('psk').value,'');
  assert.match(ap.el('wifi-result').textContent,/連線成功後熱點會關閉/);
  // A manually reopened AP can also coexist with an already-connected STA.
  await ap.refresh({wifi:true});hiddenCode(ap.el);
  assert.equal(ap.el('ap-status').textContent,'設定熱點：已開啟');
  assert.equal(ap.el('wifi-status').textContent,'Wi-Fi：已連線');
  assert(ap.el('matter-reset').hidden);
  await ap.refresh({paired:true});hiddenCode(ap.el);
  await ap.el('reset-matter').onclick();await ap.el('reopen-pairing').onclick();
  assert.equal(ap.prompts.length,0);assert.equal(ap.posts.length,1);
  assert(!ap.el('wifi-fields').disabled);
  ap.el('psk').value='temp-secret';await ap.refresh({setup:false});
  assert(ap.el('wifi-fields').disabled);assert.equal(ap.el('psk').value,'');
  await submit();assert.equal(ap.posts.length,1);


  const {el,state,posts,refresh}=load(false);await flush();
  shownCode(el);
  assert.equal(el('local-url').href,url);
  assert(el('wifi-fields').disabled);
  assert(!el('matter-reset').hidden);
  await refresh({setup:true});shownCode(el);
  assert(!el('wifi-fields').disabled);
  assert.equal(el('ap-status').textContent,'設定熱點：已開啟');
  assert.equal(el('wifi-status').textContent,'Wi-Fi：已連線');
  await refresh({setup:false});shownCode(el);
  assert(el('wifi-fields').disabled);
  assert.equal(el('local-ip').textContent,state.ip);
  assert.ok(el('wifi-pill').classList.contains('good'));
  assert.equal(el('ac-controls').hidden,false);
  assert.equal(el('dh-controls').hidden,true);
  assert.match(el('ac-energy-kwh').textContent,/12\.3/);
  assert.equal(el('sensor-temperature').textContent,'27.5');
  await el('ac-power').onclick();await flush();
  assert.deepEqual(posts.pop(),{path:'/control',token,command:'power',value:'0'});
  await refresh({wifi:false});hiddenCode(el);
  assert.equal(el('reopen-pairing').hidden,true);
  assert(el('matter-reset').hidden);
  await refresh({wifi:true,ready:false});hiddenCode(el);
  assert(el('matter-reset').hidden);
  state.appliance.locked=false;
  await refresh({ready:true});hiddenCode(el);
  assert(el('matter-reset').hidden);
  state.appliance.locked=true;state.appliance.status='profile_mismatch';
  await refresh();hiddenCode(el);
  assert(!el('matter-reset').hidden);
  await refresh({ready:false});assert(!el('matter-reset').hidden);
  state.ready=true;
  state.appliance.status='connected';
  await refresh();shownCode(el);
  await refresh({open:false});hiddenCode(el);
  assert.equal(el('reopen-pairing').hidden,false);
  await el('reopen-pairing').onclick();
  assert.deepEqual(posts.pop(),{path:'/pairing',token});
  await refresh({open:true});shownCode(el);
  await refresh({},true);hiddenCode(el);
  assert.equal(el('device-control').hidden,true);
  assert.equal(el('wifi-fields').disabled,true);
  await refresh();shownCode(el);
  await refresh({paired:true});hiddenCode(el);
  assert.equal(el('reopen-pairing').hidden,true);
  assert.ok(el('matter-pill').classList.contains('good'));
  assert.equal(el('wifi-fields').disabled,true);
  assert.equal(el('wifi-lock').hidden,false);
  await refresh({open:false,setup:true});hiddenCode(el);
  assert.equal(el('wifi-fields').disabled,false);
  assert.equal(el('wifi-unlocked').hidden,false);
  await refresh({setup:false});assert.equal(el('wifi-fields').disabled,true);
  await refresh({appliance:{...state.appliance,type:'dehumidifier',tank_full:1}});
  assert.equal(el('dh-controls').hidden,false);
  assert.equal(el('ac-controls').hidden,true);
  assert.equal(el('return-air-card').hidden,true);
  assert.ok(!el('dh-tank-pill').classList.contains('good'));
  state.appliance.tank_full=0;await refresh();
  assert.ok(el('dh-tank-pill').classList.contains('good'));
  state.appliance.online=false;await refresh();
  assert.equal(el('device-control').hidden,true);
  // Matter actions exist only on the home LAN. No AP/BOOT authorization is
  // required. A denied destructive action must never automatically repeat.
  const lan=load(false);await flush();
  const reset=()=>lan.el('reset-matter').onclick();
  await lan.refresh({paired:true,ready:false,setup:false});
  assert(!lan.el('matter-reset').hidden&&lan.el('wifi-fields').disabled);
  for(const wrong of [null,'','reset','RESET ']){
    lan.answer(wrong);await reset();assert.equal(lan.posts.length,0);
  }
  assert.match(lan.prompts[0],/所有 Matter 平台.*Wi-Fi.*MQTT.*家電識別.*固定配對碼/);
  await lan.refresh({setup:true});lan.answer('RESET',true);await reset();await flush();
  assert.deepEqual(lan.posts,[{path:'/matter/reset',token,confirm:'RESET'}]);
  assert(!lan.el('reset-matter').disabled);
  await lan.refresh({setup:false});lan.answer('RESET');
  await Promise.all([reset(),reset()]);assert.equal(lan.posts.length,2);
  assert.deepEqual(lan.posts.at(-1),{path:'/matter/reset',token,confirm:'RESET'});
  assert(lan.el('reset-matter').disabled&&!lan.el('matter-reset-result').hidden);
  await lan.refresh({open:true,ready:true,paired:false});hiddenCode(lan.el);
  assert(lan.el('reopen-pairing').hidden);
  console.log('PASS: Wi-Fi setup lock, AP + STA, QR and pairing LAN only, typed Matter reset, no retries, AC and dehumidifier UI');
}
main().catch(err=>{console.error(err);process.exitCode=1});
