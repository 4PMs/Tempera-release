import assert from 'node:assert/strict';
import { configJson, parseConfigJson } from './configJson.ts';
const components = [
  {id:'search',type:'retrieval',name:'검색',enabled:true,params:{query:'',top_k:10,min_score:0}},
  {id:'format',type:'format',name:'컨텍스트 형식',enabled:true,params:{template:'',max_chars:4000}},
];
assert.deepEqual(parseConfigJson(configJson(components)),components);
assert.deepEqual(parseConfigJson(JSON.stringify(components)),components);
assert.throws(()=>parseConfigJson('{'));
assert.throws(()=>parseConfigJson('{"components":null}'));
assert.throws(()=>parseConfigJson(configJson([components[0],components[0]])),/id/);
assert.throws(()=>parseConfigJson(configJson([components[0]])),/2~20/);
for (const patch of [{top_k:'10'}, {top_k:100}, {query:3}, {min_score:-1}, {extra:1}]) {
  const next=structuredClone(components);Object.assign(next[0].params,patch);
  assert.throws(()=>parseConfigJson(configJson(next)));
}
const bad=structuredClone(components);bad[1].params.template='{missing}';
assert.throws(()=>parseConfigJson(configJson(bad)),/템플릿/);
for (const change of [
  item=>{item.enabled='false'}, item=>{item.id=''}, item=>{item.type='unknown'},
  item=>{item.name=''}, item=>{item.extra='not serialized'}, item=>{item.params=null},
]) {
  const next=structuredClone(components);change(next[0]);assert.throws(()=>parseConfigJson(configJson(next)));
}
const withFilter=[components[0],{id:'filter',type:'filter',name:'필터',enabled:true,params:{min_severity:'high',include_cwe:[],exclude_cwe:[]}},components[1]];
assert.deepEqual(parseConfigJson(configJson(withFilter)),withFilter);
assert.deepEqual(parseConfigJson(configJson([...withFilter].reverse())),withFilter);
withFilter[1].params.include_cwe='CWE-89';
assert.throws(()=>parseConfigJson(configJson(withFilter)));
const evidence=structuredClone(components);evidence[1].params.template='{evidence}';
assert.deepEqual(parseConfigJson(configJson(evidence)),evidence);
evidence[1].params.template='{{literal}} {title}';
assert.deepEqual(parseConfigJson(configJson(evidence)),evidence);
console.log('harness JSON validation ok');
