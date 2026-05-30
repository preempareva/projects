// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import "@openzeppelin/contracts/utils/Pausable.sol";
import "./AssetRegistry.sol";

/**
 * @title Marketplace
 * @notice Decentralized marketplace for buying/selling registered physical assets.
 *         Handles listings, escrow, and secure ownership transfer.
 */
contract Marketplace is ReentrancyGuard, Pausable {
    // ──────────────────────── Structs ────────────────────────

    struct Listing {
        uint256 listingId;
        uint256 assetId;
        address seller;
        uint256 price;          // in wei
        bool isActive;
        uint256 listedAt;
    }

    // ──────────────────────── State Variables ────────────────────────

    AssetRegistry public registry;
    address public admin;

    uint256 private _nextListingId;

    // listingId => Listing
    mapping(uint256 => Listing) public listings;

    // assetId => active listingId (0 means not listed, but we track with a separate flag)
    mapping(uint256 => uint256) public assetToListing;
    mapping(uint256 => bool) public isAssetListed;

    // Track all listing IDs for enumeration
    uint256[] private _allListingIds;

    // Stats
    uint256 public totalListings;
    uint256 public totalSales;
    uint256 public totalVolume; // total ETH transacted

    // ──────────────────────── Events ────────────────────────

    event AssetListed(
        uint256 indexed listingId,
        uint256 indexed assetId,
        address indexed seller,
        uint256 price,
        uint256 timestamp
    );

    event AssetSold(
        uint256 indexed listingId,
        uint256 indexed assetId,
        address indexed buyer,
        address seller,
        uint256 price,
        uint256 timestamp
    );

    event ListingCancelled(
        uint256 indexed listingId,
        uint256 indexed assetId,
        uint256 timestamp
    );

    event PriceUpdated(
        uint256 indexed listingId,
        uint256 oldPrice,
        uint256 newPrice,
        uint256 timestamp
    );

    // ──────────────────────── Modifiers ────────────────────────

    modifier onlyAdmin() {
        require(msg.sender == admin, "Only admin");
        _;
    }

    // ──────────────────────── Constructor ────────────────────────

    constructor(address _registryAddress) {
        require(_registryAddress != address(0), "Invalid registry address");
        registry = AssetRegistry(_registryAddress);
        admin = msg.sender;
        _nextListingId = 0;
    }

    // ──────────────────────── Core Functions ────────────────────────

    /**
     * @notice List an asset for sale. Caller must be the asset owner.
     * @param _assetId The ID of the asset in AssetRegistry
     * @param _price Sale price in wei
     */
    function listForSale(
        uint256 _assetId,
        uint256 _price
    ) external whenNotPaused nonReentrant returns (uint256) {
        // Verify ownership via registry
        AssetRegistry.Asset memory asset = registry.getAsset(_assetId);
        require(asset.owner == msg.sender, "Not asset owner");
        require(asset.isActive, "Asset not active");
        require(!isAssetListed[_assetId], "Asset already listed");
        require(_price > 0, "Price must be > 0");

        uint256 listingId = _nextListingId;
        _nextListingId++;
        totalListings++;

        listings[listingId] = Listing({
            listingId: listingId,
            assetId: _assetId,
            seller: msg.sender,
            price: _price,
            isActive: true,
            listedAt: block.timestamp
        });

        assetToListing[_assetId] = listingId;
        isAssetListed[_assetId] = true;
        _allListingIds.push(listingId);

        emit AssetListed(listingId, _assetId, msg.sender, _price, block.timestamp);

        return listingId;
    }

    /**
     * @notice Buy a listed asset. Sends ETH to seller, transfers ownership.
     * @param _listingId The listing to purchase
     */
    function buyAsset(uint256 _listingId) external payable whenNotPaused nonReentrant {
        Listing storage listing = listings[_listingId];
        require(listing.isActive, "Listing not active");
        require(msg.sender != listing.seller, "Cannot buy own asset");
        require(msg.value == listing.price, "Incorrect payment amount");

        // Deactivate listing
        listing.isActive = false;
        isAssetListed[listing.assetId] = false;

        // Transfer ownership in registry
        registry.transferOwnership(listing.assetId, msg.sender, listing.price);

        // Transfer ETH to seller
        (bool sent, ) = payable(listing.seller).call{value: msg.value}("");
        require(sent, "ETH transfer failed");

        totalSales++;
        totalVolume += msg.value;

        emit AssetSold(
            _listingId,
            listing.assetId,
            msg.sender,
            listing.seller,
            listing.price,
            block.timestamp
        );
    }

    /**
     * @notice Cancel a listing. Only the seller can cancel.
     */
    function cancelListing(uint256 _listingId) external nonReentrant {
        Listing storage listing = listings[_listingId];
        require(listing.isActive, "Listing not active");
        require(listing.seller == msg.sender, "Not the seller");

        listing.isActive = false;
        isAssetListed[listing.assetId] = false;

        emit ListingCancelled(_listingId, listing.assetId, block.timestamp);
    }

    /**
     * @notice Update listing price. Only the seller can update.
     */
    function updatePrice(uint256 _listingId, uint256 _newPrice) external {
        Listing storage listing = listings[_listingId];
        require(listing.isActive, "Listing not active");
        require(listing.seller == msg.sender, "Not the seller");
        require(_newPrice > 0, "Price must be > 0");

        uint256 oldPrice = listing.price;
        listing.price = _newPrice;

        emit PriceUpdated(_listingId, oldPrice, _newPrice, block.timestamp);
    }

    // ──────────────────────── View Functions ────────────────────────

    function getListing(uint256 _listingId) external view returns (Listing memory) {
        return listings[_listingId];
    }

    /**
     * @notice Get all active listings.
     */
    function getActiveListings() external view returns (Listing[] memory) {
        uint256 activeCount = 0;
        for (uint256 i = 0; i < _allListingIds.length; i++) {
            if (listings[_allListingIds[i]].isActive) {
                activeCount++;
            }
        }

        Listing[] memory activeListings = new Listing[](activeCount);
        uint256 index = 0;
        for (uint256 i = 0; i < _allListingIds.length; i++) {
            if (listings[_allListingIds[i]].isActive) {
                activeListings[index] = listings[_allListingIds[i]];
                index++;
            }
        }

        return activeListings;
    }

    /**
     * @notice Get all listings (active + inactive) for history.
     */
    function getAllListings() external view returns (Listing[] memory) {
        Listing[] memory allListings = new Listing[](_allListingIds.length);
        for (uint256 i = 0; i < _allListingIds.length; i++) {
            allListings[i] = listings[_allListingIds[i]];
        }
        return allListings;
    }

    function getNextListingId() external view returns (uint256) {
        return _nextListingId;
    }

    // ──────────────────────── Admin Functions ────────────────────────

    function pause() external onlyAdmin {
        _pause();
    }

    function unpause() external onlyAdmin {
        _unpause();
    }
}
