import React from 'react';
import { ExecutionStatus } from '../types';
import { Circle, Play, AlertTriangle, CheckCircle, Clock, XCircle, LucideIcon } from 'lucide-react';

interface StatusBadgeProps {
  status: ExecutionStatus;
}

const STATUS_STYLES: Record<ExecutionStatus, { className: string; Icon: LucideIcon }> = {
  Draft: { className: 'status-draft', Icon: Circle },
  Validating: { className: 'status-validating', Icon: Clock },
  Ready: { className: 'status-ready', Icon: CheckCircle },
  'Running (Simulator)': { className: 'status-running-sim', Icon: Play },
  'Running (Hardware)': { className: 'status-running-hw', Icon: Play },
  Complete: { className: 'status-complete', Icon: CheckCircle },
  Failed: { className: 'status-failed', Icon: AlertTriangle },
  Cancelled: { className: 'status-cancelled', Icon: XCircle },
};

export const StatusBadge: React.FC<StatusBadgeProps> = ({ status }) => {
  const { className, Icon } = STATUS_STYLES[status] ?? STATUS_STYLES.Draft;

  return (
    <div
      role="status"
      aria-label={`Status: ${status}`}
      className={`badge ${className}`}
    >
      <Icon className="icon icon-small" aria-hidden="true" />
      <span>{status}</span>
    </div>
  );
};
