// Example GraphPanel.jsx
import React, { useEffect, useState } from "react";
import ForceGraph2D from "react-force-graph-2d";

export default function GraphPanel({ apiBase }) {
  const [graphData, setGraphData] = useState({ nodes: [], links: [] });

  useEffect(() => {
    fetch(`${apiBase}/graph`)
      .then(res => res.json())
      .then(setGraphData);
  }, [apiBase]);

  return (
    <div style={{ height: "400px", width: "100%" }}>
      <ForceGraph2D
        graphData={graphData}
        nodeLabel="id"
        linkDirectionalArrowLength={6}
        linkDirectionalArrowRelPos={1}
      />
    </div>
  );
}