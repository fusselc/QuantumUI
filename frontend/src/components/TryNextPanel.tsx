import React from 'react';
import { ActionButton } from './ActionButton';

interface TryNextPanelProps {
  suggestions: string[];
  onSuggestion: (prompt: string) => void;
  onChangeShots: () => void;
  blocked: boolean;
}

export const TryNextPanel: React.FC<TryNextPanelProps> = ({ suggestions, onSuggestion, onChangeShots, blocked }) => (
  <section className="panel" aria-labelledby="try-next-title">
    <h3 id="try-next-title" className="panel-title">Try changing something</h3>
    <div className="row">
      {suggestions.map((suggestion) => (
        <ActionButton
          key={suggestion}
          blocked={blocked}
          onClick={() => onSuggestion(suggestion)}
          className="button button-chip"
        >
          {suggestion}
        </ActionButton>
      ))}
      <ActionButton blocked={blocked} onClick={onChangeShots} className="button button-chip">
        Change the number of shots
      </ActionButton>
    </div>
  </section>
);
