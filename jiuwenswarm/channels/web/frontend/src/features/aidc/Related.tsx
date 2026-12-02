import React,{useEffect,useRef,useState} from 'react';

type Item={id:string;goal:string;relation:string};
type Props={id:string;token:string;edit:boolean;select:(id:string)=>void};

export function Related({id,token,edit,select}:Props){
  const [open,setOpen]=useState(false),[items,setItems]=useState<Item[]>([]),[goal,setGoal]=useState('');
  const [busy,setBusy]=useState(false),[error,setError]=useState('');
  const active=useRef(true);
  useEffect(()=>{active.current=true;return ()=>{active.current=false;};},[]);
  const intent=useRef<{text:string;key:string}>();
  const endpoint='/api/cases/'+id+'/related';
  useEffect(()=>{
    if(!open)return;
    const controller=new AbortController();
    async function load(){
      try{
        const r=await fetch(endpoint,{signal:controller.signal,headers:{Authorization:'Bearer '+token}});
        if(!r.ok)throw Error('无法读取关联调查');
        const rows=await r.json();if(!controller.signal.aborted)setItems(rows);
      }catch(e){if(!controller.signal.aborted){setItems([]);setError(String(e));}}
    }
    load();const timer=window.setInterval(load,4000);return ()=>{controller.abort();clearInterval(timer);};
  },[open,endpoint,token]);
  async function create(e:React.FormEvent){
    e.preventDefault();setBusy(true);setError('');
    if(!intent.current||intent.current.text!==goal)intent.current={text:goal,key:crypto.randomUUID()};
    try{
      const r=await fetch(endpoint,{method:'POST',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},
        body:JSON.stringify(intent.current)});
      const data=await r.json();if(!r.ok)throw Error(data.detail||'未能创建调查');if(active.current)select(data.id);
    }catch(e){setError(String(e));}finally{setBusy(false);}
  }
  return <details onToggle={e=>setOpen(e.currentTarget.open)}><summary>关联调查</summary>
    {items.map(item=><button key={item.id} onClick={()=>select(item.id)}>{item.relation==='parent'?'原案':'后续调查'} · {item.goal}</button>)}
    {edit&&<form onSubmit={create}><label>新的调查目标<textarea value={goal} onChange={e=>setGoal(e.target.value)}/></label>
      <button disabled={busy||!goal.trim()}>用当前发布的员工新开调查</button></form>}<output>{error}</output></details>;
}
