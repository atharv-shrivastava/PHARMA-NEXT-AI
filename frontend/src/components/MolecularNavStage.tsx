import React, { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { Pause, Play, Eye, AlertTriangle } from "lucide-react";
import { THEME_3D_TOKENS, useTheme } from "../theme";
import {
  AgentRunSummary,
  AnimationLifecycleState,
  AtomRecord,
  CompoundStructure,
  CompoundSummary,
  ModuleId,
  NAV_NODES,
  NavNodeSpec,
  TerminalOutcome,
} from "../types";

interface MolecularNavStageProps {
  selectedModule: ModuleId;
  onSelectModule: (mod: ModuleId) => void;
  selectedCompound: CompoundSummary | null;
  compoundStructure: CompoundStructure | null;
  lifecycleState: AnimationLifecycleState;
  activeModules: string[];
  agentRuns?: AgentRunSummary[];
  terminalOutcome: TerminalOutcome;
  burstTriggerId: number;
  pauseMotion: boolean;
  onTogglePauseMotion: () => void;
  force2D: boolean;
  onToggle2D: () => void;
}

const ELEMENT_NAMES: Record<string, string> = {
  C: "Carbon",
  N: "Nitrogen",
  O: "Oxygen",
  S: "Sulfur",
  Cl: "Chlorine",
  F: "Fluorine",
  Br: "Bromine",
  P: "Phosphorus",
  H: "Hydrogen",
  I: "Iodine",
};

const ELEMENT_COLORS: Record<string, number> = {
  C: 0x94a3b8,
  N: 0x3b82f6,
  O: 0xef4444,
  S: 0xeab308,
  Cl: 0x22c55e,
  F: 0xa3e635,
  Br: 0xb45309,
  P: 0xf97316,
  H: 0xf8fafc,
};

const ELEMENT_RADII: Record<string, number> = {
  C: 0.16,
  N: 0.16,
  O: 0.15,
  Cl: 0.2,
  S: 0.19,
  H: 0.1,
};

function detectWebGL(): boolean {
  try {
    const canvas = document.createElement("canvas");
    return !!(
      window.WebGLRenderingContext &&
      (canvas.getContext("webgl") || canvas.getContext("experimental-webgl"))
    );
  } catch {
    return false;
  }
}

export const MolecularNavStage: React.FC<MolecularNavStageProps> = ({
  selectedModule,
  onSelectModule,
  selectedCompound,
  compoundStructure,
  lifecycleState,
  activeModules,
  agentRuns = [],
  terminalOutcome,
  burstTriggerId,
  pauseMotion,
  onTogglePauseMotion,
  force2D,
  onToggle2D,
}) => {
  const { theme } = useTheme();
  const t3d = THEME_3D_TOKENS[theme];
  const hostRef = useRef<HTMLDivElement | null>(null);
  const [webglSupported] = useState<boolean>(() => detectWebGL());
  const [webglRuntimeError, setWebglRuntimeError] = useState(false);
  const [hoveredNode, setHoveredNode] = useState<{
    node: NavNodeSpec;
    x: number;
    y: number;
  } | null>(null);
  const [selectedAtom, setSelectedAtom] = useState<{
    atom: AtomRecord;
    bondSummary: string;
  } | null>(null);
  const [flashClass, setFlashClass] = useState<string>("");

  const prefersReducedMotion =
    typeof window !== "undefined" &&
    window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  const motionDisabled = pauseMotion || prefersReducedMotion;
  const use2D = force2D || !webglSupported || webglRuntimeError;

  // Live refs for animation loop without recreating WebGL scene
  const stateRef = useRef({
    selectedModule,
    lifecycleState,
    activeModules,
    agentRuns,
    terminalOutcome,
    motionDisabled,
  });
  stateRef.current = {
    selectedModule,
    lifecycleState,
    activeModules,
    agentRuns,
    terminalOutcome,
    motionDisabled,
  };

  const sceneHandlesRef = useRef<{
    scene: THREE.Scene;
    camera: THREE.PerspectiveCamera;
    renderer: THREE.WebGLRenderer;
    ambientLight: THREE.AmbientLight;
    cyanRim: THREE.PointLight;
    violetRim: THREE.PointLight;
    rootGroup: THREE.Group;
    navigationGroup: THREE.Group;
    navLinks: THREE.Line[];
    compoundGroup: THREE.Group;
    animationGroup: THREE.Group;
    nodeMeshes: Map<ModuleId, { mesh: THREE.Mesh; ring: THREE.Mesh; basePos: THREE.Vector3 }>;
    targetCameraPos: THREE.Vector3 | null;
    compoundScaleTarget: number;
    burstState: {
      active: boolean;
      startMs: number;
      durationMs: number;
      particles: THREE.Points | null;
      velocities: Float32Array | null;
      shockwave: THREE.Mesh | null;
      outcome: TerminalOutcome;
    };
    tempBondItems: Array<{
      line: THREE.Line;
      pulse: THREE.Mesh;
      from: THREE.Vector3;
      to: THREE.Vector3;
      speed: number;
    }>;
  } | null>(null);

  // Cleanly dispose temporary animation objects
  const clearAnimationLayer = () => {
    const h = sceneHandlesRef.current;
    if (!h) return;
    while (h.animationGroup.children.length > 0) {
      const child = h.animationGroup.children[0];
      h.animationGroup.remove(child);
      child.traverse((obj) => {
        if ((obj as THREE.Mesh).geometry) {
          (obj as THREE.Mesh).geometry.dispose();
        }
        const mat = (obj as THREE.Mesh).material;
        if (Array.isArray(mat)) mat.forEach((m) => m.dispose());
        else if (mat) mat.dispose();
      });
    }
    h.tempBondItems = [];
    h.burstState.active = false;
    h.burstState.particles = null;
    h.burstState.velocities = null;
    h.burstState.shockwave = null;
  };

  // Initialize Three.js WebGL stage once
  useEffect(() => {
    if (use2D || !hostRef.current) return;
    const host = hostRef.current;
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
    } catch {
      setWebglRuntimeError(true);
      return;
    }

    const width = Math.max(host.clientWidth, 300);
    const height = Math.max(host.clientHeight, 210);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(width, height);
    host.innerHTML = "";
    host.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(45, width / height, 0.1, 100);
    camera.position.set(0, 0.3, 8.2);

    const ambientLight = new THREE.AmbientLight(t3d.ambientColor, t3d.ambientIntensity);
    scene.add(ambientLight);
    const dirLight = new THREE.DirectionalLight(0xffffff, 1.15);
    dirLight.position.set(4, 6, 7);
    scene.add(dirLight);
    const cyanRim = new THREE.PointLight(t3d.rimPrimaryColor, 1.45, 20);
    cyanRim.position.set(-4, -3, 3);
    scene.add(cyanRim);
    const violetRim = new THREE.PointLight(t3d.rimSecondaryColor, 1.1, 20);
    violetRim.position.set(4, -3, -3);
    scene.add(violetRim);

    const rootGroup = new THREE.Group();
    const navigationGroup = new THREE.Group();
    const compoundGroup = new THREE.Group();
    const animationGroup = new THREE.Group();

    rootGroup.add(navigationGroup);
    rootGroup.add(compoundGroup);
    rootGroup.add(animationGroup);
    scene.add(rootGroup);

    // Build Layer 1: Persistent 6-Node Navigation Graph (dashed orbital connectors, distinct from chemical bonds)
    const nodeMeshes = new Map<
      ModuleId,
      { mesh: THREE.Mesh; ring: THREE.Mesh; basePos: THREE.Vector3 }
    >();
    const navLinks: THREE.Line[] = [];

    for (let i = 0; i < NAV_NODES.length; i++) {
      const spec = NAV_NODES[i];
      const next = NAV_NODES[(i + 1) % NAV_NODES.length];

      // Outer dashed navigation perimeter connector
      const bondGeo = new THREE.BufferGeometry().setFromPoints([
        new THREE.Vector3(...spec.position),
        new THREE.Vector3(...next.position),
      ]);
      const bondMat = new THREE.LineDashedMaterial({
        color: t3d.navLinkColor,
        dashSize: 0.16,
        gapSize: 0.12,
        transparent: true,
        opacity: t3d.navLinkOpacity,
      });
      const ringLine = new THREE.Line(bondGeo, bondMat);
      ringLine.computeLineDistances();
      navigationGroup.add(ringLine);
      navLinks.push(ringLine);

      // Subtle spoke from orbital beacon toward central compound halo (stops at r=1.45 so it never touches atoms)
      const nodeVec = new THREE.Vector3(...spec.position);
      const innerAnchor = nodeVec.clone().normalize().multiplyScalar(1.55);
      const spokeGeo = new THREE.BufferGeometry().setFromPoints([innerAnchor, nodeVec]);
      const spokeMat = new THREE.LineDashedMaterial({
        color: t3d.navLinkColor,
        dashSize: 0.1,
        gapSize: 0.14,
        transparent: true,
        opacity: t3d.navLinkOpacity * 0.65,
      });
      const spokeLine = new THREE.Line(spokeGeo, spokeMat);
      spokeLine.computeLineDistances();
      navigationGroup.add(spokeLine);
      navLinks.push(spokeLine);

      // Node sphere (stable hit target, smaller than central molecule)
      const nodeGeo = new THREE.SphereGeometry(0.24, 24, 24);
      const nodeMat = new THREE.MeshStandardMaterial({
        color: new THREE.Color(spec.color),
        emissive: new THREE.Color(spec.color),
        emissiveIntensity: 0.25,
        roughness: 0.25,
        metalness: 0.2,
      });
      const mesh = new THREE.Mesh(nodeGeo, nodeMat);
      mesh.position.set(...spec.position);
      mesh.userData = { moduleId: spec.id };
      navigationGroup.add(mesh);

      // Selection / focus halo ring
      const ringGeo = new THREE.RingGeometry(0.32, 0.39, 32);
      const ringMat = new THREE.MeshBasicMaterial({
        color: new THREE.Color(spec.color),
        side: THREE.DoubleSide,
        transparent: true,
        opacity: 0.18,
      });
      const ring = new THREE.Mesh(ringGeo, ringMat);
      ring.position.copy(mesh.position);
      navigationGroup.add(ring);

      nodeMeshes.set(spec.id, {
        mesh,
        ring,
        basePos: new THREE.Vector3(...spec.position),
      });
    }

    sceneHandlesRef.current = {
      scene,
      camera,
      renderer,
      ambientLight,
      cyanRim,
      violetRim,
      rootGroup,
      navigationGroup,
      navLinks,
      compoundGroup,
      animationGroup,
      nodeMeshes,
      targetCameraPos: null,
      compoundScaleTarget: 1,
      burstState: {
        active: false,
        startMs: 0,
        durationMs: 520,
        particles: null,
        velocities: null,
        shockwave: null,
        outcome: "success",
      },
      tempBondItems: [],
    };

    // Pointer drag / pinch / click-vs-drag discrimination
    const raycaster = new THREE.Raycaster();
    const pointer = new THREE.Vector2();
    let isDragging = false;
    let dragDistance = 0;
    let prevX = 0;
    let prevY = 0;
    let velRotX = 0;
    let velRotY = 0;
    const activeTouches = new Map<number, { x: number; y: number }>();
    let lastPinchDist: number | null = null;

    const getHitNode = (clientX: number, clientY: number): ModuleId | null => {
      const rect = renderer.domElement.getBoundingClientRect();
      pointer.x = ((clientX - rect.left) / rect.width) * 2 - 1;
      pointer.y = -((clientY - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(pointer, camera);
      const targets = Array.from(nodeMeshes.values()).map((v) => v.mesh);
      const hits = raycaster.intersectObjects(targets, false);
      if (hits.length > 0) {
        return hits[0].object.userData.moduleId as ModuleId;
      }
      return null;
    };

    const getHitAtom = (clientX: number, clientY: number): { atom: AtomRecord; bondSummary: string } | null => {
      const rect = renderer.domElement.getBoundingClientRect();
      pointer.x = ((clientX - rect.left) / rect.width) * 2 - 1;
      pointer.y = -((clientY - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(pointer, camera);
      const atomTargets = compoundGroup.children.filter((c) => c.userData?.atomRecord);
      const hits = raycaster.intersectObjects(atomTargets, false);
      if (hits.length > 0) {
        const ud = hits[0].object.userData;
        return { atom: ud.atomRecord as AtomRecord, bondSummary: String(ud.bondSummary || "") };
      }
      return null;
    };

    const onPointerDown = (e: PointerEvent) => {
      activeTouches.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (activeTouches.size === 1) {
        isDragging = true;
        dragDistance = 0;
        prevX = e.clientX;
        prevY = e.clientY;
        velRotX = 0;
        velRotY = 0;
      } else if (activeTouches.size === 2) {
        const pts = Array.from(activeTouches.values());
        lastPinchDist = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y);
      }
    };

    const onPointerMove = (e: PointerEvent) => {
      if (activeTouches.has(e.pointerId)) {
        activeTouches.set(e.pointerId, { x: e.clientX, y: e.clientY });
      }
      if (activeTouches.size === 2 && lastPinchDist !== null) {
        const pts = Array.from(activeTouches.values());
        const dist = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y);
        const delta = (lastPinchDist - dist) * 0.015;
        camera.position.z = THREE.MathUtils.clamp(camera.position.z + delta, 5.2, 13.0);
        lastPinchDist = dist;
        return;
      }

      if (isDragging && activeTouches.size <= 1) {
        const dx = e.clientX - prevX;
        const dy = e.clientY - prevY;
        dragDistance += Math.hypot(dx, dy);
        velRotY = dx * 0.0065;
        velRotX = dy * 0.0065;
        rootGroup.rotation.y += velRotY;
        rootGroup.rotation.x = THREE.MathUtils.clamp(rootGroup.rotation.x + velRotX, -1.1, 1.1);
        prevX = e.clientX;
        prevY = e.clientY;
        setHoveredNode(null);
        return;
      }

      const mod = getHitNode(e.clientX, e.clientY);
      if (mod) {
        const spec = NAV_NODES.find((n) => n.id === mod)!;
        const rect = host.getBoundingClientRect();
        setHoveredNode({
          node: spec,
          x: Math.min(rect.width - 230, Math.max(10, e.clientX - rect.left + 12)),
          y: Math.min(rect.height - 80, Math.max(10, e.clientY - rect.top - 14)),
        });
        renderer.domElement.style.cursor = "pointer";
      } else {
        setHoveredNode(null);
        renderer.domElement.style.cursor = "grab";
      }
    };

    const onPointerUp = (e: PointerEvent) => {
      activeTouches.delete(e.pointerId);
      if (activeTouches.size < 2) lastPinchDist = null;
      if (isDragging && dragDistance < 6) {
        const mod = getHitNode(e.clientX, e.clientY);
        if (mod) {
          onSelectModule(mod);
          const item = nodeMeshes.get(mod);
          if (item && sceneHandlesRef.current) {
            sceneHandlesRef.current.targetCameraPos = new THREE.Vector3(
              item.basePos.x * 0.28,
              item.basePos.y * 0.28 + 0.15,
              7.8
            );
          }
        } else {
          const hitAtom = getHitAtom(e.clientX, e.clientY);
          setSelectedAtom(hitAtom);
        }
      }
      isDragging = false;
    };

    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      camera.position.z = THREE.MathUtils.clamp(camera.position.z + e.deltaY * 0.004, 5.2, 13.0);
    };

    const dom = renderer.domElement;
    dom.addEventListener("pointerdown", onPointerDown);
    window.addEventListener("pointermove", onPointerMove);
    window.addEventListener("pointerup", onPointerUp);
    dom.addEventListener("wheel", onWheel, { passive: false });

    const resizeObserver = new ResizeObserver(() => {
      if (!hostRef.current) return;
      const w = Math.max(hostRef.current.clientWidth, 280);
      const h = Math.max(hostRef.current.clientHeight, 200);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
    });
    resizeObserver.observe(host);

    let rafId = 0;
    const clock = new THREE.Clock();

    const animate = () => {
      rafId = requestAnimationFrame(animate);
      if (document.visibilityState === "hidden") return;

      const elapsed = clock.getElapsedTime();
      const { selectedModule: sel, lifecycleState: life, activeModules: activeMods, motionDisabled: noMotion } =
        stateRef.current;
      const handles = sceneHandlesRef.current;
      if (!handles) return;

      // Damping or idle rotation
      if (!isDragging) {
        rootGroup.rotation.y += velRotY;
        rootGroup.rotation.x = THREE.MathUtils.clamp(rootGroup.rotation.x + velRotX, -1.1, 1.1);
        velRotX *= 0.88;
        velRotY *= 0.88;

        if (!noMotion && Math.abs(velRotY) < 0.0004) {
          rootGroup.rotation.y += 0.0022;
          rootGroup.rotation.x = Math.sin(elapsed * 0.35) * 0.08;
        }
      }

      // Smooth transition scale-in when switching compounds
      const sCur = compoundGroup.scale.x;
      if (Math.abs(sCur - handles.compoundScaleTarget) > 0.004) {
        const nextS = THREE.MathUtils.lerp(sCur, handles.compoundScaleTarget, 0.14);
        compoundGroup.scale.set(nextS, nextS, nextS);
      }

      // Spin the real 3D molecule rapidly while chat is running!
      if (!noMotion) {
        if (life !== "IDLE") {
          compoundGroup.rotation.y += 0.085;
          compoundGroup.rotation.x += 0.032;
        } else {
          compoundGroup.rotation.y += 0.004;
          compoundGroup.rotation.x *= 0.96;
        }
      }

      // Smooth camera centering after node click
      if (handles.targetCameraPos && !noMotion) {
        camera.position.lerp(handles.targetCameraPos, 0.08);
        if (camera.position.distanceTo(handles.targetCameraPos) < 0.03) {
          handles.targetCameraPos = null;
        }
      }

      // Update node highlight & live agent status states (never shifts hit position)
      const { agentRuns: runs } = stateRef.current;
      handles.nodeMeshes.forEach((entry, id) => {
        const run = runs.find((r) => r.module_id === id);
        const isSelected = id === sel;
        const isRunning = run?.status === "running" || (activeMods.includes(id) && life !== "IDLE" && !run);
        const isFailed = run?.status === "failed" || run?.status === "timeout" || run?.status === "unavailable";
        const isDone = run?.status === "completed";

        const targetScale = isSelected ? 1.24 : isRunning ? 1.18 : 1.0;
        entry.mesh.scale.lerp(new THREE.Vector3(targetScale, targetScale, targetScale), 0.14);
        const mat = entry.mesh.material as THREE.MeshStandardMaterial;
        mat.emissiveIntensity = isSelected ? 0.85 : isRunning ? 0.75 + Math.sin(elapsed * 6) * 0.2 : 0.22;

        entry.ring.lookAt(camera.position);
        const rMat = entry.ring.material as THREE.MeshBasicMaterial;
        if (isFailed) rMat.color.setHex(0xf43f5e);
        else if (isDone) rMat.color.setHex(0x10b981);
        else rMat.color.set(NAV_NODES.find((n) => n.id === id)?.color || "#14b8a6");
        rMat.opacity = isSelected ? 0.9 : isRunning || isFailed || isDone ? 0.65 : 0.15;
      });

      // Animate temporary bonds & energy pulses (stretch/pulse) during RETRIEVING / PROCESSING / STREAMING
      handles.tempBondItems.forEach((tb, idx) => {
        const t = (elapsed * tb.speed + idx * 0.21) % 1;
        tb.pulse.position.lerpVectors(tb.from, tb.to, t);
        const lMat = tb.line.material as THREE.LineBasicMaterial;
        lMat.opacity = 0.35 + 0.5 * Math.abs(Math.sin(elapsed * 3.5 + idx));
      });

      // Handle simultaneous bond-break blast & cleanup (400-600ms)
      if (handles.burstState.active) {
        const age = performance.now() - handles.burstState.startMs;
        const progress = Math.min(1, age / handles.burstState.durationMs);
        if (handles.burstState.particles && handles.burstState.velocities) {
          const posAttr = handles.burstState.particles.geometry.getAttribute(
            "position"
          ) as THREE.BufferAttribute;
          const vels = handles.burstState.velocities;
          for (let i = 0; i < posAttr.count; i++) {
            posAttr.setXYZ(
              i,
              posAttr.getX(i) + vels[i * 3] * 0.045,
              posAttr.getY(i) + vels[i * 3 + 1] * 0.045,
              posAttr.getZ(i) + vels[i * 3 + 2] * 0.045
            );
          }
          posAttr.needsUpdate = true;
          const pMat = handles.burstState.particles.material as THREE.PointsMaterial;
          pMat.opacity = Math.max(0, 1 - progress);
        }
        if (handles.burstState.shockwave) {
          const s = 1 + progress * 4.2;
          handles.burstState.shockwave.scale.set(s, s, 1);
          handles.burstState.shockwave.lookAt(camera.position);
          const sMat = handles.burstState.shockwave.material as THREE.MeshBasicMaterial;
          sMat.opacity = Math.max(0, 0.75 * (1 - progress));
        }
        if (progress >= 1) {
          clearAnimationLayer();
        }
      }

      renderer.render(scene, camera);
    };

    animate();

    return () => {
      cancelAnimationFrame(rafId);
      resizeObserver.disconnect();
      dom.removeEventListener("pointerdown", onPointerDown);
      window.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("pointerup", onPointerUp);
      dom.removeEventListener("wheel", onWheel);
      clearAnimationLayer();
      renderer.dispose();
      sceneHandlesRef.current = null;
    };
  }, [use2D]);

  // Update Three.js lighting & link colors smoothly when theme changes (no scene rebuild / no research interruption)
  useEffect(() => {
    const h = sceneHandlesRef.current;
    if (!h) return;
    h.ambientLight.color.setHex(t3d.ambientColor);
    h.ambientLight.intensity = t3d.ambientIntensity;
    h.cyanRim.color.setHex(t3d.rimPrimaryColor);
    h.violetRim.color.setHex(t3d.rimSecondaryColor);
    h.navLinks.forEach((line, idx) => {
      const m = line.material as THREE.LineDashedMaterial;
      m.color.setHex(t3d.navLinkColor);
      m.opacity = idx % 2 === 0 ? t3d.navLinkOpacity : t3d.navLinkOpacity * 0.65;
    });
  }, [theme, t3d]);

  // Layer 2: Rebuild separate chemically accurate compound model when compoundStructure or theme changes
  useEffect(() => {
    const h = sceneHandlesRef.current;
    if (!h) return;
    setSelectedAtom(null);

    while (h.compoundGroup.children.length > 0) {
      const ch = h.compoundGroup.children[0];
      h.compoundGroup.remove(ch);
      ch.traverse((obj) => {
        if ((obj as THREE.Mesh).geometry) (obj as THREE.Mesh).geometry.dispose();
        const m = (obj as THREE.Mesh).material;
        if (Array.isArray(m)) m.forEach((x) => x.dispose());
        else if (m) m.dispose();
      });
    }

    if (!compoundStructure || !compoundStructure.conformer_available || compoundStructure.atoms.length === 0) {
      return;
    }

    // Smooth entry transition when switching compounds
    h.compoundGroup.scale.set(0.65, 0.65, 0.65);
    h.compoundScaleTarget = 1.0;

    // Center & scale real conformer inside the inner stage (strictly distinct from nav nodes)
    const atoms = compoundStructure.atoms;
    let cx = 0, cy = 0, cz = 0;
    atoms.forEach((a) => {
      cx += a.x;
      cy += a.y;
      cz += a.z;
    });
    cx /= atoms.length;
    cy /= atoms.length;
    cz /= atoms.length;

    let maxSpan = 1;
    atoms.forEach((a) => {
      const d = Math.hypot(a.x - cx, a.y - cy, a.z - cz);
      if (d > maxSpan) maxSpan = d;
    });
    const scale = 2.05 / Math.max(1.2, maxSpan);

    const atomPosMap = new Map<number, THREE.Vector3>();
    atoms.forEach((a) => {
      const pos = new THREE.Vector3((a.x - cx) * scale, (a.y - cy) * scale, (a.z - cz) * scale);
      atomPosMap.set(a.id, pos);
      const radius =
        (ELEMENT_RADII[a.element] ?? 0.16) *
        1.45 *
        Math.min(1, 1.45 / Math.sqrt(Math.max(6, atoms.length) / 8));
      const geo = new THREE.SphereGeometry(Math.max(0.09, radius), 28, 28);
      const atomHex = a.element === "C" ? t3d.carbonAtomColor : (ELEMENT_COLORS[a.element] ?? 0xcbd5e1);
      const mat = new THREE.MeshPhysicalMaterial({
        color: atomHex,
        roughness: theme === "light" ? 0.28 : 0.2,
        metalness: 0.12,
        clearcoat: 0.72,
        clearcoatRoughness: 0.15,
      });
      const mesh = new THREE.Mesh(geo, mat);
      mesh.position.copy(pos);
      const atomBonds = compoundStructure.bonds.filter(
        (b) => b.from_atom === a.id || b.to_atom === a.id
      );
      const orderLabels = atomBonds.map((b) =>
        b.order === 2 ? "Double" : b.order === 3 ? "Triple" : b.order === 4 ? "Aromatic" : "Single"
      );
      mesh.userData = {
        atomRecord: a,
        bondSummary: orderLabels.length ? orderLabels.join(", ") : "Unbonded / Counterion",
      };
      h.compoundGroup.add(mesh);
    });

    compoundStructure.bonds.forEach((b) => {
      const p1 = atomPosMap.get(b.from_atom);
      const p2 = atomPosMap.get(b.to_atom);
      if (!p1 || !p2) return;
      const diff = new THREE.Vector3().subVectors(p2, p1);
      const len = diff.length();
      if (len < 0.001) return;

      const count = b.order === 3 ? 3 : b.order === 2 ? 2 : 1;
      const offsetVec = new THREE.Vector3(0.055, 0.055, 0);
      for (let k = 0; k < count; k++) {
        const cylGeo = new THREE.CylinderGeometry(
          count > 1 ? 0.03 : 0.044,
          count > 1 ? 0.03 : 0.044,
          len,
          12
        );
        const cylMat = new THREE.MeshStandardMaterial({
          color: b.order === 4 ? t3d.aromaticBondColor : t3d.bondColor,
          roughness: 0.35,
          metalness: 0.2,
        });
        const cyl = new THREE.Mesh(cylGeo, cylMat);
        const mid = new THREE.Vector3().addVectors(p1, p2).multiplyScalar(0.5);
        if (count === 2) {
          mid.addScaledVector(offsetVec, k === 0 ? 1 : -1);
        } else if (count === 3) {
          mid.addScaledVector(offsetVec, k - 1);
        }
        cyl.position.copy(mid);
        cyl.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), diff.clone().normalize());
        h.compoundGroup.add(cyl);
      }
    });
  }, [compoundStructure, use2D]);

  // Layer 3: Lifecycle-driven temporary bonds (SUBMITTED / RETRIEVING / PROCESSING / STREAMING)
  useEffect(() => {
    const h = sceneHandlesRef.current;
    if (!h) return;

    if (lifecycleState === "IDLE") {
      clearAnimationLayer();
      return;
    }

    if (lifecycleState === "PROCESSING" || lifecycleState === "STREAMING" || lifecycleState === "RETRIEVING") {
      clearAnimationLayer();
      if (motionDisabled) return;

      const mods = activeModules.length > 0 ? activeModules : [selectedModule];
      const targets = mods
        .map((m) => h.nodeMeshes.get(m as ModuleId)?.basePos)
        .filter((v): v is THREE.Vector3 => Boolean(v));

      const center = new THREE.Vector3(0, 0, 0);
      targets.forEach((pos) => {
        const lineGeo = new THREE.BufferGeometry().setFromPoints([center, pos]);
        const lineMat = new THREE.LineBasicMaterial({
          color: lifecycleState === "STREAMING" ? 0x38bdf8 : 0x2dd4bf,
          transparent: true,
          opacity: lifecycleState === "STREAMING" ? 0.5 : 0.85,
        });
        const line = new THREE.Line(lineGeo, lineMat);
        h.animationGroup.add(line);

        const pulseGeo = new THREE.SphereGeometry(0.065, 10, 10);
        const pulseMat = new THREE.MeshBasicMaterial({ color: 0x99f6e4 });
        const pulse = new THREE.Mesh(pulseGeo, pulseMat);
        h.animationGroup.add(pulse);

        h.tempBondItems.push({
          line,
          pulse,
          from: center,
          to: pos,
          speed: lifecycleState === "STREAMING" ? 0.75 : 1.35,
        });
      });
    }
  }, [lifecycleState, activeModules, selectedModule, motionDisabled]);

  // Simultaneous temporary-bond-break blast on ALL terminal states (success, error, cancelled)
  useEffect(() => {
    if (burstTriggerId === 0) return;
    if (motionDisabled) {
      clearAnimationLayer();
      return;
    }

    const colorHex =
      terminalOutcome === "error"
        ? 0xf43f5e
        : terminalOutcome === "cancelled"
        ? 0xf59e0b
        : 0x2dd4bf;
    const flashBg =
      terminalOutcome === "error"
        ? `radial-gradient(circle, rgba(244,63,94,${t3d.flashAlpha}), transparent 65%)`
        : terminalOutcome === "cancelled"
        ? `radial-gradient(circle, rgba(245,158,11,${t3d.flashAlpha}), transparent 65%)`
        : `radial-gradient(circle, rgba(13,148,136,${t3d.flashAlpha}), transparent 65%)`;

    setFlashClass(flashBg);
    const timer = window.setTimeout(() => setFlashClass(""), 280);

    const h = sceneHandlesRef.current;
    if (h) {
      // Break ALL temporary bonds in the exact same frame by removing & disposing them at once
      h.tempBondItems.forEach((tb) => {
        h.animationGroup.remove(tb.line);
        h.animationGroup.remove(tb.pulse);
        tb.line.geometry.dispose();
        (tb.line.material as THREE.Material).dispose();
        tb.pulse.geometry.dispose();
        (tb.pulse.material as THREE.Material).dispose();
      });
      h.tempBondItems = [];

      // Capped radial particle burst (48 particles) + camera-space shockwave
      const count = 48;
      const positions = new Float32Array(count * 3);
      const velocities = new Float32Array(count * 3);
      for (let i = 0; i < count; i++) {
        const theta = Math.random() * Math.PI * 2;
        const phi = Math.acos(2 * Math.random() - 1);
        const speed = 0.8 + Math.random() * 1.4;
        velocities[i * 3] = Math.sin(phi) * Math.cos(theta) * speed;
        velocities[i * 3 + 1] = Math.sin(phi) * Math.sin(theta) * speed;
        velocities[i * 3 + 2] = Math.cos(phi) * speed;
      }
      const pGeo = new THREE.BufferGeometry();
      pGeo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
      const pMat = new THREE.PointsMaterial({
        color: colorHex,
        size: 0.11,
        transparent: true,
        opacity: 1.0,
      });
      const particles = new THREE.Points(pGeo, pMat);
      h.animationGroup.add(particles);

      const waveGeo = new THREE.RingGeometry(0.42, 0.5, 48);
      const waveMat = new THREE.MeshBasicMaterial({
        color: colorHex,
        side: THREE.DoubleSide,
        transparent: true,
        opacity: 0.8,
      });
      const shockwave = new THREE.Mesh(waveGeo, waveMat);
      h.animationGroup.add(shockwave);

      h.burstState = {
        active: true,
        startMs: performance.now(),
        durationMs: 500,
        particles,
        velocities,
        shockwave,
        outcome: terminalOutcome,
      };
    }

    return () => window.clearTimeout(timer);
  }, [burstTriggerId, terminalOutcome, motionDisabled]);

  const lifecycleLabel: Record<AnimationLifecycleState, string> = {
    IDLE: "Idle — Ready",
    SUBMITTED: "Submitted",
    RETRIEVING: "Retrieving Agents",
    PROCESSING: "Merging Evidence",
    STREAMING: "Streaming Answer",
    BURST_RESET: "Resetting Layer",
  };

  return (
    <section className="stage-card" aria-label="3D Molecular Research Navigation">
      <div className="stage-header">
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <span className="lifecycle-badge" aria-live="polite">
            <span
              className="node-dot"
              style={{
                background:
                  lifecycleState === "IDLE"
                    ? "#14b8a6"
                    : lifecycleState === "BURST_RESET"
                    ? "#f59e0b"
                    : "#38bdf8",
              }}
            />
            {lifecycleLabel[lifecycleState]}
          </span>
          {compoundStructure ? (
            <span style={{ fontSize: "0.78rem", color: "#cbd5e1" }}>
              Core Compound: <strong>{compoundStructure.canonical_name}</strong> ({compoundStructure.formula})
            </span>
          ) : (
            <span style={{ fontSize: "0.78rem", color: "var(--text-secondary)" }}>
              Select a compound in the top bar to display its separate canonical 3D structure
            </span>
          )}
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
          <button
            type="button"
            className={`pill-btn ${pauseMotion ? "active" : ""}`}
            onClick={onTogglePauseMotion}
            aria-pressed={pauseMotion}
          >
            {pauseMotion ? <Play size={13} /> : <Pause size={13} />}
            {pauseMotion ? "Resume motion" : "Pause motion"}
          </button>
          <button
            type="button"
            className={`pill-btn ${use2D ? "active" : ""}`}
            onClick={onToggle2D}
            aria-pressed={use2D}
          >
            <Eye size={13} />
            {use2D ? "3D View" : "2D Fallback"}
          </button>
        </div>
      </div>

      <div className="stage-viewport" style={{ background: t3d.stageBgCss }}>
        {flashClass && (
          <div
            className="stage-flash active"
            style={{ background: flashClass }}
            aria-hidden="true"
          />
        )}

        {compoundStructure && !compoundStructure.conformer_available && (
          <div
            className="stage-tooltip"
            style={{ left: "50%", top: "50%", transform: "translate(-50%, -50%)", textAlign: "center", pointerEvents: "auto" }}
            role="status"
          >
            <strong>3D Conformer Unavailable</strong>
            <div style={{ color: "var(--text-secondary)", marginTop: 4 }}>
              {compoundStructure.structure_source}. No synthetic coordinates were generated.
            </div>
          </div>
        )}

        {use2D ? (
          <svg
            viewBox="-3.3 -3.1 6.6 6.2"
            style={{ width: "100%", height: "100%", display: "block" }}
            role="img"
            aria-label="2D Molecular Navigation Fallback Graph"
          >
            {/* Permanent navigation graph ring */}
            {NAV_NODES.map((n, i) => {
              const next = NAV_NODES[(i + 1) % NAV_NODES.length];
              return (
                <line
                  key={`edge-${n.id}`}
                  x1={n.position[0]}
                  y1={-n.position[1]}
                  x2={next.position[0]}
                  y2={-next.position[1]}
                  stroke="#335c7d"
                  strokeWidth="0.05"
                />
              );
            })}
            {/* Temporary activity bonds when processing */}
            {(lifecycleState === "RETRIEVING" ||
              lifecycleState === "PROCESSING" ||
              lifecycleState === "STREAMING") &&
              activeModules.map((mod) => {
                const n = NAV_NODES.find((x) => x.id === mod);
                if (!n) return null;
                return (
                  <line
                    key={`temp-${mod}`}
                    x1={0}
                    y1={0}
                    x2={n.position[0]}
                    y2={-n.position[1]}
                    stroke="#2dd4bf"
                    strokeDasharray="0.12 0.08"
                    strokeWidth="0.06"
                  />
                );
              })}
            {/* Separate inner compound badge */}
            <circle cx={0} cy={0} r={0.55} fill="#0f293d" stroke="#38bdf8" strokeWidth="0.04" />
            <text x={0} y={0.07} textAnchor="middle" fill={t3d.labelTextColor} fontSize="0.22">
              {compoundStructure ? compoundStructure.formula : "PharmaNex"}
            </text>
            {/* Six clickable nav nodes */}
            {NAV_NODES.map((n) => {
              const isSel = selectedModule === n.id;
              return (
                <g
                  key={n.id}
                  style={{ cursor: "pointer" }}
                  onClick={() => onSelectModule(n.id)}
                >
                  <circle
                    cx={n.position[0]}
                    cy={-n.position[1]}
                    r={isSel ? 0.34 : 0.27}
                    fill={n.color}
                    stroke={isSel ? "var(--accent-primary)" : "none"}
                    strokeWidth="0.06"
                  />
                  <text
                    x={n.position[0]}
                    y={-n.position[1] + 0.56}
                    textAnchor="middle"
                    fill={t3d.labelTextColor}
                    fontSize="0.22"
                  >
                    {n.label}
                  </text>
                </g>
              );
            })}
          </svg>
        ) : (
          <div ref={hostRef} className="stage-canvas-host" />
        )}

        {hoveredNode && !use2D && (
          <div
            className="stage-tooltip"
            style={{ left: hoveredNode.x, top: hoveredNode.y }}
            role="status"
          >
            <div style={{ fontWeight: 700, color: hoveredNode.node.color }}>
              {hoveredNode.node.label}
            </div>
            <div style={{ color: "var(--text-secondary)", marginTop: 2 }}>
              {hoveredNode.node.shortDescription}
            </div>
          </div>
        )}

        {selectedAtom && !use2D && (
          <div
            className="stage-tooltip"
            style={{ right: 14, top: 14, left: "auto" }}
            role="status"
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
              <strong style={{ color: "#22d3ee" }}>
                {ELEMENT_NAMES[selectedAtom.atom.element] || selectedAtom.atom.element} ({selectedAtom.atom.element}#{selectedAtom.atom.id})
              </strong>
              <button
                type="button"
                onClick={() => setSelectedAtom(null)}
                style={{ background: "none", border: "none", cursor: "pointer", color: "#94a3b8" }}
                aria-label="Close atom inspector"
              >
                ×
              </button>
            </div>
            <div style={{ color: "var(--text-secondary)", fontSize: "0.72rem", marginTop: 4 }}>
              Coords: ({selectedAtom.atom.x.toFixed(2)}, {selectedAtom.atom.y.toFixed(2)}, {selectedAtom.atom.z.toFixed(2)}) Å
            </div>
            <div style={{ color: "#cbd5e1", fontSize: "0.72rem", marginTop: 2 }}>
              Bonds: {selectedAtom.bondSummary}
            </div>
          </div>
        )}

        {!webglSupported && (
          <div
            style={{
              position: "absolute",
              bottom: 8,
              left: 12,
              fontSize: "0.72rem",
              color: "#fde68a",
              display: "flex",
              alignItems: "center",
              gap: 4,
            }}
          >
            <AlertTriangle size={12} /> WebGL unavailable — using 2D navigation fallback.
          </div>
        )}
      </div>

      {/* Compact Compound Information Strip (Section 5) */}
      <div className="compound-info-strip" aria-label="Selected compound metadata">
        <div className="compound-meta-items">
          <span>
            <strong>{compoundStructure?.canonical_name || selectedCompound?.canonical_name || "No Compound Selected"}</strong>
          </span>
          {compoundStructure && (
            <>
              <span>Formula: <strong>{compoundStructure.formula}</strong></span>
              <span>MW: <strong>{compoundStructure.molecular_weight ?? "N/A"}</strong> g/mol</span>
              <span>CID: <strong>{compoundStructure.pubchem_cid ?? "N/A"}</strong></span>
              <span>ID: <code>{compoundStructure.compound_id}</code></span>
            </>
          )}
        </div>
        <span className={`trust-badge ${compoundStructure?.conformer_available ? "trust-live" : "trust-unavailable"}`}>
          {compoundStructure?.conformer_available ? "3D SDF / Conformer Ready" : "Metadata / No 3D Conformer"}
        </span>
      </div>

      {/* Parallel accessible semantic navigation buttons */}
      <nav className="accessible-node-strip" aria-label="Six research navigation modules">
        {NAV_NODES.map((n) => {
          const isSel = selectedModule === n.id;
          const isRunning = activeModules.includes(n.id) && lifecycleState !== "IDLE";
          return (
            <button
              key={n.id}
              type="button"
              className={`node-chip ${isSel ? "selected" : ""}`}
              onClick={() => onSelectModule(n.id)}
              aria-current={isSel ? "page" : undefined}
              title={n.shortDescription}
            >
              <span className="node-dot" style={{ background: n.color }} />
              <span>{n.label}</span>
              {n.isMockDefault && (
                <span style={{ fontSize: "0.66rem", color: "#fcd34d" }}>[MOCK]</span>
              )}
              {isRunning && (
                <span style={{ fontSize: "0.66rem", color: "#7dd3fc" }}>• active</span>
              )}
            </button>
          );
        })}
      </nav>
    </section>
  );
};
