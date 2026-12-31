import React, { useMemo, useState } from 'react';
import { FileDiff, Sparkles, PenLine } from 'lucide-react';
import { CodeVersionEntry } from '../types';
import { computeLineDiff, formatDiffSummary } from '../utils/lineDiff';
import { ScrollRegion } from './ScrollRegion';

interface DiffVersionOption {
  id: string;
  label: string;
  versionLabel: string;
  author: 'ai' | 'user';
  code: string;
  timestamp?: string;
  isUnsavedDraft: boolean;
}

interface CodeDiffPanelProps {
  versions: CodeVersionEntry[];
  currentCode: string;
}

function ProvenanceBadge({
  author,
  isUnsavedDraft,
}: {
  author: 'ai' | 'user';
  isUnsavedDraft: boolean;
}) {
  const isUser = author === 'user';
  return (
    <span
      className={`badge ${
        isUser
          ? 'badge-warning'
          : 'badge-info'
      }`}
    >
      {isUser ? (
        <PenLine className="icon icon-small" aria-hidden="true" />
      ) : (
        <Sparkles className="icon icon-small" aria-hidden="true" />
      )}
      {isUser ? 'Edited by You' : 'AI-Generated Draft'}
      {isUnsavedDraft ? ' (Unsaved)' : ''}
    </span>
  );
}

export const CodeDiffPanel: React.FC<CodeDiffPanelProps> = ({ versions, currentCode }) => {
  const [selectedBaseId, setSelectedBaseId] = useState<string | null>(null);
  const [selectedCompareId, setSelectedCompareId] = useState<string | null>(null);

  const options = useMemo<DiffVersionOption[]>(() => {
    const savedOptions: DiffVersionOption[] = versions.map((entry) => {
      const authorLabel = entry.author === 'user' ? 'Edited by You' : 'AI-Generated Draft';
      return {
        id: `v${entry.version}`,
        label: `v${entry.version} — ${authorLabel}`,
        versionLabel: `v${entry.version}`,
        author: entry.author,
        code: entry.code,
        timestamp: entry.timestamp,
        isUnsavedDraft: false,
      };
    });

    if (savedOptions.length === 0) {
      return savedOptions;
    }

    const latestSaved = savedOptions[savedOptions.length - 1];
    if (computeLineDiff(latestSaved.code, currentCode).hasChanges) {
      savedOptions.push({
        id: 'draft',
        label: 'Unsaved Draft — Edited by You',
        versionLabel: 'Unsaved Draft',
        author: 'user',
        code: currentCode,
        isUnsavedDraft: true,
      });
    }

    return savedOptions;
  }, [versions, currentCode]);

  if (options.length < 2) {
    const singleVersion = options[0];
    return (
      <section className="panel" aria-label="What changed code diff">
        <div className="row row-spread">
          <div className="row row-title">
            <FileDiff className="icon icon-accent" aria-hidden="true" />
            <h3 className="panel-title">What Changed? (Code Diff)</h3>
          </div>
          {singleVersion && (
            <div className="row text-small">
              <span className="code-font">{singleVersion.versionLabel}</span>
              <ProvenanceBadge
                author={singleVersion.author}
                isUnsavedDraft={singleVersion.isUnsavedDraft}
              />
            </div>
          )}
        </div>
        <p className="text-small text-muted">
          Edit the Qiskit code above (or re-validate / run after modifying it) to inspect a line-by-line diff and AI vs. User provenance.
        </p>
      </section>
    );
  }

  const hasDraft = options[options.length - 1].isUnsavedDraft;
  const defaultBase = hasDraft ? options[0] : options[options.length - 2];
  const defaultCompare = options[options.length - 1];

  const baseOption = options.find((opt) => opt.id === selectedBaseId) ?? defaultBase;
  const compareOption = options.find((opt) => opt.id === selectedCompareId) ?? defaultCompare;

  const diff = computeLineDiff(baseOption.code, compareOption.code);
  const summary = formatDiffSummary(diff);

  return (
    <section className="panel" aria-label="What changed code diff">
      <div className="row row-spread row-ruled">
        <div className="row row-title">
          <FileDiff className="icon icon-accent" aria-hidden="true" />
          <h3 className="panel-title">What Changed? (Code Diff)</h3>
        </div>
        <span
          role="status"
          className={`badge code-font ${diff.hasChanges ? 'badge-info' : ''}`}
        >
          {summary}
        </span>
      </div>

      {/* Base vs Compared Selectors */}
      <div className="pair-grid">
        <div className="field">
          <label htmlFor="diff-base-version" className="field-label">
            Base Version
          </label>
          <select
            id="diff-base-version"
            value={baseOption.id}
            onChange={(e) => setSelectedBaseId(e.target.value)}
            className="input"
          >
            {options.map((opt) => (
              <option key={opt.id} value={opt.id}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>

        <div className="field">
          <label htmlFor="diff-compare-version" className="field-label">
            Compared Version
          </label>
          <select
            id="diff-compare-version"
            value={compareOption.id}
            onChange={(e) => setSelectedCompareId(e.target.value)}
            className="input"
          >
            {options.map((opt) => (
              <option key={opt.id} value={opt.id}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Provenance Headers */}
      <div className="pair-grid">
        <div className="well row row-spread">
          <span className="text-strong">
            Base: <span className="code-font">{baseOption.versionLabel}</span>
          </span>
          <ProvenanceBadge
            author={baseOption.author}
            isUnsavedDraft={baseOption.isUnsavedDraft}
          />
        </div>
        <div className="well row row-spread">
          <span className="text-strong">
            Compared: <span className="code-font">{compareOption.versionLabel}</span>
          </span>
          <ProvenanceBadge
            author={compareOption.author}
            isUnsavedDraft={compareOption.isUnsavedDraft}
          />
        </div>
      </div>

      {/* Line-by-Line Diff Table */}
      {!diff.hasChanges ? (
        <div className="well">
          No changes between these versions — both selections contain identical Qiskit code.
        </div>
      ) : (
        <ScrollRegion label="Code differences" className="table-scroll">
          <table className="data-table diff-table">
            <caption>
              Line-by-line Qiskit code diff between {baseOption.versionLabel} and {compareOption.versionLabel}
            </caption>
            <thead>
              <tr>
                <th scope="col">Base</th>
                <th scope="col">New</th>
                <th scope="col">Change</th>
                <th scope="col">Code</th>
              </tr>
            </thead>
            <tbody>
              {diff.lines.map((line, index) => {
                const rowClassName =
                  line.type === 'added'
                    ? 'diff-added'
                    : line.type === 'removed'
                      ? 'diff-removed'
                      : 'diff-same';

                const marker = line.type === 'added' ? '+' : line.type === 'removed' ? '-' : ' ';
                const srLabel =
                  line.type === 'added' ? 'Added' : line.type === 'removed' ? 'Removed' : 'Unchanged';

                return (
                  <tr
                    key={`${line.type}-${line.oldLineNumber ?? 'n'}-${line.newLineNumber ?? 'n'}-${index}`}
                    className={rowClassName}
                  >
                    <td className="diff-line-number">
                      {line.oldLineNumber ?? '—'}
                    </td>
                    <td className="diff-line-number">
                      {line.newLineNumber ?? '—'}
                    </td>
                    <td className="text-strong">
                      <span aria-hidden="true">{marker}</span>
                      <span className="sr-only">{srLabel}</span>
                    </td>
                    <td className="diff-code">
                      {line.content}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </ScrollRegion>
      )}
    </section>
  );
};
