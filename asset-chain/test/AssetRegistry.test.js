import hre from "hardhat";
import { expect } from "chai";

describe("AssetRegistry", function () {
  let ethers;
  let registry;
  let marketplace;
  let owner, user1, user2;

  before(async function () {
    ({ ethers } = await hre.network.create());
  });

  beforeEach(async function () {
    [owner, user1, user2] = await ethers.getSigners();

    const AssetRegistry = await ethers.getContractFactory("AssetRegistry");
    registry = await AssetRegistry.deploy();
    await registry.waitForDeployment();

    const Marketplace = await ethers.getContractFactory("Marketplace");
    marketplace = await Marketplace.deploy(await registry.getAddress());
    await marketplace.waitForDeployment();

    await registry.setMarketplace(await marketplace.getAddress());
  });

  describe("Registration", function () {
    it("should register a vehicle asset", async function () {
      const tx = await registry.connect(user1).registerAsset(
        0, // Vehicle
        "VIN123456789",
        "QmTestCID_Vehicle"
      );
      await tx.wait();

      const asset = await registry.getAsset(0);
      expect(asset.assetType).to.equal(0);
      expect(asset.owner).to.equal(user1.address);
      expect(asset.uniqueIdentifier).to.equal("VIN123456789");
      expect(asset.metadataCID).to.equal("QmTestCID_Vehicle");
      expect(asset.isActive).to.be.true;
    });

    it("should register a real estate asset", async function () {
      await registry.connect(user2).registerAsset(
        1, // RealEstate
        "SURVEY-MH-2024-001",
        "QmTestCID_Property"
      );

      const asset = await registry.getAsset(0);
      expect(asset.assetType).to.equal(1);
      expect(asset.owner).to.equal(user2.address);
      expect(asset.uniqueIdentifier).to.equal("SURVEY-MH-2024-001");
    });

    it("should prevent duplicate registration", async function () {
      await registry.connect(user1).registerAsset(0, "VIN123", "QmCID1");

      await expect(
        registry.connect(user2).registerAsset(0, "VIN123", "QmCID2")
      ).to.be.revertedWith("Asset already registered with this identifier");
    });

    it("should reject empty identifier", async function () {
      await expect(
        registry.connect(user1).registerAsset(0, "", "QmCID")
      ).to.be.revertedWith("Identifier cannot be empty");
    });

    it("should reject empty metadata CID", async function () {
      await expect(
        registry.connect(user1).registerAsset(0, "VIN999", "")
      ).to.be.revertedWith("Metadata CID cannot be empty");
    });

    it("should record initial ownership history", async function () {
      await registry.connect(user1).registerAsset(0, "VIN111", "QmCID");

      const history = await registry.getOwnershipHistory(0);
      expect(history.length).to.equal(1);
      expect(history[0].from).to.equal(ethers.ZeroAddress);
      expect(history[0].to).to.equal(user1.address);
      expect(history[0].salePrice).to.equal(0);
    });

    it("should track assets by owner", async function () {
      await registry.connect(user1).registerAsset(0, "VIN-A", "QmA");
      await registry.connect(user1).registerAsset(1, "SURVEY-B", "QmB");

      const assets = await registry.getAssetsByOwner(user1.address);
      expect(assets.length).to.equal(2);
    });

    it("should increment totalAssets", async function () {
      await registry.connect(user1).registerAsset(0, "VIN-X", "QmX");
      await registry.connect(user2).registerAsset(1, "SUR-Y", "QmY");

      expect(await registry.totalAssets()).to.equal(2);
    });
  });

  describe("Metadata Update", function () {
    it("should allow owner to update metadata", async function () {
      await registry.connect(user1).registerAsset(0, "VIN-M", "QmOld");
      await registry.connect(user1).updateMetadata(0, "QmNew");

      const asset = await registry.getAsset(0);
      expect(asset.metadataCID).to.equal("QmNew");
    });

    it("should reject non-owner metadata update", async function () {
      await registry.connect(user1).registerAsset(0, "VIN-M2", "QmOld");

      await expect(
        registry.connect(user2).updateMetadata(0, "QmHack")
      ).to.be.revertedWith("Not asset owner");
    });
  });

  describe("Pause", function () {
    it("should pause and unpause", async function () {
      await registry.connect(owner).pause();

      await expect(
        registry.connect(user1).registerAsset(0, "VIN-P", "QmP")
      ).to.be.revert(ethers);

      await registry.connect(owner).unpause();
      await registry.connect(user1).registerAsset(0, "VIN-P", "QmP");
    });
  });
});

describe("Marketplace", function () {
  let ethers;
  let registry, marketplace;
  let owner, seller, buyer;

  before(async function () {
    ({ ethers } = await hre.network.create());
  });

  beforeEach(async function () {
    [owner, seller, buyer] = await ethers.getSigners();

    const AssetRegistry = await ethers.getContractFactory("AssetRegistry");
    registry = await AssetRegistry.deploy();
    await registry.waitForDeployment();

    const Marketplace = await ethers.getContractFactory("Marketplace");
    marketplace = await Marketplace.deploy(await registry.getAddress());
    await marketplace.waitForDeployment();

    await registry.setMarketplace(await marketplace.getAddress());

    // Register a test asset
    await registry.connect(seller).registerAsset(0, "VIN-SELL-001", "QmSellCID");
  });

  describe("Listing", function () {
    it("should list an asset for sale", async function () {
      const price = ethers.parseEther("5");
      await marketplace.connect(seller).listForSale(0, price);

      const listing = await marketplace.getListing(0);
      expect(listing.assetId).to.equal(0);
      expect(listing.seller).to.equal(seller.address);
      expect(listing.price).to.equal(price);
      expect(listing.isActive).to.be.true;
    });

    it("should reject listing by non-owner", async function () {
      await expect(
        marketplace.connect(buyer).listForSale(0, ethers.parseEther("1"))
      ).to.be.revertedWith("Not asset owner");
    });

    it("should reject duplicate listing", async function () {
      await marketplace.connect(seller).listForSale(0, ethers.parseEther("5"));

      await expect(
        marketplace.connect(seller).listForSale(0, ethers.parseEther("3"))
      ).to.be.revertedWith("Asset already listed");
    });

    it("should reject zero price", async function () {
      await expect(
        marketplace.connect(seller).listForSale(0, 0)
      ).to.be.revertedWith("Price must be > 0");
    });
  });

  describe("Buying", function () {
    beforeEach(async function () {
      await marketplace.connect(seller).listForSale(0, ethers.parseEther("5"));
    });

    it("should complete a purchase", async function () {
      const price = ethers.parseEther("5");
      const sellerBalBefore = await ethers.provider.getBalance(seller.address);

      await marketplace.connect(buyer).buyAsset(0, { value: price });

      // Check ownership transferred
      const asset = await registry.getAsset(0);
      expect(asset.owner).to.equal(buyer.address);

      // Check listing deactivated
      const listing = await marketplace.getListing(0);
      expect(listing.isActive).to.be.false;

      // Check seller received ETH
      const sellerBalAfter = await ethers.provider.getBalance(seller.address);
      expect(sellerBalAfter - sellerBalBefore).to.equal(price);

      // Check ownership history
      const history = await registry.getOwnershipHistory(0);
      expect(history.length).to.equal(2);
      expect(history[1].from).to.equal(seller.address);
      expect(history[1].to).to.equal(buyer.address);
      expect(history[1].salePrice).to.equal(price);
    });

    it("should reject incorrect payment", async function () {
      await expect(
        marketplace.connect(buyer).buyAsset(0, { value: ethers.parseEther("3") })
      ).to.be.revertedWith("Incorrect payment amount");
    });

    it("should reject self-purchase", async function () {
      await expect(
        marketplace.connect(seller).buyAsset(0, { value: ethers.parseEther("5") })
      ).to.be.revertedWith("Cannot buy own asset");
    });

    it("should update stats after sale", async function () {
      await marketplace.connect(buyer).buyAsset(0, { value: ethers.parseEther("5") });

      expect(await marketplace.totalSales()).to.equal(1);
      expect(await marketplace.totalVolume()).to.equal(ethers.parseEther("5"));
    });
  });

  describe("Cancel Listing", function () {
    it("should cancel a listing", async function () {
      await marketplace.connect(seller).listForSale(0, ethers.parseEther("5"));
      await marketplace.connect(seller).cancelListing(0);

      const listing = await marketplace.getListing(0);
      expect(listing.isActive).to.be.false;
    });

    it("should reject cancel by non-seller", async function () {
      await marketplace.connect(seller).listForSale(0, ethers.parseEther("5"));

      await expect(
        marketplace.connect(buyer).cancelListing(0)
      ).to.be.revertedWith("Not the seller");
    });
  });

  describe("Price Update", function () {
    it("should update price", async function () {
      await marketplace.connect(seller).listForSale(0, ethers.parseEther("5"));
      await marketplace.connect(seller).updatePrice(0, ethers.parseEther("3"));

      const listing = await marketplace.getListing(0);
      expect(listing.price).to.equal(ethers.parseEther("3"));
    });
  });

  describe("Active Listings", function () {
    it("should return active listings", async function () {
      await registry.connect(seller).registerAsset(1, "SUR-002", "QmSur");

      await marketplace.connect(seller).listForSale(0, ethers.parseEther("5"));
      await marketplace.connect(seller).listForSale(1, ethers.parseEther("10"));

      const activeListings = await marketplace.getActiveListings();
      expect(activeListings.length).to.equal(2);
    });
  });
});
