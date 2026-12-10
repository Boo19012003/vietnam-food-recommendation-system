import {assemble,parse,SOURCES} from '../scripts/ingest.mjs';
import {distance} from '../src/engine.mjs';
export const AREAS={central:[10.775,106.700],binhthanh:[10.8025,106.7144],bachkhoa:[10.772,106.657],thuduc:[10.880,106.806],govap:[10.838,106.665],tanbinh:[10.795,106.650],phunhuan:[10.799,106.681],district7:[10.735,106.721]};
export const SOURCES_ALLOWED=['osm','shopeefood','foody'];
const MAX_BYTES=24*1024*1024;
const LIMIT=400;
const UA='FoodMatchLite/2.0 (educational restaurant discovery)';
const safe=s=>String(s??'').replace(/[\u0000-\u001f]/g,' ').trim().slice(0,250);
async function fetchText(url,{signal,fetcher=fetch,cap=MAX_BYTES,prefix=false}={}){
  const r=await fetcher(url,{signal,headers:{'User-Agent':UA}});if(!r.ok)throw Error(`Upstream HTTP ${r.status}`);if(!r.body)throw Error('Empty upstream body');
  const reader=r.body.getReader(), chunks=[];let size=0,truncated=false;
  try{while(true){const {value,done}=await reader.read();if(done)break;const take=Math.min(value.length,cap-size);if(take>0){chunks.push(Buffer.from(value.subarray(0,take)));size+=take;}if(take<value.length){truncated=true;break;}}}finally{await reader.cancel().catch(()=>{});}
  if(truncated&&!prefix)throw Error('Upstream response exceeds collection budget');
  let text=Buffer.concat(chunks).toString('utf8').replace(/^\uFEFF/,'');
  if(truncated){ // Find last complete CSV record; never parse a cut quoted field.
    let quoted=false,last=-1;for(let i=0;i<text.length;i++){if(text[i]==='"'){if(quoted&&text[i+1]==='"')i++;else quoted=!quoted;}else if(text[i]==='\n'&&!quoted)last=i;}
    if(last<0)throw Error('No complete CSV record in sample');text=text.slice(0,last+1);
  }
  return {text,truncated};
}
export function osmPlaces(json,anchor){const seen=new Set();return (Array.isArray(json.elements)?json.elements:[]).flatMap(x=>{const t=x.tags??{},name=safe(t.name??t['name:vi']),lat=x.lat??x.center?.lat,lon=x.lon??x.center?.lon;if(!name||!['restaurant','cafe','fast_food','food_court'].includes(t.amenity)||!['node','way','relation'].includes(x.type)||!Number.isSafeInteger(x.id)||!Number.isFinite(lat)||!Number.isFinite(lon)||Math.abs(lat)>90||Math.abs(lon)>180||distance(anchor,[lat,lon])>3.1)return [];const id=`osm-${x.type}-${x.id}`;if(seen.has(id))return [];seen.add(id);const cat={restaurant:'Nhà hàng quán ăn',cafe:'Cà phê cafe',fast_food:'Đồ ăn nhanh',food_court:'Khu ẩm thực'}[t.amenity];return [{id,name,address:[t['addr:housenumber'],t['addr:street'],t['addr:suburb'],t['addr:district']].map(safe).filter(Boolean).join(', '),gps:[lat,lon],city:'hcm',category:cat+' '+safe(t.cuisine),priceMax:null,sources:['OpenStreetMap'],count:0,aspects:{},reviews:[],sourceUrl:`https://www.openstreetmap.org/${x.type}/${x.id}`,metadata:{openingHours:safe(t.opening_hours),cuisine:safe(t.cuisine),internet:safe(t.internet_access)}}];}).sort((a,b)=>distance(anchor,a.gps)-distance(anchor,b.gps)).slice(0,LIMIT);}
export async function collectOSM(area,{fetcher=fetch,signal=AbortSignal.timeout(25000)}={}){const anchor=Object.hasOwn(AREAS,area)?AREAS[area]:null;if(!anchor)throw Error('Invalid area');const q=`[out:json][timeout:18];nwr["amenity"~"^(restaurant|cafe|fast_food|food_court)$"]["name"](around:3000,${anchor.join(',')});out center 1000;`;const url='https://overpass-api.de/api/interpreter?data='+encodeURIComponent(q);const {text}=await fetchText(url,{fetcher,signal,cap:4*1024*1024});const json=JSON.parse(text);if(json.remark)throw Error('Overpass returned an incomplete result');return {places:osmPlaces(json,anchor),warnings:[],sourceDate:json.osm3s?.timestamp_osm_base??null};}
export async function collectReviews(sourceKey,{fetcher=fetch,signal=AbortSignal.timeout(45000)}={}){
 const source=SOURCES.find(s=>s.name.toLowerCase()===sourceKey);if(!source)throw Error('Invalid review source');
 const {text}=await fetchText(`https://api.github.com/repos/${source.repo}/git/trees/${source.branch}?recursive=1`,{signal,fetcher,cap:4*1024*1024});const tree=JSON.parse(text);if(tree.truncated||!Array.isArray(tree.tree))throw Error('Incomplete upstream repository tree');
 let candidates=tree.tree.filter(f=>f.type==='blob'&&f.path.startsWith(source.folder+'/')&&/\.(csv|json)$/i.test(f.path)&&!/menu|dish|option|topping/i.test(f.path));
 // Foody merged file is the preferred source; ShopeeFood needs both metadata and review tables.
 if(sourceKey==='foody'){const finals=candidates.filter(f=>/data_hcm_final\.(csv|json)$/i.test(f.path));if(finals.length)candidates=finals;}
 else candidates.sort((a,b)=>Number(/review|comment/i.test(a.path))-Number(/review|comment/i.test(b.path))||a.path.localeCompare(b.path));
 if(!candidates.length)throw Error('No matching source files');
 const tables=[],warnings=[];let sampled=false;
 for(const f of candidates.slice(0,4)){try{const path=f.path.split('/').map(encodeURIComponent).join('/');const opts={signal,fetcher,cap:sourceKey==='foody'?MAX_BYTES:12*1024*1024,prefix:/\.csv$/i.test(path)};let data=await fetchText(`https://raw.githubusercontent.com/${source.repo}/${source.branch}/${path}`,opts);if(data.text.startsWith('version https://git-lfs.github.com/spec/v1'))data=await fetchText(`https://media.githubusercontent.com/media/${source.repo}/${source.branch}/${path}`,opts);const rows=parse(data.text,f.path);if(rows.length)tables.push(rows);sampled ||= data.truncated;if(data.truncated)warnings.push(`Sampled complete CSV records from ${f.path}`);}catch(e){warnings.push(`${f.path}: ${e.message}`);if(signal.aborted)break;}}
 if(candidates.length>4){sampled=true;warnings.push('Runtime import limited to four files.');}
 const result=assemble([{source:{...source,...(sourceKey==='foody'?{city:'hcm'}:{})},tables}],{maxPlaces:LIMIT,maxReviews:5});
 if(!result.places.length)throw Error('No linked restaurant reviews in runtime sample. '+warnings.join('; ').slice(0,350));
 return {places:result.places,warnings,sourceDate:null,sampled:true,sourceUrl:`https://github.com/${source.repo}`};
}
export function payload(source,area,result){const places=result.places;const envelope={source,area:source==='osm'?area:null,anchor:source==='osm'?AREAS[area]:null,collectedAt:new Date().toISOString(),sourceDate:result.sourceDate??null,sourceUrl:result.sourceUrl??'https://www.openstreetmap.org/copyright',sampled:source==='osm'?true:result.sampled,warnings:result.warnings??[],places};while(Buffer.byteLength(JSON.stringify(envelope))>3*1024*1024&&places.length>1){places.pop();}return envelope;}
