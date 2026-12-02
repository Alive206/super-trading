import test from 'node:test'
import assert from 'node:assert/strict'
import {processBlocks,groupLabel} from '../src/pages/home/lib/process-presentation.ts'

test('public commentary separates compact tool groups; bookkeeping and candidate answers stay out',()=>{
  const steps=[
    {id:'prepare',node:'prepare',kind:'node',status:'completed',seq:1},
    {id:'agent-1',node:'agent',kind:'node',status:'completed',seq:2,result:{summary:'先核对日线和报价。'}},
    {id:'c1',kind:'tool',tool:'get_bars',title:'查询日线',status:'running',seq:3},
    {id:'c2',kind:'tool',tool:'get_quote',title:'查询报价',status:'completed',seq:4},
    {id:'c1',kind:'tool',tool:'get_bars',title:'查询日线',status:'completed',seq:5},
    {id:'observe',node:'observe',kind:'node',status:'completed',seq:6},
    {id:'agent-2',node:'agent',kind:'node',status:'completed',seq:7,result:{summary:'日线已核对，再检验回撤区间。'}},
    {id:'tech',kind:'tool',tool:'analyze_technical',title:'技术研究',status:'completed',seq:8},
    {id:'calc',kind:'node',node:'technical.calculate',parentId:'tech',status:'completed',seq:9},
    {id:'answer',kind:'node',node:'agent',status:'completed',seq:10,result:{answer:'最终结论只显示一次'}},
  ]
  const blocks=processBlocks(steps)
  assert.deepEqual(blocks.map(b=>b.kind),['commentary','tools','commentary','tools'])
  assert.equal(groupLabel(blocks[1].calls),'查询了日线、查询了报价')
  assert.equal(blocks[3].children[0].id,'calc')
  assert(!JSON.stringify(blocks).includes('最终结论只显示一次'))
  assert.equal(blocks[1].calls[0].status,'completed')
})
test('legacy tool traces remain available and repeated tool categories have one summary label',()=>{
  const blocks=processBlocks([{id:'tool-1',title:'计算指标',status:'completed',arguments:{}},
    {id:'c2',title:'查询日线',kind:'tool',tool:'get_bars',status:'completed'},
    {id:'c3',title:'查询日线',kind:'tool',tool:'get_bars',status:'completed'}])
  assert.equal(blocks.length,1)
  assert.equal(groupLabel(blocks[0].calls),'已计算指标、查询了日线')
})
