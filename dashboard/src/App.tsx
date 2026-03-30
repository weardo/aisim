import { useState, useEffect } from 'react'
import axios from 'axios'
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend,
  ResponsiveContainer
} from 'recharts'
import './App.css'

const API = '/api'

const COLORS = [
  '#1f77b4', '#d62728', '#2ca02c', '#ff7f0e', '#9467bd',
  '#8c564b', '#e377c2', '#7f7f7f', '#bcbd22', '#17becf',
  '#aec7e8', '#ffbb78', '#98df8a', '#ff9896', '#c5b0d5',
]

const PRESETS: Record<string, string[]> = {
  'G7': ['usa', 'uk', 'france', 'germany', 'italy', 'japan', 'canada'],
  'BRICS': ['brazil', 'russia', 'india', 'china', 'south_africa'],
  'Major Powers': ['usa', 'china', 'russia', 'germany', 'india', 'uk', 'japan'],
  'Conflict Zones': ['russia', 'ukraine', 'israel', 'iran_islamic_rep', 'turkey'],
  'Emerging': ['india', 'brazil', 'indonesia', 'mexico', 'nigeria', 'egypt'],
}

const METRIC_GROUPS: Record<string, string[]> = {
  'Economy': ['gdp', 'inflation', 'unemployment', 'trade_balance'],
  'Social': ['stability', 'unrest', 'public_trust'],
  'Military': ['military_strength', 'military_readiness'],
  'Finance': ['interest_rate', 'stock_market', 'exchange_rate'],
  'Technology': ['innovation', 'renewable_share', 'energy_price'],
  'Demographics': ['population'],
}

interface SimData {
  time: number[]
  series: Record<string, Record<string, number[]>>
  nations: string[]
  scenario: string
  ticks: number
}

interface Rule {
  id: number
  name: string
  effect_type: string
  source_component: string
  target_component: string
  enabled: boolean
  description: string
}

function App() {
  const [scenarios, setScenarios] = useState<string[]>([])
  const [selectedScenario, setSelectedScenario] = useState('sanctions_cascade')
  const [ticks, setTicks] = useState(365)
  const [allNations, setAllNations] = useState<string[]>([])
  const [selectedNations, setSelectedNations] = useState<string[]>(PRESETS['Major Powers'])
  const [preset, setPreset] = useState('Major Powers')
  const [simData, setSimData] = useState<SimData | null>(null)
  const [loading, setLoading] = useState(false)
  const [rules, setRules] = useState<Rule[]>([])
  const [activeTab, setActiveTab] = useState('simulation')
  const [error, setError] = useState('')

  useEffect(() => {
    axios.get(`${API}/scenarios`).then(r => setScenarios(r.data.scenarios)).catch(() => {})
    axios.get(`${API}/nations`).then(r => setAllNations(r.data.nations)).catch(() => {})
    axios.get(`${API}/rules`).then(r => setRules(r.data.rules || [])).catch(() => {})
  }, [])

  const runSimulation = async () => {
    setLoading(true)
    setError('')
    try {
      const r = await axios.get(`${API}/simulate/${selectedScenario}?ticks=${ticks}`)
      setSimData(r.data)
    } catch (e: any) {
      setError(e.message || 'Simulation failed')
    }
    setLoading(false)
  }

  const applyPreset = (name: string) => {
    setPreset(name)
    if (PRESETS[name]) {
      setSelectedNations(PRESETS[name].filter(n => allNations.includes(n)))
    }
  }

  const formatGDP = (v: number) => `$${(v / 1e12).toFixed(1)}T`
  const formatPct = (v: number) => `${(v * 100).toFixed(1)}%`
  const formatVal = (v: number, metric: string) => {
    if (metric === 'gdp' || metric === 'trade_balance') return formatGDP(v)
    if (metric === 'population') return `${(v / 1e6).toFixed(0)}M`
    if (['inflation', 'unemployment', 'interest_rate', 'renewable_share'].includes(metric)) return formatPct(v)
    return v.toFixed(3)
  }

  const buildChartData = (metric: string) => {
    if (!simData) return []
    return simData.time.map((t, i) => {
      const point: Record<string, number> = { day: t }
      for (const nation of selectedNations) {
        if (simData.series[nation]?.[metric]?.[i] !== undefined) {
          point[nation] = simData.series[nation][metric][i]
        }
      }
      return point
    })
  }

  return (
    <div className="app">
      <header>
        <h1>AISim — World Scenario Explorer</h1>
        <p className="subtitle">217 nations · 12 domains · 65 rules · 22 coefficients</p>
      </header>

      <nav>
        <button className={activeTab === 'simulation' ? 'active' : ''} onClick={() => setActiveTab('simulation')}>
          Simulation
        </button>
        <button className={activeTab === 'rules' ? 'active' : ''} onClick={() => setActiveTab('rules')}>
          Rules ({rules.length})
        </button>
      </nav>

      {activeTab === 'simulation' && (
        <>
          <div className="controls">
            <div className="control-group">
              <label>Scenario</label>
              <select value={selectedScenario} onChange={e => setSelectedScenario(e.target.value)}>
                {scenarios.map(s => <option key={s} value={s}>{s.replace(/_/g, ' ')}</option>)}
              </select>
            </div>

            <div className="control-group">
              <label>Duration: {ticks} days</label>
              <input type="range" min={30} max={1095} step={30} value={ticks}
                     onChange={e => setTicks(Number(e.target.value))} />
            </div>

            <div className="control-group">
              <label>Preset</label>
              <select value={preset} onChange={e => applyPreset(e.target.value)}>
                {Object.keys(PRESETS).map(p => <option key={p} value={p}>{p}</option>)}
              </select>
            </div>

            <button className="run-btn" onClick={runSimulation} disabled={loading}>
              {loading ? 'Running...' : 'Run Simulation'}
            </button>
          </div>

          {error && <div className="error">{error}</div>}

          {simData && (
            <div className="charts">
              {Object.entries(METRIC_GROUPS).map(([group, metrics]) => (
                <div key={group} className="chart-group">
                  <h2>{group}</h2>
                  <div className="chart-grid">
                    {metrics.map(metric => {
                      const data = buildChartData(metric)
                      if (data.length === 0) return null
                      return (
                        <div key={metric} className="chart-card">
                          <h3>{metric.replace(/_/g, ' ')}</h3>
                          <ResponsiveContainer width="100%" height={300}>
                            <LineChart data={data}>
                              <CartesianGrid strokeDasharray="3 3" stroke="#333" />
                              <XAxis dataKey="day" stroke="#888" />
                              <YAxis stroke="#888" tickFormatter={v => formatVal(v, metric)} />
                              <Tooltip
                                contentStyle={{ background: '#1a1a1a', border: '1px solid #333' }}
                                formatter={(v: unknown) => formatVal(Number(v ?? 0), metric)}
                              />
                              <Legend />
                              {selectedNations.map((nation, i) => (
                                <Line key={nation} type="monotone" dataKey={nation}
                                      stroke={COLORS[i % COLORS.length]} strokeWidth={2}
                                      dot={false} name={nation.toUpperCase()} />
                              ))}
                            </LineChart>
                          </ResponsiveContainer>
                        </div>
                      )
                    })}
                  </div>
                </div>
              ))}

              <div className="summary">
                <h2>Final State</h2>
                <table>
                  <thead>
                    <tr>
                      <th>Nation</th>
                      <th>GDP</th>
                      <th>Inflation</th>
                      <th>Stability</th>
                      <th>Unrest</th>
                      <th>Interest Rate</th>
                    </tr>
                  </thead>
                  <tbody>
                    {selectedNations.map(nation => {
                      const s = simData.series[nation]
                      if (!s) return null
                      const last = (arr: number[]) => arr?.[arr.length - 1]
                      return (
                        <tr key={nation}>
                          <td><strong>{nation.toUpperCase()}</strong></td>
                          <td>{formatGDP(last(s.gdp) || 0)}</td>
                          <td>{formatPct(last(s.inflation) || 0)}</td>
                          <td>{(last(s.stability) || 0).toFixed(2)}</td>
                          <td>{(last(s.unrest) || 0).toFixed(2)}</td>
                          <td>{formatPct(last(s.interest_rate) || 0)}</td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </>
      )}

      {activeTab === 'rules' && (
        <div className="rules-tab">
          <h2>Database Rules</h2>
          <table>
            <thead>
              <tr>
                <th>Name</th>
                <th>Type</th>
                <th>Source → Target</th>
                <th>Enabled</th>
                <th>Description</th>
              </tr>
            </thead>
            <tbody>
              {rules.map(rule => (
                <tr key={rule.id} className={rule.enabled ? '' : 'disabled'}>
                  <td>{rule.name}</td>
                  <td><code>{rule.effect_type}</code></td>
                  <td>{rule.source_component} → {rule.target_component}</td>
                  <td>{rule.enabled ? '✓' : '✗'}</td>
                  <td>{rule.description}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

export default App
