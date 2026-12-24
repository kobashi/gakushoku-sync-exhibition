'use strict';
const assert=require('node:assert/strict'),estimate=require('../lan-kit/head/room.js');
// Project plumb pillars and level crossbars with a pinhole camera.
function scene(p,r,w=960,h=540,fov=60){
 const rad=Math.PI/180,f=w*.5/Math.tan(fov*rad/2);
 const gray=new Uint8Array(w*h);
 const cp=Math.cos(p*rad),sp=Math.sin(p*rad),cr=Math.cos(r*rad),sr=Math.sin(r*rad);
 for(let j=0;j<h;j++)for(let i=0;i<w;i++){
   const x=(i-w/2)*cr+(j-h/2)*sr,y=(j-h/2)*cr-(i-w/2)*sr;
   const z=cp+sp*y/f;
   const u=x/z,v=(y*cp-f*sp)/z;
   const edge=Math.min(Math.abs(u-64*Math.round(u/64)),Math.abs(v-105*Math.round(v/105)));
   gray[j*w+i]=40+Math.round(180*Math.max(0,Math.min(1,3-edge)));
 }
 return gray;
}
for(const w of [640,960])for(const [pitch,roll] of [[0,0],[-3.4,1.8],[8,-2],[-10,0],[12,3]]){
 const h=w*9/16;
 const r=estimate(scene(pitch,roll,w,h),w,h,60);
 assert(r.valid&&Math.abs(r.pitch-pitch)<.3&&Math.abs(r.roll-roll)<.25,JSON.stringify([pitch,roll,r.pitch,r.roll,r.count]));
}
assert(!estimate(new Uint8Array(640*360),640,360,60).valid);
const stripe=Uint8Array.from({length:640*360},(_,i)=>i%640%60<4?255:0);
assert(!estimate(stripe,640,360,60).valid);
console.log('Known camera angles, level view and insufficient structure OK');
