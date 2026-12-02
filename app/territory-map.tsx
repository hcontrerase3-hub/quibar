import { useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import type { Catalog, MapSpotlight, Place, Route, RoutePreview } from './map-types';
import { placeMarkerIconHtml } from './place-icons';

const escapeAttr = (value: string) => value.replace(/[&"'<>]/g, ch => ({ '&': '&amp;', '"': '&quot;', "'": '&#39;', '<': '&lt;', '>': '&gt;' }[ch] ?? ch));
const reducedMotion = () => typeof window !== 'undefined' && typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const EMPTY_KEYS: string[] = [];
type Props = { catalog: Catalog; places: Place[]; selected: string | null; route: Route | null; suggested: string[]; spotlight?: MapSpotlight | null; highlighted?: string[]; previewRoute?: RoutePreview | null; resetKey: number; view: 'nearby' | 'circuit'; onSelect: (place: Place) => void };
export default function TerritoryMap({catalog, places, selected, route, suggested, spotlight = null, highlighted = EMPTY_KEYS, previewRoute = null, resetKey, view, onSelect}: Props) {
  const container = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const layer = useRef<L.LayerGroup | null>(null);
  const routeLayer = useRef<L.GeoJSON | null>(null);
  const previewLayer = useRef<L.GeoJSON | null>(null);
  const select = useRef(onSelect); select.current = onSelect;
  const [revision, setRevision] = useState(0);
  const [message, setMessage] = useState('Cargando mapa del circuito…');
  const [available, setAvailable] = useState(false);
  useEffect(() => {
    if (!container.current) return;
    const controller = new AbortController();
    const current = L.map(container.current, {zoomControl:false, attributionControl:true, scrollWheelZoom:true});
    map.current = current; layer.current = L.layerGroup().addTo(current);
    L.control.zoom({position:'bottomleft'}).addTo(current);
    current.fitBounds([[catalog.bounds[1],catalog.bounds[0]],[catalog.bounds[3],catalog.bounds[2]]],{padding:[28,28]});
    const change = () => setRevision(n=>n+1); current.on('zoomend',change);
    fetch('/api/quibar/map',{signal:controller.signal,cache:'no-store'}).then(async response => {
      if (!response.ok) throw Error(); const info = await response.json();
      if (!info.available) { setMessage('El mapa local aún no está instalado. Puedes consultar los lugares de la lista.'); return; }
      const effectiveMaxZoom = Math.max(info.maxZoom, 19);
      setAvailable(true);setMessage('');current.setMinZoom(info.minZoom);current.setMaxZoom(effectiveMaxZoom);
      L.tileLayer('/tiles/{z}/{x}/{y}',{minZoom:info.minZoom,maxNativeZoom:info.maxZoom,maxZoom:effectiveMaxZoom,attribution:info.attribution}).on('tileerror',()=>setMessage('Este nivel o sector no está incluido en el mapa local. Prueba alejando el mapa.')).addTo(current);
    }).catch(()=>{if(!controller.signal.aborted)setMessage('No pudimos cargar el mapa local. La lista de lugares sigue disponible.');});
    const observer = new ResizeObserver(()=>{current.invalidateSize({pan:false});if(routeLayer.current)current.fitBounds(routeLayer.current.getBounds(),{padding:[55,55],maxZoom:16});else if(previewLayer.current)current.fitBounds(previewLayer.current.getBounds(),{padding:[64,64],maxZoom:16});}); observer.observe(container.current);
    return ()=>{controller.abort();observer.disconnect();previewLayer.current?.remove();previewLayer.current=null;current.remove();map.current=null;layer.current=null;};
  }, []);
  useEffect(() => {
    const current = map.current;
    if (!current) return;
    const station = catalog.station;
    const bounds = view === 'nearby' && station.configured && station.latitude != null && station.longitude != null
      ? L.latLng(station.latitude, station.longitude).toBounds(1000)
      : L.latLngBounds([[catalog.bounds[1], catalog.bounds[0]], [catalog.bounds[3], catalog.bounds[2]]]);
    current.fitBounds(bounds, { padding: [28, 28], animate: !reducedMotion(), duration: 0.65 });
  }, [resetKey, view, catalog.station.configured, catalog.station.latitude, catalog.station.longitude]);
  useEffect(() => {
    const current=map.current, markers=layer.current;if(!current||!markers)return;
    markers.clearLayers();
    const pinned = new Set([selected, spotlight?.key, ...highlighted, previewRoute?.candidate_stop_key, previewRoute?.destination_key, ...suggested,...(route?.stops.map(p=>p.key)??[]), route?.destination.key]);
    const groups: {point:L.Point; items:Place[]}[]=[];
    for(const place of places.filter(p=>p.located&&p.latitude!=null&&p.longitude!=null)){
      const point=current.project([place.latitude!,place.longitude!]);
      const group=!pinned.has(place.key)?groups.find(g=>!g.items.some(p=>pinned.has(p.key))&&g.point.distanceTo(point)<54):undefined;
      if(group)group.items.push(place);else groups.push({point,items:[place]});
    }
    for(const group of groups){
      const first=group.items[0]; const count=group.items.length;
      const stop=route?.stops.findIndex(p=>p.key===first.key)??-1;
      const destination=route?.destination.key===first.key;
      const isSpotlight=count===1&&spotlight?.key===first.key;
      const isHighlighted=count===1&&highlighted.includes(first.key);
      const isPreviewStop=count===1&&previewRoute?.candidate_stop_key===first.key;
      const hasLogo=count===1&&!destination&&stop<0&&Boolean(first.logo_url);
      const isCircle=count>1||destination||stop>=0;
      const content=count>1?String(count):destination?'D':stop>=0?String(stop+1):hasLogo?`<img class="place-marker-logo" src="${escapeAttr(first.logo_url!)}" alt="" />`:placeMarkerIconHtml(first);
      const icon=L.divIcon({className:'place-marker-wrap',html:`<span class="place-marker ${count>1?'cluster':first.kind} ${first.key===selected?'selected':''} ${suggested.includes(first.key)||isPreviewStop||isHighlighted?'suggested':''} ${isSpotlight?'spotlight':''} ${destination||stop>=0?'on-route':''} ${hasLogo?'has-logo':''}">${content}</span>`,iconSize:[56,64],iconAnchor:isCircle?[28,32]:[28,56]});
      const markerText=count>1?`${count} lugares${group.items.some(p=>p.demo)?' · incluye ubicaciones de demostración':''}`:`${first.name}${first.demo?first.kind==='business'?' · Ubicación de demostración · negocio ficticio':' · Ubicación de demostración · lugar ficticio':''}`;
      const marker=L.marker([first.latitude!,first.longitude!],{icon,title:markerText+(count>1?'. Toca para acercar':''),keyboard:true,riseOnHover:true,riseOffset:500,zIndexOffset:isSpotlight?800:isHighlighted?650:0}).addTo(markers);
      const tooltip=document.createElement('span');tooltip.textContent=isSpotlight&&spotlight?.label?spotlight.label:isHighlighted?first.name:markerText;marker.bindTooltip(tooltip,{direction:'top',offset:isCircle?[0,-34]:[0,-48],permanent:isSpotlight||isHighlighted,className:isSpotlight||isHighlighted?'spotlight-tooltip':undefined});
      marker.on('click',()=>{
        if(count>1){
          const bounds=L.latLngBounds(group.items.map(p=>[p.latitude!,p.longitude!]));
          const span=bounds.getNorthEast().distanceTo(bounds.getSouthWest());
          const atMax=current.getZoom()>=Math.min(current.getMaxZoom(),18);
          if(span>20&&!atMax){
            current.fitBounds(bounds,{padding:[64,64],maxZoom:Math.min(current.getZoom()+3,current.getMaxZoom())});
          }else{
            const wrap=document.createElement('div');
            wrap.className='cluster-popup-list';
            const title=document.createElement('strong');
            title.textContent=`${count} lugares en este punto`;
            wrap.appendChild(title);
            for(const item of group.items){
              const btn=document.createElement('button');
              btn.type='button';
              btn.className='cluster-popup-item';
              btn.innerHTML=`<span>${escapeAttr(item.name)}</span><small>${escapeAttr(item.category)}</small>`;
              btn.addEventListener('click',()=>{current.closePopup();select.current(item);});
              wrap.appendChild(btn);
            }
            L.popup({maxWidth:290,className:'cluster-popup'}).setLatLng([first.latitude!,first.longitude!]).setContent(wrap).openOn(current);
          }
        }else select.current(first);
      });
    }
    if(catalog.station.configured){const icon=L.divIcon({className:'station-marker',html:'<span></span>',iconSize:[24,24]});L.marker([catalog.station.latitude!,catalog.station.longitude!],{icon,title:'Usted está aquí: '+catalog.station.name}).addTo(markers).bindTooltip('Usted está aquí',{permanent:true,direction:'top',offset:[0,-14]});}
  },[places,selected,suggested,spotlight,highlighted,previewRoute,route,catalog.station,revision]);
  useEffect(()=>{const current=map.current;if(!current)return;routeLayer.current?.remove();routeLayer.current=null;if(route){routeLayer.current=L.geoJSON(route.geometry,{style:{color:'#0076A8',weight:6,opacity:.92,className:'route-path-animated'}}).addTo(current);routeLayer.current.eachLayer?.(sub=>{const el=(sub as L.Path).getElement?.();if(el instanceof SVGPathElement&&typeof el.getTotalLength==='function')el.style.setProperty('--route-length',String(Math.ceil(el.getTotalLength())));});current.fitBounds(routeLayer.current.getBounds(),{padding:[55,55],maxZoom:16,animate:!reducedMotion(),duration:.65});}},[route]);
  useEffect(()=>{const current=map.current;if(!current)return;previewLayer.current?.remove();previewLayer.current=null;if(previewRoute){previewLayer.current=L.geoJSON(previewRoute.geometry,{style:{color:'#FF8031',weight:6,opacity:.95,dashArray:'10 10',className:'route-preview-animated'}}).addTo(current);previewLayer.current.eachLayer?.(sub=>{const el=(sub as L.Path).getElement?.();if(el instanceof SVGPathElement&&typeof el.getTotalLength==='function')el.style.setProperty('--route-length',String(Math.ceil(el.getTotalLength())));});const bounds=previewLayer.current.getBounds();const extraPts=highlighted.map(k=>places.find(p=>p.key===k)).filter((p):p is Place=>Boolean(p?.located&&p.latitude!=null&&p.longitude!=null)).map(p=>[p.latitude!,p.longitude!] as [number,number]);if(extraPts.length>2&&typeof bounds.extend==='function'){for(const pt of extraPts)bounds.extend(pt);}current.fitBounds(bounds,{padding:[64,64],maxZoom:16,animate:!reducedMotion(),duration:.65});}},[previewRoute,highlighted]);
  useEffect(()=>{const current=map.current;if(!current)return;const p=places.find(p=>p.key===selected);if(p?.located)current.panTo([p.latitude!,p.longitude!],{animate:!reducedMotion(),duration:.65});},[selected]);
  useEffect(()=>{const current=map.current;if(!current||previewRoute)return;const targets=highlighted.map(k=>places.find(p=>p.key===k)).filter((p):p is Place=>Boolean(p?.located&&p.latitude!=null&&p.longitude!=null));if(targets.length>1){const pts:[number,number][]=targets.map(p=>[p.latitude!,p.longitude!]);if(catalog.station.configured&&catalog.station.latitude!=null&&catalog.station.longitude!=null)pts.push([catalog.station.latitude,catalog.station.longitude]);current.fitBounds(L.latLngBounds(pts),{padding:[64,64],maxZoom:14,animate:!reducedMotion(),duration:.65});return;}if(!spotlight?.key)return;const p=places.find(p=>p.key===spotlight.key);if(p?.located)current.panTo([p.latitude!,p.longitude!],{animate:!reducedMotion(),duration:.65});},[spotlight?.key,highlighted,previewRoute]);
  return <div className="territory-map-shell"><svg width="0" height="0" aria-hidden="true" style={{position:'absolute',pointerEvents:'none'}}><defs><filter id="quibar-green-base" colorInterpolationFilters="sRGB"><feColorMatrix type="matrix" values="1 -0.75 0.75 0 0 0 1.22 -0.22 0 0 0 0.15 0.85 0 0 0 0 0 1 0"/><feComponentTransfer><feFuncR type="table" tableValues="0 0.1 0.2 0.3 0.4 0.5 0.58 0.67 0.82 0.96 1"/></feComponentTransfer></filter></defs></svg><div className="territory-map" ref={container} role="region" aria-label="Mapa de comercios y atractivos de Santa Bárbara, Huequecura y Ralco"/>{message&&<div className={`map-message ${available||places.some(p=>p.located)?'notice':''}`} role="status"><strong>{available?'Cobertura del mapa':'Mapa local pendiente'}</strong><p>{message}</p></div>}<div className="map-key" aria-label="Leyenda"><span><i className="key-business"/>Comercios</span><span><i className="key-interest"/>Atractivos</span>{catalog.station.configured&&<span><i className="key-station"/>Usted está aquí</span>}</div></div>;
}
