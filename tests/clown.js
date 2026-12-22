// Record the artwork commands without a browser or a GPU.
const assert=require('node:assert/strict');
const html=require('node:fs').readFileSync(__dirname+'/../lan-kit/aquarium.html','utf8');
const paint=new Function('stroke','oval',html.slice(html.indexOf('function paintClown'),html.indexOf('const clownSkins'))+';return paintClown')(
 (c,path,color,width)=>c.bars.push([path,color,width]),()=>{});
function pattern(id){
 const bars=[],stops=[];
 paint({bars,scale(){},fillRect(){},createLinearGradient(){return {addColorStop:(...s)=>stops.push(s)}}},id);
 assert.equal(bars.length,7);
 for(let i=0;i<6;i+=2){
   assert.equal(bars[i][0],bars[i+1][0]);
   assert(bars[i][2]>bars[i+1][2]);
 }
 return JSON.stringify({bars,stops});
}
const patterns=Array.from({length:50},(_,id)=>pattern(id));
assert.equal(new Set(patterns.map(s=>JSON.stringify(JSON.parse(s).bars))).size,50);
for(let id=49;id>=0;id--)assert.equal(pattern(id),patterns[id]);
console.log('50 distinct and repeatable clownfish patterns OK');
