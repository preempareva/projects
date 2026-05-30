const PINATA_API_KEY = import.meta.env.VITE_PINATA_API_KEY || "";
const PINATA_SECRET = import.meta.env.VITE_PINATA_SECRET_KEY || "";
const PINATA_GATEWAY = import.meta.env.VITE_PINATA_GATEWAY || "https://gateway.pinata.cloud/ipfs/";

export async function uploadJSON(jsonData) {
  if (!PINATA_API_KEY) {
    // Fallback: return a mock CID for demo mode
    const mockCID = "Qm" + Math.random().toString(36).substring(2, 15) + Math.random().toString(36).substring(2, 15);
    console.warn("Pinata API key not set. Using mock CID:", mockCID);
    localStorage.setItem(`ipfs_${mockCID}`, JSON.stringify(jsonData));
    return mockCID;
  }
  const res = await fetch("https://api.pinata.cloud/pinning/pinJSONToIPFS", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      pinata_api_key: PINATA_API_KEY,
      pinata_secret_api_key: PINATA_SECRET,
    },
    body: JSON.stringify({ pinataContent: jsonData }),
  });
  const data = await res.json();
  return data.IpfsHash;
}

export async function uploadFile(file) {
  if (!PINATA_API_KEY) {
    const mockCID = "QmFile" + Math.random().toString(36).substring(2, 15);
    console.warn("Pinata API key not set. Using mock file CID:", mockCID);
    return mockCID;
  }
  const formData = new FormData();
  formData.append("file", file);
  const res = await fetch("https://api.pinata.cloud/pinning/pinFileToIPFS", {
    method: "POST",
    headers: { pinata_api_key: PINATA_API_KEY, pinata_secret_api_key: PINATA_SECRET },
    body: formData,
  });
  const data = await res.json();
  return data.IpfsHash;
}

export async function fetchFromIPFS(cid) {
  if (!PINATA_API_KEY) {
    const stored = localStorage.getItem(`ipfs_${cid}`);
    if (stored) return JSON.parse(stored);
    return null;
  }
  try {
    const res = await fetch(`${PINATA_GATEWAY}${cid}`);
    return await res.json();
  } catch {
    return null;
  }
}

export function getIPFSUrl(cid) {
  return `${PINATA_GATEWAY}${cid}`;
}
