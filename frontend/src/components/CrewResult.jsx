const headingRegex = /^([A-Za-z0-9 ,/&().'-]{3,80}):\s*(.*)$/

const cleanFormatting = (text = '') =>
  text.replace(/\*\*/g, '').replace(/[_`]/g, '').replace(/\s+/g, ' ').trim()

const splitInlineBullets = (text) => {
  const normalized = text.replace(/\u2022/g, '*').replace(/ - /g, ' * ')
  return normalized
    .split(/\*\s+/)
    .map((item) => cleanFormatting(item))
    .filter(Boolean)
}

const parseCrewNarrative = (text) => {
  if (!text) return []
  const lines = text.replace(/\r/g, '\n').split(/\n+/)
  const sections = []
  let current = { title: 'Executive summary', paragraphs: [], bullets: [] }

  const commit = () => {
    if (current && (current.paragraphs.length || current.bullets.length)) {
      sections.push(current)
    }
  }

  const pushContent = (segment) => {
    if (!segment) return
    if (/^(\*|-|•)\s+/.test(segment)) {
      current.bullets.push(cleanFormatting(segment.replace(/^(\*|-|•)\s+/, '')))
      return
    }
    if (segment.includes('*')) {
      const items = splitInlineBullets(segment)
      if (items.length) {
        current.bullets.push(...items)
        return
      }
    }
    current.paragraphs.push(cleanFormatting(segment))
  }

  for (const rawLine of lines) {
    const line = rawLine.trim()
    if (!line) continue
    const match = headingRegex.exec(line)
    if (match) {
      commit()
      current = { title: match[1], paragraphs: [], bullets: [] }
      pushContent(match[2])
      continue
    }
    pushContent(line)
  }

  commit()
  return sections
}

const percent = (value) => `${Math.round((value ?? 0) * 100)}%`

const formatLabel = (label) =>
  label
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase())

function CrewResult({ result, timeAgo }) {
  if (!result) {
    return (
      <section className="card crew-card">
        <p className="hint">Run the crew against a selected document to see output.</p>
      </section>
    )
  }

  const summary = result.structured_summary || {}
  const narrativeSections = parseCrewNarrative(result.crew_output)
  const keyPoints = summary.key_points || []
  const metricsEntries = Object.entries(summary.key_metrics || {})
  const risks = summary.risks || []
  const caveats = summary.caveats || []
  const rawFallback = summary.raw_summary

  return (
    <section className="card crew-card">
      <div className="crew-meta-row">
        <div className="chip-row">
          <span className="crew-chip">{formatLabel(result.strategy || 'crew')}</span>
          {result.file_processed && <span className="chip subtle">{result.file_processed}</span>}
        </div>
        <div className="hint">
          {result.started_at ? `Started ${timeAgo(result.started_at)}` : 'Timestamp unavailable'}
        </div>
      </div>

      <div className="crew-result-shell">
        <div className="crew-panel narrative">
          <h3>Executive summary</h3>
          {narrativeSections.length === 0 && rawFallback && <p>{rawFallback}</p>}
          {narrativeSections.length === 0 && !rawFallback && (
            <p className="hint">Crew output was empty.</p>
          )}
          {narrativeSections.map((section) => (
            <div key={section.title} className="narrative-section">
              {section.title && section.title.toLowerCase() !== 'executive summary' && (
                <h4>{section.title}</h4>
              )}
              {section.paragraphs.map((para, idx) => (
                <p key={idx}>{para}</p>
              ))}
              {section.bullets.length > 0 && (
                <ul className="summary-list bullet">
                  {section.bullets.map((item, idx) => (
                    <li key={idx}>{item}</li>
                  ))}
                </ul>
              )}
            </div>
          ))}
        </div>

        <div className="crew-panel metrics">
          <h3>Key metrics</h3>
          {metricsEntries.length === 0 ? (
            <p className="hint">No metrics extracted.</p>
          ) : (
            <div className="metrics-grid">
              {metricsEntries.map(([label, value]) => (
                <div key={label} className="metric-card">
                  <span className="hint">{label}</span>
                  <strong>{value}</strong>
                </div>
              ))}
            </div>
          )}

          {keyPoints.length > 0 && (
            <>
              <h4>Key takeaways</h4>
              <ul className="summary-list bullet">
                {keyPoints.map((point, idx) => (
                  <li key={idx}>{point}</li>
                ))}
              </ul>
            </>
          )}
        </div>
      </div>

      <div className="crew-result-grid">
        <div className="crew-panel">
          <h3>Risks</h3>
          {risks.length === 0 ? (
            <p className="hint">No material risks captured.</p>
          ) : (
            <ul className="risk-list">
              {risks.map((risk, idx) => (
                <li key={idx} className="risk-card">
                  <p>{risk.item}</p>
                  {risk.evidence && <p className="hint">{risk.evidence}</p>}
                  <span className="chip subtle">{percent(risk.confidence)} confidence</span>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="crew-panel">
          <h3>Caveats & gaps</h3>
          {caveats.length === 0 && !rawFallback ? (
            <p className="hint">No gaps were noted.</p>
          ) : (
            <ul className="summary-list bullet">
              {caveats.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
              {!caveats.length && rawFallback && <li>{rawFallback}</li>}
            </ul>
          )}
        </div>
      </div>

      {result.crew_output && (
        <details className="crew-raw">
          <summary>Raw crew output</summary>
          <pre>{result.crew_output}</pre>
        </details>
      )}
    </section>
  )
}

export default CrewResult
