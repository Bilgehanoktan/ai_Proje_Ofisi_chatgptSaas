const test = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const ts = require('typescript');
const plan = import('../features/office/hq/plan.mjs');

test('HQ preserves all zones, distinct manager slots, task links and initial workload bands', async () => {
  const {createPlan,heatColor,normalize,matchesWing} = await plan;
  const {ZONES,APPROVALS,HANDOFF_PAIRS} = createPlan();
  assert.equal(new Set(ZONES.map(z=>z.id)).size,23);
  assert.equal(new Set(ZONES.filter(z=>z.type==='dept').map(z=>z.manager)).size,18);
  assert.equal(ZONES.filter(z=>z.type==='meeting').length,4);
  assert.equal(HANDOFF_PAIRS.length,12);
  assert.equal(ZONES.filter(z=>heatColor(z.backlog)==='#ef4444').length,5);
  assert.deepEqual([null,-1,0,3,4,8,9].map(heatColor),['#94a3b8','#94a3b8','#10b981','#10b981','#f59e0b','#f59e0b','#ef4444']);
  assert.equal(normalize('İNSAN · MÜDÜRÜ · Doğu · ısı'),'insan · muduru · dogu · isi');
  const east = ZONES.filter(z=>matchesWing(z,'east')).map(z=>z.id);
  assert.equal(east.length,9);
  assert.deepEqual(APPROVALS.filter(a=>east.includes(a.zoneId)).map(a=>a.id),['REQ-421','REQ-425']);
  APPROVALS[0].status='rejected';
  assert.equal(createPlan().APPROVALS[0].status,'pending');
});

test('All twelve paths stay clear of room walls, seats, atrium planters and benches', async () => {
  const {createPlan,buildCorridorPath} = await plan;
  const {ZONES,HANDOFF_PAIRS}=createPlan();
  const find=id=>ZONES.find(z=>z.id===id);
  for(const pair of HANDOFF_PAIRS) {
    const path=buildCorridorPath(find(pair.from),find(pair.to));
    assert.ok(path.length>=2);
    for(let i=1;i<path.length;i++) {
      const a=path[i-1],b=path[i];
      assert.ok(a.x===b.x || a.z===b.z);
      const steps=Math.ceil(Math.hypot(b.x-a.x,b.z-a.z)*10);
      assert.ok(steps>0);
      for(let j=0;j<=steps;j++) {
        const x=a.x+(b.x-a.x)*j/steps,z=a.z+(b.z-a.z)*j/steps;
        for(const r of ZONES)
          assert.ok(Math.abs(r.x-x)>r.w/2+.5 || Math.abs(r.z-z)>r.d/2+.5,pair.task+' · '+r.id);
        for(const [px,pz,radius] of [[15.5,12,3.3],[21,5.5,3.2],[8,15,2.3]])
          assert.ok(Math.hypot(Math.abs(x)-px,Math.abs(z)-pz)>radius+.5);
      }
    }
  }
});

test('Overflow slots are unique and stay inside their assigned departments', async () => {
  const {createPlan,standingSpots}=await plan;
  const positions=new Set();
  for(const z of createPlan().ZONES.filter(z=>z.type==='dept')) {
    for(const p of standingSpots(z)) {
      assert.ok(Math.abs(z.x-p.x)<z.w/2-1 && Math.abs(z.z-p.z)<z.d/2-1);
      assert.ok(!positions.has(p.x+','+p.z));
      positions.add(p.x+','+p.z);
    }
  }
  assert.equal(positions.size,162);
});

test('Only a consistent decision with matching evidence and transition may proceed to readback', async () => {
  const source=readFileSync(require.resolve('../features/office/atrium3d/agentActionClient.ts'),'utf8');
  const js=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;
  const client={};
  let response={};
  let requests=0;
  const fetch=async()=>{requests++;return {status:200,json:async()=>response};};
  require('node:vm').runInNewContext(js,{exports:client,fetch});
  const input={agentInstanceId:'test-1',action:'reject',actorPrincipalId:'human-h01-approver',
    evidenceDigest:'sha256:'+'a'.repeat(64),reason:'synthetic regression',expectedLayoutRevision:'r1',isSyntheticPreview:true};
  const send=()=>client.executeAuthorizedAgentAction(input);
  assert.equal((await send()).ok,false);
  assert.equal(requests,0);
  input.isSyntheticPreview=false;
  assert.equal((await send()).outcome,'UNKNOWN');
  response={outcome:'ALLOWED',policy_verdict:'ALLOW',policy_rule_id:'POLICY-FAZ5-H01-REJECT',
    agent_instance_id:'test-1',layout_revision:'r1',action:'REJECT',actor_principal_id:input.actorPrincipalId,
    evidence_digest:input.evidenceDigest,decision_evidence_digest:'sha256:'+'b'.repeat(64),
    prior_state:'APPROVAL_PENDING',next_state:'RUNNING'};
  assert.equal((await send()).ok,false);
  response.next_state='BLOCKED';
  assert.equal((await send()).ok,true);
  response.agent_instance_id='other';
  assert.equal((await send()).ok,false);
});

test('Three.js raycasting selects the correct agent at each density and zoom, including non-hero instances', async () => {
  // Only drawing and DOM layout are stubbed. Use the product's geometry,
  // instance matrices, camera, pointer handlers and the installed Three raycaster.
  const THREE = require('three');
  const model = await plan;
  const noop = () => {};
  const el = () => ({
    style:{setProperty:noop},dataset:{},textContent:'',value:'',children:[],
    appendChild(child){this.children.push(child);},
    append:noop,add:noop,replaceChildren:noop,setAttribute:noop,setPointerCapture:noop,
    getContext:()=>new Proxy({}, {get:()=>noop}),
    classList:{add:noop,remove:noop,toggle:noop,contains:()=>false},
    getBoundingClientRect:()=>({width:0,bottom:0}),
    addEventListener(type,fn){this[type]=fn;},
  });
  const elements = new Map();
  function get(id) {
    if(!elements.has(id)) elements.set(id,el());
    return elements.get(id);
  }
  const view = {
    ...el(),innerWidth:1440,innerHeight:900,
    document:{...el(),body:el(),getElementById:get,querySelectorAll:()=>[],querySelector:el,createElement:el},
    matchMedia:()=>({matches:true}),Option:class {},ResizeObserver:class {observe(){} disconnect(){}},
    requestAnimationFrame(fn){this.tick=fn;},cancelAnimationFrame:noop,setInterval:noop,clearInterval:noop,
  };
  let camera;
  class Renderer {
    shadowMap={};
    setPixelRatio(){}
    setSize(){}
    dispose(){}
    forceContextLoss(){}
    render(scene,cam){camera=cam;scene.updateMatrixWorld();cam.updateMatrixWorld();}
  }
  const source=readFileSync(require.resolve('../features/office/hq/stage.js'),'utf8');
  const code=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;
  const stage={};
  require('node:vm').runInNewContext(code,{exports:stage,performance,
    require:name=>name==='three'?{...THREE,WebGLRenderer:Renderer}:model});
  const session=stage.mountOffice(view,false);
  const button=id=>get('btn-'+id).click({currentTarget:get('btn-'+id)});
  const canvas=get('canvas-container').children[0];
  button('mode-top');
  for (const scale of [50,267,8]) {
    const [agentId,x,y,z,zone]=scale===267 ? [117,-32.8,.92,-42.15,'product'] : [1,2.2,1.44,1.8,'ceo'];
    for(const level of ['company','dept','desk']) {
      get('map-go').onchange({target:{value:zone}});
      button('zoom-'+level);
      view.tick();
      const pt=new THREE.Vector3(x,y,z).project(camera);
      const pointer={pointerId:1,clientX:(pt.x+1)*720,clientY:(1-pt.y)*450};
      canvas.pointerdown(pointer);
      view.pointerup(pointer);
      assert.equal(get('agent-card').dataset.agentId,'hq-sim-ag-'+agentId,scale+' '+level);
    }
    button('scale');
  }
  session.dispose();
});

test('HQ integrates 7 Living Pavilions and Multi-Agent Wave Executor with sample-mode fail-closed guard', () => {
  const hqSrc = readFileSync(require.resolve('../features/office/hq/Headquarters.tsx'), 'utf8');
  const dockSrc = readFileSync(require.resolve('../features/office/hq/HqOperationsDock.tsx'), 'utf8');
  const companySrc = readFileSync(require.resolve('../features/office/hq/company.ts'), 'utf8');
  assert.match(hqSrc, /HqOperationsDock/);
  assert.match(dockSrc, /HQ_ACTIVITY_PAVILIONS/);
  assert.match(dockSrc, /summarizeActivityZones/);
  assert.match(dockSrc, /\/api\/office\/multi-agent\/execute/);
  assert.match(dockSrc, /\/api\/office\/multi-agent\/runs/);
  assert.match(dockSrc, /if \(!company \|\| executing\) return/);
  assert.match(companySrc, /text\(agent\.department_id\) \|\| text\(agent\.department_name\)/);
});
