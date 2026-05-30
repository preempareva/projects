import { useState, useEffect } from "react";
import { useParams, useNavigate } from "react-router-dom";
import {
  ArrowLeft, Car, Home, Hash, User, Calendar, FileText,
  MapPin, Gauge, Building2, Bed, Tag, ShoppingCart,
  CheckCircle, Loader2, X, Clock
} from "lucide-react";
import { getAsset, getOwnershipHistory, listForSale, isAssetListed } from "../services/contractService";
import { fetchFromIPFS, getIPFSUrl } from "../services/pinataService";
import { getCurrentAccount, formatAddress, getBalance } from "../services/web3Service";
import OwnershipTimeline from "../components/OwnershipTimeline";
import SaleTrajectory from "../components/SaleTrajectory";
import { useToast } from "../components/Toast";

export default function AssetDetail() {
  const { id } = useParams();
  const navigate = useNavigate();
  const toast = useToast();

  const [asset, setAsset] = useState(null);
  const [metadata, setMetadata] = useState(null);
  const [history, setHistory] = useState([]);
  const [loading, setLoading] = useState(true);
  const [listed, setListed] = useState(false);
  const [showSellModal, setShowSellModal] = useState(false);
  const [sellPrice, setSellPrice] = useState("");
  const [selling, setSelling] = useState(false);
  const [activeTab, setActiveTab] = useState("timeline"); // "timeline" | "trajectory"
  const [ownerBalance, setOwnerBalance] = useState(null); // ETH string

  async function loadAsset() {
    setLoading(true);
    try {
      const a = await getAsset(parseInt(id));
      setAsset(a);
      const h = await getOwnershipHistory(parseInt(id));
      setHistory(h);
      const l = await isAssetListed(parseInt(id));
      setListed(l);
      try { 
        const m = await fetchFromIPFS(a.metadataCID); 
        setMetadata(m); 
      } catch (err) { 
        console.error("No metadata", err); 
      }
      // Fetch owner balance so the sell modal can warn against over-pricing
      try {
        const bal = await getBalance(a.owner);
        setOwnerBalance(bal);
      } catch (err) { 
        console.error("Could not fetch balance", err); 
      }
    } catch (e) {
      console.error(e);
      toast.error("Asset not found");
    }
    setLoading(false);
  }

  useEffect(() => { loadAsset(); }, [id]);

  async function handleSell(e) {
    e.preventDefault();
    const price = parseFloat(sellPrice);
    if (!sellPrice || price <= 0) {
      toast.error("Enter a valid price");
      return;
    }
    // Warn if price >= account balance (buyer won't be able to cover gas)
    const maxSafePrice = ownerBalance ? parseFloat(ownerBalance) * 0.99 : null;
    if (maxSafePrice !== null && price > maxSafePrice) {
      toast.error(`Price exceeds safe limit. Each test account holds ~${parseFloat(ownerBalance).toFixed(0)} ETH - leave room for gas.`);
      return;
    }
    setSelling(true);
    try {
      await listForSale(parseInt(id), sellPrice);
      toast.success("Asset listed for sale");
      setShowSellModal(false);
      setListed(true);
    } catch (err) {
      toast.error(err.reason || err.message);
    }
    setSelling(false);
  }

  const isOwner = asset && getCurrentAccount()?.address?.toLowerCase() === asset.owner?.toLowerCase();
  const isVehicle = asset?.assetType === 0;

  if (loading) return (
    <main className="page">
      <div className="skeleton" style={{ height: 420, borderRadius: 14 }} />
    </main>
  );

  if (!asset) return (
    <main className="page">
      <p style={{ color: "var(--text-2)" }}>Asset not found.</p>
    </main>
  );

  const detailRows = [
    { Icon: Hash, label: "Unique ID", value: asset.uniqueIdentifier, mono: true },
    { Icon: User, label: "Owner", value: formatAddress(asset.owner), mono: true },
    { Icon: Calendar, label: "Registered", value: new Date(asset.registeredAt * 1000).toLocaleString() },
    { Icon: FileText, label: "IPFS CID", value: asset.metadataCID?.slice(0, 26) + "…", mono: true },
    ...(metadata?.location ? [{ Icon: MapPin, label: "Location", value: metadata.location }] : []),
    ...(metadata?.year ? [{ Icon: Calendar, label: "Year", value: metadata.year }] : []),
    ...(metadata?.make ? [{ Icon: Car, label: "Make", value: metadata.make }] : []),
    ...(metadata?.model ? [{ Icon: Gauge, label: "Model", value: metadata.model }] : []),
    ...(metadata?.area ? [{ Icon: Building2, label: "Area", value: metadata.area + " sq ft" }] : []),
    ...(metadata?.bedrooms ? [{ Icon: Bed, label: "Bedrooms", value: metadata.bedrooms }] : []),
  ];

  const tabs = [
    { key: "timeline", label: "Ownership Timeline" },
    { key: "trajectory", label: "Sale Trajectory" },
  ];

  return (
    <main className="page fade-up">
      {/* Back */}
      <button onClick={() => navigate(-1)} className="btn btn-ghost btn-sm" style={{ marginBottom: 20 }}>
        <ArrowLeft size={13} /> Back
      </button>

      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 22, marginBottom: 28 }}>

        {/* ── Left: Asset Info ── */}
        <div className="card" style={{ overflow: "hidden" }}>
          {metadata?.image && (
            <img
              src={getIPFSUrl(metadata.image)} alt="Asset"
              style={{ width: "100%", height: 220, objectFit: "cover", display: "block" }}
            />
          )}

          <div style={{ padding: 24 }}>
            {/* Type + Title */}
            <div style={{ display: "flex", alignItems: "flex-start", gap: 14, marginBottom: 22 }}>
              <div style={{
                width: 44, height: 44, borderRadius: 10, flexShrink: 0,
                background: isVehicle ? "var(--type-vehicle-dim)" : "var(--type-property-dim)",
                display: "flex", alignItems: "center", justifyContent: "center",
                color: isVehicle ? "var(--type-vehicle)" : "var(--type-property)",
              }}>
                {isVehicle
                  ? <Car size={22} strokeWidth={1.8} />
                  : <Home size={22} strokeWidth={1.8} />
                }
              </div>
              <div>
                <span className={`badge ${isVehicle ? "badge-vehicle" : "badge-property"}`}>
                  {isVehicle ? "Vehicle" : "Real Estate"}
                </span>
                <h1 style={{ fontSize: "1.3rem", marginTop: 6 }}>
                  {metadata?.name || `Asset #${asset.id}`}
                </h1>
              </div>
            </div>

            {/* Detail rows */}
            {detailRows.map(({ Icon, label, value, mono }, i) => (
              <div className="kv-row" key={i}>
                <span className="kv-key" style={{ display: "flex", alignItems: "center", gap: 5 }}>
                  <Icon size={11} /> {label}
                </span>
                <span className={`kv-val${mono ? " mono" : ""}`}>{value}</span>
              </div>
            ))}

            {/* Description */}
            {metadata?.description && (
              <div style={{
                marginTop: 16, padding: 13,
                background: "var(--bg-3)", borderRadius: 8,
                fontSize: "0.86rem", color: "var(--text-2)", lineHeight: 1.65,
              }}>
                {metadata.description}
              </div>
            )}

            {/* Actions */}
            <div style={{ marginTop: 20 }}>
              {isOwner && !listed && (
                <button
                  onClick={() => setShowSellModal(true)}
                  className="btn btn-primary"
                  style={{ width: "100%" }}
                >
                  <ShoppingCart size={15} /> List for Sale
                </button>
              )}
              {listed && (
                <div style={{
                  display: "flex", alignItems: "center", gap: 8, padding: "10px 14px",
                  background: "var(--green-dim)", border: "1px solid rgba(34,197,94,0.2)",
                  borderRadius: 8, fontSize: "0.86rem", color: "var(--green)", fontWeight: 500,
                }}>
                  <CheckCircle size={14} /> Currently listed for sale
                </div>
              )}
            </div>
          </div>
        </div>

        {/* ── Right: History Tabs ── */}
        <div className="card" style={{ overflow: "hidden" }}>
          {/* Tab header */}
          <div style={{
            display: "flex",
            borderBottom: "1px solid var(--border)",
          }}>
            {tabs.map(({ key, label }) => (
              <button
                key={key}
                onClick={() => setActiveTab(key)}
                style={{
                  flex: 1, padding: "13px 16px",
                  background: "none", border: "none", cursor: "pointer",
                  fontSize: "0.83rem", fontWeight: 600,
                  color: activeTab === key ? "var(--text)" : "var(--text-3)",
                  borderBottom: activeTab === key ? "2px solid var(--accent)" : "2px solid transparent",
                  marginBottom: -1,
                  transition: "color 0.15s ease",
                }}
              >
                {label}
              </button>
            ))}
          </div>

          <div style={{ padding: 22, overflowY: "auto", maxHeight: 560 }}>
            {activeTab === "timeline" && <OwnershipTimeline history={history} />}
            {activeTab === "trajectory" && <SaleTrajectory history={history} />}
          </div>
        </div>
      </div>

      {/* ── Sell Modal ── */}
      {showSellModal && (
        <div className="modal-overlay" onClick={() => setShowSellModal(false)}>
          <div className="modal-box" onClick={e => e.stopPropagation()}>
            <button className="modal-close" onClick={() => setShowSellModal(false)}>
              <X size={16} />
            </button>
            <h3>List Asset for Sale</h3>
            <p style={{ color: "var(--text-2)", marginBottom: 22, fontSize: "0.88rem" }}>
              Set your asking price in ETH. Ownership is transferred on purchase.
            </p>
            <form onSubmit={handleSell}>
              {/* Balance info banner */}
              {ownerBalance && (
                <div style={{
                  display: "flex", alignItems: "center", justifyContent: "space-between",
                  padding: "8px 12px", marginBottom: 14,
                  background: "var(--bg-3)", border: "1px solid var(--border)",
                  borderRadius: "var(--radius-sm)", fontSize: "0.8rem",
                }}>
                  <span style={{ color: "var(--text-3)" }}>Your balance</span>
                  <span style={{ fontWeight: 600, color: "var(--text)", fontFamily: "monospace" }}>
                    {parseFloat(ownerBalance).toFixed(4)} ETH
                  </span>
                </div>
              )}
              <div className="form-group" style={{ marginBottom: 6 }}>
                <label className="form-label">Price (ETH)</label>
                <input
                  className="form-input"
                  type="number" step="0.001" min="0.001"
                  placeholder="e.g. 1.5"
                  value={sellPrice}
                  onChange={e => setSellPrice(e.target.value)}
                  required
                />
              </div>
              {/* Live over-price warning */}
              {ownerBalance && sellPrice && parseFloat(sellPrice) > parseFloat(ownerBalance) * 0.99 && (
                <div style={{
                  display: "flex", alignItems: "flex-start", gap: 8, padding: "8px 12px",
                  background: "var(--red-dim)", border: "1px solid rgba(239,68,68,0.25)",
                  borderRadius: "var(--radius-sm)", marginBottom: 14, fontSize: "0.8rem", color: "var(--red)",
                }}>
                  <span style={{ fontWeight: 600, flexShrink: 0 }}>Warning:</span>
                  Price exceeds the buyer's available balance (~{parseFloat(ownerBalance).toFixed(0)} ETH).
                  No account will be able to purchase this asset.
                </div>
              )}
              {!ownerBalance || !sellPrice ? <div style={{ marginBottom: 12 }} /> : null}
              <div style={{ display: "flex", gap: 10 }}>
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => setShowSellModal(false)}
                  style={{ flex: 1 }}
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="btn btn-primary"
                  disabled={selling}
                  style={{ flex: 1 }}
                >
                  {selling
                    ? <><Loader2 size={14} style={{ animation: "spin 1s linear infinite" }} /> Listing…</>
                    : "Confirm Listing"
                  }
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </main>
  );
}
