import React from 'react';
import { Sparkles, ArrowRight } from 'lucide-react';
import { Activity } from '../types';
import { ActionButton } from './ActionButton';

interface PromptBoxProps {
  promptText: string;
  onPromptChange: (text: string) => void;
  onSubmit: () => void;
  suggestionChips: string[];
  activity: Activity;
}

const PROGRESS: Partial<Record<Activity, string>> = {
  opening: 'Opening the experiment...',
  generating: 'Turning your idea into a quantum circuit...',
};

export const PromptBox: React.FC<PromptBoxProps> = ({
  promptText,
  onPromptChange,
  onSubmit,
  suggestionChips,
  activity
}) => {
  const loading = activity !== 'idle';

  return (
    <div className="panel">
      <div className="row row-spread">
        <label htmlFor="nl-prompt" className="panel-title">
          <Sparkles className="icon icon-accent" />
          Describe your quantum experiment in plain English
        </label>
        <span className="text-small text-muted">No programming required</span>
      </div>

      <div>
        <textarea
          id="nl-prompt"
          value={promptText}
          onChange={(e) => onPromptChange(e.target.value)}
          placeholder="e.g. Create a 2-qubit circuit, put qubit 0 into superposition, entangle it with qubit 1, and measure both."
          rows={3}
          disabled={loading}
          className="input input-area"
        />
      </div>

      {suggestionChips.length > 0 && (
        <div className="row">
          <span className="text-small text-muted">Suggestions:</span>
          {suggestionChips.map((chip, idx) => (
            <button
              key={idx}
              type="button"
              onClick={() => onPromptChange(chip)}
              className="button button-chip"
            >
              {chip}
            </button>
          ))}
        </div>
      )}

      <div className="row row-end">
        {/* Always rendered: screen readers announce text added to an existing status region. */}
        <p role="status" className="text-small text-muted">
          {PROGRESS[activity]}
        </p>
        <ActionButton
          onClick={onSubmit}
          blocked={loading}
          disabled={!promptText.trim()}
          className="button button-primary"
        >
          Generate Circuit
          <ArrowRight className="icon icon-small" />
        </ActionButton>
      </div>
    </div>
  );
};
