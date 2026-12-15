"use client";
// The agent investigation graph (React Flow): which steps ran, which is waiting, which were skipped.
import { useMemo } from "react";
import { Background, MarkerType, Position, ReactFlow, type Edge, type Node } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useTheme } from "@mui/material";
import { status as tokens } from "@/theme/theme";

const POS: Record<string, [number, number]> = {
  supervisor: [0, 150], it_ops: [220, 0], software_engineering: [220, 100], security: [220, 200], database: [220, 300],
  rca: [470, 150], remediation: [680, 150], approval: [890, 60], execute: [890, 240], validate: [1100, 240], report: [1100, 60],
};
const LABEL: Record<string, string> = {
  supervisor: "Supervisor", it_ops: "IT Ops", software_engineering: "Software", security: "Security", database: "Database",
  rca: "Root cause", remediation: "Remediation", approval: "Human approval", execute: "Execute", validate: "Validate", report: "Report",
};

export default function InvestigationGraph({ graph, progress }: { graph: { nodes: string[]; edges: string[][] }; progress: Record<string, { status: string }> }) {
  const t = useTheme();
  const mode = t.palette.mode;
  const { nodes, edges } = useMemo(() => {
    const nodes: Node[] = graph.nodes.map((id) => {
      const st = progress[id]?.status;
      const color = st === "done" ? tokens.good[mode] : st === "waiting" ? tokens.serious[mode] : tokens.neutral[mode];
      const mark = st === "done" ? "✓ " : st === "waiting" ? "⏸ " : "";
      return {
        id, position: { x: POS[id]?.[0] ?? 0, y: POS[id]?.[1] ?? 0 }, data: { label: `${mark}${LABEL[id] ?? id}` },
        draggable: false, sourcePosition: Position.Right, targetPosition: Position.Left,
        style: { border: `1.5px solid ${color}`, borderRadius: 999, padding: "9px 14px", background: t.palette.background.default, color: t.palette.text.primary,
                 fontWeight: 600, fontSize: 13, width: 150, opacity: st ? 1 : 0.55 },
      };
    });
    const edges: Edge[] = graph.edges.map(([a, b]) => ({
      id: `${a}-${b}`, source: a, target: b, animated: progress[a]?.status === "done" && !progress[b], markerEnd: { type: MarkerType.ArrowClosed },
      style: { stroke: progress[a] && progress[b] ? tokens.good[mode] : t.palette.divider, strokeWidth: 2 },
    }));
    return { nodes, edges };
  }, [graph, progress, mode, t]);
  return (
    <div style={{ height: 280, borderRadius: 16, overflow: "hidden" }} aria-label="Investigation graph">
      <ReactFlow nodes={nodes} edges={edges} fitView proOptions={{ hideAttribution: true }} nodesConnectable={false} zoomOnScroll={false} colorMode={mode} style={{ background: "transparent" }}>
        <Background gap={24} color={t.palette.divider} />
      </ReactFlow>
    </div>
  );
}
