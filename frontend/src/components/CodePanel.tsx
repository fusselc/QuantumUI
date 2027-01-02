import React, { useState } from 'react';
import { Code, Copy, Check, Play, ShieldCheck, RefreshCw } from 'lucide-react';
import { Activity, ValidationReport } from '../types';
import { ActionButton } from './ActionButton';

interface CodePanelProps {
  code: string;
  isUserEdited: boolean;
  onCodeChange: (newCode: string) => void;
  onValidate: () => void;
  onRun: () => void;
  /** False while the shot count beside the main Run button cannot be used. */
  canRun: boolean;
  validationReport?: ValidationReport;
  activity: Activity;
  hasUncheckedEdit?: boolean;
  /** True when this code failed on its last run, which a check alone cannot always predict. */
  runFailed?: boolean;
}

export const CodePanel: React.FC<CodePanelProps> = ({
  code,
  isUserEdited,
  onCodeChange,
  onValidate,
  onRun,
  canRun,
  validationReport,
  activity,
  hasUncheckedEdit = false,
  runFailed = false
}) => {
  const loading = activity !== 'idle';
  const [copied, setCopied] = useState(false);

  const handleCopy = () => {
    navigator.clipboard.writeText(code);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="panel">
      <div className="row row-spread">
        <div className="row">
          <Code className="icon icon-accent" />
          <h3 className="panel-title">Generated Qiskit Code</h3>
          <span className={`badge ${
            isUserEdited
              ? 'badge-warning'
              : 'badge-info'
          }`}>
            {isUserEdited ? 'Edited by You' : 'AI-Generated Draft'}
          </span>
        </div>

        <div className="row">
          <ActionButton
            onClick={onValidate}
            blocked={loading}
            className="button"
            title="Re-validate Python syntax and quantum circuit"
          >
            <RefreshCw className={`icon icon-small ${activity === 'validating' ? 'spin' : ''}`} />
            Re-Validate
          </ActionButton>
          <button
            type="button"
            onClick={handleCopy}
            className="button"
          >
            {copied ? <Check className="icon icon-small text-success" /> : <Copy className="icon icon-small" />}
            {copied ? 'Copied' : 'Copy'}
          </button>
        </div>
      </div>

      <textarea
        aria-label="Generated Qiskit Code"
        value={code}
        onChange={(e) => onCodeChange(e.target.value)}
        readOnly={loading}
        rows={10}
        spellCheck={false}
        className="input input-code code-font custom-scrollbar"
      />

      <div className="row">
        <ActionButton
          onClick={onRun}
          blocked={loading || !canRun}
          aria-describedby={canRun ? undefined : 'run-code-blocked'}
          className="button button-run"
        >
          <Play className={`icon ${activity === 'running' ? 'spin' : ''}`} />
          Run this code
        </ActionButton>
        {!canRun && (
          <p id="run-code-blocked" className="text-small text-warning">
            Enter a valid shot count above to run.
          </p>
        )}
      </div>

      {hasUncheckedEdit && (
        <p className="text-small text-warning">
          Not checked since your edit. Validate or run it to check it.
        </p>
      )}

      {validationReport && !hasUncheckedEdit && (
        <div className={`notice ${
          !validationReport.is_valid
            ? 'notice-danger'
            : runFailed
              ? 'notice-warning'
              : 'notice-success'
        }`}>
          <ShieldCheck className="icon" />
          <div>
            {!(validationReport.is_valid && runFailed) && (
              <span className="text-strong">
                {validationReport.is_valid ? 'Validation Passed' : 'Validation Issues Detected'}:
              </span>
            )}
            {validationReport.is_valid ? (
              <span>
                {runFailed
                  ? 'The check found no problems, but this code failed when it ran.'
                  : ' No problems found. Run it to see results.'}
              </span>
            ) : (
              <ul className="error-list">
                {validationReport.errors.map((err, i) => (
                  <li key={i}>{err}</li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
