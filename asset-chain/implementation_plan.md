# Decentralized Physical Asset Registry & Marketplace

A blockchain-based system for registering vehicles and properties, tracking ownership immutably, viewing full resale history, listing assets for sale, and automating secure transfers via smart contracts.

> **RTO + Land Registry + Marketplace - on Blockchain**

---

## Background & Problem

Traditional centralized registries suffer from:
- Fake property documents & vehicle resale fraud
- Ownership disputes with no single source of truth
- Manual verification, middlemen corruption
- Tamperable centralized databases, no transparency
- No unified digital history across asset lifecycle

**Solution**: Use Ethereum smart contracts to store asset ownership permanently, track resale history, prevent duplicate registration, automate ownership transfer, and provide transparent verification - all backed by IPFS for document storage.

---

## User Review Required

> [!IMPORTANT]
> **Ganache vs Hardhat Node**: Truffle Suite (including Ganache CLI) has been **officially sunset** as of Aug 2025. I recommend using **Hardhat's built-in local blockchain node** (`npx hardhat node`), which is fully Ganache-compatible (same JSON-RPC on `localhost:8545`, same pre-funded accounts). If you have the Ganache GUI installed and specifically want to use it, we can still point to it - the contracts don't care which local node runs. **Please confirm your preference.**

> [!IMPORTANT]
> **Cloud Integration - Pinata (IPFS)**: For "cloud" integration, I'll use **Pinata** to store asset documents (vehicle RC, property deed scans, photos) on IPFS. The smart contract stores only the IPFS CID hash, keeping on-chain costs minimal. A free Pinata account gives 1 GB storage and a dedicated gateway. **Does this meet your "cloud" requirement, or did you have a different cloud service in mind (e.g., AWS S3, Firebase)?**

> [!TIP]
> **No MetaMask / No Real Currency Needed**: The frontend connects **directly** to the Hardhat local node via `ethers.js JsonRpcProvider`. Hardhat provides 20 pre-funded test accounts (10,000 ETH each). An in-app **account selector dropdown** lets you switch between accounts to simulate different users (buyer, seller, admin) - no browser extension or real currency required.

---

## Open Questions

1. **Ganache GUI or Hardhat Node?** - Do you have the Ganache GUI desktop app installed, or are you fine with `npx hardhat node` (Ganache-equivalent)?
2. **Cloud = Pinata/IPFS?** - Confirm if IPFS via Pinata is acceptable as the cloud layer, or if you need a different service.
3. **Admin Authority** - Should there be a single admin (government authority) who approves registrations, or can any user self-register assets?
4. **Registration Fee** - Should registering an asset require paying an ETH fee (test ETH, not real) to the contract/admin?
5. **Scope of MVP** - Should the first version include dispute resolution, or is register → list → buy sufficient?

---

## Architecture Overview

```mermaid
graph TB
    subgraph Frontend["Frontend (React + Vite)"]
        UI[Web UI - Dashboard]
        AS[Account Selector - Hardhat Accounts]
        W3[ethers.js JsonRpcProvider]
    end

    subgraph Blockchain["Ethereum Local Chain"]
        GN[Hardhat Node / Ganache<br/>localhost:8545]
        SC1[AssetRegistry.sol]
        SC2[Marketplace.sol]
    end

    subgraph Cloud["Cloud Storage (IPFS)"]
        PIN[Pinata API]
        IPFS[IPFS Network]
    end

    UI --> AS
    AS --> W3
    W3 --> GN
    GN --> SC1
    GN --> SC2
    UI --> PIN
    PIN --> IPFS
    SC1 -.->|stores CID hash| IPFS
```

---

## Tech Stack

| Layer | Technology | Purpose |
|-------|-----------|---------|
| **Smart Contracts** | Solidity ^0.8.20 | Asset registry + marketplace logic |
| **Dev Framework** | Hardhat | Compile, test, deploy contracts |
| **Local Blockchain** | Hardhat Node (Ganache-compatible) | Local Ethereum network at `localhost:8545` |
| **Frontend** | React (Vite) | Single-page app UI |
| **Web3 Library** | ethers.js v6 | Contract interaction from browser |
| **Wallet** | Hardhat Accounts (no extension) | Pre-funded test accounts via JSON-RPC |
| **Cloud / IPFS** | Pinata | Decentralized document storage |
| **Styling** | Vanilla CSS (premium dark theme) | Modern, polished UI |

---

## Proposed Changes

### Smart Contracts

#### [NEW] [AssetRegistry.sol](file:///Users/jim/Documents/bfe_mini/contracts/AssetRegistry.sol)

Core registry contract for both vehicles and real estate:

```solidity
// Key data structures
enum AssetType { Vehicle, RealEstate }

struct Asset {
    uint256 id;
    AssetType assetType;
    address owner;
    string uniqueIdentifier;  // VIN for vehicles, Survey No. for property
    string metadataCID;       // IPFS hash of full details JSON
    uint256 registeredAt;
    bool isActive;
}

struct OwnershipRecord {
    address from;
    address to;
    uint256 timestamp;
    uint256 salePrice;     // 0 if initial registration
}
```

**Key functions:**
- `registerAsset(AssetType, uniqueIdentifier, metadataCID)` - Register a new asset, emits `AssetRegistered` event
- `transferOwnership(assetId, newOwner)` - Transfer to buyer (called by Marketplace)
- `getAsset(assetId)` → full asset details
- `getOwnershipHistory(assetId)` → array of `OwnershipRecord`
- `getAssetsByOwner(address)` → user's assets
- `updateMetadata(assetId, newCID)` - Owner can update IPFS docs
- Duplicate prevention via `uniqueIdentifier` mapping
- `Pausable` + `ReentrancyGuard` from OpenZeppelin

---

#### [NEW] [Marketplace.sol](file:///Users/jim/Documents/bfe_mini/contracts/Marketplace.sol)

Handles listings, bidding, and secure escrow-based transfers:

```solidity
struct Listing {
    uint256 assetId;
    address seller;
    uint256 price;          // in wei
    bool isActive;
    uint256 listedAt;
}
```

**Key functions:**
- `listForSale(assetId, priceInWei)` - Only asset owner can list
- `buyAsset(listingId)` - Buyer sends ETH, contract escrows and transfers
- `cancelListing(listingId)` - Seller can delist
- `getActiveListings()` → all available assets for sale
- `getListingsByType(AssetType)` → filter by vehicle/property
- Internal call to `AssetRegistry.transferOwnership()` on successful purchase
- `ReentrancyGuard` on `buyAsset` to prevent reentrancy attacks

---

#### [NEW] [deploy.js](file:///Users/jim/Documents/bfe_mini/scripts/deploy.js)

Hardhat deployment script:
1. Deploy `AssetRegistry`
2. Deploy `Marketplace` with `AssetRegistry` address
3. Grant `Marketplace` the `TRANSFER_ROLE` on `AssetRegistry`
4. Save deployed addresses to `frontend/src/contracts/addresses.json`

---

#### [NEW] [hardhat.config.js](file:///Users/jim/Documents/bfe_mini/hardhat.config.js)

Hardhat configuration:
- Solidity 0.8.20 compiler
- Network config for `localhost:8545` (Ganache/Hardhat node)
- Artifact output to `frontend/src/contracts/` for easy import

---

### Frontend (React + Vite)

#### [NEW] [frontend/](file:///Users/jim/Documents/bfe_mini/frontend/)

Complete React SPA with the following pages/components:

##### Pages

| Page | Route | Description |
|------|-------|-------------|
| **Dashboard** | `/` | Stats overview, recent activity, quick actions |
| **Register Asset** | `/register` | Form to register vehicle or property with doc upload |
| **My Assets** | `/my-assets` | Grid of user's registered assets |
| **Asset Detail** | `/asset/:id` | Full details, ownership history timeline, docs |
| **Marketplace** | `/marketplace` | Browse all listings with type filter |
| **List for Sale** | `/sell/:id` | Set price and list owned asset |

##### Key Components

- **Navbar** - Account selector dropdown (Hardhat accounts), balance display, network status indicator
- **AssetCard** - Reusable card showing asset preview (type icon, ID, owner, status)
- **OwnershipTimeline** - Visual timeline of all ownership transfers
- **DocumentViewer** - Fetch and display IPFS documents via Pinata gateway
- **TransactionModal** - Confirmation dialog for blockchain transactions (signed directly via JsonRpcSigner, no MetaMask popup)
- **SearchFilter** - Filter marketplace by type, price range, location

##### Core Services

- **web3Service.js** - ethers.js `JsonRpcProvider` connected to `localhost:8545`, account switching via `provider.getSigner(index)`, no MetaMask dependency
- **pinataService.js** - Upload files to Pinata, retrieve via gateway URL
- **contractService.js** - Wrapper functions for all contract interactions

---

### File Structure

```
bfe_mini/
├── contracts/
│   ├── AssetRegistry.sol
│   └── Marketplace.sol
├── scripts/
│   └── deploy.js
├── test/
│   ├── AssetRegistry.test.js
│   └── Marketplace.test.js
├── hardhat.config.js
├── package.json
├── frontend/
│   ├── index.html
│   ├── vite.config.js
│   ├── package.json
│   ├── src/
│   │   ├── main.jsx
│   │   ├── App.jsx
│   │   ├── index.css
│   │   ├── contracts/          ← ABI + addresses auto-copied here
│   │   │   ├── AssetRegistry.json
│   │   │   ├── Marketplace.json
│   │   │   └── addresses.json
│   │   ├── services/
│   │   │   ├── web3Service.js
│   │   │   ├── pinataService.js
│   │   │   └── contractService.js
│   │   ├── pages/
│   │   │   ├── Dashboard.jsx
│   │   │   ├── RegisterAsset.jsx
│   │   │   ├── MyAssets.jsx
│   │   │   ├── AssetDetail.jsx
│   │   │   ├── Marketplace.jsx
│   │   │   └── ListForSale.jsx
│   │   └── components/
│   │       ├── Navbar.jsx
│   │       ├── AssetCard.jsx
│   │       ├── OwnershipTimeline.jsx
│   │       ├── DocumentViewer.jsx
│   │       ├── TransactionModal.jsx
│   │       └── SearchFilter.jsx
│   └── .env                    ← Pinata API keys
└── README.md
```

---

## UI Design Direction

Premium **dark theme** with glassmorphism panels and accent gradients:

- **Color Palette**: Deep navy (`#0a0e27`), electric blue (`#667eea` → `#764ba2` gradient), emerald green for success states, warm amber for warnings
- **Typography**: Google Fonts - `Inter` for body, `Outfit` for headings
- **Cards**: Frosted glass effect (`backdrop-filter: blur`) with subtle borders
- **Animations**: Smooth page transitions, hover glow effects on cards, pulsing status indicators, skeleton loading states
- **Asset Type Indicators**: 🚗 Vehicle cards with blue accent, 🏠 Property cards with emerald accent
- **Ownership Timeline**: Vertical timeline with animated nodes and connecting lines
- **Dashboard**: Animated counters, mini charts for marketplace activity

---

## Cloud Integration (Pinata / IPFS)

### Upload Flow
1. User fills registration form + attaches documents (photos, RC copy, deed)
2. Frontend uploads files to Pinata → receives CID
3. Frontend creates metadata JSON (all form fields + document CIDs) → uploads to Pinata → receives metadata CID
4. Frontend calls `registerAsset(type, uniqueId, metadataCID)` on smart contract
5. Contract stores the CID hash on-chain

### Retrieval Flow
1. Frontend reads asset from contract → gets `metadataCID`
2. Fetches JSON from `https://gateway.pinata.cloud/ipfs/{CID}`
3. Renders documents and details in the UI

### Configuration
```env
VITE_PINATA_API_KEY=your_api_key
VITE_PINATA_SECRET_KEY=your_secret_key
VITE_PINATA_GATEWAY=https://gateway.pinata.cloud/ipfs/
```

---

## Verification Plan

### Automated Tests

```bash
# 1. Compile contracts
npx hardhat compile

# 2. Run smart contract tests
npx hardhat test

# 3. Start local node
npx hardhat node

# 4. Deploy contracts
npx hardhat run scripts/deploy.js --network localhost

# 5. Start frontend
cd frontend && npm run dev
```

**Smart contract tests will cover:**
- ✅ Register vehicle asset successfully
- ✅ Register real estate asset successfully
- ✅ Prevent duplicate registration (same VIN/Survey No.)
- ✅ Only owner can list asset for sale
- ✅ Buy asset transfers ownership and ETH
- ✅ Ownership history is recorded correctly
- ✅ Non-owner cannot transfer or list
- ✅ Reentrancy protection on buyAsset
- ✅ Pause/unpause functionality

### Manual Verification (Browser)
1. Open the app - it auto-connects to `localhost:8545` (no extension needed)
2. Select Account #0 from the dropdown → Register a test vehicle with uploaded document
3. View asset in "My Assets" 
4. List it for sale in Marketplace
5. Switch to Account #1 from the dropdown → Buy the asset
6. Verify ownership transfer and history timeline
7. Confirm IPFS document is viewable via Pinata gateway

---

## Execution Order

1. **Phase 1**: Hardhat project setup + smart contracts + tests
2. **Phase 2**: Deployment script + ABI export
3. **Phase 3**: Vite React frontend scaffold + routing
4. **Phase 4**: Web3 service + contract integration
5. **Phase 5**: Pinata/IPFS cloud integration
6. **Phase 6**: All pages + components with premium UI
7. **Phase 7**: End-to-end testing + polish
