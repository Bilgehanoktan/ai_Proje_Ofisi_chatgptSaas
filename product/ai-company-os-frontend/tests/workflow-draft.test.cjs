const test=require('node:test'),assert=require('node:assert/strict');
const {reviewDraft}=require(process.env.DRAFT_JS);
const tasks=()=>[{id:'a',depends_on:[]},{id:'b',depends_on:['a']},{id:'c',depends_on:[]}];
test('base waves deterministic',()=>assert.deepEqual(reviewDraft(tasks(),[]),{ok:true,waves:[['a','c'],['b']]}));
test('addition changes local waves without mutating base',()=>{const t=tasks(),before=JSON.stringify(t);assert.deepEqual(reviewDraft(t,[{from:'b',to:'c'}]),{ok:true,waves:[['a'],['b'],['c']]});assert.equal(JSON.stringify(t),before)});
for(const [name,edges,reason] of [['cycle',[{from:'b',to:'a'}],'CYCLE'],['self',[{from:'a',to:'a'}],'EDGE_ENDPOINT'],['unknown',[{from:'z',to:'a'}],'EDGE_ENDPOINT'],['base duplicate',[{from:'a',to:'b'}],'DUPLICATE_EDGE'],['draft duplicate',[{from:'b',to:'c'},{from:'b',to:'c'}],'DUPLICATE_EDGE']])test(name,()=>assert.deepEqual(reviewDraft(tasks(),edges),{ok:false,reason}));
test('duplicate task',()=>assert.deepEqual(reviewDraft([...tasks(),tasks()[0]],[]),{ok:false,reason:'TASK_ID'}));
test('invalid base edge',()=>assert.deepEqual(reviewDraft([{id:'a',depends_on:['x']}],[]),{ok:false,reason:'BASE_EDGE'}));
test('empty plan',()=>assert.deepEqual(reviewDraft([],[]),{ok:false,reason:'DRAFT_LIMIT'}));
test('reset restores baseline',()=>{assert.equal(reviewDraft(tasks(),[{from:'b',to:'c'}]).ok,true);assert.deepEqual(reviewDraft(tasks(),[]),{ok:true,waves:[['a','c'],['b']]})});

test('invalid task identity never coerces into a wave',()=>{for(const id of [42,true,['a'],null,{}])assert.deepEqual(reviewDraft([{id,depends_on:[]}],[]),{ok:false,reason:'TASK_ID'})});
test('missing or sparse task envelope holds',()=>{for(const t of [[null],[undefined],Array(1)])assert.deepEqual(reviewDraft(t,[]),{ok:false,reason:'TASK_ID'})});
test('invalid dependency container holds without throwing',()=>{for(const depends_on of [null,undefined,'a',{},Array(1)])assert.deepEqual(reviewDraft([{id:'a',depends_on}],[]),{ok:false,reason:'BASE_EDGE'})});
test('invalid or sparse draft edge envelope holds',()=>{for(const e of [[null],[undefined],Array(1),[{from:42,to:'a'}]])assert.deepEqual(reviewDraft(tasks(),e),{ok:false,reason:'EDGE_ENDPOINT'})});
test('non-array task and edge collections hold',()=>{for(const [t,e] of [[null,[]],[{},[]],[tasks(),null],[tasks(),{}]])assert.deepEqual(reviewDraft(t,e),{ok:false,reason:'DRAFT_LIMIT'})});
