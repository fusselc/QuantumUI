import React from 'react';
import { Download, ShieldCheck } from 'lucide-react';

interface SharingPanelProps {
  onExportNotebook: () => void;
  hasUncheckedEdit?: boolean;
}

export const SharingPanel: React.FC<SharingPanelProps> = ({
  onExportNotebook,
  hasUncheckedEdit = false
}) => {
  return (
    <div className="panel">
      <div className="row row-spread row-ruled">
        <h3 className="panel-title">Private notebook</h3>
        <span className="row row-tight text-small text-success">
          <ShieldCheck className="icon icon-small" />
          Stays on this machine
        </span>
      </div>

      <p className="text-small text-muted">
        Download a Jupyter notebook of this experiment. You can upload that file to Google Colab or open it in Jupyter. This version does not publish experiments.
      </p>

      <button
        type="button"
        onClick={onExportNotebook}
        disabled={hasUncheckedEdit}
        aria-describedby={hasUncheckedEdit ? 'notebook-blocked' : undefined}
        className="button"
      >
        <Download className="icon icon-small icon-accent" />
        Download Jupyter notebook
      </button>
      {hasUncheckedEdit && (
        <p id="notebook-blocked" className="text-small text-warning">
          Validate or run your edit to include it.
        </p>
      )}
    </div>
  );
};
