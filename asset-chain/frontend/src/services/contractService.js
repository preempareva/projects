import { ethers } from "ethers";
import { getProvider, getSigner } from "./web3Service";
import AssetRegistryABI from "../contracts/AssetRegistry.json";
import MarketplaceABI from "../contracts/Marketplace.json";
import addresses from "../contracts/addresses.json";

function getRegistryContract(signerOrProvider) {
  return new ethers.Contract(addresses.AssetRegistry, AssetRegistryABI.abi, signerOrProvider);
}

function getMarketplaceContract(signerOrProvider) {
  return new ethers.Contract(addresses.Marketplace, MarketplaceABI.abi, signerOrProvider);
}

// ─── Registry Functions ───

export async function registerAsset(assetType, uniqueId, metadataCID) {
  const signer = await getSigner();
  const contract = getRegistryContract(signer);
  const tx = await contract.registerAsset(assetType, uniqueId, metadataCID);
  const receipt = await tx.wait();
  const event = receipt.logs.find(l => {
    try { return contract.interface.parseLog(l)?.name === "AssetRegistered"; } catch { return false; }
  });
  if (event) {
    const parsed = contract.interface.parseLog(event);
    return Number(parsed.args.assetId);
  }
  return null;
}

export async function getAsset(assetId) {
  const provider = getProvider();
  const contract = getRegistryContract(provider);
  const a = await contract.getAsset(assetId);
  return { id: Number(a.id), assetType: Number(a.assetType), owner: a.owner, uniqueIdentifier: a.uniqueIdentifier, metadataCID: a.metadataCID, registeredAt: Number(a.registeredAt), isActive: a.isActive };
}

export async function getOwnershipHistory(assetId) {
  const provider = getProvider();
  const contract = getRegistryContract(provider);
  const history = await contract.getOwnershipHistory(assetId);
  return history.map(h => ({ from: h.from, to: h.to, timestamp: Number(h.timestamp), salePrice: h.salePrice.toString() }));
}

export async function getAssetsByOwner(ownerAddress) {
  const provider = getProvider();
  const contract = getRegistryContract(provider);
  const ids = await contract.getAssetsByOwner(ownerAddress);
  return ids.map(id => Number(id));
}

export async function getTotalAssets() {
  const provider = getProvider();
  const contract = getRegistryContract(provider);
  return Number(await contract.totalAssets());
}

export async function getNextAssetId() {
  const provider = getProvider();
  const contract = getRegistryContract(provider);
  return Number(await contract.getNextAssetId());
}

export async function updateMetadata(assetId, newCID) {
  const signer = await getSigner();
  const contract = getRegistryContract(signer);
  const tx = await contract.updateMetadata(assetId, newCID);
  await tx.wait();
}

// ─── Marketplace Functions ───

export async function listForSale(assetId, priceInEth) {
  const signer = await getSigner();
  const contract = getMarketplaceContract(signer);
  const price = ethers.parseEther(priceInEth.toString());
  const tx = await contract.listForSale(assetId, price);
  await tx.wait();
}

export async function buyAsset(listingId, priceWei) {
  const signer = await getSigner();
  const contract = getMarketplaceContract(signer);
  const tx = await contract.buyAsset(listingId, { value: priceWei });
  await tx.wait();
}

export async function cancelListing(listingId) {
  const signer = await getSigner();
  const contract = getMarketplaceContract(signer);
  const tx = await contract.cancelListing(listingId);
  await tx.wait();
}

export async function getActiveListings() {
  const provider = getProvider();
  const contract = getMarketplaceContract(provider);
  const listings = await contract.getActiveListings();
  return listings.map(l => ({ listingId: Number(l.listingId), assetId: Number(l.assetId), seller: l.seller, price: l.price.toString(), isActive: l.isActive, listedAt: Number(l.listedAt) }));
}

export async function getAllListings() {
  const provider = getProvider();
  const contract = getMarketplaceContract(provider);
  const listings = await contract.getAllListings();
  return listings.map(l => ({ listingId: Number(l.listingId), assetId: Number(l.assetId), seller: l.seller, price: l.price.toString(), isActive: l.isActive, listedAt: Number(l.listedAt) }));
}

export async function getMarketplaceStats() {
  const provider = getProvider();
  const contract = getMarketplaceContract(provider);
  const [totalListings, totalSales, totalVolume] = await Promise.all([
    contract.totalListings(), contract.totalSales(), contract.totalVolume()
  ]);
  return { totalListings: Number(totalListings), totalSales: Number(totalSales), totalVolume: totalVolume.toString() };
}

export async function getAccountStats(accountAddress) {
  const provider = getProvider();
  const contract = getMarketplaceContract(provider);
  // Fetch all AssetSold events
  const filter = contract.filters.AssetSold();
  const events = await contract.queryFilter(filter);
  
  let totalSales = 0;
  let totalVolume = 0n;
  
  events.forEach(e => {
    // args: listingId, assetId, buyer, seller, price, timestamp
    if (e.args.seller.toLowerCase() === accountAddress.toLowerCase()) {
      totalSales++;
      totalVolume += BigInt(e.args.price.toString());
    }
  });
  
  return {
    totalSales,
    totalVolume: totalVolume.toString()
  };
}

export async function isAssetListed(assetId) {
  const provider = getProvider();
  const contract = getMarketplaceContract(provider);
  return await contract.isAssetListed(assetId);
}
