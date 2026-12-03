import React from 'react';
import { Download, ShieldCheck } from 'lucide-react';

interface SharingPanelProps {
  onExportNotebook: () => void;
}

export const SharingPanel: React.FC<SharingPanelProps> = ({
  onExportNotebook
}) => {
  return (
    <div className="glass-panel p-4 flex flex-col gap-3">
      <div className="flex items-center justify-between border-b border-slate-800 pb-2.5">
        <h3 className="text-sm font-semibold text-slate-200">Private notebook</h3>
        <span className="text-[11px] text-emerald-400 flex items-center gap-1 font-medium">
          <ShieldCheck className="w-3.5 h-3.5" />
          Stays on this machine
        </span>
      </div>

      <p className="text-xs text-slate-400 leading-relaxed">
        Download a Jupyter notebook of this experiment. You can upload that file to Google Colab or open it in Jupyter. This version does not publish experiments.
      </p>

      <button
        type="button"
        onClick={onExportNotebook}
        className="flex items-center justify-center gap-1.5 bg-slate-900 hover:bg-slate-800 text-slate-200 border border-slate-700 rounded-lg p-2 text-xs font-medium transition-all"
      >
        <Download className="w-3.5 h-3.5 text-cyan-400" />
        Download Jupyter notebook
      </button>
    </div>
  );
};
