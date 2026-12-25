// The six screens share a mesh. Compare every rejected batch against a
// brute-force vertex projection, including extreme observer positions.
const assert=require('node:assert/strict');
const html=require('node:fs').readFileSync(__dirname+'/../lan-kit/aquarium.html','utf8');
const source=html.slice(html.indexOf('function buildReef('),html.indexOf('const reefs='));
const build=new Function('gl','step','span','low',
  'const glassH=.476*9/16,TAU=Math.PI*2,sin=Math.sin,cos=Math.cos;'+source+';return {buildReef,reefVisible,reefRegion};');
const projection=html.slice(html.indexOf('const glassH='),html.indexOf('// Three depth bands'));
const {projectGlass}=new Function(projection+';return {projectGlass};')();
const w=1920/1080;
for(const angle of [-15,0,8,25]){
 const a=angle*Math.PI/180,screen=[Math.tan(a),Math.cos(a)];
 const eye=[1.25,-.1,5];
 // A point physically on the glass stays at its own pixel.
 for(const y of [-.5,0,.5]){
   const [px,py]=projectGlass(.6,.5+y*Math.cos(a),-y*Math.sin(a),eye,screen);
   assert(Math.abs(px-.6)<1e-10&&Math.abs(py-.5-y)<1e-10);
 }
 for(const d of [-.3,0,2.4]){
   const [x,y]=projectGlass(0,.5,d,eye,screen);
   const hitDepth=-(y-.5)*Math.sin(a);
   assert(Math.abs(x-eye[0]*(d-hitDepth)/(eye[2]+d))<1e-10);
   assert(d===0?x===0:Math.sign(d)===Math.sign(x));
 }
}
for(const low of [false,true])for(const bezel of [0,105,160]){
  const step=w+2*bezel/1080,span=5*step+w;
  let vertices;
  const gl={createBuffer(){},bindBuffer(){},bufferData(_,v){vertices=v}};
  const {buildReef,reefVisible,reefRegion}=build(gl,step,span,low);
  for(let layer=0;layer<3;layer++){
    const {batches,count,bounds}=buildReef(layer);
    assert.equal(count,vertices.length/6);
    assert.equal(bounds.front,layer===2);
    if(layer===2){
      assert(bounds.near>0&&bounds.far<1.4);
      // No individual foreground triangle spans more than 4 cm in depth.
      for(let j=2;j<vertices.length;j+=18){
        const a=vertices[j],b=vertices[j+6],c=vertices[j+12];
        assert((Math.max(a,b,c)-Math.min(a,b,c))*.26775<.04);
      }
    }
    assert(vertices.every(Number.isFinite));
    for(const [x,y,z,tilt] of [[span/2,.5,7.47,0],[-1,-.6,3,25],[span+2,1,6,-15]]){
      const eye=[x,y,z,span/2],screen=[Math.tan(tilt*Math.PI/180),Math.cos(tilt*Math.PI/180),14.2,.6];
      const views=Array.from({length:6},(_,i)=>[i*step,w]);
      const [bottom,top]=reefRegion(bounds,eye,screen,3/675);
      for(const b of batches){
        let lo=Infinity,hi=-Infinity;
        for(let j=b.start*6;j<(b.start+b.count)*6;j+=6){
          const d=layer===2?vertices[j+2]:screen[2]*vertices[j+2];
          const ref=layer===2?1:1+d*.133875;
          const [px,py]=projectGlass(eye[3]+(vertices[j]-eye[3])*ref,
            vertices[j+1]+screen[3]-.5042,d,eye,screen);
          if(py>=0&&py<=1)assert(1-py>=bottom-1e-7&&1-py<=top+1e-7);
          lo=Math.min(lo,px);hi=Math.max(hi,px);
        }
        for(const v of views)if(hi>=v[0]&&lo<=v[0]+w)assert(reefVisible(b,v,eye,screen));
      }
    }
  }
  console.log('OK',low?'low':'normal',bezel);
}

// Each shaft samples the same world point when viewed through a tilted LCD.
const shafts=html.split('vec3 waterAt(')[1].split('}')[0];
assert.equal(shafts.match(/texture2D\(/g).length,3);
const depths=shafts.match(/screen\.z\*vec3\(([^)]+)\)/)[1].split(',').map(Number);
assert.equal(depths.length,3);
for(const tilt of [-15,0,8,25]){
 const angle=tilt*Math.PI/180, screen=[Math.tan(angle),Math.cos(angle)];
 for(const height of [-.3,.5,1]){
   let prev=0;
   for(const fraction of depths){
     const z=fraction*2.8/.26775, eye=[4,height,2.9/.26775];
     const [x,y]=projectGlass(5,.32,z,eye,screen);
     const dy=(y-.5)*screen[1], glZ=-dy*screen[0];
     const t=(z-glZ)/(eye[2]+glZ);
     assert(Math.abs(x+(x-eye[0])*t-5)<1e-9);
     assert(Math.abs(.5+dy+(.5+dy-eye[1])*t-.32)<1e-9);
     const shift=projectGlass(5,.32,z,[5,height,eye[2]],screen)[0]-x;
     assert(shift>prev);
     prev=shift;
   }
 }
}
