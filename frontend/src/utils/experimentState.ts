import { ExperimentRecord } from '../types';

/** The code in the editor. An emptied editor stays empty rather than falling back to the original. */
export function currentCode(experiment: ExperimentRecord): string {
  return experiment.user_edited_code ?? experiment.generated_code;
}

/** True while the editor holds code the backend has not validated or run. */
export function hasUncheckedEdit(experiment: ExperimentRecord): boolean {
  const checked = experiment.circuit_source_code;
  return checked !== undefined && checked !== null && checked !== currentCode(experiment);
}

/** True when the last run used different code from what the editor shows now. */
export function resultIsStale(experiment: ExperimentRecord): boolean {
  const version = experiment.execution_result.backend_metadata.code_version;
  const ran = experiment.code_version_history.find((entry) => entry.version === version);
  return ran !== undefined && ran.code !== currentCode(experiment);
}
