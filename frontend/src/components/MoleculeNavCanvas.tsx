import React, { useMemo, useRef } from "react";
import { Canvas, ThreeEvent, useFrame, useThree } from "@react-three/fiber";
import * as THREE from "three";
import { ThemeMode } from "../theme";
import { MoleculePhysicsBuffers } from "../hooks/useMoleculePhysics";
import { NavAtomNode, NavBondEdge } from "../types/molecule";

interface SceneProps {
  nodes: NavAtomNode[];
  edges: NavBondEdge[];
  buffersRef: React.MutableRefObject<MoleculePhysicsBuffers | null>;
  stepPhysics: (delta: number, hoveredId: string | null, activeId: string) => void;
  setPointerWorld: (x: number, y: number, z: number, active: boolean) => void;
  hoveredId: string | null;
  activeId: string;
  theme: ThemeMode;
  onHoverNode: (id: string | null) => void;
  onSelectNode: (node: NavAtomNode) => void;
}

const UP_AXIS = new THREE.Vector3(0, 1, 0);

const MolecularAssembly: React.FC<SceneProps> = ({
  nodes,
  edges,
  buffersRef,
  stepPhysics,
  setPointerWorld,
  hoveredId,
  activeId,
  theme,
  onHoverNode,
  onSelectNode,
}) => {
  const { size, camera } = useThree();
  const atomMeshRefs = useRef<(THREE.Mesh | null)[]>([]);
  const ringMeshRefs = useRef<(THREE.Mesh | null)[]>([]);
  const bondMeshRefs = useRef<(THREE.Mesh | null)[]>([]);

  // Pre-allocated scratch math objects (zero allocations inside useFrame)
  const scratch = useMemo(
    () => ({
      mid: new THREE.Vector3(),
      diff: new THREE.Vector3(),
      dir: new THREE.Vector3(),
      quat: new THREE.Quaternion(),
      baseColor: new THREE.Color(),
      tensionColor: new THREE.Color(),
    }),
    []
  );

  // Responsive camera distance so the [-7.6, +7.6] molecular span fits cleanly
  useMemo(() => {
    const aspect = Math.max(2.5, size.width / Math.max(1, size.height));
    const desiredWidth = 17.2;
    const fovRad = THREE.MathUtils.degToRad(26);
    const zDist = desiredWidth / (2 * Math.tan(fovRad / 2) * aspect);
    camera.position.set(0, 0, THREE.MathUtils.clamp(zDist, 4.6, 8.8));
    camera.updateProjectionMatrix();
  }, [size.width, size.height, camera]);

  const bondColorRest = theme === "light" ? "#475569" : "#94a3b8";
  const bondColorStressed = theme === "light" ? "#0d9488" : "#22d3ee";

  useFrame((_, delta) => {
    stepPhysics(delta, hoveredId, activeId);
    const b = buffersRef.current;
    if (!b) return;

    // Update atoms & orbital rings
    for (let i = 0; i < nodes.length; i++) {
      const node = nodes[i];
      const atomMesh = atomMeshRefs.current[i];
      const ringMesh = ringMeshRefs.current[i];
      const pos = b.positions[i];
      const exc = b.excitations[i];
      const isActive = node.id === activeId;
      const isHovered = node.id === hoveredId;

      if (atomMesh) {
        atomMesh.position.copy(pos);
        const targetScale = 1 + (isHovered ? 0.22 : isActive ? 0.14 : 0) + exc * 0.24;
        atomMesh.scale.setScalar(targetScale);

        const mat = atomMesh.material as THREE.MeshPhysicalMaterial;
        mat.emissiveIntensity = (isActive ? 0.42 : isHovered ? 0.35 : 0.08) + exc * 0.55;
      }

      if (ringMesh) {
        ringMesh.position.copy(pos);
        ringMesh.rotation.z = b.elapsedTime * (isActive ? 1.8 : 0.8) + i;
        ringMesh.rotation.x = Math.sin(b.elapsedTime * 0.9 + i) * 0.45;
        const rScale = isActive || isHovered || exc > 0.05 ? 1 + exc * 0.45 : 0.001;
        ringMesh.scale.setScalar(rScale);
        const rMat = ringMesh.material as THREE.MeshBasicMaterial;
        rMat.opacity = isActive ? 0.82 : isHovered ? 0.65 : exc * 0.7;
      }
    }

    // Update covalent/ionic bonds between atoms with live stretch tension feedback
    scratch.baseColor.set(bondColorRest);
    scratch.tensionColor.set(bondColorStressed);

    for (let eIdx = 0; eIdx < edges.length; eIdx++) {
      const edge = edges[eIdx];
      const bondMesh = bondMeshRefs.current[eIdx];
      if (!bondMesh) continue;

      const pA = b.positions[edge.fromIndex];
      const pB = b.positions[edge.toIndex];
      scratch.mid.addVectors(pA, pB).multiplyScalar(0.5);
      scratch.diff.subVectors(pB, pA);
      const len = scratch.diff.length();

      if (len > 0.001) {
        scratch.dir.copy(scratch.diff).divideScalar(len);
        scratch.quat.setFromUnitVectors(UP_AXIS, scratch.dir);
        bondMesh.position.copy(scratch.mid);
        bondMesh.quaternion.copy(scratch.quat);

        const tension = b.bondTensions[eIdx];
        const pulseBonus = Math.max(b.excitations[edge.fromIndex], b.excitations[edge.toIndex]) * 0.35;
        const thickness = 1 + tension * 0.35 + pulseBonus;
        bondMesh.scale.set(thickness, len, thickness);

        const bMat = bondMesh.material as THREE.MeshPhysicalMaterial;
        bMat.color.lerpColors(scratch.baseColor, scratch.tensionColor, Math.min(1, tension * 1.4 + pulseBonus));
      }
    }
  });

  const handlePlaneMove = (e: ThreeEvent<PointerEvent>) => {
    setPointerWorld(e.point.x, e.point.y, e.point.z, true);
  };

  return (
    <>
      <ambientLight intensity={theme === "light" ? 1.15 : 0.75} />
      <directionalLight position={[4, 6, 8]} intensity={theme === "light" ? 1.35 : 1.15} color="#ffffff" />
      <pointLight position={[-6, -2, 4]} intensity={theme === "light" ? 0.7 : 1.3} color={theme === "light" ? "#0d9488" : "#22d3ee"} />
      <pointLight position={[6, 2, 4]} intensity={theme === "light" ? 0.55 : 1.0} color={theme === "light" ? "#7c3aed" : "#8b5cf6"} />

      {/* Invisible pointer proximity sensing plane */}
      <mesh
        position={[0, 0, -0.15]}
        onPointerMove={handlePlaneMove}
        onPointerOut={() => setPointerWorld(0, 0, 0, false)}
      >
        <planeGeometry args={[26, 6]} />
        <meshBasicMaterial transparent opacity={0} depthWrite={false} />
      </mesh>

      {/* Covalent/Ionic Bonds */}
      {edges.map((edge, idx) => (
        <mesh
          key={edge.id}
          ref={(el) => {
            bondMeshRefs.current[idx] = el;
          }}
        >
          <cylinderGeometry args={[edge.order === 2 ? 0.048 : 0.038, edge.order === 2 ? 0.048 : 0.038, 1, 12]} />
          <meshPhysicalMaterial
            color={bondColorRest}
            roughness={0.32}
            metalness={0.22}
            clearcoat={0.5}
          />
        </mesh>
      ))}

      {/* Atom Navigation Nodes */}
      {nodes.map((node, idx) => {
        const atomColor = theme === "light" ? node.color : node.darkColor;
        return (
          <group key={node.id}>
            <mesh
              ref={(el) => {
                atomMeshRefs.current[idx] = el;
              }}
              position={node.restPosition}
              onPointerOver={(e) => {
                e.stopPropagation();
                onHoverNode(node.id);
                document.body.style.cursor = "pointer";
              }}
              onPointerOut={() => {
                onHoverNode(null);
                document.body.style.cursor = "default";
              }}
              onClick={(e) => {
                e.stopPropagation();
                onSelectNode(node);
              }}
            >
              <sphereGeometry args={[node.atomRadius, 28, 28]} />
              <meshPhysicalMaterial
                color={atomColor}
                emissive={atomColor}
                emissiveIntensity={0.1}
                roughness={theme === "light" ? 0.22 : 0.18}
                metalness={0.14}
                clearcoat={0.82}
                clearcoatRoughness={0.12}
              />
            </mesh>

            <mesh
              ref={(el) => {
                ringMeshRefs.current[idx] = el;
              }}
              position={node.restPosition}
            >
              <torusGeometry args={[node.atomRadius * 1.48, 0.022, 10, 36]} />
              <meshBasicMaterial color={atomColor} transparent opacity={0} />
            </mesh>
          </group>
        );
      })}
    </>
  );
};

export const MoleculeNavCanvas: React.FC<SceneProps> = (props) => {
  return (
    <Canvas
      dpr={[1, 2]}
      camera={{ position: [0, 0, 5.4], fov: 26 }}
      gl={{ alpha: true, antialias: true, powerPreference: "high-performance" }}
      style={{ width: "100%", height: "100%" }}
    >
      <MolecularAssembly {...props} />
    </Canvas>
  );
};
