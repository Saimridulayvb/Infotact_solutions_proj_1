import { useEffect, useState, useCallback } from 'react'
import axios from 'axios'
import {
  ReactFlow, Background, Controls, MiniMap, Handle, Position,
  useNodesState, useEdgesState, ReactFlowProvider,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import './App.css'
import {
  LayoutDashboard, Network, Activity, ShieldAlert, RefreshCw,
  Search, Bell, Settings, X, AlertTriangle, Database, ArrowRight,
} from 'lucide-react'

const API_URL = 'http://127.0.0.1:8000'

function SupplyNode({ data }) {
  const isProvider = data.category === 'Provider'
  return <div className={`custom-node ${isProvider ? 'provider-node' : 'input-node'}`}>
    <Handle type="target" position={Position.Left}/>
    <div className="node-category">{data.category}</div><strong>{data.label}</strong>
    <Handle type="source" position={Position.Right}/>
  </div>
}
const nodeTypes = { supplyNode: SupplyNode }

function SupplyChainExplorer() {
  const [nodes, setNodes, onNodesChange] = useNodesState([])
  const [edges, setEdges, onEdgesChange] = useEdgesState([])
  const [selectedNode, setSelectedNode] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [limit, setLimit] = useState(100)

  const loadGraph = useCallback(async () => {
    try {
      setLoading(true); setError('')
      const { data } = await axios.get(`${API_URL}/neo4j/graph`, { params: { limit } })
      const formattedNodes = (data.nodes || []).map((node, index) => {
        const category = (node.labels || []).find(label =>
          ['Provider', 'SupplyChainInput', 'Stage'].includes(label)
        ) || node.labels?.[0] || 'Node'
        const p = node.properties || {}
        const label = p.provider_name || p.input_name || p.stage_name || p.name ||
          p.provider_id || p.input_id || node.id
        const angle = index * 2.39996, radius = 90 + Math.sqrt(index) * 95
        return { id: String(node.id), type: 'supplyNode',
          position: { x: 500 + Math.cos(angle) * radius, y: 350 + Math.sin(angle) * radius },
          data: { label: String(label), category, properties: p, labels: node.labels || [] } }
      })
      const formattedEdges = (data.edges || []).map(edge => ({
        id: String(edge.id), source: String(edge.source), target: String(edge.target),
        label: edge.type, animated: true, style: { stroke: '#06b6d4', strokeWidth: 1.5 },
        labelStyle: { fill: '#94a3b8', fontSize: 10 },
      }))
      setNodes(formattedNodes); setEdges(formattedEdges)
    } catch (err) {
      console.error(err)
      setError(err.response?.data?.detail || 'Unable to load graph. Check FastAPI and Neo4j.')
    } finally { setLoading(false) }
  }, [limit, setNodes, setEdges])

  useEffect(() => { loadGraph() }, [loadGraph])
  return <div className="explorer-container">
    <div className="explorer-toolbar">
      <div><h2>Supply Chain Network</h2><p>Live Neo4j dependency visualization</p></div>
      <div className="toolbar-actions">
        <select value={limit} onChange={e => setLimit(Number(e.target.value))}>
          <option value={100}>100 relationships</option><option value={250}>250 relationships</option><option value={500}>500 relationships</option>
        </select>
        <button onClick={loadGraph}><RefreshCw size={16}/> Refresh</button>
      </div>
    </div>
    {loading && <div className="graph-message">Loading supply chain graph...</div>}
    {error && <div className="graph-message error-message">{error}</div>}
    {!loading && !error && <div className="graph-workspace">
      <div className="graph-canvas"><ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes}
        onNodesChange={onNodesChange} onEdgesChange={onEdgesChange}
        onNodeClick={(_, node) => setSelectedNode(node.data)} fitView fitViewOptions={{ padding: 0.2 }}>
        <Background color="#263449" gap={25}/><Controls/>
        <MiniMap nodeColor={node => node.data.category === 'Provider' ? '#06b6d4' : '#a78bfa'}/>
      </ReactFlow></div>
      {selectedNode && <div className="node-details">
        <button className="close-details" onClick={() => setSelectedNode(null)}><X size={18}/></button>
        <h3>Node Details</h3><p className="detail-category">{selectedNode.category}</p>
        <h4>{selectedNode.label}</h4><h5>Properties</h5>
        {Object.entries(selectedNode.properties || {}).map(([key,value]) =>
          <div className="property-row" key={key}><span>{key}</span><strong>{String(value)}</strong></div>)}
      </div>}
    </div>}
    <p className="graph-count">Displaying {nodes.length} nodes and {edges.length} relationships from the selected graph sample.</p>
  </div>
}

function RecordsTable({ title, rows }) {
  if (!Array.isArray(rows) || !rows.length) return null
  const columns = Object.keys(rows[0])
  return <section className="panel result-panel">
    <h3>{title}<span className="muted-count">{rows.length} records</span></h3>
    <div className="table-scroll"><table className="result-table">
      <thead><tr>{columns.map(c => <th key={c}>{c.replaceAll('_',' ')}</th>)}</tr></thead>
      <tbody>{rows.slice(0,30).map((row,i) => <tr key={i}>{columns.map(c =>
        <td key={c}>{row[c] == null ? '—' : typeof row[c] === 'object' ? JSON.stringify(row[c]) : String(row[c])}</td>)}</tr>)}</tbody>
    </table></div>
    {rows.length > 30 && <p className="muted-note">Showing first 30 of {rows.length} records.</p>}
  </section>
}

function AnalysisWorkspace({ mode }) {
  const [scenarioType, setScenarioType] = useState('INPUT')
  const [scenarioId, setScenarioId] = useState('')
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const riskMode = mode === 'Supplier Risk'

  const runAnalysis = async e => {
    e.preventDefault()
    if (!scenarioId.trim()) { setError('Enter an Input ID or Provider ID first.'); return }
    try {
      setBusy(true); setError(''); setResult(null)
      const { data } = await axios.post(`${API_URL}/analyze/disruption`, {
        scenario_type: scenarioType, scenario_id: scenarioId.trim().toUpperCase(),
      })
      setResult(data)
    } catch (err) {
      setError(err.response?.data?.detail || 'Analysis failed. Check the ID and backend connection.')
    } finally { setBusy(false) }
  }
  const a = result?.analysis || {}
  const sections = riskMode ? [
    ['Supplier Risk Summary', a.summary], ['Supplier Concentration', a.supplier_concentration],
    ['Exposed Providers', a.affected_providers], ['Data Coverage', a.data_coverage],
  ] : [
    ['Impact Summary', a.summary], ['Affected Inputs', a.affected_inputs],
    ['Affected Providers', a.affected_providers], ['Affected Manufacturing Stages', a.affected_stages],
    ['Supplier Concentration', a.supplier_concentration],
  ]

  return <div className="analysis-page">
    <section className="welcome-panel analysis-intro">
      <div className="intro-icon">{riskMode ? <ShieldAlert/> : <Activity/>}</div>
      <div><h3>{riskMode ? 'Supplier Risk Assessment' : 'Disruption Impact Simulator'}</h3>
        <p>{riskMode ? 'Review supplier dependency, concentration and data coverage using the project analysis pipeline.'
          : 'Select a supply-chain input or provider to trace downstream dependencies and estimate the ripple effect.'}</p></div>
    </section>
    <form className="panel analysis-form" onSubmit={runAnalysis}>
      <h3>{riskMode ? 'Run supplier risk analysis' : 'Create disruption scenario'}</h3>
      <p className="muted-note">Use an ID from your dataset. Example Input ID: N8. Example Provider ID: P58.</p>
      <div className="form-grid">
        <label>Scenario type<select value={scenarioType} onChange={e => setScenarioType(e.target.value)}>
          <option value="INPUT">Supply Chain Input</option><option value="PROVIDER">Provider / Supplier</option>
        </select></label>
        <label>{scenarioType === 'INPUT' ? 'Input ID' : 'Provider ID'}
          <input value={scenarioId} onChange={e => setScenarioId(e.target.value)}
            placeholder={scenarioType === 'INPUT' ? 'e.g. N8' : 'e.g. P58'}/></label>
        <button type="submit" disabled={busy}>{busy ? 'Analysing...' : 'Run Analysis'} <ArrowRight size={16}/></button>
      </div>
      {error && <p className="inline-error"><AlertTriangle size={16}/>{error}</p>}
    </form>
    {result && <div className="analysis-results">
      <div className="result-heading"><div><span className="status-dot"/> Analysis completed</div>
        <small>{result.scenario?.scenario_name || result.scenario?.scenario_id || scenarioId}</small></div>
      {sections.map(([title,rows]) => <RecordsTable key={title} title={title} rows={rows}/>)}
      {!sections.some(([,rows]) => Array.isArray(rows) && rows.length) &&
        <div className="panel">The API returned successfully, but no report rows were available for this scenario.</div>}
    </div>}
  </div>
}

function App() {
  const [activePage, setActivePage] = useState('Overview')
  const [stats, setStats] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const menuItems = [
    { name: 'Overview', icon: LayoutDashboard }, { name: 'Supply Chain Explorer', icon: Network },
    { name: 'Disruption Simulator', icon: Activity }, { name: 'Supplier Risk', icon: ShieldAlert },
  ]
  const fetchStatistics = useCallback(async () => {
    try {
      setLoading(true); setError('')
      const { data } = await axios.get(`${API_URL}/neo4j/summary`)
      setStats(data)
    } catch (err) {
      console.error(err); setError('Unable to connect to AtmoGraph API. Make sure the backend is running.')
    } finally { setLoading(false) }
  }, [])
  useEffect(() => { fetchStatistics() }, [fetchStatistics])
  const cards = stats ? [
    { label: 'Total Nodes', value: stats.total_nodes },
    { label: 'Relationships', value: stats.total_relationships },
    { label: 'Providers', value: stats.node_counts?.Provider ?? 0 },
    { label: 'Supply Chain Stages', value: stats.node_counts?.Stage ?? 0 },
  ] : []

  return <div className="app-layout">
    <style>{`
      .analysis-page{display:grid;gap:20px;padding-bottom:30px}
      .analysis-intro{display:flex;align-items:center;gap:18px}
      .intro-icon{width:48px;height:48px;flex:none;border-radius:14px;background:#12364a;color:#22d3ee;display:grid;place-items:center}
      .intro-icon svg{width:25px;height:25px}
      .analysis-form{padding:22px}.analysis-form h3{margin:0 0 8px}
      .muted-note{color:#94a3b8;font-size:13px;margin:6px 0 16px}
      .form-grid{display:grid;grid-template-columns:1fr 1.5fr auto;gap:14px;align-items:end}
      .form-grid label{display:grid;gap:8px;color:#cbd5e1;font-size:13px}
      .form-grid input,.form-grid select,.toolbar-actions select{background:#0b1727;border:1px solid #334155;border-radius:8px;color:#e2e8f0;padding:12px;min-width:0}
      .form-grid button{display:flex;gap:8px;align-items:center;justify-content:center;background:#0891b2;color:white;border:0;border-radius:8px;padding:12px 18px;font-weight:600;cursor:pointer}
      .form-grid button:disabled{opacity:.6;cursor:wait}
      .inline-error{display:flex;align-items:center;gap:8px;color:#fca5a5;margin:14px 0 0}
      .analysis-results{display:grid;gap:14px}.result-heading{display:flex;justify-content:space-between;align-items:center;color:#cbd5e1;padding:0 4px}
      .result-heading>div{display:flex;align-items:center;gap:9px}.status-dot{width:8px;height:8px;border-radius:50%;background:#34d399;display:inline-block}
      .result-heading small,.muted-count{color:#94a3b8}.result-panel{padding:18px;min-width:0}
      .result-panel h3{display:flex;justify-content:space-between;gap:12px;margin:0 0 14px;text-transform:capitalize}
      .muted-count{font-size:12px;font-weight:400}.table-scroll{overflow:auto;max-height:330px}
      .result-table{border-collapse:collapse;width:100%;font-size:12px;text-align:left}
      .result-table th,.result-table td{padding:10px 12px;border-bottom:1px solid #263449;white-space:nowrap;max-width:280px}
      .result-table th{color:#67e8f9;text-transform:capitalize;position:sticky;top:0;background:#142235}
      .result-table td{color:#cbd5e1}
      @media(max-width:750px){.form-grid{grid-template-columns:1fr}.analysis-intro{align-items:flex-start}}
    `}</style>
    <aside className="sidebar">
      <h1 className="brand">ATMOGRAPH</h1><p className="brand-subtitle">SUPPLY CHAIN INTELLIGENCE</p>
      <p className="menu-heading">WORKSPACE</p>
      <nav>{menuItems.map(item => { const Icon = item.icon; return <button key={item.name}
        onClick={() => setActivePage(item.name)} className={activePage === item.name ? 'nav-item active' : 'nav-item'}>
        <Icon size={18}/>{item.name}</button> })}</nav>
      <div style={{marginTop:'auto',padding:'18px 12px',color:'#64748b',fontSize:11}}><Database size={15}/> &nbsp; SEMICONDUCTOR GRAPH</div>
    </aside>
    <main className="main-content">
      <header className="topbar"><div><p className="breadcrumb">Workspace / Dashboard</p><h2>{activePage}</h2></div>
        <div className="topbar-icons"><Search/><Bell/><Settings/><button onClick={fetchStatistics} title="Refresh statistics"><RefreshCw/></button></div>
      </header>
      {activePage === 'Supply Chain Explorer' ? <ReactFlowProvider><SupplyChainExplorer/></ReactFlowProvider>
        : activePage === 'Disruption Simulator' || activePage === 'Supplier Risk' ? <AnalysisWorkspace mode={activePage}/>
        : <>
          {loading && <p className="loading-text">Loading live database statistics...</p>}
          {error && <div className="error-message">{error}<button onClick={fetchStatistics}>Retry</button></div>}
          {!loading && !error && stats && <>
            <section className="stats-grid">{cards.map(stat => <div className="stat-card" key={stat.label}>
              <p>{stat.label}</p><h3>{Number(stat.value).toLocaleString()}</h3></div>)}</section>
            <section className="distribution-grid">
              <div className="panel"><h3>Node Distribution</h3>{Object.entries(stats.node_counts || {}).map(([name,count]) =>
                <div className="data-row" key={name}><span>{name}</span><strong>{count.toLocaleString()}</strong></div>)}</div>
              <div className="panel"><h3>Relationship Distribution</h3>{Object.entries(stats.relationship_counts || {}).map(([name,count]) =>
                <div className="data-row" key={name}><span>{name}</span><strong>{count.toLocaleString()}</strong></div>)}</div>
            </section>
            <section className="welcome-panel"><h3>Welcome to AtmoGraph</h3>
              <p>Monitor semiconductor supply-chain dependencies, simulate disruptions, and understand their ripple effects across the network.</p>
              <small>Connected to Neo4j · {stats.database}</small></section>
          </>}
        </>}
    </main>
  </div>
}
export default App
