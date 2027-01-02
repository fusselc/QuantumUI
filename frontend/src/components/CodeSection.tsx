import React, { useId, useState } from 'react';
import { ChevronDown, ChevronRight } from 'lucide-react';

interface CodeSectionProps {
  children: React.ReactNode;
}

/** Keeps the code out of a beginner's way. Its contents stay mounted, so closing it loses nothing. */
export const CodeSection: React.FC<CodeSectionProps> = ({ children }) => {
  const [open, setOpen] = useState(false);
  const bodyId = useId();
  const Chevron = open ? ChevronDown : ChevronRight;

  return (
    <div className="code-section">
      <h3>
        <button
          type="button"
          aria-expanded={open}
          aria-controls={bodyId}
          onClick={() => setOpen((value) => !value)}
          className="button section-toggle"
        >
          <Chevron className="icon icon-accent" aria-hidden="true" />
          See and edit the code
        </button>
      </h3>
      <div id={bodyId} hidden={!open}>
        <div className="code-section-body">{children}</div>
      </div>
    </div>
  );
};
