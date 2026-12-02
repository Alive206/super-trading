import test from 'node:test'
import assert from 'node:assert/strict'
import {emptyRunProjection,projectRunEvent} from '../src/pages/home/lib/run-projection.ts'

test('event projection deduplicates replay and replaces superseded draft rounds',()=>{
  let state=emptyRunProjection()
  const apply=(id,event,data)=>state=projectRunEvent(state,{id,event,data})
  apply(1,'draft_reset',{round:1})
  apply(2,'token',{text:'first'})
  apply(2,'token',{text:'duplicate'})
  assert.equal(state.draft,'first')
  apply(3,'draft_reset',{round:2})
  apply(4,'token',{text:'corrected'})
  assert.equal(state.draft,'corrected')
  assert.equal(state.round,2)
})
test('tool call/result fold preserves arguments and ignores stale lifecycle events',()=>{
  let state=emptyRunProjection()
  state=projectRunEvent(state,{id:1,event:'trace',data:{id:'c1',status:'running',arguments:{lookback:60}}})
  state=projectRunEvent(state,{id:2,event:'trace',data:{id:'c1',status:'completed',result:['result']}})
  state=projectRunEvent(state,{id:1,event:'trace',data:{id:'c1',status:'running'}})
  assert.equal(state.trace.length,1)
  assert.equal(state.trace[0].status,'completed')
  assert.deepEqual(state.trace[0].arguments,{lookback:60})
})
