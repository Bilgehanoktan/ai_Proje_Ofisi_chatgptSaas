import type {Office3DFloorLayer, Office3DRoom, Office3DStation} from '../office3dEngine';

export type Point2D = {
  x: number;
  y: number;
};

export type PlanterObstacle = {
  id: string;
  cx: number;
  cy: number;
  radius: number;
};

export type AtriumNavNodeKind = 'atrium_ring' | 'corridor' | 'doorway' | 'portal';

export type AtriumNavNode = {
  id: string;
  x: number;
  y: number;
  kind: AtriumNavNodeKind;
  roomId?: string;
};

export type AtriumNavEdge = {
  to: string;
  cost: number;
};

export type AtriumNavGraph = {
  floorId: string;
  boundsWidth: number;
  boundsHeight: number;
  nodes: Map<string, AtriumNavNode>;
  adjacency: Map<string, AtriumNavEdge[]>;
  obstacles: PlanterObstacle[];
  passiveRoomIds: Set<string>;
  roomDoorwayNodeId: Map<string, string>;
};

const PASSIVE_LIFECYCLES = new Set(['RESERVED', 'PLANNED', 'INACTIVE', 'ARCHIVED', 'LOCKED']);

export function isPassiveRoomLifecycle(lifecycle: string | undefined | null): boolean {
  if (!lifecycle) return false;
  return PASSIVE_LIFECYCLES.has(lifecycle.trim().toUpperCase());
}

/**
 * Computes the 4 symmetrical central-atrium planter obstacles for a floor.
 * Shared 1:1 between navigationGraph.ts and sceneBuilder.ts so visual obstacles
 * match pathfinding clearance exactly.
 */
export function getAtriumPlanterObstacles(boundsWidth: number, boundsHeight: number): PlanterObstacle[] {
  const cx = boundsWidth / 2;
  const cy = boundsHeight / 2;
  // Keep all 4 planters strictly inside the open central atrium boulevard (y: 3..5 on 12x8)
  const rx = Math.max(1.55, Math.min(2.6, boundsWidth * 0.19));
  const ry = Math.max(0.38, Math.min(0.52, boundsHeight * 0.065));
  const radius = 0.28;
  return [
    {id: 'planter-nw', cx: cx - rx, cy: cy - ry, radius},
    {id: 'planter-ne', cx: cx + rx, cy: cy - ry, radius},
    {id: 'planter-sw', cx: cx - rx, cy: cy + ry, radius},
    {id: 'planter-se', cx: cx + rx, cy: cy + ry, radius},
  ];
}

export function distance2D(a: Point2D, b: Point2D): number {
  return Math.hypot(b.x - a.x, b.y - a.y);
}

/**
 * Exact point-to-segment distance check against a circular obstacle.
 */
export function segmentIntersectsCircle(
  a: Point2D,
  b: Point2D,
  cx: number,
  cy: number,
  radius: number
): boolean {
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  const lenSq = dx * dx + dy * dy;
  if (lenSq < 1e-9) {
    return Math.hypot(a.x - cx, a.y - cy) < radius;
  }
  const t = Math.max(0, Math.min(1, ((cx - a.x) * dx + (cy - a.y) * dy) / lenSq));
  const projX = a.x + t * dx;
  const projY = a.y + t * dy;
  return Math.hypot(projX - cx, projY - cy) < radius;
}

/**
 * Liang-Barsky segment-AABB intersection against a room interior (inset slightly
 * so doorways resting on the room boundary are not falsely rejected).
 */
export function segmentIntersectsRoomInterior(
  a: Point2D,
  b: Point2D,
  room: Pick<Office3DRoom, 'x' | 'y' | 'w' | 'h'>,
  inset = 0.08
): boolean {
  const minX = room.x + inset;
  const maxX = room.x + room.w - inset;
  const minY = room.y + inset;
  const maxY = room.y + room.h - inset;
  if (minX >= maxX || minY >= maxY) return false;

  const dx = b.x - a.x;
  const dy = b.y - a.y;
  const p = [-dx, dx, -dy, dy];
  const q = [a.x - minX, maxX - a.x, a.y - minY, maxY - a.y];

  let u1 = 0;
  let u2 = 1;
  for (let i = 0; i < 4; i += 1) {
    if (Math.abs(p[i]) < 1e-9) {
      if (q[i] < 0) return false;
    } else {
      const t = q[i] / p[i];
      if (p[i] < 0) {
        if (t > u2) return false;
        if (t > u1) u1 = t;
      } else {
        if (t < u1) return false;
        if (t < u2) u2 = t;
      }
    }
  }
  return u1 <= u2;
}

function computeRoomDoorwayPoint(room: Office3DRoom, centerX: number, centerY: number): Point2D {
  const rcx = room.x + room.w / 2;
  const rcy = room.y + room.h / 2;
  const dx = centerX - rcx;
  const dy = centerY - rcy;
  const doorOffset = 0.16;

  if (Math.abs(dx) >= Math.abs(dy)) {
    const x = dx >= 0 ? room.x + room.w + doorOffset : room.x - doorOffset;
    return {x, y: rcy};
  }
  const y = dy >= 0 ? room.y + room.h + doorOffset : room.y - doorOffset;
  return {x: rcx, y};
}

function segmentIsClear(
  a: Point2D,
  b: Point2D,
  obstacles: PlanterObstacle[],
  passiveRooms: Office3DRoom[]
): boolean {
  for (const obs of obstacles) {
    if (segmentIntersectsCircle(a, b, obs.cx, obs.cy, obs.radius + 0.08)) {
      return false;
    }
  }
  for (const room of passiveRooms) {
    if (segmentIntersectsRoomInterior(a, b, room, 0.06)) {
      return false;
    }
  }
  return true;
}

export function buildFloorNavigationGraph(layer: Office3DFloorLayer): AtriumNavGraph {
  const boundsWidth = Math.max(8, layer.bounds_width || 12);
  const boundsHeight = Math.max(6, layer.bounds_height || 8);
  const cx = boundsWidth / 2;
  const cy = boundsHeight / 2;
  const obstacles = getAtriumPlanterObstacles(boundsWidth, boundsHeight);

  const passiveRooms: Office3DRoom[] = [];
  const passiveRoomIds = new Set<string>();
  const activeRooms: Office3DRoom[] = [];

  for (const room of layer.rooms) {
    if (isPassiveRoomLifecycle(room.lifecycle)) {
      passiveRooms.push(room);
      passiveRoomIds.add(room.room_id);
    } else {
      activeRooms.push(room);
    }
  }

  const nodes = new Map<string, AtriumNavNode>();
  const adjacency = new Map<string, AtriumNavEdge[]>();
  const roomDoorwayNodeId = new Map<string, string>();

  const addNode = (node: AtriumNavNode): void => {
    nodes.set(node.id, node);
    if (!adjacency.has(node.id)) {
      adjacency.set(node.id, []);
    }
  };

  const addUndirectedEdge = (idA: string, idB: string): void => {
    const nodeA = nodes.get(idA);
    const nodeB = nodes.get(idB);
    if (!nodeA || !nodeB || idA === idB) return;
    if (!segmentIsClear(nodeA, nodeB, obstacles, passiveRooms)) return;
    const cost = distance2D(nodeA, nodeB);
    const listA = adjacency.get(idA);
    const listB = adjacency.get(idB);
    if (listA && !listA.some(e => e.to === idB)) {
      listA.push({to: idB, cost});
    }
    if (listB && !listB.some(e => e.to === idA)) {
      listB.push({to: idA, cost});
    }
  };

  // 8 atrium perimeter ring nodes routed outside planter clearance
  const ringRx = Math.max(1.95, Math.min(2.65, boundsWidth * 0.21));
  const ringRy = Math.max(1.55, Math.min(2.15, boundsHeight * 0.24));
  const ringIds: string[] = [];
  for (let i = 0; i < 8; i += 1) {
    const angle = (i / 8) * Math.PI * 2;
    const id = `atrium-ring-${i}`;
    addNode({
      id,
      x: Math.max(0.5, Math.min(boundsWidth - 0.5, cx + Math.cos(angle) * ringRx)),
      y: Math.max(0.5, Math.min(boundsHeight - 0.5, cy + Math.sin(angle) * ringRy)),
      kind: 'atrium_ring',
    });
    ringIds.push(id);
  }
  for (let i = 0; i < ringIds.length; i += 1) {
    addUndirectedEdge(ringIds[i], ringIds[(i + 1) % ringIds.length]);
  }

  // Elevator / cross-floor portal node
  const portalId = `portal-${layer.floor_id}`;
  addNode({
    id: portalId,
    x: layer.portal_anchor?.x ?? cx,
    y: layer.portal_anchor?.y ?? Math.max(0.6, cy - ringRy),
    kind: 'portal',
  });

  // Active room doorways only (passive rooms intentionally excluded)
  for (const room of activeRooms) {
    const pt = computeRoomDoorwayPoint(room, cx, cy);
    const id = `door-${room.room_id}`;
    addNode({
      id,
      x: Math.max(0.35, Math.min(boundsWidth - 0.35, pt.x)),
      y: Math.max(0.35, Math.min(boundsHeight - 0.35, pt.y)),
      kind: 'doorway',
      roomId: room.room_id,
    });
    roomDoorwayNodeId.set(room.room_id, id);
  }

  // Connect doorways and portal to nearest clear ring / neighbor nodes
  const allNodeList = Array.from(nodes.values());
  for (const node of allNodeList) {
    if (node.kind === 'atrium_ring') continue;
    const ranked = allNodeList
      .filter(other => other.id !== node.id)
      .map(other => ({other, dist: distance2D(node, other)}))
      .sort((a, b) => a.dist - b.dist);

    let linked = 0;
    for (const candidate of ranked) {
      if (linked >= 4) break;
      if (segmentIsClear(node, candidate.other, obstacles, passiveRooms)) {
        addUndirectedEdge(node.id, candidate.other.id);
        linked += 1;
      }
    }
  }

  return {
    floorId: layer.floor_id,
    boundsWidth,
    boundsHeight,
    nodes,
    adjacency,
    obstacles,
    passiveRoomIds,
    roomDoorwayNodeId,
  };
}

/**
 * A* shortest path on the floor navigation graph.
 */
export function findPath(
  graph: AtriumNavGraph,
  startNodeId: string,
  goalNodeId: string
): AtriumNavNode[] {
  const start = graph.nodes.get(startNodeId);
  const goal = graph.nodes.get(goalNodeId);
  if (!start || !goal) return [];
  if (startNodeId === goalNodeId) return [start];

  const open = new Set<string>([startNodeId]);
  const cameFrom = new Map<string, string>();
  const gScore = new Map<string, number>([[startNodeId, 0]]);
  const fScore = new Map<string, number>([[startNodeId, distance2D(start, goal)]]);

  while (open.size > 0) {
    let currentId: string | null = null;
    let bestF = Number.POSITIVE_INFINITY;
    for (const id of open) {
      const score = fScore.get(id) ?? Number.POSITIVE_INFINITY;
      if (score < bestF) {
        bestF = score;
        currentId = id;
      }
    }
    if (!currentId) break;
    if (currentId === goalNodeId) {
      const path: AtriumNavNode[] = [];
      let cursor: string | undefined = currentId;
      while (cursor) {
        const node = graph.nodes.get(cursor);
        if (node) path.unshift(node);
        cursor = cameFrom.get(cursor);
      }
      return path;
    }

    open.delete(currentId);
    const currentG = gScore.get(currentId) ?? Number.POSITIVE_INFINITY;
    const neighbors = graph.adjacency.get(currentId) ?? [];
    for (const edge of neighbors) {
      const neighborNode = graph.nodes.get(edge.to);
      if (!neighborNode) continue;
      const tentativeG = currentG + edge.cost;
      if (tentativeG < (gScore.get(edge.to) ?? Number.POSITIVE_INFINITY)) {
        cameFrom.set(edge.to, currentId);
        gScore.set(edge.to, tentativeG);
        fScore.set(edge.to, tentativeG + distance2D(neighborNode, goal));
        open.add(edge.to);
      }
    }
  }

  return [];
}

export function findPathBetweenRooms(
  graph: AtriumNavGraph,
  fromRoomId: string,
  toRoomId: string
): AtriumNavNode[] {
  if (graph.passiveRoomIds.has(fromRoomId) || graph.passiveRoomIds.has(toRoomId)) {
    return [];
  }
  const startId = graph.roomDoorwayNodeId.get(fromRoomId);
  const goalId = graph.roomDoorwayNodeId.get(toRoomId);
  if (!startId || !goalId) return [];
  return findPath(graph, startId, goalId);
}

/**
 * Capacity-aware, non-overlapping workstation/agent slot allocation inside a room.
 * Eliminates desk-stacking when 267 agents occupy rooms beyond the base station count.
 */
export function computeRoomSlotCoordinates(
  room: Pick<Office3DRoom, 'room_id' | 'x' | 'y' | 'w' | 'h'>,
  count: number,
  stations: Office3DStation[] = []
): Point2D[] {
  if (count <= 0) return [];
  const padX = Math.min(0.32, room.w * 0.14);
  const padY = Math.min(0.32, room.h * 0.14);
  const innerMinX = room.x + padX;
  const innerMaxX = room.x + room.w - padX;
  const innerMinY = room.y + padY;
  const innerMaxY = room.y + room.h - padY;
  const innerW = Math.max(0.2, innerMaxX - innerMinX);
  const innerH = Math.max(0.2, innerMaxY - innerMinY);

  const clampPt = (pt: Point2D): Point2D => ({
    x: Number(Math.max(innerMinX, Math.min(innerMaxX, pt.x)).toFixed(4)),
    y: Number(Math.max(innerMinY, Math.min(innerMaxY, pt.y)).toFixed(4)),
  });

  // If existing stations alone cover the count cleanly without overlap, use them
  const roomStations = stations.filter(s => s.room_id === room.room_id);
  if (roomStations.length >= count) {
    const out: Point2D[] = [];
    for (let i = 0; i < count; i += 1) {
      out.push(clampPt({x: roomStations[i].anchor_x, y: roomStations[i].anchor_y}));
    }
    return out;
  }

  // Otherwise lay out a balanced non-overlapping grid proportioned to room aspect ratio
  const aspect = innerW / innerH;
  const cols = Math.max(1, Math.ceil(Math.sqrt(count * aspect)));
  const rows = Math.max(1, Math.ceil(count / cols));
  const stepX = cols > 1 ? innerW / (cols - 1) : 0;
  const stepY = rows > 1 ? innerH / (rows - 1) : 0;

  const slots: Point2D[] = [];
  for (let idx = 0; idx < count; idx += 1) {
    const col = idx % cols;
    const row = Math.floor(idx / cols);
    const x = cols === 1 ? innerMinX + innerW / 2 : innerMinX + col * stepX;
    const y = rows === 1 ? innerMinY + innerH / 2 : innerMinY + row * stepY;
    slots.push(clampPt({x, y}));
  }
  return slots;
}
