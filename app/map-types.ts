export const sectors = ['Santa Bárbara', 'Huequecura', 'Ralco', 'Quilaco'] as const;
export type Place = { key: string; id: string; kind: 'business' | 'interest'; name: string; category: string; visual?: string; logo_url?: string | null; commune: string; sector: string; summary: string; description: string; latitude: number | null; longitude: number | null; located: boolean; demo: boolean; hours: string; area: string; access?: string; whatsapp?: string; photos: {url: string; alt: string}[] };
export type Station = {name: string; configured: boolean; latitude: number | null; longitude: number | null};
export type Catalog = {places: Place[]; sectors: string[]; bounds: number[]; station: Station};
export type RouteRequest = {destination: string; profile: 'walking' | 'driving'; stops: string[]};
export type Suggestion = {place: Place; extra_duration_s: number; stop_order: string[]};
export type Route = {geometry: {type: 'LineString'; coordinates: [number, number][]}; distance_m: number; duration_s: number; maneuvers: {instruction:string; distance_m:number; duration_s:number}[]; origin: Station; destination: Place; stops: Place[]; profile: 'walking' | 'driving'; text: string; narration_id: string; notice: string};
export type JourneyState = {destination_key: string | null; stops: string[]; profile: 'walking' | 'driving'; suggested_keys: string[]; rejected_keys: string[]};
export type AssistantMood = 'idle' | 'presenting' | 'pointing' | 'happy';
export type AssistantStep = {text: string; focus_place_key: string | null; highlight_keys: string[]; action: 'focus_place' | 'show_route' | 'suggest_stop' | 'preview_detour' | 'info'; mood: AssistantMood};
export type RoutePreview = {geometry: {type: 'LineString'; coordinates: [number, number][]}; distance_m: number; duration_s: number; extra_duration_s: number; destination_key: string; candidate_stop_key: string; stop_order: string[]; profile: 'walking' | 'driving'};
export type QuickReply = {label: string; kind: 'prompt' | 'confirm_stop' | 'confirm_route' | 'open_place'; query?: string | null; place_key?: string | null; stop_order?: string[] | null};
export type ChatApiResponse = {reply: string; matches: {id: string; name: string; category: string; commune: string}[]; mode: 'ia_local' | 'basico'; elapsed_ms: number; steps?: AssistantStep[]; route_preview?: RoutePreview | null; quick_replies?: QuickReply[]; journey?: JourneyState | null; narration_id?: string | null};
export type MapSpotlight = {key: string; label?: string; role?: 'destination' | 'stop'};
export const minutes = (seconds: number) => `${Math.max(1, Math.round(seconds / 60))} min`;
export function routeUrl(route: Route) {
  const params = new URLSearchParams({api:'1',origin:`${route.origin.latitude},${route.origin.longitude}`,destination:`${route.destination.latitude},${route.destination.longitude}`,travelmode:route.profile});
  if (route.stops.length) params.set('waypoints',route.stops.map(p=>`${p.latitude},${p.longitude}`).join('|'));
  return `https://www.google.com/maps/dir/?${params}`;
}
