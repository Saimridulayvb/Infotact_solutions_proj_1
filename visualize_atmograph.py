
import json
import math
import pickle
from pathlib import Path

import networkx as nx
import plotly.graph_objects as go


# =========================================================
# CONFIGURATION
# =========================================================

BASE_DIR = Path(__file__).resolve().parent

GRAPH_PATH = BASE_DIR / "data" / "processed" / "atmograph_network.pkl"
OUTPUT_PATH = BASE_DIR / "data" / "processed" / "atmograph_visualization.html"

COLORS = {
    "Provider": "#3B82F6",
    "SupplyChainInput": "#10B981",
    "Stage": "#F59E0B"
}

TRACE_TYPES = [
    "Provider",
    "SupplyChainInput",
    "Stage"
]


# =========================================================
# 1. LOAD NETWORKX GRAPH
# =========================================================

def load_graph():

    if not GRAPH_PATH.exists():
        raise FileNotFoundError(
            f"NetworkX graph not found: {GRAPH_PATH}"
        )

    with open(GRAPH_PATH, "rb") as file:
        graph = pickle.load(file)

    print("Graph loaded successfully.")
    print("Nodes:", graph.number_of_nodes())
    print("Relationships:", graph.number_of_edges())

    return graph


# =========================================================
# 2. GENERATE GRAPH POSITIONS
# =========================================================

def generate_positions(graph):

    print("\nGenerating graph layout...")

    positions = {}

    components = list(
        nx.weakly_connected_components(graph)
    )

    components.sort(key=len, reverse=True)

    for index, component in enumerate(components):

        subgraph = graph.subgraph(component).copy()

        if len(component) == 1:

            node = next(iter(component))

            angle = index * 2.399963
            radius = 4 + (index % 10)

            positions[node] = (
                radius * math.cos(angle),
                radius * math.sin(angle)
            )

            continue

        local_positions = nx.spring_layout(
            subgraph,
            seed=42,
            k=0.55,
            iterations=100,
            weight=None
        )

        if index == 0:
            offset_x = 0
            offset_y = 0
        else:
            angle = index * 2.399963
            radius = 4 + (index // 8) * 2

            offset_x = radius * math.cos(angle)
            offset_y = radius * math.sin(angle)

        for node, (x, y) in local_positions.items():

            positions[node] = (
                float(x) + offset_x,
                float(y) + offset_y
            )

    print("Graph layout generated.")
    print("Connected components:", len(components))

    return positions


# =========================================================
# 3. PREPARE NODE DATA
# =========================================================

def prepare_node_data(graph, positions):

    nodes = []

    for node, data in graph.nodes(data=True):

        node_type = data.get("node_type", "Unknown")

        if node_type == "Provider":

            label = (
                data.get("provider_name")
                or data.get("provider_id")
                or node
            )

        elif node_type == "SupplyChainInput":

            label = (
                data.get("input_name")
                or data.get("input_id")
                or node
            )

        else:

            label = (
                data.get("stage_name")
                or data.get("stage_id")
                or node
            )

        details = {}

        for key, value in data.items():

            if hasattr(value, "item"):
                value = value.item()

            if value is not None:
                details[str(key)] = value

        x, y = positions[node]

        nodes.append({
            "id": node,
            "label": str(label),
            "type": node_type,
            "x": x,
            "y": y,
            "degree": graph.degree(node),
            "details": details
        })

    return nodes


# =========================================================
# 4. PREPARE RELATIONSHIP DATA
# =========================================================

def prepare_edge_data(graph):

    edges = []

    for source, target, key, data in graph.edges(
        keys=True,
        data=True
    ):

        properties = {}

        for property_name, value in data.items():

            if hasattr(value, "item"):
                value = value.item()

            if value is not None:
                properties[str(property_name)] = value

        edges.append({
            "source": source,
            "target": target,
            "type": data.get("relationship_type", "UNKNOWN"),
            "properties": properties
        })

    return edges


# =========================================================
# 5. CREATE INITIAL PLOTLY FIGURE
# =========================================================

def create_figure(nodes, edges):

    node_map = {
        node["id"]: node
        for node in nodes
    }

    edge_x = []
    edge_y = []

    for edge in edges:

        source = node_map[edge["source"]]
        target = node_map[edge["target"]]

        edge_x.extend([
            source["x"],
            target["x"],
            None
        ])

        edge_y.extend([
            source["y"],
            target["y"],
            None
        ])

    edge_trace = go.Scatter(
        x=edge_x,
        y=edge_y,
        mode="lines",
        line=dict(
            width=0.7,
            color="rgba(148,163,184,0.30)"
        ),
        hoverinfo="skip",
        name="Relationships"
    )

    traces = [edge_trace]

    for node_type in TRACE_TYPES:

        selected = [
            node for node in nodes
            if node["type"] == node_type
        ]

        trace = go.Scatter(
            x=[node["x"] for node in selected],
            y=[node["y"] for node in selected],
            mode="markers",
            name=node_type,
            customdata=[
                node["id"] for node in selected
            ],
            text=[
                node["label"] for node in selected
            ],
            marker=dict(
                size=[
                    max(
                        12,
                        min(10 + node["degree"] * 0.7, 24)
                    )
                    for node in selected
                ],
                color=COLORS[node_type],
                opacity=1,
                line=dict(
                    width=1.5,
                    color="#FFFFFF"
                )
            ),
            hovertemplate=(
                "<b>%{text}</b>"
                "<br>ID: %{customdata}"
                "<extra></extra>"
            )
        )

        traces.append(trace)

    figure = go.Figure(data=traces)

    figure.update_layout(
        template="plotly_dark",
        paper_bgcolor="#0B1120",
        plot_bgcolor="#0B1120",
        height=720,
        margin=dict(
            l=20,
            r=20,
            t=35,
            b=20
        ),
        hovermode="closest",
        showlegend=True,
        legend=dict(
            orientation="h",
            y=1.04,
            x=0.5,
            xanchor="center"
        ),
        xaxis=dict(
            showgrid=False,
            zeroline=False,
            showticklabels=False
        ),
        yaxis=dict(
            showgrid=False,
            zeroline=False,
            showticklabels=False
        )
    )

    return figure


# =========================================================
# 6. CREATE HTML DASHBOARD
# =========================================================

def create_dashboard(nodes, edges, figure):

    node_json = json.dumps(
        nodes,
        ensure_ascii=False
    )

    edge_json = json.dumps(
        edges,
        ensure_ascii=False
    )

    figure_html = figure.to_html(
        full_html=False,
        include_plotlyjs=True,
        div_id="networkGraph",
        config={
            "responsive": True,
            "displaylogo": False,
            "scrollZoom": True
        }
    )

    provider_count = sum(
        node["type"] == "Provider"
        for node in nodes
    )

    input_count = sum(
        node["type"] == "SupplyChainInput"
        for node in nodes
    )

    html = r"""
<!DOCTYPE html>
<html>
<head>

<meta charset="UTF-8">
<title>AtmoGraph Explorer</title>

<style>

* {
    box-sizing: border-box;
}

body {
    margin: 0;
    font-family: Arial, sans-serif;
    background: #080D19;
    color: #E5E7EB;
}

header {
    padding: 20px 28px;
    background: #111827;
    border-bottom: 1px solid #263247;
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 12px;
}

header h1 {
    margin: 0;
    font-size: 24px;
}

header p {
    color: #94A3B8;
    margin: 6px 0 0;
    font-size: 13px;
}

.stats {
    display: grid;
    grid-template-columns: repeat(4, minmax(120px, 1fr));
    gap: 14px;
    padding: 20px 28px;
}

.stat {
    background: #111827;
    border: 1px solid #263247;
    border-radius: 10px;
    padding: 16px;
}

.stat span {
    color: #94A3B8;
    font-size: 13px;
}

.stat h2 {
    margin: 8px 0 0;
    font-size: 25px;
}

.layout {
    display: grid;
    grid-template-columns: 250px minmax(0, 1fr) 270px;
    gap: 15px;
    padding: 0 20px 20px;
    align-items: start;
}

.panel {
    background: #111827;
    border: 1px solid #263247;
    border-radius: 10px;
    padding: 17px;
}

.panel h3 {
    margin-top: 0;
    font-size: 16px;
}

label {
    display: block;
    color: #CBD5E1;
    font-size: 13px;
    margin: 16px 0 7px;
}

input, select {
    width: 100%;
    padding: 11px;
    background: #0B1120;
    color: white;
    border: 1px solid #374151;
    border-radius: 7px;
    outline: none;
}

button {
    width: 100%;
    padding: 11px;
    border: none;
    border-radius: 7px;
    background: #2563EB;
    color: white;
    cursor: pointer;
    margin-top: 12px;
    font-weight: bold;
}

button:hover {
    background: #1D4ED8;
}

button.secondary {
    background: #334155;
}

button.secondary:hover {
    background: #475569;
}

.graph-panel {
    background: #111827;
    border: 1px solid #263247;
    border-radius: 10px;
    overflow: hidden;
    min-width: 0;
}

.graph-heading {
    padding: 15px 18px;
    border-bottom: 1px solid #263247;
}

.graph-heading h3 {
    margin: 0;
}

.graph-heading p {
    color: #94A3B8;
    font-size: 12px;
    margin-bottom: 0;
}

#networkGraph {
    width: 100%;
    min-height: 650px;
}

.info-value {
    color: #94A3B8;
    font-size: 13px;
    overflow-wrap: anywhere;
    margin-bottom: 12px;
}

.info-value strong {
    display: block;
    color: #E5E7EB;
    margin-bottom: 4px;
}

.connection-item {
    padding: 9px;
    margin: 7px 0;
    border-radius: 7px;
    background: #0B1120;
    font-size: 12px;
    overflow-wrap: anywhere;
    cursor: pointer;
}

.connection-item:hover {
    background: #25334A;
}

.status {
    color: #94A3B8;
    font-size: 12px;
    margin-top: 12px;
}

@media(max-width: 1050px) {
    .layout {
        grid-template-columns: 220px minmax(0, 1fr);
    }

    .details-panel {
        grid-column: 1 / -1;
    }
}

@media(max-width: 700px) {
    .layout {
        grid-template-columns: 1fr;
        padding: 10px;
    }

    .stats {
        grid-template-columns: repeat(2, 1fr);
        padding: 12px;
    }
}

</style>
</head>

<body>

<header>
    <div>
        <h1>AtmoGraph</h1>
        <p>Semiconductor Supply Chain Explorer</p>
    </div>

    <div class="status">
        NetworkX Graph | Interactive Explorer
    </div>
</header>


<section class="stats">

    <div class="stat">
        <span>Total Nodes</span>
        <h2>TOTAL_NODES</h2>
    </div>

    <div class="stat">
        <span>Relationships</span>
        <h2>TOTAL_EDGES</h2>
    </div>

    <div class="stat">
        <span>Providers</span>
        <h2>PROVIDER_COUNT</h2>
    </div>

    <div class="stat">
        <span>Supply Chain Inputs</span>
        <h2>INPUT_COUNT</h2>
    </div>

</section>


<main class="layout">

    <aside class="panel">

        <h3>Explore Network</h3>

        <label for="searchNode">Search provider or input</label>

        <input
            id="searchNode"
            list="nodeSuggestions"
            placeholder="Type a name or ID..."
            autocomplete="off"
        >

        <datalist id="nodeSuggestions"></datalist>

        <button onclick="searchNode()">Search</button>

        <label for="nodeFilter">Node category</label>

        <select id="nodeFilter">
            <option value="All">All categories</option>
            <option value="Provider">Providers</option>
            <option value="SupplyChainInput">Supply Chain Inputs</option>
            <option value="Stage">Stages</option>
        </select>

        <button onclick="applyFilter()">Apply filter</button>

        <button class="secondary" onclick="showOverview()">
            Reset overview
        </button>

        <p class="status" id="viewStatus">
            Showing complete network.
        </p>

    </aside>


    <section class="graph-panel">

        <div class="graph-heading">
            <h3>Supply Chain Network</h3>

            <p>
                Click any node to explore its direct connections.
                Use the mouse wheel to zoom.
            </p>
        </div>

        GRAPH_PLACEHOLDER

    </section>


    <aside class="panel details-panel">

        <h3>Node Details</h3>

        <div id="nodeDetails" class="info-value">
            <strong>No node selected</strong>
            Click a node in the graph to inspect its properties.
        </div>

        <h3>Connected Nodes</h3>

        <div id="connections" class="info-value">
            Select a node to view its connections.
        </div>

    </aside>

</main>


<script>

const nodes = NODE_DATA;
const edges = EDGE_DATA;

const plot = document.getElementById("networkGraph");

const nodeMap = new Map(
    nodes.map(node => [node.id, node])
);

const searchInput = document.getElementById("searchNode");

const nodeSuggestions = document.getElementById("nodeSuggestions");

const nodeDetails = document.getElementById("nodeDetails");

const connectionsPanel = document.getElementById("connections");

const viewStatus = document.getElementById("viewStatus");

const colors = {
    Provider: "#3B82F6",
    SupplyChainInput: "#10B981",
    Stage: "#F59E0B"
};

// IMPORTANT: This declaration fixes the previous error.
const TRACE_TYPES = [
    "Provider",
    "SupplyChainInput",
    "Stage"
];

let selectedNodeId = null;


// =====================================================
// SEARCH SUGGESTIONS
// =====================================================

nodes.forEach(node => {

    const option = document.createElement("option");

    option.value = node.label + " (" + node.id + ")";

    nodeSuggestions.appendChild(option);

});


// =====================================================
// FIND NODE
// =====================================================

function findNode(query) {

    const value = query.trim().toLowerCase();

    if (!value) return null;

    return nodes.find(node =>
        node.id.toLowerCase() === value ||
        node.label.toLowerCase() === value ||
        (node.label + " (" + node.id + ")").toLowerCase() === value
    ) || nodes.find(node =>
        node.label.toLowerCase().includes(value) ||
        node.id.toLowerCase().includes(value)
    );

}


// =====================================================
// BUILD EDGE TRACE
// =====================================================

function buildEdgeTrace(visibleEdges) {

    const edgeX = [];
    const edgeY = [];

    visibleEdges.forEach(edge => {

        const source = nodeMap.get(edge.source);
        const target = nodeMap.get(edge.target);

        if (!source || !target) return;

        edgeX.push(source.x, target.x, null);
        edgeY.push(source.y, target.y, null);

    });

    return {
        type: "scatter",
        mode: "lines",
        x: edgeX,
        y: edgeY,
        line: {
            width: 1,
            color: "rgba(148,163,184,0.45)"
        },
        hoverinfo: "skip",
        name: "Relationships"
    };

}


// =====================================================
// BUILD NODE TRACES
// =====================================================

function buildNodeTrace(nodeType, visibleNodes) {

    const selected = visibleNodes.filter(
        node => node.type === nodeType
    );

    return {
        type: "scatter",
        mode: "markers",
        name: nodeType,

        x: selected.map(node => node.x),
        y: selected.map(node => node.y),

        text: selected.map(node => node.label),

        customdata: selected.map(node => node.id),

        marker: {
            size: selected.map(node =>
                node.id === selectedNodeId
                    ? 30
                    : Math.max(
                        13,
                        Math.min(10 + node.degree * 0.7, 24)
                    )
            ),

            color: colors[nodeType],

            opacity: 1,

            line: {
                width: 2,
                color: "#FFFFFF"
            }
        },

        hovertemplate:
            "<b>%{text}</b>" +
            "<br>ID: %{customdata}" +
            "<extra></extra>"
    };

}


// =====================================================
// BUILD DIRECTIONAL ARROWS
// =====================================================

function buildArrowAnnotations(visibleEdges) {

    return visibleEdges.map(edge => {

        const source = nodeMap.get(edge.source);
        const target = nodeMap.get(edge.target);

        return {
            x: target.x,
            y: target.y,

            ax: source.x,
            ay: source.y,

            xref: "x",
            yref: "y",
            axref: "x",
            ayref: "y",

            showarrow: true,
            arrowhead: 2,
            arrowsize: 1,
            arrowwidth: 1.3,
            arrowcolor: "#CBD5E1",
            opacity: 0.8
        };

    });

}


// =====================================================
// BUILD LAYOUT
// =====================================================

function buildLayout(annotations = []) {

    return {

        template: "plotly_dark",

        paper_bgcolor: "#0B1120",
        plot_bgcolor: "#0B1120",

        height: 720,

        margin: {
            l: 20,
            r: 20,
            t: 35,
            b: 20
        },

        hovermode: "closest",

        showlegend: true,

        legend: {
            orientation: "h",
            y: 1.04,
            x: 0.5,
            xanchor: "center"
        },

        xaxis: {
            showgrid: false,
            zeroline: false,
            showticklabels: false,
            autorange: true
        },

        yaxis: {
            showgrid: false,
            zeroline: false,
            showticklabels: false,
            autorange: true
        },

        annotations: annotations
    };

}


// =====================================================
// RENDER GRAPH USING PLOTLY.REACT
// =====================================================

function renderGraph(visibleNodes, visibleEdges, focused = false) {

    const traces = [
        buildEdgeTrace(visibleEdges)
    ];

    TRACE_TYPES.forEach(type => {

        traces.push(
            buildNodeTrace(type, visibleNodes)
        );

    });

    const annotations = focused
        ? buildArrowAnnotations(visibleEdges)
        : [];

    Plotly.react(
        plot,
        traces,
        buildLayout(annotations),
        {
            responsive: true,
            displaylogo: false,
            scrollZoom: true
        }
    );

}


// =====================================================
// DISPLAY NODE DETAILS
// =====================================================

function displayNodeDetails(node, connectedEdges) {

    nodeDetails.innerHTML = "";

    const heading = document.createElement("strong");

    heading.textContent = node.label;

    nodeDetails.appendChild(heading);

    function addDetail(key, value) {

        const item = document.createElement("div");

        item.className = "info-value";

        const strong = document.createElement("strong");

        strong.textContent = key;

        item.appendChild(strong);

        const text = document.createElement("span");

        text.textContent = value;

        item.appendChild(text);

        nodeDetails.appendChild(item);

    }

    addDetail("Node ID", node.id);
    addDetail("Category", node.type);

    Object.entries(node.details).forEach(([key, value]) => {

        if (value === null || value === undefined) return;

        addDetail(key, String(value));

    });

    connectionsPanel.innerHTML = "";

    if (connectedEdges.length === 0) {

        connectionsPanel.textContent =
            "No direct relationships found.";

        return;

    }

    connectedEdges.forEach(edge => {

        const incoming = edge.target === node.id;

        const otherId = incoming
            ? edge.source
            : edge.target;

        const other = nodeMap.get(otherId);

        const item = document.createElement("div");

        item.className = "connection-item";

        item.textContent =
            (incoming ? "Incoming from: " : "Outgoing to: ") +
            (other ? other.label : otherId) +
            " | " + edge.type;

        item.onclick = () => showFocusedNode(otherId);

        connectionsPanel.appendChild(item);

    });

}


// =====================================================
// FOCUSED NODE VIEW
// =====================================================

function showFocusedNode(nodeId) {

    const selected = nodeMap.get(nodeId);

    if (!selected) return;

    selectedNodeId = nodeId;

    const connectedEdges = edges.filter(edge =>
        edge.source === nodeId ||
        edge.target === nodeId
    );

    const visibleIds = new Set([nodeId]);

    connectedEdges.forEach(edge => {

        visibleIds.add(edge.source);
        visibleIds.add(edge.target);

    });

    const visibleNodes = nodes.filter(node =>
        visibleIds.has(node.id)
    );

    renderGraph(
        visibleNodes,
        connectedEdges,
        true
    );

    displayNodeDetails(
        selected,
        connectedEdges
    );

    searchInput.value =
        selected.label + " (" + selected.id + ")";

    viewStatus.textContent =
        "Focused view: " + selected.label +
        " | " + visibleNodes.length +
        " connected nodes | " +
        connectedEdges.length + " relationships.";

}


// =====================================================
// SEARCH
// =====================================================

function searchNode() {

    const node = findNode(searchInput.value);

    if (!node) {

        viewStatus.textContent =
            "No matching provider or input found.";

        return;

    }

    showFocusedNode(node.id);

}


// =====================================================
// CATEGORY FILTER
// =====================================================

function applyFilter() {

    const category = document.getElementById(
        "nodeFilter"
    ).value;

    if (category === "All") {

        showOverview();

        return;

    }

    selectedNodeId = null;

    const visibleNodes = nodes.filter(
        node => node.type === category
    );

    const visibleIds = new Set(
        visibleNodes.map(node => node.id)
    );

    const visibleEdges = edges.filter(edge =>
        visibleIds.has(edge.source) &&
        visibleIds.has(edge.target)
    );

    renderGraph(
        visibleNodes,
        visibleEdges
    );

    nodeDetails.innerHTML =
        "<strong>" + category + "</strong>" +
        "<br>Showing " + visibleNodes.length + " nodes.";

    connectionsPanel.textContent =
        "Select a node to explore its connections.";

    viewStatus.textContent =
        "Filtered category: " + category +
        " | " + visibleNodes.length + " nodes.";

}


// =====================================================
// RESET OVERVIEW
// =====================================================

function showOverview() {

    selectedNodeId = null;

    searchInput.value = "";

    document.getElementById("nodeFilter").value = "All";

    renderGraph(nodes, edges);

    nodeDetails.innerHTML =
        "<strong>No node selected</strong>" +
        "<br>Click any node to inspect its properties.";

    connectionsPanel.textContent =
        "Select a node to view its connections.";

    viewStatus.textContent =
        "Showing complete network: " +
        nodes.length + " nodes and " +
        edges.length + " relationships.";

}


// =====================================================
// GRAPH CLICK EVENT
// =====================================================

plot.on("plotly_click", function(eventData) {

    const point = eventData.points[0];

    const nodeId = point.customdata;

    if (nodeId && nodeMap.has(nodeId)) {

        showFocusedNode(nodeId);

    }

});


// =====================================================
// ENTER KEY SEARCH
// =====================================================

searchInput.addEventListener("keydown", function(event) {

    if (event.key === "Enter") {
        searchNode();
    }

});


// =====================================================
// INITIALISE GRAPH
// =====================================================

renderGraph(nodes, edges);

</script>

</body>
</html>
"""

    replacements = {
        "GRAPH_PLACEHOLDER": figure_html,
        "NODE_DATA": node_json,
        "EDGE_DATA": edge_json,
        "TOTAL_NODES": str(len(nodes)),
        "TOTAL_EDGES": str(len(edges)),
        "PROVIDER_COUNT": str(provider_count),
        "INPUT_COUNT": str(input_count)
    }

    for placeholder, value in replacements.items():

        html = html.replace(
            placeholder,
            value
        )

    OUTPUT_PATH.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    OUTPUT_PATH.write_text(
        html,
        encoding="utf-8"
    )

    print("\nDashboard generated successfully!")
    print("Output:", OUTPUT_PATH)


# =========================================================
# MAIN EXECUTION
# =========================================================

if __name__ == "__main__":

    graph = load_graph()

    positions = generate_positions(graph)

    nodes = prepare_node_data(
        graph,
        positions
    )

    edges = prepare_edge_data(graph)

    figure = create_figure(
        nodes,
        edges
    )

    create_dashboard(
        nodes,
        edges,
        figure
    )

    print("\nAtmoGraph interactive explorer is ready.")
