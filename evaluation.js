/* Local forecast journal. No wager ranking or market data. */
(function(root){'use strict';
const prefix='jl-evaluation-v1:', finite=Number.isFinite;
const key=(sport,id)=>prefix+sport+':'+id;
function capture(g,sport,f,m,storage,now=Date.now()){
 if(!f||g.cached||g.state!=='pre'||!['NFL','NBA','NCAAF'].includes(sport))return false;
 const kick=Date.parse(g.date),generated=Date.parse(m?.generated_at),cutoff=Date.parse(m?.latest_completed_game);
 if(![kick,generated,cutoff,now].every(finite)||!(cutoff<kick&&generated<=now&&now<kick)||!g.away?.team?.id||!g.home?.team?.id||!g.id||![f.away_score,f.home_score,f.home_win_probability].every(finite)||f.away_score<0||f.home_score<0||f.home_win_probability<0||f.home_win_probability>1)return false;
 const k=key(sport,g.id);if(storage.getItem(k)!==null)return false;
 const parts=new Intl.DateTimeFormat('en-US',{timeZone:'America/New_York',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date(kick));const part=t=>parts.find(x=>x.type===t).value;const day=part('year')+'-'+part('month')+'-'+part('day');
 storage.setItem(k,JSON.stringify({sport,id:String(g.id),kickoff:g.date,day,recorded_at:new Date(now).toISOString(),generated_at:m.generated_at,data_through:m.latest_completed_game,model:String(m.forecast_state?.model||m.model_version||'NFL model'),away:{id:String(g.away.team.id),name:g.away.team.displayName},home:{id:String(g.home.team.id),name:g.home.team.displayName},prediction:{away:f.away_score,home:f.home_score,p:f.home_win_probability}}));return true;
}
function settle(r,event,storage,now=Date.now()){
 const c=event?.competitions?.[0],t=event?.status?.type;
 if(r.result||String(event?.id)!==r.id||t?.state!=='post'||t?.completed!==true||!/^STATUS_FINAL(?:_|$)/.test(t.name||'')||now<=Date.parse(r.kickoff)||Date.parse(event.date)!==Date.parse(r.kickoff))return false;
 const a=c?.competitors?.find(x=>x.homeAway==='away'),h=c?.competitors?.find(x=>x.homeAway==='home');if(String(a?.team?.id)!==r.away.id||String(h?.team?.id)!==r.home.id)return false;
 if(!/^\d+$/.test(String(a.score))||!/^\d+$/.test(String(h.score)))return false;
 const result={away:Number(a.score),home:Number(h.score),observed_at:new Date(now).toISOString()};storage.setItem(key(r.sport,r.id),JSON.stringify({...r,result}));return true;
}
function records(storage){const out=[];for(let i=0;i<storage.length;i++){const k=storage.key(i);if(!k?.startsWith(prefix))continue;try{const r=JSON.parse(storage.getItem(k));if(r?.prediction&&r?.home&&r?.away)out.push(r)}catch{}}return out.sort((a,b)=>a.kickoff.localeCompare(b.kickoff))}
function metrics(rows){const done=rows.filter(r=>r.result),n=done.length;let margin=0,total=0,score=0,brier=0,correct=0,wins=0,ties=0;const bins=Array.from({length:5},(_,i)=>({label:`${i*20}–${(i+1)*20}%`,n:0,p:0,y:0}));for(const r of done){const p=r.prediction,a=r.result;score+=(Math.abs(p.home-a.home)+Math.abs(p.away-a.away))/2;margin+=Math.abs(p.home-p.away-a.home+a.away);total+=Math.abs(p.home+p.away-a.home-a.away);if(a.home===a.away){ties++;continue}const y=Number(a.home>a.away);wins++;correct+=Number((p.p>=.5)===Boolean(y));brier+=(p.p-y)**2;const b=bins[Math.min(4,Math.floor(p.p*5))];b.n++;b.p+=p.p;b.y+=y}return {n,wins,ties,pending:rows.length-n,score:n?score/n:null,margin:n?margin/n:null,total:n?total/n:null,accuracy:wins?correct/wins:null,brier:wins?brier/wins:null,bins};}
root.JLEval={capture,settle,records,metrics};if(typeof module!=='undefined')module.exports=root.JLEval;
})(typeof window!=='undefined'?window:globalThis);
