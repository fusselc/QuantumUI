import { ExperimentRecord } from '../types';

/** A saved experiment as the API returns it, before any run. */
export function makeRecord(templateId: string, overrides: Partial<ExperimentRecord> = {}): ExperimentRecord {
  return {
    schema_version: '1.1.0',
    experiment_id: `exp-${templateId}`,
    owner_id: 'anonymous_local',
    created_at: '2026-12-31T00:00:00Z',
    updated_at: '2026-12-31T00:00:00Z',
    prompt_text: 'prompt',
    template_id: templateId,
    generated_code: 'generated code',
    code_version_history: [
      { version: 1, code: 'generated code', author: 'ai', timestamp: '2026-12-31T00:00:00Z' },
    ],
    circuit_operations: [],
    circuit_source_code: 'generated code',
    execution_config: {
      primitive_type: 'Sampler',
      backend_id: 'aer_simulator',
      shots: 1024,
      mode: 'job',
      transpiler_settings: { optimization_level: 1 },
    },
    execution_result: { backend_metadata: {}, status: 'Draft', timestamps: {} },
    explanation_by_level: {
      beginner: 'Written for beginners.',
      intermediate: 'Written for intermediates.',
      technical: 'Written for experts.',
    },
    sharing_state: {
      private: true,
      repository: false,
      dataset: false,
      social: false,
      research_package: false,
      consent_timestamps: {},
    },
    provenance: {
      qiskit_version: '1',
      qiskit_aer_version: '1',
      adapter_used: 'offline_generator',
      schema_version: '1.1.0',
      hardware_confirmed: false,
    },
    ...overrides,
  };
}

/** The same experiment after version 1 of its code ran. */
export function makeCompleteRecord(templateId: string, overrides: Partial<ExperimentRecord> = {}): ExperimentRecord {
  return makeRecord(templateId, {
    execution_result: {
      raw_result: { '0': 600, '1': 424 },
      backend_metadata: { code_version: 1 },
      status: 'Complete',
      timestamps: {},
    },
    ...overrides,
  });
}
