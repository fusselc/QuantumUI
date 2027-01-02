import React, { useState } from 'react';
import { Code, Copy, Check, ShieldCheck, RefreshCw } from 'lucide-react';
import { ValidationReport } from '../types';

interface CodePanelProps {
  code: string;
  isUserEdited: boolean;
  onCodeChange: (newCode: string) => void;
  onValidate: () => void;
  validationReport?: ValidationReport;
  isLoading: boolean;
  hasUncheckedEdit?: boolean;
}

export const CodePanel: React.FC<CodePanelProps> = ({
  code,
  isUserEdited,
  onCodeChange,
  onValidate,
  validationReport,
  isLoading,
  hasUncheckedEdit = false
}) => {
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
          <button
            type="button"
            onClick={onValidate}
            disabled={isLoading}
            className="button"
            title="Re-validate Python syntax and quantum circuit"
          >
            <RefreshCw className={`icon icon-small ${isLoading ? 'spin' : ''}`} />
            Re-Validate
          </button>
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
        readOnly={isLoading}
        rows={10}
        spellCheck={false}
        className="input input-code code-font custom-scrollbar"
      />

      {hasUncheckedEdit && (
        <p className="text-small text-warning">
          Not checked since your edit. Validate or run it to check it.
        </p>
      )}

      {validationReport && !hasUncheckedEdit && (
        <div className={`notice ${
          validationReport.is_valid
            ? 'notice-success'
            : 'notice-danger'
        }`}>
          <ShieldCheck className="icon" />
          <div>
            <span className="text-strong">
              {validationReport.is_valid ? 'Static AST Validation Passed' : 'Validation Issues Detected'}:
            </span>
            {validationReport.is_valid ? (
              <span> Syntax verified, imports safe, zero offensive patterns.</span>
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
