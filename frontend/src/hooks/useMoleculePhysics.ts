import { useCallback, useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import {
  buildBondEdges,
  DEFAULT_PHYSICS_CONFIG,
  NavAtomNode,
  NavBondEdge,
  PhysicsConfig,
} from "../types/molecule";

export interface MoleculePhysicsBuffers {
  positions: THREE.Vector3[];
  velocities: THREE.Vector3[];
  restPositions: THREE.Vector3[];
  forces: THREE.Vector3[];
  excitations: Float32Array;
  bondTensions: Float32Array;
  pointerWorld: THREE.Vector3;
  pointerActive: boolean;
  scrollImpulse: number;
  elapsedTime: number;
  // Pre-allocated scratch vectors (zero per-frame allocations in useFrame)
  _diff: THREE.Vector3;
  _dir: THREE.Vector3;
  _pDiff: THREE.Vector3;
}

export function useMoleculePhysics(
  nodes: NavAtomNode[],
  config: PhysicsConfig = DEFAULT_PHYSICS_CONFIG,
  reducedMotion = false
) {
  const edges: NavBondEdge[] = useMemo(() => buildBondEdges(nodes), [nodes]);

  const buffersRef = useRef<MoleculePhysicsBuffers | null>(null);
  if (!buffersRef.current || buffersRef.current.positions.length !== nodes.length) {
    buffersRef.current = {
      positions: nodes.map((n) => new THREE.Vector3(...n.restPosition)),
      velocities: nodes.map(() => new THREE.Vector3(0, 0, 0)),
      restPositions: nodes.map((n) => new THREE.Vector3(...n.restPosition)),
      forces: nodes.map(() => new THREE.Vector3(0, 0, 0)),
      excitations: new Float32Array(nodes.length),
      bondTensions: new Float32Array(edges.length),
      pointerWorld: new THREE.Vector3(0, 0, 0),
      pointerActive: false,
      scrollImpulse: 0,
      elapsedTime: 0,
      _diff: new THREE.Vector3(),
      _dir: new THREE.Vector3(),
      _pDiff: new THREE.Vector3(),
    };
  }

  // Scroll velocity listener: imparts shear wave along molecular assembly
  useEffect(() => {
    if (reducedMotion) return;
    let lastScrollY = window.scrollY;
    let lastTs = performance.now();

    const onScroll = () => {
      const now = performance.now();
      const dy = window.scrollY - lastScrollY;
      const dtMs = Math.max(8, now - lastTs);
      const velocity = dy / dtMs; // px per ms
      if (buffersRef.current) {
        buffersRef.current.scrollImpulse = THREE.MathUtils.clamp(
          buffersRef.current.scrollImpulse + velocity * config.scrollImpulseScale * 45,
          -1.8,
          1.8
        );
      }
      lastScrollY = window.scrollY;
      lastTs = now;
    };

    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, [config.scrollImpulseScale, reducedMotion]);

  const setPointerWorld = useCallback((x: number, y: number, z: number, active: boolean) => {
    const b = buffersRef.current;
    if (!b) return;
    b.pointerWorld.set(x, y, z);
    b.pointerActive = active;
  }, []);

  /**
   * Trigger a conformational excitation pulse on the selected atom and ripple
   * outward along bonded neighbors with damped lag.
   */
  const triggerPulse = useCallback(
    (nodeId: string) => {
      const b = buffersRef.current;
      if (!b) return;
      const idx = nodes.findIndex((n) => n.id === nodeId);
      if (idx === -1) return;

      b.excitations[idx] = 1.0;
      if (!reducedMotion) {
        b.velocities[idx].y += 1.25;
        b.velocities[idx].z += 1.4;
      }

      // 1-hop bonded neighbors receive damped conformational wave
      const neighborSet = new Set(nodes[idx].bondsTo);
      nodes.forEach((n, j) => {
        if (neighborSet.has(n.id)) {
          b.excitations[j] = Math.max(b.excitations[j], 0.65);
          if (!reducedMotion) {
            b.velocities[j].y += 0.65;
            b.velocities[j].z += 0.7;
          }
        }
      });
    },
    [nodes, reducedMotion]
  );

  /**
   * Advance spring-mass + covalent bond-coupling solver one frame.
   * Zero heap allocations inside this hot loop.
   */
  const stepPhysics = useCallback(
    (rawDelta: number, hoveredId: string | null, activeId: string) => {
      const b = buffersRef.current;
      if (!b) return;

      const dt = Math.min(rawDelta, 0.05);
      b.elapsedTime += dt;

      const count = nodes.length;
      const {
        stiffness,
        damping,
        bondStiffness,
        mass,
        pointerRadius,
        pointerStrength,
        ambientAmplitude,
        ambientFrequency,
      } = config;

      // 1. Initialize per-atom forces from rest spring + ambient breathing + pointer field
      for (let i = 0; i < count; i++) {
        const pos = b.positions[i];
        const vel = b.velocities[i];
        const rest = b.restPositions[i];
        const f = b.forces[i];
        const node = nodes[i];

        const isHovered = node.id === hoveredId;
        const isActive = node.id === activeId;

        // Target rest offset (lift hovered/active conformations gently along Y/Z)
        const targetY = rest.y + (isHovered ? 0.14 : isActive ? 0.08 : 0);
        const targetZ = rest.z + (isHovered ? 0.28 : isActive ? 0.18 : 0);

        // Ambient breathing micro-motion when not reduced-motion
        const breathY = reducedMotion
          ? 0
          : Math.sin(b.elapsedTime * ambientFrequency + i * 0.85) * ambientAmplitude;
        const breathZ = reducedMotion
          ? 0
          : Math.cos(b.elapsedTime * (ambientFrequency * 0.75) + i * 1.1) * (ambientAmplitude * 0.6);

        // F = -k * (pos - target) - d * vel
        f.set(
          -stiffness * (pos.x - rest.x) - damping * vel.x,
          -stiffness * (pos.y - (targetY + breathY)) - damping * vel.y,
          -stiffness * (pos.z - (targetZ + breathZ)) - damping * vel.z
        );

        // Pointer proximity field attraction/tilt
        if (b.pointerActive && !reducedMotion) {
          b._pDiff.subVectors(b.pointerWorld, pos);
          const dist = b._pDiff.length();
          if (dist > 0.001 && dist < pointerRadius) {
            const falloff = 1.0 - dist / pointerRadius;
            b._pDiff.multiplyScalar((pointerStrength * falloff * falloff) / dist);
            f.add(b._pDiff);
          }
        }

        // Scroll velocity shear impulse
        if (!reducedMotion && Math.abs(b.scrollImpulse) > 0.002) {
          const wave = Math.sin(rest.x * 0.55 + b.elapsedTime * 3.0);
          f.y += b.scrollImpulse * wave * 4.5;
          f.z += b.scrollImpulse * 1.8;
        }

        // Decay excitation ripple smoothly
        b.excitations[i] = Math.max(0, b.excitations[i] - dt * 1.8);
      }

      b.scrollImpulse *= Math.max(0, 1 - dt * 6.5);

      // 2. Couple bonded neighbors via distance-preserving covalent springs
      for (let eIdx = 0; eIdx < edges.length; eIdx++) {
        const edge = edges[eIdx];
        const pA = b.positions[edge.fromIndex];
        const pB = b.positions[edge.toIndex];
        b._diff.subVectors(pB, pA);
        const len = b._diff.length();
        if (len > 0.0001) {
          const stretch = len - edge.restLength;
          b._dir.copy(b._diff).divideScalar(len);
          const fMag = bondStiffness * stretch;
          b.forces[edge.fromIndex].addScaledVector(b._dir, fMag);
          b.forces[edge.toIndex].addScaledVector(b._dir, -fMag);
          b.bondTensions[eIdx] = Math.min(1, Math.abs(stretch) / 0.28);
        } else {
          b.bondTensions[eIdx] = 0;
        }
      }

      // 3. Semi-implicit Euler integration
      const invMass = 1 / mass;
      for (let i = 0; i < count; i++) {
        if (reducedMotion) {
          // Snap cleanly without oscillation under reduced-motion preference
          const rest = b.restPositions[i];
          const isH = nodes[i].id === hoveredId;
          const isA = nodes[i].id === activeId;
          b.positions[i].set(
            rest.x,
            rest.y + (isH ? 0.08 : isA ? 0.05 : 0),
            rest.z + (isH ? 0.16 : isA ? 0.1 : 0)
          );
          b.velocities[i].set(0, 0, 0);
        } else {
          b.velocities[i].addScaledVector(b.forces[i], invMass * dt);
          b.positions[i].addScaledVector(b.velocities[i], dt);
        }
      }
    },
    [config, edges, nodes, reducedMotion]
  );

  return {
    edges,
    buffersRef,
    stepPhysics,
    setPointerWorld,
    triggerPulse,
  };
}
