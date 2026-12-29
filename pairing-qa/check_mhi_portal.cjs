const {readFileSync}=require('node:fs');
const {join}=require('node:path');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const html=readFileSync(join(__dirname,'../universal_c6_components/pairing_portal/portal.html'),'utf8');
const all=html.split('<script>').pop().split('</script>')[0];
new vm.Script(all);
const nodes={};
function $(id){
 return nodes[id]??={
   querySelectorAll(){return []},querySelector(){return null},
   classList:{toggle(k,on){this[k]=on},contains(k){return !!this[k]}}
 };
}
let sent;
const env={$,document:{activeElement:null}, controlBusy:false,controlReady:false,sendControl(...args){sent=args}};
vm.createContext(env);
vm.runInContext(all.slice(all.indexOf('function serviceValue('),all.indexOf('async function sendControl(')),env);
for(const line of all.split('\n').filter(x=>/^\$\('ac-(vertical|horizontal)'\).onclick=/.test(x)))vm.runInContext(line,env);
for(const bytes of [20,33,20]){
 const a={protocol:'MHI CNS SPI',online:true,type:'air_conditioner',mode:3,speed:0,target:25,
   vertical_swing_available:true,horizontal_swing_available:bytes===33,
   mhi_frame_bytes:bytes,vertical_swing:0,horizontal_swing:bytes===33?1:null};
 env.renderControls(a);
 assert.equal($('ac-horizontal').disabled,bytes!==33);
 assert.equal($('ac-vertical').disabled,false);
 assert.match($('device-control-caption').textContent,new RegExp('三菱重工.*'+bytes));
 $('ac-vertical').onclick();assert.deepEqual(sent,['vertical',1]);
 if(bytes===33){$('ac-horizontal').onclick();assert.deepEqual(sent,['horizontal',0]);}
 env.renderControls({...a,online:false});
 assert.equal($('device-control').hidden,true);
}
console.log('PASS portal JS syntax, MHI short/long/short, captions, swing buttons and offline state');
