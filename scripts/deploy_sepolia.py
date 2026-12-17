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
import time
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
    if not value_nonempty(val):
        raise RuntimeError(f"Missing environment variable: {name}")
    return val


def value_nonempty(val: str) -> bool:
    return bool(val)


def wait_state(contract, expected_idx: int, timeout: int = 30):
    """Wait until load-balanced RPC nodes report the expected contract state."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if contract.functions.state().call() == expected_idx:
            return
        time.sleep(1.5)


def send_with_retry(w3, account, fn, attempts: int = 5):
    """Retry transiently reverted estimateGas on load-balanced public RPCs."""
    for i in range(attempts):
        try:
            return send(w3, account, fn)
        except ContractLogicError:
            if i == attempts - 1:
                raise
            time.sleep(2.0)


def fund_escrow(w3, buyer, escrow):
    tx = escrow.functions.fund().build_transaction({
        "from": buyer.address,
        "value": w3.to_wei(0.001, "ether"),
        "nonce": w3.eth.get_transaction_count(buyer.address),
    })
    receipt = w3.eth.wait_for_transaction_receipt(
        w3.eth.send_raw_transaction(buyer.sign_transaction(tx).raw_transaction)
    )
    print(f"fund tx {Web3.to_hex(receipt['transactionHash'])} status={receipt['status']} gasUsed={receipt['gasUsed']}")
    wait_state(escrow, 1)
    return receipt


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

    # Scenario 1 (reuse already-funded Escrow #1 if present, else deploy fresh)
    r_d1 = send_with_retry(w3, buyer, Escrow.constructor(seller_addr, oracle.address, 80))
    time.sleep(2.0)
    e1 = w3.eth.contract(address=r_d1["contractAddress"], abi=escrow_abi)
    r_f1 = fund_escrow(w3, buyer, e1)
    demo_hash = bytes.fromhex("e5a97979daf401c10dd7fc435e964039409705abd9c9bad64aaffd054849e7d8")
    r_r1 = send_with_retry(w3, oracle, e1.functions.reportReading(65, demo_hash))
    time.sleep(2.0)
    r_c1 = send_with_retry(w3, oracle, e1.functions.confirmDelivery())
    wait_state(e1, 2)

    receipts["scenario1"] = {
        "contract": r_d1["contractAddress"],
        "deploy_tx": Web3.to_hex(r_d1["transactionHash"]),
        "fund_tx": Web3.to_hex(r_f1["transactionHash"]),
        "report_tx": Web3.to_hex(r_r1["transactionHash"]),
        "confirm_tx": Web3.to_hex(r_c1["transactionHash"]),
        "gas": {
            "deploy": r_d1["gasUsed"],
            "fund": r_f1["gasUsed"],
            "report": r_r1["gasUsed"],
            "confirm": r_c1["gasUsed"],
        },
        "state": STATES[e1.functions.state().call()],
        "breached": e1.functions.breached().call(),
    }

    # Scenario 2 + negative test
    r_d2 = send_with_retry(w3, buyer, Escrow.constructor(seller_addr, oracle.address, 80))
    time.sleep(2.0)
    e2 = w3.eth.contract(address=r_d2["contractAddress"], abi=escrow_abi)
    r_f2 = fund_escrow(w3, buyer, e2)
    neg_reason = None
    try:
        e2.functions.reportReading(50, demo_hash).call({"from": seller_addr})
    except ContractLogicError as exc:
        neg_reason = str(exc)
    r_r2 = send_with_retry(w3, oracle, e2.functions.reportReading(95, demo_hash))
    time.sleep(2.0)
    r_c2 = send_with_retry(w3, oracle, e2.functions.confirmDelivery())
    wait_state(e2, 3)

    receipts["scenario2"] = {
        "contract": r_d2["contractAddress"],
        "deploy_tx": Web3.to_hex(r_d2["transactionHash"]),
        "fund_tx": Web3.to_hex(r_f2["transactionHash"]),
        "report_tx": Web3.to_hex(r_r2["transactionHash"]),
        "confirm_tx": Web3.to_hex(r_c2["transactionHash"]),
        "gas": {
            "deploy": r_d2["gasUsed"],
            "fund": r_f2["gasUsed"],
            "report": r_r2["gasUsed"],
            "confirm": r_c2["gasUsed"],
        },
        "state": STATES[e2.functions.state().call()],
        "breached": e2.functions.breached().call(),
        "negative_call_error": neg_reason,
    }

    # LoyaltyToken
    r_td = send_with_retry(w3, buyer, Token.constructor())
    time.sleep(2.0)
    tok = w3.eth.contract(address=r_td["contractAddress"], abi=token_abi)
    r_tx = send_with_retry(w3, buyer, tok.functions.transfer(seller_addr, 100 * 10**18))
    time.sleep(2.0)
    receipts["loyalty_token"] = {
        "contract": r_td["contractAddress"],
        "deploy_tx": Web3.to_hex(r_td["transactionHash"]),
        "transfer_tx": Web3.to_hex(r_tx["transactionHash"]),
        "deploy_gas": r_td["gasUsed"],
        "transfer_gas": r_tx["gasUsed"],
        "buyer_balance": str(tok.functions.balanceOf(buyer.address).call() // 10**18),
        "seller_balance": str(tok.functions.balanceOf(seller_addr).call() // 10**18),
    }

    # Part E: Escrow #3 + lab2_interact flow
    r_d3 = send_with_retry(w3, buyer, Escrow.constructor(seller_addr, oracle.address, 80))
    time.sleep(2.0)
    e3 = w3.eth.contract(address=r_d3["contractAddress"], abi=escrow_abi)
    r_f3 = fund_escrow(w3, buyer, e3)
    init_state_3 = STATES[e3.functions.state().call()]
    data_hash3 = Web3.keccak(text="demo batch #1")
    r_r3 = send_with_retry(w3, oracle, e3.functions.reportReading(65, data_hash3))
    time.sleep(2.0)
    r_c3 = send_with_retry(w3, oracle, e3.functions.confirmDelivery())
    wait_state(e3, 2)
    receipts["part_e"] = {
        "contract": r_d3["contractAddress"],
        "deploy_tx": Web3.to_hex(r_d3["transactionHash"]),
        "fund_tx": Web3.to_hex(r_f3["transactionHash"]),
        "report_tx": Web3.to_hex(r_r3["transactionHash"]),
        "confirm_tx": Web3.to_hex(r_c3["transactionHash"]),
        "data_hash": Web3.to_hex(data_hash3),
        "initial_state": init_state_3,
        "final_state": STATES[e3.functions.state().call()],
        "report_gas": r_r3["gasUsed"],
        "confirm_gas": r_c3["gasUsed"],
    }

    out = ROOT / "sepolia_receipts.json"
    out.write_text(json.dumps(receipts, indent=2), encoding="utf-8")
    print("Saved real Sepolia receipts to", out)


if __name__ == "__main__":
    main()
