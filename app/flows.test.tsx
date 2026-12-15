import { afterEach, expect, test, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import Home from "./page";
import Admin from "./admin";
import { BusinessLocation } from "./business-detail";
import { routeUrl } from "./map-types";
import { asBusiness } from "./data";

vi.mock("./territory-map", () => ({ default: ({ view, resetKey, spotlight, highlighted, previewRoute }: { view: string; resetKey: number; spotlight?: { key: string } | null; highlighted?: string[]; previewRoute?: { candidate_stop_key: string } | null }) => <div aria-label="Mapa del circuito" data-view={view} data-reset-key={resetKey} data-spotlight={spotlight?.key ?? ""} data-highlighted={(highlighted ?? []).join(",")} data-preview-stop={previewRoute?.candidate_stop_key ?? ""} /> }));
vi.mock("leaflet", () => ({ default: {
  map: () => { const map = { setView: () => map, setMinZoom: () => map, setMaxZoom: () => map, invalidateSize: () => {}, remove: () => {} }; return map; },
  circleMarker: () => ({ addTo: () => {} }),
  tileLayer: () => { const layer = { on: () => layer, addTo: () => layer }; return layer; },
} }));
const record = { id: "sample", name: "Ficha aprobada", category: "Gastronomía" as const, commune: "Quilaco" as const,
  area: "Centro de Quilaco", summary: "Una ficha de prueba", description: "Descripción del negocio de prueba",
  offerings: ["Café"], hours: "09:00–18:00", keywords: "café", visual: "coffee", status: "Aprobado" as const,
  demo: true, latitude: null, longitude: null, whatsapp: "", featured: false, photos: [], legal_name: "", tax_id: "" };
const response = (data: unknown, status = 200) => Promise.resolve(new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } }));
function renderKioskMap() {
  render(<Home />);
  fireEvent.click(screen.getByRole("button", { name: /Explorar el mapa/ }));
}
afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

const place = { ...record, commune: "Santa Bárbara", sector: "Huequecura", key: "business:sample", kind: "business", located: true, demo: false, latitude: -37.74, longitude: -71.89 };
const station = { name: "Tótem sintético", configured: true, latitude: -37.67, longitude: -72.02 };
const catalog = { places: [place], sectors: ["Santa Bárbara", "Huequecura", "Ralco"], bounds: [-72.2,-38.05,-71.35,-37.55], station };
const route = { geometry: { type: "LineString", coordinates: [[-72.02,-37.67],[-71.89,-37.74]] }, distance_m: 1500, duration_s: 1200, maneuvers:[{instruction:"Sigue el camino de prueba",distance_m:1500,duration_s:1200}],origin:station,destination:place,stops:[],profile:"walking",text:"Recorrido sintético para la prueba",narration_id:"test-narration",notice:"Estimación sin tráfico." };

test("el screensaver de bienvenida abre el mapa y la API caída no publica copias estáticas", async () => {
  vi.stubGlobal("fetch", vi.fn(() => response({ detail: "No disponible" }, 503)));
  render(<Home />);
  expect(screen.getByRole("dialog", { name: /Hola! Soy Quíbar/ })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: /Explorar el mapa/ }));
  expect(screen.queryByRole("dialog", { name: /Hola! Soy Quíbar/ })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Lugares" }));
  await screen.findByText(/El catálogo local no está disponible/);
  expect(screen.queryAllByRole("button", { name: /Ver ficha de/ })).toHaveLength(0);
});

test("el botón Pregúntale a Quíbar del screensaver abre directamente el asistente", async () => {
  vi.stubGlobal("fetch", vi.fn(() => response(catalog)));
  render(<Home />);
  fireEvent.click(screen.getByRole("button", { name: /Pregúntale a Quíbar/ }));
  expect(screen.queryByRole("dialog", { name: /Hola! Soy Quíbar/ })).toBeNull();
  expect(await screen.findByRole("region", { name: "Conversación interactiva con Quíbar" })).toBeTruthy();
});

test("solo se abren fichas aprobadas del circuito y las no ubicadas no ofrecen ruta", async () => {
  vi.stubGlobal("fetch", vi.fn(() => response({ ...catalog, places:[{...place, located:false,latitude:null,longitude:null},{...place,key:"hidden",name:"Ficha suspendida",status:"Suspendido"}] })));
  renderKioskMap();
  fireEvent.click(screen.getByRole("button", { name: "Lugares" }));
  await userEvent.click(await screen.findByRole("button", {name:"Ver ficha de Ficha aprobada"}));
  expect(screen.queryByText("Ficha suspendida")).toBeNull();
  expect(screen.getByText("Esta ficha aún no tiene coordenadas verificadas.")).toBeTruthy();
  expect(screen.queryByRole("button",{name:"Cómo llegar"})).toBeNull();
});

test("las paradas se sugieren automáticamente y solo se añaden al confirmar", async () => {
  const other={...place,key:"interest:other",id:"other",kind:"interest",name:"Atractivo sintético",category:"Mirador"};
  const calls: {url:string; body:unknown}[]=[];
  vi.stubGlobal("fetch",vi.fn((url:string,options:RequestInit={})=>{
    const body=options.body?JSON.parse(String(options.body)):{};calls.push({url,body});
    if(url.endsWith("/places"))return response({...catalog,places:[place,other]});
    if(url.endsWith("/suggestions"))return response({suggestions:body.stops.length?[]:[{place:other,extra_duration_s:120,stop_order:[other.key]}],text:"Una parada en el camino",narration_id:"suggestion-narration"});
    if(url.endsWith("/narration"))return response({text:"Una parada en el camino",narration_id:"narration",mode:"basico"});
    if(url.endsWith("/routes"))return response({...route,stops:body.stops.length?[other]:[]});
    return response({ok:true});
  }));
  renderKioskMap();fireEvent.click(screen.getByRole("button",{name:"Lugares"}));await userEvent.click(await screen.findByRole("button",{name:"Ver ficha de Ficha aprobada"}));
  await userEvent.click(screen.getByRole("button",{name:/Cómo llegar/}));
  const add=await screen.findByRole("button",{name:/Añadir parada/});
  expect(calls.filter(c=>c.url.endsWith("/routes"))).toHaveLength(1);
  expect((calls.find(c=>c.url.endsWith("/routes"))!.body as {stops:string[]}).stops).toEqual([]);
  await userEvent.click(add);
  await waitFor(()=>expect(calls.filter(c=>c.url.endsWith("/routes"))).toHaveLength(2));
  expect((calls.filter(c=>c.url.endsWith("/routes"))[1].body as {stops:string[]}).stops).toEqual([other.key]);
  expect(await screen.findByRole("button",{name:"Quitar parada Atractivo sintético"})).toBeTruthy();
});

test("el QR del recorrido conserva origen, modalidad y paradas", () => {
  const stops = [{...place,kind:"business"}, {...place,kind:"interest",latitude:-37.75,longitude:-71.88}, {...place,kind:"business",latitude:-37.76,longitude:-71.87}];
  const params=new URL(routeUrl({...route, geometry:{type:"LineString",coordinates:[]}, profile:"driving",stops} as Parameters<typeof routeUrl>[0])).searchParams;
  expect(params.get("origin")).toBe("-37.67,-72.02");expect(params.get("waypoints")).toBe("-37.74,-71.89|-37.75,-71.88|-37.76,-71.87");expect(params.get("travelmode")).toBe("driving");
});

test.each(["business", "interest"] as const)("un lugar ficticio de tipo %s permite demostrar la ruta y conserva su identificación", async kind => {
  const demo = { ...place, kind, key: `${kind}:sample`, demo: true };
  const demoRoute = { ...route, destination: demo, text: "Recorrido de demostración: incluye lugares ficticios." };
  vi.stubGlobal("fetch", vi.fn((url: string) => {
    if (url.endsWith("/places")) return response({ ...catalog, places: [demo] });
    if (url.endsWith("/suggestions")) return response({ suggestions: [], text: demoRoute.text });
    if (url.endsWith("/narration")) return response({ text: demoRoute.text, narration_id: "demo-narration", mode: "basico" });
    if (url.endsWith("/routes")) return response(demoRoute);
    return response({ ok: true });
  }));
  renderKioskMap();
  fireEvent.click(screen.getByRole("button", { name: "Lugares" }));
  fireEvent.click(await screen.findByRole("button", { name: "Ver ficha de Ficha aprobada" }));
  expect(screen.getByText(kind === "business" ? "Ubicación de demostración · negocio ficticio" : "Ubicación de demostración · lugar ficticio")).toBeTruthy();
  expect(screen.queryByText(/sin ubicación verificada/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Cómo llegar" }));
  const trip = await screen.findByRole("region", { name: "Tu recorrido" });
  expect(within(trip).getAllByText("Recorrido de demostración: incluye lugares ficticios.").length).toBeGreaterThan(0);
  fireEvent.click(within(trip).getByRole("button", { name: "Llevar recorrido al celular" }));
  expect(within(trip).getByTitle("Abrir recorrido con paradas en Google Maps")).toBeTruthy();
});

test("un recorrido a un destino real identifica las paradas ficticias seleccionadas", async () => {
  const stop = { ...place, key: "business:demo-stop", id: "demo-stop", name: "Parada ficticia", demo: true };
  vi.stubGlobal("fetch", vi.fn((url: string, options: RequestInit = {}) => {
    const body = options.body ? JSON.parse(String(options.body)) : {};
    if (url.endsWith("/places")) return response({ ...catalog, places: [place, stop] });
    if (url.endsWith("/suggestions")) return response({ suggestions: body.stops.length ? [] : [{ place: stop, extra_duration_s: 120, stop_order: [stop.key] }] });
    if (url.endsWith("/narration")) return response({ text: "Texto de prueba", narration_id: "demo-narration", mode: "basico" });
    if (url.endsWith("/routes")) return response({ ...route, stops: body.stops.length ? [stop] : [] });
    return response({ ok: true });
  }));
  renderKioskMap();
  fireEvent.click(screen.getByRole("button", { name: "Lugares" }));
  fireEvent.click(await screen.findByRole("button", { name: "Ver ficha de Ficha aprobada" }));
  fireEvent.click(screen.getByRole("button", { name: "Cómo llegar" }));
  const add = await screen.findByRole("button", { name: /Añadir parada/ });
  expect(screen.getByText("Negocio ficticio de demostración")).toBeTruthy();
  expect(screen.queryByText("Recorrido de demostración: incluye lugares ficticios.")).toBeNull();
  fireEvent.click(add);
  await screen.findByRole("button", { name: "Quitar parada Parada ficticia" });
  expect(screen.getByText("Recorrido de demostración: incluye lugares ficticios.")).toBeTruthy();
});

test("un operador guarda como pendiente y envía la protección CSRF", async () => {
  const account = { id: 2, name: "Operador", email: "operator@example.test", role: "Operador Territorial", csrf: "test-csrf" };
  const requests: { url: string; options: RequestInit }[] = [];
  vi.stubGlobal("fetch", vi.fn((url: string, options: RequestInit = {}) => {
    requests.push({ url, options });
    if (url.endsWith("/session")) return response(account);
    if (url.endsWith("/lookups")) return response({ communes: ["Quilaco"], categories: ["Gastronomía"] });
    if (url.endsWith("/metrics")) return response([]);
    if (url.endsWith("/businesses/sample")) return response({ ...record, status: "Pendiente" });
    return response([record]);
  }));
  render(<Admin />);
  await userEvent.click(await screen.findByRole("button", { name: /Ficha aprobada/ }));
  const status = screen.getByLabelText("Estado") as HTMLSelectElement;
  expect(status.value).toBe("Pendiente");
  expect(within(status).queryByRole("option", { name: "Aprobado" })).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Guardar ficha" }));
  await screen.findByText(/Ficha guardada/);
  const update = requests.find(req => req.options.method === "PUT")!;
  expect(new Headers(update.options.headers).get("x-csrf-token")).toBe("test-csrf");
  expect(JSON.parse(String(update.options.body)).status).toBe("Pendiente");
});

test("al verificar una ubicación enumera los campos faltantes y permite corregirlos antes de guardar", async () => {
  const saved = { ...record, status: "Pendiente", sector: "", location_source: "", location_verified: false };
  const fetchMock = vi.fn((url: string, options: RequestInit = {}) => {
    if (url.endsWith("/session")) return response({ id: 1, name: "Admin", role: "Administrador", csrf: "test-csrf" });
    if (url.endsWith("/lookups")) return response({ communes: ["Quilaco"], categories: ["Gastronomía"] });
    if (url.endsWith("/metrics")) return response([]);
    if (url.endsWith("/map")) return response({ available: false });
    if (options.method === "PUT") return response({ ...saved, ...JSON.parse(String(options.body)) });
    return response([saved]);
  });
  vi.stubGlobal("fetch", fetchMock);
  render(<Admin />);
  fireEvent.click(await screen.findByRole("button", { name: /Ficha aprobada/ }));
  fireEvent.click(screen.getByLabelText("Ubicación verificada para el mapa"));
  fireEvent.click(screen.getByRole("button", { name: "Guardar ficha" }));
  const alert = await screen.findByRole("alert");
  for (const label of ["Sector del circuito", "Fuente de ubicación", "Latitud", "Longitud"]) {
    expect(within(alert).getByRole("button", { name: `${label}: Completa este campo.` })).toBeTruthy();
    expect(screen.getByLabelText(label).getAttribute("aria-invalid")).toBe("true");
  }
  expect(document.activeElement).toBe(screen.getByLabelText("Sector del circuito"));
  expect(fetchMock.mock.calls.some(([, options]) => options?.method === "PUT")).toBe(false);
  fireEvent.click(within(alert).getByRole("button", { name: "Fuente de ubicación: Completa este campo." }));
  expect(document.activeElement).toBe(screen.getByLabelText("Fuente de ubicación"));
  fireEvent.change(screen.getByLabelText("Fuente de ubicación"), { target: { value: " abcd " } });
  expect(within(screen.getByRole("alert")).getByText("Fuente de ubicación: Escribe al menos 5 caracteres.")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Fuente de ubicación"), { target: { value: "Confirmado por el dueño" } });
  fireEvent.change(screen.getByLabelText("Sector del circuito"), { target: { value: "Santa Bárbara" } });
  fireEvent.change(screen.getByLabelText("Latitud"), { target: { value: "-37.7" } });
  fireEvent.change(screen.getByLabelText("Longitud"), { target: { value: "-71.8" } });
  fireEvent.click(screen.getByLabelText("Ubicación verificada para el mapa"));
  expect(screen.queryByRole("alert")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Guardar ficha" }));
  await screen.findByText(/Ficha guardada/);
  expect(fetchMock.mock.calls.some(([, options]) => options?.method === "PUT")).toBe(true);
});

test("una ficha nueva muestra todos los campos obligatorios vacíos", async () => {
  vi.stubGlobal("fetch", vi.fn((url: string) => {
    if (url.endsWith("/session")) return response({ id: 1, name: "Admin", role: "Administrador", csrf: "test-csrf" });
    if (url.endsWith("/lookups")) return response({ communes: ["Santa Bárbara"], categories: ["Gastronomía"] });
    if (url.endsWith("/map")) return response({ available: false });
    return response([]);
  }));
  render(<Admin />);
  fireEvent.click(await screen.findByRole("button", { name: "+ Nueva ficha" }));
  fireEvent.click(screen.getByRole("button", { name: "Guardar ficha" }));
  const alert = await screen.findByRole("alert");
  for (const label of ["Nombre comercial", "Resumen", "Descripción", "Servicios o productos (uno por línea)", "Dirección o referencia rural", "Horario"]) {
    expect(within(alert).getByRole("button", { name: `${label}: Completa este campo.` })).toBeTruthy();
  }
  expect(within(alert).queryByText(/Fuente de ubicación/)).toBeNull();
});

test("los errores de validación de la API conservan el motivo del rechazo", async () => {
  vi.stubGlobal("fetch", vi.fn((url: string, options: RequestInit = {}) => {
    if (url.endsWith("/session")) return response({ id: 1, name: "Admin", role: "Administrador", csrf: "test-csrf" });
    if (url.endsWith("/lookups")) return response({ communes: ["Quilaco"], categories: ["Gastronomía"] });
    if (url.endsWith("/map")) return response({ available: false });
    if (url.endsWith("/metrics")) return response([]);
    if (options.method === "PUT") return response({ detail: [{ loc: ["body"], msg: "Value error, Verifica coordenadas, sector y fuente antes de publicar en el mapa" }] }, 422);
    return response([record]);
  }));
  render(<Admin />);
  fireEvent.click(await screen.findByRole("button", { name: /Ficha aprobada/ }));
  fireEvent.click(screen.getByRole("button", { name: "Guardar ficha" }));
  expect((await screen.findByRole("alert")).textContent).toBe("Verifica coordenadas, sector y fuente antes de publicar en el mapa");
});

test("los QR de ruta y WhatsApp se muestran por separado y registran visualización", async () => {
  const fetchMock = vi.fn((url: string) => response(url.endsWith("/map") ? { available: false } : { ok: true }));
  vi.stubGlobal("fetch", fetchMock);
  render(<BusinessLocation business={asBusiness({ ...record, latitude: -37.68, longitude: -72.01, whatsapp: "+56912345678" })} />);
  await userEvent.click(screen.getByRole("button", { name: /Llevar a mi celular/ }));
  expect(screen.getAllByTitle(/Abrir ruta en mapas|Contactar por WhatsApp/)).toHaveLength(2);
  await waitFor(() => expect(fetchMock.mock.calls.some(([url]) => url.endsWith("/metrics"))).toBe(true));
  expect(screen.getByText(/tu celular puede necesitar conexión/)).toBeTruthy();
});


test("el tótem restablece búsqueda y filtros después de sesenta segundos y vuelve al screensaver", () => {
  vi.useFakeTimers();vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>(() => {})));
  renderKioskMap();
  fireEvent.click(screen.getByRole("button", { name: "Ver circuito" }));
  expect(screen.getByLabelText("Mapa del circuito").getAttribute("data-view")).toBe("circuit");
  fireEvent.change(screen.getByRole("textbox",{name:"Buscar lugares"}),{target:{value:"prueba"}});
  fireEvent.click(screen.getByRole("button",{name:"Ralco"}));
  act(()=>{vi.advanceTimersByTime(60001);});
  expect(screen.getByRole("dialog", { name: /Hola! Soy Quíbar/ })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: /Explorar el mapa/ }));
  expect((screen.getByRole("textbox",{name:"Buscar lugares"}) as HTMLInputElement).value).toBe("");
  expect(screen.getByRole("button",{name:"Todo el circuito"}).getAttribute("aria-pressed")).toBe("true");
  expect(screen.getByLabelText("Mapa del circuito").getAttribute("data-view")).toBe("nearby");
});

test("ver circuito muestra toda la zona y volver al inicio recupera la vista del tótem y el screensaver", async () => {
  vi.stubGlobal("fetch", vi.fn(() => response(catalog)));
  renderKioskMap();
  const map = await screen.findByLabelText("Mapa del circuito");
  expect(map.getAttribute("data-view")).toBe("nearby");
  fireEvent.click(screen.getByRole("button", { name: "Ver circuito" }));
  expect(map.getAttribute("data-view")).toBe("circuit");
  const previous = map.getAttribute("data-reset-key");
  fireEvent.click(screen.getByRole("button", { name: "Volver al inicio" }));
  expect(screen.getByRole("dialog", { name: /Hola! Soy Quíbar/ })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: /Explorar el mapa/ }));
  expect(map.getAttribute("data-view")).toBe("nearby");
  expect(map.getAttribute("data-reset-key")).not.toBe(previous);
});

test("centrar mapa recupera el encuadre inicial sin borrar filtros ni búsqueda", async () => {
  vi.stubGlobal("fetch", vi.fn(() => response(catalog)));
  renderKioskMap();
  const map = await screen.findByLabelText("Mapa del circuito");
  fireEvent.change(screen.getByRole("textbox", { name: "Buscar lugares" }), { target: { value: "café" } });
  fireEvent.click(screen.getByRole("button", { name: "Ralco" }));
  fireEvent.click(screen.getByRole("button", { name: "Ver circuito" }));
  expect(map.getAttribute("data-view")).toBe("circuit");
  const previous = map.getAttribute("data-reset-key");
  fireEvent.click(screen.getByRole("button", { name: "Centrar mapa" }));
  expect(map.getAttribute("data-view")).toBe("nearby");
  expect(map.getAttribute("data-reset-key")).not.toBe(previous);
  expect((screen.getByRole("textbox", { name: "Buscar lugares" }) as HTMLInputElement).value).toBe("café");
  expect(screen.getByRole("button", { name: "Ralco" }).getAttribute("aria-pressed")).toBe("true");
});

test("las pestañas del panel vinculan tabpanel y permiten navegar con flechas", async () => {
  vi.stubGlobal("fetch", vi.fn(() => response(catalog)));
  renderKioskMap();
  fireEvent.click(screen.getByRole("button", { name: "Lugares" }));
  const placesTab = await screen.findByRole("tab", { name: "Lugares" });
  const routeTab = screen.getByRole("tab", { name: "Ruta" });
  const panel = screen.getByRole("tabpanel");
  expect(placesTab.getAttribute("aria-controls")).toBe("panel-tab-places");
  expect(panel.getAttribute("aria-labelledby")).toBe("tab-places");
  fireEvent.keyDown(placesTab, { key: "ArrowRight" });
  expect(routeTab.getAttribute("aria-selected")).toBe("true");
  expect(screen.getByRole("tabpanel").getAttribute("aria-labelledby")).toBe("tab-route");
});

test("el asistente flotante de Quíbar colapsa el panel, guía el mapa en dos turnos y confirma el desvío", async () => {
  const camping = { ...place, key: "business:camping", id: "camping", name: "Camping Huequecura", category: "Alojamiento" };
  const burger = { ...place, key: "business:burger", id: "burger", name: "Hamburguesería Angostura", category: "Gastronomía" };
  const routeCalls: unknown[] = [];
  vi.stubGlobal("matchMedia", vi.fn(() => ({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() })));
  vi.stubGlobal("fetch", vi.fn((url: string, options: RequestInit = {}) => {
    const body = options.body ? JSON.parse(String(options.body)) : {};
    if (url.endsWith("/places")) return response({ ...catalog, places: [camping, burger] });
    if (url.endsWith("/chat") && !body.journey) {
      return response({
        reply: "Genial, tienes Camping Huequecura.",
        matches: [{ id: camping.key, name: camping.name, category: camping.category, commune: camping.commune }],
        mode: "basico",
        elapsed_ms: 15,
        steps: [
          { text: "Genial, tienes «Camping Huequecura» en Huequecura.", focus_place_key: camping.key, highlight_keys: [camping.key], action: "focus_place", mood: "pointing" },
        ],
        quick_replies: [{ label: "Prefiero una hamburguesería", kind: "prompt", query: "prefiero una hamburguesería" }],
        journey: { destination_key: camping.key, stops: [], profile: "walking", suggested_keys: [], rejected_keys: [] },
      });
    }
    if (url.endsWith("/chat") && body.journey) {
      return response({
        reply: "Puedes ir a Hamburguesería Angostura si te vas por este camino (+4 min).",
        matches: [{ id: burger.key, name: burger.name, category: burger.category, commune: burger.commune }],
        mode: "basico",
        elapsed_ms: 18,
        steps: [
          { text: "Puedes ir a «Hamburguesería Angostura» si te vas por este camino (+4 min).", focus_place_key: burger.key, highlight_keys: [camping.key, burger.key], action: "preview_detour", mood: "pointing" },
        ],
        route_preview: {
          geometry: { type: "LineString", coordinates: [[-72.02, -37.67], [-71.89, -37.74]] },
          distance_m: 2200, duration_s: 840, extra_duration_s: 240,
          destination_key: camping.key, candidate_stop_key: burger.key, stop_order: [burger.key], profile: "walking",
        },
        quick_replies: [{ label: "Confirmar este camino (+4 min)", kind: "confirm_stop", place_key: burger.key, stop_order: [burger.key] }],
        journey: { destination_key: camping.key, stops: [], profile: "walking", suggested_keys: [burger.key], rejected_keys: [] },
      });
    }
    if (url.endsWith("/routes")) {
      routeCalls.push(body);
      return response({ ...route, destination: camping, stops: [burger] });
    }
    if (url.endsWith("/suggestions")) return response({ suggestions: [], text: "Ruta confirmada", narration_id: "ok-narration" });
    return response({ ok: true });
  }));

  renderKioskMap();
  const map = await screen.findByLabelText("Mapa del circuito");
  await userEvent.click(screen.getByRole("button", { name: "Abrir asistente virtual Quíbar" }));
  expect(screen.getByRole("region", { name: "Conversación interactiva con Quíbar" })).toBeTruthy();

  const input = screen.getByLabelText("Pregúntale a Quíbar", { selector: "#quibar-dock-input" });
  fireEvent.change(input, { target: { value: "quiero acampar por huequecura" } });
  fireEvent.click(screen.getByRole("button", { name: "Enviar pregunta a Quíbar" }));
  await screen.findByText(/Genial, tienes «Camping Huequecura»/);
  expect(map.getAttribute("data-spotlight")).toBe(camping.key);

  await userEvent.click(screen.getByRole("button", { name: "Prefiero una hamburguesería" }));
  await screen.findByText(/Puedes ir a «Hamburguesería Angostura»/);
  expect(map.getAttribute("data-spotlight")).toBe(burger.key);
  expect(map.getAttribute("data-preview-stop")).toBe(burger.key);

  await userEvent.click(screen.getByRole("button", { name: /Confirmar este camino/ }));
  await waitFor(() => expect(routeCalls).toHaveLength(1));
  expect((routeCalls[0] as { destination: string; stops: string[] }).destination).toBe(camping.key);
  expect((routeCalls[0] as { destination: string; stops: string[] }).stops).toEqual([burger.key]);
});

test("hacer clic en otro lugar conserva la ruta activa y permite añadirlo como parada", async () => {
  const destination = { ...place, id: "dest-1", key: "business:dest-1", name: "Camping Destino" };
  const other = { ...place, id: "other-1", key: "business:other-1", name: "Quincho Ilwen" };
  const routeCalls: unknown[] = [];

  vi.stubGlobal("fetch", vi.fn(async (input: string, init?: RequestInit) => {
    const url = String(input);
    if (url.endsWith("/places")) return response({ ...catalog, places: [destination, other] });
    if (url.endsWith("/routes")) {
      const body = JSON.parse(String(init?.body ?? "{}"));
      routeCalls.push(body);
      return response({ ...route, destination, stops: body.stops?.length ? [other] : [] });
    }
    if (url.endsWith("/suggestions")) return response({ suggestions: [], text: "Ruta lista", narration_id: "n-1" });
    return response({ ok: true });
  }));

  renderKioskMap();
  await screen.findByLabelText("Mapa del circuito");
  await userEvent.click(screen.getByRole("button", { name: "Abrir panel de exploración" }));
  await userEvent.click(screen.getByRole("button", { name: /Ver ficha de Camping Destino/ }));
  await userEvent.click(screen.getByRole("button", { name: /Cómo llegar/ }));
  await screen.findByText("Tu recorrido");

  // Volver a Lugares y abrir otra ficha no debe borrar la ruta activa
  await userEvent.click(screen.getByRole("tab", { name: /Lugares/ }));
  await userEvent.click(screen.getByRole("button", { name: /Todos los lugares/ }));
  await userEvent.click(screen.getByRole("button", { name: /Ver ficha de Quincho Ilwen/ }));
  expect(screen.getByRole("tab", { name: "Ruta activa" })).toBeTruthy();
  expect(screen.getByRole("button", { name: /Añadir como parada/ })).toBeTruthy();

  await userEvent.click(screen.getByRole("button", { name: /Añadir como parada/ }));
  await waitFor(() => expect(routeCalls).toHaveLength(2));
  expect((routeCalls[1] as { destination: string; stops: string[] }).stops).toEqual([other.key]);
});

test("la ficha muestra dirección, contacto y código QR de WhatsApp cuando existe teléfono", async () => {
  const withWhatsapp = {
    ...place,
    id: "wa-1",
    key: "business:wa-1",
    name: "Cabañas Rapa",
    area: "Ruta Q61 km 51.5, Santa Bárbara",
    whatsapp: "+56971772060",
  };
  vi.stubGlobal("fetch", vi.fn(async (input: string) => {
    const url = String(input);
    if (url.endsWith("/places")) return response({ ...catalog, places: [withWhatsapp] });
    return response({ ok: true });
  }));

  renderKioskMap();
  await screen.findByLabelText("Mapa del circuito");
  await userEvent.click(screen.getByRole("button", { name: "Abrir panel de exploración" }));
  await userEvent.click(screen.getByRole("button", { name: /Ver ficha de Cabañas Rapa/ }));
  expect(screen.getByText("+56971772060")).toBeTruthy();
  expect(screen.getByText("Ruta Q61 km 51.5, Santa Bárbara")).toBeTruthy();
  expect(screen.getByTitle("Abrir WhatsApp de Cabañas Rapa")).toBeTruthy();
});

test("al elegir una ruta con Quíbar minimizado se abre la conversación con la sugerencia de camino", async () => {
  const stop = { ...place, key: "interest:mirador-camino", id: "mirador-camino", kind: "interest", name: "Mirador del Río", category: "Mirador" };
  vi.stubGlobal("fetch", vi.fn((url: string, options: RequestInit = {}) => {
    const body = options.body ? JSON.parse(String(options.body)) : {};
    if (url.endsWith("/places")) return response({ ...catalog, places: [place, stop] });
    if (url.endsWith("/routes")) return response({ ...route, stops: body.stops?.length ? [stop] : [] });
    if (url.endsWith("/suggestions")) return response({ suggestions: body.stops?.length ? [] : [{ place: stop, extra_duration_s: 180, stop_order: [stop.key] }], text: "Sugerencia en el camino", narration_id: "s-1" });
    if (url.endsWith("/narration")) return response({ text: "Sugerencia en el camino", narration_id: "s-1", mode: "basico" });
    return response({ ok: true });
  }));

  renderKioskMap();
  await screen.findByLabelText("Mapa del circuito");
  expect(screen.queryByRole("region", { name: "Conversación interactiva con Quíbar" })).toBeNull();

  await userEvent.click(screen.getByRole("button", { name: "Abrir panel de exploración" }));
  await userEvent.click(await screen.findByRole("button", { name: "Ver ficha de Ficha aprobada" }));
  await userEvent.click(screen.getByRole("button", { name: /Cómo llegar/ }));

  const dock = await screen.findByRole("region", { name: "Conversación interactiva con Quíbar" });
  expect(within(dock).getByText(/De camino tienes muy cerca «Mirador del Río»/)).toBeTruthy();
  expect(screen.getByRole("button", { name: /Sumar «Mirador del Río»/ })).toBeTruthy();
});

test("activar una ruta limpia las alternativas destacadas y permite cambiar entre a pie y en vehículo", async () => {
  const alt = { ...place, id: "alt-1", key: "business:alt-1", name: "Alternativa del Lago" };
  const routeCalls: Array<{ destination: string; profile: string; stops: string[] }> = [];
  vi.stubGlobal("fetch", vi.fn((url: string, options: RequestInit = {}) => {
    const body = options.body ? JSON.parse(String(options.body)) : {};
    if (url.endsWith("/places")) return response({ ...catalog, places: [place, alt] });
    if (url.endsWith("/chat")) {
      return response({
        reply: "Tienes Ficha aprobada y Alternativa del Lago.",
        matches: [{ id: place.key, name: place.name, category: place.category, commune: place.commune }],
        mode: "basico",
        elapsed_ms: 10,
        steps: [{ text: "Tienes Ficha aprobada y Alternativa del Lago.", focus_place_key: place.key, highlight_keys: [place.key, alt.key], action: "focus_place", mood: "pointing" }],
        quick_replies: [{ label: `Ir directo a ${place.name}`, kind: "confirm_route", place_key: place.key }],
        journey: { destination_key: place.key, stops: [], profile: "walking", suggested_keys: [], rejected_keys: [] },
      });
    }
    if (url.endsWith("/routes")) {
      routeCalls.push(body);
      return response({ ...route, profile: body.profile ?? "walking" });
    }
    if (url.endsWith("/suggestions")) return response({ suggestions: [], text: "Ruta lista", narration_id: "r-1" });
    return response({ ok: true });
  }));

  renderKioskMap();
  const map = await screen.findByLabelText("Mapa del circuito");
  await userEvent.click(screen.getByRole("button", { name: "Abrir asistente virtual Quíbar" }));
  fireEvent.change(screen.getByLabelText("Pregúntale a Quíbar", { selector: "#quibar-dock-input" }), { target: { value: "quiero comer" } });
  fireEvent.click(screen.getByRole("button", { name: "Enviar pregunta a Quíbar" }));
  await screen.findByText(/Tienes Ficha aprobada/);
  expect(map.getAttribute("data-highlighted")).toBe(`${place.key},${alt.key}`);

  await userEvent.click(screen.getByRole("button", { name: `Ir directo a ${place.name}` }));
  const trip = await screen.findByRole("region", { name: "Tu recorrido" });
  expect(map.getAttribute("data-highlighted")).toBe("");
  expect(map.getAttribute("data-spotlight")).toBe("");
  expect(routeCalls[0].profile).toBe("walking");

  const drivingBtn = within(trip).getByRole("button", { name: "En vehículo" });
  await userEvent.click(drivingBtn);
  await waitFor(() => expect(routeCalls).toHaveLength(2));
  expect(routeCalls[1].profile).toBe("driving");
  const updatedTrip = await screen.findByRole("region", { name: "Tu recorrido" });
  expect(within(updatedTrip).getByRole("button", { name: "En vehículo" }).getAttribute("aria-pressed")).toBe("true");
});

test("si falla añadir una parada por camino inaccesible, se conserva la ruta activa y se informa el error", async () => {
  const destination = { ...place, id: "pizzeria-1", key: "business:pizzeria-1", name: "Pizzería Amiga" };
  const unreachable = { ...place, id: "rapa-1", key: "business:rapa-1", name: "Cabañas Rapa" };
  vi.stubGlobal("fetch", vi.fn((url: string, options: RequestInit = {}) => {
    const body = options.body ? JSON.parse(String(options.body)) : {};
    if (url.endsWith("/places")) return response({ ...catalog, places: [destination, unreachable] });
    if (url.endsWith("/routes")) {
      if (body.stops?.includes(unreachable.key)) {
        return response({ detail: "No se encontró un camino apto a menos de 100 metros de alguno de los puntos." }, 422);
      }
      return response({ ...route, destination, stops: [] });
    }
    if (url.endsWith("/suggestions")) return response({ suggestions: [], text: "Ruta lista", narration_id: "r-ok" });
    return response({ ok: true });
  }));

  renderKioskMap();
  await screen.findByLabelText("Mapa del circuito");
  await userEvent.click(screen.getByRole("button", { name: "Abrir panel de exploración" }));
  await userEvent.click(screen.getByRole("button", { name: /Ver ficha de Pizzería Amiga/ }));
  await userEvent.click(screen.getByRole("button", { name: /Cómo llegar/ }));
  await screen.findByRole("region", { name: "Tu recorrido" });

  await userEvent.click(screen.getByRole("tab", { name: /Lugares/ }));
  await userEvent.click(screen.getByRole("button", { name: /Todos los lugares/ }));
  await userEvent.click(screen.getByRole("button", { name: /Ver ficha de Cabañas Rapa/ }));
  await userEvent.click(screen.getByRole("button", { name: /Añadir como parada/ }));

  expect(await screen.findByText(/No se encontró un camino apto a menos de 100 metros/)).toBeTruthy();
  const trip = screen.getByRole("region", { name: "Tu recorrido" });
  expect(within(trip).getByText("Pizzería Amiga")).toBeTruthy();
  expect(screen.queryByText("Sin ruta activa")).toBeNull();
});
