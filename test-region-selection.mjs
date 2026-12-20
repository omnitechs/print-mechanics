// Owner-invoked behavioral checks; no browser or server is started by this file.
import test from "node:test";
import assert from "node:assert/strict";
import {pickSurface, regionAt, resizeRegion, validateRegions, boxesOverlap, clipToBox} from "./web/region-selection.mjs";

test("picking chooses the frontmost surface irrespective of face order",()=>{
  const vertices=[[0,0,0],[4,0,0],[0,4,0],[0,0,8],[4,0,8],[0,4,8]];
  const projected=vertices.map(([x,y,z])=>[x*10,y*10,z]);
  for(const faces of [[[0,1,2],[3,4,5]],[[3,4,5],[0,1,2]]]) {
    const hit=pickSurface(vertices,faces,projected,10,10);
    assert.deepEqual(hit.point,[1,1,8]);
  }
  assert.equal(pickSurface(vertices,[[0,1,2]],projected,100,100),null);
});

test("surface interpolation uses local depth, not mean triangle depth",()=>{
  const points=[[0,0,0],[10,0,10],[0,10,0],[0,0,3],[10,0,3],[0,10,3]];
  assert.equal(pickSurface(points,[[0,1,2],[3,4,5]],points,1,1).point[2],3);
  assert.equal(pickSurface(points,[[0,1,2],[3,4,5]],points,8,1).point[2],8);
});

test("rotation and zoom do not change the selected model-space point",()=>{
  const vertices=[[0,0,0],[4,0,0],[0,4,0]];
  const project=([x,y,z])=>[50-y*3,70+x*3,z];
  const hit=pickSurface(vertices,[[0,1,2]],vertices.map(project),...project([1,1,0]).slice(0,2));
  assert.deepEqual(hit.point,[1,1,0]);
  assert.equal(pickSurface(vertices,[[0,1,2]],[[0,0,0],[1,0,0],[2,0,0]],0,0),null);
});

test("click regions serialize as existing solver boxes and resizing preserves centre",()=>{
  const box=regionAt([10,-20,3],8);
  assert.deepEqual(box,{min:[6,-24,-1],max:[14,-16,7]});
  assert.deepEqual(validateRegions(JSON.parse(JSON.stringify([box]))),[box]);
  assert.deepEqual(resizeRegion(box,4),regionAt([10,-20,3],4));
  const stretched={min:[0,0,0],max:[2,4,8]};
  assert.deepEqual(resizeRegion(stretched,16),{min:[-1,-2,-4],max:[3,6,12]});
});

test("highlight clips a large triangle even when its centroid is outside the region",()=>{
  const triangle=[[0,0,0],[100,0,0],[0,100,0]],box=regionAt([10,10,0],4);
  const clipped=clipToBox(triangle,box);
  assert.equal(clipped.length,4);
  assert.ok(clipped.every(p=>p[0]>=8 && p[0]<=12 && p[1]>=8 && p[1]<=12 && p[2]===0));
  assert.deepEqual(clipToBox(triangle,regionAt([200,200,0],4)),[]);
});

test("invalid dimensions and excessive selections are rejected",()=>{
  for(const value of [0,-1,NaN,Infinity,501])assert.throws(()=>regionAt([0,0,0],value));
  assert.throws(()=>validateRegions(Array.from({length:13},()=>regionAt([0,0,0],1))));
  assert.throws(()=>validateRegions([{min:[0,0,0],max:[0,1,1]}]));
  assert.throws(()=>validateRegions([{min:["0",0,0],max:[1,1,1]}]));
  assert.deepEqual(validateRegions([]),[]);
});

test("overlap warnings include touching support/load boxes",()=>{
  assert.equal(boxesOverlap(regionAt([0,0,0],2),regionAt([2,0,0],2)),true);
  assert.equal(boxesOverlap(regionAt([0,0,0],2),regionAt([2.1,0,0],2)),false);
});
