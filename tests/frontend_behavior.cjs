// Execute the shipped inline script against a small DOM; never send network requests.
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const script = JSON.parse(fs.readFileSync(0, 'utf8'));
function setup() {
  const elements = new Map();
  const element = id => {
    if (!elements.has(id)) elements.set(id, {value:'', disabled:false, checked:false, handlers:{}, addEventListener(name, fn){ this.handlers[name] = fn; }, focus(){}, setSelectionRange(){}});
    return elements.get(id);
  };
  const levels = ['light', 'standard', 'deep'].map(value => Object.assign(element(value), {value}));
  const storage = new Map([['voiceInjectorTokenV1', 't'.repeat(32)], ['voiceInjectorPolishV1', 'true']]);
  const timers = new Map(); let counter = 0; const requests = [];
  const sandbox = {
    document:{getElementById:element, querySelectorAll:()=>levels},
    location:{origin:'https://phone.example',hash:''},
    localStorage:{getItem:key=>storage.get(key),setItem:(key,value)=>storage.set(key,value),removeItem:key=>storage.delete(key)},
    window:{addEventListener(){}}, navigator:{}, history:{}, URLSearchParams, AbortController,
    crypto:{randomUUID:()=> 'test-message-001'},
    setTimeout(fn, delay){ timers.set(++counter, {fn, delay}); return counter; },
    clearTimeout(id){timers.delete(id);},
    fetch(url, options){ return new Promise((resolve,reject)=>{
      requests.push({url,options,resolve,reject});
      options.signal.addEventListener('abort', ()=>reject(Object.assign(new Error('aborted'), {name:'AbortError'})));
    }); },
  };
  vm.runInNewContext(script, sandbox);
  return {element,timers,requests};
}
(async () => {
  const app = setup();
  app.element('text-input').value = 'first\nline';
  const sending = app.element('send-btn').handlers.click();
  assert.equal(app.element('text-input').disabled, true);
  assert.equal(app.element('ime-btn').disabled, true);
  assert.equal(JSON.parse(app.requests[0].options.body).text, 'first line');
  assert.ok([...app.timers.values()].some(t=>t.delay === 43000)); // configured 30s + 8s paste + 5s margin
  app.element('text-input').handlers.input();
  assert.equal(app.timers.size, 1); // no queued automatic send
  // Even an external script changing a disabled field must not lose the new draft.
  app.element('text-input').value = 'new draft';
  app.requests[0].resolve({ok:true,json:async()=>({status:'ok',polish:{status:'disabled'}})});
  await sending;
  assert.equal(app.element('text-input').value, 'new draft');
  assert.equal(app.element('text-input').disabled, false);
  assert.equal(app.element('ime-btn').disabled, false);
  assert.equal(app.timers.size, 0);
  const timeout = setup(); timeout.element('text-input').value = 'keep me';
  const pending = timeout.element('send-btn').handlers.click();
  [...timeout.timers.values()][0].fn();
  await pending;
  assert.equal(timeout.requests.length, 1); // abort never retries fallback
  assert.equal(timeout.element('text-input').value, 'keep me');
  assert.match(timeout.element('status').textContent, /结果未知/);
  assert.equal(timeout.element('send-btn').disabled, false);
  const busy = setup(); busy.element('text-input').value = 'keep busy draft';
  const blocked = busy.element('send-btn').handlers.click();
  busy.requests[0].resolve({ok:false,status:409,json:async()=>({message:'同一条文字仍在处理中'})});
  await blocked;
  assert.equal(busy.element('text-input').value, 'keep busy draft');
  assert.match(busy.element('status').textContent, /处理中/);
  assert.equal(busy.requests.length, 1);
  console.log('frontend behavior: passed');
})().catch(error => {console.error(error); process.exitCode=1;});
