import React, { useState } from 'react';
import { Play, Cpu } from 'lucide-react';
import { Activity, ExecutionConfig } from '../types';
import { SHOTS } from '../utils/glossary';
import { ActionButton } from './ActionButton';
import { DefinitionButton } from './Definition';

interface ExecutionControlBarProps {
  config: ExecutionConfig;
  onConfigChange: (newConfig: ExecutionConfig) => void;
  onShotsValidChange: (valid: boolean) => void;
  onExecute: () => void;
  activity: Activity;
  shotsRef?: React.Ref<HTMLInputElement>;
}

const MAX_SHOTS = 100000;

function isValidShots(text: string): boolean {
  return /^\d+$/.test(text) && Number(text) >= 1 && Number(text) <= MAX_SHOTS;
}

export const ExecutionControlBar: React.FC<ExecutionControlBarProps> = ({
  config,
  onConfigChange,
  onShotsValidChange,
  onExecute,
  activity,
  shotsRef
}) => {
  const loading = activity !== 'idle';
  // Holds exactly what was typed, so the box can be cleared and retyped.
  const [shotsText, setShotsText] = useState(String(config.shots));
  const shotsValid = isValidShots(shotsText);

  const handleShotsChange = (text: string) => {
    setShotsText(text);
    onShotsValidChange(isValidShots(text));
    if (isValidShots(text)) {
      onConfigChange({ ...config, shots: Number(text), backend_id: 'aer_simulator' });
    }
  };

  return (
    <div className="panel run-bar">
      <div className="row row-title">
        <Cpu className="icon icon-accent" />
        <span className="text-strong">Local Qiskit Aer simulator</span>
      </div>

      <div className="row">
        <label htmlFor="shot-count" className="field-label">Shots (Trials):</label>
        <input
          ref={shotsRef}
          id="shot-count"
          type="number"
          value={shotsText}
          min={1}
          max={MAX_SHOTS}
          step={256}
          onChange={(e) => handleShotsChange(e.target.value)}
          aria-invalid={!shotsValid}
          aria-describedby={shotsValid ? undefined : 'shot-count-problem'}
          disabled={loading}
          className="input input-number"
        />
        <DefinitionButton entry={SHOTS} label="What are shots?" />
        {!shotsValid && (
          <p id="shot-count-problem" className="text-small text-warning">
            Enter a whole number from 1 to 100,000.
          </p>
        )}
      </div>

      <ActionButton
        onClick={onExecute}
        blocked={loading}
        disabled={!shotsValid}
        className="button button-run"
      >
        <Play className={`icon ${activity === 'running' ? 'spin' : ''}`} />
        Run on local simulator
      </ActionButton>
    </div>
  );
};
