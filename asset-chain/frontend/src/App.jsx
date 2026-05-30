import { useState, useEffect } from "react";
import { BrowserRouter, Routes, Route } from "react-router-dom";
import { initProvider } from "./services/web3Service";
import Navbar from "./components/Navbar";
import { ToastProvider } from "./components/Toast";
import Dashboard from "./pages/Dashboard";
import RegisterAsset from "./pages/RegisterAsset";
import MyAssets from "./pages/MyAssets";
import AssetDetail from "./pages/AssetDetail";
import Marketplace from "./pages/Marketplace";
import { AlertTriangle, RefreshCw, Link2 } from "lucide-react";

export default function App() {
  const [ready,  setReady]  = useState(false);
  const [error,  setError]  = useState(null);
  const [, setRefresh] = useState(0);

  useEffect(() => {
    initProvider()
      .then(() => setReady(true))
      .catch(e => {
        console.error(e);
        setError("Cannot connect to Hardhat node at localhost:8545. Make sure it is running.");
      });
  }, []);

  /* ── Error state ── */
  if (error) return (
    <div style={{ display: "flex", alignItems: "center", justifyContent: "center", minHeight: "100vh", padding: 20 }}>
      <div className="card" style={{ padding: 36, textAlign: "center", maxWidth: 480 }}>
        <div style={{
          width: 48, height: 48, margin: "0 auto 20px",
          borderRadius: 12, background: "var(--red-dim)",
          display: "flex", alignItems: "center", justifyContent: "center",
          color: "var(--red)",
        }}>
          <AlertTriangle size={22} strokeWidth={2} />
        </div>
        <h2 style={{ marginBottom: 10 }}>Connection Failed</h2>
        <p style={{ color: "var(--text-2)", marginBottom: 20, fontSize: "0.9rem" }}>{error}</p>
        <code style={{
          display: "block", background: "var(--bg-3)", padding: "10px 16px",
          borderRadius: 6, fontSize: "0.84rem", color: "var(--accent)",
          fontFamily: "'JetBrains Mono', monospace", marginBottom: 20,
        }}>
          npx hardhat node
        </code>
        <button onClick={() => window.location.reload()} className="btn btn-primary">
          <RefreshCw size={14} /> Retry Connection
        </button>
      </div>
    </div>
  );

  /* ── Loading state ── */
  if (!ready) return (
    <div style={{ display: "flex", alignItems: "center", justifyContent: "center", minHeight: "100vh" }}>
      <div style={{ textAlign: "center" }}>
        <div style={{
          width: 44, height: 44, margin: "0 auto 16px",
          borderRadius: 11, background: "var(--accent-dim)",
          display: "flex", alignItems: "center", justifyContent: "center",
          color: "var(--accent)", animation: "pulse 1.5s infinite",
        }}>
          <Link2 size={20} />
        </div>
        <p style={{ color: "var(--text-2)", fontSize: "0.92rem" }}>
          Connecting to blockchain…
        </p>
      </div>
    </div>
  );

  return (
    <BrowserRouter>
      <ToastProvider>
        <Navbar onAccountChange={() => setRefresh(r => r + 1)} />
        <Routes>
          <Route path="/"            element={<Dashboard />}     />
          <Route path="/register"    element={<RegisterAsset />} />
          <Route path="/my-assets"   element={<MyAssets />}      />
          <Route path="/asset/:id"   element={<AssetDetail />}   />
          <Route path="/marketplace" element={<Marketplace />}   />
        </Routes>
      </ToastProvider>
    </BrowserRouter>
  );
}
