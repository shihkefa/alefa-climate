/** Run the actual portal inline JavaScript with an HTML-derived minimal DOM.
 * No browser, network, real credentials, or npm dependencies are used.
 * This checks event wiring and rendered states; it does not test physical UART.
 */
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const html = fs.readFileSync(path.join(__dirname, '..', 'universal_c6_components', 'pairing_portal', 'portal.html'), 'utf8');
const inline = html.match(/<script>([\s\S]*?)<\/script>/)[1];
const voidTags = new Set(['meta', 'link', 'input', 'img', 'br', 'hr']);

function decode(value) {
  return value.replace(/&amp;/g, '&').replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&lt;/g, '<').replace(/&gt;/g, '>');
}
class Element {
  constructor(tagName, attrs = {}) {
    this.tagName = tagName.toLowerCase();
    this.attributes = {...attrs};
    this.children = [];
    this.parentElement = null;
    this.dataset = {};
    this.style = {};
    this.textContent = '';
    this.className = attrs.class || '';
    this.value = attrs.value || '';
    this.type = attrs.type || '';
    this.id = attrs.id || '';
    this.hidden = 'hidden' in attrs;
    this.disabled = 'disabled' in attrs;
    for (const key of ['min', 'max', 'step', 'href', 'src']) this[key] = attrs[key] || '';
    for (const [key, value] of Object.entries(attrs)) {
      if (key.startsWith('data-')) this.dataset[key.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase())] = value;
    }
    this.classList = {
      contains: name => this.className.split(/\s+/).includes(name),
      toggle: (name, force) => {
        const set = new Set(this.className.split(/\s+/).filter(Boolean));
        const add = force === undefined ? !set.has(name) : force;
        if (add) set.add(name); else set.delete(name);
        this.className = [...set].join(' ');
        return add;
      },
      add: (...names) => names.forEach(name => this.classList.toggle(name, true)),
      remove: (...names) => names.forEach(name => this.classList.toggle(name, false)),
    };
  }
  get parentNode() { return this.parentElement; }
  append(child) { child.parentElement = this; this.children.push(child); }
  appendChild(child) { this.append(child); return child; }
  remove() { if (this.parentElement) this.parentElement.children = this.parentElement.children.filter(c => c !== this); }
  select() {}
  setAttribute(name, value) { this.attributes[name] = String(value); if (name in this) this[name] = value; }
  getAttribute(name) { return this.attributes[name] ?? null; }
  removeAttribute(name) { delete this.attributes[name]; if (name in this) this[name] = ''; }
  matches(selector) {
    const tag = selector.match(/^[\w-]+/);
    if (tag && this.tagName !== tag[0]) return false;
    for (const [, id] of selector.matchAll(/#([\w-]+)/g)) if (this.id !== id) return false;
    for (const [, cls] of selector.matchAll(/\.([\w-]+)/g)) if (!this.classList.contains(cls)) return false;
    for (const [, name, value] of selector.matchAll(/\[([\w-]+)(?:=["']?([^\]"']+)["']?)?\]/g)) {
      if (!(name in this.attributes)) return false;
      if (value !== undefined && this.attributes[name] !== value) return false;
    }
    return true;
  }
  closest(selector) { for (let node = this; node; node = node.parentElement) if (node.matches(selector)) return node; return null; }
  querySelectorAll(selector) {
    const groups = selector.split(',').map(group => group.trim().split(/\s+/));
    const descendants = [];
    const walk = node => node.children.forEach(child => { descendants.push(child); walk(child); });
    walk(this);
    return descendants.filter(node => groups.some(parts => {
      if (!node.matches(parts.at(-1))) return false;
      let ancestor = node.parentElement;
      for (let i = parts.length - 2; i >= 0; --i) {
        while (ancestor && !ancestor.matches(parts[i])) ancestor = ancestor.parentElement;
        if (!ancestor) return false;
        ancestor = ancestor.parentElement;
      }
      return true;
    }));
  }
  querySelector(selector) { return this.querySelectorAll(selector)[0] || null; }
}
function parseDom(markup) {
  const root = new Element('document');
  const stack = [root];
  for (const token of markup.matchAll(/<!--[\s\S]*?-->|<[^>]*>|[^<]+/g)) {
    const text = token[0];
    if (text.startsWith('<!--') || text.startsWith('<!')) continue;
    if (!text.startsWith('<')) { stack.at(-1).textContent += decode(text); continue; }
    if (text.startsWith('</')) {
      const tag = text.match(/^<\/\s*([\w-]+)/)?.[1];
      while (stack.length > 1) { const popped = stack.pop(); if (popped.tagName === tag) break; }
      continue;
    }
    const match = text.match(/^<([\w-]+)([\s\S]*?)\/?>$/);
    if (!match) continue;
    const attrs = {};
    for (const a of match[2].matchAll(/([:\w-]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?/g)) attrs[a[1]] = decode(a[2] ?? a[3] ?? a[4] ?? '');
    const node = new Element(match[1], attrs);
    stack.at(-1).append(node);
    if (!voidTags.has(node.tagName) && !text.endsWith('/>')) stack.push(node);
  }
  root.getElementById = id => root.querySelector('#' + id);
  root.createElement = tag => new Element(tag);
  root.body = root.querySelector('body');
  root.execCommand = () => true;
  return root;
}
const document = parseDom(html.split('<script>')[0]);
const $ = id => { const node = document.getElementById(id); assert(node, `Missing element ${id}`); return node; };
const config = {name: 'alefa-climate-test', url: 'http://alefa-climate-test.local/', ip: '192.0.2.10', token: 'public-test-token', manual_code: '12345678901'};
function appliance(type = 'air_conditioner', protocol = 'TaiSEIA') {
  const services = Object.fromEntries([1,3,4,5,6,8,10,11,12,14,16,19,20,22,23,24,26,27,30,32,41,57].map(n => [String(n), 0]));
  services['3'] = 50;
  return {type, protocol, status: 'connected', online: true, power: true, mode: 3, speed: 0, target: 24, brand: 'Test', model: 'Fixture', return_air_temperature: 25.5, energy_raw: 123, tank_full: 0, services};
}
let fixture = {schema_version:3, paired:false, open:true, ready:true, setup:false, wifi:true, ip:config.ip, appliance:appliance()};
let failStatus = false;
const requests = [];
const copied = [];
const timers = new Map();
let timerId = 0;
function response(status, data) { return {ok:status < 400, status, json:async()=>structuredClone(data), text:async()=>typeof data === 'string' ? data : JSON.stringify(data)}; }
async function fetchStub(url, options = {}) {
  const fields = options.body ? Object.fromEntries(new URLSearchParams(options.body)) : {};
  requests.push({url, method:options.method || 'GET', fields});
  if (url === '/status') { if (failStatus) throw Error('Simulated device disconnected'); return response(200, fixture); }
  if (url === '/config') return response(200, {...config, manual_code:fixture.open ? config.manual_code : ''});
  if (['/control','/wifi','/pairing'].includes(url)) {
    if (fields.token !== config.token) return response(403, 'Invalid setup request');
    if (url === '/wifi' && fixture.paired && !fixture.setup) return response(403, 'Setup closed');
    if (url === '/pairing') fixture.open = true;
    return response(url === '/control' ? 202 : 200, {ok:true});
  }
  throw Error('Unexpected fetch ' + url);
}
const sandbox = {document, console, fetch:fetchStub, URLSearchParams, TextEncoder, AbortController,
  navigator:{clipboard:{writeText:async text=>copied.push(text)}}, window:{isSecureContext:true},
  setTimeout:(fn, ms)=>{const id=++timerId;timers.set(id,{fn,ms});return id;}, clearTimeout:id=>timers.delete(id),
  setInterval:()=>0, clearInterval:()=>{}, structuredClone};
const instrumented = inline.replace('refresh();setInterval(refresh,3000);', 'globalThis.__portal={render,renderControls,renderEnvironment,refresh,setConfig};refresh();setInterval(refresh,3000);');
assert.notEqual(instrumented, inline, 'Cannot locate portal boot call for test instrumentation');
vm.createContext(sandbox);
vm.runInContext(instrumented, sandbox, {filename:'actual-portal-inline.js'});
async function settle() { for (let i=0;i<15;i++) await Promise.resolve(); }
function render(a = fixture.appliance) { fixture.appliance = a; sandbox.__portal.render(fixture); sandbox.__portal.renderEnvironment(a); }
function posts() { return requests.filter(r=>r.method === 'POST'); }
async function dispatch(node, event = 'onclick') {
  assert.equal(typeof node[event], 'function', `Missing ${event} binding on #${node.id || node.tagName}`);
  if (node.disabled) return;
  for(let p=node.parentElement;p;p=p.parentElement) if(p.disabled || p.hidden) return;
  await node[event]({preventDefault(){}});
  await settle();
}
let checked = 0;
async function expectCommand(node, event, expected) {
  const before = posts().length;
  await dispatch(node,event);
  const actual = posts().slice(before);
  assert.equal(actual.length, 1, `Expected one POST for ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`);
  assert.equal(actual[0].url, '/control');
  assert.deepEqual(actual[0].fields, {token:config.token,...Object.fromEntries(Object.entries(expected).map(([k,v])=>[k,String(v)]))});
  assert.equal($('control-result').textContent,'指令已排入佇列，等待設備回報。');
  checked++;
}
async function run() {
  await settle();
  assert(sandbox.__portal);
  assert.equal($('local-ip').textContent, config.ip);
  assert.equal($('manual-code').textContent, config.manual_code);
  assert.equal($('qr-block').hidden,false);
  assert.match($('qr-image').src,/^\/matter\/qr.svg\?t=/);
  assert.equal($('ac-fan').querySelectorAll('[data-fan="0"]').length,1,'AC Auto fan must exist');
  assert.equal($('dh-fan').querySelectorAll('[data-fan="0"]').length,0,'DH auto speed must not be an off command');
  assert.equal($('dh-humidity').min,'40');
  assert.equal($('dh-humidity').max,'70');

  for (const power of [true,false]) {
    const a=appliance();a.power=power;render(a);
    await expectCommand($('ac-power'),'onclick',{command:'power',value:power?0:1});
  }
  for (const value of [0,1,3,4,7,8]) {render(appliance());$('ac-mode').value=String(value);await expectCommand($('ac-mode'),'onchange',{command:'mode',value});}
  for (const value of [16,24,30]) {render(appliance());$('ac-target').value=String(value);await dispatch($('ac-target'),'oninput');assert.equal($('ac-target-value').textContent,value+' °C');await expectCommand($('ac-target'),'onchange',{command:'target',value});}
  // A 3-second status poll must not overwrite an in-progress temperature drag.
  render(appliance());document.activeElement=$('ac-target');$('ac-target').value='29';
  await dispatch($('ac-target'),'oninput');
  const polled=appliance();polled.target=22;render(polled);
  assert.equal($('ac-target').value,'29');assert.equal($('ac-target-value').textContent,'29 °C');
  await expectCommand($('ac-target'),'onchange',{command:'target',value:29});
  document.activeElement=null;render(polled);
  assert.equal($('ac-target').value,'22');assert.equal($('ac-target-value').textContent,'22 °C');
  for (const button of $('ac-fan').querySelectorAll('[data-fan]')) {render(appliance());await expectCommand(button,'onclick',{command:'fan',value:button.dataset.fan});}
  for (const [raw,ui] of [[0,0],[1,1],[2,1],[3,2],[4,3],[5,3]]) {
    const a=appliance();a.speed=raw;render(a);
    assert.equal($('ac-fan').querySelectorAll('.active').map(n=>n.dataset.fan).join(','),String(ui),`AC speed ${raw} active mapping`);
  }
  for (const [id,service,command] of [['ac-vertical',14,'vertical'],['ac-horizontal',16,'horizontal']]) {
    for(const current of [0,1]) {const a=appliance();a.services[service]=current;render(a);await expectCommand($(id),'onclick',{command,value:current?0:1});}
  }
  for (const button of $('ac-controls').querySelectorAll('button[data-service]')) {
    for(const current of [0,1]) {const a=appliance();a.services[button.dataset.service]=current;render(a);await expectCommand(button,'onclick',{command:'service',service:button.dataset.service,value:(Number(button.dataset.service)===30?current?1:0:current?0:1)});}
  }
  for (const input of $('ac-controls').querySelectorAll('input[data-service]')) {
    for(const value of [0,60,1440]) {render(appliance());input.value=String(value);await dispatch(input,'oninput');assert.equal(input.parentNode.querySelector('output').textContent,' '+value+' 分鐘');await expectCommand(input,'onchange',{command:'service',service:input.dataset.service,value});}
  }
  for (const [raw,expected] of [[null,'— kWh'],[undefined,'— kWh'],[0,'0.0 kWh'],[123,'12.3 kWh']]) {
    const a=appliance();a.energy_raw=raw;render(a);assert.equal($('ac-energy-kwh').textContent,expected);
  }
  const s21=appliance('air_conditioner','Daikin S21');s21.services={};s21.energy_raw=null;render(s21);
  for(const node of [...$('ac-controls').querySelectorAll('[data-service]'),$('ac-vertical'),$('ac-horizontal')]) {
    assert(node.disabled,`S21 unsupported control remains enabled: ${node.id || node.dataset.service}`);
    const before=posts().length;await dispatch(node,node.tagName==='button'?'onclick':'onchange');assert.equal(posts().length,before);
  }
  for (const button of $('ac-fan').querySelectorAll('[data-fan]')) {render(s21);await expectCommand(button,'onclick',{command:'fan',value:button.dataset.fan});}

  for (const power of [true,false]) {const a=appliance('dehumidifier');a.power=power;render(a);await expectCommand($('dh-power'),'onclick',{command:'power',value:power?0:1});}
  for (const button of $('dh-fan').querySelectorAll('[data-fan]')) {
    const a=appliance('dehumidifier');a.speed=Number(button.dataset.fan);render(a);
    assert(button.classList.contains('active'));await expectCommand(button,'onclick',{command:'fan',value:button.dataset.fan});
  }
  for(let value=0;value<=9;value++) {render(appliance('dehumidifier'));$('dh-mode').value=String(value);await expectCommand($('dh-mode'),'onchange',{command:'service',service:1,value});}
  for (const [id,service,values] of [['dh-humidity',3,[40,50,70]],['dh-intensity',4,[0,7,15]]]) {
    for (const value of values) {render(appliance('dehumidifier'));$(id).value=String(value);await dispatch($(id),'oninput');assert.equal($(id+'-value').textContent,String(value)+(service===3?' %':''));await expectCommand($(id),'onchange',{command:'service',service,value});}
  }
  for (const button of $('dh-controls').querySelectorAll('button[data-service]')) {
    for(const current of [0,1]) {const a=appliance('dehumidifier');a.services[button.dataset.service]=current;render(a);await expectCommand(button,'onclick',{command:'service',service:button.dataset.service,value:(Number(button.dataset.service)===24?current?1:0:current?0:1)});}
  }
  for(const [tank,text] of [[null,'等待回報'],[0,'水箱正常'],[1,'水箱已滿']]) {
    const a=appliance('dehumidifier');a.tank_full=tank;a.services[10]=tank;render(a);assert.equal($('dh-tank-value').textContent,text);assert.equal($('dh-tank-pill').classList.contains('good'),tank===0);
  }
  const offline=appliance();offline.online=false;render(offline);
  assert($('device-control').hidden);
  assert.equal($('sensor-temperature').textContent,'—');
  const beforeOffline=posts().length;await dispatch($('ac-power'));assert.equal(posts().length,beforeOffline);

  for (const supported of [false,true]) {
    const cn=appliance();cn.protocol='Mitsubishi CN105';cn.brand='Mitsubishi Electric';cn.services={14:1};
    cn.vertical_swing_available=true;cn.horizontal_swing_available=supported;
    if(supported)cn.services[16]=0;
    render(cn);
    assert.equal($('ac-vertical').disabled,false);
    assert.equal($('ac-horizontal').disabled,!supported);
    assert.match($('device-control-caption').textContent,/CN105/);
    await expectCommand($('ac-vertical'),'onclick',{command:'vertical',value:0});
    if(supported)await expectCommand($('ac-horizontal'),'onclick',{command:'horizontal',value:1});
  }
  for(const mode of [3,7,8]) {
    const x=appliance();x.protocol='Daikin X50A';x.mode=mode;x.services={14:1};x.vertical_swing_available=true;x.horizontal_swing_available=false;
    render(x);assert.equal($('ac-vertical').disabled,false);assert.equal($('ac-horizontal').disabled,true);
    assert.equal($('ac-target').disabled,mode===7||mode===8);
    assert.match($('device-control-caption').textContent,/X50A/);
    await expectCommand($('ac-vertical'),'onclick',{command:'vertical',value:0});
  }
  for(const type of ['air_conditioner','dehumidifier'])for(const raw of [0,1]) {
    const a=appliance(type);a.beeper_available=true;const service=type==='air_conditioner'?30:24;a.services[service]=raw;
    render(a);assert.match($('device-control-caption').textContent,/蜂鳴器/);
    const root=$(type==='air_conditioner'?'ac-controls':'dh-controls');const button=root.querySelector('button[data-service="'+service+'"]');
    assert.equal(button.disabled,false);assert.equal(button.classList.contains('active'),raw===0);
    await expectCommand(button,'onclick',{command:'service',service,value:raw===0?0:1});
  }
  // A device may report only a subset of the generic TaiSEIA services.
  for (const type of ['air_conditioner','dehumidifier']) {
    const unknown=appliance(type);unknown.services={};render(unknown);
    const root=$(type==='air_conditioner'?'ac-controls':'dh-controls');
    for(const node of root.querySelectorAll('[data-service]')) assert(node.disabled,'Unreported service must not be represented as controllable');
  }
  // The emulator exposes horizontal POSITION 17 without boolean 16.
  for(const [raw,active] of [[0,true],[1,false],[3,false],[5,false]]) {
    const a=appliance();delete a.services[16];a.services[17]=raw;render(a);
    assert.equal($('ac-horizontal').disabled,false);assert.equal($('ac-horizontal').classList.contains('active'),active);
    await expectCommand($('ac-horizontal'),'onclick',{command:'horizontal',value:active?0:1});
  }
  // Device capabilities confirm support even before the first state value.
  const supported=appliance();supported.services={};supported.supported_services=[0,8,17,30];supported.writable_services=[0,8,17,30];render(supported);
  const purifier=$('ac-controls').querySelector('button[data-service="8"]');assert.equal(purifier.disabled,false);
  assert.equal(purifier.classList.contains('active'),false);await expectCommand(purifier,'onclick',{command:'service',service:8,value:1});
  assert.equal($('ac-horizontal').disabled,false);
  const readonly=appliance();readonly.supported_services=[0,8,16];readonly.writable_services=[0];render(readonly);
  assert.equal(purifier.disabled,true);assert.equal($('ac-horizontal').disabled,true);
  const beforeRead=posts().length;await dispatch(purifier);assert.equal(posts().length,beforeRead);
  fixture.ready=false;fixture.open=false;render(offline);
  assert($('reopen-pairing').hidden && $('qr-block').hidden);
  fixture.ready=true;fixture.open=true;

  render(appliance());
  // Repeated clicks during one in-flight POST must not enqueue duplicates.
  const beforeBusy=posts().length;
  const pending=$('ac-power').onclick();
  await $('ac-power').onclick();
  await pending;await settle();
  assert.equal(posts().length-beforeBusy,1,'Busy control should prevent duplicate POSTs');
  await dispatch($('show-password'));assert.equal($('psk').type,'text');
  await dispatch($('show-password'));assert.equal($('psk').type,'password');
  await dispatch($('copy-url'));assert.equal(copied.at(-1),config.url);
  await dispatch($('copy-manual'));assert.equal(copied.at(-1),config.manual_code);
  $('ssid').value='Public Test Network';$('psk').value='public-test-password';
  const beforeWifi=posts().length;await dispatch($('wifi-form'),'onsubmit');
  assert.deepEqual(posts().slice(beforeWifi),[{url:'/wifi',method:'POST',fields:{token:config.token,ssid:'Public Test Network',psk:'public-test-password'}}]);
  assert.equal($('psk').value,'');
  for(const [ssid,psk] of [['x','short'],['網'.repeat(11),'12345678'],['x','x'.repeat(64)]]) {
    $('ssid').value=ssid;$('psk').value=psk;const before=posts().length;await dispatch($('wifi-form'),'onsubmit');assert.equal(posts().length,before,'Invalid Wi-Fi byte length must not POST');
  }
  fixture.open=false;render(appliance());assert.equal($('reopen-pairing').hidden,false);
  const beforePair=posts().length;await dispatch($('reopen-pairing'));assert.deepEqual(posts().slice(beforePair),[{url:'/pairing',method:'POST',fields:{token:config.token}}]);
  await sandbox.__portal.refresh();await settle();assert.equal($('qr-block').hidden,false);assert.equal($('manual-code').textContent,config.manual_code);
  fixture.paired=true;fixture.open=false;render(appliance());
  assert.equal($('wifi-fields').disabled,true);assert.equal($('qr-block').hidden,true);assert.equal($('reopen-pairing').hidden,true);
  fixture.paired=false;fixture.open=true;render(appliance());

  // A device reboot changes its CSRF token while the existing browser stays open.
  config.token='public-test-token-after-reboot';
  const beforeRetry=posts().length;await dispatch($('ac-power'));
  const retry=posts().slice(beforeRetry);
  assert.equal(retry.length,2,'403 must refresh configuration and retry once');
  assert.equal(retry.at(-1).fields.token,config.token);
  assert.equal($('control-result').classList.contains('error'),false);

  // Loss of /status must not leave stale controls ready for new actions.
  failStatus=true;await sandbox.__portal.refresh();await settle();
  assert($('device-control').hidden || $('ac-power').disabled,'Connection loss must hide or disable controls');
  assert.equal($('sensor-temperature').textContent,'—');
  failStatus=false;await sandbox.__portal.refresh();await settle();assert.equal($('connection-note').hidden,true);
  console.log(`PASS: ${checked} actual portal control bindings and values; AC Auto/DH fixed speeds, state rendering, S21 gating, energy/tank/IP, offline, QR/reopen, copy, Wi-Fi validation, and reboot-token retry`);
}
run().catch(error=>{console.error(error.stack);process.exitCode=1;});
