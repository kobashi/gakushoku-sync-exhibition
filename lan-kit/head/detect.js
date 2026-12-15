// Camera frames never leave this computer. No frame history or identity matching.
importScripts('pico.js');
(async()=>{
  const bytes=new Int8Array(await (await fetch('facefinder')).arrayBuffer());
  if(bytes.length!==239632)throw Error('Missing facefinder');
  const classify=pico.unpack_cascade(bytes);
  onmessage=({data:{rgba,w,h}})=>{
    const pixels=new Uint8Array(w*h);
    for(let i=0,j=0;i<pixels.length;i++,j+=4)
      pixels[i]=(rgba[j]*2+rgba[j+1]*5+rgba[j+2])>>3;
    const hits=pico.run_cascade({pixels,nrows:h,ncols:w,ldim:w},classify,
        {shiftfactor:.09,minsize:22,maxsize:h-2,scalefactor:1.13});
    const boxes=pico.cluster_detections(hits,.25)
      .filter(b=>b[3]>16).sort((a,b)=>b[2]-a[2]).slice(0,6);
    postMessage(boxes.map(([y,x,size])=>[x/w,y/h,size/w]));
  };
  postMessage('ready');
})().catch(()=>postMessage('error'));
