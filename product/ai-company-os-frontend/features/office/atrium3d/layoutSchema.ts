import type {Office3DFloorLayer} from '../office3dEngine';
import {isPassiveRoomLifecycle} from './navigationGraph';

export const FLOOR_VERTICAL_STRIDE = 4.2;

export type AtriumViewScope = 'single_floor' | 'tower_cutaway' | 'hq_unified';

export type RoomCapacitySummary = {
  roomId: string;
  roomName: string;
  floorId: string;
  departmentSlug: string;
  lifecycle: string;
  isPassive: boolean;
  stationCount: number;
  assignedAgentCount: number;
  overflowCount: number;
  utilizationPct: number;
  pendingCount: number;
};

export type DepartmentLoadSummary = {
  departmentName: string;
  agentCount: number;
  runningCount: number;
  idleCount: number;
  pendingCount: number;
  errorCount: number;
};

export type FloorCapacitySummary = {
  floorId: string;
  floorIndex: number;
  floorName: string;
  lifecycle: string;
  activeRoomCount: number;
  passiveRoomCount: number;
  totalStations: number;
  totalAgents: number;
  overflowAgents: number;
  rooms: RoomCapacitySummary[];
};

export type BuildingCapacityReport = {
  totalFloors: number;
  activeFloors: number;
  totalRooms: number;
  activeRooms: number;
  passiveRooms: number;
  totalStations: number;
  totalAgents: number;
  totalOverflowAgents: number;
  passiveRoomAgentViolations: number;
  floors: FloorCapacitySummary[];
  departments: DepartmentLoadSummary[];
};

/**
 * Computes dynamic floor, room, station, and department capacity metrics
 * across all loaded floors. Flags any agent placed inside a passive
 * (RESERVED / PLANNED) room as a violation.
 */
export function computeBuildingCapacityReport(layers: Office3DFloorLayer[]): BuildingCapacityReport {
  const sortedLayers = [...layers].sort((a, b) => a.floor_index - b.floor_index);
  const deptMap = new Map<string, DepartmentLoadSummary>();

  let activeFloors = 0;
  let totalRooms = 0;
  let activeRooms = 0;
  let passiveRooms = 0;
  let totalStations = 0;
  let totalAgents = 0;
  let totalOverflowAgents = 0;
  let passiveRoomAgentViolations = 0;

  const floors: FloorCapacitySummary[] = sortedLayers.map(layer => {
    if (layer.lifecycle.toUpperCase() === 'ACTIVE') {
      activeFloors += 1;
    }

    const stationsByRoom = new Map<string, number>();
    for (const st of layer.stations) {
      stationsByRoom.set(st.room_id, (stationsByRoom.get(st.room_id) ?? 0) + 1);
    }

    const agentsByRoom = new Map<string, typeof layer.agents>();
    for (const agent of layer.agents) {
      const list = agentsByRoom.get(agent.room_id) ?? [];
      list.push(agent);
      agentsByRoom.set(agent.room_id, list);

      const deptKey = agent.department_name || 'Unassigned';
      let dept = deptMap.get(deptKey);
      if (!dept) {
        dept = {
          departmentName: deptKey,
          agentCount: 0,
          runningCount: 0,
          idleCount: 0,
          pendingCount: 0,
          errorCount: 0,
        };
        deptMap.set(deptKey, dept);
      }
      dept.agentCount += 1;
      const stUpper = (agent.operational_state || 'IDLE').toUpperCase();
      if (stUpper === 'RUNNING' || stUpper === 'HANDOFF' || stUpper === 'MEETING') {
        dept.runningCount += 1;
      } else if (stUpper === 'IDLE') {
        dept.idleCount += 1;
      } else if (stUpper === 'APPROVAL_PENDING') {
        dept.pendingCount += 1;
      } else if (stUpper === 'ERROR' || stUpper === 'BLOCKED') {
        dept.errorCount += 1;
      }
    }

    let floorActiveRooms = 0;
    let floorPassiveRooms = 0;
    let floorOverflow = 0;

    const rooms: RoomCapacitySummary[] = layer.rooms.map(room => {
      const isPassive = isPassiveRoomLifecycle(room.lifecycle);
      const stationCount = stationsByRoom.get(room.room_id) ?? 0;
      const roomAgents = agentsByRoom.get(room.room_id) ?? [];
      const assignedAgentCount = roomAgents.length;

      if (isPassive) {
        floorPassiveRooms += 1;
        if (assignedAgentCount > 0) {
          passiveRoomAgentViolations += assignedAgentCount;
        }
      } else {
        floorActiveRooms += 1;
      }

      const effectiveCapacity = Math.max(stationCount, isPassive ? 0 : 1);
      const overflowCount = isPassive
        ? assignedAgentCount
        : Math.max(0, assignedAgentCount - effectiveCapacity);
      floorOverflow += overflowCount;

      const pendingCount = roomAgents.filter(a => {
        const s = (a.operational_state || '').toUpperCase();
        return s === 'APPROVAL_PENDING' || s === 'ERROR' || s === 'BLOCKED';
      }).length;

      const utilizationPct =
        stationCount > 0 ? Math.round((assignedAgentCount / stationCount) * 100) : assignedAgentCount > 0 ? 100 : 0;

      return {
        roomId: room.room_id,
        roomName: room.name,
        floorId: layer.floor_id,
        departmentSlug: room.department_slug,
        lifecycle: room.lifecycle,
        isPassive,
        stationCount,
        assignedAgentCount,
        overflowCount,
        utilizationPct,
        pendingCount,
      };
    });

    totalRooms += layer.rooms.length;
    activeRooms += floorActiveRooms;
    passiveRooms += floorPassiveRooms;
    totalStations += layer.stations.length;
    totalAgents += layer.agents.length;
    totalOverflowAgents += floorOverflow;

    return {
      floorId: layer.floor_id,
      floorIndex: layer.floor_index,
      floorName: layer.name,
      lifecycle: layer.lifecycle,
      activeRoomCount: floorActiveRooms,
      passiveRoomCount: floorPassiveRooms,
      totalStations: layer.stations.length,
      totalAgents: layer.agents.length,
      overflowAgents: floorOverflow,
      rooms,
    };
  });

  const departments = Array.from(deptMap.values()).sort((a, b) => b.agentCount - a.agentCount);

  return {
    totalFloors: sortedLayers.length,
    activeFloors,
    totalRooms,
    activeRooms,
    passiveRooms,
    totalStations,
    totalAgents,
    totalOverflowAgents,
    passiveRoomAgentViolations,
    floors,
    departments,
  };
}
