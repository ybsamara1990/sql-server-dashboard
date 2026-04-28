import csv
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from flask import Flask, jsonify, render_template_string, request
import pyodbc

CSV_LOCK = threading.Lock()

app = Flask(__name__)
CSV_PATH = os.path.join(os.path.dirname(__file__), 'servers.csv')

HTML_INDEX = '''
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>SQL Server Dashboard</title>
  <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/css/bootstrap.min.css" rel="stylesheet">
  <style>
    body { background: #f8f9fa; }
    .server-card { min-height: 360px; }
    .metric { font-size: 1.5rem; font-weight: 600; line-height: 1; }
    .metric-sm { font-size: 1.1rem; font-weight: 600; line-height: 1; }
    .metric-label { font-size: 0.7rem; text-transform: uppercase; letter-spacing: 0.05em; color: #6c757d; }
    .metric-bad { color: #dc3545; }
    .metric-warn { color: #fd7e14; }
    .metric-ok { color: #198754; }
    .status-dot { width: 10px; height: 10px; border-radius: 50%; display: inline-block; margin-right: 6px; }
    .dot-ok { background: #198754; }
    .dot-bad { background: #dc3545; }
    .dot-pending { background: #6c757d; animation: pulse 1s infinite; }
    @keyframes pulse { 0%,100% { opacity:1 } 50% { opacity:0.4 } }
    .alert-badge { background: #dc3545; color: white; border-radius: 999px; padding: 2px 9px; font-size: 0.75rem; font-weight: 600; }
    .alert-badge.ok { background: #198754; }
  </style>
</head>
<body>
  <nav class="navbar navbar-expand-lg navbar-dark bg-dark mb-4">
    <div class="container">
      <a class="navbar-brand" href="/">SQL Server Dashboard</a>
      <span id="alertBadge" class="alert-badge ok ms-3">All OK</span>
      <div class="ms-auto d-flex align-items-center gap-2">
        <small id="refreshedAt" class="text-light"></small>
        <a class="btn btn-outline-light btn-sm" href="/compare">Compare</a>
        <button class="btn btn-outline-light btn-sm" data-bs-toggle="modal" data-bs-target="#addServerModal">Add Server</button>
        <button class="btn btn-outline-light btn-sm" onclick="loadSummary()">Refresh</button>
      </div>
    </div>
  </nav>
  <div class="container">
    <div class="row mb-3">
      <div class="col">
        <h1 class="h3">Servers</h1>
        <p class="text-muted">Click a server for full details. Counts auto-refresh every 30 seconds.</p>
      </div>
    </div>

    <div class="row g-3 mb-4" id="totalsBar">
      <div class="col-6 col-md">
        <div class="card shadow-sm text-center">
          <div class="card-body py-3">
            <div class="metric" id="totalServers">--</div>
            <div class="metric-label">Servers</div>
          </div>
        </div>
      </div>
      <div class="col-6 col-md">
        <div class="card shadow-sm text-center">
          <div class="card-body py-3">
            <div class="metric" id="totalDown">--</div>
            <div class="metric-label">Down</div>
          </div>
        </div>
      </div>
      <div class="col-6 col-md">
        <div class="card shadow-sm text-center">
          <div class="card-body py-3">
            <div class="metric" id="totalFailedJobs">--</div>
            <div class="metric-label">Failed Jobs</div>
          </div>
        </div>
      </div>
      <div class="col-6 col-md">
        <div class="card shadow-sm text-center">
          <div class="card-body py-3">
            <div class="metric" id="totalDatabases">--</div>
            <div class="metric-label">Databases</div>
          </div>
        </div>
      </div>
      <div class="col-6 col-md">
        <div class="card shadow-sm text-center">
          <div class="card-body py-3">
            <div class="metric" id="totalSessions">--</div>
            <div class="metric-label">Sessions</div>
          </div>
        </div>
      </div>
      <div class="col-6 col-md">
        <div class="card shadow-sm text-center">
          <div class="card-body py-3">
            <div class="metric" id="totalSizeGB">--</div>
            <div class="metric-label">Total GB</div>
          </div>
        </div>
      </div>
    </div>

    <div class="row" id="serverGrid">
      {% for server in servers %}
      <div class="col-md-6 col-lg-4">
        <div class="card server-card shadow-sm mb-4" data-server-id="{{ server['id'] }}">
          <div class="card-body d-flex flex-column">
            <div class="d-flex justify-content-between align-items-start mb-1">
              <h5 class="card-title mb-0">
                <span class="status-dot dot-pending" data-role="dot"></span>{{ server['name'] }}
              </h5>
              <span class="badge bg-secondary" data-role="uptime">--</span>
            </div>
            <p class="card-text text-muted small mb-1">Host: {{ server['server'] }}</p>
            <p class="card-text small mb-2"><span class="text-muted">Version:</span> <span data-role="version">--</span></p>
            <div class="row text-center g-2 mb-2">
              <div class="col-4">
                <div class="metric" data-role="db_count">--</div>
                <div class="metric-label">Databases</div>
              </div>
              <div class="col-4">
                <div class="metric" data-role="failed_job_count">--</div>
                <div class="metric-label">Failed Jobs</div>
              </div>
              <div class="col-4">
                <div class="metric" data-role="sa_count">--</div>
                <div class="metric-label">Sysadmins</div>
              </div>
            </div>
            <div class="row text-center g-2 mb-2">
              <div class="col-4">
                <div class="metric-sm" data-role="active_sessions">--</div>
                <div class="metric-label">Sessions</div>
              </div>
              <div class="col-4">
                <div class="metric-sm" data-role="total_size_gb">--</div>
                <div class="metric-label">Size GB</div>
              </div>
              <div class="col-4">
                <div class="metric-sm" data-role="oldest_backup_hrs">--</div>
                <div class="metric-label">Backup Hrs</div>
              </div>
            </div>
            <div class="d-flex justify-content-between align-items-center small mb-2">
              <span class="text-muted">SQL Agent:</span>
              <span data-role="agent_status" class="badge bg-secondary">--</span>
            </div>
            <div data-role="error" class="small text-danger mb-2" style="display:none;"></div>
            <a href="/server/{{ server['id'] }}" class="btn btn-primary mt-auto">View details</a>
          </div>
        </div>
      </div>
      {% endfor %}
    </div>
  </div>

  <!-- Add server modal -->
  <div class="modal fade" id="addServerModal" tabindex="-1">
    <div class="modal-dialog">
      <div class="modal-content">
        <form id="addServerForm">
          <div class="modal-header">
            <h5 class="modal-title">Add SQL Server</h5>
            <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
          </div>
          <div class="modal-body">
            <div id="addServerError" class="alert alert-danger" style="display:none;"></div>
            <div class="mb-2"><label class="form-label">Display name</label><input class="form-control" name="name" required></div>
            <div class="mb-2"><label class="form-label">Server (host or host\\instance)</label><input class="form-control" name="server" required></div>
            <div class="mb-2"><label class="form-label">Database</label><input class="form-control" name="database" value="master"></div>
            <div class="mb-2"><label class="form-label">Login (leave blank for Windows auth)</label><input class="form-control" name="uid"></div>
            <div class="mb-2"><label class="form-label">Password</label><input class="form-control" type="password" name="pwd"></div>
            <div class="form-check"><input class="form-check-input" type="checkbox" name="trust_server_certificate" id="tsc" checked><label class="form-check-label" for="tsc">Trust server certificate</label></div>
          </div>
          <div class="modal-footer">
            <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">Cancel</button>
            <button type="submit" class="btn btn-primary">Add</button>
          </div>
        </form>
      </div>
    </div>
  </div>

  <script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/js/bootstrap.bundle.min.js"></script>
  <script>
    function setMetric(card, role, value, klass) {
      const el = card.querySelector(`[data-role="${role}"]`);
      if (!el) return;
      el.textContent = value;
      el.classList.remove('metric-ok','metric-warn','metric-bad');
      if (klass) el.classList.add(klass);
    }
    function setDot(card, klass) {
      const dot = card.querySelector('[data-role="dot"]');
      dot.classList.remove('dot-ok','dot-bad','dot-pending');
      dot.classList.add(klass);
    }
    function setError(card, msg) {
      const el = card.querySelector('[data-role="error"]');
      if (msg) { el.textContent = msg; el.style.display = 'block'; }
      else { el.textContent = ''; el.style.display = 'none'; }
    }
    function setBadge(card, role, text, cls) {
      const el = card.querySelector(`[data-role="${role}"]`);
      if (!el) return;
      el.textContent = text;
      el.className = 'badge ' + cls;
    }
    function isAlerting(row) {
      if (row.error) return true;
      if (row.failed_job_count > 0) return true;
      if (row.oldest_backup_hrs && row.oldest_backup_hrs > 24) return true;
      if (row.agent_running === false) return true;
      return false;
    }
    function setTotal(elId, value, klass) {
      const el = document.getElementById(elId);
      if (!el) return;
      el.textContent = value;
      el.classList.remove('metric-ok','metric-warn','metric-bad');
      if (klass) el.classList.add(klass);
    }
    function loadSummary() {
      fetch('/api/summary')
        .then(r => r.json())
        .then(rows => {
          let alerting = 0;
          let totDown = 0, totFailed = 0, totDbs = 0, totSessions = 0, totSize = 0;
          rows.forEach(row => {
            if (row.error) totDown++;
            else {
              totFailed += row.failed_job_count || 0;
              totDbs += row.db_count || 0;
              totSessions += row.active_sessions || 0;
              totSize += parseFloat(row.total_size_gb || 0);
            }
          });
          setTotal('totalServers', rows.length);
          setTotal('totalDown', totDown, totDown > 0 ? 'metric-bad' : 'metric-ok');
          setTotal('totalFailedJobs', totFailed, totFailed > 0 ? 'metric-bad' : 'metric-ok');
          setTotal('totalDatabases', totDbs, 'metric-ok');
          setTotal('totalSessions', totSessions);
          setTotal('totalSizeGB', totSize.toFixed(2));
          rows.forEach(row => {
            const card = document.querySelector(`[data-server-id="${row.id}"]`);
            if (!card) return;
            const versionEl = card.querySelector('[data-role="version"]');
            if (row.error) {
              ['db_count','failed_job_count','sa_count','active_sessions','total_size_gb','oldest_backup_hrs'].forEach(k => setMetric(card, k, '--'));
              if (versionEl) versionEl.textContent = '--';
              setBadge(card, 'uptime', 'down', 'bg-danger');
              setBadge(card, 'agent_status', 'unknown', 'bg-secondary');
              setDot(card, 'dot-bad');
              setError(card, row.error);
            } else {
              setMetric(card, 'db_count', row.db_count, 'metric-ok');
              setMetric(card, 'failed_job_count', row.failed_job_count, row.failed_job_count > 0 ? 'metric-bad' : 'metric-ok');
              setMetric(card, 'sa_count', row.sa_count, row.sa_count > 2 ? 'metric-warn' : 'metric-ok');
              setMetric(card, 'active_sessions', row.active_sessions);
              setMetric(card, 'total_size_gb', row.total_size_gb);
              setMetric(card, 'oldest_backup_hrs', row.oldest_backup_hrs, row.oldest_backup_hrs > 24 ? 'metric-bad' : 'metric-ok');
              if (versionEl) versionEl.textContent = row.version || 'unknown';
              setBadge(card, 'uptime', row.uptime || '--', 'bg-info');
              if (row.agent_running === true) setBadge(card, 'agent_status', 'Running', 'bg-success');
              else if (row.agent_running === false) setBadge(card, 'agent_status', 'Stopped', 'bg-danger');
              else setBadge(card, 'agent_status', 'unknown', 'bg-secondary');
              setDot(card, 'dot-ok');
              setError(card, null);
            }
            if (isAlerting(row)) alerting++;
          });
          const badge = document.getElementById('alertBadge');
          if (alerting > 0) {
            badge.textContent = alerting + ' alert' + (alerting === 1 ? '' : 's');
            badge.classList.remove('ok');
          } else {
            badge.textContent = 'All OK';
            badge.classList.add('ok');
          }
          document.getElementById('refreshedAt').textContent = 'Refreshed ' + new Date().toLocaleTimeString();
        })
        .catch(err => {
          document.getElementById('refreshedAt').textContent = 'Refresh failed: ' + err;
        });
    }

    document.getElementById('addServerForm').addEventListener('submit', e => {
      e.preventDefault();
      const errEl = document.getElementById('addServerError');
      errEl.style.display = 'none';
      const form = e.target;
      const payload = {
        name: form.name.value.trim(),
        server: form.server.value.trim(),
        database: form.database.value.trim() || 'master',
        uid: form.uid.value.trim(),
        pwd: form.pwd.value,
        trust_server_certificate: form.trust_server_certificate.checked ? 'yes' : 'no',
      };
      fetch('/api/add-server', {
        method: 'POST',
        headers: {'Content-Type':'application/json'},
        body: JSON.stringify(payload)
      })
        .then(r => r.json().then(j => ({ok: r.ok, body: j})))
        .then(({ok, body}) => {
          if (!ok) {
            errEl.textContent = body.error || 'Add failed';
            errEl.style.display = 'block';
            return;
          }
          window.location.reload();
        })
        .catch(err => {
          errEl.textContent = 'Network error: ' + err;
          errEl.style.display = 'block';
        });
    });

    loadSummary();
    setInterval(loadSummary, 30000);
  </script>
</body>
</html>
'''

HTML_SERVER = '''
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{{ server.name }} Details</title>
  <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/css/bootstrap.min.css" rel="stylesheet">
  <style>
    body { background: #f8f9fa; }
    .card-section { min-height: 140px; }
    pre { white-space: pre-wrap; word-wrap: break-word; }
  </style>
</head>
<body>
  <nav class="navbar navbar-expand-lg navbar-dark bg-dark mb-4">
    <div class="container">
      <a class="navbar-brand" href="/">SQL Dashboard</a>
      <div class="ms-auto">
        <button class="btn btn-outline-light btn-sm" onclick="refresh()">Refresh</button>
        <a class="btn btn-outline-light btn-sm ms-2" href="/">Servers</a>
      </div>
    </div>
  </nav>

  <div class="container">
    <div class="row mb-4">
      <div class="col-md-8">
        <h1 class="h3">{{ server.name }}</h1>
        <p class="text-muted">Host: {{ server.server }} | Database: {{ server.database }}</p>
      </div>
      <div class="col-md-4 text-md-end align-self-center">
        <a class="btn btn-secondary" href="/api/server/{{ server.id }}" target="_blank">Raw JSON</a>
      </div>
    </div>

    <div id="sqlError" class="alert alert-info">Loading SQL status...</div>

    <div class="row g-3 mb-4">
      <div class="col-md-3">
        <div class="card card-section shadow-sm">
          <div class="card-body">
            <h6 class="card-subtitle mb-2 text-muted">Locks</h6>
            <h2 id="locks" class="card-title">0</h2>
          </div>
        </div>
      </div>
      <div class="col-md-3">
        <div class="card card-section shadow-sm">
          <div class="card-body">
            <h6 class="card-subtitle mb-2 text-muted">Deadlocks</h6>
            <h2 id="deadlocks" class="card-title">0</h2>
          </div>
        </div>
      </div>
      <div class="col-md-3">
        <div class="card card-section shadow-sm">
          <div class="card-body">
            <h6 class="card-subtitle mb-2 text-muted">CPU</h6>
            <h2 id="cpu" class="card-title">0%</h2>
          </div>
        </div>
      </div>
      <div class="col-md-3">
        <div class="card card-section shadow-sm">
          <div class="card-body">
            <h6 class="card-subtitle mb-2 text-muted">RAM</h6>
            <h2 id="ram" class="card-title">0 MB</h2>
          </div>
        </div>
      </div>
    </div>

    <div class="row g-4">
      <div class="col-lg-6">
        <div class="card shadow-sm">
          <div class="card-header">Failed Jobs</div>
          <div class="card-body p-0">
            <div id="failedJobs" class="table-responsive p-3">Loading...</div>
          </div>
        </div>
      </div>
      <div class="col-lg-6">
        <div class="card shadow-sm">
          <div class="card-header">Server Disks</div>
          <div class="card-body p-0">
            <div id="serverInfo" class="table-responsive p-3">Loading...</div>
          </div>
        </div>
      </div>
    </div>

    <div class="row g-4 mt-1">
      <div class="col-12">
        <div class="card shadow-sm">
          <div class="card-header d-flex justify-content-between align-items-center">
            <span>Blocking Sessions</span>
            <small id="lastDeadlock" class="text-muted"></small>
          </div>
          <div class="card-body p-0">
            <div id="blockingDetail" class="table-responsive p-3">Loading...</div>
          </div>
        </div>
      </div>
    </div>

    <div class="row g-4 mt-1">
      <div class="col-12">
        <div class="card shadow-sm">
          <div class="card-header">Backup Status (user DBs)</div>
          <div class="card-body p-0">
            <div id="backupStatus" class="table-responsive p-3">Loading...</div>
          </div>
        </div>
      </div>
    </div>

    <div class="row g-4 mt-1">
      <div class="col-12">
        <div class="card shadow-sm">
          <div class="card-header">Long-Running Queries (&gt; 30s)</div>
          <div class="card-body p-0">
            <div id="longRunning" class="table-responsive p-3">Loading...</div>
          </div>
        </div>
      </div>
    </div>

    <div class="row g-4 mt-1">
      <div class="col-lg-6">
        <div class="card shadow-sm">
          <div class="card-header">Top Wait Stats</div>
          <div class="card-body p-0">
            <div id="waitStats" class="table-responsive p-3">Loading...</div>
          </div>
        </div>
      </div>
      <div class="col-lg-6">
        <div class="card shadow-sm">
          <div class="card-header">Database Sizes</div>
          <div class="card-body p-0">
            <div id="dbSizes" class="table-responsive p-3">Loading...</div>
          </div>
        </div>
      </div>
    </div>

    <div class="row g-4 mt-1">
      <div class="col-lg-6">
        <div class="card shadow-sm">
          <div class="card-header">Top Databases by IO</div>
          <div class="card-body p-0">
            <div id="ioStats" class="table-responsive p-3">Loading...</div>
          </div>
        </div>
      </div>
      <div class="col-lg-6">
        <div class="card shadow-sm">
          <div class="card-header">TempDB Files</div>
          <div class="card-body p-0">
            <div id="tempdbFiles" class="table-responsive p-3">Loading...</div>
          </div>
        </div>
      </div>
    </div>

    <div class="row g-4 mt-1">
      <div class="col-12">
        <div class="card shadow-sm">
          <div class="card-header">Always On AG Health</div>
          <div class="card-body p-0">
            <div id="agHealth" class="table-responsive p-3">Loading...</div>
          </div>
        </div>
      </div>
    </div>

    <div class="row g-4 mt-1">
      <div class="col-12">
        <div class="card shadow-sm">
          <div class="card-header">Recent Error Log (24h)</div>
          <div class="card-body p-0">
            <div id="errorlog" class="table-responsive p-3">Loading...</div>
          </div>
        </div>
      </div>
    </div>

    <div class="row g-4 mt-1">
      <div class="col-lg-6">
        <div class="card shadow-sm">
          <div class="card-header">Replication Status</div>
          <div class="card-body p-0">
            <div id="replication" class="table-responsive p-3">Loading...</div>
          </div>
        </div>
      </div>
      <div class="col-lg-6">
        <div class="card shadow-sm">
          <div class="card-header">Memory / CPU Details</div>
          <div class="card-body p-3">
            <p id="ramCpu">Loading...</p>
          </div>
        </div>
      </div>
    </div>
  </div>

  <script>
    const serverId = {{ server.id }};

    function tableHtml(headers, rows, rowClassFn) {
      if (!rows.length) {
        return '<div class="text-muted p-2">No data available.</div>';
      }
      let html = '<table class="table table-sm table-hover mb-0"><thead><tr>';
      headers.forEach(h => html += `<th>${h}</th>`);
      html += '</tr></thead><tbody>';
      rows.forEach(row => {
        const cls = rowClassFn ? rowClassFn(row) : '';
        html += `<tr class="${cls}">`;
        headers.forEach(h => html += `<td>${row[h] !== undefined && row[h] !== null ? row[h] : ''}</td>`);
        html += '</tr>';
      });
      html += '</tbody></table>';
      return html;
    }

    function sectionMsg(elId, sectionKey, sectionErrors, emptyMsg) {
      if (sectionErrors && sectionErrors[sectionKey]) {
        document.getElementById(elId).innerHTML = `<div class="text-danger p-2">Error: ${sectionErrors[sectionKey]}</div>`;
        return true;
      }
      return false;
    }

    function refresh() {
      fetch(`/api/server/${serverId}`)
        .then(r => r.json())
        .then(data => {
          const statusEl = document.getElementById('sqlError');
          const errs = data.section_errors || {};
          if (data.sql_error) {
            statusEl.className = 'alert alert-danger';
            statusEl.textContent = `Connection error: ${data.sql_error}`;
          } else if (Object.keys(errs).length) {
            statusEl.className = 'alert alert-warning';
            statusEl.textContent = `Connected, but ${Object.keys(errs).length} section(s) errored: ${Object.keys(errs).join(', ')}`;
          } else {
            statusEl.className = 'alert alert-success';
            statusEl.textContent = `Connected — ${new Date().toLocaleTimeString()}`;
          }

          document.getElementById('locks').textContent = data.locks;
          document.getElementById('deadlocks').textContent = data.deadlocks;
          document.getElementById('cpu').textContent = `${data.cpu}%`;
          document.getElementById('ram').textContent = `${data.ram.Total || 0} MB`;
          document.getElementById('lastDeadlock').textContent = data.last_deadlock
            ? `Last deadlock (UTC): ${data.last_deadlock}` : '';

          if (!sectionMsg('failedJobs', 'failed_jobs', errs)) {
            const failedJobs = data.failed_jobs || [];
            document.getElementById('failedJobs').innerHTML = failedJobs.length
              ? tableHtml(['JobName', 'run_date', 'run_time', 'message'], failedJobs, () => 'table-danger')
              : '<div class="text-muted p-2">No failed jobs.</div>';
          }

          if (!sectionMsg('blockingDetail', 'blocking', errs)) {
            const blocking = data.blocking_detail || [];
            document.getElementById('blockingDetail').innerHTML = blocking.length
              ? tableHtml(['SessionId','BlockedBy','WaitType','WaitSec','DatabaseName','LoginName','HostName','QueryText'], blocking, () => 'table-warning')
              : '<div class="text-muted p-2">No blocking sessions.</div>';
          }

          if (!sectionMsg('serverInfo', 'disks', errs)) {
            const disks = data.server_info || [];
            document.getElementById('serverInfo').innerHTML = disks.length
              ? tableHtml(['Drive', 'TotalGB', 'AvailableGB', 'UsedGB'], disks)
              : '<div class="text-muted p-2">No disk info.</div>';
          }

          document.getElementById('ramCpu').innerHTML = `Total RAM: ${data.ram.Total || 0} MB<br>Used RAM: ${data.ram.Used || 0} MB<br>Available RAM: ${data.ram.Available || 0} MB<br>CPU: ${data.cpu}%`;

          if (!sectionMsg('replication', 'replication', errs)) {
            const replication = data.replication || [];
            document.getElementById('replication').innerHTML = replication.length
              ? tableHtml(['PublicationName', 'SubscriberDB', 'Status', 'LastSyncStatus', 'LastSyncSummary'], replication)
              : '<div class="text-muted p-2">No replication configured.</div>';
          }

          if (!sectionMsg('backupStatus', 'backups', errs)) {
            const backups = data.backup_status || [];
            document.getElementById('backupStatus').innerHTML = backups.length
              ? tableHtml(
                  ['DatabaseName','RecoveryModel','LastFullBackup','LastDiffBackup','LastLogBackup','HrsSinceFull'],
                  backups,
                  row => (row.HrsSinceFull === null || row.HrsSinceFull > 24) ? 'table-danger' : ''
                )
              : '<div class="text-muted p-2">No user databases.</div>';
          }

          if (!sectionMsg('longRunning', 'long_running', errs)) {
            const lr = data.long_running || [];
            document.getElementById('longRunning').innerHTML = lr.length
              ? tableHtml(
                  ['SessionId','Status','DatabaseName','LoginName','HostName','Command','ElapsedSec','WaitType','WaitSec','QueryText'],
                  lr, row => row.ElapsedSec > 300 ? 'table-danger' : 'table-warning'
                )
              : '<div class="text-muted p-2">No queries running &gt; 30 seconds.</div>';
          }

          if (!sectionMsg('waitStats', 'wait_stats', errs)) {
            const ws = data.wait_stats || [];
            document.getElementById('waitStats').innerHTML = ws.length
              ? tableHtml(['WaitType','WaitingTasks','WaitSec','MaxWaitMs','SignalWaitMs'], ws)
              : '<div class="text-muted p-2">No significant waits.</div>';
          }

          if (!sectionMsg('dbSizes', 'db_sizes', errs)) {
            const sz = data.db_sizes || [];
            document.getElementById('dbSizes').innerHTML = sz.length
              ? tableHtml(['DatabaseName','DataMB','LogMB','TotalMB'], sz)
              : '<div class="text-muted p-2">No user databases.</div>';
          }

          if (!sectionMsg('ioStats', 'io_stats', errs)) {
            const io = data.io_stats || [];
            document.getElementById('ioStats').innerHTML = io.length
              ? tableHtml(['DatabaseName','TotalReads','TotalWrites','ReadMB','WriteMB','IoStallMs'], io)
              : '<div class="text-muted p-2">No IO data.</div>';
          }

          if (!sectionMsg('tempdbFiles', 'tempdb', errs)) {
            const td = data.tempdb || [];
            document.getElementById('tempdbFiles').innerHTML = td.length
              ? tableHtml(['FileName','Type','SizeMB','MaxSizeMB','PctGrowth','GrowthValue'], td)
              : '<div class="text-muted p-2">No TempDB files.</div>';
          }

          if (!sectionMsg('agHealth', 'ag_health', errs)) {
            const ag = data.ag_health || [];
            document.getElementById('agHealth').innerHTML = ag.length
              ? tableHtml(
                  ['AGName','ReplicaServer','DatabaseName','SyncState','SyncHealth','LastHardened','LastRedone','LogSendQueueKB','RedoQueueKB'],
                  ag,
                  row => row.SyncHealth && row.SyncHealth !== 'HEALTHY' ? 'table-danger' : ''
                )
              : '<div class="text-muted p-2">No Always On Availability Groups configured.</div>';
          }

          if (!sectionMsg('errorlog', 'errorlog', errs)) {
            const el = data.errorlog || [];
            document.getElementById('errorlog').innerHTML = el.length
              ? tableHtml(['LogDate','ProcessInfo','Text'], el, () => 'table-warning')
              : '<div class="text-muted p-2">No relevant error log entries in the last 24 hours.</div>';
          }
        })
        .catch(err => {
          document.getElementById('sqlError').className = 'alert alert-danger';
          document.getElementById('sqlError').textContent = `Fetch error: ${err}`;
        });
    }

    refresh();
    setInterval(refresh, 30000);
  </script>
</body>
</html>
'''


def load_servers():
    servers = []
    with open(CSV_PATH, newline='', encoding='utf-8') as csvfile:
        reader = csv.DictReader(csvfile)
        for row in reader:
            row['id'] = int(row['id'])
            servers.append(row)
    return servers


def get_connection_string(server):
    parts = [
        f"DRIVER={{ODBC Driver 17 for SQL Server}}",
        f"SERVER={server['server']}",
        f"DATABASE={server['database']}",
        "TrustServerCertificate=Yes",
        "Connection Timeout=5"
    ]
    if server.get('uid') and server.get('pwd'):
        parts.append(f"UID={server['uid']}")
        parts.append(f"PWD={server['pwd']}")
    else:
        parts.append("Trusted_Connection=yes")
    return ';'.join(parts)


def execute_query(conn_str, query):
    try:
        with pyodbc.connect(conn_str, autocommit=True) as conn:
            cursor = conn.cursor()
            cursor.execute(query)
            columns = [column[0] for column in cursor.description]
            return [dict(zip(columns, row)) for row in cursor.fetchall()], None
    except Exception as ex:
        return None, str(ex)


@app.route('/')
def index():
    return render_template_string(HTML_INDEX, servers=load_servers())


@app.route('/server/<int:server_id>')
def server_page(server_id):
    servers = load_servers()
    server = next((s for s in servers if s['id'] == server_id), None)
    if not server:
        return 'Server not found', 404
    return render_template_string(HTML_SERVER, server=server)


QUERY_SERVER_SUMMARY = """
SELECT
    CAST(SERVERPROPERTY('ProductVersion') AS NVARCHAR(50)) AS ProductVersion,
    CAST(SERVERPROPERTY('ProductLevel')   AS NVARCHAR(50)) AS ProductLevel,
    CAST(SERVERPROPERTY('Edition')        AS NVARCHAR(100)) AS Edition,
    (SELECT sqlserver_start_time FROM sys.dm_os_sys_info) AS SqlStartTime,
    (SELECT COUNT(*) FROM sys.databases
        WHERE database_id > 4 AND state_desc = 'ONLINE') AS DbCount,
    (SELECT COUNT(*) FROM (
        SELECT j.job_id, h.run_status,
               ROW_NUMBER() OVER (PARTITION BY j.job_id ORDER BY h.run_date DESC, h.run_time DESC) rn
        FROM msdb.dbo.sysjobs j
        INNER JOIN msdb.dbo.sysjobhistory h ON h.job_id = j.job_id AND h.step_id = 0
        WHERE j.enabled = 1
    ) x WHERE x.rn = 1 AND x.run_status = 0) AS FailedJobCount,
    (SELECT COUNT(*) FROM sys.server_principals p
        INNER JOIN sys.server_role_members rm ON rm.member_principal_id = p.principal_id
        INNER JOIN sys.server_principals r ON r.principal_id = rm.role_principal_id
        WHERE r.name = 'sysadmin' AND p.is_disabled = 0) AS SysadminCount,
    (SELECT COUNT(*) FROM sys.dm_exec_sessions WHERE is_user_process = 1) AS ActiveSessions,
    (SELECT CAST(SUM(size) * 8.0 / 1024 / 1024 AS DECIMAL(10,2))
        FROM sys.master_files WHERE database_id > 4) AS TotalSizeGB,
    (SELECT ISNULL(MAX(hrs), 0) FROM (
        SELECT DATEDIFF(HOUR,
            ISNULL(MAX(CASE WHEN bs.type = 'D' THEN bs.backup_finish_date END), '2000-01-01'),
            GETDATE()) AS hrs
        FROM sys.databases d
        LEFT JOIN msdb.dbo.backupset bs ON bs.database_name = d.name
        WHERE d.database_id > 4 AND d.state_desc = 'ONLINE'
        GROUP BY d.name
    ) x) AS OldestBackupHrs,
    (SELECT MAX(CASE WHEN status_desc = 'Running' THEN 1 ELSE 0 END)
        FROM sys.dm_server_services WHERE servicename LIKE 'SQL Server Agent%') AS AgentRunning
"""

QUERY_LONG_RUNNING = """
SELECT TOP 20
    r.session_id AS SessionId,
    r.status AS Status,
    DB_NAME(r.database_id) AS DatabaseName,
    s.login_name AS LoginName,
    s.host_name AS HostName,
    r.command AS Command,
    r.cpu_time AS CpuTimeMs,
    r.total_elapsed_time / 1000 AS ElapsedSec,
    ISNULL(r.wait_type, '') AS WaitType,
    r.wait_time / 1000 AS WaitSec,
    LEFT(t.text, 200) AS QueryText
FROM sys.dm_exec_requests r
INNER JOIN sys.dm_exec_sessions s ON r.session_id = s.session_id
OUTER APPLY sys.dm_exec_sql_text(r.sql_handle) t
WHERE r.session_id > 50
  AND r.total_elapsed_time > 30000
  AND s.is_user_process = 1
ORDER BY r.total_elapsed_time DESC
"""

QUERY_WAIT_STATS = """
SELECT TOP 10
    wait_type AS WaitType,
    waiting_tasks_count AS WaitingTasks,
    wait_time_ms / 1000 AS WaitSec,
    max_wait_time_ms AS MaxWaitMs,
    signal_wait_time_ms AS SignalWaitMs
FROM sys.dm_os_wait_stats
WHERE wait_type NOT IN (
    'CLR_SEMAPHORE','LAZYWRITER_SLEEP','RESOURCE_QUEUE','SLEEP_TASK',
    'SLEEP_SYSTEMTASK','SQLTRACE_BUFFER_FLUSH','WAITFOR','LOGMGR_QUEUE',
    'CHECKPOINT_QUEUE','REQUEST_FOR_DEADLOCK_SEARCH','XE_TIMER_EVENT',
    'BROKER_TO_FLUSH','BROKER_TASK_STOP','CLR_MANUAL_EVENT','CLR_AUTO_EVENT',
    'DISPATCHER_QUEUE_SEMAPHORE','FT_IFTS_SCHEDULER_IDLE_WAIT',
    'XE_DISPATCHER_WAIT','XE_DISPATCHER_JOIN','BROKER_EVENTHANDLER',
    'TRACEWRITE','FT_IFTSHC_MUTEX','SQLTRACE_INCREMENTAL_FLUSH_SLEEP',
    'BROKER_RECEIVE_WAITFOR','ONDEMAND_TASK_QUEUE','DBMIRROR_EVENTS_QUEUE',
    'DBMIRRORING_CMD','BROKER_TRANSMITTER','SQLTRACE_WAIT_ENTRIES',
    'SLEEP_BPOOL_FLUSH','HADR_FILESTREAM_IOMGR_IOCOMPLETION','DIRTY_PAGE_POLL',
    'SP_SERVER_DIAGNOSTICS_SLEEP','PWAIT_ALL_COMPONENTS_INITIALIZED',
    'QDS_PERSIST_TASK_MAIN_LOOP_SLEEP','QDS_CLEANUP_STALE_QUERIES_TASK_MAIN_LOOP_SLEEP'
)
AND waiting_tasks_count > 0
ORDER BY wait_time_ms DESC
"""

QUERY_DB_SIZES = """
SELECT
    DB_NAME(database_id) AS DatabaseName,
    CAST(SUM(CASE WHEN type = 0 THEN size END) * 8.0 / 1024 AS DECIMAL(10,2)) AS DataMB,
    CAST(SUM(CASE WHEN type = 1 THEN size END) * 8.0 / 1024 AS DECIMAL(10,2)) AS LogMB,
    CAST(SUM(size) * 8.0 / 1024 AS DECIMAL(10,2)) AS TotalMB
FROM sys.master_files
WHERE database_id > 4
GROUP BY database_id
ORDER BY SUM(size) DESC
"""

QUERY_ERRORLOG = """
SET NOCOUNT ON;
DECLARE @log TABLE (LogDate datetime, ProcessInfo nvarchar(64), [Text] nvarchar(max));
INSERT INTO @log EXEC sys.xp_readerrorlog 0, 1, NULL, NULL;
SELECT TOP 50
    LogDate,
    ProcessInfo,
    LEFT([Text], 500) AS [Text]
FROM @log
WHERE LogDate >= DATEADD(HOUR, -24, GETDATE())
  AND ([Text] LIKE '%Error:%' OR [Text] LIKE '%Severity: 1[7-9]%'
       OR [Text] LIKE '%Severity: 2[0-5]%' OR [Text] LIKE '%FAIL%'
       OR [Text] LIKE '%failed%')
ORDER BY LogDate DESC
"""

QUERY_AG_HEALTH = """
SELECT
    ag.name AS AGName,
    ar.replica_server_name AS ReplicaServer,
    DB_NAME(drs.database_id) AS DatabaseName,
    drs.synchronization_state_desc AS SyncState,
    drs.synchronization_health_desc AS SyncHealth,
    drs.last_hardened_time AS LastHardened,
    drs.last_redone_time AS LastRedone,
    drs.log_send_queue_size AS LogSendQueueKB,
    drs.redo_queue_size AS RedoQueueKB
FROM sys.availability_groups ag
INNER JOIN sys.availability_replicas ar ON ar.group_id = ag.group_id
INNER JOIN sys.dm_hadr_database_replica_states drs ON drs.replica_id = ar.replica_id
ORDER BY ag.name, ar.replica_server_name
"""

QUERY_TEMPDB = """
SELECT
    name AS FileName,
    physical_name AS PhysicalPath,
    type_desc AS Type,
    CAST(size * 8.0 / 1024 AS DECIMAL(10,2)) AS SizeMB,
    CASE WHEN max_size = -1 THEN -1 ELSE CAST(max_size * 8.0 / 1024 AS DECIMAL(10,2)) END AS MaxSizeMB,
    is_percent_growth AS PctGrowth,
    growth AS GrowthValue
FROM tempdb.sys.database_files
ORDER BY type, file_id
"""

QUERY_IO_STATS = """
SELECT TOP 10
    DB_NAME(vfs.database_id) AS DatabaseName,
    SUM(vfs.num_of_reads) AS TotalReads,
    SUM(vfs.num_of_writes) AS TotalWrites,
    CAST(SUM(vfs.num_of_bytes_read) / 1024.0 / 1024.0 AS DECIMAL(12,2)) AS ReadMB,
    CAST(SUM(vfs.num_of_bytes_written) / 1024.0 / 1024.0 AS DECIMAL(12,2)) AS WriteMB,
    SUM(vfs.io_stall) AS IoStallMs
FROM sys.dm_io_virtual_file_stats(NULL, NULL) vfs
WHERE vfs.database_id > 4
GROUP BY vfs.database_id
ORDER BY (SUM(vfs.num_of_reads) + SUM(vfs.num_of_writes)) DESC
"""


QUERY_FAILED_JOBS = """
SELECT TOP 10 j.name AS JobName, h.run_date, h.run_time, h.message
FROM msdb.dbo.sysjobs j
INNER JOIN msdb.dbo.sysjobhistory h ON j.job_id = h.job_id
WHERE h.run_status = 0
ORDER BY h.run_date DESC, h.run_time DESC
"""

QUERY_BLOCKING = """
SELECT
    r.session_id AS SessionId,
    r.blocking_session_id AS BlockedBy,
    r.wait_type AS WaitType,
    r.wait_time / 1000 AS WaitSec,
    DB_NAME(r.database_id) AS DatabaseName,
    s.login_name AS LoginName,
    s.host_name AS HostName,
    LEFT(t.text, 120) AS QueryText
FROM sys.dm_exec_requests r
INNER JOIN sys.dm_exec_sessions s ON r.session_id = s.session_id
OUTER APPLY sys.dm_exec_sql_text(r.sql_handle) t
WHERE r.blocking_session_id <> 0
ORDER BY r.wait_time DESC
"""

QUERY_DEADLOCKS = """
;WITH SystemHealth AS (
    SELECT CAST(st.target_data AS XML) AS TargetData
    FROM sys.dm_xe_session_targets st
    INNER JOIN sys.dm_xe_sessions s ON s.address = st.event_session_address
    WHERE s.name = 'system_health' AND st.target_name = 'ring_buffer'
)
SELECT
    TargetData.value('count(/RingBufferTarget/event[@name="xml_deadlock_report"])', 'int') AS DeadlockCount,
    TargetData.value('(/RingBufferTarget/event[@name="xml_deadlock_report"][last()]/@timestamp)[1]', 'datetime') AS LastDeadlockUtc
FROM SystemHealth
"""

QUERY_DISKS = """
SELECT vs.volume_mount_point AS Drive,
       vs.total_bytes / 1024 / 1024 / 1024 AS TotalGB,
       vs.available_bytes / 1024 / 1024 / 1024 AS AvailableGB,
       (vs.total_bytes - vs.available_bytes) / 1024 / 1024 / 1024 AS UsedGB
FROM sys.master_files mf
CROSS APPLY sys.dm_os_volume_stats(mf.database_id, mf.file_id) vs
GROUP BY vs.volume_mount_point, vs.total_bytes, vs.available_bytes
"""

QUERY_RAM = """
SELECT total_physical_memory_kb / 1024 AS TotalRAM_MB,
       available_physical_memory_kb / 1024 AS AvailableRAM_MB,
       (total_physical_memory_kb - available_physical_memory_kb) / 1024 AS UsedRAM_MB
FROM sys.dm_os_sys_memory
"""

QUERY_CPU = """
SELECT TOP 1 record.value('(./Record/SchedulerMonitorEvent/SystemHealth/ProcessUtilization)[1]', 'int') AS CPU_Utilization
FROM (
    SELECT [timestamp], convert(xml, record) AS record
    FROM sys.dm_os_ring_buffers
    WHERE ring_buffer_type = N'RING_BUFFER_SCHEDULER_MONITOR'
      AND record LIKE '%<SystemHealth>%'
) AS x
ORDER BY [timestamp] DESC
"""

QUERY_REPLICATION = """
SELECT p.publication AS PublicationName,
       s.subscriber_db AS SubscriberDB,
       s.status AS Status,
       s.last_sync_status AS LastSyncStatus,
       s.last_sync_summary AS LastSyncSummary
FROM distribution.dbo.MSpublications p
LEFT JOIN distribution.dbo.MSsubscriptions s ON p.publication_id = s.publication_id
"""

QUERY_BACKUPS = """
SELECT d.name AS DatabaseName,
       d.recovery_model_desc AS RecoveryModel,
       MAX(CASE WHEN bs.type = 'D' THEN bs.backup_finish_date END) AS LastFullBackup,
       MAX(CASE WHEN bs.type = 'I' THEN bs.backup_finish_date END) AS LastDiffBackup,
       MAX(CASE WHEN bs.type = 'L' THEN bs.backup_finish_date END) AS LastLogBackup,
       DATEDIFF(HOUR, MAX(CASE WHEN bs.type = 'D' THEN bs.backup_finish_date END), GETDATE()) AS HrsSinceFull
FROM sys.databases d
LEFT JOIN msdb.dbo.backupset bs ON bs.database_name = d.name
WHERE d.database_id > 4 AND d.state_desc = 'ONLINE'
GROUP BY d.name, d.recovery_model_desc
ORDER BY HrsSinceFull DESC, d.name
"""


def _serialize(rows):
    """Convert datetime objects to ISO strings so jsonify doesn't choke."""
    if not rows:
        return rows
    import datetime
    out = []
    for row in rows:
        clean = {}
        for k, v in row.items():
            if isinstance(v, (datetime.datetime, datetime.date)):
                clean[k] = v.isoformat(sep=' ', timespec='seconds')
            else:
                clean[k] = v
        out.append(clean)
    return out


SQL_MAJOR_TO_NAME = {
    16: 'SQL Server 2022',
    15: 'SQL Server 2019',
    14: 'SQL Server 2017',
    13: 'SQL Server 2016',
    12: 'SQL Server 2014',
    11: 'SQL Server 2012',
    10: 'SQL Server 2008',
}


def friendly_version(product_version, product_level, edition):
    """Format '16.0.1000.6' / 'RTM' / 'Standard Edition (64-bit)' into a readable label."""
    if not product_version:
        return None
    name = None
    try:
        major = int(product_version.split('.')[0])
        name = SQL_MAJOR_TO_NAME.get(major, f'SQL Server (v{major})')
    except (ValueError, IndexError):
        name = 'SQL Server'
    edition_short = (edition or '').replace(' Edition', '').replace(' (64-bit)', '').strip()
    parts = [name]
    if product_level:
        parts.append(product_level)
    label = ' '.join(parts)
    if edition_short:
        label += f' — {edition_short}'
    return f'{label} ({product_version})'


def format_uptime(start_time):
    """Convert SQL start time → 'Xd Yh' / 'Xh Ym' label. Returns None if start_time is null."""
    if not start_time:
        return None
    import datetime as _dt
    if isinstance(start_time, str):
        try:
            start_time = _dt.datetime.fromisoformat(start_time)
        except ValueError:
            return None
    delta = _dt.datetime.now() - start_time
    total_min = int(delta.total_seconds() // 60)
    if total_min < 60:
        return f'{total_min}m'
    hrs = total_min // 60
    mins = total_min % 60
    if hrs < 24:
        return f'{hrs}h {mins}m'
    days = hrs // 24
    rem_hrs = hrs % 24
    return f'{days}d {rem_hrs}h'


def fetch_server_summary(server):
    """Run the lightweight per-server summary query. Returns a dict suitable for JSON."""
    out = {
        'id': server['id'],
        'name': server['name'],
        'server': server['server'],
        'version': None,
        'uptime': None,
        'sql_start_time': None,
        'db_count': 0,
        'failed_job_count': 0,
        'sa_count': 0,
        'active_sessions': 0,
        'total_size_gb': 0,
        'oldest_backup_hrs': 0,
        'agent_running': None,
        'error': None,
    }
    conn_str = get_connection_string(server)
    rows, error = execute_query(conn_str, QUERY_SERVER_SUMMARY)
    if error:
        out['error'] = (error.split('\n')[0])[:300]
        return out
    if rows:
        r = rows[0]
        out['version'] = friendly_version(r.get('ProductVersion'), r.get('ProductLevel'), r.get('Edition'))
        start = r.get('SqlStartTime')
        out['uptime'] = format_uptime(start)
        if start is not None:
            out['sql_start_time'] = start.isoformat(sep=' ', timespec='seconds') if hasattr(start, 'isoformat') else str(start)
        out['db_count'] = r.get('DbCount', 0) or 0
        out['failed_job_count'] = r.get('FailedJobCount', 0) or 0
        out['sa_count'] = r.get('SysadminCount', 0) or 0
        out['active_sessions'] = r.get('ActiveSessions', 0) or 0
        size_gb = r.get('TotalSizeGB', 0)
        out['total_size_gb'] = float(size_gb) if size_gb is not None else 0
        out['oldest_backup_hrs'] = r.get('OldestBackupHrs', 0) or 0
        agent = r.get('AgentRunning')
        out['agent_running'] = bool(agent) if agent is not None else None
    return out


@app.route('/api/summary')
def summary_api():
    servers = load_servers()
    if not servers:
        return jsonify([])
    # Fan out across servers so one slow/dead server doesn't block the others.
    with ThreadPoolExecutor(max_workers=min(8, len(servers))) as pool:
        results = list(pool.map(fetch_server_summary, servers))
    results.sort(key=lambda r: r['id'])
    return jsonify(results)


@app.route('/api/server/<int:server_id>')
def server_api(server_id):
    servers = load_servers()
    server = next((s for s in servers if s['id'] == server_id), None)
    if not server:
        return jsonify({'error': 'Server not found'}), 404

    conn_str = get_connection_string(server)
    result = {
        'Server': f"{server['name']} ({server['server']})",
        'sql_error': None,
        'section_errors': {},
        'failed_jobs': [],
        'locks': 0,
        'deadlocks': 0,
        'last_deadlock': None,
        'blocking_detail': [],
        'server_info': [],
        'ram': {},
        'cpu': 0,
        'replication': [],
        'backup_status': [],
        'long_running': [],
        'wait_stats': [],
        'db_sizes': [],
        'errorlog': [],
        'ag_health': [],
        'tempdb': [],
        'io_stats': [],
    }

    # Connectivity probe — if this fails, every section will fail the same way; report once.
    try:
        with pyodbc.connect(conn_str, timeout=5) as _:
            pass
    except Exception as ex:
        result['sql_error'] = str(ex)
        return jsonify(result)

    sections = [
        ('failed_jobs', QUERY_FAILED_JOBS),
        ('blocking', QUERY_BLOCKING),
        ('deadlocks', QUERY_DEADLOCKS),
        ('disks', QUERY_DISKS),
        ('ram', QUERY_RAM),
        ('cpu', QUERY_CPU),
        ('replication', QUERY_REPLICATION),
        ('backups', QUERY_BACKUPS),
        ('long_running', QUERY_LONG_RUNNING),
        ('wait_stats', QUERY_WAIT_STATS),
        ('db_sizes', QUERY_DB_SIZES),
        ('errorlog', QUERY_ERRORLOG),
        ('ag_health', QUERY_AG_HEALTH),
        ('tempdb', QUERY_TEMPDB),
        ('io_stats', QUERY_IO_STATS),
    ]
    data = {}
    for key, query in sections:
        rows, error = execute_query(conn_str, query)
        if error:
            result['section_errors'][key] = (error.split('\n')[0])[:300]
            data[key] = []
        else:
            data[key] = _serialize(rows) or []

    result['failed_jobs'] = data['failed_jobs']
    result['blocking_detail'] = data['blocking']
    result['locks'] = len(data['blocking'])
    if data['deadlocks']:
        result['deadlocks'] = data['deadlocks'][0].get('DeadlockCount', 0) or 0
        result['last_deadlock'] = data['deadlocks'][0].get('LastDeadlockUtc')
    result['server_info'] = data['disks']
    if data['ram']:
        result['ram'] = {
            'Total': data['ram'][0].get('TotalRAM_MB', 0),
            'Used': data['ram'][0].get('UsedRAM_MB', 0),
            'Available': data['ram'][0].get('AvailableRAM_MB', 0),
        }
    if data['cpu']:
        result['cpu'] = data['cpu'][0].get('CPU_Utilization', 0) or 0
    result['replication'] = data['replication']
    result['backup_status'] = data['backups']
    result['long_running'] = data['long_running']
    result['wait_stats'] = data['wait_stats']
    result['db_sizes'] = data['db_sizes']
    result['errorlog'] = data['errorlog']
    result['ag_health'] = data['ag_health']
    result['tempdb'] = data['tempdb']
    result['io_stats'] = data['io_stats']

    return jsonify(result)


HTML_COMPARE = '''
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Server Comparison</title>
  <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/css/bootstrap.min.css" rel="stylesheet">
  <style>
    body { background: #f8f9fa; }
    th, td { white-space: nowrap; }
    .bad { color: #dc3545; font-weight: 600; }
    .warn { color: #fd7e14; font-weight: 600; }
    .ok { color: #198754; }
  </style>
</head>
<body>
  <nav class="navbar navbar-expand-lg navbar-dark bg-dark mb-4">
    <div class="container">
      <a class="navbar-brand" href="/">SQL Dashboard</a>
      <div class="ms-auto">
        <a class="btn btn-outline-light btn-sm" href="/">Servers</a>
        <button class="btn btn-outline-light btn-sm ms-2" onclick="loadCompare()">Refresh</button>
      </div>
    </div>
  </nav>
  <div class="container-fluid">
    <h1 class="h3 mb-3">Server Comparison</h1>
    <div id="compareTable" class="card shadow-sm"><div class="card-body">Loading...</div></div>
  </div>
  <script>
    function cell(val, klass) { return `<td class="${klass||''}">${val}</td>`; }
    function loadCompare() {
      fetch('/api/summary').then(r => r.json()).then(rows => {
        let h = '<div class="table-responsive"><table class="table table-sm table-hover mb-0"><thead><tr>';
        h += '<th>Metric</th>';
        rows.forEach(r => h += `<th>${r.name}<br><small class="text-muted">${r.server}</small></th>`);
        h += '</tr></thead><tbody>';
        const metrics = [
          {label:'Status', get: r => r.error ? '<span class="bad">DOWN</span>' : '<span class="ok">UP</span>'},
          {label:'Version', get: r => r.version || '--'},
          {label:'Uptime', get: r => r.uptime || '--'},
          {label:'Databases', get: r => r.db_count},
          {label:'Failed Jobs', get: r => r.failed_job_count, klass: r => r.failed_job_count>0?'bad':'ok'},
          {label:'Sysadmins', get: r => r.sa_count, klass: r => r.sa_count>2?'warn':'ok'},
          {label:'Active Sessions', get: r => r.active_sessions},
          {label:'Total Size GB', get: r => r.total_size_gb},
          {label:'Oldest Backup (h)', get: r => r.oldest_backup_hrs, klass: r => r.oldest_backup_hrs>24?'bad':'ok'},
          {label:'SQL Agent', get: r => r.agent_running===true?'<span class="ok">Running</span>':r.agent_running===false?'<span class="bad">Stopped</span>':'--'},
        ];
        metrics.forEach(m => {
          h += `<tr><th>${m.label}</th>`;
          rows.forEach(r => {
            if (r.error && m.label !== 'Status') { h += cell('--', 'bad'); return; }
            const v = m.get(r);
            const k = m.klass ? m.klass(r) : '';
            h += cell(v === null || v === undefined ? '--' : v, k);
          });
          h += '</tr>';
        });
        h += '</tbody></table></div>';
        document.getElementById('compareTable').innerHTML = h;
      }).catch(err => {
        document.getElementById('compareTable').innerHTML = `<div class="card-body text-danger">Error: ${err}</div>`;
      });
    }
    loadCompare();
    setInterval(loadCompare, 30000);
  </script>
</body>
</html>
'''


@app.route('/compare')
def compare_page():
    return render_template_string(HTML_COMPARE)


CSV_FIELDNAMES = ['id', 'name', 'server', 'database', 'uid', 'pwd', 'trust_server_certificate']


@app.route('/api/add-server', methods=['POST'])
def add_server_api():
    payload = request.get_json(silent=True) or {}
    name = (payload.get('name') or '').strip()
    server = (payload.get('server') or '').strip()
    if not name or not server:
        return jsonify({'error': 'name and server are required'}), 400

    new_row = {
        'name': name,
        'server': server,
        'database': (payload.get('database') or 'master').strip(),
        'uid': (payload.get('uid') or '').strip(),
        'pwd': payload.get('pwd') or '',
        'trust_server_certificate': payload.get('trust_server_certificate') or 'yes',
    }

    with CSV_LOCK:
        existing = load_servers() if os.path.exists(CSV_PATH) else []
        if any(s['name'].lower() == name.lower() and s['server'].lower() == server.lower() for s in existing):
            return jsonify({'error': 'A server with this name and host already exists'}), 409
        next_id = max((int(s['id']) for s in existing), default=0) + 1
        new_row['id'] = next_id

        write_header = not os.path.exists(CSV_PATH) or os.path.getsize(CSV_PATH) == 0
        with open(CSV_PATH, 'a', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=CSV_FIELDNAMES)
            if write_header:
                writer.writeheader()
            writer.writerow(new_row)

    return jsonify({'ok': True, 'id': next_id})


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)
