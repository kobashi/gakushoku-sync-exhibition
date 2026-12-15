// Two independent pages use the same LAN snapshot. A late poll must never
// replace a newer command result. Opening a remote is always read-only.
let state=null, savingContent=false, polling=false, epoch=0;
const statusLine=document.getElementById('status');
const errorLine=document.getElementById('error');
const names={christmas:'クリスマス',aquarium:'漂光・通常','aquarium-camera':'漂光・視差'};
async function exchange(payload){
  const writing=!!payload;
  if(savingContent||(!writing&&polling))return;
  if(writing){
    epoch++;
    savingContent=true;
    errorLine.textContent='';
    render();
  }else polling=true;
  const request=epoch;
  const abort=new AbortController();
  const timeout=setTimeout(()=>abort.abort(),5000);
  try{
    const result=await fetch(writing?'/control':'/state',{
      method:writing?'POST':'GET',cache:'no-store',signal:abort.signal,
      headers:writing?{'Content-Type':'application/json'}:{},
      body:writing?JSON.stringify(payload):undefined
    });
    const data=await result.json();
    if(request!==epoch)return;
    if(!result.ok){
      errorLine.textContent=data.error==='save failed'?'保存できません。サーバの書き込み権限と空き容量を確認してください。':
        data.error==='aquarium inactive'?'漂光は現在停止中です。':'操作できません。サーバのバージョンと配信ファイルを確認してください。';
    }else state=data;
  }catch(e){
    if(request===epoch){
      state=null;
      if(writing)errorLine.textContent='操作結果を確認できません。再接続後に状態をご確認ください。';
    }
  }finally{
    clearTimeout(timeout);
    if(writing)savingContent=false;
    else polling=false;
    if(request===epoch)render();
  }
}
function render(){
  statusLine.textContent=!state?'サーバに接続中…':savingContent?'保存中…':
    '展示中　'+(names[state.content]||'サーバ更新が必要です');
  renderPanel(state,savingContent);
}
exchange();
setInterval(()=>exchange(),1000);
