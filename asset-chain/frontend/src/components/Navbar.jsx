import { useState, useEffect } from "react";
import { Link, useLocation } from "react-router-dom";
import { LayoutDashboard, PlusSquare, Wallet, ShoppingBag, Menu, X, Coins, ChevronDown } from "lucide-react";
import { getAccounts, getCurrentAccount, setCurrentAccount, getBalance, formatAddress } from "../services/web3Service";

export default function Navbar({ onAccountChange }) {
  const location = useLocation();
  const [accounts, setAccounts] = useState([]);
  const [current, setCurrent] = useState(null);
  const [balance, setBalanceState] = useState("0");
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    const accs = getAccounts();
    setAccounts(accs);
    setCurrent(getCurrentAccount());
  }, []);

  useEffect(() => {
    if (current) getBalance(current.address).then(setBalanceState);
  }, [current]);

  const handleAccountChange = async (e) => {
    const idx = parseInt(e.target.value);
    const acc = setCurrentAccount(idx);
    setCurrent(acc);
    const bal = await getBalance(acc.address);
    setBalanceState(bal);
    onAccountChange?.(acc);
  };

  const navLinks = [
    { to: "/", label: "Dashboard", Icon: LayoutDashboard },
    { to: "/register", label: "Register", Icon: PlusSquare },
    { to: "/my-assets", label: "My Assets", Icon: Wallet },
    { to: "/marketplace", label: "Marketplace", Icon: ShoppingBag },
  ];

  return (
    <header style={s.header}>
      <nav style={s.nav}>
        {/* Logo */}
        <Link to="/" style={s.logo}>
          <span style={s.logoMark}>AC</span>
          <span style={s.logoName}>AssetChain</span>
        </Link>

        {/* Links */}
        <div style={{ ...s.links, ...(menuOpen ? s.linksOpen : {}) }}>
          {navLinks.map(({ to, label, Icon }) => {
            const active = location.pathname === to;
            return (
              <Link
                key={to} to={to}
                style={{ ...s.link, ...(active ? s.linkActive : {}) }}
                onClick={() => setMenuOpen(false)}
              >
                <Icon size={14} strokeWidth={active ? 2.2 : 1.8} />
                {label}
              </Link>
            );
          })}
        </div>

        {/* Wallet area */}
        <div style={s.wallet}>
          <div style={s.balancePill}>
            <Coins size={12} color="var(--accent)" />
            <span style={{ fontWeight: 600, fontSize: "0.85rem", color: "var(--text)", fontVariantNumeric: "tabular-nums" }}>
              {parseFloat(balance).toFixed(2)}
            </span>
            <span style={{ fontSize: "0.7rem", color: "var(--text-3)", fontWeight: 600 }}>ETH</span>
          </div>

          <div style={s.selectWrap}>
            <select
              id="account-selector"
              value={current?.index ?? 0}
              onChange={handleAccountChange}
              style={s.select}
            >
              {accounts.map(a => (
                <option key={a.index} value={a.index}>
                  Acct #{a.index} - {formatAddress(a.address)}
                </option>
              ))}
            </select>
            <ChevronDown size={12} style={{ position: "absolute", right: 10, top: "50%", transform: "translateY(-50%)", pointerEvents: "none", color: "var(--text-3)" }} />
          </div>
        </div>

        {/* Hamburger */}
        <button style={s.hamburger} onClick={() => setMenuOpen(!menuOpen)} aria-label="Toggle menu">
          {menuOpen ? <X size={18} /> : <Menu size={18} />}
        </button>
      </nav>
    </header>
  );
}

const s = {
  header: {
    position: "sticky", top: 0, zIndex: 100,
    background: "rgba(8,8,11,0.92)",
    backdropFilter: "blur(16px)",
    borderBottom: "1px solid var(--border)",
  },
  nav: {
    maxWidth: 1200, margin: "0 auto", padding: "0 24px",
    height: 56, display: "flex", alignItems: "center", gap: 8,
  },
  logo: {
    display: "flex", alignItems: "center", gap: 9,
    textDecoration: "none", marginRight: 16, flexShrink: 0,
  },
  logoMark: {
    width: 28, height: 28, borderRadius: 6,
    background: "var(--accent)", color: "#fff",
    display: "flex", alignItems: "center", justifyContent: "center",
    fontSize: "0.68rem", fontWeight: 800, letterSpacing: "0.03em",
    flexShrink: 0,
  },
  logoName: {
    fontWeight: 700, fontSize: "0.95rem", color: "var(--text)", letterSpacing: "-0.01em",
  },
  links: { display: "flex", gap: 2, flex: 1 },
  linksOpen: {},
  link: {
    padding: "6px 11px", borderRadius: 6,
    fontSize: "0.83rem", fontWeight: 500,
    color: "var(--text-2)", textDecoration: "none",
    display: "flex", alignItems: "center", gap: 6,
    transition: "all 0.15s ease",
  },
  linkActive: {
    color: "var(--text)",
    background: "var(--bg-3)",
  },
  wallet: { display: "flex", alignItems: "center", gap: 8, marginLeft: "auto" },
  balancePill: {
    display: "flex", alignItems: "center", gap: 5,
    padding: "5px 11px",
    background: "var(--bg-3)",
    border: "1px solid var(--border)",
    borderRadius: 6,
  },
  selectWrap: { position: "relative", display: "flex", alignItems: "center" },
  select: {
    padding: "5px 30px 5px 11px",
    background: "var(--bg-3)",
    border: "1px solid var(--border)",
    borderRadius: 6, color: "var(--text-2)",
    fontSize: "0.8rem", fontFamily: "'Inter', sans-serif",
    outline: "none", cursor: "pointer",
    appearance: "none", WebkitAppearance: "none",
    maxWidth: 200,
  },
  hamburger: {
    display: "none", background: "none", border: "none",
    color: "var(--text-2)", cursor: "pointer", padding: 6,
  },
};
