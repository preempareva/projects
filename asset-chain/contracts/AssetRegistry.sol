// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import "@openzeppelin/contracts/utils/Pausable.sol";

/**
 * @title AssetRegistry
 * @notice Decentralized registry for physical assets (Vehicles & Real Estate).
 *         Stores ownership immutably with full transfer history.
 */
contract AssetRegistry is ReentrancyGuard, Pausable {
    // ──────────────────────── Enums & Structs ────────────────────────

    enum AssetType { Vehicle, RealEstate }

    struct Asset {
        uint256 id;
        AssetType assetType;
        address owner;
        string uniqueIdentifier;   // VIN for vehicles, Survey No. for property
        string metadataCID;        // IPFS CID of full details JSON
        uint256 registeredAt;
        bool isActive;
    }

    struct OwnershipRecord {
        address from;
        address to;
        uint256 timestamp;
        uint256 salePrice;         // 0 for initial registration
    }

    // ──────────────────────── State Variables ────────────────────────

    address public admin;
    address public marketplaceContract;

    uint256 private _nextAssetId;

    // assetId => Asset
    mapping(uint256 => Asset) public assets;

    // uniqueIdentifier hash => bool (duplicate prevention)
    mapping(bytes32 => bool) private _identifierExists;

    // assetId => ownership history
    mapping(uint256 => OwnershipRecord[]) public ownershipHistory;

    // owner address => array of asset IDs
    mapping(address => uint256[]) private _ownerAssets;

    // Total registered count
    uint256 public totalAssets;

    // ──────────────────────── Events ────────────────────────

    event AssetRegistered(
        uint256 indexed assetId,
        AssetType assetType,
        address indexed owner,
        string uniqueIdentifier,
        string metadataCID,
        uint256 timestamp
    );

    event OwnershipTransferred(
        uint256 indexed assetId,
        address indexed from,
        address indexed to,
        uint256 salePrice,
        uint256 timestamp
    );

    event MetadataUpdated(
        uint256 indexed assetId,
        string oldCID,
        string newCID,
        uint256 timestamp
    );

    event MarketplaceUpdated(address indexed newMarketplace);

    // ──────────────────────── Modifiers ────────────────────────

    modifier onlyAdmin() {
        require(msg.sender == admin, "Only admin");
        _;
    }

    modifier onlyAssetOwner(uint256 _assetId) {
        require(assets[_assetId].owner == msg.sender, "Not asset owner");
        _;
    }

    modifier onlyMarketplace() {
        require(msg.sender == marketplaceContract, "Only marketplace");
        _;
    }

    modifier assetExists(uint256 _assetId) {
        require(_assetId < _nextAssetId, "Asset does not exist");
        require(assets[_assetId].isActive, "Asset is inactive");
        _;
    }

    // ──────────────────────── Constructor ────────────────────────

    constructor() {
        admin = msg.sender;
        _nextAssetId = 0;
    }

    // ──────────────────────── Core Functions ────────────────────────

    /**
     * @notice Register a new physical asset.
     * @param _assetType Vehicle or RealEstate
     * @param _uniqueIdentifier VIN number or Survey/Plot number
     * @param _metadataCID IPFS CID pointing to asset metadata JSON
     */
    function registerAsset(
        AssetType _assetType,
        string calldata _uniqueIdentifier,
        string calldata _metadataCID
    ) external whenNotPaused nonReentrant returns (uint256) {
        bytes32 idHash = keccak256(abi.encodePacked(_uniqueIdentifier));
        require(!_identifierExists[idHash], "Asset already registered with this identifier");
        require(bytes(_uniqueIdentifier).length > 0, "Identifier cannot be empty");
        require(bytes(_metadataCID).length > 0, "Metadata CID cannot be empty");

        uint256 assetId = _nextAssetId;
        _nextAssetId++;
        totalAssets++;

        assets[assetId] = Asset({
            id: assetId,
            assetType: _assetType,
            owner: msg.sender,
            uniqueIdentifier: _uniqueIdentifier,
            metadataCID: _metadataCID,
            registeredAt: block.timestamp,
            isActive: true
        });

        _identifierExists[idHash] = true;
        _ownerAssets[msg.sender].push(assetId);

        // Record initial ownership
        ownershipHistory[assetId].push(OwnershipRecord({
            from: address(0),
            to: msg.sender,
            timestamp: block.timestamp,
            salePrice: 0
        }));

        emit AssetRegistered(
            assetId,
            _assetType,
            msg.sender,
            _uniqueIdentifier,
            _metadataCID,
            block.timestamp
        );

        return assetId;
    }

    /**
     * @notice Transfer ownership - callable only by the Marketplace contract.
     */
    function transferOwnership(
        uint256 _assetId,
        address _newOwner,
        uint256 _salePrice
    ) external onlyMarketplace assetExists(_assetId) nonReentrant {
        require(_newOwner != address(0), "Invalid new owner");

        address previousOwner = assets[_assetId].owner;
        require(_newOwner != previousOwner, "Already the owner");

        // Update owner
        assets[_assetId].owner = _newOwner;

        // Remove from previous owner's list
        _removeAssetFromOwner(previousOwner, _assetId);

        // Add to new owner's list
        _ownerAssets[_newOwner].push(_assetId);

        // Record history
        ownershipHistory[_assetId].push(OwnershipRecord({
            from: previousOwner,
            to: _newOwner,
            timestamp: block.timestamp,
            salePrice: _salePrice
        }));

        emit OwnershipTransferred(
            _assetId,
            previousOwner,
            _newOwner,
            _salePrice,
            block.timestamp
        );
    }

    /**
     * @notice Update the IPFS metadata CID for an asset (owner only).
     */
    function updateMetadata(
        uint256 _assetId,
        string calldata _newCID
    ) external onlyAssetOwner(_assetId) assetExists(_assetId) whenNotPaused {
        require(bytes(_newCID).length > 0, "CID cannot be empty");
        string memory oldCID = assets[_assetId].metadataCID;
        assets[_assetId].metadataCID = _newCID;

        emit MetadataUpdated(_assetId, oldCID, _newCID, block.timestamp);
    }

    // ──────────────────────── View Functions ────────────────────────

    function getAsset(uint256 _assetId) external view returns (Asset memory) {
        require(_assetId < _nextAssetId, "Asset does not exist");
        return assets[_assetId];
    }

    function getOwnershipHistory(uint256 _assetId) external view returns (OwnershipRecord[] memory) {
        return ownershipHistory[_assetId];
    }

    function getAssetsByOwner(address _owner) external view returns (uint256[] memory) {
        return _ownerAssets[_owner];
    }

    function getNextAssetId() external view returns (uint256) {
        return _nextAssetId;
    }

    // ──────────────────────── Admin Functions ────────────────────────

    function setMarketplace(address _marketplace) external onlyAdmin {
        require(_marketplace != address(0), "Invalid address");
        marketplaceContract = _marketplace;
        emit MarketplaceUpdated(_marketplace);
    }

    function pause() external onlyAdmin {
        _pause();
    }

    function unpause() external onlyAdmin {
        _unpause();
    }

    // ──────────────────────── Internal Helpers ────────────────────────

    function _removeAssetFromOwner(address _owner, uint256 _assetId) internal {
        uint256[] storage assetIds = _ownerAssets[_owner];
        for (uint256 i = 0; i < assetIds.length; i++) {
            if (assetIds[i] == _assetId) {
                assetIds[i] = assetIds[assetIds.length - 1];
                assetIds.pop();
                break;
            }
        }
    }
}
