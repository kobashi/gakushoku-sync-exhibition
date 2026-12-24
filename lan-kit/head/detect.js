// Only the same page may inspect the model tensor. Never upload image data.
function inspect(input,W,H,channels){
  const n=W*H,rgba=new Uint8ClampedArray(n*4);
  for(let i=0;i<n;i++){
    rgba[4*i]=input[(channels-1)*n+i];
    rgba[4*i+1]=input[channels===3?n+i:i];
    rgba[4*i+2]=input[i];
    rgba[4*i+3]=255;
  }
  postMessage({rgba,W,H,channels},[rgba.buffer]);
}
// YuNet already returns five landmarks. Keep them in the worker.
// The eye midpoint and nose approximate the box centre after vertical alignment.
function landmarkFace(f,w,h,eyes=false){
  const {x,y,width,height,k}=f;
  const box=[x/w,eyes?Math.max(0,(y-.12*height)/h):y/h,width/w,height/h];
  if(!k)return box;
  const [lx,ly,rx,ry,nx,ny]=k;
  const ipd=Math.hypot(rx-lx,ry-ly);
  const mx=(lx+rx)/2,my=(ly+ry)/2;
  if(!(ipd>=5&&ipd>.28*width&&ipd<.56*width&&
      Math.abs(mx-x)<.22*width&&Math.abs(my-y)<.32*height&&
      Math.abs(nx-mx)<.4*ipd&&Math.abs(ny-y)<.23*height))return box;
  // Limit depth changes on turns. 63 mm eye spacing and 160 mm face width.
  const equivalent=Math.min(1.12*width,Math.max(.88*width,ipd*160/63));
  return [Math.min(1,Math.max(0,eyes?mx/w:(x+2*mx+nx)/(4*w))),
          Math.min(1,Math.max(0,eyes?my/h:(y+2*(my+.12*height)+ny)/(4*h))),
          Math.min(1,(.7*width+.3*equivalent)/w),height/h];
}
async function yunet(){
  importScripts('ort/ort.wasm.min.js');
  ort.env.wasm.wasmPaths=new URL('ort/',self.location.href).href;
  ort.env.wasm.numThreads=1;
  ort.env.wasm.simd=true;
  const session=await ort.InferenceSession.create('yunet.onnx',{executionProviders:['wasm']});
  let input;
  return async ({rgba,w,h,preview,euro,eyes})=>{
    // YuNet uses BGR planes in [0,255]. Pad to multiples of the largest stride.
    const W=Math.ceil(w/32)*32,H=Math.ceil(h/32)*32,n=W*H;
    if(!input||input.length!==3*n)input=new Float32Array(3*n);
    else if(w!==W||h!==H)input.fill(0);
    for(let y=0,i=0;y<h;y++){
      for(let x=0;x<w;x++,i+=4){
        const p=y*W+x;
        input[p]=rgba[i+2];input[n+p]=rgba[i+1];input[2*n+p]=rgba[i];
      }
    }
    if(preview)inspect(input,W,H,3);
    const out=await session.run({input:new ort.Tensor('float32',input,[1,3,H,W])});
    const hits=[];
    for(const s of [8,16,32]){
      const cls=out['cls_'+s].data,obj=out['obj_'+s].data,box=out['bbox_'+s].data;
      const cols=W/s;
      for(let i=0;i<cls.length;i++){
        const score=Math.sqrt(Math.min(1,Math.max(0,cls[i]))*Math.min(1,Math.max(0,obj[i])));
        if(!(score>=.68))continue;
        const x=(i%cols+box[4*i])*s,y=(Math.floor(i/cols)+box[4*i+1])*s;
        const width=Math.exp(box[4*i+2])*s,height=Math.exp(box[4*i+3])*s;
        if(x<0||x>w||y<0||y>h||width<.04*w||width>w||height>h*1.2)continue;
        const pts=(euro||eyes)&&out['kps_'+s]?.data;
        const k=pts&&Array.from({length:6},(_,j)=>
          ((j%2?Math.floor(i/cols):i%cols)+pts[10*i+j])*s);
        hits.push({x,y,width,height,score,k});
      }
    }
    // Suppress duplicate predictions from overlapping grid cells.
    const faces=[];
    for(const a of hits.sort((a,b)=>b.score-a.score)){
      if(faces.some(b=>Math.abs(a.x-b.x)<(a.width+b.width)*.29 &&
                       Math.abs(a.y-b.y)<(a.height+b.height)*.29))continue;
      faces.push(a);
    }
    return faces.sort((a,b)=>b.width-a.width).slice(0,6).map(f=>landmarkFace(f,w,h,eyes));
  };
}

async function cascade(){
  importScripts('pico.js');
  const bytes=new Int8Array(await (await fetch('facefinder')).arrayBuffer());
  if(bytes.length!==239632)throw Error('Missing facefinder');
  const classify=pico.unpack_cascade(bytes);
  return ({rgba,w,h,preview})=>{
    const pixels=new Uint8Array(w*h);
    for(let i=0,j=0;i<pixels.length;i++,j+=4)
      pixels[i]=(rgba[j]*2+rgba[j+1]*5+rgba[j+2])>>3;
    if(preview)inspect(pixels,w,h,1);
    const hits=pico.run_cascade({pixels,nrows:h,ncols:w,ldim:w},classify,
        {shiftfactor:.085,minsize:18,maxsize:h-2,scalefactor:1.13});
    return pico.cluster_detections(hits,.25)
      .filter(b=>b[3]>12).sort((a,b)=>b[2]-a[2]).slice(0,6)
      .map(([y,x,size])=>[x/w,y/h,size/w,size/h]);
  };
}

(async()=>{
  let detect,engine='yunet';
  async function fallback(){
    engine='pico';
    detect=await cascade();
  }
  if(new URL(self.location.href).searchParams.get('engine')==='pico')await fallback();
  else try{detect=await yunet()}catch(e){console.warn('YuNet unavailable',e);await fallback()}
  onmessage=async ({data})=>{
    try{postMessage(await detect(data))}
    catch(e){
      try{
        if(engine==='pico')throw e;
        console.warn('YuNet inference failed',e);
        await fallback();
        postMessage(engine);
        postMessage(await detect(data));
      }catch{postMessage('error')}
    }
  };
  postMessage(engine);
})().catch(()=>postMessage('error'));
