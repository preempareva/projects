import { formatAddress, formatEther } from "../services/web3Service";
import { ArrowRight, Coins, FileSignature, RefreshCw } from "lucide-react";

export default function OwnershipTimeline({ history }) {
  if (!history || history.length === 0) {
    return (
      <p style={{ color: "var(--text-3)", fontSize: "0.86rem" }}>
        No ownership history available.
      </p>
    );
  }

  const ZERO = "0x0000000000000000000000000000000000000000";

  return (
    <div style={{ display: "flex", flexDirection: "column" }}>
      {history.map((record, i) => {
        const isRegistration = record.from === ZERO;
        const hasSalePrice = record.salePrice && record.salePrice !== "0";

        return (
          <div key={i} style={{ display: "flex", gap: 14 }}>
            {/* Dot + connector */}
            <div style={{ display: "flex", flexDirection: "column", alignItems: "center", width: 18, flexShrink: 0 }}>
              <div style={{
                width: 12, height: 12, borderRadius: "50%", flexShrink: 0, marginTop: 3,
                background: isRegistration ? "var(--green)" : "var(--accent)",
                boxShadow: isRegistration
                  ? "0 0 6px rgba(34,197,94,0.5)"
                  : "0 0 6px rgba(14,165,233,0.4)",
              }} />
              {i < history.length - 1 && (
                <div style={{
                  width: 1, flex: 1, minHeight: 16,
                  background: "var(--border)", margin: "3px 0",
                }} />
              )}
            </div>

            {/* Card */}
            <div className="card" style={{ flex: 1, padding: "12px 14px", marginBottom: 10 }}>
              {/* Header row */}
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
                <div style={{ display: "flex", alignItems: "center", gap: 7, fontSize: "0.8rem", fontWeight: 600, color: "var(--text)" }}>
                  {isRegistration
                    ? <FileSignature size={12} color="var(--green)" strokeWidth={2} />
                    : <RefreshCw size={12} color="var(--accent)" strokeWidth={2} />
                  }
                  {isRegistration ? "Registration" : `Transfer #${i}`}
                </div>
                <span style={{ fontSize: "0.7rem", color: "var(--text-3)" }}>
                  {new Date(record.timestamp * 1000).toLocaleString()}
                </span>
              </div>

              {/* From / To */}
              <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
                <div>
                  <div style={{ fontSize: "0.65rem", color: "var(--text-3)", textTransform: "uppercase", letterSpacing: "0.07em", marginBottom: 2 }}>
                    From
                  </div>
                  <code style={{ fontSize: "0.8rem", color: "var(--text-2)" }}>
                    {isRegistration ? "Genesis" : formatAddress(record.from)}
                  </code>
                </div>
                <ArrowRight size={12} color="var(--text-3)" strokeWidth={1.5} />
                <div>
                  <div style={{ fontSize: "0.65rem", color: "var(--text-3)", textTransform: "uppercase", letterSpacing: "0.07em", marginBottom: 2 }}>
                    To
                  </div>
                  <code style={{ fontSize: "0.8rem", color: "var(--text)" }}>
                    {formatAddress(record.to)}
                  </code>
                </div>
                {hasSalePrice && (
                  <div style={{ marginLeft: "auto" }}>
                    <div style={{ fontSize: "0.65rem", color: "var(--text-3)", textTransform: "uppercase", letterSpacing: "0.07em", marginBottom: 2 }}>
                      Price
                    </div>
                    <div style={{ display: "flex", alignItems: "center", gap: 5, fontSize: "0.86rem", fontWeight: 700, color: "var(--accent)" }}>
                      <Coins size={12} />
                      {formatEther(record.salePrice)} ETH
                    </div>
                  </div>
                )}
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
}
