// Run with node tests/reef-seams.js. Compare each panel's static WebGL upload
// with a crop of the unculled panorama, including vertex colors and order.
const assert=require('node:assert/strict');
const html=require('node:fs').readFileSync(__dirname+'/../lan-kit/aquarium.html','utf8');
const source=html.slice(html.indexOf('function buildReef('),html.indexOf('const reefs='));
const build=new Function('gl','step','span','left','width','panel','low',
  'const overview=!panel,TAU=Math.PI*2,sin=Math.sin,cos=Math.cos;'+source+';return buildReef;');
const w=1920/1080;
function geometry(panel,step,low,layer){
  let vertices;
  const gl={createBuffer(){},bindBuffer(){},bufferData(_,v){vertices=v}};
  build(gl,step,5*step+w,(panel-1)*step,w,panel,low)(layer);
  assert(vertices.every(Number.isFinite));
  return vertices;
}
// Project all vertices onto the same wall using the reef shader's X transform.
function crop(mesh,left,eye,strength){
  const out=new Float32Array(mesh.length);
  let count=0;
  function project(j){
    const x=mesh[j],dx=eye-x;
    return x+strength*Math.min(1,Math.max(0,mesh[j+2]))*dx/(1+.41*Math.abs(dx));
  }
  for(let i=0;i<mesh.length;i+=18){
    const x=project(i),y=project(i+6),z=project(i+12);
    if(Math.max(x,y,z)<left||Math.min(x,y,z)>left+w)continue;
    out.set(mesh.subarray(i,i+18),count);count+=18;
  }
  return Buffer.from(out.buffer,0,count*4);
}
for(const low of [false,true])for(const bezel of [0,105,160]){
  const step=w+2*bezel/1080;
  for(let layer=0;layer<3;layer++){
    const full=geometry(0,step,low,layer);
    for(let panel=1;panel<=6;panel++){
      const local=geometry(panel,step,low,layer),left=(panel-1)*step;
      for(const [eye,strength] of [[0,0],[-2*step,.432],[left+w/2,.25],[8*step,.432]]){
        const expected=crop(full,left,eye,strength);
        assert(expected.length>0 && expected.equals(crop(local,left,eye,strength)),
          JSON.stringify({low,bezel,layer,panel,eye}));
      }
    }
  }
  console.log('OK',low?'low':'normal',bezel);
}
