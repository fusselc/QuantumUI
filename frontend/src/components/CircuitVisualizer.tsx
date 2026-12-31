import React from 'react';
import { Eye } from 'lucide-react';
import { CircuitOperation } from '../types';

interface CircuitVisualizerProps {
  operations: CircuitOperation[];
  circuitDescription?: string;
  stale: boolean;
  matchedName?: string;
}

function gateClass(name: string): string {
  if (name === 'h') return 'bg-cyan-900/80 text-cyan-300 border border-cyan-700';
  if (name === 'cx') return 'bg-purple-900/80 text-purple-300 border border-purple-700';
  if (name === 'measure') return 'bg-emerald-900/80 text-emerald-300 border border-emerald-700';
  return 'bg-slate-800 text-slate-200 border border-slate-700';
}

export const CircuitVisualizer: React.FC<CircuitVisualizerProps> = ({
  operations,
  circuitDescription,
  stale,
  matchedName
}) => {
  return (
    <div className="glass-panel p-4 flex flex-col gap-3">
      <div className="flex items-center gap-2">
        <Eye className="w-4 h-4 text-cyan-400" />
        <h3 className="text-sm font-semibold text-slate-200">Circuit</h3>
      </div>

      {/* Always rendered: screen readers announce text added to an existing status region. */}
      <div role="status">
        {matchedName && <p className="text-xs text-cyan-300">Matched: {matchedName}</p>}
      </div>

      {stale && (
        <p className="text-xs text-amber-200/90">
          You edited the code. This diagram still describes the last circuit QuantumUI built. Validate or run to refresh it.
        </p>
      )}

      <div className="bg-slate-950/90 p-4 rounded-lg border border-slate-800/80 overflow-x-auto custom-scrollbar min-h-[110px] flex items-center">
        {operations.length === 0 ? (
          <span className="text-xs text-slate-500 italic">No circuit operations yet.</span>
        ) : (
          <div className="flex items-center gap-3 min-w-max" aria-hidden="true">
            <div className="px-2 py-1 bg-slate-900 text-slate-400 rounded text-[11px] font-mono border border-slate-800">
              |0⟩
            </div>
            {operations.map((gate, i) => (
              <React.Fragment key={`${gate.name}-${i}`}>
                <div className="h-[2px] w-6 bg-slate-700" />
                <div className={`px-2.5 py-1.5 rounded text-xs font-mono font-bold shadow flex flex-col items-center justify-center min-w-[36px] ${gateClass(gate.name)}`}>
                  <span>{gate.label}</span>
                  <span className="text-[9px] font-normal text-slate-400">
                    {gate.qubits.length > 0 ? `q[${gate.qubits.join(',')}]` : ''}
                  </span>
                </div>
              </React.Fragment>
            ))}
          </div>
        )}
      </div>

      <table className="w-full text-xs text-left text-slate-300 border border-slate-800 rounded-lg overflow-hidden">
        <caption className="text-left px-3 py-2 text-cyan-300 font-medium bg-slate-950">
          Operations in this circuit
        </caption>
        <thead className="bg-slate-900 text-slate-400">
          <tr>
            <th scope="col" className="px-3 py-2 font-medium">Step</th>
            <th scope="col" className="px-3 py-2 font-medium">Operation</th>
            <th scope="col" className="px-3 py-2 font-medium">What it does</th>
          </tr>
        </thead>
        <tbody>
          {operations.length === 0 ? (
            <tr>
              <td colSpan={3} className="px-3 py-2 text-slate-500">
                {circuitDescription || 'No operations to describe yet.'}
              </td>
            </tr>
          ) : (
            operations.map((gate, i) => (
              <tr key={`${gate.summary}-${i}`} className="border-t border-slate-800">
                <td className="px-3 py-2">{i + 1}</td>
                <td className="px-3 py-2">{gate.label}</td>
                <td className="px-3 py-2">{gate.summary}</td>
              </tr>
            ))
          )}
        </tbody>
      </table>
    </div>
  );
};
