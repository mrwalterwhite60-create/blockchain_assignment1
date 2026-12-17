"""Lab 2 - Interact with the deployed ColdChainEscrow contract from Python (web3.py v7+).

Set environment variables first (never hard-code keys; use TEST accounts only):
    SEPOLIA_RPC_URL, ESCROW_ADDRESS, ORACLE_TEST_KEY

Save the contract ABI from Remix (Solidity Compiler tab -> ABI button) or
local compilation as ColdChainEscrow.abi.json.
"""

import json
import os
import time
from pathlib import Path
from web3 import Web3
from web3.exceptions import ContractLogicError, Web3RPCError

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

STATES = ["Created", "Funded", "Delivered", "Refunded"]
ABI_PATH = Path(__file__).resolve().parent / "ColdChainEscrow.abi.json"


def _require_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(
            f"Missing required environment variable: {name}. "
            "Configure it in your shell, Colab Secrets, or a local .env file."
        )
    return value


def connect(rpc_url: str | None = None, escrow_address: str | None = None):
    """Connect to the Ethereum RPC endpoint and bind the ColdChainEscrow contract."""
    rpc = rpc_url or _require_env("SEPOLIA_RPC_URL")
    addr = escrow_address or _require_env("ESCROW_ADDRESS")
    w3 = Web3(Web3.HTTPProvider(rpc))
    assert w3.is_connected(), "RPC not reachable"
    with open(ABI_PATH, "r", encoding="utf-8") as f:
        abi = json.load(f)
    escrow = w3.eth.contract(address=Web3.to_checksum_address(addr), abi=abi)
    return w3, escrow


def show_state(w3: Web3, escrow) -> dict:
    """Print and return the current on-chain state of the ColdChainEscrow instance."""
    snapshot = {
        "buyer": escrow.functions.buyer().call(),
        "seller": escrow.functions.seller().call(),
        "oracle": escrow.functions.oracle().call(),
        "state": STATES[escrow.functions.state().call()],
        "price_eth": w3.from_wei(escrow.functions.price().call(), "ether"),
        "breached": escrow.functions.breached().call(),
    }
    print("buyer   :", snapshot["buyer"])
    print("seller  :", snapshot["seller"])
    print("state   :", snapshot["state"])
    print("price   :", snapshot["price_eth"], "ETH")
    print("breached:", snapshot["breached"])
    return snapshot


def send(w3: Web3, account, fn, retries: int = 4):
    """Build, sign, and send a contract call; return the transaction receipt."""
    for attempt in range(retries):
        try:
            nonce = max(
                w3.eth.get_transaction_count(account.address, "latest"),
                w3.eth.get_transaction_count(account.address, "pending"),
            )
            tx = fn.build_transaction({"from": account.address, "nonce": nonce})
            signed = account.sign_transaction(tx)
            tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
            receipt = w3.eth.wait_for_transaction_receipt(tx_hash)
            gas_price = receipt.get("effectiveGasPrice", tx.get("gasPrice", 0))
            cost_eth = w3.from_wei(receipt["gasUsed"] * gas_price, "ether")
            print(
                f"tx {Web3.to_hex(receipt['transactionHash'])} status={receipt['status']} "
                f"gasUsed={receipt['gasUsed']} cost={cost_eth} ETH"
            )
            return receipt
        except (ContractLogicError, Web3RPCError):
            if attempt == retries - 1:
                raise
            time.sleep(2.5)


if __name__ == "__main__":
    w3, escrow = connect()
    oracle = w3.eth.account.from_key(_require_env("ORACLE_TEST_KEY"))
    print("--- Initial Contract State ---")
    show_state(w3, escrow)

    temp_x10 = 65  # 6.5 C, within the 8.0 C limit
    data_hash = Web3.keccak(text="demo batch #1")  # fingerprint of off-chain data
    print("\n--- Submitting Oracle Reading & Confirming Delivery ---")
    send(w3, oracle, escrow.functions.reportReading(temp_x10, data_hash))
    send(w3, oracle, escrow.functions.confirmDelivery())

    print("\n--- Final Contract State ---")
    show_state(w3, escrow)
