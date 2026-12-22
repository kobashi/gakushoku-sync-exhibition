'use strict';
const assert=require('node:assert/strict');
const ZoomScan=require('../lan-kit/head/zoom.js');
const scan=new ZoomScan();
const next=t=>scan.next(t,1280,0,1,384,true);
const tiles=Array.from({length:7},(_,i)=>next(i));
assert.equal(tiles[6].w,1);
for(let x=0;x<=1;x+=.025)for(let y=0;y<=1;y+=.025)
  assert(tiles.slice(0,6).some(r=>x>=r.x&&x<=r.x+r.w&&y>=r.y&&y<=r.y+r.h));
const face=[.34,.45,.07,.14];
scan.update(100,[face]);
const lock=next(225);
assert.equal(lock.state,'LOCK');
assert.equal(scan.target,null);
const local=[(face[0]-lock.x)/lock.w,(face[1]-lock.y)/lock.h,face[2]/lock.w,face[3]/lock.h];
scan.restore(lock,[local])[0].forEach((n,i)=>assert(Math.abs(n-face[i])<1e-8));
scan.update(225,[face],face);
let wide=0;
for(let i=1;i<=5;i++){
  const t=225+i*125,r=next(t);
  assert.equal(r.state,'TRACK');
  if(r.w===1)wide++;
  else assert(Math.abs(face[2]*384/r.w-60)<.1);
  scan.update(t,[face],face);
}
assert.equal(wide,1);
const near=[.85,.5,.14,.25];
scan.update(900,[near,face],face);
assert.equal(next(1025).state,'LOCK');
scan.update(1025,[near],near);
assert.equal(next(1150).state,'TRACK');
assert.equal(next(1450).state,'RECOVERY');
assert.equal(next(1750).w,1);
assert.equal(next(2250).state,'SEARCH');
for(const W of [640,1280])for(const width of [384,512,640]){
  const s=new ZoomScan();
  for(let i=0;i<8;i++){
    const r=s.next(i,W,.25,.5,width,true);
    assert(r.x>=0&&r.x+r.w<=1&&r.y>=.25&&r.y+r.h<=.75&&r.w*W>=width);
  }
  assert.deepEqual(s.next(10,W,.25,.5,width,false),{state:'FIXED',x:0,y:.25,w:1,h:.5});
}
console.log('Zoom scan, tracking, geometry and recovery OK');
const guided=new ZoomScan();
guided.guide(10,[.83,.45,.06,.13]);
const frame=guided.next(20,1280,.25,.5,384,true);
assert.equal(frame.state,'GUIDED');
assert(frame.x<=.83&&frame.x+frame.w>=.83&&frame.y>=.25&&frame.y+frame.h<=.75);
assert.equal(guided.target,null);
assert.equal(guided.next(320,1280,0,1,384,true).state,'SEARCH');
assert.equal(guided.next(50,1280,0,1,384,false).state,'FIXED');

// An 8 m face at 60° spans 1.73% of the full image. YuNet's candidate
// filter requires at least 4% of a tile, even before confirmation.
const small=[.47,.47,.16*Math.sqrt(3)/16,.04];
for(let panel=1;panel<=6;panel++){
 const hd=new ZoomScan(true,panel);
 const search=Array.from({length:20},(_,i)=>hd.next(i*125,1280,0,1,384,true));
 assert.equal(search.filter(r=>r.w===1).length,4);
 for(let x=.02;x<=.98;x+=.02)for(let y=.03;y<=.97;y+=.02){
   assert(search.some(r=>small[2]/r.w>.04&&x-.01>=r.x&&x+.01<=r.x+r.w&&y-.02>=r.y&&y+.02<=r.y+r.h));
 }
 hd.update(2500,[small]);
 const close=hd.next(2625,1280,0,1,384,true);
 assert.equal(close.state,'LOCK');
 assert.equal(close.w,.20);
 hd.update(2625,[small],small);
 for(let i=1;i<=15;i++){
   const t=2625+125*i,r=hd.next(t,1280,0,1,384,true);
   if(r.probe){assert.equal(r.w,1);continue}
   assert.equal(r.w,.2);
   const box=small.map((v,k)=>v+(k===0?(i%2?-.002:.002):0));
   hd.update(t,[box],box);
 }
}
console.log('HD search coverage and 5x lock OK');
// A slow CPU may leave 500 ms between two zoom frames around a wide check.
const slow=new ZoomScan(true,1);
slow.update(100,[small]);
slow.next(350,1280,0,1,384,true);
slow.update(350,[small],small);
for(let n=1;n<=4;n++){
  slow.next(350+250*n,1280,0,1,384,true);
  slow.update(350+250*n,[small],small);
}
assert(slow.next(1600,1280,0,1,384,true).probe);
slow.update(1600,[]);
const resumed=slow.next(1850,1280,0,1,384,true);
assert.equal(resumed.state,'TRACK');
assert.equal(resumed.w,.20);
assert.equal(slow.next(2100,1280,0,1,384,true).state,'RECOVERY');
assert.equal(slow.next(2600,1280,0,1,384,true).state,'SEARCH');
