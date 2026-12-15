import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ArrowLeft, ArrowRight, ChevronRight, Compass, Footprints, Car, List, LocateFixed, MapPin, Navigation, PanelRightClose, PanelRightOpen, Plus, RotateCcw, Search, Sparkles, Square, Volume2, X } from 'lucide-react';
import { QRCodeSVG } from 'qrcode.react';
import type { AssistantMood, Catalog, ChatApiResponse, JourneyState, MapSpotlight, Place, QuickReply, Route, RoutePreview, RouteRequest, Suggestion } from './map-types';
import { minutes, routeUrl, sectors } from './map-types';
import { placeIconComponent } from './place-icons';
import { ColbunMapIcon } from './colbun-icons';
import { normalize } from './data';
import { getSessionKey, rotateSessionKey, track } from '../lib/metrics';
import WeatherCard from './weather-card';
import QuibarAssistant, { type AssistantEntry } from './quibar-assistant';
import WelcomeScreensaver from './welcome-screensaver';
import TouchKeyboard from './touch-keyboard';
import './map-experience.css';

const TerritoryMap = lazy(()=>import('./territory-map'));
const initial:Catalog={places:[],sectors:[...sectors],bounds:[-72.2,-38.05,-71.35,-37.55],station:{name:'Tótem Quíbar',configured:false,latitude:null,longitude:null}};
const prefersReducedMotion=()=>typeof window!=='undefined'&&typeof window.matchMedia==='function'&&window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const isMobileViewport=()=>typeof window!=='undefined'&&typeof window.matchMedia==='function'&&window.matchMedia('(max-width: 750px)').matches;
type Message={text:string;role:'assistant'|'user';keys:string[]};
type PanelTab='places'|'route';

export default function Home(){
  const [welcome,setWelcome]=useState(true),[welcomeLeaving,setWelcomeLeaving]=useState(false);
  const [catalog,setCatalog]=useState<Catalog>(initial),[ready,setReady]=useState(false),[error,setError]=useState('');
  const [sector,setSector]=useState('Todos'),[kind,setKind]=useState('Todos'),[query,setQuery]=useState(''),[list,setList]=useState(true);
  const [panelOpen,setPanelOpen]=useState(false),[panelTab,setPanelTab]=useState<PanelTab>('places');
  const [selectedKey,setSelectedKey]=useState<string|null>(null),[profile,setProfile]=useState<'walking'|'driving'>('walking');
  const [route,setRoute]=useState<Route|null>(null),[request,setRequest]=useState<RouteRequest|null>(null),[suggestions,setSuggestions]=useState<Suggestion[]>([]);
  const [busy,setBusy]=useState(false),[suggesting,setSuggesting]=useState(false),[routeError,setRouteError]=useState(''),[narration,setNarration]=useState({text:'',id:'',mode:'basico'});
  const [qr,setQr]=useState(false),[speaking,setSpeaking]=useState(false),[voiceError,setVoiceError]=useState(''),[resetKey,setResetKey]=useState(0);
  const [mapView,setMapView]=useState<'nearby'|'circuit'>('nearby');
  const [chatInput,setChatInput]=useState(''),[messages,setMessages]=useState<Message[]>([]),[chatBusy,setChatBusy]=useState(false),[keyboard,setKeyboard]=useState<'search'|'chat'|null>(null);
  const [assistantOpen,setAssistantOpen]=useState(false),[assistantEntries,setAssistantEntries]=useState<AssistantEntry[]>([]),[quickReplies,setQuickReplies]=useState<QuickReply[]>([]),[journey,setJourney]=useState<JourneyState|null>(null);
  const [spotlight,setSpotlight]=useState<MapSpotlight|null>(null),[highlightedKeys,setHighlightedKeys]=useState<string[]>([]),[previewRoute,setPreviewRoute]=useState<RoutePreview|null>(null),[assistantMood,setAssistantMood]=useState<AssistantMood>('idle'),[assistantNarrationId,setAssistantNarrationId]=useState('');
  const routeAbort=useRef<AbortController|null>(null),chatAbort=useRef<AbortController|null>(null),voiceAbort=useRef<AbortController|null>(null);
  const stepTimers=useRef<ReturnType<typeof setTimeout>[]>([]),welcomeTimer=useRef<ReturnType<typeof setTimeout>|null>(null),entrySeq=useRef(0);
  const audio=useRef<HTMLAudioElement|null>(null),audioUrl=useRef(''),alive=useRef(true);
  const selected=catalog.places.find(p=>p.key===selectedKey)??null;
  const visible=useMemo(()=>catalog.places.filter(p=>(sector==='Todos'||p.sector===sector)&&(kind==='Todos'||p.kind===kind)&&(!query.trim()||normalize(`${p.name} ${p.category} ${p.summary} ${p.sector}`).includes(normalize(query.trim())))),[catalog.places,sector,kind,query]);
  const mapPlaces=useMemo(()=>{const keys=new Set([selectedKey,spotlight?.key,...highlightedKeys,previewRoute?.destination_key,previewRoute?.candidate_stop_key,...suggestions.map(s=>s.place.key),...(route?.stops.map(p=>p.key)??[]),route?.destination.key]);return catalog.places.filter(p=>visible.includes(p)||keys.has(p.key));},[visible,catalog.places,selectedKey,spotlight,highlightedKeys,previewRoute,suggestions,route]);
  const clearStepTimers=useCallback(()=>{for(const t of stepTimers.current)clearTimeout(t);stepTimers.current=[];},[]);
  const clearMapHighlights=useCallback(()=>{setSpotlight(null);setHighlightedKeys([]);setPreviewRoute(null);},[]);
  const stopAudio=useCallback(()=>{voiceAbort.current?.abort();voiceAbort.current=null;audio.current?.pause();audio.current=null;if(audioUrl.current)URL.revokeObjectURL(audioUrl.current);audioUrl.current='';setSpeaking(false);},[]);
  const clearRoute=useCallback(()=>{routeAbort.current?.abort();routeAbort.current=null;stopAudio();setRoute(null);setRequest(null);setSuggestions([]);setNarration({text:'',id:'',mode:'basico'});setRouteError('');setBusy(false);setSuggesting(false);setQr(false);setVoiceError('');},[stopAudio]);
  const reset=useCallback((reason?:'TIMEOUT_INACTIVIDAD'|'RESET_MANUAL')=>{if(reason){track(reason,undefined,{panel:'map_hud'});rotateSessionKey();}if(welcomeTimer.current){clearTimeout(welcomeTimer.current);welcomeTimer.current=null;}clearStepTimers();clearRoute();chatAbort.current?.abort();chatAbort.current=null;setSelectedKey(null);setSector('Todos');setKind('Todos');setQuery('');setList(true);setPanelOpen(false);setPanelTab('places');setProfile('walking');setMessages([]);setChatInput('');setChatBusy(false);setKeyboard(null);setAssistantOpen(false);setAssistantEntries([]);setQuickReplies([]);setJourney(null);clearMapHighlights();setAssistantMood('idle');setAssistantNarrationId('');setMapView('nearby');setWelcomeLeaving(false);setWelcome(true);setResetKey(n=>n+1);},[clearMapHighlights,clearRoute,clearStepTimers]);
  const startExplore=useCallback((openAssistant=false)=>{
    if(welcomeLeaving)return;
    if(welcomeTimer.current){clearTimeout(welcomeTimer.current);welcomeTimer.current=null;}
    if(openAssistant){setPanelOpen(false);setAssistantOpen(true);setKeyboard(isMobileViewport()?null:'chat');window.setTimeout(()=>document.getElementById('quibar-dock-input')?.focus(),0);}
    if(prefersReducedMotion()){setWelcomeLeaving(false);setWelcome(false);return;}
    setWelcomeLeaving(true);
    welcomeTimer.current=setTimeout(()=>{welcomeTimer.current=null;setWelcome(false);setWelcomeLeaving(false);},320);
  },[welcomeLeaving]);

  useEffect(()=>{alive.current=true;const controller=new AbortController();let inFlight=false;async function refresh(){if(inFlight||document.hidden)return;inFlight=true;try{const response=await fetch('/api/quibar/places',{signal:controller.signal,cache:'no-store'});if(!response.ok)throw Error();const data:Catalog=await response.json();if(!Array.isArray(data.places))throw Error();data.places=data.places.filter(p=>!('status'in p)||p.status==='Aprobado');if(!controller.signal.aborted){setCatalog(data);setError('');}}catch{if(!controller.signal.aborted){setCatalog(initial);setError('El catálogo local no está disponible. Estamos intentando reconectar.');}}finally{inFlight=false;if(!controller.signal.aborted)setReady(true);}}void refresh();const timer=setInterval(refresh,5000);return()=>{alive.current=false;if(welcomeTimer.current){clearTimeout(welcomeTimer.current);welcomeTimer.current=null;}clearStepTimers();controller.abort();clearInterval(timer);routeAbort.current?.abort();chatAbort.current?.abort();voiceAbort.current?.abort();audio.current?.pause();if(audioUrl.current)URL.revokeObjectURL(audioUrl.current);};},[clearStepTimers]);

  useEffect(()=>{if(!ready)return;const current=new Map(catalog.places.map(p=>[p.key,p]));if(selectedKey&&!current.has(selectedKey))setSelectedKey(null);if(spotlight&&!current.has(spotlight.key))setSpotlight(null);if(previewRoute&&(!current.get(previewRoute.destination_key)?.located||!current.get(previewRoute.candidate_stop_key)?.located))setPreviewRoute(null);if(journey?.destination_key&&!current.has(journey.destination_key))setJourney(null);if(request&&[request.destination,...request.stops].some(key=>!current.get(key)?.located)){clearRoute();setRouteError('Un lugar cambió o ya no está disponible. Selecciona otro destino.');}else if(route&&[route.destination,...route.stops,...suggestions.map(s=>s.place)].some(old=>JSON.stringify(current.get(old.key))!==JSON.stringify(old))){clearRoute();setRouteError('La información de un lugar cambió. Vuelve a calcular el recorrido.');}else if(route&&(route.origin.latitude!==catalog.station.latitude||route.origin.longitude!==catalog.station.longitude)){clearRoute();setRouteError('La ubicación del tótem cambió. Vuelve a calcular la ruta.');}setSuggestions(s=>s.filter(p=>current.get(p.place.key)?.located));setMessages(m=>m.filter(message=>message.keys.every(k=>current.has(k))));setAssistantEntries(e=>e.filter(entry=>!entry.placeKey||current.has(entry.placeKey)));},[catalog,ready]);

  useEffect(()=>{if(welcome&&!welcomeLeaving)return;let timer:ReturnType<typeof setTimeout>;const restart=()=>{clearTimeout(timer);timer=setTimeout(()=>reset('TIMEOUT_INACTIVIDAD'),60000);};for(const type of ['pointerdown','keydown','input','touchstart'])window.addEventListener(type,restart);restart();return()=>{clearTimeout(timer);for(const type of ['pointerdown','keydown','input','touchstart'])window.removeEventListener(type,restart);};},[reset,welcome,welcomeLeaving]);

  function selectPlace(place:Place){clearStepTimers();clearMapHighlights();setSelectedKey(place.key);setPanelOpen(true);setPanelTab('places');setKeyboard(null);setVoiceError('');track('CLICK_FICHA',place.kind==='business'?place.id:undefined,{placeKey:place.key,panel:'places'});}

  async function json<T>(path:string,body:unknown,signal:AbortSignal):Promise<T>{const response=await fetch('/api/quibar'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal,cache:'no-store'});if(!response.ok){const data=await response.json().catch(()=>({}));throw Error(typeof data.detail==='string'?data.detail:'No pudimos completar la solicitud. Vuelve a intentar.');}return response.json();}

  async function calculate(data:RouteRequest){
    clearStepTimers();clearMapHighlights();routeAbort.current?.abort();routeAbort.current=null;
    setRouteError('');setBusy(true);setPanelOpen(true);setPanelTab('route');setKeyboard(null);
    const controller=new AbortController();routeAbort.current=controller;
    const timeout=setTimeout(()=>controller.abort(),25000);
    const sk=getSessionKey();
    try{
      const result=await json<Route>('/routes',{...data,session_key:sk},controller.signal);
      if(routeAbort.current!==controller)return;
      stopAudio();setQr(false);setVoiceError('');setSuggestions([]);setRoute(result);setRequest(data);setProfile(result.profile);
      setNarration({text:result.text,id:result.narration_id,mode:'basico'});setBusy(false);setSuggesting(true);
      let options=await json<{suggestions:Suggestion[];text:string;narration_id:string}>('/routes/suggestions',{...data,session_key:sk},controller.signal);
      if(routeAbort.current!==controller)return;
      let suggestionProfile:RouteRequest['profile']=data.profile;
      let assistantSuggestions=options.suggestions;
      let assistantNarration=options.narration_id||'';
      if(!options.suggestions.length&&data.profile==='walking'){
        try{
          const drivingOptions=await json<{suggestions:Suggestion[];text:string;narration_id:string}>('/routes/suggestions',{...data,profile:'driving',session_key:sk},controller.signal);
          if(routeAbort.current!==controller)return;
          if(drivingOptions.suggestions.length){
            assistantSuggestions=drivingOptions.suggestions;
            assistantNarration=drivingOptions.narration_id||assistantNarration;
            suggestionProfile='driving';
          }
        }catch{/* Sin sugerencias adicionales en vehículo */}
      }
      setSuggestions(options.suggestions);
      setNarration({text:options.text,id:options.narration_id,mode:'basico'});
      setSuggesting(false);
      if(assistantSuggestions.length){
        if(options.suggestions.length){
          const fallback=result.text+' En el camino puedes conocer '+options.suggestions.map(p=>p.place.name).join(', ')+'. Añade una parada si te interesa.';
          setNarration({text:options.text||fallback,id:options.narration_id,mode:'basico'});
        }
        const routeCats=new Set([result.destination.category,...result.stops.map(s=>s.category)]);
        const freshSuggestions=assistantSuggestions.filter(s=>!routeCats.has(s.place.category));
        const closest=[...freshSuggestions].sort((a,b)=>a.extra_duration_s-b.extra_duration_s)[0];
        if(closest){
          const extraMin=Math.max(1,Math.round(closest.extra_duration_s/60));
          const rawPitch=(closest.place.summary||'').trim().replace(/\s+/g,' ');
          const firstSent=rawPitch.split(/(?<=[.!?])\s+/)[0]??rawPitch;
          const pitch=firstSent.length<=145?firstSent:firstSent.slice(0,145).replace(/\s+\S*$/,'')+'…';
          const switchedToDriving=suggestionProfile==='driving'&&data.profile==='walking';
          const text=switchedToDriving
            ?`¡Mira! En vehículo tienes muy cerca de camino «${closest.place.name}» (${closest.place.category}, +${extraMin} min)${pitch?`: ${pitch}`:''} ¿Cambiamos a vehículo y lo sumamos como parada?`
            :`¡Mira! De camino tienes muy cerca «${closest.place.name}» (${closest.place.category}, +${extraMin} min)${pitch?`: ${pitch}`:''} ¿Lo sumamos como parada?`;
          setAssistantEntries(e=>[...e,{id:`a-${++entrySeq.current}`,role:'assistant',text,placeKey:closest.place.key,action:'suggest_stop'}]);
          setQuickReplies([
            {label:switchedToDriving?`Sumar «${closest.place.name}» (+${extraMin} min, en vehículo)`:`Sumar «${closest.place.name}» (+${extraMin} min)`,kind:'confirm_stop',place_key:closest.place.key,stop_order:closest.stop_order},
            {label:`Ver ficha de ${closest.place.name}`,kind:'open_place',place_key:closest.place.key},
          ]);
          setJourney({destination_key:data.destination,stops:data.stops,profile:suggestionProfile,suggested_keys:[closest.place.key],rejected_keys:[]});
          setAssistantMood('presenting');setAssistantNarrationId(assistantNarration);setAssistantOpen(true);
        }
        if(options.suggestions.length){
          try{
            const spoken=await json<{text:string;narration_id:string;mode:string}>('/routes/narration',{...data,session_key:sk,suggestions:options.suggestions.map(p=>p.place.key)},controller.signal);
            if(routeAbort.current===controller){stopAudio();setNarration({text:spoken.text,id:spoken.narration_id,mode:spoken.mode});}
          }catch{/* The route and deterministic suggestions remain available. */}
        }
      }
    }catch(e){
      if(routeAbort.current===controller){setRouteError(controller.signal.aborted?'El cálculo tardó demasiado. Intenta nuevamente.':(e as Error).message);}
    }finally{
      clearTimeout(timeout);
      if(routeAbort.current===controller){setBusy(false);setSuggesting(false);}
    }
  }

  async function listen(customId?:string){const targetId=customId??narration.id;if(speaking){stopAudio();return;}if(!targetId)return;stopAudio();setVoiceError('');setSpeaking(true);const controller=new AbortController();voiceAbort.current=controller;try{const response=await fetch('/api/quibar/routes/speech',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({narration_id:targetId,session_key:getSessionKey()}),signal:controller.signal});if(!response.ok)throw Error();const blob=await response.blob();if(voiceAbort.current!==controller)return;audioUrl.current=URL.createObjectURL(blob);audio.current=new Audio(audioUrl.current);audio.current.onended=stopAudio;audio.current.onerror=()=>{stopAudio();setVoiceError('No pudimos reproducir la voz. Puedes leer el mensaje.');};await audio.current.play();}catch{if(!controller.signal.aborted){stopAudio();setVoiceError('La voz no está disponible. Puedes seguir leyendo y usando el mapa.');}}}

  function focusPlaceOnMap(placeKey:string){const target=catalog.places.find(p=>p.key===placeKey);if(!target)return;setSpotlight({key:target.key,label:target.name,role:'destination'});setAssistantMood('pointing');}

  function handleQuickReply(chip:QuickReply){
    if(chip.kind==='prompt'){void ask(chip.query??chip.label);return;}
    if(chip.kind==='open_place'&&chip.place_key){const target=catalog.places.find(p=>p.key===chip.place_key);if(target){setAssistantOpen(false);clearMapHighlights();selectPlace(target);}return;}
    if(chip.kind==='confirm_stop'){
      const destination=journey?.destination_key??previewRoute?.destination_key;
      const stops=chip.stop_order??previewRoute?.stop_order??[];
      const stopProfile=journey?.profile??previewRoute?.profile??profile;
      if(destination){
        const stopPlace=chip.place_key?catalog.places.find(p=>p.key===chip.place_key):null;
        if(stopPlace)track('PARADA_CONFIRMADA',stopPlace.kind==='business'?stopPlace.id:undefined,{placeKey:stopPlace.key,panel:'chat',profile:stopProfile});
        clearStepTimers();clearMapHighlights();setAssistantOpen(false);setAssistantMood('happy');
        void calculate({destination,profile:stopProfile,stops});
      }
      return;
    }
    if(chip.kind==='confirm_route'){
      const destination=chip.place_key??journey?.destination_key;
      if(destination){clearStepTimers();clearMapHighlights();setAssistantOpen(false);setAssistantMood('happy');void calculate({destination,profile,stops:[]});}
    }
  }

  async function ask(textOverride?:string){
    const text=(textOverride??chatInput).trim();
    if(!text||chatBusy)return;
    clearStepTimers();
    chatAbort.current?.abort();
    const controller=new AbortController();
    chatAbort.current=controller;
    const userEntryId=`u-${++entrySeq.current}`;
    setMessages(m=>[...m,{role:'user',text,keys:[]}]);
    setAssistantEntries(e=>[...e,{id:userEntryId,role:'user',text}]);
    setQuickReplies([]);
    setChatInput('');
    setChatBusy(true);
    setKeyboard(null);
    const timeout=setTimeout(()=>controller.abort(),25000);
    try{
      const data=await json<ChatApiResponse>('/chat',{
        query:text,
        scope:'circuit',
        session_key:getSessionKey(),
        context_ids:messages.at(-1)?.keys??[],
        history:messages.slice(-4).map(m=>({role:m.role,content:m.text.slice(0,300)})),
        journey:journey?{...journey,profile}:null,
      },controller.signal);
      if(chatAbort.current!==controller)return;
      setMessages(m=>[...m,{role:'assistant',text:data.reply,keys:data.matches.map(p=>p.id)}]);
      if(data.journey!==undefined)setJourney(data.journey);
      setAssistantNarrationId(data.narration_id??'');
      const steps=data.steps?.length?data.steps:[{text:data.reply,focus_place_key:data.matches[0]?.id??null,highlight_keys:data.matches.map(m=>m.id),action:'info' as const,mood:'presenting' as const}];
      const applyStep=(step:typeof steps[number],isLast:boolean)=>{
        const entryId=`a-${++entrySeq.current}`;
        setAssistantEntries(e=>[...e,{id:entryId,role:'assistant',text:step.text,placeKey:step.focus_place_key,action:step.action}]);
        setAssistantMood(step.mood);
        if(step.focus_place_key){
          const target=catalog.places.find(p=>p.key===step.focus_place_key);
          setSpotlight({key:step.focus_place_key,label:target?.name,role:step.action==='suggest_stop'||step.action==='preview_detour'?'stop':'destination'});
        }
        setHighlightedKeys(step.highlight_keys?.length?step.highlight_keys:step.focus_place_key?[step.focus_place_key]:[]);
        if(isLast){
          setPreviewRoute(data.route_preview??null);
          setQuickReplies(data.quick_replies??[]);
        }
      };
      if(steps.length===1||prefersReducedMotion()){
        setPreviewRoute(null);
        steps.forEach((step,idx)=>applyStep(step,idx===steps.length-1));
      }else{
        setPreviewRoute(null);
        applyStep(steps[0],false);
        steps.slice(1).forEach((step,offset)=>{
          const timer=setTimeout(()=>{
            if(alive.current)applyStep(step,offset===steps.length-2);
          },(offset+1)*1300);
          stepTimers.current.push(timer);
        });
      }
    }catch{
      if(chatAbort.current===controller){
        const fallback='Puedes seguir explorando los lugares del mapa mientras recuperamos la conexión con Quíbar.';
        setMessages(m=>[...m,{role:'assistant',text:fallback,keys:[]}]);
        setAssistantEntries(e=>[...e,{id:`a-${++entrySeq.current}`,role:'assistant',text:fallback,action:'info'}]);
      }
    }finally{
      clearTimeout(timeout);
      if(chatAbort.current===controller)setChatBusy(false);
    }
  }

  const welcomeBlocking=welcome&&!welcomeLeaving;
  return <main className="map-app">
    {welcome&&<WelcomeScreensaver placeCount={catalog.places.length} leaving={welcomeLeaving} onExplore={()=>startExplore(false)} onAskQuibar={()=>startExplore(true)}/>}
    <header className="map-header" inert={welcomeBlocking||undefined}>
      <div className="map-heading">
        <h1>Explora con Quíbar</h1>
        <p>Comercios, miradores y rutas locales</p>
      </div>
      <div className="map-header-actions">
        <button type="button" className="map-reset" aria-label="Volver al inicio" onClick={()=>reset('RESET_MANUAL')}><RotateCcw size={18}/><span>Volver al inicio</span></button>
        <a href="/" className="map-brand" aria-label="Colbún inicio"><img src="/brand/colbun-imagotipo.svg" alt="Colbún, Transforma, Impulsa, Sueña" className="map-brand-logo"/></a>
      </div>
    </header>
    <div className="colbun-ribbon" aria-hidden="true"/>

    <div className="explore-layout" inert={welcomeBlocking||undefined}>
      <section className="map-workspace" aria-label="Explorar el circuito">
        <div className="map-canvas">
          <Suspense fallback={<div className="map-loading" role="status">Preparando el mapa del circuito…</div>}>
            <TerritoryMap catalog={catalog} places={mapPlaces} selected={selectedKey} route={route} suggested={suggestions.map(p=>p.place.key)} spotlight={spotlight} highlighted={highlightedKeys} previewRoute={previewRoute} resetKey={resetKey} view={mapView} onSelect={selectPlace}/>
          </Suspense>

          <div className="map-hud-top">
            <div className="map-toolbar">
              <label className="map-search">
                <Search size={20}/>
                <span className="sr-only">Buscar lugares</span>
                <input inputMode={isMobileViewport()?'search':'none'} maxLength={150} aria-label="Buscar lugares" value={query} onChange={e=>{clearMapHighlights();setQuery(e.target.value);}} onFocus={()=>{if(!isMobileViewport())setKeyboard('search');}} placeholder="Busca un lugar o algo que hacer…"/>
                {query&&<button type="button" aria-label="Borrar búsqueda" onClick={()=>setQuery('')}><X size={18}/></button>}
              </label>
              <button type="button" className="list-toggle" aria-pressed={panelOpen&&panelTab==='places'} onClick={()=>{if(!panelOpen||panelTab!=='places'){setList(true);setPanelOpen(true);setPanelTab('places');}else setPanelOpen(false);}}>
                <List size={19}/><span>Lugares</span>
              </button>
              <button type="button" className="map-overview" onClick={()=>{setMapView('circuit');setResetKey(n=>n+1);}}>
                <Compass size={18}/><span>Ver circuito</span>
              </button>
              <button type="button" className="map-center" aria-label="Centrar mapa" onClick={()=>{setMapView('nearby');setResetKey(n=>n+1);}}>
                <LocateFixed size={18}/><span>Centrar mapa</span>
              </button>
            </div>
            <div className="sector-tabs" aria-label="Filtrar por sector">
              {['Todos',...sectors].map(s=><button type="button" key={s} aria-label={s==='Todos'?'Todo el circuito':s} aria-pressed={s===sector} onClick={()=>{clearMapHighlights();setSector(s);setKeyboard(null);if(s!=='Todos')track('FILTRO_SECTOR',undefined,{panel:'map_hud'});}}>{s==='Todos'?<><span className="sector-long">Todo el circuito</span><span className="sector-short">Todos</span></>:s}</button>)}
            </div>
          </div>

          <WeatherCard/>

          {!panelOpen&&<button type="button" className="panel-reopen" aria-label="Abrir panel de exploración" onClick={()=>setPanelOpen(true)}>
            <PanelRightOpen size={18}/><span>Explorar</span>
          </button>}

          <QuibarAssistant
            key={resetKey}
            open={assistantOpen}
            thinking={chatBusy || busy || suggesting}
            speaking={speaking}
            routeReady={!!route}
            selected={!!selected}
            mood={assistantMood}
            hidden={welcomeBlocking || qr || (keyboard === 'search')}
            keyboardOpen={keyboard === 'chat'}
            ready={ready}
            disabled={!!error}
            entries={assistantEntries}
            quickReplies={quickReplies}
            places={catalog.places}
            input={chatInput}
            narrationId={assistantNarrationId}
            onInputChange={setChatInput}
            onFocusKeyboard={() => setKeyboard('chat')}
            onSend={(text) => void ask(text)}
            onQuickReply={handleQuickReply}
            onFocusPlace={focusPlaceOnMap}
            onListen={() => void listen(assistantNarrationId)}
            onToggle={(nextOpen) => {
              setAssistantOpen(nextOpen);
              if (nextOpen) {
                setPanelOpen(false);
                setKeyboard(null);
              }
            }}
          />

          <div className="map-footer">
            <span><MapPin size={14}/> Circuito Angostura</span>
            <span>Reinicio automático en 60 s</span>
          </div>
        </div>
      </section>

      <aside className={`explore-panel ${panelOpen?'is-open':'is-collapsed'}`} aria-label="Lugares y rutas del circuito" aria-hidden={!panelOpen} inert={!panelOpen||undefined}>
        <div className="guide-intro">
          <img className="guide-watermark" src="/brand/colbun-isotipo.svg" alt="" aria-hidden="true"/>
          <div className="guide-intro-copy">
            <h2>{route?'Tu recorrido activo':selected?selected.name:'Lugares del circuito'}</h2>
            <p>{route?'Paradas, tiempos estimados y QR para el celular.':selected?'Ficha verificada y opciones para llegar.':'Explora la lista o toca un pin en el mapa.'}</p>
          </div>
          <button type="button" className="panel-close-btn" aria-label="Ocultar panel" onClick={()=>setPanelOpen(false)}><PanelRightClose size={20}/></button>
        </div>

        <div className="panel-tabs" role="tablist" aria-label="Secciones del panel" onKeyDown={e=>{const order:PanelTab[]=['places','route'];const idx=order.indexOf(panelTab);const next=e.key==='ArrowRight'?order[(idx+1)%order.length]:e.key==='ArrowLeft'?order[(idx+order.length-1)%order.length]:e.key==='Home'?order[0]:e.key==='End'?order[order.length-1]:null;if(next){e.preventDefault();setPanelTab(next);document.getElementById('tab-'+next)?.focus();}}}>
          <button type="button" id="tab-places" role="tab" aria-selected={panelTab==='places'} aria-controls="panel-tab-places" tabIndex={panelTab==='places'?0:-1} onClick={()=>setPanelTab('places')}><ColbunMapIcon size={17}/><span>Lugares</span></button>
          <button type="button" id="tab-route" role="tab" aria-selected={panelTab==='route'} aria-controls="panel-tab-route" tabIndex={panelTab==='route'?0:-1} onClick={()=>setPanelTab('route')}><Navigation size={16}/><span>Ruta{route?' activa':''}</span></button>
        </div>

        <div className="panel-scroll" role="tabpanel" id={`panel-tab-${panelTab}`} aria-labelledby={`tab-${panelTab}`}>
          {error&&<p role="alert" className="travel-error">{error}</p>}
          {routeError&&<p role="alert" className="travel-error">{routeError}</p>}

          {panelTab==='places'&&(selected?<section className="place-detail">
            <button type="button" className="text-button" onClick={()=>{setSelectedKey(null);}}><ArrowLeft size={18}/> Todos los lugares</button>
            {selected.photos?.[0]&&<img className="place-photo" src={selected.photos[0].url} alt={selected.photos[0].alt} loading="lazy" decoding="async"/>}
            <div className="place-detail-header">
              {selected.logo_url&&<img className="place-detail-logo" src={selected.logo_url} alt={`Logotipo de ${selected.name}`} loading="lazy" decoding="async"/>}
              <div>
                <h2>{selected.name}</h2>
                <span className="place-category">{selected.category}, {selected.sector||selected.commune}</span>
              </div>
            </div>
            {selected.demo&&<span className="demo-label">{selected.located?selected.kind==='business'?'Ubicación de demostración · negocio ficticio':'Ubicación de demostración · lugar ficticio':'Ficha ficticia de ejemplo · ubicación pendiente'}</span>}
            <p>{selected.description}</p>
            {selected.access&&<p><strong>Acceso:</strong> {selected.access}</p>}
            {selected.area&&<p className="place-contact"><strong>Dirección</strong><br/>{selected.area}</p>}
            {selected.hours&&<p className="place-hours"><strong>{selected.demo?'Horario de ejemplo':'Horario informado'}</strong><br/>{selected.hours}</p>}
            {selected.whatsapp&&(()=>{const waDigits=selected.whatsapp.replace(/\D/g,'');return <div className="place-whatsapp-qr">
              <div className="place-whatsapp-info">
                <strong>Contacto / WhatsApp</strong>
                <span>{selected.whatsapp}</span>
                <small>Escanea el código QR con tu celular para escribir directo por WhatsApp.</small>
              </div>
              {waDigits&&<QRCodeSVG value={`https://wa.me/${waDigits}`} size={136} marginSize={3} title={`Abrir WhatsApp de ${selected.name}`}/>}
            </div>;})()}
            <div className="travel-modes" role="group" aria-label="Medio de transporte">
              <button type="button" aria-pressed={profile==='walking'} onClick={()=>{setProfile('walking');if(request)void calculate({...request,profile:'walking'});}}><Footprints size={20}/> A pie</button>
              <button type="button" aria-pressed={profile==='driving'} onClick={()=>{setProfile('driving');if(request)void calculate({...request,profile:'driving'});}}><Car size={20}/> En vehículo</button>
            </div>
            {!selected.located?<p className="travel-note">Esta ficha aún no tiene coordenadas verificadas.</p>:!catalog.station.configured?<p className="travel-note">El equipo debe configurar la ubicación del tótem para mostrar cómo llegar.</p>:<>
              {route&&request&&selected.key!==route.destination.key&&!request.stops.includes(selected.key)&&request.stops.length<3&&<button type="button" className="travel-primary" disabled={busy} onClick={()=>{track('PARADA_CONFIRMADA',selected.kind==='business'?selected.id:undefined,{placeKey:selected.key,panel:'places',profile:request.profile});void calculate({...request,stops:[...request.stops,selected.key]});}}><Plus size={20}/>{busy?'Calculando recorrido…':'Añadir como parada'}</button>}
              <button type="button" className="travel-primary" disabled={busy} onClick={()=>void calculate({destination:selected.key,profile,stops:[]})}><Navigation size={20}/>{busy?'Calculando recorrido…':route?(selected.key===route.destination.key?'Recalcular ruta directa':'Cambiar destino'):'Cómo llegar'}<ArrowRight size={19}/></button>
              {route&&<button type="button" className="text-button" onClick={()=>setPanelTab('route')}><Navigation size={16}/> Volver a tu ruta activa</button>}
            </>}
          </section>:<>
            <div className="kind-tabs" role="group" aria-label="Tipo de lugar">
              {[['Todos','Todos'],['business','Comercios'],['interest','Atractivos']].map(([v,label])=><button type="button" key={v} aria-pressed={kind===v} onClick={()=>{clearMapHighlights();setKind(v);}}>{label}</button>)}
            </div>
            {!ready?<p role="status">Cargando lugares del circuito…</p>:list&&<section className="places-list" aria-label="Lista de lugares">
              <div className="places-count">{visible.length} {visible.length===1?'lugar':'lugares'} para descubrir</div>
              {visible.map(p=>{const Icon=placeIconComponent(p);return <button type="button" className="place-list-row" key={p.key} onClick={()=>selectPlace(p)} aria-label={'Ver ficha de '+p.name}>
                <span className={`place-list-icon ${p.kind} ${p.logo_url?'has-logo':''}`}>{p.logo_url?<img className="place-list-logo" src={p.logo_url} alt="" loading="lazy" decoding="async"/>:<Icon size={22}/>}</span>
                <span className="place-list-meta">
                  <strong>{p.name}</strong>
                  <small>{p.sector||p.commune}, {p.category}</small>
                  {p.demo&&<small className="list-demo">Ficha ficticia de ejemplo</small>}
                  {!p.located&&<small>Ubicación pendiente de verificar</small>}
                </span>
                <ChevronRight size={18}/>
              </button>;})}
              {!visible.length&&!error&&<div className="places-empty">
                <ColbunMapIcon size={36}/>
                <h3>{query?'No encontramos ese lugar':'El circuito se está preparando'}</h3>
                <p>{query?'Prueba otra búsqueda o cambia los filtros.':'El equipo está incorporando comercios y atractivos con ubicaciones verificadas.'}</p>
                {(query||sector!=='Todos'||kind!=='Todos')&&<button type="button" className="text-button" onClick={()=>{setQuery('');setSector('Todos');setKind('Todos');}}>Ver todos los lugares</button>}
              </div>}
            </section>}
          </>)}

          {panelTab==='route'&&(route?<section className="route-detail" aria-label="Tu recorrido">
            <div className="route-heading">
              <h3>Tu recorrido</h3>
              <button type="button" aria-label="Cerrar recorrido" onClick={()=>{clearRoute();setPanelTab('places');}}><X size={20}/></button>
            </div>
            <div className="route-stats">
              <strong>{minutes(route.duration_s)}</strong>
              <span>{route.distance_m<1000?`${route.distance_m} m`:`${(route.distance_m/1000).toFixed(1)} km`}, {route.profile==='walking'?'a pie':'en vehículo'}</span>
            </div>
            <div className="travel-modes" role="group" aria-label="Cambiar medio de transporte">
              <button type="button" aria-pressed={route.profile==='walking'} disabled={busy} onClick={()=>{setProfile('walking');if(request&&route.profile!=='walking')void calculate({...request,profile:'walking'});}}><Footprints size={20}/> A pie</button>
              <button type="button" aria-pressed={route.profile==='driving'} disabled={busy} onClick={()=>{setProfile('driving');if(request&&route.profile!=='driving')void calculate({...request,profile:'driving'});}}><Car size={20}/> En vehículo</button>
            </div>
            <p className="route-disclaimer">{route.notice}</p>
            {(route.destination.demo||route.stops.some(p=>p.demo))&&<p className="travel-note">Recorrido de demostración: incluye lugares ficticios.</p>}
            <ol className="route-stops">
              <li><span className="stop-dot">O</span>{route.origin.name}</li>
              {route.stops.map((p,i)=><li key={p.key}><span className="stop-dot">{i+1}</span>{p.name}<button type="button" aria-label={'Quitar parada '+p.name} onClick={()=>{if(request){track('PARADA_REMOVIDA',p.kind==='business'?p.id:undefined,{placeKey:p.key,panel:'route',profile:request.profile});void calculate({...request,stops:request.stops.filter(key=>key!==p.key)});}}}><X size={18}/></button></li>)}
              <li><span className="stop-dot">D</span>{route.destination.name}</li>
            </ol>
            <details className="route-directions">
              <summary>Ver indicaciones paso a paso</summary>
              <ol>{route.maneuvers.map((m,i)=><li key={i}>{m.instruction}</li>)}</ol>
            </details>
            <button type="button" className="travel-primary" onClick={()=>{setQr(v=>!v);if(!qr)track('QR_MOSTRADO',route.destination.kind==='business'?route.destination.id:undefined);}}>{qr?<X size={20}/>:<Navigation size={20}/>} {qr?'Cerrar código':'Llevar recorrido al celular'}</button>
            {qr&&<div className="route-qr"><QRCodeSVG value={routeUrl(route)} size={210} marginSize={4} title="Abrir recorrido con paradas en Google Maps"/><p>Escanea con la cámara. Google Maps recalculará el recorrido y puede necesitar conexión.</p></div>}
            <div className="quibar-route-message" aria-live="polite"><Sparkles size={20}/><p>{narration.text}</p></div>
            <button type="button" className="listen-button" disabled={!narration.id} onClick={()=>void listen()}>{speaking?<Square size={18}/>:<Volume2 size={20}/>} {speaking?'Detener voz':'Escuchar a Quíbar'}</button>
            {voiceError&&<p role="status" className="travel-note">{voiceError}</p>}
            <div className="suggestion-heading">
              <h3>También en tu camino</h3>
              {suggesting&&<p role="status">Comprobando accesos y desvíos…</p>}
            </div>
            {!suggesting&&!suggestions.length&&<>
              <p className="travel-note">{route.stops.length===3?'Ya elegiste las tres paradas que puedes llevar al celular.':'No hay otras paradas verificadas dentro del desvío permitido para este recorrido.'}</p>
              {route.profile==='walking'&&request&&route.stops.length<3&&<button type="button" className="text-button" onClick={()=>{setProfile('driving');void calculate({...request,profile:'driving'});}}><Car size={16}/> Ver paradas en vehículo</button>}
            </>}
            {suggestions.map(s=><article className="route-suggestion" key={s.place.key}>
              <h4>{s.place.name}</h4>
              {s.place.demo&&<span className="demo-label">{s.place.kind==='business'?'Negocio ficticio de demostración':'Lugar ficticio de demostración'}</span>}
              <span>{s.place.category}, {s.place.sector}</span>
              <p>{s.place.summary}</p>
              <button type="button" disabled={busy} onClick={()=>{if(request){track('PARADA_CONFIRMADA',s.place.kind==='business'?s.place.id:undefined,{placeKey:s.place.key,panel:'route',profile:request.profile});void calculate({...request,stops:s.stop_order});}}}><Plus size={18}/> Añadir parada <small>+{minutes(s.extra_duration_s)}</small></button>
            </article>)}
          </section>:<div className="places-empty">
            <Navigation size={34}/>
            <h3>{busy?'Calculando tu ruta…':'Sin ruta activa'}</h3>
            <p>{busy?'Buscamos el mejor camino por el circuito.':'Selecciona un comercio o atractivo en Lugares y toca Cómo llegar para trazar el recorrido.'}</p>
            {!busy&&<button type="button" className="text-button" onClick={()=>setPanelTab('places')}><ArrowLeft size={16}/> Ir a Lugares</button>}
          </div>)}
        </div>
        <div className="panel-assistant-footer">
          <button type="button" className="panel-ask-quibar" onClick={()=>{setPanelOpen(false);setAssistantOpen(true);setKeyboard(null);}}>
            <Sparkles size={17}/><span>¿Prefieres preguntarle a Quíbar?</span><ArrowRight size={16}/>
          </button>
        </div>
      </aside>
    </div>

    {keyboard&&<TouchKeyboard
      title={keyboard==='search'?'Buscar un lugar':'Pregúntale a Quíbar'}
      submitLabel={keyboard==='chat'?'Preguntar':'Ver resultados'}
      onKey={(char)=>{const setter=keyboard==='search'?setQuery:setChatInput;setter(s=>s+char);}}
      onBackspace={()=>{const setter=keyboard==='search'?setQuery:setChatInput;setter(s=>s.slice(0,-1));}}
      onSubmit={()=>{if(keyboard==='chat')void ask();else setKeyboard(null);}}
      onClose={()=>setKeyboard(null)}
    />}
  </main>;
}
