const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const runtime = import(pathToFileURL(path.join(__dirname,'../src/doudian_auto/ego_runtime.mjs')).href);

function savePage(options={}) {
  const {JSDOM}=require('jsdom');
  const mainCount=options.mainCount??5, detailCount=options.detailCount??4;
  // The page always renders fixed controls (5 main boxes, >=4 detail rows); a
  // short listing leaves trailing ones empty.
  const extraMains=options.extraMains??(5-mainCount), extraPairs=options.extraPairs??(4-detailCount);
  const expected={shop:'销霁百货',product_id:'3848317832962113825',title:'目标商品标题',
    top_fields:['title','image_change','desc','price'],required_fields:['title','image_change','desc'],
    options:['new','onlyPreview','replaceImgsByImgUrls'],
    mains:Array.from({length:mainCount},(_,i)=>`https://p3-aio.ecombdimg.com/obj/ecom-shop-material/main${i}`),
    pairs:Array.from({length:detailCount},(_,i)=>[`https://p3-aio.ecombdimg.com/obj/ecom-shop-material/source${i}`,`https://dy-honor-dd-pub.chengji-inc.com/tmp_upload/2026-10-30/detail${i}.png?dy`])};
  const mainBoxes=expected.mains.map(u=>`<div class="replace-img-item"><div class="add-img-box"><img src="${u}"></div></div>`)
    .concat(Array.from({length:Math.max(0,extraMains)},()=>`<div class="replace-img-item"><div class="add-img-box"></div></div>`));
  const detailRows=expected.pairs.map(pair=>`<div class="base-edit-list">${pair.map(u=>`<div class="add-img-box"><img src="${u}"></div>`).join('')}</div>`)
    .concat(Array.from({length:Math.max(0,extraPairs)},()=>`<div class="base-edit-list"><div class="add-img-box"></div><div class="add-img-box"></div></div>`));
  const dom=new JSDOM(`<header>您好【${expected.shop}】</header><textarea placeholder="请输入商品ID">${expected.product_id}</textarea><textarea name="inputNewContent">${expected.title}</textarea>
    ${expected.required_fields.concat(expected.options).map(v=>`<input type="checkbox" value="${v}" checked>`).join('')}<input id="price" type="checkbox" value="price">
    <input type="radio" name="contentType" value="replaceImgByIndex" checked><input type="radio" name="overlengthType" value="fail" checked>
    ${mainBoxes.join('')}
    ${detailRows.join('')}
    <button id="save" class="J_batchEditProduct">开始批量修改</button>`,{url:'https://v2-dd.chengji-inc.com/product/batch/edit?batchType=multi_field',runScripts:'outside-only'});
  const w=dom.window;
  Object.defineProperty(w.HTMLElement.prototype,'innerText',{get(){return this.textContent;}});
  Object.defineProperty(w.HTMLElement.prototype,'offsetParent',{get(){return this.closest('[hidden]')?null:w.document.body;}});
  return {dom,w,expected,evaluate:async(fn,arg)=>typeof fn==='function'?w.eval('('+fn.toString()+')')(arg):w.eval(fn)};
}

async function fixture(t) {
  const root=await fs.mkdtemp(path.join(os.tmpdir(),'ego-transport-'));
  t.after(()=>fs.rm(root,{recursive:true,force:true}));
  const calls=[],buffer=[];
  const page={label:'p1',openedBy:'agent',
    info:async()=>({w:1462,h:795}),
    evaluate:async code => typeof code==='string'?{actual:true}:{count:1,x:40,y:80,actionable:true},
    cdp:async (method,args)=>{calls.push(method);if(method==='Network.getResponseBody')return {body:'{"result":"success"}',base64Encoded:false};return {};},
    events:async()=>buffer.splice(0),
    mouse:{click:async()=>{
      calls.push('click');
      buffer.push({method:'Network.requestWillBeSent',params:{requestId:'r1',request:{url:'https://v2-dd.chengji-inc.com/api/v2/product/product/getProductBaseEditInfo',method:'POST',postData:'productId=3850072653520044313&isDraft=0',headers:{Cookie:'do-not-store'}}}},
        {method:'Network.responseReceived',params:{requestId:'r1',response:{status:200}}},
        {method:'Network.loadingFinished',params:{requestId:'r1'}});
      return {};
    }},
    goto:async url=>{calls.push(url);}, url:async()=> 'https://v2-dd.chengji-inc.com/product/quick_edit'};
  page.click=async selector=>{calls.push(['selector-click',selector]);return page.mouse.click();};
  const task={spaceId:8,page:()=>page,tabs:async()=>[{label:'p1',url:await page.url(),openedBy:'agent'}],
    finish:async()=>calls.push('finish'),pages:async()=>[page],newPage:async()=>{throw Error('should reuse page');}};
  global.taskSpace=async id=>{calls.push(['space',id]);return task;};
  global.listTaskSpaces=async()=>[];
  const {runEgo}=await runtime;
  const statePath=path.join(root,'state.json');
  return {run:(action,args={})=>runEgo({action,args,statePath,session:'test'}),calls,statePath,page,task};
}

test('missing idle space only recovers a fresh Miaoshou session probe',async t=>{
  const f=await fixture(t), {runEgo}=await runtime;
  const url='https://v2-dd.chengji-inc.com/selection/opportunity_product';
  const idle={spaceId:13,runId:'old',pages:{},requests:{},capture:false};
  const probe={statePath:f.statePath,session:'e5-doudian-autopilot',action:'navigate',args:{url},runId:'new'};
  const message='taskSpace: Task space 13 was not found (it may have been closed or deleted).';
  let error=new Error(message);
  global.taskSpace=async()=>{throw error;};
  const created=[];
  global.createTaskSpace=async name=>{created.push(name);return f.task;};
  t.after(()=>{delete global.createTaskSpace;});
  for(const [state,req,err] of [
    [{},{runId:'old'}],[{active:'p1'},{}],[{pages:{draft:'p1'}},{}],
    [{capture:true},{}],[{requests:{r1:{}}},{}],[{},{session:'other'}],
    [{},{action:'click'}],[{},{action:'upload'}],[{},{action:'list_tabs'}],
    [{},{args:{url:'https://fxg.jinritemai.com/product/edit'}}],
    [{},{},new Error('taskSpace: Task space 99 was not found (it may have been closed or deleted).')],
    [{},{},Object.assign(new Error(message),{mayHaveLateEffects:true})],
    [{},{},Object.assign(new Error(message),{inputDispatched:true})],
  ]){
    const before=JSON.stringify({...idle,...state});
    await fs.writeFile(f.statePath,before);
    error=err||new Error(message);
    await assert.rejects(runEgo({...probe,...req}),e=>e===error);
    assert.equal(await fs.readFile(f.statePath,'utf8'),before);
  }
  await fs.writeFile(f.statePath,JSON.stringify({...idle,cleanup:{phase:'finishing'}}));
  await assert.rejects(runEgo(probe),e=>e.code==='ego_cleanup_unknown');
  assert.deepEqual(created,[]);
  error=new Error(message);
  await fs.writeFile(f.statePath,JSON.stringify(idle));
  await runEgo(probe);
  assert.deepEqual(created,['doudian-auto e5-doudian-autopilot new']);
  assert.deepEqual(f.calls,[url]);
  const saved=JSON.parse(await fs.readFile(f.statePath,'utf8'));
  assert.equal(saved.spaceId,8);
  assert.equal(saved.runId,'new');
});

for(const moved of [false,true])test('image slot pointer preserves measured coordinates; moved='+moved,async t=>{
  const f=await fixture(t);let observations=0,inputs=[];
  f.page.evaluate=async()=>++observations===1?
    {count:1,x:40,y:80,actionable:true,imageSlot:true}:{x:moved?45:40,y:80};
  f.page.click=async()=>{throw Error('Native click must not resize image slot');};
  f.page.cdp=async(method,args)=>{if(method==='Input.dispatchMouseEvent')inputs.push(args);return {};};
  if(moved)await assert.rejects(f.run('click',{selector:'[data-codex-miao-batch="observed"]'}),e=>e.code==='ego_target_not_unique');
  else await f.run('click',{selector:'[data-codex-miao-batch="observed"]'});
  assert.deepEqual(inputs.map(x=>[x.type,x.x,x.y]),moved?[]:[['mouseMoved',40,80],['mousePressed',40,80],['mouseReleased',40,80]]);
});

for(const [html,pointer] of [
  ['<div class="replace-img-item"><div id="control" class="add-img-box"></div></div>',true],
  ['<div class="select-product-filter-dialog"><button id="control">关闭</button></div>',true],
  ['<div class="replace-image-dialog"><button id="control">确定</button></div>',true],
  ['<div class="replace-image-dialog"><button id="control">删除</button></div>',false],
  ['<button id="control" class="J_batchEditProduct">开始批量修改</button>',false],
])test('measured pointer applies only to image view controls: '+html,async t=>{
  const f=await fixture(t),{JSDOM}=require('jsdom');
  const dom=new JSDOM(html,{url:'https://v2-dd.chengji-inc.com/product/batch/edit?batchType=multi_field',runScripts:'outside-only'}),w=dom.window;
  Object.defineProperty(w.HTMLElement.prototype,'innerText',{get(){return this.textContent;}});
  w.HTMLElement.prototype.scrollIntoView=()=>{};
  w.HTMLElement.prototype.getBoundingClientRect=()=>({x:20,y:60,width:40,height:40});
  w.document.elementFromPoint=()=>w.document.getElementById('control');
  f.page.evaluate=async(fn,arg)=>w.eval('('+fn.toString()+')')(arg);
  let clicks=0,inputs=0;f.page.click=async()=>{clicks++;};
  f.page.cdp=async method=>{if(method==='Input.dispatchMouseEvent')inputs++;return {};};
  await f.run('click',{selector:'#control'});
  assert.equal(inputs,pointer?3:0);assert.equal(clicks,pointer?0:1);
});

test('ordinary controls use the observed selector rather than a precomputed coordinate',async t=>{
  const f=await fixture(t);
  f.page.evaluate=async()=>({count:1,x:9999,y:9999,actionable:true,disabled:false});
  f.page.mouse.click=async()=>{throw Error('stale coordinate dispatch');};
  let activated=0;
  f.page.click=async selector=>{assert.equal(selector,'button[data-observed]');activated++;return {};};
  await f.run('click',{selector:'button[data-observed]'});
  assert.equal(activated,1);
  f.page.evaluate=async()=>({count:2,actionable:true});
  await assert.rejects(()=>f.run('click',{selector:'button[data-observed]'}),e=>e.code==='ego_target_not_unique');
  assert.equal(activated,1);
});

test('official SKU evidence comes from one UI reload and drops context tokens and actions',async t=>{
  const f=await fixture(t);
  const url='https://fxg.jinritemai.com/ffa/g/create?product_id=3850072653520044313';
  f.page.url=async()=>url;
  const events=[];
  f.page.events=async()=>events.splice(0);
  f.page.reload=async options=>{
    assert.deepEqual(options,{waitUntil:'domcontentloaded',timeout:15000});
    f.calls.push('reload');
    events.push({method:'Network.requestWillBeSent',params:{requestId:'schema-1',request:{
      url:'https://fxg.jinritemai.com/product/tproduct/getSchema',method:'POST'}}},
      {method:'Network.responseReceived',params:{requestId:'schema-1',response:{status:200}}},
      {method:'Network.loadingFinished',params:{requestId:'schema-1'}});
  };
  const body=JSON.stringify({errno:0,code:0,data:{context:{product_id:'3850072653520044313',shop_id:'177970452',
    operation_type:'normal',model_type:'normal',token:'secret-auth',n_token:'secret-native'},
    model:{sku_detail:{value:[{sku_id:'3387918799208229'}],actions:[{url:'do-not-store'}]},
      spec_detail:{value:[]}},global:{not_evidence:true}}});
  f.page.cdp=async method=>method==='Network.getResponseBody'?{body,base64Encoded:false}:{};
  const result=await f.run('official_sku_read',{product_id:'3850072653520044313'});
  assert.equal(f.calls.filter(x=>x==='reload').length,1);
  assert.equal(result.completed,true);assert.equal(result.page_url,url);
  assert.equal(JSON.parse(result.body).data.context.product_id,'3850072653520044313');
  assert.equal(/secret-|do-not-store|not_evidence/.test(JSON.stringify(result)),false);
});

for(const lost of [false,true])test('navigation waits for DOM and never replays a timeout '+lost,async t=>{
  const f=await fixture(t);let navigations=0;
  const url='https://v2-dd.chengji-inc.com/product/quick_edit';
  f.page.goto=async (target,options)=>{
    assert.equal(target,url);assert.deepEqual(options,{waitUntil:'domcontentloaded',timeout:15000});
    navigations++;if(lost)throw Error('navigation committed but response lost');
  };
  if(lost)await assert.rejects(f.run('navigate',{url}),/response lost/);
  else await f.run('navigate',{url});
  assert.equal(navigations,1);
});

test('official schema redaction refuses unsafe numeric product IDs',async()=>{
  const {redactOfficialSchema}=await runtime;
  assert.throws(()=>redactOfficialSchema('{"data":{"context":{"product_id":3850072653520044313},"model":{}}}'),/Unsafe numeric ID/);
});

test('final native save guard requires exact shop, product, title, fields and all nine image slots',async()=>{
  const {inspectBatchSave}=await runtime;const p=savePage();
  const read=()=>p.evaluate(inspectBatchSave,p.expected);
  assert.equal((await read()).valid,true);
  p.w.document.querySelector('#price').checked=true;assert.equal((await read()).reason,'fields');
  p.w.document.querySelector('#price').checked=false;
  p.w.document.querySelector('textarea[name=inputNewContent]').value='another';assert.equal((await read()).reason,'identity');
  p.w.document.querySelector('textarea[name=inputNewContent]').value=p.expected.title;
  const image=p.w.document.querySelector('.base-edit-list .add-img-box img');const old=image.src;
  image.src='https://p3-aio.ecombdimg.com/obj/ecom-shop-material/changed';assert.equal((await read()).reason,'assets');image.src=old;
  p.w.document.body.insertAdjacentHTML('beforeend','<div class="select-product-filter-dialog">open picker</div>');
  assert.equal((await read()).reason,'modal');p.dom.window.close();
});

test('native save guard tolerates trailing empty controls for variable-slot listings',async()=>{
  const {inspectBatchSave}=await runtime;
  // 4 main images (5th box empty) and 2 detail pairs (rows 3-4 empty).
  const p=savePage({mainCount:4,detailCount:2});
  assert.equal((await p.evaluate(inspectBatchSave,p.expected)).valid,true);
  // A populated row beyond the plan is an unreviewed replacement: refuse.
  const extra=p.w.document.querySelectorAll('.base-edit-list')[2];
  extra.querySelectorAll('.add-img-box')[0].innerHTML='<img src="https://p3-aio.ecombdimg.com/obj/ecom-shop-material/unreviewed">';
  assert.equal((await p.evaluate(inspectBatchSave,p.expected)).reason,'assets');
  p.dom.window.close();
});

for(const mode of ['success','changed_on_focus','lost_after_enter'])test(`one native final-button Enter with ${mode}`,async t=>{
  const f=await fixture(t),p=savePage(),events=[];let inputs=0;
  f.page.evaluate=p.evaluate;f.page.events=async()=>events.splice(0);
  f.page.cdp=async(method,args)=>{
    if(method==='DOM.getDocument')return {root:{nodeId:1}};
    if(method==='DOM.querySelector')return {nodeId:2};
    if(method==='DOM.focus'){
      p.w.document.querySelector('#save').focus();
      if(mode==='changed_on_focus')p.w.document.querySelector('textarea[name=inputNewContent]').value='changed';
    }
    if(method==='Network.getResponseBody')return {body:'{"result":"success"}',base64Encoded:false};
    return {};
  };
  f.page.keyboard={press:async key=>{
    assert.equal(key,'Enter');inputs++;
    events.push({method:'Network.requestWillBeSent',params:{requestId:'save-one',request:{url:'https://v2-dd.chengji-inc.com/api/v2/product/product/saveProduct',method:'POST',postData:'productId='+p.expected.product_id}}},
      {method:'Network.responseReceived',params:{requestId:'save-one',response:{status:200}}},
      {method:'Network.loadingFinished',params:{requestId:'save-one'}});
    if(mode==='lost_after_enter')throw Error('receipt lost');
    return {};
  }};
  await f.run('network',{cmd:'start'});
  const action=()=>f.run('activate_batch_save',{guard:p.expected});
  if(mode==='changed_on_focus'){
    await assert.rejects(action(),e=>e.code==='ego_save_precheck_failed'&&e.inputDispatched===false);
    assert.equal(inputs,0);
  }else if(mode==='lost_after_enter'){
    await assert.rejects(action(),e=>e.message==='receipt lost'&&e.inputDispatched!==false);
    assert.equal(inputs,1);
  }else{await action();assert.equal(inputs,1);}
  const records=await f.run('network',{cmd:'list'});
  assert.equal(records.requests.length,mode==='changed_on_focus'?0:1);
  assert.equal(f.calls.includes('click'),false);p.dom.window.close();
});

test('repairs a zero-sized background Page from an observed peer viewport',async t=>{
  const f=await fixture(t);
  let repaired=false;
  const task=await global.taskSpace();
  const peer={info:async()=>({w:2036,h:1015})};
  task.pages=async()=>[f.page,peer];
  f.page.info=async()=>repaired?{w:2036,h:1015}:{w:0,h:0};
  const original=f.page.cdp;
  f.page.cdp=async(method,args)=>{
    if(method==='Emulation.setDeviceMetricsOverride'){
      assert.equal(args.width,2036);assert.equal(args.height,1015);repaired=true;
    }
    return original(method,args);
  };
  assert.deepEqual((await f.run('evaluate',{code:'observed DOM'})).value,{actual:true});
  assert.equal(repaired,true);
});

test('keeps the first measured task viewport when the browser window is resized',async t=>{
  const f=await fixture(t);
  await f.run('evaluate',{code:'baseline viewport'});
  let width=2514,height=1253;
  f.page.info=async()=>({w:width,h:height});
  const original=f.page.cdp;
  f.page.cdp=async(method,args)=>{
    if(method==='Emulation.setDeviceMetricsOverride'){
      width=args.width;height=args.height;
    }
    return original(method,args);
  };
  await f.run('evaluate',{code:'readback viewport'});
  assert.deepEqual([width,height],[1462,795]);
});

test('fills a named input replaced by a textarea on focus and confirms after blur',async t=>{
  const f=await fixture(t);
  const {JSDOM}=require('jsdom');
  const dom=new JSDOM('<input name="productId" data-observed="yes"><button>查询</button>',{runScripts:'outside-only'});
  const w=dom.window;
  Object.defineProperty(w.HTMLElement.prototype,'offsetParent',{get(){return w.document.body;}});
  w.HTMLElement.prototype.getBoundingClientRect=()=>({x:10,y:10,width:100,height:30});
  w.HTMLElement.prototype.scrollIntoView=()=>{};
  w.document.elementFromPoint=()=>w.document.querySelector('input,textarea');
  f.page.evaluate=async(fn,arg)=>typeof fn==='function'?w.eval('('+fn.toString()+')')(arg):w.eval(fn);
  f.page.mouse.click=async()=>{
    const replacement=w.document.createElement('textarea');replacement.name='productId';
    w.document.querySelector('input').replaceWith(replacement);replacement.focus();return {};
  };
  f.page.keyboard={insertText:async text=>{w.document.activeElement.value=text;},press:async key=>{
    if(key==='Tab'){
      const old=w.document.activeElement,input=w.document.createElement('input');
      input.name='productId';input.value=old.value;old.replaceWith(input);w.document.querySelector('button').focus();
    }
  }};
  const result=await f.run('fill',{selector:'[data-observed="yes"]',value:'3850072653520044313'});
  assert.equal(result.success,true);
  assert.equal(w.document.querySelector('input[name=productId]').value,'3850072653520044313');
});

test('captures response in the action round and retains it in the next round without headers',async t=>{
  const f=await fixture(t);
  await f.run('network',{cmd:'start'});
  await f.run('click',{selector:'[data-observed="yes"]'});
  const records=await f.run('network',{cmd:'list'});
  assert.equal(records.requests[0].completed,true);
  const detail=await f.run('network',{cmd:'detail',requestId:records.requests[0].requestId});
  assert.equal(detail.body,'{"result":"success"}');
  assert.equal(detail.requestBody,'productId=3850072653520044313&isDraft=0');
  assert.equal(JSON.stringify(detail).includes('Cookie'),false);
  assert.equal(f.calls.filter(x=>x==='click').length,1);
});

test('does not replay a failed native action or create another space',async t=>{
  const f=await fixture(t);
  f.page.mouse.click=async()=>{f.calls.push('click');throw Error('EPERM refs.json');};
  await assert.rejects(f.run('click',{selector:'button'}),/EPERM/);
  assert.equal(f.calls.filter(x=>x==='click').length,1);
  assert.equal(f.calls.filter(x=>Array.isArray(x)&&x[0]==='space').length,1);
});

for(const type of ['checkbox','radio'])test(`selects a zero-sized accessible ${type} with one trusted Space and never replays it`,async t=>{
  const f=await fixture(t);const {JSDOM}=require('jsdom');
  const dom=new JSDOM(`<label><span><input type="${type}" id="method"><span class="el-${type}__inner"></span></span><textarea disabled></textarea></label>`,{runScripts:'outside-only'});
  const w=dom.window;const input=w.document.querySelector('input');
  Object.defineProperty(w.HTMLElement.prototype,'offsetParent',{get(){return w.document.body;}});
  w.HTMLElement.prototype.getBoundingClientRect=function(){return this===input?{width:0,height:0}:{width:14,height:14};};
  f.page.evaluate=async(fn,arg)=>typeof fn==='function'?w.eval('('+fn.toString()+')')(arg):w.eval(fn);
  f.page.cdp=async(method,args)=>{
    f.calls.push(method);
    if(method==='DOM.getDocument')return {root:{nodeId:1}};
    if(method==='DOM.querySelector')return {nodeId:w.document.querySelector(args.selector)?2:0};
    if(method==='DOM.focus')input.focus();
    return {};
  };
  let presses=0;
  f.page.keyboard={press:async key=>{assert.equal(key,'Space');presses++;input.click();}};
  assert.equal((await f.run('checkbox',{selector:'#method',checked:true})).checked,true);
  assert.equal(input.checked,true);assert.equal(presses,1);
  assert.equal((await f.run('checkbox',{selector:'#method',checked:true})).unchanged,true);
  assert.equal(presses,1);assert.equal(f.calls.includes('click'),false);
  f.page.keyboard.press=async()=>{presses++;throw Error('input transport failed');};
  if(type==='checkbox'){
    await assert.rejects(f.run('checkbox',{selector:'#method',checked:false}),/transport failed/);
    assert.equal(presses,2);
  }else{
    input.checked=false;
    await assert.rejects(f.run('checkbox',{selector:'#method',checked:true}),/transport failed/);
    assert.equal(presses,2);
    await assert.rejects(f.run('checkbox',{selector:'#method',checked:false}),{code:'ego_checkbox_not_unique'});
  }
  assert.equal(f.calls.filter(x=>typeof x==='string').at(-1),'Emulation.setFocusEmulationEnabled');
  dom.window.close();
});

test('reuses the task page across fresh navigations and finishes exactly once',async t=>{
  const f=await fixture(t);
  await f.run('navigate',{url:'https://v2-dd.chengji-inc.com/product/quick_edit',newTab:true});
  await f.run('navigate',{url:'https://v2-dd.chengji-inc.com/product/quick_edit',newTab:true});
  assert.deepEqual(await f.run('close_session'),{closed:1,scope:'task_pages',browser_exit_requested:false});
  const saved=JSON.parse(await fs.readFile(f.statePath,'utf8'));
  assert.equal(saved.cleanup.phase,'finished');assert.deepEqual(saved.cleanup.owned_labels,['p1']);
  assert.equal((await f.run('list_tabs')).tabs.length,0);
  await assert.rejects(f.run('close_session'),{code:'ego_session_finished'});
  assert.equal(f.calls.filter(x=>x==='finish').length,1);
});

test('lost task cleanup receipt cannot trigger another finish or replacement task',async t=>{
  const f=await fixture(t);let finishes=0;
  f.task.finish=async()=>{
    finishes++;const saved=JSON.parse(await fs.readFile(f.statePath,'utf8'));
    assert.equal(saved.cleanup.phase,'finishing');assert.equal(saved.cleanup.browser_exit_requested,false);
    throw Error('lost cleanup reply');
  };
  await assert.rejects(f.run('close_session'),/lost cleanup reply/);
  const spaces=f.calls.filter(x=>Array.isArray(x)&&x[0]==='space').length;
  await assert.rejects(f.run('close_session'),{code:'ego_cleanup_unknown'});
  await assert.rejects(f.run('navigate',{url:'https://v2-dd.chengji-inc.com/product/quick_edit'}),{code:'ego_cleanup_unknown'});
  assert.equal(finishes,1);assert.equal(f.calls.filter(x=>Array.isArray(x)&&x[0]==='space').length,spaces);
});

test('native pilot leaves background viewport and focus to Ego and uses real Snapshot',async t=>{
  const f=await fixture(t);
  await fs.writeFile(f.statePath,JSON.stringify({spaceId:8,pages:{},interaction_mode:'native'}));
  f.page.info=async()=>{throw Error('must not force viewport');};
  f.page.snapshot=async()=> 'button [ref=2] text "观察到的按钮"';
  const s=await f.run('snapshot');assert.equal(s.observation_kind,'native_snapshot');
  assert.match(s.tree_text,/ref=2/);
  f.page.evaluate=async()=>({count:1,disabled:false});
  await f.run('click',{selector:'.replace-img-item .add-img-box'});
  assert.equal(f.calls.filter(x=>Array.isArray(x)&&x[0]==='selector-click').length,1);
  assert.equal(f.calls.some(x=>typeof x==='string'&&/Emulation|DOM.focus|dispatchMouse/.test(x)),false);
});

for(const mode of ['frame-tree','unsettled','different-cdp'])test('native snapshot failure handling '+mode,async t=>{
  const f=await fixture(t);let reads=0,snapshots=0;
  await fs.writeFile(f.statePath,JSON.stringify({spaceId:8,pages:{},interaction_mode:'native'}));
  f.page.evaluate=async()=>++reads===1?{shop:'销霁百货'}:{url:'https://v2-dd.chengji-inc.com/product/quick_edit',tree_text:'您好【销霁百货】\n商品快速编辑'};
  f.page.snapshot=async()=>{snapshots++;throw Object.assign(new Error(mode==='different-cdp'?'Page.captureScreenshot timed out':'Page.getFrameTree timed out'),
    {code:'EGO_CDP_REQUEST_TIMEOUT',...(mode==='unsettled'?{mayHaveLateEffects:true,executionStopped:false}:{})});};
  if(mode==='frame-tree'){
    const observed=await f.run('snapshot');assert.equal(observed.observation_kind,'dom_text_after_frame_tree_timeout');
    assert.match(observed.tree_text,/销霁百货/);assert.equal(reads,2);assert.equal(observed.tree_text.includes('[ref='),false);
  }else{
    await assert.rejects(f.run('snapshot'),{code:'EGO_CDP_REQUEST_TIMEOUT'});assert.equal(reads,1);
  }
  assert.equal(snapshots,1);
});

for(const lost of [false,true])test('native pilot saves once and never falls back after lost click '+lost,async t=>{
  const f=await fixture(t),p=savePage();let clicks=0;
  await fs.writeFile(f.statePath,JSON.stringify({spaceId:8,pages:{},interaction_mode:'native'}));
  f.page.evaluate=p.evaluate;
  f.page.click=async s=>{assert.equal(s,'button.J_batchEditProduct');clicks++;if(lost)throw Error('lost response');return {};};
  if(lost)await assert.rejects(f.run('activate_batch_save',{guard:p.expected}),/lost response/);
  else await f.run('activate_batch_save',{guard:p.expected});
  assert.equal(clicks,1);assert.equal(f.calls.some(x=>typeof x==='string'&&/Emulation|DOM.focus/.test(x)),false);
  p.dom.window.close();
});

test('native method switch clicks its small box rather than the broad label containing a textarea',async t=>{
  const f=await fixture(t),{JSDOM}=require('jsdom');
  const dom=new JSDOM('<label><span><input id="choice" type="checkbox"><span class="el-checkbox__inner"></span></span><textarea>large method content</textarea></label>',{runScripts:'outside-only'}),w=dom.window;
  Object.defineProperty(w.HTMLElement.prototype,'offsetParent',{get(){return w.document.body;}});
  w.HTMLElement.prototype.getBoundingClientRect=()=>({width:14,height:14});
  await fs.writeFile(f.statePath,JSON.stringify({spaceId:8,pages:{},interaction_mode:'native'}));
  f.page.evaluate=async(fn,arg)=>w.eval('('+fn.toString()+')')(arg);
  let clicks=0;f.page.click=async s=>{const target=w.document.querySelector(s);assert.equal(target.className,'el-checkbox__inner');clicks++;w.document.querySelector('#choice').checked=true;};
  f.page.waitForFunction=async(fn,arg)=>assert.equal(await f.page.evaluate(fn,arg),true);
  assert.equal((await f.run('checkbox',{selector:'#choice',checked:true})).checked,true);
  assert.equal(clicks,1);dom.window.close();
});

test('observed fixed-footer image slots get centered before one native hit-checked click',async t=>{
  const f=await fixture(t);let observations=0;const actions=[];
  await fs.writeFile(f.statePath,JSON.stringify({spaceId:8,pages:{},interaction_mode:'native'}));
  f.page.evaluate=async()=>{observations++;if(observations===1)return {count:1,disabled:false,imageFooter:true};actions.push('center');};
  f.page.click=async()=>actions.push('native-click');
  await f.run('click',{selector:'[data-observed-detail-source]'});
  assert.deepEqual(actions,['center','native-click']);
  assert.equal(f.calls.some(x=>typeof x==='string'&&/Emulation|dispatchMouse/.test(x)),false);
});

for(const mode of ['footer','other','clear','wrong-route','lost'])test('native checkbox obstruction handling '+mode,async t=>{
  const f=await fixture(t),{JSDOM}=require('jsdom');
  const url=mode==='wrong-route'?'https://v2-dd.chengji-inc.com/product/quick_edit':'https://v2-dd.chengji-inc.com/product/batch/edit?batchType=multi_field';
  const dom=new JSDOM('<label><span><input id="choice" type="checkbox"><span class="el-checkbox__inner"></span></span>详情图</label><div class="batch-edit-footer-ms"><div id="footer-hit"></div></div><div id="other"></div>',{url,runScripts:'outside-only'}),w=dom.window;
  Object.defineProperty(w.HTMLElement.prototype,'offsetParent',{get(){return w.document.body;}});
  w.HTMLElement.prototype.getBoundingClientRect=()=>({x:262,y:775,width:14,height:14});
  let centers=0,clicks=0;
  w.document.elementFromPoint=()=>w.document.querySelector(mode==='other'?'#other':mode==='clear'?'.el-checkbox__inner':'#footer-hit');
  w.HTMLElement.prototype.scrollIntoView=function(){assert.equal(this.className,'el-checkbox__inner');centers++;};
  await fs.writeFile(f.statePath,JSON.stringify({spaceId:8,pages:{},interaction_mode:'native'}));
  f.page.evaluate=async(fn,arg)=>w.eval('('+fn.toString()+')')(arg);
  f.page.click=async()=>{clicks++;if(mode==='lost')throw Error('lost native result');w.document.querySelector('#choice').checked=true;};
  f.page.waitForFunction=async(fn,arg)=>assert.equal(await f.page.evaluate(fn,arg),true);
  if(mode==='lost')await assert.rejects(f.run('checkbox',{selector:'#choice',checked:true}),/lost native result/);
  else await f.run('checkbox',{selector:'#choice',checked:true});
  assert.equal(centers,['footer','other','lost'].includes(mode)?1:0);assert.equal(clicks,1);
  assert.equal(f.calls.some(x=>typeof x==='string'&&/Emulation|dispatchMouse/.test(x)),false);
  dom.window.close();
});

for(const staleRoute of [false,true])test('closed active/cache only creates a Page for explicit navigation: '+staleRoute,async t=>{
  const f=await fixture(t);
  const url='https://v2-dd.chengji-inc.com/product/quick_edit';
  await fs.writeFile(f.statePath,JSON.stringify({spaceId:8,active:'closed',pages:staleRoute?{'v2-dd.chengji-inc.com/product/quick_edit':'closed'}:{},requests:{}}));
  let created=0, navigated=0;
  const next={...f.page,label:'p2',goto:async()=>{navigated++;}};
  f.task.page=label=>{assert.notEqual(label,'closed');return f.page;};
  f.task.newPage=async()=>{created++;return next;};
  await f.run('navigate',{url});
  assert.equal(created,1);assert.equal(navigated,1);
  const state=JSON.parse(await fs.readFile(f.statePath));
  assert.equal(state.active,'p2');assert.equal(state.pages['v2-dd.chengji-inc.com/product/quick_edit'],'p2');
});
test('lost active Page never retargets a write to a surviving Page',async t=>{
  const f=await fixture(t);
  await fs.writeFile(f.statePath,JSON.stringify({spaceId:8,active:'closed',pages:{},requests:{}}));
  f.task.page=()=>{throw Error('must not obtain a closed handle');};
  await assert.rejects(f.run('click',{selector:'#save'}),{code:'ego_active_page_missing'});
  assert.ok(!f.calls.includes('click'));
});
test('stale route does not navigate a different surviving active page',async t=>{
  const f=await fixture(t);let fresh=0;
  await fs.writeFile(f.statePath,JSON.stringify({spaceId:8,active:'p1',pages:{'v2-dd.chengji-inc.com/product/quick_edit':'closed'},requests:{}}));
  f.page.goto=async()=>{throw Error('must not reuse unrelated Page');};
  f.task.newPage=async()=>({...f.page,label:'p2',goto:async()=>{fresh++;}});
  await f.run('navigate',{url:'https://v2-dd.chengji-inc.com/product/quick_edit'});
  assert.equal(fresh,1);
});
