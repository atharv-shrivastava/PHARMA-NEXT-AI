import React, { useEffect, useState } from "react";
import { Activity, CheckCircle2, AlertTriangle, Loader2, RefreshCw } from "lucide-react";
import { fetchProviderStatuses, ProviderStatusEntry, runLiveProviderTests } from "../api";

interface ProviderStatusPanelProps {
  defaultCompound?: string;
}

export const ProviderStatusPanel: React.FC<ProviderStatusPanelProps> = ({ defaultCompound = "" }) => {
  const [providers, setProviders] = useState<ProviderStatusEntry[]>([]);
  const [testCompound, setTestCompound] = useState(defaultCompound || "Caffeine");
  const [testing, setTesting] = useState(false);

  useEffect(() => {
    if (defaultCompound) setTestCompound(defaultCompound);
  }, [defaultCompound]);

  useEffect(() => {
    fetchProviderStatuses().then(setProviders).catch(() => {});
  }, []);

  const handleRunTest = async () => {
    const q = testCompound.trim() || "Caffeine";
    setTesting(true);
    try {
      const updated = await runLiveProviderTests(q);
      setProviders(updated);
    } finally {
      setTesting(false);
    }
  };

  return (
    <div style={{ maxWidth: 1280, margin: "0 auto", padding: "18px 22px 40px", display: "flex", flexDirection: "column", gap: 14 }}>
      <div className="record-card" style={{ padding: 16 }}>
        <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: 10 }}>
          <div>
            <h2 style={{ margin: 0, fontSize: "1.1rem", display: "flex", alignItems: "center", gap: 8 }}>
              <Activity size={18} color="var(--accent-primary)" />
              External API Integration Status
            </h2>
            <div style={{ fontSize: "0.8rem", color: "var(--text-secondary)", marginTop: 2 }}>
              Providers are marked <strong>CONNECTED</strong> only after a real live request against their documented endpoint succeeds.
            </div>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <input
              type="text"
              className="workspace-select"
              style={{ borderRadius: 8, padding: "7px 10px" }}
              value={testCompound}
              onChange={(e) => setTestCompound(e.target.value)}
              placeholder="Test compound (e.g. Caffeine)"
              aria-label="Compound to test APIs with"
            />
            <button
              type="button"
              className="send-btn"
              disabled={testing}
              onClick={() => void handleRunTest()}
            >
              {testing ? <Loader2 size={14} /> : <RefreshCw size={14} />}
              {testing ? "Testing Live APIs..." : "Run Live API Check"}
            </button>
          </div>
        </div>
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(320px, 1fr))", gap: 12 }}>
        {providers.map((p) => (
          <div key={p.provider_id} className="record-card">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
              <strong style={{ fontSize: "0.86rem" }}>{p.provider_name}</strong>
              <span
                className={`trust-badge ${
                  p.status === "connected"
                    ? "trust-live"
                    : p.status === "untested"
                    ? "trust-mock"
                    : "trust-unavailable"
                }`}
              >
                {p.status === "connected" ? <CheckCircle2 size={11} /> : <AlertTriangle size={11} />}
                {p.status}
              </span>
            </div>
            <div style={{ fontSize: "0.75rem", color: "var(--text-secondary)" }}>
              Category: <strong>{p.category}</strong> • Configured: {p.configured ? "Yes" : "Credentials missing"}
            </div>
            <div style={{ fontSize: "0.72rem", color: "var(--text-muted)", wordBreak: "break-all" }}>
              Endpoint: <code>{p.endpoint}</code>
            </div>
            <div style={{ fontSize: "0.72rem", color: "var(--text-secondary)" }}>
              Last Success: {p.last_success ? p.last_success.slice(0, 19).replace("T", " ") : "Not tested yet"}
            </div>
            {p.error_message && (
              <div style={{ fontSize: "0.74rem", color: "var(--accent-rose)" }}>
                Error: {p.error_message}
              </div>
            )}
            {p.attribution && (
              <div style={{ fontSize: "0.71rem", color: "var(--text-muted)" }}>
                {p.attribution}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
};
