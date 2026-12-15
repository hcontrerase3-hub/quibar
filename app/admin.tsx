import TerritoryAdmin, { sectors } from "./territory-admin";
import AdminLocationPicker from "./admin-location-picker";
import { useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent } from "react";
import "./admin.css";

type Session = { id: number; name: string; email: string; role: string; csrf: string };
type Photo = { id: number; url: string; alt: string; cover: boolean; order: number };
type Business = {
  sector?: string; location_source?: string; location_verified?: boolean; id?: string; name: string; category: string; commune: string; area: string; summary: string;
  description: string; offerings: string[]; hours: string; keywords: string; visual: string;
  status: "Pendiente" | "Aprobado" | "Suspendido"; latitude: number | null; longitude: number | null;
  whatsapp: string; legal_name: string; tax_id: string; featured: boolean; demo: boolean; logo_url?: string | null; photos: Photo[];
};
type User = { id?: number; name: string; email: string; role: string; active: boolean; password?: string };
type Audit = { id: number; user_id: number; action: string; at: string; detail: object };
type Metric = { event: string; count: number; average_ms: number | null };
const blank: Business = { name: "", category: "Gastronomía", commune: "Santa Bárbara", sector: "Santa Bárbara", location_source: "", location_verified: false, area: "", summary: "", description: "",
  offerings: [""], hours: "", keywords: "", visual: "shop", status: "Pendiente", latitude: null, longitude: null,
  whatsapp: "", legal_name: "", tax_id: "", featured: false, demo: false, logo_url: null, photos: [] };
const blankUser: User = { name: "", email: "", role: "Operador Territorial", active: true, password: "" };

type FieldIssue = { control: HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement; field: string; label: string; message: string };
const EVENT_LABELS: Record<string, string> = {
  CLICK_FICHA: "Consulta de ficha",
  QR_MOSTRADO: "Código QR mostrado",
  QR_WHATSAPP: "QR de WhatsApp mostrado",
  CALCULO_RUTA: "Cálculo de ruta",
  CHAT_QUIBAR: "Consulta al asistente Quíbar",
  PARADA_CONFIRMADA: "Parada confirmada en ruta",
  TIMEOUT_INACTIVIDAD: "Reinicio por inactividad (60 s)",
  RESET_MANUAL: "Reinicio manual del visitante",
};
function businessIssues(form: HTMLFormElement): FieldIssue[] {
  const issues: FieldIssue[] = [];
  for (const control of Array.from(form.elements)) {
    if (!(control instanceof HTMLInputElement || control instanceof HTMLSelectElement || control instanceof HTMLTextAreaElement) || !control.willValidate) continue;
    const value = control.value.trim();
    let message = "";
    if (control.required && !value) message = "Completa este campo.";
    else if ("minLength" in control && value && control.minLength > 0 && value.length < control.minLength) message = `Escribe al menos ${control.minLength} caracteres.`;
    else if (!control.validity.valid) {
      if (control.validity.rangeUnderflow && control instanceof HTMLInputElement) message = `El valor mínimo es ${control.min}.`;
      else if (control.validity.rangeOverflow && control instanceof HTMLInputElement) message = `El valor máximo es ${control.max}.`;
      else if (control.validity.patternMismatch && "placeholder" in control && control.placeholder) message = `Usa el formato ${control.placeholder}.`;
      else message = "Revisa el valor de este campo.";
    }
    if (message) issues.push({ control, field: control.name, label: control.labels?.[0]?.firstChild?.textContent?.trim() || "Campo", message });
  }
  return issues;
}
function Req({ show = true }: { show?: boolean }) {
  return show ? <span className="admin-req" aria-hidden="true" /> : null;
}

export default function Admin() {
  const [user, setUser] = useState<Session | null>(null);
  const [ready, setReady] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState("catalog");
  const [rows, setRows] = useState<Business[]>([]);
  const [draft, setDraft] = useState<Business | null>(null);
  const [savedSnapshot, setSavedSnapshot] = useState("");
  const [pendingNav, setPendingNav] = useState<{ label: string; run: () => void } | null>(null);
  const [confirmDeleteLogo, setConfirmDeleteLogo] = useState(false);
  const [confirmDeletePhotoId, setConfirmDeletePhotoId] = useState<number | null>(null);
  const [tabLoading, setTabLoading] = useState(false);
  const [retryAction, setRetryAction] = useState<(() => void) | null>(null);
  const tabSeq = useRef(0);
  const businessForm = useRef<HTMLFormElement>(null);
  const [validationAttempted, setValidationAttempted] = useState(false);
  const [fieldIssues, setFieldIssues] = useState<FieldIssue[]>([]);
  const [lookups, setLookups] = useState({ communes: ["Santa Bárbara", "Alto Biobío", "Quilaco"], categories: ["Gastronomía", "Alojamiento", "Turismo", "Artesanía", "Comercio"] });
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("Todos");
  const [logs, setLogs] = useState<Audit[]>([]);
  const [metrics, setMetrics] = useState<Metric[]>([]);
  const [users, setUsers] = useState<User[]>([]);
  const [userDraft, setUserDraft] = useState<User | null>(null);

  async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
    const headers = new Headers(options.headers);
    if (options.body && !(options.body instanceof FormData)) headers.set("Content-Type", "application/json");
    if (user) headers.set("x-csrf-token", user.csrf);
    const response = await fetch(`/api/quibar/admin${path}`, { ...options, headers, credentials: "same-origin", cache: "no-store" });
    if (response.status === 401) { setUser(null); setDraft(null); setRows([]); }
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      const details = Array.isArray(data.detail) ? data.detail.map((item: { msg?: string }) => item.msg?.replace(/^Value error, /, "")).filter(Boolean).join(" ") : "";
      throw new Error(typeof data.detail === "string" ? data.detail : details || "Revisa los campos y vuelve a intentar.");
    }
    return response.json();
  }
  useEffect(() => {
    fetch("/api/quibar/admin/session", { cache: "no-store" }).then(async response => {
      if (response.ok) setUser(await response.json());
      else if (response.status === 403) setError("El panel solo está disponible en este equipo o en la red privada autorizada.");
    }).catch(() => setError("No fue posible conectar con la API local.")).finally(() => setReady(true));
  }, []);
  const isDirty = Boolean(draft && JSON.stringify(draft) !== savedSnapshot);
  const statusCounts = useMemo(() => {
    const counts: Record<string, number> = { Todos: rows.length, Pendiente: 0, Aprobado: 0, Suspendido: 0 };
    for (const r of rows) counts[r.status] = (counts[r.status] ?? 0) + 1;
    return counts;
  }, [rows]);
  const filteredRows = useMemo(
    () => rows.filter(r => (filter === "Todos" || r.status === filter) && `${r.name} ${r.commune}`.toLocaleLowerCase().includes(search.toLocaleLowerCase())),
    [rows, filter, search],
  );
  const issueByField = useMemo(() => {
    const map = new Map<string, string>();
    for (const issue of fieldIssues) if (issue.field && !map.has(issue.field)) map.set(issue.field, issue.message);
    return map;
  }, [fieldIssues]);
  const fieldError = (name: string) => {
    const msg = issueByField.get(name);
    return msg ? <small id={`err-${name}`} className="admin-field-error">{msg}</small> : null;
  };

  function loadInitialData() {
    setError("");
    setRetryAction(null);
    Promise.all([api<Business[]>("/businesses"), api<typeof lookups>("/lookups"), api<Metric[]>("/metrics")])
      .then(([businesses, lists, counts]) => { setRows(businesses); setLookups(lists); setMetrics(counts); })
      .catch(e => { setError(e.message); setRetryAction(() => loadInitialData); });
  }

  function openBusiness(next: Business) {
    setDraft(next);
    setSavedSnapshot(JSON.stringify(next));
    setPendingNav(null);
    setConfirmDeleteLogo(false);
    setConfirmDeletePhotoId(null);
    setNotice("");
  }

  function guardDirty(label: string, action: () => void) {
    if (isDirty) {
      setPendingNav({ label, run: () => { setPendingNav(null); action(); } });
      return;
    }
    action();
  }

  useEffect(() => {
    if (!user) return;
    loadInitialData();
  }, [user?.id]); // session controls the lifetime of the administrative data

  useEffect(() => {
    if (!isDirty) return;
    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, [isDirty]);

  useEffect(() => {
    setValidationAttempted(false);
    setFieldIssues([]);
  }, [draft?.id, tab]);
  useEffect(() => {
    const form = businessForm.current;
    if (!form) return;
    const issues = validationAttempted ? businessIssues(form) : [];
    setFieldIssues(issues);
    for (const control of Array.from(form.elements)) {
      if (issues.some(issue => issue.control === control)) control.setAttribute("aria-invalid", "true");
      else control.removeAttribute("aria-invalid");
    }
  }, [draft, validationAttempted, tab]);

  async function run(action: () => Promise<void>) {
    setBusy(true); setError(""); setNotice("");
    try { await action(); } catch (e) { setError(e instanceof Error ? e.message : "No fue posible completar la operación."); }
    finally { setBusy(false); }
  }
  function login(event: FormEvent) {
    event.preventDefault();
    run(async () => { const session = await api<Session>("/session", { method: "POST", body: JSON.stringify({ email, password }) }); setUser(session); setPassword(""); });
  }
  function edit(key: keyof Business, value: unknown) {
    setDraft(current => current ? {
      ...current, [key]: value,
      ...((key === "latitude" || key === "longitude") && current[key] !== value ? { location_verified: false } : {}),
    } : null);
  }
  function locate(latitude: number, longitude: number) {
    setDraft(current => current && !busy ? {
      ...current, latitude, longitude,
      location_verified: current.latitude === latitude && current.longitude === longitude ? current.location_verified : false,
    } : current);
  }
  function save(event: FormEvent) {
    event.preventDefault();
    if (!draft) return;
    const issues = businessIssues(event.currentTarget as HTMLFormElement);
    setValidationAttempted(true);
    setFieldIssues(issues);
    if (issues.length) {
      setError(""); setNotice("");
      issues[0].control.focus();
      return;
    }
    run(async () => {
      const saved = await api<Business>(draft.id ? `/businesses/${draft.id}` : "/businesses", { method: draft.id ? "PUT" : "POST", body: JSON.stringify(draft) });
      setDraft(saved);
      setSavedSnapshot(JSON.stringify(saved));
      setPendingNav(null);
      setRows(await api<Business[]>("/businesses"));
      setNotice(
        saved.status === "Aprobado"
          ? "Ficha guardada y publicada en el catálogo del tótem."
          : saved.status === "Suspendido"
            ? "Ficha guardada como suspendida. No aparecerá en el tótem."
            : "Ficha guardada como pendiente de revisión. Un administrador debe aprobarla para publicarla en el tótem.",
      );
    });
  }
  async function loadTabData(value: string) {
    const seq = ++tabSeq.current;
    setError("");
    setRetryAction(null);
    if (value !== "audit" && value !== "metrics" && value !== "users") {
      setTabLoading(false);
      return;
    }
    setTabLoading(true);
    try {
      if (value === "audit") {
        const data = await api<Audit[]>("/audit");
        if (tabSeq.current === seq) setLogs(data);
      } else if (value === "metrics") {
        const data = await api<Metric[]>("/metrics");
        if (tabSeq.current === seq) setMetrics(data);
      } else if (value === "users") {
        const data = await api<User[]>("/users");
        if (tabSeq.current === seq) setUsers(data);
      }
    } catch (e) {
      if (tabSeq.current === seq) {
        setError((e as Error).message);
        setRetryAction(() => () => void loadTabData(value));
      }
    } finally {
      if (tabSeq.current === seq) setTabLoading(false);
    }
  }
  function selectTab(value: string) {
    if (value === tab) return;
    guardDirty("cambiar de pestaña", () => {
      setTab(value);
      setNotice("");
      if (value !== "catalog" && isDirty) {
        setDraft(null);
        setSavedSnapshot("");
      }
      void loadTabData(value);
    });
  }
  function updatePhoto(photo: Photo, remove = false) {
    if (!draft?.id) return;
    run(async () => {
      const updated = await api<Business>(`/businesses/${draft.id}/photos/${photo.id}`, {
        method: remove ? "DELETE" : "PUT", ...(remove ? {} : { body: JSON.stringify(photo) }),
      });
      setDraft(updated);
      setSavedSnapshot(JSON.stringify(updated));
      setConfirmDeletePhotoId(null);
      setRows(await api<Business[]>("/businesses"));
      setNotice(remove ? "Fotografía eliminada." : "Fotografías actualizadas.");
    });
  }

  if (!ready) return <main className="admin-login"><p>Cargando administración…</p></main>;
  if (!user) return <main className="admin-login"><form onSubmit={login} className="admin-login-card">
    <div className="colbun-ribbon admin-card-ribbon" aria-hidden="true" />
    <img src="/brand/colbun-imagotipo.svg" alt="Colbún · Transforma, Impulsa, Sueña" className="admin-login-logo" />
    <h1>Gestionar el territorio</h1>
    <p>Administración local para el equipo autorizado. Las fichas aprobadas alimentan el catálogo y el asistente.</p>
    {error && <p className="admin-error" role="alert">{error}</p>}
    <label>Correo institucional<input required type="email" autoComplete="username" value={email} onChange={e => setEmail(e.target.value)} /></label>
    <label>Contraseña<input required type="password" autoComplete="current-password" value={password} onChange={e => setPassword(e.target.value)} /></label>
    <button disabled={busy} className="admin-primary">{busy ? "Ingresando…" : "Ingresar"}</button><a href="/">Volver al tótem</a>
  </form></main>;

  return <main className="admin-shell">
    <div className="colbun-ribbon" aria-hidden="true" />
    <header className="admin-header"><a href="/" className="admin-logo" aria-label="Colbún inicio"><img src="/brand/colbun-imagotipo.svg" alt="Colbún · Transforma, Impulsa, Sueña" /></a><span>Administración del catálogo</span><div><strong>{user.name}</strong><small>{user.role}</small></div><button disabled={busy} onClick={() => run(async () => { await api("/session", { method: "DELETE" }); setUser(null); setDraft(null); setRows([]); })}>Cerrar sesión</button></header>
    <nav className="admin-tabs" aria-label="Administración">{[["catalog", "Catálogo"], ["territory", "Atractivos y tótem"], ["metrics", "Uso del tótem"], ...(user.role === "Administrador" ? [["audit", "Auditoría"], ["users", "Usuarios"]] : [])].map(([key, label]) => <button key={key} aria-current={tab === key ? "page" : undefined} onClick={() => selectTab(key)}>{label}</button>)}</nav>
    {error && <div className="admin-error" role="alert"><span>{error}</span>{retryAction && <button type="button" onClick={() => retryAction()}>Reintentar</button>}</div>}
    {notice && <p className="admin-notice" role="status">{notice}</p>}
    {pendingNav && <div className="admin-confirm-bar" role="alert"><span>Tienes cambios sin guardar en esta ficha. ¿Descartar cambios para {pendingNav.label}?</span><div className="admin-confirm-actions"><button type="button" className="admin-danger" onClick={() => pendingNav.run()}>Descartar y continuar</button><button type="button" onClick={() => setPendingNav(null)}>Seguir editando</button></div></div>}
    {tab === "territory" && <TerritoryAdmin api={api} administrator={user.role === "Administrador"} communes={lookups.communes} />}
    {tab === "catalog" && <div className="admin-workspace"><aside className="admin-list"><div className="admin-list-heading"><h1>Fichas comerciales</h1><button disabled={busy} onClick={() => guardDirty("crear una nueva ficha", () => openBusiness({ ...blank, offerings: [""], photos: [] }))}>+ Nueva ficha</button></div>
      <label className="sr-only" htmlFor="admin-search">Buscar fichas</label><input id="admin-search" placeholder="Buscar por nombre o comuna" value={search} onChange={e => setSearch(e.target.value)} />
      <div className="admin-filter-chips" role="group" aria-label="Filtrar por estado de moderación">
        {(["Todos", "Pendiente", "Aprobado", "Suspendido"] as const).map(s => (
          <button key={s} type="button" className={filter === s ? "active" : ""} aria-pressed={filter === s} onClick={() => setFilter(s)}>
            {s} <span>{statusCounts[s] ?? 0}</span>
          </button>
        ))}
      </div>
      <div className="admin-business-list">
        {filteredRows.map(row => <button disabled={busy} key={row.id} className={row.id === draft?.id ? "selected" : ""} onClick={() => {
          if (row.id === draft?.id) return;
          const next: Business = { ...structuredClone(row), status: user.role !== "Administrador" && row.status === "Aprobado" ? "Pendiente" : row.status };
          guardDirty(`abrir «${row.name}»`, () => openBusiness(next));
        }}><strong>{row.name}</strong><span>{row.commune} · {row.category}</span><small className={`status-${row.status}`}>{row.status}{row.demo ? " · Ejemplo" : ""}</small></button>)}
        {!rows.length && <p className="admin-empty-filter">Aún no hay fichas registradas.</p>}
        {rows.length > 0 && !filteredRows.length && <div className="admin-empty-filter"><p>Ninguna ficha coincide con el filtro actual.</p><button type="button" onClick={() => { setSearch(""); setFilter("Todos"); }}>Limpiar filtros</button></div>}
      </div>
    </aside><section className="admin-editor">{!draft ? <div className="admin-empty"><h2>Un catálogo que representa al territorio</h2><p>Selecciona una ficha para revisarla o crea una nueva. Solo las fichas aprobadas aparecen en el tótem.</p></div> : <>
      <form ref={businessForm} noValidate onSubmit={save}><div className="admin-editor-heading"><h2>{draft.name || (draft.id ? "Editar ficha" : "Nueva ficha comercial")}</h2><div className="admin-editor-actions">{isDirty && <span className="admin-dirty-badge" role="status">Cambios sin guardar</span>}<button className="admin-primary" disabled={busy}>{busy ? "Guardando…" : "Guardar ficha"}</button></div></div>
      <p className="admin-form-legend">Los campos marcados con<span className="admin-req" aria-hidden="true" /> son obligatorios para guardar en el estado seleccionado.</p>
      {fieldIssues.length > 0 && <div className="admin-validation" role="alert"><strong>No se guardó la ficha. Revisa estos campos:</strong><ul>{fieldIssues.map((issue, idx) => <li key={`${issue.field || issue.label}-${idx}`}><button type="button" onClick={() => issue.control.focus()}>{issue.label}: {issue.message}</button></li>)}</ul></div>}
      <fieldset disabled={busy}><legend>Información pública</legend><div className="admin-fields">
        <div className="admin-field wide"><label><span className="admin-label-text">Nombre comercial<Req /></span><input name="name" required minLength={2} maxLength={150} aria-describedby={issueByField.has("name") ? "err-name" : undefined} value={draft.name} onChange={e => edit("name", e.target.value)} /></label>{fieldError("name")}</div>
        <label>Comuna<select value={draft.commune} onChange={e => edit("commune", e.target.value)}>{lookups.communes.map(v => <option key={v}>{v}</option>)}</select></label>
        <label>Rubro<select value={draft.category} onChange={e => edit("category", e.target.value)}>{lookups.categories.map(v => <option key={v}>{v}</option>)}</select></label>
        <div className="admin-field"><label><span className="admin-label-text">Horario<Req /></span><input name="hours" required minLength={2} maxLength={255} placeholder="Ej: Lun a Dom 09:00–19:00" aria-describedby={issueByField.has("hours") ? "err-hours" : undefined} value={draft.hours} onChange={e => edit("hours", e.target.value)} /></label>{fieldError("hours")}</div>
        <div className="admin-field"><label><span className="admin-label-text">WhatsApp<Req show={!draft.demo && draft.status === "Aprobado"} /></span><input name="whatsapp" required={!draft.demo && draft.status === "Aprobado"} placeholder="+56912345678" pattern="\+[1-9][0-9]{7,14}" aria-describedby={issueByField.has("whatsapp") ? "err-whatsapp" : undefined} value={draft.whatsapp} onChange={e => edit("whatsapp", e.target.value)} /></label>{fieldError("whatsapp")}</div>
        <div className="admin-field wide"><label><span className="admin-label-text">Resumen<Req /></span><input name="summary" required minLength={5} maxLength={400} aria-describedby={issueByField.has("summary") ? "err-summary" : undefined} value={draft.summary} onChange={e => edit("summary", e.target.value)} /></label>{fieldError("summary")}</div>
        <div className="admin-field wide"><label><span className="admin-label-text">Descripción<Req /></span><textarea name="description" required minLength={5} maxLength={4000} rows={4} aria-describedby={issueByField.has("description") ? "err-description" : undefined} value={draft.description} onChange={e => edit("description", e.target.value)} /></label>{fieldError("description")}</div>
        <div className="admin-field wide"><label><span className="admin-label-text">Servicios o productos (uno por línea)<Req /></span><textarea name="offerings" required rows={3} aria-describedby={issueByField.has("offerings") ? "err-offerings" : undefined} value={draft.offerings.join("\n")} onChange={e => edit("offerings", e.target.value.split("\n"))} /></label>{fieldError("offerings")}</div>
        <div className="admin-field wide"><label><span className="admin-label-text">Dirección o referencia rural<Req /></span><input name="area" required minLength={2} maxLength={255} aria-describedby={issueByField.has("area") ? "err-area" : undefined} value={draft.area} onChange={e => edit("area", e.target.value)} /></label>{fieldError("area")}</div>
        <label className="wide">Palabras clave<input name="keywords" maxLength={1000} placeholder="Ej: almuerzo, empanadas, estacionamiento" value={draft.keywords} onChange={e => edit("keywords", e.target.value)} /></label>
      </div></fieldset>
      <fieldset disabled={busy}><legend>Ubicación en el mapa</legend><div className="admin-fields">
        <div className="admin-field"><label><span className="admin-label-text">Sector del circuito<Req show={Boolean(draft.location_verified)} /></span><select name="sector" required={draft.location_verified} aria-describedby={issueByField.has("sector") ? "err-sector" : undefined} value={draft.sector ?? ""} onChange={e => edit("sector", e.target.value)}><option value="">Fuera del circuito / por revisar</option>{sectors.map(s => <option key={s}>{s}</option>)}</select></label>{fieldError("sector")}</div>
        <label className="admin-check"><input type="checkbox" checked={draft.location_verified ?? false} onChange={e => edit("location_verified", e.target.checked)} />Ubicación verificada para el mapa</label>
        <AdminLocationPicker key={draft.id ?? "new"} latitude={draft.latitude} longitude={draft.longitude} disabled={busy} onChange={locate} />
        <div className="admin-field"><label><span className="admin-label-text">Latitud<Req show={Boolean(draft.location_verified || draft.longitude !== null || (!draft.demo && draft.status === "Aprobado"))} /></span><input name="latitude" required={draft.location_verified || draft.longitude !== null || (!draft.demo && draft.status === "Aprobado")} type="number" step="any" min={-90} max={90} aria-describedby={issueByField.has("latitude") ? "err-latitude" : undefined} value={draft.latitude ?? ""} onChange={e => edit("latitude", e.target.value === "" ? null : Number(e.target.value))} /></label>{fieldError("latitude")}</div>
        <div className="admin-field"><label><span className="admin-label-text">Longitud<Req show={Boolean(draft.location_verified || draft.latitude !== null)} /></span><input name="longitude" required={draft.location_verified || draft.latitude !== null} type="number" step="any" min={-180} max={180} aria-describedby={issueByField.has("longitude") ? "err-longitude" : undefined} value={draft.longitude ?? ""} onChange={e => edit("longitude", e.target.value === "" ? null : Number(e.target.value))} /></label>{fieldError("longitude")}</div>
        <div className="admin-field wide"><label><span id="location-source-label" className="admin-label-text">Fuente de ubicación<Req show={Boolean(draft.location_verified)} /></span><input name="location_source" required={draft.location_verified} minLength={draft.location_verified ? 5 : undefined} maxLength={1000} aria-labelledby="location-source-label" aria-describedby={issueByField.has("location_source") ? "err-location_source location-source-help" : "location-source-help"} value={draft.location_source ?? ""} onChange={e => edit("location_source", e.target.value)} /><small id="location-source-help">Indica cómo se confirmó el punto (ej. «Confirmado por el dueño»). Al marcar ubicación verificada, se exigen sector, coordenadas y al menos 5 caracteres.</small></label>{fieldError("location_source")}</div>
      </div></fieldset>
      <fieldset disabled={busy}><legend>Moderación y antecedentes privados</legend><div className="admin-fields">
        <label>Razón social<input maxLength={150} value={draft.legal_name} onChange={e => edit("legal_name", e.target.value)} /></label><label>RUT<input maxLength={12} value={draft.tax_id} onChange={e => edit("tax_id", e.target.value)} /></label>
        <label>Estado<select value={draft.status} onChange={e => edit("status", e.target.value)}><option>Pendiente</option>{user.role === "Administrador" && <option>Aprobado</option>}<option>Suspendido</option></select></label>
        <label>Icono de referencia<select value={draft.visual} onChange={e => edit("visual", e.target.value)}>{Object.entries({ stay: "Alojamiento", food: "Comida", craft: "Artesanía", outdoors: "Naturaleza", coffee: "Café", shop: "Comercio", camp: "Camping", textile: "Tejidos" }).map(([key, label]) => <option value={key} key={key}>{label}</option>)}</select></label>
        <label className="admin-check"><input type="checkbox" checked={draft.featured} onChange={e => edit("featured", e.target.checked)} />Destacar ficha</label><label className="admin-check"><input type="checkbox" checked={draft.demo} onChange={e => edit("demo", e.target.checked)} />Datos ficticios de demostración</label>
      </div><p className="admin-hint">Una ficha real requiere ubicación y contacto verificados para ser aprobada. Los operadores territoriales guardan sus cambios como pendientes de revisión.</p></fieldset></form>
      <section className="admin-photos"><h3>Logotipo del comercio</h3><p>Opcional. Si se carga, se muestra como distintivo del punto en el mapa y en la ficha pública (JPEG, PNG o WebP).</p>
        {!draft.id ? <p>Guarda la ficha antes de añadir un logotipo.</p> : <div className="admin-logo-row">
          {draft.logo_url && <img className="admin-business-logo" src={draft.logo_url} alt={`Logotipo de ${draft.name}`} />}
          <label className={`admin-upload${busy ? " is-disabled" : ""}`}><span>{draft.logo_url ? "Cambiar logotipo" : "Subir logotipo"}</span><small>JPEG, PNG o WebP · máx. 8 MB</small><input className="sr-only" disabled={busy} type="file" accept="image/jpeg,image/png,image/webp" onChange={e => {
            const file = e.target.files?.[0]; if (!file) return; const body = new FormData(); body.append("file", file); e.target.value = "";
            run(async () => { const result = await api<Business>(`/businesses/${draft.id}/logo`, { method: "POST", body }); setDraft(result); setSavedSnapshot(JSON.stringify(result)); setConfirmDeleteLogo(false); setRows(await api<Business[]>("/businesses")); setNotice("Logotipo actualizado."); });
          }} /></label>
          {draft.logo_url && (!confirmDeleteLogo
            ? <button type="button" className="admin-danger" disabled={busy} onClick={() => setConfirmDeleteLogo(true)}>Eliminar logotipo</button>
            : <div className="admin-confirm-inline"><button type="button" className="admin-danger" disabled={busy} onClick={() => run(async () => { const result = await api<Business>(`/businesses/${draft.id}/logo`, { method: "DELETE" }); setDraft(result); setSavedSnapshot(JSON.stringify(result)); setConfirmDeleteLogo(false); setRows(await api<Business[]>("/businesses")); setNotice("Logotipo eliminado."); })}>Confirmar eliminación</button><button type="button" disabled={busy} onClick={() => setConfirmDeleteLogo(false)}>Cancelar</button></div>)}
        </div>}
      </section>
      <section className="admin-photos"><h3>Fotografías</h3><p>Hasta 8 imágenes. Se optimizan a WebP y se eliminan los metadatos de origen.</p>
        {!draft.id ? <p>Guarda la ficha antes de añadir fotografías.</p> : <label className={`admin-upload${busy ? " is-disabled" : ""}`}><span>Añadir fotografía</span><small>JPEG, PNG o WebP · máx. 8 MB ({draft.photos.length}/8)</small><input className="sr-only" disabled={busy} type="file" accept="image/jpeg,image/png,image/webp" onChange={e => {
          const file = e.target.files?.[0]; if (!file) return; const body = new FormData(); body.append("file", file); e.target.value = "";
          run(async () => { const result = await api<Business>(`/businesses/${draft.id}/photos`, { method: "POST", body }); setDraft(result); setSavedSnapshot(JSON.stringify(result)); setRows(await api<Business[]>("/businesses")); setNotice("Imagen añadida."); });
        }} /></label>}
        <div className="admin-photo-grid">{draft.photos.map(photo => <article key={photo.id}><img src={photo.url} alt={photo.alt} loading="lazy" decoding="async" /><label>Texto alternativo<input maxLength={150} value={photo.alt} onChange={e => edit("photos", draft.photos.map(p => p.id === photo.id ? { ...p, alt: e.target.value } : p))} /></label><label>Orden<input type="number" min={0} max={100} value={photo.order} onChange={e => edit("photos", draft.photos.map(p => p.id === photo.id ? { ...p, order: Number(e.target.value) } : p))} /></label><label className="admin-check"><input type="checkbox" checked={photo.cover} onChange={e => edit("photos", draft.photos.map(p => p.id === photo.id ? { ...p, cover: e.target.checked } : p))} />Portada</label><div><button type="button" disabled={busy} onClick={() => updatePhoto(photo)}>Guardar imagen</button>{confirmDeletePhotoId === photo.id ? <><button type="button" className="admin-danger" disabled={busy} onClick={() => updatePhoto(photo, true)}>Eliminar foto</button><button type="button" disabled={busy} onClick={() => setConfirmDeletePhotoId(null)}>Cancelar</button></> : <button type="button" className="admin-danger" disabled={busy} onClick={() => setConfirmDeletePhotoId(photo.id)}>Eliminar</button>}</div></article>)}</div>
      </section></> }</section></div>}
    {tab === "metrics" && <section className="admin-report"><h1>Uso anónimo del tótem (últimos 90 días)</h1><p>Se registran tipos de interacción y tiempos de respuesta. Las consultas y los datos personales de visitantes no se almacenan. Un QR mostrado no confirma que haya sido escaneado.</p>{tabLoading ? <p className="admin-loading" role="status">Cargando métricas…</p> : <><div className="admin-table-wrap"><table><thead><tr><th>Interacción</th><th>Cantidad</th><th>Tiempo medio</th></tr></thead><tbody>{metrics.map(m => <tr key={m.event}><td>{EVENT_LABELS[m.event] ?? m.event}</td><td>{m.count}</td><td>{m.average_ms === null ? "—" : `${m.average_ms} ms`}</td></tr>)}</tbody></table></div>{!metrics.length && <p>Aún no hay interacciones registradas.</p>}</>}</section>}
    {tab === "audit" && <section className="admin-report"><h1>Registro de auditoría</h1><p>Últimas 200 operaciones. Los cambios incluyen una copia de los datos anteriores y posteriores.</p>{tabLoading ? <p className="admin-loading" role="status">Cargando auditoría…</p> : logs.length ? logs.map(log => <details key={log.id}><summary><strong>{log.action}</strong> · Usuario {log.user_id} · {new Date(log.at + (log.at.endsWith("Z") ? "" : "Z")).toLocaleString("es-CL")}</summary><pre>{JSON.stringify(log.detail, null, 2)}</pre></details>) : <p>Aún no hay operaciones registradas.</p>}</section>}
    {tab === "users" && <section className="admin-report"><div className="admin-editor-heading"><h1>Equipo autorizado</h1><button onClick={() => setUserDraft({ ...blankUser })}>+ Nuevo usuario</button></div>{tabLoading ? <p className="admin-loading" role="status">Cargando usuarios…</p> : <div className="admin-table-wrap"><table><thead><tr><th>Nombre</th><th>Correo</th><th>Rol</th><th>Estado</th><th>Acción</th></tr></thead><tbody>{users.map(u => <tr key={u.id}><td>{u.name}</td><td>{u.email}</td><td>{u.role}</td><td>{u.active ? "Activo" : "Inactivo"}</td><td><button onClick={() => setUserDraft({ ...u, password: "" })}>Editar</button></td></tr>)}</tbody></table></div>}
      {userDraft && <form className="admin-user-form" onSubmit={e => { e.preventDefault(); run(async () => { await api(userDraft.id ? `/users/${userDraft.id}` : "/users", { method: userDraft.id ? "PUT" : "POST", body: JSON.stringify(userDraft) }); setUsers(await api<User[]>("/users")); setUserDraft(null); setNotice("Usuario guardado."); }); }}><h2>{userDraft.id ? "Editar usuario" : "Nuevo usuario"}</h2><div className="admin-fields"><label>Nombre<input required value={userDraft.name} onChange={e => setUserDraft({ ...userDraft, name: e.target.value })} /></label><label>Correo<input required type="email" value={userDraft.email} onChange={e => setUserDraft({ ...userDraft, email: e.target.value })} /></label><label>Rol<select value={userDraft.role} onChange={e => setUserDraft({ ...userDraft, role: e.target.value })}><option>Operador Territorial</option><option>Administrador</option></select></label><label>{userDraft.id ? "Nueva contraseña (opcional)" : "Contraseña"}<input type="password" required={!userDraft.id} minLength={12} autoComplete="new-password" value={userDraft.password} onChange={e => setUserDraft({ ...userDraft, password: e.target.value })} /></label><label className="admin-check"><input type="checkbox" checked={userDraft.active} onChange={e => setUserDraft({ ...userDraft, active: e.target.checked })} />Usuario activo</label></div><button className="admin-primary" disabled={busy}>Guardar usuario</button><button type="button" onClick={() => setUserDraft(null)}>Cancelar</button></form>}
    </section>}
  </main>;
}
