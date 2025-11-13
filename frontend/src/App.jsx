import { useEffect, useMemo, useState } from 'react'
import CrewResult from './components/CrewResult'
import './App.css'

const API_BASE = import.meta.env.VITE_API_BASE || 'http://127.0.0.1:8000'

const initialCrewQuery = 'Summarize this filing: key KPIs, strategic highlights, and risk factors.'

const statusColor = (status) => {
  switch (status) {
    case 'done':
      return 'status-pill success'
    case 'running':
      return 'status-pill info'
    case 'queued':
      return 'status-pill warning'
    case 'failed':
      return 'status-pill danger'
    default:
      return 'status-pill'
  }
}

const timeAgo = (timestamp) => {
  if (!timestamp) return 'unknown'
  const diff = Date.now() - new Date(timestamp).getTime()
  const minutes = Math.floor(diff / 60000)
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes}m ago`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours}h ago`
  const days = Math.floor(hours / 24)
  return `${days}d ago`
}

const statusProgress = (status) => {
  switch (status) {
    case 'queued':
      return 15
    case 'running':
      return 65
    case 'done':
      return 100
    case 'failed':
      return 100
    default:
      return 0
  }
}

const formatDuration = (start, end) => {
  if (!start) return ''
  const finish = end ? new Date(end).getTime() : Date.now()
  const diff = finish - new Date(start).getTime()
  if (diff < 0) return ''
  const minutes = Math.floor(diff / 60000)
  const seconds = Math.floor((diff % 60000) / 1000)
  if (minutes >= 60) {
    const hours = Math.floor(minutes / 60)
    const rem = minutes % 60
    return `${hours}h ${rem}m`
  }
  if (minutes >= 1) return `${minutes}m ${seconds}s`
  return `${seconds}s`
}

async function apiFetch(path, { method = 'GET', body, token } = {}) {
  const url = path.startsWith('http') ? path : `${API_BASE}${path}`
  const headers = {}
  if (!(body instanceof FormData) && method !== 'GET') {
    headers['Content-Type'] = 'application/json'
  }
  if (token) {
    headers['Authorization'] = `Bearer ${token}`
  }
  const res = await fetch(url, {
    method,
    headers,
    body: body instanceof FormData ? body : body ? JSON.stringify(body) : undefined,
  })
  if (!res.ok) {
    const text = await res.text()
    throw new Error(text || res.statusText)
  }
  if (res.status === 204) {
    return null
  }
  return res.json()
}

function App() {
  const [token, setToken] = useState(() => localStorage.getItem('fda_token') || '')
  const [loginForm, setLoginForm] = useState({ email: '', password: '' })
  const [loginRole, setLoginRole] = useState('analyst')
  const [user, setUser] = useState(null)
  const [documents, setDocuments] = useState([])
  const [selectedDoc, setSelectedDoc] = useState(null)
  const [uploading, setUploading] = useState(false)
  const [analyses, setAnalyses] = useState([])
  const [crewQuery, setCrewQuery] = useState(initialCrewQuery)
  const [crewResult, setCrewResult] = useState(null)
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const [adminUsers, setAdminUsers] = useState([])
  const [adminActivity, setAdminActivity] = useState(null)
  const [pinnedWidgets, setPinnedWidgets] = useState({ tracker: false, analyses: false })

  useEffect(() => {
    if (token) {
      localStorage.setItem('fda_token', token)
      bootstrap()
    } else {
      localStorage.removeItem('fda_token')
      setUser(null)
      setDocuments([])
      setAnalyses([])
      setCrewResult(null)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token])

  async function bootstrap() {
    try {
      const me = await apiFetch('/auth/me', { token })
      setUser(me)
      await loadDocuments()
      if (me.role === 'admin') {
        await loadAdminUsers()
      } else {
        setAdminUsers([])
        setAdminActivity(null)
      }
    } catch (err) {
      console.error(err)
      setMessage('Session expired. Please log in again.')
      setToken('')
    }
  }

  async function loadDocuments() {
    if (!token) return
    setBusy(true)
    try {
      const data = await apiFetch('/documents', { token })
      setDocuments(data.items || [])
    } catch (err) {
      setMessage(`Failed to load documents: ${err.message}`)
    } finally {
      setBusy(false)
    }
  }

  async function handleLogin(e) {
    e.preventDefault()
    setMessage('')
    try {
      const data = await apiFetch('/auth/login', {
        method: 'POST',
        body: loginForm,
      })
      setToken(data.access_token)
    } catch (err) {
      setMessage(`Login failed: ${err.message}`)
    }
  }

  function handleLogout() {
    setToken('')
    setLoginForm({ email: '', password: '' })
  }

  async function handleUpload(file) {
    if (!file) return
    setUploading(true)
    setMessage('')
    try {
      const form = new FormData()
      form.append('f', file)
      const doc = await apiFetch('/documents/upload', { method: 'POST', body: form, token })
      setDocuments((prev) => {
        const existing = prev.filter((d) => d.id !== doc.id)
        return [doc, ...existing]
      })
      setMessage(`Uploaded ${doc.original_name}`)
    } catch (err) {
      setMessage(`Upload failed: ${err.message}`)
    } finally {
      setUploading(false)
    }
  }

  async function enqueueAnalysis(doc) {
    setMessage('')
    try {
      const res = await apiFetch(`/analyses/enqueue?document_id=${doc.id}`, {
        method: 'POST',
        token,
      })
      setAnalyses((prev) => [res, ...prev])
      setMessage('Analysis queued.')
    } catch (err) {
      setMessage(`Enqueue failed: ${err.message}`)
    }
  }

  async function refreshAnalysis(analysis, options = {}) {
    const { silent = false } = options
    if (!silent) setMessage('')
    try {
      const res = await apiFetch(`/analyses/${analysis.id}`, { token })
      setAnalyses((prev) =>
        prev.map((item) => (item.id === res.id ? res : item)),
      )
    } catch (err) {
      if (!silent) setMessage(`Refresh failed: ${err.message}`)
    }
  }

  async function runCrew(doc) {
    setMessage('')
    setCrewResult(null)
    try {
      const form = new FormData()
      form.append('query', crewQuery)
      const res = await apiFetch(`/crewai/analyze/by-id/${doc.id}`, {
        method: 'POST',
        body: form,
        token,
      })
      setCrewResult(res)
    } catch (err) {
      setMessage(`Crew run failed: ${err.message}`)
    }
  }

  const currentAnalyses = useMemo(() => analyses.slice(0, 5), [analyses])
  const tracker = useMemo(() => {
    const summary = { queued: 0, running: 0, done: 0, failed: 0 }
    analyses.forEach((item) => {
      if (summary[item.status] !== undefined) summary[item.status] += 1
    })
    return summary
  }, [analyses])

  const togglePin = (key) => {
    setPinnedWidgets((prev) => ({ ...prev, [key]: !prev[key] }))
  }


  useEffect(() => {
    if (!token) return
    const interval = setInterval(() => {
      const pending = analyses.filter((item) => item.status === 'queued' || item.status === 'running')
      pending.forEach((analysis) => refreshAnalysis(analysis, { silent: true }))
    }, 5000)
    return () => clearInterval(interval)
  }, [analyses, token])

  async function loadAdminUsers() {
    try {
      const data = await apiFetch('/admin/users', { token })
      setAdminUsers(data)
    } catch (err) {
      setMessage(`Failed to load admin snapshot: ${err.message}`)
    }
  }

  async function fetchAdminActivity(userId) {
    setMessage('')
    try {
      const data = await apiFetch(`/admin/users/${userId}`, { token })
      setAdminActivity(data)
    } catch (err) {
      setMessage(`Failed to load user activity: ${err.message}`)
    }
  }

  if (!token) {
    return (
      <div className="app-shell">
        <div className="card login-card">
          <h1>Sign in</h1>
          <form onSubmit={handleLogin} className="stack gap-sm">
            <label>
              Login role
              <select value={loginRole} onChange={(e) => setLoginRole(e.target.value)}>
                <option value="analyst">Analyst</option>
                <option value="admin">Admin</option>
                <option value="viewer">Viewer</option>
              </select>
            </label>
            <label>
              Email
              <input
                type="email"
                value={loginForm.email}
                onChange={(e) => setLoginForm({ ...loginForm, email: e.target.value })}
                required
              />
            </label>
            <label>
              Password
              <input
                type="password"
                value={loginForm.password}
                onChange={(e) => setLoginForm({ ...loginForm, password: e.target.value })}
                required
              />
            </label>
            <button type="submit">Log in</button>
          </form>
          {message && <p className="hint">{message}</p>}
        </div>
      </div>
    )
  }

  return (
    <div className="app-shell">
      <header className="app-bar">
        <div>
          <h1>Financial Document Analyzer</h1>
          <p className="hint">Signed in as {user?.email}</p>
        </div>
        <div className="actions">
          <button className="secondary" onClick={loadDocuments} disabled={busy}>
            Refresh Docs
          </button>
          <button className="danger" onClick={handleLogout}>
            Log out
          </button>
        </div>
      </header>

      {message && <div className="banner">{message}</div>}

      <div className="dashboard-layout">
        <div className="main-column">
          <section className="card">
            <h2>1. Upload a document</h2>
            <input
              type="file"
              accept="application/pdf"
              onChange={(e) => handleUpload(e.target.files?.[0])}
              disabled={uploading}
            />
            <p className="hint">Uploads deduplicate by SHA-256 — reusing files is cheap.</p>
          </section>

          <section className="card">
            <h2>2. Your documents</h2>
            {documents.length === 0 ? (
              <p className="hint">No documents yet. Upload a PDF to get started.</p>
            ) : (
              <div className="doc-table-wrapper" role="region" aria-label="Uploaded documents">
                <table className="doc-table">
                  <thead>
                    <tr>
                      <th>Name</th>
                      <th>Size</th>
                      <th>Status</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {documents.map((doc) => (
                      <tr key={doc.id}>
                        <td>{doc.original_name}</td>
                        <td>{(doc.size_bytes / 1_000_000).toFixed(2)} MB</td>
                        <td>{doc.status}</td>
                        <td className="row-actions">
                          <button onClick={() => setSelectedDoc(doc)} className="secondary">
                            Select
                          </button>
                          <button onClick={() => enqueueAnalysis(doc)}>Queue Analysis</button>
                          <button onClick={() => runCrew(doc)} className="secondary">
                            Run Crew
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {selectedDoc && (
            <section className="card">
              <h2>3. Selected document</h2>
              <p>
                <strong>{selectedDoc.original_name}</strong> — {selectedDoc.id}
              </p>
              <div className="stack gap-sm">
                <label>
                  Crew query
                  <textarea
                    rows={3}
                    value={crewQuery}
                    onChange={(e) => setCrewQuery(e.target.value)}
                  />
                </label>
                <button onClick={() => runCrew(selectedDoc)}>Re-run Crew</button>
              </div>
            </section>
          )}

          {user?.role === 'admin' && (
            <div className="admin-grid">
              <div className="card">
                <h2>Admin overview</h2>
                {adminUsers.length === 0 ? (
                  <p className="hint">No users yet.</p>
                ) : (
                  <table className="admin-table">
                    <thead>
                      <tr>
                        <th>Email</th>
                        <th>Role</th>
                        <th>Docs</th>
                        <th>Analyses</th>
                        <th>Last activity</th>
                        <th></th>
                      </tr>
                    </thead>
                    <tbody>
                      {adminUsers.map((u) => (
                        <tr key={u.id}>
                          <td>{u.email}</td>
                          <td>{u.role}</td>
                          <td>{u.document_count}</td>
                          <td>{u.analysis_count}</td>
                          <td>{timeAgo(u.last_document_at || u.last_analysis_at)}</td>
                          <td>
                            <button className="secondary" onClick={() => fetchAdminActivity(u.id)}>
                              Inspect
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>

              <div className="card">
                <h2>User activity</h2>
                {!adminActivity ? (
                  <p className="hint">Select a user above to inspect their recent uploads and analyses.</p>
                ) : (
                  <div className="admin-activity">
                    <p>
                      <strong>{adminActivity.user.email}</strong> · {adminActivity.user.role}
                    </p>
                    <p className="hint">
                      Documents: {adminActivity.user.document_count} · Analyses: {adminActivity.user.analysis_count}
                    </p>
                    <div className="activity-columns">
                      <div>
                        <h4>Recent documents</h4>
                        {adminActivity.documents.length === 0 ? (
                          <p className="hint">None yet.</p>
                        ) : (
                          <ul className="activity-list">
                            {adminActivity.documents.map((doc) => (
                              <li key={doc.id}>
                                <span>{doc.original_name}</span>
                                <span className="hint">{timeAgo(doc.created_at)}</span>
                              </li>
                            ))}
                          </ul>
                        )}
                      </div>
                      <div>
                        <h4>Recent analyses</h4>
                        {adminActivity.analyses.length === 0 ? (
                          <p className="hint">None yet.</p>
                        ) : (
                          <ul className="activity-list">
                            {adminActivity.analyses.map((analysis) => (
                              <li key={analysis.id}>
                                <span>{analysis.kind}</span>
                                <span className={statusColor(analysis.status)}>{analysis.status}</span>
                              </li>
                            ))}
                          </ul>
                        )}
                      </div>
                    </div>
                  </div>
                )}
              </div>
            </div>
          )}

          <CrewResult result={crewResult} timeAgo={timeAgo} />
        </div>

        <aside className="status-column">
          <div
            className={`card status-card ${pinnedWidgets.tracker ? 'pinned' : ''}`}
            data-pin="tracker"
          >
            <div className="card-heading">
              <h2>Status tracker</h2>
              <button
                type="button"
                className={`pin-button ${pinnedWidgets.tracker ? 'active' : ''}`}
                onClick={() => togglePin('tracker')}
              >
                {pinnedWidgets.tracker ? 'Unpin' : 'Pin'}
              </button>
            </div>
            <div className="tracker-grid">
              <div className="tracker-pill warning">
                <span>Queued</span>
                <strong>{tracker.queued}</strong>
              </div>
              <div className="tracker-pill info">
                <span>Running</span>
                <strong>{tracker.running}</strong>
              </div>
              <div className="tracker-pill success">
                <span>Done</span>
                <strong>{tracker.done}</strong>
              </div>
              <div className="tracker-pill danger">
                <span>Failed</span>
                <strong>{tracker.failed}</strong>
              </div>
            </div>
            <p className="hint">Pending jobs auto-refresh every 5 seconds.</p>
          </div>

          <div
            className={`card status-card ${pinnedWidgets.analyses ? 'pinned' : ''}`}
            data-pin="analyses"
          >
            <div className="card-heading">
              <h2>Recent analyses</h2>
              <button
                type="button"
                className={`pin-button ${pinnedWidgets.analyses ? 'active' : ''}`}
                onClick={() => togglePin('analyses')}
              >
                {pinnedWidgets.analyses ? 'Unpin' : 'Pin'}
              </button>
            </div>
            {currentAnalyses.length === 0 ? (
              <p className="hint">Queue an analysis to see its status.</p>
            ) : (
              <ul className="analysis-list">
                {currentAnalyses.map((item) => (
                  <li key={item.id}>
                    <div className="analysis-body">
                      <div>
                        <p className="analysis-title">{item.kind}</p>
                        <p className="hint">
                          {timeAgo(item.created_at)}
                          {item.status === 'running' && ` • running ${formatDuration(item.created_at, null)}`}
                          {item.finished_at && ` • duration ${formatDuration(item.created_at, item.finished_at)}`}
                        </p>
                      </div>
                      <div className="analysis-progress">
                        <div className="progress-track">
                          <div
                            className={`progress-bar ${item.status}`}
                            style={{ width: `${statusProgress(item.status)}%` }}
                          />
                        </div>
                        <div className="analysis-actions">
                          <span className={statusColor(item.status)}>{item.status}</span>
                          <button className="secondary" onClick={() => refreshAnalysis(item)}>
                            Refresh
                          </button>
                        </div>
                      </div>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>

        </aside>
      </div>
    </div>
  )
}

export default App
