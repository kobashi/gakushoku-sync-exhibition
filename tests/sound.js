// Run with node tests/sound.js
const assert=require('node:assert/strict');
const html=require('node:fs').readFileSync(__dirname+'/../lan-kit/aquarium.html','utf8');
const block=(a,b)=>html.slice(html.indexOf(a),html.indexOf(b,html.indexOf(a)));
const {suddenSound,escapePose,warningGlow}=new Function('const TAU=2*Math.PI;'+
  block('function suddenSound','let mic=null')+block('function escapePose','function fishPose')+
  'return {suddenSound,escapePose,warningGlow}')();
for(const sensitive of [true,false]){
  const m={samples:0};
  for(let i=0;i<100;i++)assert(!suddenSound(m,.013,.08,sensitive));
  assert(suddenSound(m,.08,.4,sensitive));
  for(let i=0;i<100;i++)suddenSound(m,.08,.4,sensitive);
  assert(!suddenSound(m,.08,.4,sensitive));
}
for(let i=0;i<5;i++){
  let last=0;
  for(let j=0;j<900;j++){
    const pose=escapePose(i,j/100,0);
    assert(pose.extra>=last-1e-12);
    last=pose.extra;
  }
  assert.equal(escapePose(i,-.2,1).extra,last);
  assert(escapePose(i,.6,0).effort>.7);
  assert.equal(escapePose(i,8,0).effort,0);
}
for(let i=0;i<23;i++){
  assert.equal(warningGlow(-1,i),0);
  assert(warningGlow(.4,i)>2);
  assert.equal(warningGlow(9,i),0);
}
console.log('Sound detection, fish travel and warning decay OK');
