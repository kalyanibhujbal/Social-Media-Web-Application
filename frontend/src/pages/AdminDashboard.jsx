import React, { useState, useEffect, useContext } from 'react';
import { AuthContext } from '../context/AuthContext';
import { api } from '../services/api';
import { AnalyticsCards } from '../components/admin/AnalyticsCards';
import { ReviewQueueTable } from '../components/admin/ReviewQueueTable';
import { AuditLogTable } from '../components/admin/AuditLogTable';
import { ConfidenceDistribution } from '../components/admin/ConfidenceDistribution';
import { UserManagementTable } from '../components/admin/UserManagementTable';
import { AdminModerationHistory } from '../components/admin/AdminModerationHistory';
import { PrivacyRequestQueue } from '../components/admin/PrivacyRequestQueue';
import { AppealsQueuePanel } from '../components/admin/AppealsQueuePanel';

export const AdminDashboard = () => {
  const { user } = useContext(AuthContext);
  const [queue, setQueue] = useState([]);
  const [appeals, setAppeals] = useState([]);
  const [logs, setLogs] = useState([]);
  const [analytics, setAnalytics] = useState(null);
  const [modHistory, setModHistory] = useState([]);
  const [users, setUsers] = useState([]);
  const [privacyRequests, setPrivacyRequests] = useState([]);
  const [report, setReport] = useState(null);
  const [reportError, setReportError] = useState('');
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [activeTab, setActiveTab] = useState('overview');
  const isAdmin = user?.role === 'ADMIN';
  const canModerate = isAdmin || user?.role === 'MODERATOR';

  const loadAdminData = async () => {
    setLoading(true);
    setLoadError('');
    try {
      if (user?.role === 'MODERATOR') {
        const [qData, aData, hData] = await Promise.all([
          api.getReviewQueue(),
          api.getAdminAppeals('ALL'),
          api.getModerationHistory(),
        ]);
        setQueue(qData);
        setAppeals(aData);
        setModHistory(hData);
        return;
      }
      const [qData, appealsData, lData, aData, hData, uData, pData] = await Promise.all([
        api.getReviewQueue(),
        api.getAdminAppeals('ALL'),
        api.getAuditLogs(),
        api.getAnalytics(),
        api.getModerationHistory(),
        api.getAdminUsers(),
        api.getAdminPrivacyRequests(),
      ]);
      setQueue(qData);
      setAppeals(appealsData);
      setLogs(lData);
      setAnalytics(aData);
      setModHistory(hData);
      setUsers(uData);
      setPrivacyRequests(pData);
    } catch (err) {
      setLoadError(err.message || 'Failed to load admin data');
    } finally {
      setLoading(false);
    }
  };

  const handleGenerateReport = async () => {
    setReportError('');
    try {
      const data = await api.generateReport();
      setReport(data);
    } catch (err) {
      setReportError(err.message || 'Report generation failed');
    }
  };

  const downloadReport = () => {
    if (!report) return;
    const blob = new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = `moderation-report-${new Date().toISOString().slice(0, 10)}.json`;
    anchor.click();
    URL.revokeObjectURL(url);
  };

  useEffect(() => {
    if (canModerate) loadAdminData();
  }, [user]);

  if (!canModerate) {
    return (
      <main id="main-content" className="container admin-portal" style={{ textAlign: 'center' }}>
        <div className="card admin-forbidden-card">
          <h2 className="admin-forbidden-title">403 Forbidden</h2>
          <p className="admin-muted" style={{ marginBottom: 0 }}>Administrative credentials required.</p>
        </div>
      </main>
    );
  }

  const noData = analytics && analytics.total_posts === 0 && analytics.total_comments === 0;
  const pendingAppealsCount = appeals.filter((item) => item.status === 'PENDING').length;

  const tabs = [
    ['overview', 'Overview'],
    ['review', 'Content review'],
    ['appeals', pendingAppealsCount > 0 ? `Appeals (${pendingAppealsCount})` : 'Appeals'],
    ['history', 'Moderation history'],
    ['users', 'Users'],
    ['privacy-requests', 'Privacy requests'],
    ['audit', 'Audit'],
    ['reports', 'Reports'],
  ];

  return (
    <main id="main-content" className="container admin-portal">
      <header className="admin-header">
        <div>
          <h1 className="admin-title">{isAdmin ? 'Admin moderation portal' : 'Moderator review workspace'}</h1>
          <p className="admin-subtitle">
            {isAdmin ? 'Analytics, review queue, audit trail, and reports from live system data' : 'Review flagged posts and comments assigned to the moderation queue.'}
          </p>
        </div>
        <button type="button" className="btn btn-primary" onClick={loadAdminData}>
          Refresh portal
        </button>
      </header>

      <nav aria-label="Moderation sections" className="admin-tabs">
        {tabs.filter(([id]) => isAdmin || id === 'review' || id === 'appeals' || id === 'history').map(([id, label]) => (
          <button
            key={id}
            type="button"
            className={`btn ${(activeTab === 'overview' && !isAdmin ? 'review' : activeTab) === id ? 'btn-primary' : 'btn-secondary'}`}
            aria-pressed={(activeTab === 'overview' && !isAdmin ? 'review' : activeTab) === id}
            onClick={() => setActiveTab(id)}
          >
            {label}
          </button>
        ))}
      </nav>

      {loadError && <div className="notice-card notice-card-error" style={{ marginBottom: '1rem' }} role="alert">{loadError}</div>}
      {loading && <p className="admin-muted" role="status">Loading moderation records…</p>}

      {!loading && isAdmin && noData && (
        <div className="card admin-empty-state" role="status">
          No moderation data available yet.
        </div>
      )}

      {!loading && isAdmin && activeTab === 'overview' && analytics && !noData && (
        <>
          <AnalyticsCards analytics={analytics} />
          <div className="card">
            <h2 className="admin-section-title">Confidence distribution</h2>
            <ConfidenceDistribution buckets={analytics.confidence_distribution} />
          </div>
        </>
      )}

      {!loading && (!isAdmin && activeTab === 'overview' || activeTab === 'review') && (
        <ReviewQueueTable queue={queue} onReviewed={loadAdminData} />
      )}

      {!loading && activeTab === 'appeals' && (
        <AppealsQueuePanel appeals={appeals} onResolved={loadAdminData} />
      )}

      {!loading && (!isAdmin && activeTab === 'overview' || activeTab === 'history') && (
        <div className="card">
          <h2 className="admin-section-title">Moderation history</h2>
          <AdminModerationHistory history={modHistory} />
        </div>
      )}

      {!loading && isAdmin && activeTab === 'users' && (
        <div className="card">
          <h2 className="admin-section-title" style={{ marginBottom: '0.5rem' }}>User management</h2>
          <p className="admin-section-desc">
            Minimal account view — email and credentials are not shown.
          </p>
          <UserManagementTable users={users} currentUserId={user.id} onUpdate={async (userId, updates) => {
            const updated = await api.updateAdminUserAccess(userId, updates);
            setUsers((items) => items.map((item) => item.id === userId ? updated : item));
            return updated;
          }} />
        </div>
      )}

      {!loading && isAdmin && activeTab === 'audit' && <AuditLogTable logs={logs} />}

      {!loading && isAdmin && activeTab === 'privacy-requests' && (
        <section className="card">
          <h2 className="admin-section-title">Privacy & grievance requests</h2>
          <p className="admin-section-desc">Only authorized administrators can access request details. Avoid copying sensitive information into other records.</p>
          <PrivacyRequestQueue requests={privacyRequests} onChanged={loadAdminData} />
        </section>
      )}

      {!loading && isAdmin && activeTab === 'reports' && (
        <div className="card">
          <h2 className="admin-section-title">System reports</h2>
          <p className="admin-section-desc">
            Reports are generated from current database totals and evaluation files only — no fabricated metrics.
          </p>
          <button type="button" className="btn btn-secondary" onClick={handleGenerateReport}>
            Generate system report
          </button>
          {reportError && <div className="notice-card notice-card-error" role="alert" style={{ marginTop: '0.75rem' }}>{reportError}</div>}
          {report && (
            <div style={{ marginTop: '1rem' }}>
              <h3 className="admin-report-title">{report.report_title}</h3>
              <p role="status" className="admin-report-status">Report generated from current database records.</p>
              <button type="button" className="btn btn-secondary" onClick={downloadReport} style={{ marginBottom: '0.75rem' }}>
                Download JSON report
              </button>
              <pre
                className="admin-report-pre"
                aria-label="Generated report JSON"
              >
                {JSON.stringify(report, null, 2)}
              </pre>
            </div>
          )}
        </div>
      )}
    </main>
  );
};
