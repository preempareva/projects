import hre from "hardhat";
import fs from "fs";
import path from "path";

async function main() {
  const { ethers } = await hre.network.create();
  const [deployer] = await ethers.getSigners();

  console.log("Deploying contracts with account:", deployer.address);
  console.log("Account balance:", (await ethers.provider.getBalance(deployer.address)).toString());

  // Deploy AssetRegistry
  console.log("\n📋 Deploying AssetRegistry...");
  const AssetRegistry = await ethers.getContractFactory("AssetRegistry");
  const registry = await AssetRegistry.deploy();
  await registry.waitForDeployment();
  const registryAddress = await registry.getAddress();
  console.log("✅ AssetRegistry deployed to:", registryAddress);

  // Deploy Marketplace
  console.log("\n🏪 Deploying Marketplace...");
  const Marketplace = await ethers.getContractFactory("Marketplace");
  const marketplace = await Marketplace.deploy(registryAddress);
  await marketplace.waitForDeployment();
  const marketplaceAddress = await marketplace.getAddress();
  console.log("✅ Marketplace deployed to:", marketplaceAddress);

  // Grant marketplace the right to transfer ownership
  console.log("\n🔑 Setting Marketplace as authorized transfer agent...");
  const tx = await registry.setMarketplace(marketplaceAddress);
  await tx.wait();
  console.log("✅ Marketplace authorized in AssetRegistry");

  // Save addresses for frontend
  const addresses = {
    AssetRegistry: registryAddress,
    Marketplace: marketplaceAddress,
    network: "localhost",
    chainId: 31337,
    deployer: deployer.address,
    deployedAt: new Date().toISOString(),
  };

  // Save to frontend contracts directory
  const frontendContractsDir = path.join(import.meta.dirname, "..", "frontend", "src", "contracts");
  if (!fs.existsSync(frontendContractsDir)) {
    fs.mkdirSync(frontendContractsDir, { recursive: true });
  }

  fs.writeFileSync(
    path.join(frontendContractsDir, "addresses.json"),
    JSON.stringify(addresses, null, 2)
  );
  console.log("\n📁 Contract addresses saved to frontend/src/contracts/addresses.json");

  // Copy ABIs to frontend
  const artifactsDir = path.join(import.meta.dirname, "..", "artifacts", "contracts");

  const registryABI = JSON.parse(
    fs.readFileSync(path.join(artifactsDir, "AssetRegistry.sol", "AssetRegistry.json"), "utf8")
  );
  fs.writeFileSync(
    path.join(frontendContractsDir, "AssetRegistry.json"),
    JSON.stringify({ abi: registryABI.abi }, null, 2)
  );

  const marketplaceABI = JSON.parse(
    fs.readFileSync(path.join(artifactsDir, "Marketplace.sol", "Marketplace.json"), "utf8")
  );
  fs.writeFileSync(
    path.join(frontendContractsDir, "Marketplace.json"),
    JSON.stringify({ abi: marketplaceABI.abi }, null, 2)
  );

  console.log("📁 ABIs copied to frontend/src/contracts/");

  console.log("\n🎉 Deployment complete!");
  console.log("─────────────────────────────────────");
  console.log("AssetRegistry:", registryAddress);
  console.log("Marketplace:  ", marketplaceAddress);
  console.log("─────────────────────────────────────");
}

main()
  .then(() => process.exit(0))
  .catch((error) => {
    console.error("❌ Deployment failed:", error);
    process.exit(1);
  });
