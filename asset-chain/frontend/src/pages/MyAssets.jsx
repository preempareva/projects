import { useState, useEffect } from "react";
import { Link } from "react-router-dom";
import { Wallet, PlusCircle, Package } from "lucide-react";
import { getAssetsByOwner, getAsset, isAssetListed } from "../services/contractService";
import { fetchFromIPFS } from "../services/pinataService";
import { getCurrentAccount } from "../services/web3Service";
import AssetCard from "../components/AssetCard";

export default function MyAssets() {
  const [assets,  setAssets]  = useState([]);
  const [loading, setLoading] = useState(true);

  async function loadAssets() {
    setLoading(true);
    try {
      const acc = getCurrentAccount();
      const ids = await getAssetsByOwner(acc.address);
      const items = await Promise.all(ids.map(async (id) => {
        const asset = await getAsset(id);
        let metadata = null;
        try { 
          metadata = await fetchFromIPFS(asset.metadataCID); 
        } catch (err) {
          console.error(err);
        }
        const listed = await isAssetListed(id);
        return { asset, metadata, listed };
      }));
      setAssets(items);
    } catch (e) { console.error(e); }
    setLoading(false);
  }

  useEffect(() => { loadAssets(); }, []);

  return (
    <main className="page fade-up">
      <h1 className="page-title">My Assets</h1>
      <p className="page-subtitle">Assets registered under your current wallet account</p>

      {loading ? (
        <div className="grid-3">
          {[1, 2, 3].map(i => <div key={i} className="skeleton" style={{ height: 190 }} />)}
        </div>
      ) : assets.length === 0 ? (
        <div className="card empty">
          <div className="empty-icon"><Package size={22} /></div>
          <h3>No assets yet</h3>
          <p>Register your first vehicle or property on the blockchain.</p>
          <Link to="/register" className="btn btn-primary btn-sm">
            <PlusCircle size={13} /> Register Asset
          </Link>
        </div>
      ) : (
        <div className="grid-3">
          {assets.map(({ asset, metadata, listed }) => (
            <Link key={asset.id} to={`/asset/${asset.id}`} style={{ textDecoration: "none" }}>
              <AssetCard
                asset={asset}
                metadata={metadata}
                listing={listed ? { isActive: true, price: 0 } : null}
              />
            </Link>
          ))}
        </div>
      )}
    </main>
  );
}
