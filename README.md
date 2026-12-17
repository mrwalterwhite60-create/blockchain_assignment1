# Assignment 1 — Blockchain Lab Portfolio (Labs 1–2)

**Author:** Alinur S.  
**Group:** AIB-2401  
**Course:** Blockchain Technologies  

This repository contains the complete, reproducible implementation and verification suite for **Lab 1 (Minimal Blockchain in Python)** and **Lab 2 (Cold-Chain Escrow Smart Contract, ERC-20 Loyalty Token, Web3 Interaction, and Fee Economics)**.

---

## Repository Structure

| File | Description |
| :--- | :--- |
| `lab1_blockchain.ipynb` | Executed Jupyter notebook covering SHA-256 avalanche effect (`A1`), Proof-of-Work mining benchmarks for difficulties 3–6 (`A2`), tamper-evidence & history rewriting (`A3`), business translation (`A4`), ECDSA forgery/impersonation (`B1–B2`), stateful balance/double-spending bonus extension (`B3`), and Lab 1 theory answers. |
| `ColdChainEscrow.sol` | Solidity `^0.8.24` escrow smart contract for refrigerated shipment settlement with oracle temperature breach protection and Checks-Effects-Interactions ordering. |
| `LoyaltyToken.sol` | OpenZeppelin-based ERC-20 token (`AITU Loyalty Point`, symbol `ALP`, 1,000,000 supply minted to deployer). |
| `ColdChainEscrow.abi.json` | Compiled ABI of `ColdChainEscrow.sol` (`solc 0.8.24`). |
| `LoyaltyToken.abi.json` | Compiled ABI of `LoyaltyToken.sol` (`solc 0.8.24`). |
| `lab2_interact.py` | Python `web3.py` v7+ script to connect to Sepolia RPC, inspect contract state, submit oracle sensor readings (`keccak("demo batch #1")`), and settle delivery. |
| `scripts/verify_lab2_local.py` | Compiles both Solidity contracts locally (`solc 0.8.24`) and runs all Lab 2 scenarios (normal delivery, temperature breach, unauthorized seller revert `"not allowed"`, ERC-20 transfer, and Python flow) on an in-memory EVM (`eth-tester` / `py-evm`). |
| `scripts/deploy_sepolia.py` | Optional automated Sepolia deployment and scenario runner using test keys from `.env` (never committed). |
| `scripts/build_report.py` | Generates the 5-page portfolio report `Assignment1_Report_Alinur_S.pdf` directly from executed notebook outputs, EVM gas metrics, and market rates. |
| `Assignment1_Report_Alinur_S.pdf` | Final 5-page PDF portfolio report (Labs 1–2, Fee Economics Memo, Theory Answers, AI Use Statement). |

---

## Security Hygiene

* **Zero private keys or secrets** are stored anywhere in this repository.
* `.env` and `sepolia_receipts.json` are excluded via `.gitignore`.
* Only use dedicated **testnet-only** accounts for Sepolia transactions.

---

## Quick Start & Reproducibility

### 1. Lab 1 (Python Blockchain)
```bash
pip install ecdsa matplotlib jupyter
jupyter nbconvert --to notebook --execute --inplace lab1_blockchain.ipynb
```

### 2. Lab 2 Local EVM Verification
```bash
npm install
pip install web3 py-solc-x eth-tester py-evm
PYTHONPATH=. python scripts/verify_lab2_local.py
```

### 3. Lab 2 Sepolia Interaction (`lab2_interact.py`)
Copy `.env.example` to `.env` (or export environment variables):
```bash
export SEPOLIA_RPC_URL="https://ethereum-sepolia-rpc.publicnode.com"
export ESCROW_ADDRESS="<deployed_escrow_address>"
export ORACLE_TEST_KEY="<sepolia_oracle_test_private_key>"
python lab2_interact.py
```
*(In Remix IDE, place `ColdChainEscrow.sol` and `LoyaltyToken.sol` under `contracts/` before compiling with `0.8.24+`.)*
