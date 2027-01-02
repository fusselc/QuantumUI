import React from 'react';
import { Eye } from 'lucide-react';
import { CircuitOperation } from '../types';
import { ScrollRegion } from './ScrollRegion';

interface CircuitVisualizerProps {
  operations: CircuitOperation[];
  circuitDescription?: string;
  stale: boolean;
  matchedName?: string;
  /** Shown instead of a circuit when no experiment is open. */
  emptyMessage?: string;
  headingRef?: React.Ref<HTMLHeadingElement>;
}

const gateClassName: Record<string, string> = {
  h: 'gate-h',
  cx: 'gate-cx',
  measure: 'gate-measure',
};

const CircuitDetails: React.FC<Pick<CircuitVisualizerProps, 'operations' | 'circuitDescription'>> = ({
  operations,
  circuitDescription
}) => (
  <>
    <ScrollRegion label="Circuit diagram" className="well circuit-canvas custom-scrollbar">
      {operations.length === 0 ? (
        <span className="empty-note">No circuit operations yet.</span>
      ) : (
        <div className="circuit-wire" aria-hidden="true">
          <div className="gate gate-start code-font">
            |0⟩
          </div>
          {operations.map((gate, i) => (
            <React.Fragment key={`${gate.name}-${i}`}>
              <div className="wire" />
              <div className={`gate code-font ${gateClassName[gate.name] ?? ''}`}>
                <span>{gate.label}</span>
                <span className="gate-qubits">
                  {gate.qubits.length > 0 ? `q[${gate.qubits.join(',')}]` : ''}
                </span>
              </div>
            </React.Fragment>
          ))}
        </div>
      )}
    </ScrollRegion>

    <ScrollRegion label="Circuit operations" className="table-scroll">
      <table className="data-table">
        <caption>
          Operations in this circuit
        </caption>
        <thead>
          <tr>
            <th scope="col">Step</th>
            <th scope="col">Operation</th>
            <th scope="col">What it does</th>
          </tr>
        </thead>
        <tbody>
          {operations.length === 0 ? (
            <tr>
              <td colSpan={3} className="text-muted">
                {circuitDescription || 'No operations to describe yet.'}
              </td>
            </tr>
          ) : (
            operations.map((gate, i) => (
              <tr key={`${gate.summary}-${i}`}>
                <td>{i + 1}</td>
                <td>{gate.label}</td>
                <td>{gate.summary}</td>
              </tr>
            ))
          )}
        </tbody>
      </table>
    </ScrollRegion>
  </>
);

export const CircuitVisualizer: React.FC<CircuitVisualizerProps> = ({
  operations,
  circuitDescription,
  stale,
  matchedName,
  emptyMessage,
  headingRef
}) => {
  return (
    <div className="panel">
      <div className="row row-title">
        <Eye className="icon icon-accent" />
        <h3 ref={headingRef} tabIndex={-1} className="panel-title">Circuit</h3>
      </div>

      {/* Always rendered: screen readers announce text added to an existing status region. */}
      <div role="status">
        {matchedName && <p className="match-label">Matched: {matchedName}</p>}
      </div>

      {stale && (
        <p className="text-small text-warning">
          You edited the code. This diagram still describes the last circuit QuantumUI built. Validate or run to refresh it.
        </p>
      )}

      {emptyMessage ? (
        <p className="empty-note">{emptyMessage}</p>
      ) : (
        <CircuitDetails operations={operations} circuitDescription={circuitDescription} />
      )}
    </div>
  );
};
