import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Car, Home, PlusCircle, Loader2, Upload } from "lucide-react";
import { registerAsset } from "../services/contractService";
import { uploadJSON, uploadFile } from "../services/pinataService";
import { useToast } from "../components/Toast";

function Field({ label, children }) {
  return (
    <div className="form-group">
      <label className="form-label">{label}</label>
      {children}
    </div>
  );
}

export default function RegisterAsset() {
  const navigate   = useNavigate();
  const toast      = useToast();
  const [assetType,   setAssetType]   = useState(0);
  const [submitting,  setSubmitting]  = useState(false);
  const [form, setForm] = useState({
    name: "", uniqueId: "", description: "", location: "",
    year: "", make: "", model: "", area: "", bedrooms: "",
  });
  const [file, setFile] = useState(null);

  const update = (k, v) => setForm(f => ({ ...f, [k]: v }));

  async function handleSubmit(e) {
    e.preventDefault();
    setSubmitting(true);
    try {
      let fileURL = "";
      if (file) {
        toast.info("Uploading document to IPFS...");
        fileURL = await uploadFile(file);
      }
      
      const meta = {
        name: form.name,
        description: form.description,
        location: form.location,
        image: fileURL,
        attributes: assetType === 0 
          ? [
              { trait_type: "Year", value: form.year },
              { trait_type: "Make", value: form.make },
              { trait_type: "Model", value: form.model }
            ]
          : [
              { trait_type: "Area", value: form.area },
              { trait_type: "Bedrooms", value: form.bedrooms }
            ]
      };
      
      toast.info("Uploading metadata to IPFS...");
      const cid = await uploadJSON(meta);
      
      toast.info("Confirm transaction in your wallet...");
      const assetId = await registerAsset(assetType, form.uniqueId, cid);
      
      toast.success("Asset registered successfully!");
      navigate(`/asset/${assetId}`);
    } catch (err) {
      console.error(err);
      toast.error(err.reason || err.message || "Registration failed.");
    }
    setSubmitting(false);
  }

  return (
    <main className="page-sm fade-up" style={{ paddingTop: 32 }}>
      <h1 className="page-title">Register Asset</h1>
      <p className="page-subtitle">Record a vehicle or property permanently on-chain</p>

      <div className="card" style={{ padding: 28 }}>
        {/* Asset type toggle */}
        <div style={{ display: "flex", gap: 10, marginBottom: 26 }}>
          {[
            { v: 0, Icon: Car,  label: "Vehicle"     },
            { v: 1, Icon: Home, label: "Real Estate"  },
          ].map(({ v, Icon, label }) => (
            <button
              key={v}
              onClick={() => setAssetType(v)}
              className={assetType === v ? "btn btn-primary" : "btn btn-secondary"}
              style={{ flex: 1, padding: "12px 18px" }}
            >
              <Icon size={16} /> {label}
            </button>
          ))}
        </div>

        <div className="divider" />

        <form onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: 16, marginTop: 18 }}>
          <Field label="Asset Name *">
            <input
              className="form-input"
              placeholder={assetType === 0 ? "e.g. 2024 Toyota Land Cruiser" : "e.g. 3BHK Apartment, Bandra"}
              value={form.name}
              onChange={e => update("name", e.target.value)}
              required
            />
          </Field>

          <Field label={assetType === 0 ? "VIN Number *" : "Survey / Plot Number *"}>
            <input
              className="form-input"
              placeholder={assetType === 0 ? "e.g. WBA7E2C55JG123456" : "e.g. SUR-MH-2024-0051"}
              value={form.uniqueId}
              onChange={e => update("uniqueId", e.target.value)}
              required
            />
          </Field>

          <Field label="Location">
            <input
              className="form-input"
              placeholder="City, State"
              value={form.location}
              onChange={e => update("location", e.target.value)}
            />
          </Field>

          {assetType === 0 ? (
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 12 }}>
              <Field label="Year">
                <input className="form-input" placeholder="2024" value={form.year} onChange={e => update("year", e.target.value)} />
              </Field>
              <Field label="Make">
                <input className="form-input" placeholder="Toyota" value={form.make} onChange={e => update("make", e.target.value)} />
              </Field>
              <Field label="Model">
                <input className="form-input" placeholder="Land Cruiser" value={form.model} onChange={e => update("model", e.target.value)} />
              </Field>
            </div>
          ) : (
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
              <Field label="Area (sq ft)">
                <input className="form-input" placeholder="1200" value={form.area} onChange={e => update("area", e.target.value)} />
              </Field>
              <Field label="Bedrooms">
                <input className="form-input" placeholder="3" value={form.bedrooms} onChange={e => update("bedrooms", e.target.value)} />
              </Field>
            </div>
          )}

          <Field label="Description">
            <textarea
              className="form-input form-textarea"
              placeholder="Additional details about this asset…"
              value={form.description}
              onChange={e => update("description", e.target.value)}
            />
          </Field>

          <Field label="Image / Document">
            <input
              type="file"
              className="form-input"
              onChange={e => setFile(e.target.files[0])}
              accept="image/*,.pdf"
            />
          </Field>

          <div className="divider" style={{ marginTop: 4 }} />

          <button
            type="submit"
            className="btn btn-primary btn-lg"
            disabled={submitting}
          >
            {submitting
              ? <><Loader2 size={16} style={{ animation: "spin 1s linear infinite" }} /> Processing…</>
              : <><PlusCircle size={16} /> Register on Blockchain</>
            }
          </button>
        </form>
      </div>
    </main>
  );
}
