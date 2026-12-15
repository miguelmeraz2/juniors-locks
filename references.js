/* Reference feed provenance and completeness. No ranking or price inference. */
(function(root){'use strict';
const prefix='jl-reference-v1:';
const fields=['line','total','awayML','homeML'];
const num=v=>typeof v==='number'&&Number.isFinite(v)?v:null;
const ml=v=>Number.isInteger(v)&&Math.abs(v)>=100?v:null;
function parse(c){return (Array.isArray(c?.odds)?c.odds:[]).filter(o=>typeof o?.provider?.name==='string'&&o.provider.name.trim()).map(o=>({provider:o.provider.name.trim(),line:typeof o.details==='string'&&o.details.trim()?o.details.trim():null,total:num(o.overUnder)>0?o.overUnder:null,awayML:ml(o.awayTeamOdds?.moneyLine),homeML:ml(o.homeTeamOdds?.moneyLine)}));}
function coverage(rows){return {providers:new Set(rows.map(r=>r.provider)).size,rows:rows.length,fields:Object.fromEntries(fields.map(k=>[k,rows.filter(r=>r[k]!=null).length]))};}
function capture(g,sport,storage,now=Date.now()){const kick=Date.parse(g.date),at=Date.parse(g.retrievedAt);if(g.cached||g.state!=='pre'||!['NFL','NBA','NCAAF'].includes(sport)||!g.id||!g.away?.team?.id||!g.home?.team?.id||!Number.isFinite(at)||!(at<=now&&now<kick)||!Array.isArray(g.references)||!g.references.length)return false;const key=prefix+sport+':'+g.id;if(storage.getItem(key)!==null)return false;storage.setItem(key,JSON.stringify({sport,id:g.id,kickoff:g.date,retrievedAt:g.retrievedAt,source:'ESPN scoreboard (unofficial)',away:g.away.team.displayName,home:g.home.team.displayName,awayId:String(g.away.team.id),homeId:String(g.home.team.id),references:g.references}));return true;}
function records(storage){const out=[];for(let i=0;i<storage.length;i++){const k=storage.key(i);if(!k?.startsWith(prefix))continue;try{const r=JSON.parse(storage.getItem(k));if(Array.isArray(r?.references))out.push(r)}catch{}}return out.sort((a,b)=>b.retrievedAt.localeCompare(a.retrievedAt));}
root.JLReference={parse,coverage,capture,records};if(typeof module!=='undefined')module.exports=root.JLReference;
})(typeof window!=='undefined'?window:globalThis);
