import {validBatch,categoryMatches} from './features.mjs';
export const AREA_NAMES=Object.freeze({central:'Trung tâm TP.HCM',binhthanh:'Bình Thạnh',bachkhoa:'Bách Khoa',thuduc:'Thủ Đức',govap:'Gò Vấp',tanbinh:'Tân Bình',phunhuan:'Phú Nhuận',district7:'Quận 7'});
export function areaName(area){return Object.hasOwn(AREA_NAMES,area)?AREA_NAMES[area]:'Khu vực đã chọn';}
export function startupAction(snapshot,session,reviewEnabled,backendAvailable){if(validBatch(session)&&session.places.length&&(session.source==='osm'||reviewEnabled))return 'resume';if(snapshot?.restaurants>0)return 'snapshot';return backendAvailable?'collect':'idle';}
export function venueKind(p){return ['cafe','quick','meal'].find(k=>categoryMatches(p,k))??'other';}
export function batchLabel(batch){if(!batch)return 'Dữ liệu đã lưu lúc xây dựng';if(batch.source!=='osm')return 'Review lịch sử';return batch.areas?.length>1?`${batch.areas.length} khu vực`:areaName(batch.area);}
