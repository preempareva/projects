import { useState, useEffect } from "react";
import { Link } from "react-router-dom";
import { ethers } from "ethers";
import { Store, Car, Home, Package, MapPin, User, Hash, ShoppingCart, Eye, Loader2, SlidersHorizontal } from "lucide-react";
import { getActiveListings, getAsset, buyAsset } from "../services/contractService";
import { fetchFromIPFS } from "../services/pinataService";
import { getCurrentAccount, formatAddress } from "../services/web3Service";
import { useToast } from "../components/Toast";

export default function Marketplace() {
  const [listings, setListings] = useState([]);
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState("all");
  const [buying, setBuying] = useState(null);
  const toast = useToast();

  useEffect(() => { loadListings(); }, []);

  async function loadListings() {
    setLoading(true);
    try {
      const active = await getActiveListings();
      const enriched = await Promise.all(active.map(async (l) => {
        const asset = await getAsset(l.assetId);
        let metadata = null;
        try { 
          metadata = await fetchFromIPFS(asset.metadataCID); 
        } catch (err) {
          console.error(err);
        }
        return { ...l, asset, metadata };
      }));
      setListings(enriched);
    } catch (e) { console.error(e); }
    setLoading(false);
  }

  async function handleBuy(listing) {
    const acc = getCurrentAccount();
    if (acc.address.toLowerCase() === listing.seller.toLowerCase()) {
      toast.error("You cannot purchase your own listing.");
      return;
    }
    setBuying(listing.listingId);
    try {
      toast.info("Submitting transaction…");
      await buyAsset(listing.listingId, listing.price);
      toast.success("Purchase complete - ownership transferred.");
      loadListings();
    } catch (err) {
      toast.error(err.reason || err.message);
    }
    setBuying(null);
  }

  const filtered = filter === "all"
    ? listings
    : listings.filter(l => l.asset.assetType === (filter === "vehicle" ? 0 : 1));

  const filters = [
    { key: "all", label: "All", Icon: Package },
    { key: "vehicle", label: "Vehicles", Icon: Car },
    { key: "property", label: "Properties", Icon: Home },
  ];

  return (
    <main className="page fade-up">
      <div style={{ marginBottom: 28 }}>
        <h1 className="page-title">Marketplace</h1>
        <p className="page-subtitle">Browse and purchase verified on-chain assets</p>
      </div>

      {/* Filters */}
      <div className="filter-bar">
        <SlidersHorizontal size={14} color="var(--text-3)" style={{ marginRight: 2 }} />
        {filters.map(({ key, label, Icon }) => (
          <button
            key={key}
            onClick={() => setFilter(key)}
            className={filter === key ? "btn btn-primary btn-sm" : "btn btn-secondary btn-sm"}
          >
            <Icon size={12} /> {label}
          </button>
        ))}
        <span className="filter-count">
          {filtered.length} result{filtered.length !== 1 ? "s" : ""}
        </span>
      </div>

      {/* Grid */}
      {loading ? (
        <div className="grid-3">
          {[1, 2, 3].map(i => (
            <div key={i} className="skeleton" style={{ height: 290 }} />
          ))}
        </div>
      ) : filtered.length === 0 ? (
        <div className="card empty">
          <div className="empty-icon"><Store size={22} /></div>
          <h3>No listings found</h3>
          <p>Check back later or register and list your own assets.</p>
        </div>
      ) : (
        <div className="grid-3">
          {filtered.map(l => {
            const isVehicle = l.asset.assetType === 0;
            const isOwn = getCurrentAccount()?.address?.toLowerCase() === l.seller.toLowerCase();
            const priceEth = parseFloat(ethers.formatEther(l.price)).toFixed(4);

            return (
              <div key={l.listingId} className="card" style={{ overflow: "hidden" }}>
                {/* Type stripe */}
                <div style={{
                  height: 3,
                  background: isVehicle ? "var(--type-vehicle)" : "var(--type-property)",
                }} />

                <div style={{ padding: 20 }}>
                  {/* Header */}
                  <div style={{ display: "flex", alignItems: "flex-start", gap: 12, marginBottom: 14 }}>
                    <div style={{
                      width: 36, height: 36, borderRadius: 8, flexShrink: 0,
                      background: isVehicle ? "var(--type-vehicle-dim)" : "var(--type-property-dim)",
                      display: "flex", alignItems: "center", justifyContent: "center",
                      color: isVehicle ? "var(--type-vehicle)" : "var(--type-property)",
                    }}>
                      {isVehicle
                        ? <Car size={18} strokeWidth={1.8} />
                        : <Home size={18} strokeWidth={1.8} />
                      }
                    </div>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <span className={`badge ${isVehicle ? "badge-vehicle" : "badge-property"}`}>
                        {isVehicle ? "Vehicle" : "Real Estate"}
                      </span>
                      <h3 style={{ fontSize: "0.95rem", marginTop: 5, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                        {l.metadata?.name || `Asset #${l.assetId}`}
                      </h3>
                    </div>
                  </div>

                  {/* Meta */}
                  <div style={{ display: "flex", flexDirection: "column", gap: 0, marginBottom: 14 }}>
                    <div className="kv-row">
                      <span className="kv-key" style={{ display: "flex", alignItems: "center", gap: 4 }}>
                        <Hash size={10} /> ID
                      </span>
                      <span className="kv-val mono">{l.asset.uniqueIdentifier}</span>
                    </div>
                    <div className="kv-row">
                      <span className="kv-key" style={{ display: "flex", alignItems: "center", gap: 4 }}>
                        <User size={10} /> Seller
                      </span>
                      <span className="kv-val mono">{formatAddress(l.seller)}</span>
                    </div>
                    {l.metadata?.location && (
                      <div className="kv-row">
                        <span className="kv-key" style={{ display: "flex", alignItems: "center", gap: 4 }}>
                          <MapPin size={10} /> Location
                        </span>
                        <span className="kv-val">{l.metadata.location}</span>
                      </div>
                    )}
                  </div>

                  {/* Price */}
                  <div className="price-block" style={{ marginBottom: 14 }}>
                    <div className="price-block-label">Asking Price</div>
                    <div className="price-block-value">{priceEth} ETH</div>
                  </div>

                  {/* Actions */}
                  <div style={{ display: "flex", gap: 8 }}>
                    <Link to={`/asset/${l.assetId}`} className="btn btn-secondary btn-sm" style={{ flex: 1 }}>
                      <Eye size={13} /> Details
                    </Link>
                    {!isOwn && (
                      <button
                        onClick={() => handleBuy(l)}
                        className="btn btn-primary btn-sm"
                        disabled={buying === l.listingId}
                        style={{ flex: 1 }}
                      >
                        {buying === l.listingId
                          ? <><Loader2 size={12} style={{ animation: "spin 1s linear infinite" }} /> Buying…</>
                          : <><ShoppingCart size={12} /> Buy Now</>
                        }
                      </button>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </main>
  );
}
