import { ethers } from "ethers";
import { formatAddress } from "../services/web3Service";
import { ArrowRight, TrendingUp, TrendingDown, Minus } from "lucide-react";

/* ─── Sparkline SVG ──────────────────────────────────────────────── */
function Sparkline({ points, width = 200, height = 48 }) {
  if (!points || points.length < 2) return null;

  const prices = points.map(p => p.price);
  const minP = Math.min(...prices);
  const maxP = Math.max(...prices);
  const range = maxP - minP || 1;

  const xs = points.map((_, i) => (i / (points.length - 1)) * width);
  const ys = points.map(p => height - ((p.price - minP) / range) * (height - 6) - 3);

  const d = xs.map((x, i) => `${i === 0 ? "M" : "L"} ${x.toFixed(1)} ${ys[i].toFixed(1)}`).join(" ");
  const areaD = `${d} L ${xs[xs.length - 1].toFixed(1)} ${height} L ${xs[0].toFixed(1)} ${height} Z`;

  const isUp = prices[prices.length - 1] >= prices[0];
  const stroke = isUp ? "var(--green)" : "var(--red)";
  const fill = isUp ? "rgba(34,197,94,0.08)" : "rgba(239,68,68,0.08)";

  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`}>
      <path d={areaD} fill={fill} />
      <path d={d} fill="none" stroke={stroke} strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
      {xs.map((x, i) => (
        <circle key={i} cx={x} cy={ys[i]} r={i === 0 || i === xs.length - 1 ? 3 : 2}
          fill={stroke} opacity={i === 0 || i === xs.length - 1 ? 1 : 0.5} />
      ))}
    </svg>
  );
}

/* ─── Helper: compute per-account participation ──────────────────── */
function buildAccountMap(history) {
  // account => { address, acquired: {price, idx, ts}, sold: {price, idx, ts}|null }
  const map = new Map();

  history.forEach((record, idx) => {
    const ZERO = "0x0000000000000000000000000000000000000000";
    const priceWei = record.salePrice ?? "0";
    const priceEth = parseFloat(ethers.formatEther(priceWei));
    const ts = Number(record.timestamp);

    // "to" = buyer / new owner
    if (record.to && record.to !== ZERO) {
      const addr = record.to.toLowerCase();
      if (!map.has(addr)) {
        map.set(addr, { address: record.to, acquired: null, sold: null, acquireIdx: null, sellIdx: null });
      }
      const entry = map.get(addr);
      if (!entry.acquired) {
        entry.acquired = { priceEth: idx === 0 ? 0 : priceEth, idx, ts };
        entry.acquireIdx = idx;
      }
    }

    // "from" = seller
    if (record.from && record.from !== ZERO) {
      const addr = record.from.toLowerCase();
      if (!map.has(addr)) {
        map.set(addr, { address: record.from, acquired: null, sold: null, acquireIdx: null, sellIdx: null });
      }
      const entry = map.get(addr);
      if (!entry.sold) {
        entry.sold = { priceEth, idx, ts };
        entry.sellIdx = idx;
      }
    }
  });

  return map;
}

/* ─── Role label helper ──────────────────────────────────────────── */
function RolePill({ role }) {
  const map = {
    first: { cls: "role-first", label: "First Owner" },
    middle: { cls: "role-middle", label: "Intermediate" },
    current: { cls: "role-current", label: "Current Owner" },
    exited: { cls: "role-exited", label: "Previous" },
  };
  const { cls, label } = map[role] || map.exited;
  return <span className={`role-pill ${cls}`}>{label}</span>;
}

/* ─── Main Component ─────────────────────────────────────────────── */
export default function SaleTrajectory({ history }) {
  if (!history || history.length === 0) {
    return (
      <p style={{ color: "var(--text-3)", fontSize: "0.86rem" }}>
        No transaction history available.
      </p>
    );
  }

  const ZERO = "0x0000000000000000000000000000000000000000";

  /* Price trajectory data points (only transfers with a price) */
  const pricePoints = history
    .filter(r => r.salePrice && r.salePrice !== "0")
    .map(r => ({
      price: parseFloat(ethers.formatEther(r.salePrice)),
      ts: Number(r.timestamp),
      label: new Date(Number(r.timestamp) * 1000).toLocaleDateString(),
    }));

  const firstPrice = pricePoints[0]?.price ?? null;
  const lastPrice = pricePoints[pricePoints.length - 1]?.price ?? null;
  const priceChange = firstPrice && lastPrice ? ((lastPrice - firstPrice) / firstPrice) * 100 : null;

  /* Account map */
  const accountMap = buildAccountMap(history);
  const accounts = Array.from(accountMap.values());

  /* Assign roles */
  const totalAccounts = accounts.length;
  accounts.forEach((acc, i) => {
    const isFirst = acc.acquireIdx === 0;
    const isCurrent = !acc.sold;
    if (isFirst && isCurrent) acc.role = "first";   // registered & still owns
    else if (isFirst && !isCurrent) acc.role = "first";
    else if (isCurrent) acc.role = "current";
    else if (i === totalAccounts - 1 && acc.sold) acc.role = "exited";
    else acc.role = "middle";
  });

  const TrendIcon = priceChange === null
    ? Minus
    : priceChange >= 0 ? TrendingUp : TrendingDown;
  const trendColor = priceChange === null
    ? "var(--text-3)"
    : priceChange >= 0 ? "var(--green)" : "var(--red)";

  return (
    <div>
      {/* ── Price Trajectory Chart ── */}
      {pricePoints.length >= 2 && (
        <div className="trajectory-chart" style={{ marginBottom: 24 }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 14 }}>
            <span style={{ fontSize: "0.78rem", fontWeight: 600, color: "var(--text-3)", textTransform: "uppercase", letterSpacing: "0.07em" }}>
              Price Trajectory
            </span>
            <span style={{ display: "flex", alignItems: "center", gap: 5, fontSize: "0.82rem", fontWeight: 600, color: trendColor }}>
              <TrendIcon size={14} />
              {priceChange !== null
                ? `${priceChange >= 0 ? "+" : ""}${priceChange.toFixed(1)}%`
                : "-"
              }
            </span>
          </div>
          <Sparkline points={pricePoints} width={380} height={52} />
          <div style={{ display: "flex", justifyContent: "space-between", marginTop: 8, fontSize: "0.72rem", color: "var(--text-3)" }}>
            <span>{pricePoints[0]?.label}</span>
            <span>{pricePoints[pricePoints.length - 1]?.label}</span>
          </div>
        </div>
      )}

      {/* ── Account-level History Table ── */}
      <div style={{ marginBottom: 8, display: "flex", alignItems: "center", justifyContent: "space-between" }}>
        <span className="section-title" style={{ marginBottom: 0 }}>Account Participation</span>
        <span style={{ fontSize: "0.75rem", color: "var(--text-3)" }}>
          {accounts.length} wallet{accounts.length !== 1 ? "s" : ""}
        </span>
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
        {accounts.map((acc, i) => {
          const paidEth = acc.acquired?.priceEth ?? 0;
          const soldEth = acc.sold?.priceEth ?? null;
          const gainEth = soldEth !== null ? soldEth - paidEth : null;
          const isProfit = gainEth !== null && gainEth >= 0;

          return (
            <div key={acc.address} className="card" style={{ padding: "14px 16px" }}>
              {/* Row 1: address + role */}
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 10 }}>
                <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                  {/* Step number */}
                  <div style={{
                    width: 24, height: 24, borderRadius: "50%",
                    background: "var(--bg-4)", border: "1px solid var(--border-mid)",
                    display: "flex", alignItems: "center", justifyContent: "center",
                    fontSize: "0.7rem", fontWeight: 700, color: "var(--text-3)",
                    flexShrink: 0,
                  }}>
                    {i + 1}
                  </div>
                  <code className="mono" style={{ fontSize: "0.82rem", color: "var(--text-2)" }}>
                    {formatAddress(acc.address)}
                  </code>
                </div>
                <RolePill role={acc.role} />
              </div>

              {/* Row 2: Acquired → Sold */}
              <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
                {/* Acquired */}
                <div style={{
                  flex: 1, minWidth: 110,
                  background: "var(--bg-3)", border: "1px solid var(--border)",
                  borderRadius: var_radius_sm, padding: "8px 12px",
                }}>
                  <div style={{ fontSize: "0.66rem", textTransform: "uppercase", letterSpacing: "0.07em", color: "var(--text-3)", marginBottom: 3 }}>
                    {acc.acquired?.idx === 0 ? "Registered" : "Acquired"}
                  </div>
                  <div style={{ fontSize: "0.9rem", fontWeight: 600, color: "var(--text)" }}>
                    {paidEth === 0 ? "Genesis" : `${paidEth.toFixed(4)} ETH`}
                  </div>
                  {acc.acquired?.ts && (
                    <div style={{ fontSize: "0.68rem", color: "var(--text-3)", marginTop: 2 }}>
                      {new Date(acc.acquired.ts * 1000).toLocaleDateString()}
                    </div>
                  )}
                </div>

                <ArrowRight size={14} color="var(--text-3)" strokeWidth={1.5} />

                {/* Sold / Current */}
                <div style={{
                  flex: 1, minWidth: 110,
                  background: acc.sold ? "var(--bg-3)" : "var(--accent-dim)",
                  border: acc.sold ? "1px solid var(--border)" : "1px solid var(--accent-border)",
                  borderRadius: var_radius_sm, padding: "8px 12px",
                }}>
                  <div style={{ fontSize: "0.66rem", textTransform: "uppercase", letterSpacing: "0.07em", color: acc.sold ? "var(--text-3)" : "var(--accent)", marginBottom: 3 }}>
                    {acc.sold ? "Sold" : "Holds Now"}
                  </div>
                  <div style={{ fontSize: "0.9rem", fontWeight: 600, color: acc.sold ? "var(--text)" : "var(--accent)" }}>
                    {acc.sold ? `${soldEth.toFixed(4)} ETH` : "Current Owner"}
                  </div>
                  {acc.sold?.ts && (
                    <div style={{ fontSize: "0.68rem", color: "var(--text-3)", marginTop: 2 }}>
                      {new Date(acc.sold.ts * 1000).toLocaleDateString()}
                    </div>
                  )}
                </div>

                {/* P/L */}
                {gainEth !== null && (
                  <div style={{
                    minWidth: 90, padding: "8px 12px", borderRadius: var_radius_sm,
                    background: isProfit ? "var(--green-dim)" : "var(--red-dim)",
                    border: `1px solid ${isProfit ? "rgba(34,197,94,0.2)" : "rgba(239,68,68,0.2)"}`,
                    textAlign: "center",
                  }}>
                    <div style={{ fontSize: "0.66rem", textTransform: "uppercase", letterSpacing: "0.07em", color: "var(--text-3)", marginBottom: 3 }}>
                      Net P/L
                    </div>
                    <div style={{ fontSize: "0.9rem", fontWeight: 700, color: isProfit ? "var(--green)" : "var(--red)" }}>
                      {isProfit ? "+" : ""}{gainEth.toFixed(4)} ETH
                    </div>
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>

      {/* ── Chain of custody visual ── */}
      {accounts.length >= 2 && (
        <div style={{ marginTop: 20, padding: "14px 16px", background: "var(--bg-3)", border: "1px solid var(--border)", borderRadius: "var(--radius-md)", overflowX: "auto" }}>
          <div style={{ fontSize: "0.72rem", color: "var(--text-3)", textTransform: "uppercase", letterSpacing: "0.07em", marginBottom: 10 }}>
            Chain of Custody
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "nowrap", minWidth: "max-content" }}>
            {accounts.map((acc, i) => (
              <div key={acc.address} style={{ display: "flex", alignItems: "center", gap: 6 }}>
                <div style={{
                  padding: "4px 10px", borderRadius: "100px",
                  background: acc.role === "current" ? "var(--accent-dim)" : "var(--bg-4)",
                  border: acc.role === "current" ? "1px solid var(--accent-border)" : "1px solid var(--border)",
                  fontSize: "0.75rem", fontWeight: 500,
                  color: acc.role === "current" ? "var(--accent)" : "var(--text-3)",
                  whiteSpace: "nowrap",
                }}>
                  {formatAddress(acc.address)}
                </div>
                {i < accounts.length - 1 && (
                  <ArrowRight size={12} color="var(--text-3)" strokeWidth={1.5} />
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

// Workaround for template literal in inline style
const var_radius_sm = "var(--radius-sm)";
