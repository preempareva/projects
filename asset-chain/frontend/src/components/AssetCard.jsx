import { Car, Home, Hash, User, Calendar, Tag } from "lucide-react";
import { formatAddress } from "../services/web3Service";
import { ethers } from "ethers";
import { getIPFSUrl } from "../services/pinataService";

export default function AssetCard({ asset, metadata, listing, onClick }) {
  const isVehicle = asset.assetType === 0;

  return (
    <div
      className="card"
      onClick={onClick}
      style={{ overflow: "hidden", cursor: onClick ? "pointer" : "default" }}
    >
      {/* Image or accent line */}
      {metadata?.image ? (
        <div style={{
          height: 130, backgroundImage: `url(${getIPFSUrl(metadata.image)})`,
          backgroundSize: "cover", backgroundPosition: "center",
        }} />
      ) : (
        <div style={{
          height: 3,
          background: isVehicle ? "var(--type-vehicle)" : "var(--type-property)",
        }} />
      )}

      <div style={{ padding: 18 }}>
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
              {metadata?.name || `Asset #${asset.id}`}
            </h3>
          </div>
        </div>

        {/* KV rows */}
        <div style={{ display: "flex", flexDirection: "column", gap: 0 }}>
          <div className="kv-row">
            <span className="kv-key" style={{ display: "flex", alignItems: "center", gap: 4 }}>
              <Hash size={10} /> ID
            </span>
            <span className="kv-val mono">{asset.uniqueIdentifier}</span>
          </div>
          <div className="kv-row">
            <span className="kv-key" style={{ display: "flex", alignItems: "center", gap: 4 }}>
              <User size={10} /> Owner
            </span>
            <span className="kv-val mono">{formatAddress(asset.owner)}</span>
          </div>
          {listing?.isActive && (
            <div className="kv-row">
              <span className="kv-key">Listed price</span>
              <span style={{
                fontSize: "0.9rem", fontWeight: 700, color: "var(--accent)",
                fontVariantNumeric: "tabular-nums",
              }}>
                {parseFloat(ethers.formatEther(listing.price)).toFixed(4)} ETH
              </span>
            </div>
          )}
        </div>

        {/* Footer */}
        <div style={{
          display: "flex", justifyContent: "space-between", alignItems: "center",
          paddingTop: 12, marginTop: 4, borderTop: "1px solid var(--border)",
        }}>
          <span style={{ fontSize: "0.74rem", color: "var(--text-3)", display: "flex", alignItems: "center", gap: 4 }}>
            <Calendar size={10} />
            {new Date(asset.registeredAt * 1000).toLocaleDateString()}
          </span>
          {listing?.isActive && <span className="badge badge-active">For Sale</span>}
        </div>
      </div>
    </div>
  );
}
