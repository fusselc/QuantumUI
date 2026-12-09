import React, { useMemo, useState } from 'react';
import { FileDiff, Sparkles, PenLine } from 'lucide-react';
import { CodeVersionEntry } from '../types';
import { computeLineDiff, formatDiffSummary } from '../utils/lineDiff';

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
      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium border ${
        isUser
          ? 'bg-amber-950/70 text-amber-200 border-amber-700/80'
          : 'bg-sky-950/70 text-sky-200 border-sky-700/80'
      }`}
    >
      {isUser ? (
        <PenLine className="w-3 h-3" aria-hidden="true" />
      ) : (
        <Sparkles className="w-3 h-3" aria-hidden="true" />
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
      <section className="glass-panel p-4 flex flex-col gap-2" aria-label="What changed code diff">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <FileDiff className="w-4 h-4 text-cyan-400" aria-hidden="true" />
            <h3 className="text-sm font-semibold text-slate-200">What Changed? (Code Diff)</h3>
          </div>
          {singleVersion && (
            <div className="flex items-center gap-2 text-xs text-slate-300">
              <span className="font-mono font-semibold">{singleVersion.versionLabel}</span>
              <ProvenanceBadge
                author={singleVersion.author}
                isUnsavedDraft={singleVersion.isUnsavedDraft}
              />
            </div>
          )}
        </div>
        <p className="text-xs text-slate-400 leading-relaxed">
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
    <section className="glass-panel p-4 flex flex-col gap-4" aria-label="What changed code diff">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
        <div className="flex items-center gap-2">
          <FileDiff className="w-4 h-4 text-cyan-400" aria-hidden="true" />
          <h3 className="text-sm font-semibold text-slate-200">What Changed? (Code Diff)</h3>
        </div>
        <span
          role="status"
          className={`text-xs font-mono px-2.5 py-0.5 rounded-full border ${
            diff.hasChanges
              ? 'bg-cyan-950/60 text-cyan-200 border-cyan-800/70'
              : 'bg-slate-900 text-slate-300 border-slate-700'
          }`}
        >
          {summary}
        </span>
      </div>

      {/* Base vs Compared Selectors */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <div className="flex flex-col gap-1">
          <label htmlFor="diff-base-version" className="text-xs font-semibold text-slate-300">
            Base Version
          </label>
          <select
            id="diff-base-version"
            value={baseOption.id}
            onChange={(e) => setSelectedBaseId(e.target.value)}
            className="bg-slate-900 border border-slate-700 text-slate-200 text-xs rounded-lg px-2.5 py-2 focus:border-cyan-400 focus:outline-none focus:ring-2 focus:ring-cyan-400"
          >
            {options.map((opt) => (
              <option key={opt.id} value={opt.id}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>

        <div className="flex flex-col gap-1">
          <label htmlFor="diff-compare-version" className="text-xs font-semibold text-slate-300">
            Compared Version
          </label>
          <select
            id="diff-compare-version"
            value={compareOption.id}
            onChange={(e) => setSelectedCompareId(e.target.value)}
            className="bg-slate-900 border border-slate-700 text-slate-200 text-xs rounded-lg px-2.5 py-2 focus:border-cyan-400 focus:outline-none focus:ring-2 focus:ring-cyan-400"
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
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
        <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5 flex flex-wrap items-center justify-between gap-2">
          <span className="font-semibold text-slate-200">
            Base: <span className="font-mono">{baseOption.versionLabel}</span>
          </span>
          <ProvenanceBadge
            author={baseOption.author}
            isUnsavedDraft={baseOption.isUnsavedDraft}
          />
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5 flex flex-wrap items-center justify-between gap-2">
          <span className="font-semibold text-slate-200">
            Compared: <span className="font-mono">{compareOption.versionLabel}</span>
          </span>
          <ProvenanceBadge
            author={compareOption.author}
            isUnsavedDraft={compareOption.isUnsavedDraft}
          />
        </div>
      </div>

      {/* Line-by-Line Diff Table */}
      {!diff.hasChanges ? (
        <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 text-xs text-slate-300">
          No changes between these versions — both selections contain identical Qiskit code.
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left font-mono border border-slate-800 rounded-lg overflow-hidden">
            <caption className="text-left px-3 py-2 font-sans text-cyan-300 font-medium bg-slate-950">
              Line-by-line Qiskit code diff between {baseOption.versionLabel} and {compareOption.versionLabel}
            </caption>
            <thead className="bg-slate-900 text-slate-300 font-sans">
              <tr>
                <th scope="col" className="px-2.5 py-1.5 font-semibold w-14">Base</th>
                <th scope="col" className="px-2.5 py-1.5 font-semibold w-14">New</th>
                <th scope="col" className="px-2 py-1.5 font-semibold w-12">Change</th>
                <th scope="col" className="px-3 py-1.5 font-semibold">Code</th>
              </tr>
            </thead>
            <tbody>
              {diff.lines.map((line, index) => {
                const rowClass =
                  line.type === 'added'
                    ? 'bg-emerald-950/40 text-emerald-200'
                    : line.type === 'removed'
                      ? 'bg-rose-950/40 text-rose-200'
                      : 'bg-slate-950/60 text-slate-400';

                const marker = line.type === 'added' ? '+' : line.type === 'removed' ? '-' : ' ';
                const srLabel =
                  line.type === 'added' ? 'Added' : line.type === 'removed' ? 'Removed' : 'Unchanged';

                return (
                  <tr
                    key={`${line.type}-${line.oldLineNumber ?? 'n'}-${line.newLineNumber ?? 'n'}-${index}`}
                    className={`border-t border-slate-800/80 ${rowClass}`}
                  >
                    <td className="px-2.5 py-1 text-slate-500 select-none">
                      {line.oldLineNumber ?? '—'}
                    </td>
                    <td className="px-2.5 py-1 text-slate-500 select-none">
                      {line.newLineNumber ?? '—'}
                    </td>
                    <td className="px-2 py-1 font-bold">
                      <span aria-hidden="true">{marker}</span>
                      <span className="sr-only">{srLabel}</span>
                    </td>
                    <td className="px-3 py-1 whitespace-pre-wrap break-all">
                      {line.content}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
};
