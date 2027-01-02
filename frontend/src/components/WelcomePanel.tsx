import React from 'react';

interface WelcomePanelProps {
  /** False when there are no templates to choose, such as when the local server cannot be reached. */
  canStart: boolean;
}

export const WelcomePanel: React.FC<WelcomePanelProps> = ({ canStart }) => (
  <section className="panel welcome" aria-labelledby="welcome-title">
    <h2 id="welcome-title" className="section-title">Welcome to QuantumUI</h2>
    <p>
      Build a small quantum circuit, run it, and see what the results mean. You don&apos;t need Python or any
      quantum background.
    </p>
    <p>
      Everything runs on a simulator on this computer. Your experiments stay private, and nothing is published.
    </p>
    {canStart && <p>Choose a template, or describe an experiment in your own words.</p>}
  </section>
);
