import { ethers } from "ethers";

const RPC_URL = "http://127.0.0.1:8545";

let provider = null;
let currentSignerIndex = 0;
let accounts = [];

export async function initProvider() {
  provider = new ethers.JsonRpcProvider(RPC_URL);
  const accs = await provider.listAccounts();
  accounts = accs.map((a, i) => ({ index: i, address: a.address, signer: a }));
  return accounts;
}

export function getProvider() {
  if (!provider) throw new Error("Provider not initialized");
  return provider;
}

export function getAccounts() { return accounts; }

export function getCurrentAccount() { return accounts[currentSignerIndex]; }

export function setCurrentAccount(index) {
  if (index < 0 || index >= accounts.length) throw new Error("Invalid account index");
  currentSignerIndex = index;
  return accounts[currentSignerIndex];
}

export async function getSigner() {
  if (!provider) await initProvider();
  return accounts[currentSignerIndex].signer;
}

export async function getBalance(address) {
  if (!provider) await initProvider();
  const bal = await provider.getBalance(address);
  return ethers.formatEther(bal);
}

export function formatAddress(addr) {
  return addr ? `${addr.slice(0, 6)}...${addr.slice(-4)}` : "";
}

export function formatEther(wei) {
  return parseFloat(ethers.formatEther(wei)).toFixed(4);
}

export function parseEther(eth) {
  return ethers.parseEther(eth.toString());
}
