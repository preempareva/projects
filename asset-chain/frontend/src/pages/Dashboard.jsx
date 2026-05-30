import { useState, useEffect } from "react";
import { Link } from "react-router-dom";
import { Package, ShoppingBag, Handshake, TrendingUp, PlusCircle, Store, ArrowRight, Activity } from "lucide-react";
import { getActiveListings, getAccountStats, getAsset, getAssetsByOwner } from "../services/contractService";
import { formatEther, getCurrentAccount } from "../services/web3Service";
import AssetCard from "../components/AssetCard";

export default function Dashboard() {
  const [stats, setStats] = useState({ totalAssets: 0, activeListings: 0, totalSales: 0, totalVolume: "0" });
  const [recentAssets, setRecentAssets] = useState([]);
  const [loading, setLoading] = useState(true);
  
  const currentAccount = getCurrentAccount()?.address;

  async function loadData() {
    setLoading(true);
    try {
      const acc = getCurrentAccount()?.address;
      if (!acc) return;
      
      const [ownerAssetIds, allActiveListings, accountStats] = await Promise.all([
        getAssetsByOwner(acc), 
        getActiveListings(), 
        getAccountStats(acc)
      ]);
      
      const userActiveListings = allActiveListings.filter(l => l.seller.toLowerCase() === acc.toLowerCase());
      
      setStats({
        totalAssets: ownerAssetIds.length,
        activeListings: userActiveListings.length,
        totalSales: accountStats.totalSales,
        totalVolume: accountStats.totalVolume,
      });
      
      const recent = [];
      const count = Math.min(ownerAssetIds.length, 6);
      // Fetch the last 6 assets owned by the user
      for (let i = ownerAssetIds.length - 1; i >= ownerAssetIds.length - count && i >= 0; i--) {
        try { 
          recent.push(await getAsset(ownerAssetIds[i])); 
        } catch (err) { 
          console.error(err);
        }
      }
      setRecentAssets(recent);
    } catch (e) { console.error(e); }
    setLoading(false);
  }

  useEffect(() => { 
    if (currentAccount) {
      loadData(); 
    }
  }, [currentAccount]);

  const statDefs = [
    { label: "My Assets", value: stats.totalAssets, Icon: Package, color: "var(--accent)", bg: "var(--accent-dim)" },
    { label: "Active Listings", value: stats.activeListings, Icon: ShoppingBag, color: "var(--green)", bg: "var(--green-dim)" },
    { label: "Completed Sales", value: stats.totalSales, Icon: Handshake, color: "var(--amber)", bg: "var(--amber-dim)" },
    {
      label: "Volume (ETH)",
      value: stats.totalVolume !== "0" ? formatEther(stats.totalVolume) : "0",
      Icon: TrendingUp,
      color: "var(--type-vehicle)",
      bg: "var(--type-vehicle-dim)",
    },
  ];

  return (
    <main className="page fade-up">
      {/* Page header */}
      <div style={{ marginBottom: 32 }}>
        <h1 className="page-title">Registry Dashboard</h1>
        <p className="page-subtitle">Decentralized physical asset registry and marketplace on Ethereum</p>
      </div>

      {/* Stats */}
      <div className="grid-4" style={{ marginBottom: 32 }}>
        {statDefs.map(({ label, value, Icon, color, bg }, i) => (
          <div key={i} className="card stat-block">
            <div className="stat-block-icon" style={{ background: bg }}>
              <Icon size={17} color={color} strokeWidth={1.8} />
            </div>
            <div className="stat-block-value">{loading ? "-" : value}</div>
            <div className="stat-block-label">{label}</div>
          </div>
        ))}
      </div>

      {/* Actions */}
      <div style={{ display: "flex", gap: 10, marginBottom: 36 }}>
        <Link to="/register" className="btn btn-primary">
          <PlusCircle size={15} /> Register Asset
        </Link>
        <Link to="/marketplace" className="btn btn-secondary">
          <Store size={15} /> Browse Marketplace
        </Link>
      </div>

      {/* Recent */}
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 16 }}>
        <h2 style={{ fontSize: "1rem", fontWeight: 600 }}>Recent Registrations</h2>
        <Link
          to="/my-assets"
          style={{ fontSize: "0.82rem", color: "var(--text-2)", display: "flex", alignItems: "center", gap: 4 }}
        >
          View all <ArrowRight size={13} />
        </Link>
      </div>

      {loading ? (
        <div className="grid-3">
          {[1, 2, 3].map(i => <div key={i} className="skeleton" style={{ height: 190 }} />)}
        </div>
      ) : recentAssets.length === 0 ? (
        <div className="card empty">
          <div className="empty-icon"><Package size={22} /></div>
          <h3>No assets registered yet</h3>
          <p>Register the first asset to get started.</p>
          <Link to="/register" className="btn btn-primary btn-sm">
            <PlusCircle size={13} /> Register
          </Link>
        </div>
      ) : (
        <div className="grid-3">
          {recentAssets.map(a => <AssetCard key={a.id} asset={a} />)}
        </div>
      )}

      {/* Network banner */}
      <div className="card" style={{ padding: "12px 18px", marginTop: 32, display: "flex", alignItems: "center", gap: 10 }}>
        <Activity size={13} color="var(--green)" />
        <p style={{ color: "var(--text-3)", fontSize: "0.8rem" }}>
          Connected to{" "}
          <span style={{ color: "var(--text-2)", fontFamily: "monospace" }}>localhost:8545</span>
          {" "}&mdash; Hardhat Network &mdash; Chain ID 31337
        </p>
      </div>
    </main>
  );
}
