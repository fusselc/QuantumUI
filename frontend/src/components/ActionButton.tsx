import React from 'react';

interface ActionButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  /** Ignores clicks without `disabled`, which would drop keyboard focus from a button just pressed. */
  blocked: boolean;
}

export const ActionButton: React.FC<ActionButtonProps> = ({ blocked, onClick, children, ...rest }) => (
  <button {...rest} type="button" aria-disabled={blocked} onClick={blocked ? undefined : onClick}>
    {children}
  </button>
);
