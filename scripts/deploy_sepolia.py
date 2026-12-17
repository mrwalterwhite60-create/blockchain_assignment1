"""Optional helper to execute all Lab 2 scenarios on Ethereum Sepolia using
test accounts defined in environment variables / .env (never commit secrets).

Required env vars:
    SEPOLIA_RPC_URL
    BUYER_TEST_KEY
    ORACLE_TEST_KEY
    SELLER_ADDRESS
    (optional) SELLER_TEST_KEY  # to send an actual on-chain negative test tx
"""

import json
import os
from pathlib import Path
from web3 import Web3
from web3.exceptions import ContractLogicError

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from lab2_interact import STATES, send

ROOT = Path(__file__).resolve().parent.parent


def _env(name: str) -> str:
    val = os.environ.get(name, "").strip()
    if not val:
        raise RuntimeError(f"Missing environment variable: {name}")
    return val


def main():
    w3 = Web3(Web3.HTTPProvider(_env("SEPOLIA_RPC_URL")))
    assert w3.is_connected(), "Could not connect to SEPOLIA_RPC_URL"

    buyer = w3.eth.account.from_key(_env("BUYER_TEST_KEY"))
    oracle = w3.eth.account.from_key(_env("ORACLE_TEST_KEY"))
    seller_addr = Web3.to_checksum_address(_env("SELLER_ADDRESS"))

    escrow_abi = json.loads((ROOT / "ColdChainEscrow.abi.json").read_text(encoding="utf-8"))
    token_abi = json.loads((ROOT / "LoyaltyToken.abi.json").read_text(encoding="utf-8"))

    # Compile bytecode on the fly if solcx is available
    import solcx
    solcx.set_solc_version("0.8.24")
    e_bin = solcx.compile_source(
        (ROOT / "ColdChainEscrow.sol").read_text(encoding="utf-8"),
        output_values=["bin"],
        solc_version="0.8.24",
    )["<stdin>:ColdChainEscrow"]["bin"]
    oz = ROOT / "node_modules" / "@openzeppelin"
    t_bin = solcx.compile_source(
        (ROOT / "LoyaltyToken.sol").read_text(encoding="utf-8"),
        output_values=["bin"],
        import_remappings=[f"@openzeppelin/={oz.as_posix()}/"],
        allow_paths=str(ROOT),
        solc_version="0.8.24",
    )["<stdin>:LoyaltyToken"]["bin"]

    Escrow = w3.eth.contract(abi=escrow_abi, bytecode=e_bin)
    Token = w3.eth.contract(abi=token_abi, bytecode=t_bin)

    receipts = {
        "network": "Sepolia",
        "buyer": buyer.address,
        "seller": seller_addr,
        "oracle": oracle.address,
    }

    # Scenario 1
    r_d1 = send(w3, buyer, Escrow.constructor(seller_addr, oracle.address, 80))
    e1 = w3.eth.contract(address=r_d1["contractAddress"], abi=escrow_abi)
    tx_f1 = e1.functions.fund().build_transaction({
        "from": buyer.address,
        "value": w3.to_wei(0.001, "ether"),
        "nonce": w3.eth.get_transaction_count(buyer.address),
    })
    r_f1 = w3.eth.wait_for_transaction_receipt(
        w3.eth.send_raw_transaction(buyer.sign_transaction(tx_f1).raw_transaction)
    )
    demo_hash = bytes.fromhex("e5a97979daf401c10dd7fc435e964039409705abd9c9bad64aaffd054849e7d8")
    r_r1 = send(w3, oracle, e1.functions.reportReading(65, demo_hash))
    r_c1 = send(w3, oracle, e1.functions.confirmDelivery())

    receipts["scenario1"] = {
        "contract": r_d1["contractAddress"],
        "deploy_tx": Web3.to_hex(r_d1["transactionHash"]),
        "fund_tx": Web3.to_hex(r_f1["transactionHash"]),
        "report_tx": Web3.to_hex(r_r1["transactionHash"]),
        "confirm_tx": Web3.to_hex(r_c1["transactionHash"]),
        "state": STATES[e1.functions.state().call()],
    }

    # Scenario 2 + negative test
    r_d2 = send(w3, buyer, Escrow.constructor(seller_addr, oracle.address, 80))
    e2 = w3.eth.contract(address=r_d2["contractAddress"], abi=escrow_abi)
    tx_f2 = e2.functions.fund().build_transaction({
        "from": buyer.address,
        "value": w3.to_wei(0.001, "ether"),
        "nonce": w3.eth.get_transaction_count(buyer.address),
    })
    r_f2 = w3.eth.wait_for_transaction_receipt(
        w3.eth.send_raw_transaction(buyer.sign_transaction(tx_f2).raw_transaction)
    )
    neg_reason = None
    try:
        e2.functions.reportReading(50, demo_hash).call({"from": seller_addr})
    except ContractLogicError as exc:
        neg_reason = str(exc)
    r_r2 = send(w3, oracle, e2.functions.reportReading(95, demo_hash))
    r_c2 = send(w3, oracle, e2.functions.confirmDelivery())

    receipts["scenario2"] = {
        "contract": r_d2["contractAddress"],
        "deploy_tx": Web3.to_hex(r_d2["transactionHash"]),
        "fund_tx": Web3.to_hex(r_f2["transactionHash"]),
        "report_tx": Web3.to_hex(r_r2["transactionHash"]),
        "confirm_tx": Web3.to_hex(r_c2["transactionHash"]),
        "state": STATES[e2.functions.state().call()],
        "negative_call_error": neg_reason,
    }

    # LoyaltyToken
    r_td = send(w3, buyer, Token.constructor())
    tok = w3.eth.contract(address=r_td["contractAddress"], abi=token_abi)
    r_tx = send(w3, buyer, tok.functions.transfer(seller_addr, 100 * 10**18))
    receipts["loyalty_token"] = {
        "contract": r_td["contractAddress"],
        "deploy_tx": Web3.to_hex(r_td["transactionHash"]),
        "transfer_tx": Web3.to_hex(r_tx["transactionHash"]),
        "buyer_balance": str(tok.functions.balanceOf(buyer.address).call() // 10**18),
        "seller_balance": str(tok.functions.balanceOf(seller_addr).call() // 10**18),
    }

    out = ROOT / "sepolia_receipts.json"
    out.write_text(json.dumps(receipts, indent=2), encoding="utf-8")
    print("Saved real Sepolia receipts to", out)


if __name__ == "__main__":
    main()
