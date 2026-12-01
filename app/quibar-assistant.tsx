import { useEffect, useRef, useState } from 'react';
import { ArrowRight, Check, MapPin, Minimize2, Navigation, Send, Sparkles, Square, Volume2 } from 'lucide-react';
import type { AssistantMood, Place, QuickReply } from './map-types';
import './quibar-assistant.css';

export type AssistantEntry = {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  placeKey?: string | null;
  action?: 'focus_place' | 'show_route' | 'suggest_stop' | 'preview_detour' | 'info';
};

export type QuibarVisualState = 'idle' | 'thinking' | 'pointing' | 'presenting' | 'speaking' | 'happy';

// Mapa de assets por estado: listo para enchufar futuras poses WebP/Lottie sin tocar lógica.
const QUIBAR_STATE_ASSETS: Record<QuibarVisualState, { motion: string; still: string }> = {
  idle: { motion: '/quibar/hello.webp', still: '/quibar/idle.png' },
  thinking: { motion: '/quibar/hello.webp', still: '/quibar/idle.png' },
  pointing: { motion: '/quibar/hello.webp', still: '/quibar/idle.png' },
  presenting: { motion: '/quibar/hello.webp', still: '/quibar/idle.png' },
  speaking: { motion: '/quibar/hello.webp', still: '/quibar/idle.png' },
  happy: { motion: '/quibar/hello.webp', still: '/quibar/idle.png' },
};

const STARTER_CHIPS: QuickReply[] = [
  { label: 'Acampar en Huequecura', kind: 'prompt', query: 'Quiero acampar por Huequecura' },
  { label: 'Dónde comer', kind: 'prompt', query: 'Quiero comer algo rico' },
  { label: 'Miradores cerca', kind: 'prompt', query: 'Busco miradores para pasear' },
];

type Props = {
  open: boolean;
  thinking: boolean;
  speaking: boolean;
  routeReady: boolean;
  selected: boolean;
  mood: AssistantMood;
  hidden: boolean;
  keyboardOpen: boolean;
  ready: boolean;
  disabled: boolean;
  entries: AssistantEntry[];
  quickReplies: QuickReply[];
  places: Place[];
  input: string;
  narrationId: string;
  onInputChange: (value: string) => void;
  onFocusKeyboard: () => void;
  onSend: (text?: string) => void;
  onQuickReply: (chip: QuickReply) => void;
  onFocusPlace: (placeKey: string) => void;
  onListen: () => void;
  onToggle: (open: boolean) => void;
};

export default function QuibarAssistant({
  open,
  thinking,
  speaking,
  routeReady,
  selected,
  mood,
  hidden,
  keyboardOpen,
  ready,
  disabled,
  entries,
  quickReplies,
  places,
  input,
  narrationId,
  onInputChange,
  onFocusKeyboard,
  onSend,
  onQuickReply,
  onFocusPlace,
  onListen,
  onToggle,
}: Props) {
  const [dismissed, setDismissed] = useState(false);
  const logRef = useRef<HTMLDivElement>(null);

  const visualState: QuibarVisualState = thinking
    ? 'thinking'
    : speaking
      ? 'speaking'
      : open
        ? mood
        : 'idle';

  const asset = QUIBAR_STATE_ASSETS[visualState];
  const compactMessage = thinking
    ? 'Estoy buscando en el circuito…'
    : speaking
      ? 'Escucha mi guía del recorrido.'
      : routeReady
        ? '¡Tu ruta está lista!'
        : selected
          ? '¿Quieres saber más o sumar una parada?'
          : '¡Hola! Soy Quíbar. Pregúntame dónde ir.';

  const statusSubtitle = thinking
    ? 'Consultando catálogo y rutas…'
    : speaking
      ? 'Narrando tu recorrido…'
      : mood === 'pointing'
        ? 'Mira lo que destaqué en el mapa'
        : 'Guía interactivo del circuito';

  useEffect(() => {
    if (!open || !logRef.current) return;
    const node = logRef.current;
    node.scrollTop = node.scrollHeight;
  }, [entries.length, thinking, open]);

  if (hidden) return null;

  const chips = quickReplies.length ? quickReplies : !entries.length ? STARTER_CHIPS : [];

  return (
    <div
      className={`quibar-stage ${open ? 'is-expanded' : 'is-compact'} ${keyboardOpen ? 'is-keyboard-open' : ''}`}
      data-state={visualState}
    >
      <div className="quibar-mascot-col">
        {!open && !dismissed && (
          <div className="quibar-bubble">
            <button
              type="button"
              className="quibar-dismiss"
              aria-label="Ocultar saludo de Quíbar"
              onClick={() => setDismissed(true)}
            >
              ×
            </button>
            <p role="status">{compactMessage}</p>
          </div>
        )}
        <button
          type="button"
          className="quibar-character"
          aria-label={open ? 'Minimizar asistente virtual Quíbar' : 'Abrir asistente virtual Quíbar'}
          aria-expanded={open}
          onClick={() => {
            setDismissed(false);
            onToggle(!open);
          }}
        >
          <img className="quibar-motion" src={asset.motion} alt="" />
          <img className="quibar-still" src={asset.still} alt="" />
          {!open && <span className="quibar-cta">Pregúntame</span>}
        </button>
      </div>

      {open && (
        <section className="quibar-dock" aria-label="Conversación interactiva con Quíbar">
          <header className="quibar-dock-header">
            <div className="quibar-dock-title">
              <Sparkles size={18} aria-hidden="true" />
              <div>
                <h2>Quíbar</h2>
                <p role="status">{statusSubtitle}</p>
              </div>
            </div>
            <div className="quibar-dock-actions">
              {narrationId && (
                <button
                  type="button"
                  className="quibar-icon-btn"
                  aria-label={speaking ? 'Detener voz de Quíbar' : 'Escuchar a Quíbar'}
                  onClick={onListen}
                >
                  {speaking ? <Square size={17} /> : <Volume2 size={18} />}
                </button>
              )}
              <button
                type="button"
                className="quibar-icon-btn"
                aria-label="Minimizar asistente Quíbar"
                onClick={() => onToggle(false)}
              >
                <Minimize2 size={18} />
              </button>
            </div>
          </header>

          <div className="quibar-dock-log" ref={logRef} role="log" aria-live="polite">
            {!entries.length && (
              <p className="quibar-welcome">
                Dime qué quieres hacer (por ejemplo, <strong>acampar por Huequecura</strong>) y te muestro los lugares y caminos en el mapa.
              </p>
            )}
            {entries.map((entry) => {
              const target = entry.placeKey ? places.find((p) => p.key === entry.placeKey) : null;
              return (
                <div key={entry.id} className={`quibar-msg ${entry.role} ${entry.action ?? ''}`}>
                  <p>{entry.text}</p>
                  {target && entry.role === 'assistant' && (
                    <button
                      type="button"
                      className="quibar-place-pill"
                      onClick={() => onFocusPlace(target.key)}
                    >
                      <MapPin size={15} aria-hidden="true" />
                      <span>Ver en el mapa: {target.name}</span>
                      <ArrowRight size={15} aria-hidden="true" />
                    </button>
                  )}
                </div>
              );
            })}
            {thinking && (
              <div className="quibar-msg assistant is-thinking" role="status">
                <span className="quibar-dots" aria-hidden="true">
                  <i />
                  <i />
                  <i />
                </span>
                <span>Quíbar está consultando lugares y caminos…</span>
              </div>
            )}
          </div>

          {chips.length > 0 && !thinking && (
            <div className="quibar-chips" role="group" aria-label="Acciones sugeridas">
              {chips.map((chip, idx) => (
                <button
                  key={`${chip.kind}-${chip.label}-${idx}`}
                  type="button"
                  style={{ ['--chip-index' as string]: idx }}
                  className={`quibar-chip kind-${chip.kind}`}
                  disabled={disabled}
                  onClick={() => onQuickReply(chip)}
                >
                  {chip.kind === 'confirm_stop' && <Check size={16} aria-hidden="true" />}
                  {chip.kind === 'confirm_route' && <Navigation size={15} aria-hidden="true" />}
                  <span>{chip.label}</span>
                </button>
              ))}
            </div>
          )}

          <form
            className="quibar-dock-form"
            onSubmit={(e) => {
              e.preventDefault();
              onSend();
            }}
          >
            <label className="sr-only" htmlFor="quibar-dock-input">
              Pregúntale a Quíbar
            </label>
            <input
              id="quibar-dock-input"
              inputMode="none"
              maxLength={250}
              value={input}
              onFocus={onFocusKeyboard}
              onChange={(e) => onInputChange(e.target.value)}
              placeholder="Ej: Quiero acampar por Huequecura…"
            />
            <button
              type="submit"
              aria-label="Enviar pregunta a Quíbar"
              disabled={thinking || !input.trim() || !ready || disabled}
            >
              <Send size={18} />
            </button>
          </form>
        </section>
      )}
    </div>
  );
}
