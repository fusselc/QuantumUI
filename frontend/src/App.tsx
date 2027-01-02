import React, { useState, useEffect, useCallback, useMemo, useRef } from 'react';
import { api } from './api/client';
import {
  Activity,
  Template,
  ExecutionStatus,
  ExperimentRecord,
  ExplanationLevel
} from './types';
import { StatusBadge } from './components/StatusBadge';
import { PromptBox } from './components/PromptBox';
import { TemplateCard } from './components/TemplateCard';
import { CircuitVisualizer } from './components/CircuitVisualizer';
import { TryNextPanel } from './components/TryNextPanel';
import { CodeSection } from './components/CodeSection';
import { CodePanel } from './components/CodePanel';
import { CodeDiffPanel } from './components/CodeDiffPanel';
import { ExecutionControlBar } from './components/ExecutionControlBar';
import { ExplanationPanel } from './components/ExplanationPanel';
import { WelcomePanel } from './components/WelcomePanel';
import { ResultPanel } from './components/ResultPanel';
import { ResultComparisonPanel, ComparisonRunOption } from './components/ResultComparisonPanel';
import { SharingPanel } from './components/SharingPanel';
import { currentCode, hasUncheckedEdit, resultIsStale } from './utils/experimentState';
import { Atom, Shield, AlertCircle } from 'lucide-react';

function getErrorMessage(err: unknown): string {
  // fetch throws a TypeError when no answer came back, with a message such as "Failed to fetch".
  if (err instanceof TypeError) {
    return 'QuantumUI could not reach its local server. Check that the backend is running, then try again.';
  }
  if (err && typeof err === 'object' && 'detail' in err && typeof err.detail === 'string' && err.detail) {
    return err.detail;
  }
  if (err instanceof Error) {
    return err.message;
  }
  return 'An unexpected error occurred.';
}

// GHZ is built into the prompt matcher and is not in the template catalog.
const GHZ_EXPERIMENT = { id: 'ghz-3qubit', name: 'GHZ State (3 qubits)' };

function experimentName(id: string | undefined, templates: Template[]): string | undefined {
  if (id === GHZ_EXPERIMENT.id) return GHZ_EXPERIMENT.name;
  return templates.find((tpl) => tpl.template_id === id)?.name;
}

function shortPromptLabel(prompt: string): string {
  const trimmed = prompt.trim();
  return trimmed.length > 36 ? `${trimmed.slice(0, 33)}...` : trimmed;
}

function extractComparisonRuns(records: ExperimentRecord[]): ComparisonRunOption[] {
  const options: ComparisonRunOption[] = [];
  for (const rec of records) {
    const promptTag = shortPromptLabel(rec.prompt_text || rec.template_id || 'Experiment');
    if (rec.execution_history && rec.execution_history.length > 0) {
      for (const run of rec.execution_history) {
        const isNoisy = Boolean(run.noise_metadata?.enabled || run.backend_metadata?.noise_enabled);
        const depth =
          typeof run.backend_metadata?.transpiled_depth === 'number'
            ? run.backend_metadata.transpiled_depth
            : undefined;
        options.push({
          id: `${rec.experiment_id}:${run.run_id}`,
          label: `${promptTag} — Run #${run.run_number} (v${run.code_version}, ${isNoisy ? 'Noisy' : 'Ideal'}, ${run.shots} shots)`,
          experimentPrompt: rec.prompt_text,
          runNumber: run.run_number,
          codeVersion: run.code_version,
          author: run.author,
          shots: run.shots,
          seedSimulator: run.seed_simulator,
          isNoisy,
          noiseSummary:
            run.noise_metadata?.summary ||
            (isNoisy ? 'Local Aer NoiseModel active.' : 'Ideal noiseless local Aer simulation.'),
          noiseInstructions: run.noise_metadata?.noise_instructions ?? [],
          transpiledDepth: depth,
          rawResult: run.raw_result,
          completedAt: run.completed_at,
        });
      }
    } else if (rec.execution_result.status === 'Complete' && rec.execution_result.raw_result) {
      const isNoisy = Boolean(
        rec.execution_result.noise_metadata?.enabled || rec.execution_result.backend_metadata?.noise_enabled
      );
      const depth =
        typeof rec.execution_result.backend_metadata?.transpiled_depth === 'number'
          ? rec.execution_result.backend_metadata.transpiled_depth
          : undefined;
      const shots = Object.values(rec.execution_result.raw_result).reduce((sum, count) => sum + count, 0);
      options.push({
        id: `${rec.experiment_id}:latest`,
        label: `${promptTag} — Run #1 (v${rec.code_version_history.length || 1}, ${isNoisy ? 'Noisy' : 'Ideal'}, ${shots} shots)`,
        experimentPrompt: rec.prompt_text,
        runNumber: 1,
        codeVersion: rec.code_version_history.length || 1,
        author: rec.user_edited_code ? 'user' : 'ai',
        shots,
        seedSimulator: rec.execution_config.seed_simulator,
        isNoisy,
        noiseSummary:
          rec.execution_result.noise_metadata?.summary ||
          (isNoisy ? 'Local Aer NoiseModel active.' : 'Ideal noiseless local Aer simulation.'),
        noiseInstructions: rec.execution_result.noise_metadata?.noise_instructions ?? [],
        transpiledDepth: depth,
        rawResult: rec.execution_result.raw_result,
        completedAt: rec.execution_result.timestamps.completed_at || rec.updated_at,
      });
    }
  }
  return options;
}

export const App: React.FC = () => {
  const [templates, setTemplates] = useState<Template[]>([]);
  const [selectedTemplate, setSelectedTemplate] = useState<Template | null>(null);
  const [promptText, setPromptText] = useState('');
  const [experiment, setExperiment] = useState<ExperimentRecord | null>(null);
  const [recentExperiments, setRecentExperiments] = useState<ExperimentRecord[]>([]);
  const [openedFromPrompt, setOpenedFromPrompt] = useState(false);
  const [templatesOpen, setTemplatesOpen] = useState(false);
  const templatesToggleRef = useRef<HTMLButtonElement>(null);
  const [invalidShotsIn, setInvalidShotsIn] = useState<string | null>(null);
  const [explanationLevel, setExplanationLevel] = useState<ExplanationLevel>('beginner');
  const [activity, setActivity] = useState<Activity>('idle');
  const loading = activity !== 'idle';
  const circuitHeadingRef = useRef<HTMLHeadingElement>(null);
  const resultsHeadingRef = useRef<HTMLHeadingElement>(null);
  const shotsRef = useRef<HTMLInputElement>(null);
  const focusWhenIdle = useRef<'circuit' | 'results' | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const upsertExperimentHistory = useCallback((record: ExperimentRecord) => {
    setRecentExperiments((prev) => {
      const filtered = prev.filter((item) => item.experiment_id !== record.experiment_id);
      return [...filtered, record];
    });
  }, []);

  const handleSelectTemplate = useCallback(async (tpl: Template) => {
    setSelectedTemplate(tpl);
    setPromptText(tpl.prompt_text);
    setOpenedFromPrompt(false);
    setErrorMessage(null);
    setActivity('opening');
    try {
      const exp = await api.createExperiment({ template_id: tpl.template_id });
      setExperiment(exp);
      focusWhenIdle.current = 'circuit';
      upsertExperimentHistory(exp);
    } catch (err) {
      setErrorMessage(getErrorMessage(err));
    } finally {
      setActivity('idle');
    }
  }, [upsertExperimentHistory]);

  // Load initial templates and saved experiments for comparison
  useEffect(() => {
    async function loadInitial() {
      try {
        const [tpls, saved] = await Promise.all([
          api.getTemplates(),
          api.listExperiments().catch(() => [] as ExperimentRecord[]),
        ]);
        setRecentExperiments([...saved].reverse());
        setTemplates(tpls);
      } catch (err) {
        console.error('Initialization error:', err);
        setErrorMessage(
          'QuantumUI could not reach its local server. Check that the backend is running, then reload this page.'
        );
      }
    }
    void loadInitial();
  }, []);

  // Wait for the new content to render, then take keyboard and screen reader users to it.
  useEffect(() => {
    if (activity !== 'idle') return;
    const target = focusWhenIdle.current;
    focusWhenIdle.current = null;
    if (!target) return;
    const heading = (target === 'circuit' ? circuitHeadingRef : resultsHeadingRef).current;
    heading?.focus({ preventScroll: true });
    // Show the whole panel, not only its heading. Results start at the top, so the counts fit under them.
    heading?.closest('.panel')?.scrollIntoView({ block: target === 'results' ? 'start' : 'nearest' });
  }, [activity]);

  // The error is pinned to the bottom of the screen. Keep the control that failed clear of it.
  useEffect(() => {
    const alert = document.querySelector('.app-error');
    const focused = document.activeElement;
    if (!errorMessage || !alert || !focused || focused === document.body) return;
    const hidden = focused.getBoundingClientRect().bottom - alert.getBoundingClientRect().top;
    if (hidden > 0) window.scrollBy(0, hidden + 8);
  }, [errorMessage]);

  const handleGeneratePrompt = async (prompt: string) => {
    if (!prompt.trim()) return;
    setPromptText(prompt);
    // Clear first so a repeated match is announced again.
    setOpenedFromPrompt(false);
    setErrorMessage(null);
    setActivity('generating');
    try {
      const exp = await api.createExperiment({ prompt_text: prompt });
      setExperiment(exp);
      upsertExperimentHistory(exp);
      setSelectedTemplate(null);
      setOpenedFromPrompt(true);
      focusWhenIdle.current = 'circuit';
    } catch (err) {
      setErrorMessage(getErrorMessage(err));
    } finally {
      setActivity('idle');
    }
  };

  const handleChooseTemplate = (tpl: Template) => {
    // One request at a time: a late response would replace whatever was opened after it.
    if (loading) return;
    // On small screens the list closes, so move focus to its button before the card disappears.
    // Focus moves on to the circuit once the experiment opens.
    setTemplatesOpen(false);
    templatesToggleRef.current?.focus();
    void handleSelectTemplate(tpl);
  };

  const handleCodeChange = (newCode: string) => {
    if (experiment) {
      setExperiment({
        ...experiment,
        user_edited_code: newCode
      });
    }
  };

  const handleValidateCode = async () => {
    if (!experiment) return;
    const codeToValidate = currentCode(experiment);
    setErrorMessage(null);
    setActivity('validating');
    try {
      const updated = await api.validateCode(experiment.experiment_id, codeToValidate);
      // The server only learns the shot count from a run, so keep the one on screen.
      setExperiment({ ...updated, execution_config: experiment.execution_config });
      upsertExperimentHistory(updated);
    } catch (err) {
      setErrorMessage(getErrorMessage(err));
    } finally {
      setActivity('idle');
    }
  };

  const handleExecute = async () => {
    if (!experiment) return;
    setErrorMessage(null);
    setActivity('running');
    try {
      const code = currentCode(experiment);
      const updated = await api.executeExperiment(
        experiment.experiment_id,
        { ...experiment.execution_config, backend_id: 'aer_simulator' },
        code
      );
      setExperiment(updated);
      focusWhenIdle.current = 'results';
      upsertExperimentHistory(updated);
    } catch (err) {
      setErrorMessage(getErrorMessage(err));
    } finally {
      setActivity('idle');
    }
  };

  const handleExportNotebook = () => {
    if (!experiment) return;
    window.open(`${import.meta.env.VITE_API_URL || 'http://localhost:8000/v1'}/experiments/${experiment.experiment_id}/export/notebook`, '_blank');
  };

  const editorCode = experiment ? currentCode(experiment) : '';
  const uncheckedEdit = experiment !== null && hasUncheckedEdit(experiment);
  const staleResult = experiment !== null && resultIsStale(experiment);
  const status: ExecutionStatus | undefined =
    activity === 'running' ? 'Running (Simulator)'
    : activity === 'validating' ? 'Validating'
    : staleResult ? 'Draft'
    : experiment?.execution_result.status;
  // The saved explanation describes the last checked code, so it is held back until the edit is
  // checked, and while counts from older code are on screen.
  const showsOldCounts = staleResult && Boolean(experiment?.execution_result.raw_result);
  const explanation = uncheckedEdit || showsOldCounts ? undefined : experiment?.explanation_by_level;

  const runFailed = !staleResult && experiment?.execution_result.status === 'Failed';
  const expectation = experiment?.execution_result.raw_result || runFailed ? undefined : explanation;

  const canTryNext = !staleResult && experiment?.execution_result.status === 'Complete';
  const nextSuggestions =
    templates.find((tpl) => tpl.template_id === experiment?.template_id)?.suggestion_chips ?? [];

  const emptyMessage =
    templates.length > 0
      ? 'Choose a template or describe an experiment to begin.'
      : 'No circuit to show yet.';

  const matchedName =
    experiment && openedFromPrompt && editorCode === experiment.generated_code
      ? experimentName(experiment.template_id, templates)
      : undefined;

  const comparisonRuns = useMemo(() => {
    const ordered = experiment
      ? [...recentExperiments.filter((item) => item.experiment_id !== experiment.experiment_id), experiment]
      : recentExperiments;
    return extractComparisonRuns(ordered);
  }, [recentExperiments, experiment]);

  return (
    <div className="app">
      {/* Top Navigation */}
      <header className="app-header">
        <div className="row row-title">
          <div className="brand-mark">
            <Atom className="icon" />
          </div>
          <div>
            <h1 className="brand-name">
              QuantumUI <span className="badge badge-info code-font">v0.1.0</span>
            </h1>
            <p className="text-small text-muted">Local quantum simulator lab</p>
          </div>
        </div>

        <div className="row">
          {status && <StatusBadge status={status} />}
        </div>
      </header>

      {/* Error Alert */}
      {errorMessage && (
        <div role="alert" className="notice notice-danger app-error">
          <AlertCircle className="icon" />
          <span className="notice-text">{errorMessage}</span>
          <button type="button" onClick={() => setErrorMessage(null)} aria-label="Dismiss error" className="button button-quiet">✕</button>
        </div>
      )}

      {!experiment && <WelcomePanel canStart={templates.length > 0} />}

      {/* Main Workspace (12-Column Responsive Grid) */}
      <main className="workspace">
        {/* Left Column: Templates Catalog & Guided Prompt (5 Cols) */}
        <section className="workspace-column">
          <PromptBox
            promptText={promptText}
            onPromptChange={setPromptText}
            onSubmit={() => void handleGeneratePrompt(promptText)}
            suggestionChips={selectedTemplate?.suggestion_chips || []}
            activity={activity}
          />

          <div className="row row-spread">
            <h2 className="section-title">
              Foundational Templates
            </h2>
            <span className="text-small text-muted">Phase 1 Baseline</span>
          </div>

          <button
            ref={templatesToggleRef}
            type="button"
            className="button templates-toggle"
            aria-expanded={templatesOpen}
            aria-controls="template-list"
            onClick={() => setTemplatesOpen((open) => !open)}
          >
            {templatesOpen ? 'Hide templates' : 'Show templates'}
          </button>

          <div id="template-list" className={`template-list ${templatesOpen ? '' : 'template-list-closed'}`}>
            {templates.map((tpl) => (
              <TemplateCard
                key={tpl.template_id}
                template={tpl}
                isSelected={selectedTemplate?.template_id === tpl.template_id}
                isDisabled={loading}
                onSelect={handleChooseTemplate}
              />
            ))}
          </div>
        </section>

        {/* Right Column: Visual Circuit, Code, Execution & Results (7 Cols) */}
        <section className="workspace-column">
          <CircuitVisualizer
            operations={experiment?.circuit_operations || []}
            circuitDescription={experiment?.circuit_description}
            stale={uncheckedEdit}
            matchedName={matchedName}
            emptyMessage={experiment ? undefined : emptyMessage}
            headingRef={circuitHeadingRef}
          />

          {expectation && (
            <div className="panel">
              <ExplanationPanel
                key={experiment?.experiment_id}
                title="What to expect"
                explanation={expectation}
                initialLevel={explanationLevel}
                onLevelChange={setExplanationLevel}
              />
            </div>
          )}

          {experiment && (
            <ExecutionControlBar
              key={`run-${experiment.experiment_id}`}
              config={experiment.execution_config}
              onConfigChange={(newCfg) => setExperiment({ ...experiment, execution_config: { ...newCfg, backend_id: 'aer_simulator' } })}
              onShotsValidChange={(valid) => setInvalidShotsIn(valid ? null : experiment.experiment_id)}
              onExecute={handleExecute}
              shotsRef={shotsRef}
              activity={activity}
            />
          )}

          {experiment && (
            <ResultPanel
              result={experiment.execution_result}
              explanation={explanation}
              isStale={staleResult}
              headingRef={resultsHeadingRef}
              explanationLevel={explanationLevel}
              onExplanationLevelChange={setExplanationLevel}
            />
          )}

          {canTryNext && (
            <TryNextPanel
              suggestions={nextSuggestions}
              onSuggestion={(prompt) => void handleGeneratePrompt(prompt)}
              onChangeShots={() => shotsRef.current?.focus()}
              blocked={loading}
            />
          )}

          {experiment && (
            <CodeSection key={experiment.experiment_id}>
              <CodePanel
                code={editorCode}
                isUserEdited={editorCode !== experiment.generated_code}
                onCodeChange={handleCodeChange}
                onValidate={handleValidateCode}
                onRun={handleExecute}
                canRun={invalidShotsIn !== experiment.experiment_id}
                validationReport={experiment.validation_report}
                activity={activity}
                hasUncheckedEdit={uncheckedEdit}
                runFailed={runFailed}
              />
              <CodeDiffPanel versions={experiment.code_version_history} currentCode={editorCode} />
            </CodeSection>
          )}

          <ResultComparisonPanel runs={comparisonRuns} />

          {experiment && (
            <SharingPanel onExportNotebook={handleExportNotebook} hasUncheckedEdit={uncheckedEdit} />
          )}
        </section>
      </main>

      {/* Footer */}
      <footer className="app-footer">
        <span>QuantumUI • Open Source Gateway under MIT & CC BY 4.0</span>
        <span className="row row-tight">
          <Shield className="icon icon-small icon-accent" />
          Strict Educational Safety Policy Enforced
        </span>
      </footer>
    </div>
  );
};
