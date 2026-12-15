import { useEffect, useMemo, useState } from 'react';
import type { FormEvent } from 'react';
import AdminLocationPicker from './admin-location-picker';
export const sectors = ['Santa Bárbara', 'Huequecura', 'Ralco', 'Quilaco'];
const categories = ['Mirador', 'Naturaleza', 'Patrimonio', 'Plaza', 'Actividad', 'Cultura'];
type Interest = { demo: boolean; id?: string; name: string; category: string; commune: string; sector: string; description: string; latitude: number | null; longitude: number | null; access: string; hours: string; source: string; access_verified: boolean; status: string };
type Station = { name: string; latitude: number | null; longitude: number | null; source: string; verified: boolean };
type Api = <T>(path: string, options?: RequestInit) => Promise<T>;
const blank: Interest = { demo: false, name: '', category: 'Mirador', commune: 'Santa Bárbara', sector: 'Santa Bárbara', description: '', latitude: null, longitude: null, access: '', hours: '', source: '', access_verified: false, status: 'Pendiente' };
export default function TerritoryAdmin({ api, administrator, communes }: { api: Api; administrator: boolean; communes: string[] }) {
  const [rows, setRows] = useState<Interest[]>([]);
  const [search, setSearch] = useState('');
  const [filter, setFilter] = useState('Todos');
  const [draft, setDraft] = useState<Interest | null>(null);
  const [savedSnapshot, setSavedSnapshot] = useState('');
  const [pendingSelect, setPendingSelect] = useState<{ label: string; next: Interest } | null>(null);
  const [station, setStation] = useState<Station | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  const isDirty = Boolean(draft && JSON.stringify(draft) !== savedSnapshot);
  const statusCounts = useMemo(() => {
    const counts: Record<string, number> = { Todos: rows.length, Pendiente: 0, Aprobado: 0, Suspendido: 0 };
    for (const r of rows) counts[r.status] = (counts[r.status] ?? 0) + 1;
    return counts;
  }, [rows]);
  const filteredRows = useMemo(
    () => rows.filter(r => (filter === 'Todos' || r.status === filter) && `${r.name} ${r.sector} ${r.category}`.toLocaleLowerCase().includes(search.toLocaleLowerCase())),
    [rows, filter, search],
  );

  function loadAll() {
    setLoading(true);
    setError('');
    Promise.all([api<Interest[]>('/interests'), api<Station>('/station')])
      .then(([r, s]) => { setRows(r); setStation(s); })
      .catch(e => setError((e as Error).message))
      .finally(() => setLoading(false));
  }

  useEffect(() => { loadAll(); }, []);

  function openInterest(next: Interest) {
    setDraft(next);
    setSavedSnapshot(JSON.stringify(next));
    setPendingSelect(null);
    setMessage('');
  }

  function requestOpen(label: string, next: Interest) {
    if (isDirty) {
      setPendingSelect({ label, next });
      return;
    }
    openInterest(next);
  }

  async function save(e: FormEvent, isStation = false) {
    e.preventDefault(); setBusy(true); setError(''); setMessage('');
    try {
      if (isStation && station) { setStation(await api<Station>('/station', { method: 'PUT', body: JSON.stringify(station) })); setMessage('Ubicación del tótem actualizada.'); }
      else if (draft) { const saved = await api<Interest>(draft.id ? `/interests/${draft.id}` : '/interests', { method: draft.id ? 'PUT' : 'POST', body: JSON.stringify(draft) }); setDraft(saved); setSavedSnapshot(JSON.stringify(saved)); setPendingSelect(null); setRows(await api<Interest[]>('/interests')); setMessage(saved.status === 'Aprobado' ? 'Atractivo guardado y publicado en el tótem.' : 'Atractivo guardado. Solo los aprobados con acceso verificado aparecen en el tótem.'); }
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  function edit(key: keyof Interest, value: unknown) {
    setDraft(d => d ? {
      ...d, [key]: value,
      ...((key === 'latitude' || key === 'longitude') && d[key] !== value ? { access_verified: false } : {}),
    } : null);
  }
  function locateInterest(latitude: number, longitude: number) {
    setDraft(d => d && !busy ? {
      ...d, latitude, longitude,
      access_verified: d.latitude === latitude && d.longitude === longitude ? d.access_verified : false,
    } : d);
  }
  function locateStation(latitude: number, longitude: number) {
    setStation(s => s && administrator && !busy ? {
      ...s, latitude, longitude,
      verified: s.latitude === latitude && s.longitude === longitude ? s.verified : false,
    } : s);
  }
  return <>
    {error && <div role="alert" className="admin-error"><span>{error}</span><button type="button" onClick={loadAll}>Reintentar</button></div>}
    {message && <p role="status" className="admin-notice">{message}</p>}
    {pendingSelect && <div className="admin-confirm-bar" role="alert"><span>Tienes cambios sin guardar en este atractivo. ¿Descartar para {pendingSelect.label}?</span><div className="admin-confirm-actions"><button type="button" className="admin-danger" onClick={() => openInterest(pendingSelect.next)}>Descartar y continuar</button><button type="button" onClick={() => setPendingSelect(null)}>Seguir editando</button></div></div>}
    <div className="admin-workspace"><aside className="admin-list"><div className="admin-list-heading"><h1>Atractivos del circuito</h1><button disabled={busy} onClick={() => requestOpen('crear un nuevo atractivo', { ...blank })}>+ Nuevo atractivo</button></div>
      <label className="sr-only" htmlFor="territory-search">Buscar atractivos</label><input id="territory-search" placeholder="Buscar por nombre o sector" value={search} onChange={e => setSearch(e.target.value)} />
      <div className="admin-filter-chips" role="group" aria-label="Filtrar atractivos por estado">
        {(['Todos', 'Pendiente', 'Aprobado', 'Suspendido'] as const).map(s => (
          <button key={s} type="button" className={filter === s ? 'active' : ''} aria-pressed={filter === s} onClick={() => setFilter(s)}>
            {s} <span>{statusCounts[s] ?? 0}</span>
          </button>
        ))}
      </div>
      <div className="admin-business-list">
        {loading ? <p className="admin-loading" role="status">Cargando atractivos…</p> : filteredRows.map(r => <button key={r.id} disabled={busy} className={r.id === draft?.id ? 'selected' : ''} onClick={() => { if (r.id === draft?.id) return; requestOpen(`abrir «${r.name}»`, { ...r, status: !administrator && r.status === 'Aprobado' ? 'Pendiente' : r.status }); }}><strong>{r.name}</strong><span>{r.sector} · {r.category}</span><small className={`status-${r.status}`}>{r.status}{r.demo ? " · Demostración" : ""}</small></button>)}
        {!loading && !rows.length && <p className="admin-empty-filter">Aún no hay atractivos registrados.</p>}
        {!loading && rows.length > 0 && !filteredRows.length && <div className="admin-empty-filter"><p>Ningún atractivo coincide con el filtro actual.</p><button type="button" onClick={() => { setSearch(''); setFilter('Todos'); }}>Limpiar filtros</button></div>}
      </div></aside>
    <section className="admin-editor">{draft ? <form onSubmit={e => void save(e)}><div className="admin-editor-heading"><h2>{draft.name || 'Nuevo atractivo'}</h2><div className="admin-editor-actions">{isDirty && <span className="admin-dirty-badge" role="status">Cambios sin guardar</span>}<button className="admin-primary" disabled={busy}>{busy ? 'Guardando…' : 'Guardar atractivo'}</button></div></div>
      <p className="admin-form-legend">Los campos marcados con <span className="admin-req" aria-hidden="true" /> son obligatorios.</p>
      <fieldset disabled={busy}><legend>Información del atractivo</legend><div className="admin-fields">
        <label className="wide"><span className="admin-label-text">Nombre<span className="admin-req" aria-hidden="true" /></span><input required minLength={2} maxLength={150} value={draft.name} onChange={e => edit('name', e.target.value)} /></label>
        <label>Sector<select value={draft.sector} onChange={e => edit('sector', e.target.value)}>{sectors.map(s => <option key={s}>{s}</option>)}</select></label>
        <label>Comuna<select value={draft.commune} onChange={e => edit('commune', e.target.value)}>{communes.map(s => <option key={s}>{s}</option>)}</select></label>
        <label>Tipo de atractivo<select value={draft.category} onChange={e => edit('category', e.target.value)}>{categories.map(s => <option key={s}>{s}</option>)}</select></label>
        <label>Horarios (opcional)<input maxLength={255} placeholder="Ej: Abierto todo el año" value={draft.hours} onChange={e => edit('hours', e.target.value)} /></label>
        <label className="wide"><span className="admin-label-text">Descripción<span className="admin-req" aria-hidden="true" /></span><textarea required minLength={5} maxLength={4000} rows={3} value={draft.description} onChange={e => edit('description', e.target.value)} /></label>
      </div></fieldset>
      <fieldset disabled={busy}><legend>Ubicación y acceso verificado</legend><div className="admin-fields">
        <AdminLocationPicker key={draft.id ?? 'new-interest'} latitude={draft.latitude} longitude={draft.longitude} disabled={busy} onChange={locateInterest} />
        <label><span className="admin-label-text">Latitud<span className="admin-req" aria-hidden="true" /></span><input required type="number" step="any" min={-90} max={90} value={draft.latitude ?? ''} onChange={e => edit('latitude', e.target.value === '' ? null : Number(e.target.value))} /></label>
        <label><span className="admin-label-text">Longitud<span className="admin-req" aria-hidden="true" /></span><input required type="number" step="any" min={-180} max={180} value={draft.longitude ?? ''} onChange={e => edit('longitude', e.target.value === '' ? null : Number(e.target.value))} /></label>
        <label className="wide"><span className="admin-label-text">Cómo acceder<span className="admin-req" aria-hidden="true" /></span><input required minLength={5} maxLength={1000} placeholder="Ej: Acceso peatonal señalizado desde el mirador principal" value={draft.access} onChange={e => edit('access', e.target.value)} /></label>
        <label className="wide"><span className="admin-label-text">Fuente de verificación<span className="admin-req" aria-hidden="true" /></span><input required minLength={5} maxLength={1000} placeholder="Ej: Visita en terreno con equipo territorial" value={draft.source} onChange={e => edit('source', e.target.value)} /></label>
        <label>Estado<select value={draft.status} onChange={e => edit('status', e.target.value)}>{['Pendiente', ...(administrator ? ['Aprobado'] : []), 'Suspendido'].map(s => <option key={s}>{s}</option>)}</select></label>
        <label className="admin-check"><input type="checkbox" checked={draft.demo ?? false} onChange={e => edit('demo', e.target.checked)} />Datos ficticios de demostración</label>
        <label className="admin-check wide"><input type="checkbox" checked={draft.access_verified} onChange={e => edit('access_verified', e.target.checked)} />He verificado la ubicación y el acceso descrito</label>
      </div></fieldset></form> : <div className="admin-empty"><h2>Atractivos del circuito</h2><p>Registra lugares de Santa Bárbara, Huequecura y Ralco. Identifica los lugares ficticios como datos de demostración.</p></div>}</section></div>
    {station && <div className="admin-station-wrap"><section className="admin-editor"><form onSubmit={e => void save(e, true)}><div className="admin-editor-heading"><h2>Ubicación de este tótem</h2><button className="admin-primary" disabled={!administrator || busy}>{busy ? 'Guardando…' : 'Guardar ubicación'}</button></div><p className="admin-hint">Las rutas parten de esta ubicación. Solo un administrador puede cambiarla.</p><fieldset disabled={!administrator || busy}><legend>Punto de origen del circuito</legend><div className="admin-fields"><AdminLocationPicker key="station-map" latitude={station.latitude} longitude={station.longitude} disabled={!administrator || busy} onChange={locateStation} /><label>Nombre<input required minLength={2} maxLength={150} value={station.name} onChange={e => setStation({ ...station, name:e.target.value })} /></label><label>Fuente de verificación<input required minLength={5} maxLength={1000} value={station.source} onChange={e => setStation({ ...station, source:e.target.value })} /></label><label>Latitud del tótem<input required type="number" step="any" min={-90} max={90} value={station.latitude ?? ''} onChange={e => setStation({ ...station, latitude: e.target.value === '' ? null : Number(e.target.value), verified: false })} /></label><label>Longitud del tótem<input required type="number" step="any" min={-180} max={180} value={station.longitude ?? ''} onChange={e => setStation({ ...station, longitude: e.target.value === '' ? null : Number(e.target.value), verified: false })} /></label><label className="admin-check wide"><input type="checkbox" checked={station.verified} onChange={e => setStation({ ...station, verified:e.target.checked })} />Ubicación verificada</label></div></fieldset></form></section></div>}
  </>;
}
