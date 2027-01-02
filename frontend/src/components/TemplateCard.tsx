import React from 'react';
import { DifficultyLevel, Template } from '../types';
import { Atom } from 'lucide-react';

interface TemplateCardProps {
  template: Template;
  isSelected: boolean;
  isDisabled?: boolean;
  onSelect: (template: Template) => void;
}

const difficultyClassName: Record<DifficultyLevel, string> = {
  beginner: 'badge-success',
  intermediate: 'badge-warning',
  advanced: 'badge-violet',
};

export const TemplateCard: React.FC<TemplateCardProps> = ({
  template,
  isSelected,
  isDisabled = false,
  onSelect
}) => {
  return (
    <div
      tabIndex={0}
      role="button"
      aria-pressed={isSelected}
      aria-disabled={isDisabled}
      onClick={() => onSelect(template)}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          onSelect(template);
        }
      }}
      className={`template-card ${isSelected ? 'template-card-selected' : ''}`}
    >
      <div>
        <div className="row row-spread">
          <span className="template-card-name">
            <Atom className="icon icon-small icon-accent" />
            {template.name}
          </span>
          <span className={`badge ${difficultyClassName[template.difficulty] ?? ''}`}>
            {template.difficulty}
          </span>
        </div>
        <p className="text-small text-muted">
          {template.description}
        </p>
      </div>

      <div className="row row-spread template-card-footer">
        <span>{template.category}</span>
        <span className="text-accent">Load Template →</span>
      </div>
    </div>
  );
};
