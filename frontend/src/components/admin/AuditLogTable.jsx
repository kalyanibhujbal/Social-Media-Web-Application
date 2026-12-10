import React from 'react';

export const AuditLogTable = ({ logs }) => {
  if (!logs.length) {
    return (
      <div className="card admin-empty-state" role="status">
        No audit entries recorded yet.
      </div>
    );
  }

  return (
    <div className="card">
      <h2 className="admin-section-title">
        System audit trail
      </h2>

      <div className="table-responsive" role="region" aria-label="System audit log table" tabIndex={0}>
        <table className="table" aria-label="System Audit Logs">
          <caption className="sr-only">Administrative actions with timestamps, actor IDs, event types, and affected resource IDs.</caption>
          <thead>
          <tr>
            <th scope="col">Timestamp</th>
            <th scope="col">Actor ID</th>
            <th scope="col">Actor role</th>
            <th scope="col">Event type</th>
            <th scope="col">Resource ID</th>
            </tr>
          </thead>
          <tbody>
            {logs.map(log => (
              <tr key={log.id}>
                <td className="admin-time-cell">
                  {new Date(log.timestamp).toLocaleString()}
                </td>
                <td className="admin-mono">{log.actor_id?.slice(0, 8) || '—'}</td>
                <td>
                  <span className="badge admin-role-badge">{log.actor_role}</span>
                </td>
                <td className="admin-event-cell">{log.event_type}</td>
                <td className="admin-mono">{log.resource_id?.slice(0, 8) || '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};
