import React from 'react';

interface ScrollRegionProps {
  label: string;
  className: string;
  children: React.ReactNode;
}

/** A sideways-scrolling area that keyboard users can focus and scroll with the arrow keys. */
export const ScrollRegion: React.FC<ScrollRegionProps> = ({ label, className, children }) => (
  // The rule assumes only controls need focus, but WCAG 2.1.1 requires scrolling to work by keyboard.
  // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
  <div role="region" aria-label={label} tabIndex={0} className={className}>
    {children}
  </div>
);
