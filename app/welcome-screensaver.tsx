import { useEffect, useState } from 'react';
import { ArrowRight, Compass, Hand, Sparkles } from 'lucide-react';
import './welcome-screensaver.css';

interface WelcomeScreensaverProps {
  placeCount: number;
  leaving?: boolean;
  onExplore: () => void;
  onAskQuibar: () => void;
}

const useReducedMotion = () => {
  const [reduced, setReduced] = useState(
    () =>
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches,
  );

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return;
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    const onChange = () => setReduced(mq.matches);
    mq.addEventListener?.('change', onChange);
    return () => mq.removeEventListener?.('change', onChange);
  }, []);

  return reduced;
};

export default function WelcomeScreensaver({
  placeCount,
  leaving = false,
  onExplore,
  onAskQuibar,
}: WelcomeScreensaverProps) {
  const reducedMotion = useReducedMotion();
  const [fallbackStill, setFallbackStill] = useState(false);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        onExplore();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [onExplore]);

  const avatarSrc = reducedMotion || fallbackStill ? '/quibar/idle.png' : '/quibar/hello.webp';

  return (
    <div
      className={`welcome-screensaver${leaving ? ' is-leaving' : ''}`}
      role={leaving ? undefined : 'dialog'}
      aria-modal={leaving ? undefined : 'true'}
      aria-hidden={leaving || undefined}
      aria-labelledby={leaving ? undefined : 'welcome-screensaver-title'}
      aria-describedby={leaving ? undefined : 'welcome-screensaver-desc'}
      onClick={leaving ? undefined : onExplore}
    >
      <div className="welcome-ribbon" aria-hidden="true" />
      <img
        className="welcome-watermark"
        src="/brand/colbun-isotipo.svg"
        alt=""
        aria-hidden="true"
      />

      <div className="welcome-inner">
        <div className="welcome-top-bar">
          <img
            src="/brand/colbun-imagotipo.svg"
            alt="Colbún, Transforma, Impulsa, Sueña"
            className="welcome-brand-logo"
          />
          <span className="welcome-badge">
            Circuito Angostura · Santa Bárbara · Quilaco · Alto Biobío
          </span>
        </div>

        <div className="welcome-mascot-wrap" aria-hidden="true">
          <span className="welcome-mascot-ring" />
          <img
            className="welcome-mascot"
            src={avatarSrc}
            alt="Quíbar, guía interactivo del circuito Angostura del Biobío"
            width={240}
            height={240}
            decoding="async"
            onError={() => setFallbackStill(true)}
          />
        </div>

        <h1 id="welcome-screensaver-title" className="welcome-title">
          ¡Hola! Soy <em>Quíbar</em>
        </h1>

        <p id="welcome-screensaver-desc" className="welcome-subtitle">
          Descubre comercios locales, miradores y rutas del circuito Angostura del Biobío
          {placeCount > 0 ? ` (${placeCount} lugares disponibles)` : ''}.
        </p>

        <div
          className="welcome-actions"
          onClick={(event) => event.stopPropagation()}
        >
          <button
            type="button"
            className="welcome-btn welcome-btn-primary"
            onClick={onExplore}
          >
            <Compass size={24} aria-hidden="true" />
            <span>Explorar el mapa</span>
            <ArrowRight size={22} aria-hidden="true" />
          </button>

          <button
            type="button"
            className="welcome-btn welcome-btn-secondary"
            onClick={onAskQuibar}
          >
            <Sparkles size={24} aria-hidden="true" />
            <span>Pregúntale a Quíbar</span>
            <ArrowRight size={22} aria-hidden="true" />
          </button>
        </div>

        <p className="welcome-touch-hint">
          <Hand size={18} aria-hidden="true" />
          <span>Toca la pantalla para comenzar</span>
        </p>
      </div>
    </div>
  );
}
