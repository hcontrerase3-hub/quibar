import { useRef, useState } from 'react';
import { ArrowBigUp, ArrowBigUpDash, Check, CornerDownLeft, Delete, KeyboardOff } from 'lucide-react';
import './touch-keyboard.css';

type LayoutMode = 'text' | 'symbols';
type ShiftMode = 'off' | 'once' | 'caps';

interface TouchKeyboardProps {
  title: string;
  submitLabel: string;
  onKey: (value: string) => void;
  onBackspace: () => void;
  onSubmit: () => void;
  onClose: () => void;
}

/* Distribución española es-ES inspirada en mohsen77sk/angular-touch-keyboard */
const TEXT_ROWS: readonly (readonly string[])[] = [
  ['q', 'w', 'e', 'r', 't', 'y', 'u', 'i', 'o', 'p'],
  ['a', 's', 'd', 'f', 'g', 'h', 'j', 'k', 'l', 'ñ'],
  ['z', 'x', 'c', 'v', 'b', 'n', 'm'],
];

const SYMBOL_ROWS: readonly (readonly string[])[] = [
  ['1', '2', '3', '4', '5', '6', '7', '8', '9', '0'],
  ['á', 'é', 'í', 'ó', 'ú', 'ü', '¿', '?', '¡', '!'],
  ['-', '/', ':', ';', '(', ')', '@'],
];

export default function TouchKeyboard({
  title,
  submitLabel,
  onKey,
  onBackspace,
  onSubmit,
  onClose,
}: TouchKeyboardProps) {
  const [layout, setLayout] = useState<LayoutMode>('text');
  const [shift, setShift] = useState<ShiftMode>('off');
  const lastShiftTap = useRef(0);

  const isUpper = layout === 'text' && shift !== 'off';
  const rows = layout === 'text' ? TEXT_ROWS : SYMBOL_ROWS;

  const preventFocusLoss = (event: React.PointerEvent<HTMLButtonElement>) => {
    event.preventDefault();
  };

  const handleCharacter = (raw: string) => {
    const output = isUpper ? raw.toLocaleUpperCase('es-ES') : raw;
    onKey(output);
    if (shift === 'once') {
      setShift('off');
    }
  };

  const handleShift = () => {
    const now = Date.now();
    if (shift === 'off') {
      setShift('once');
    } else if (shift === 'once' && now - lastShiftTap.current < 450) {
      setShift('caps');
    } else {
      setShift('off');
    }
    lastShiftTap.current = now;
  };

  const toggleLayout = () => {
    setLayout((current) => (current === 'text' ? 'symbols' : 'text'));
    setShift('off');
  };

  return (
    <div
      className="touch-kb"
      role="group"
      aria-label="Teclado táctil"
    >
      <div className="touch-kb-header">
        <span className="touch-kb-title">{title}</span>
        <button
          type="button"
          className="touch-kb-close"
          onPointerDown={preventFocusLoss}
          onClick={onClose}
          aria-label="Cerrar teclado"
        >
          <KeyboardOff size={18} aria-hidden="true" />
          <span>Ocultar teclado</span>
        </button>
      </div>

      <div className="touch-kb-rows">
        {/* Fila 1 */}
        <div className="touch-kb-row">
          {rows[0].map((char) => {
            const label = isUpper ? char.toLocaleUpperCase('es-ES') : char;
            return (
              <button
                key={char}
                type="button"
                className="touch-kb-key"
                onPointerDown={preventFocusLoss}
                onClick={() => handleCharacter(char)}
              >
                {label}
              </button>
            );
          })}
        </div>

        {/* Fila 2 */}
        <div className="touch-kb-row">
          {rows[1].map((char) => {
            const label = isUpper ? char.toLocaleUpperCase('es-ES') : char;
            return (
              <button
                key={char}
                type="button"
                className="touch-kb-key"
                onPointerDown={preventFocusLoss}
                onClick={() => handleCharacter(char)}
              >
                {label}
              </button>
            );
          })}
        </div>

        {/* Fila 3: Shift / ABC + letras/símbolos + Backspace */}
        <div className="touch-kb-row">
          {layout === 'text' ? (
            <button
              type="button"
              className={`touch-kb-key touch-kb-fn touch-kb-wide ${shift !== 'off' ? 'is-active' : ''}`}
              aria-label={shift === 'caps' ? 'Bloqueo de mayúsculas activo' : 'Mayúsculas'}
              aria-pressed={shift !== 'off'}
              onPointerDown={preventFocusLoss}
              onClick={handleShift}
            >
              {shift === 'caps' ? (
                <ArrowBigUpDash size={21} aria-hidden="true" />
              ) : (
                <ArrowBigUp size={21} aria-hidden="true" />
              )}
            </button>
          ) : (
            <button
              type="button"
              className="touch-kb-key touch-kb-fn touch-kb-wide"
              aria-label="Volver a letras"
              onPointerDown={preventFocusLoss}
              onClick={toggleLayout}
            >
              ABC
            </button>
          )}

          {rows[2].map((char) => {
            const label = isUpper ? char.toLocaleUpperCase('es-ES') : char;
            return (
              <button
                key={char}
                type="button"
                className="touch-kb-key"
                onPointerDown={preventFocusLoss}
                onClick={() => handleCharacter(char)}
              >
                {label}
              </button>
            );
          })}

          <button
            type="button"
            className="touch-kb-key touch-kb-fn touch-kb-wide"
            aria-label="Borrar"
            onPointerDown={preventFocusLoss}
            onClick={onBackspace}
          >
            <Delete size={20} aria-hidden="true" />
          </button>
        </div>

        {/* Fila 4: ?123, coma, Espacio, punto, Enviar */}
        <div className="touch-kb-row touch-kb-bottom">
          <button
            type="button"
            className={`touch-kb-key touch-kb-fn touch-kb-mode ${layout === 'symbols' ? 'is-active' : ''}`}
            aria-label={layout === 'text' ? 'Números y tildes' : 'Letras'}
            aria-pressed={layout === 'symbols'}
            onPointerDown={preventFocusLoss}
            onClick={toggleLayout}
          >
            {layout === 'text' ? '?123' : 'ABC'}
          </button>

          <button
            type="button"
            className="touch-kb-key touch-kb-fn touch-kb-punct"
            aria-label="Coma"
            onPointerDown={preventFocusLoss}
            onClick={() => onKey(',')}
          >
            ,
          </button>

          <button
            type="button"
            className="touch-kb-key touch-kb-space"
            onPointerDown={preventFocusLoss}
            onClick={() => onKey(' ')}
          >
            Espacio
          </button>

          <button
            type="button"
            className="touch-kb-key touch-kb-fn touch-kb-punct"
            aria-label="Punto"
            onPointerDown={preventFocusLoss}
            onClick={() => onKey('.')}
          >
            .
          </button>

          <button
            type="button"
            className="touch-kb-key touch-kb-submit"
            onPointerDown={preventFocusLoss}
            onClick={onSubmit}
          >
            {submitLabel === 'Preguntar' ? (
              <CornerDownLeft size={18} aria-hidden="true" />
            ) : (
              <Check size={18} aria-hidden="true" />
            )}
            <span>{submitLabel}</span>
          </button>
        </div>
      </div>
    </div>
  );
}
