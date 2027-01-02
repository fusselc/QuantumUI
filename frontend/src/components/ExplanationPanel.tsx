import React, { useState } from 'react';
import { BookOpen } from 'lucide-react';
import { ExplanationByLevel, ExplanationLevel } from '../types';
import { DefinedText } from './Definition';

interface ExplanationPanelProps {
  title: string;
  explanation: ExplanationByLevel;
  initialLevel?: ExplanationLevel;
  onLevelChange?: (level: ExplanationLevel) => void;
}

export const ExplanationPanel: React.FC<ExplanationPanelProps> = ({
  title,
  explanation,
  initialLevel = 'beginner',
  onLevelChange
}) => {
  const [level, setLevel] = useState(initialLevel);

  const handleLevel = (next: ExplanationLevel) => {
    setLevel(next);
    onLevelChange?.(next);
  };

  return (
    <div className="explanation">
      <div className="row row-spread">
        <h3 className="panel-title">
          <BookOpen className="icon icon-accent" aria-hidden="true" />
          {title}
        </h3>
        <div className="level-switch">
          {(['beginner', 'intermediate', 'technical'] as const).map((lvl) => (
            <button
              key={lvl}
              type="button"
              aria-pressed={level === lvl}
              onClick={() => handleLevel(lvl)}
              className={`level-option ${level === lvl ? 'level-option-active' : ''}`}
            >
              {lvl}
            </button>
          ))}
        </div>
      </div>

      <div className="well">
        {level === 'beginner' ? (
          <DefinedText key={explanation.beginner} text={explanation.beginner} />
        ) : (
          explanation[level]
        )}
      </div>
    </div>
  );
};
