export type MetricEvent =
  | "INICIO_SESION"
  | "FILTRO"
  | "FILTRO_SECTOR"
  | "FILTRO_TIPO"
  | "BUSQUEDA_MAPA"
  | "CLICK_FICHA"
  | "CALCULO_RUTA"
  | "SUGERENCIA_MOSTRADA"
  | "PARADA_CONFIRMADA"
  | "PARADA_REMOVIDA"
  | "CHAT_QUIBAR"
  | "AUDIO_REPRODUCIDO"
  | "QR_MOSTRADO"
  | "QR_WHATSAPP"
  | "TIMEOUT_INACTIVIDAD"
  | "RESET_MANUAL";

export type MetricOptions = {
  placeKey?: string;
  panel?: "places" | "route" | "chat" | "map_hud";
  profile?: "walking" | "driving";
};

function generateEphemeralKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `kiosk-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
}

let currentSessionKey = generateEphemeralKey();

export function getSessionKey(): string {
  return currentSessionKey;
}

export function rotateSessionKey(): string {
  currentSessionKey = generateEphemeralKey();
  return currentSessionKey;
}

export function track(event: MetricEvent, businessId?: string, options?: MetricOptions) {
  const payload: Record<string, unknown> = {
    event,
    session_key: currentSessionKey,
  };
  if (businessId) payload.business_id = businessId;
  if (options?.placeKey) payload.place_key = options.placeKey;
  if (options?.panel) payload.panel = options.panel;
  if (options?.profile) payload.profile = options.profile;

  void fetch("/api/quibar/metrics", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  }).catch(() => {});
}
