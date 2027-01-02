import React, { useId, useMemo, useRef, useState } from 'react';
import { GlossaryEntry, splitTerms } from '../utils/glossary';

/** One open definition at a time, closed by its own button, Close or Escape. */
function useDefinition() {
  const [open, setOpen] = useState<GlossaryEntry | null>(null);
  const boxId = useId();
  const openedFrom = useRef<HTMLButtonElement | null>(null);

  const close = () => {
    setOpen(null);
    openedFrom.current?.focus();
  };
  const closeOnEscape = (event: React.KeyboardEvent) => {
    if (event.key === 'Escape' && open) close();
  };
  const buttonProps = (entry: GlossaryEntry) => ({
    type: 'button' as const,
    'aria-expanded': open === entry,
    'aria-controls': boxId,
    onKeyDown: closeOnEscape,
    onClick: (event: React.MouseEvent<HTMLButtonElement>) => {
      openedFrom.current = event.currentTarget;
      setOpen(open === entry ? null : entry);
    },
  });

  const box = (
    <div id={boxId} className={open ? 'definition' : undefined}>
      {/* Always rendered: screen readers announce text added to an existing live region. */}
      <div aria-live="polite">
        {open && (
          <p>
            <strong>{open.name}:</strong> <span>{open.definition}</span>
          </p>
        )}
      </div>
      {open && (
        <button type="button" onClick={close} onKeyDown={closeOnEscape} className="button">
          Close
        </button>
      )}
    </div>
  );

  return { buttonProps, box };
}

/** Text in which the first use of each known term opens its definition. */
export const DefinedText: React.FC<{ text: string }> = ({ text }) => {
  const { buttonProps, box } = useDefinition();
  const parts = useMemo(() => splitTerms(text), [text]);

  return (
    <>
      <p>
        {parts.map((part) =>
          typeof part === 'string' ? (
            part
          ) : (
            <button key={part.entry.name} {...buttonProps(part.entry)} className="term">
              {part.text}
            </button>
          )
        )}
      </p>
      {box}
    </>
  );
};

export const DefinitionButton: React.FC<{ entry: GlossaryEntry; label: string }> = ({ entry, label }) => {
  const { buttonProps, box } = useDefinition();

  return (
    <div className="definition-field">
      <button {...buttonProps(entry)} className="term">
        {label}
      </button>
      {box}
    </div>
  );
};
