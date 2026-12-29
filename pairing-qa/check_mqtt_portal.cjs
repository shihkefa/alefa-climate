'use strict';
// Offline UI and HTTP checks. No real Wi-Fi, broker or serial port is used.
const {readFileSync}=require('node:fs');
const {join}=require('node:path');
const {gunzipSync}=require('node:zlib');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const dir=join(__dirname,'../universal_c6_components/pairing_portal');
const html=readFileSync(join(dir,'portal.html'),'utf8');
const packed=readFileSync(join(dir,'portal_ui.h'),'utf8').match(/0x[0-9a-f]{2}/gi);
assert.equal(gunzipSync(Buffer.from(packed.map(Number))).toString(),html);
const script=new vm.Script(html.split('<script>')[1].split('</script>')[0],{filename:'portal.html'});
const flush=()=>new Promise(resolve=>setImmediate(resolve));
const nodes=new Map(),posts=[],copies=[];
for(const [tag,id] of html.matchAll(/<[^<>]*\bid="([^"]+)"[^<>]*>/g)){
  assert(!nodes.has(id),'duplicate id '+id);
  const classes=new Set((tag.match(/class="([^"]+)"/)?.[1]||'').split(' '));
  nodes.set(id,{hidden:/\shidden\b/.test(tag),disabled:/\sdisabled\b/.test(tag),
    value:'',textContent:'',type:tag.match(/type="([^"]+)"/)?.[1]||'',checked:false,
    classList:{toggle(k,v){if(v)classes.add(k);else classes.delete(k)},contains:k=>classes.has(k)},
    setAttribute(k,v){this[k]=v},removeAttribute(k){delete this[k]},
    querySelectorAll:()=>[],querySelector:()=>null,options:[],add(o){this.options.push(o)},
    get selectedOptions(){return this.options.filter(o=>o.value===this.value)}
  });
}
const el=id=>{assert(nodes.has(id),id);return nodes.get(id)};
const mq=id=>el('mqtt-'+id);
const name='alefa-climate-test',token='test-only';
let saved={enabled:false,host:'',port:1883,username:'',topic:'',has_password:false,tls:false};
let poll,offline=false,allow=false,status='disabled',ap=false,paired=true,reply=null,configReads=0;
const env={
  URLSearchParams,TextEncoder,AbortController,Option:class{constructor(text,value){Object.assign(this,{text,value,dataset:{}})}},
  document:{activeElement:null,getElementById:el,querySelectorAll:()=>[]},
  window:{isSecureContext:true},navigator:{clipboard:{async writeText(s){copies.push(s)}}},
  setInterval:f=>poll=f,setTimeout:()=>0,clearTimeout(){},
  async fetch(path,opts){
    assert.equal(opts.cache,'no-store');
    if(offline)throw Error('test offline');
    let data,code=200;
    if(path==='/status'){
      data={wifi:!ap,setup:allow,paired,ready:true,open:!paired,mqtt:{editable:allow,status},
        appliance:{locked:true,online:false,status:'no_response'}};
    }else if(path==='/config'){
      configReads++;
      data={token,name,setup_ap:ap,url:'http://'+name+'.local/',
        mqtt:{...saved,...(allow?{}:{host:'',username:'',has_password:false}),editable:allow,
          base:(saved.topic||'alefa')+'/'+name}};
    }else if(path==='/networks')data=[{ssid:'test',secure:true,rssi:-45}];
    else if(path==='/mqtt'){
      assert.equal(opts.method,'POST');assert(opts.body instanceof URLSearchParams);
      const f=Object.fromEntries(opts.body);
      assert.equal(f.token,token);assert(opts.body.toString().length<=1024);
      posts.push(f);
      if(reply){data={error:reply.error};code=reply.status;}
      else{
        saved={enabled:f.enabled==='1',tls:f.tls==='1',port:Number(f.port),
          username:f.username,host:f.host,topic:f.topic,
          has_password:!!f.password||(saved.has_password&&f.clear_password==='0')};
        data={ok:true};
      }
    }else throw Error('unexpected '+path);
    return {ok:code===200,status:code,json:async()=>structuredClone(data)};
  }
};
const tick=async()=>{await poll();await flush()};
const submit=async()=>{await mq('form').onsubmit({preventDefault(){}});await flush()};
const rejected=async(pattern)=>{const n=posts.length;await submit();assert.equal(posts.length,n);assert.match(mq('result').textContent,pattern)};
(async()=>{
  script.runInNewContext(env,{timeout:2000});await flush();
  assert(!mq('card').hidden&&mq('form').hidden&&mq('fields').disabled&&!mq('lock').hidden);
  assert.equal(mq('status').textContent,'未啟用');
  assert.match(html,/id="mqtt-lock"[^>]*>[^<]*短按 BOOT 5 下/);
  assert(el('wifi-fields').disabled);
  assert.equal(mq('base').textContent,'alefa/'+name);
  await mq('copy').onclick();await mq('copy-power').onclick();
  assert.deepEqual(copies,['alefa/'+name,'alefa/'+name+'/set/power']);
  await submit();assert.equal(posts.length,0);
  const initial=configReads;allow=true;await tick();
  assert.equal(configReads,initial+1);
  assert(!el('wifi-fields').disabled);
  assert.equal(el('ap-status').textContent,'設定熱點：已開啟');
  assert.equal(el('wifi-status').textContent,'Wi-Fi：已連線');
  assert(!mq('form').hidden&&!mq('fields').disabled&&mq('lock').hidden);
  assert.equal(mq('port').value,'1883');assert(!mq('tls').checked&&!mq('enabled').checked);
  const tls=on=>{mq('tls').checked=on;mq('tls').onchange()};
  tls(true);assert.equal(mq('port').value,'8883');assert(!mq('tls-help').hidden);
  tls(false);assert.equal(mq('port').value,'1883');assert(mq('tls-help').hidden);
  mq('port').value='9010';tls(true);assert.equal(mq('port').value,'9010');
  mq('enabled').checked=true;
  for(const host of ['','mqtt://server','127.0.0.1:1883','server/path','1.2.3.999','1.2.3.04','192.1','a..b','bad_name','-test','a'.repeat(64)+'.test']){
    mq('host').value=host;await rejected(/IPv4/);
  }
  mq('host').value='broker.example';
  for(const port of ['','0','01883','1.5','-1','65536','1e4']){
    mq('port').value=port;await rejected(/連接埠/);
  }
  mq('port').value='8883';
  for(const topic of ['#','a/+','/a','a//b','a/','a/b/..','./b','a ?','a'.repeat(64)]){
    mq('topic').value=topic;await rejected(/主題/);
  }
  mq('topic').value='home/air-1';
  mq('password').value='客'.repeat(32);await rejected(/位元組/);
  mq('password').value='test + & = % 假密碼';await rejected(/帳號/);
  mq('user').value='戶'.repeat(22);await rejected(/位元組/);
  mq('user').value='bad\u0000';await rejected(/控制字元/);
  mq('user').value='local demo';
  // Status traffic and Matter reopening must never overwrite work in progress.
  paired=false;await tick();await tick();
  assert.equal(mq('host').value,'broker.example');assert.equal(mq('password').value,'test + & = % 假密碼');
  mq('show').onclick();assert.equal(mq('password').type,'text');
  await Promise.all([submit(),submit()]);
  assert.deepEqual(posts,[{token,enabled:'1',tls:'1',host:'broker.example',port:'8883',topic:'home/air-1',
    username:'local demo',password:'test + & = % 假密碼',clear_password:'0'}]);
  assert.equal(mq('password').value,'');assert.equal(mq('password').type,'password');
  assert(!mq('clear-label').hidden);assert.match(mq('password').placeholder,/保留/);
  assert.equal(mq('base').textContent,'home/air-1/'+name);
  assert.equal(mq('power').textContent,'home/air-1/'+name+'/set/power');
  for(const [key,value] of [['host','192.168.1.10'],['port','1883'],['user','new-user']]){
    const old=mq(key).value;mq(key).value=value;await rejected(/重新輸入密碼/);mq(key).value=old;
  }
  mq('tls').checked=false;await rejected(/重新輸入密碼/);mq('tls').checked=true;
  mq('topic').value='';await submit();assert.equal(posts.at(-1).password,'');assert.equal(posts.at(-1).clear_password,'0');
  assert(saved.has_password);assert.equal(mq('base').textContent,'alefa/'+name);
  mq('password').value='to-be-cleared';mq('clear').checked=true;mq('clear').onchange();
  assert.equal(mq('password').value,'');assert(mq('password').disabled);
  mq('user').value='';mq('host').value='192.168.1.10';tls(false);await submit();
  assert(!saved.has_password);assert.equal(posts.at(-1).clear_password,'1');assert(mq('clear-label').hidden);
  for(const [key,expected] of Object.entries({waiting_wifi:'等待 Wi-Fi',waiting_time:'等待校時',connecting:'連線中',
      disconnected:'連線中斷',auth_error:'帳密驗證失敗',error:'連線失敗',connected:'已連線'})){
    status=key;await tick();assert.equal(mq('status').textContent,expected);
    assert.equal(mq('pill').classList.contains('good'),key==='connected');
  }
  const before=configReads;mq('user').value='draft';mq('password').value='do-not-copy';
  for(const [err,http,expected] of [['invalid',400,/檢查/],['storage',500,/儲存/],['password_required',409,/重新輸入/],['do-not-copy',500,/確認儲存/]]){
    const n=posts.length;reply={error:err,status:http};await submit();assert.equal(posts.length,n+1);
    assert.match(mq('result').textContent,expected);assert(!mq('result').textContent.includes('do-not-copy'));
  }
  assert.equal(configReads,before);const count=posts.length;
  allow=false;reply={error:'locked',status:403};await submit();assert.equal(posts.length,count+1);
  assert(mq('form').hidden&&mq('fields').disabled);assert.equal(mq('password').value,'');
  assert.equal(mq('host').value,'');assert.equal(mq('user').value,'');
  assert.match(mq('result').textContent,/短按 BOOT 5 下/);
  assert(el('wifi-fields').disabled);
  assert.equal(mq('status').textContent,'已連線');await submit();assert.equal(posts.length,count+1);
  allow=true;reply=null;await tick();assert.equal(mq('host').value,'192.168.1.10');
  mq('password').value='temporary';allow=false;await tick();
  assert(mq('fields').disabled);assert.equal(mq('password').value,'');
  allow=true;await tick();mq('password').value='temporary';offline=true;await tick();
  assert(mq('fields').disabled&&mq('form').hidden);assert.equal(mq('password').value,'');
  assert.equal(mq('status').textContent,'待確認');
  ap=true;offline=false;await tick();assert(!mq('fields').disabled);
  mq('enabled').checked=false;mq('host').value='';await submit();
  assert(!saved.enabled);assert.equal(posts.at(-1).enabled,'0');
  console.log('PASS: embedded MQTT UI, BOOT AP lock and concurrent STA, status polling, TLS ports, validation, credential reuse/clearing, duplicate suppression, topic copy and offline/error handling');
})().catch(e=>{console.error(e);process.exitCode=1});

