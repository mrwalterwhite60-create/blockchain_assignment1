"""Compile Lab 2 Solidity contracts with solc 0.8.24, export ABIs, and execute
all scenarios (Normal Delivery, Temperature Breach, Negative Test, LoyaltyToken,
and lab2_interact Python flow) on a real local EVM (eth-tester / py-evm).
"""

import json
from pathlib import Path
import solcx
from eth_tester import EthereumTester, PyEVMBackend
from eth_tester.exceptions import TransactionFailed
from web3 import Web3, EthereumTesterProvider
from web3.exceptions import ContractLogicError

from lab2_interact import STATES, send, show_state

ROOT = Path(__file__).resolve().parent.parent


def compile_contracts():
    solcx.set_solc_version("0.8.24")
    escrow_src = (ROOT / "ColdChainEscrow.sol").read_text(encoding="utf-8")
    token_src = (ROOT / "LoyaltyToken.sol").read_text(encoding="utf-8")

    escrow_compiled = solcx.compile_source(
        escrow_src,
        output_values=["abi", "bin"],
        solc_version="0.8.24",
    )
    escrow_key = next(k for k in escrow_compiled if k.endswith(":ColdChainEscrow"))
    escrow_abi = escrow_compiled[escrow_key]["abi"]
    escrow_bin = escrow_compiled[escrow_key]["bin"]
    (ROOT / "ColdChainEscrow.abi.json").write_text(
        json.dumps(escrow_abi, indent=2), encoding="utf-8"
    )

    oz_path = ROOT / "node_modules" / "@openzeppelin"
    token_compiled = solcx.compile_source(
        token_src,
        output_values=["abi", "bin"],
        import_remappings=[f"@openzeppelin/={oz_path.as_posix()}/"],
        allow_paths=str(ROOT),
        solc_version="0.8.24",
    )
    token_key = next(k for k in token_compiled if k.endswith(":LoyaltyToken"))
    token_abi = token_compiled[token_key]["abi"]
    token_bin = token_compiled[token_key]["bin"]
    (ROOT / "LoyaltyToken.abi.json").write_text(
        json.dumps(token_abi, indent=2), encoding="utf-8"
    )

    return escrow_abi, escrow_bin, token_abi, token_bin


def run_verification():
    escrow_abi, escrow_bin, token_abi, token_bin = compile_contracts()

    tester = EthereumTester(PyEVMBackend())
    w3 = Web3(EthereumTesterProvider(tester))
    assert w3.is_connected()

    # Deterministic local test accounts (Buyer, Seller, Oracle)
    buyer_acct = w3.eth.account.create()
    seller_acct = w3.eth.account.create()
    oracle_acct = w3.eth.account.create()

    # Fund test accounts from genesis account[0]
    faucet = w3.eth.accounts[0]
    for acct in (buyer_acct, seller_acct, oracle_acct):
        w3.eth.wait_for_transaction_receipt(
            w3.eth.send_transaction(
                {"from": faucet, "to": acct.address, "value": w3.to_wei(5, "ether")}
            )
        )

    EscrowFactory = w3.eth.contract(abi=escrow_abi, bytecode=escrow_bin)
    TokenFactory = w3.eth.contract(abi=token_abi, bytecode=token_bin)

    results = {
        "accounts": {
            "buyer": buyer_acct.address,
            "seller": seller_acct.address,
            "oracle": oracle_acct.address,
        },
        "gas": {},
        "scenarios": {},
        "token": {},
    }

    # --- Scenario 1: Normal Delivery ---
    print("=== Scenario 1: Normal Delivery (tempX10 = 65 <= 80) ===")
    r_deploy1 = send(
        w3,
        buyer_acct,
        EscrowFactory.constructor(seller_acct.address, oracle_acct.address, 80),
    )
    escrow1 = w3.eth.contract(address=r_deploy1["contractAddress"], abi=escrow_abi)

    tx_fund1 = escrow1.functions.fund().build_transaction(
        {
            "from": buyer_acct.address,
            "value": w3.to_wei(0.001, "ether"),
            "nonce": w3.eth.get_transaction_count(buyer_acct.address),
        }
    )
    signed_fund1 = buyer_acct.sign_transaction(tx_fund1)
    r_fund1 = w3.eth.wait_for_transaction_receipt(
        w3.eth.send_raw_transaction(signed_fund1.raw_transaction)
    )
    print(f"fund() gasUsed={r_fund1['gasUsed']} state={STATES[escrow1.functions.state().call()]}")

    demo_hash = bytes.fromhex(
        "e5a97979daf401c10dd7fc435e964039409705abd9c9bad64aaffd054849e7d8"
    )
    r_read1 = send(w3, oracle_acct, escrow1.functions.reportReading(65, demo_hash))
    seller_bal_before = w3.eth.get_balance(seller_acct.address)
    r_conf1 = send(w3, oracle_acct, escrow1.functions.confirmDelivery())
    seller_bal_after = w3.eth.get_balance(seller_acct.address)

    s1_state = show_state(w3, escrow1)
    assert s1_state["state"] == "Delivered"
    assert s1_state["breached"] is False
    assert seller_bal_after - seller_bal_before == w3.to_wei(0.001, "ether")

    results["gas"]["deploy_escrow"] = r_deploy1["gasUsed"]
    results["gas"]["fund"] = r_fund1["gasUsed"]
    results["gas"]["reportReading_compliant"] = r_read1["gasUsed"]
    results["gas"]["confirmDelivery_delivered"] = r_conf1["gasUsed"]
    results["scenarios"]["normal_delivery"] = {
        "contract": r_deploy1["contractAddress"],
        "state": s1_state["state"],
        "breached": s1_state["breached"],
        "seller_payout_wei": str(seller_bal_after - seller_bal_before),
    }

    # --- Scenario 2: Temperature Breach + Negative Test ---
    print("\n=== Scenario 2: Temperature Breach (tempX10 = 95 > 80) & Negative Test ===")
    r_deploy2 = send(
        w3,
        buyer_acct,
        EscrowFactory.constructor(seller_acct.address, oracle_acct.address, 80),
    )
    escrow2 = w3.eth.contract(address=r_deploy2["contractAddress"], abi=escrow_abi)

    tx_fund2 = escrow2.functions.fund().build_transaction(
        {
            "from": buyer_acct.address,
            "value": w3.to_wei(0.001, "ether"),
            "nonce": w3.eth.get_transaction_count(buyer_acct.address),
        }
    )
    r_fund2 = w3.eth.wait_for_transaction_receipt(
        w3.eth.send_raw_transaction(buyer_acct.sign_transaction(tx_fund2).raw_transaction)
    )

    # Negative test: Seller tries to call reportReading -> must revert with "not allowed"
    neg_error = None
    try:
        escrow2.functions.reportReading(50, demo_hash).call({"from": seller_acct.address})
    except (ContractLogicError, TransactionFailed) as exc:
        neg_error = str(exc)
        print("Negative test reverted as expected:", neg_error)
    assert neg_error is not None and "not allowed" in neg_error

    r_read2 = send(w3, oracle_acct, escrow2.functions.reportReading(95, demo_hash))
    buyer_bal_before = w3.eth.get_balance(buyer_acct.address)
    r_conf2 = send(w3, oracle_acct, escrow2.functions.confirmDelivery())
    buyer_bal_after = w3.eth.get_balance(buyer_acct.address)

    s2_state = show_state(w3, escrow2)
    assert s2_state["state"] == "Refunded"
    assert s2_state["breached"] is True
    assert buyer_bal_after - buyer_bal_before == w3.to_wei(0.001, "ether")

    results["gas"]["reportReading_breach"] = r_read2["gasUsed"]
    results["gas"]["confirmDelivery_refunded"] = r_conf2["gasUsed"]
    results["scenarios"]["breach_refund"] = {
        "contract": r_deploy2["contractAddress"],
        "state": s2_state["state"],
        "breached": s2_state["breached"],
        "buyer_refund_wei": str(buyer_bal_after - buyer_bal_before),
    }
    results["scenarios"]["negative_test"] = {
        "caller": "Seller",
        "method": "reportReading(50, ...)",
        "reverted": True,
        "reason": neg_error,
    }

    # --- Part D: ERC-20 LoyaltyToken ---
    print("\n=== Part D: LoyaltyToken (AITU Loyalty Point, ALP) ===")
    r_tok_deploy = send(w3, buyer_acct, TokenFactory.constructor())
    token = w3.eth.contract(address=r_tok_deploy["contractAddress"], abi=token_abi)
    transfer_amt = 100 * 10**18
    r_tok_xfer = send(
        w3, buyer_acct, token.functions.transfer(seller_acct.address, transfer_amt)
    )
    buyer_alp = token.functions.balanceOf(buyer_acct.address).call()
    seller_alp = token.functions.balanceOf(seller_acct.address).call()
    print(f"Buyer ALP : {buyer_alp / 10**18:,.0f} ALP")
    print(f"Seller ALP: {seller_alp / 10**18:,.0f} ALP")
    assert buyer_alp == 999_900 * 10**18
    assert seller_alp == 100 * 10**18

    results["token"] = {
        "contract": r_tok_deploy["contractAddress"],
        "name": token.functions.name().call(),
        "symbol": token.functions.symbol().call(),
        "decimals": token.functions.decimals().call(),
        "deploy_gasUsed": r_tok_deploy["gasUsed"],
        "transfer_gasUsed": r_tok_xfer["gasUsed"],
        "buyer_balance_alp": str(buyer_alp // 10**18),
        "seller_balance_alp": str(seller_alp // 10**18),
    }

    # --- Part E: Python Interaction Flow (Escrow #3) ---
    print("\n=== Part E: Python Interaction Flow (Escrow #3, keccak('demo batch #1')) ===")
    r_deploy3 = send(
        w3,
        buyer_acct,
        EscrowFactory.constructor(seller_acct.address, oracle_acct.address, 80),
    )
    escrow3 = w3.eth.contract(address=r_deploy3["contractAddress"], abi=escrow_abi)
    tx_fund3 = escrow3.functions.fund().build_transaction(
        {
            "from": buyer_acct.address,
            "value": w3.to_wei(0.001, "ether"),
            "nonce": w3.eth.get_transaction_count(buyer_acct.address),
        }
    )
    w3.eth.wait_for_transaction_receipt(
        w3.eth.send_raw_transaction(buyer_acct.sign_transaction(tx_fund3).raw_transaction)
    )
    initial_s3 = show_state(w3, escrow3)
    data_hash3 = Web3.keccak(text="demo batch #1")
    r_read3 = send(w3, oracle_acct, escrow3.functions.reportReading(65, data_hash3))
    r_conf3 = send(w3, oracle_acct, escrow3.functions.confirmDelivery())
    final_s3 = show_state(w3, escrow3)
    assert final_s3["state"] == "Delivered"

    results["scenarios"]["python_part_e"] = {
        "contract": r_deploy3["contractAddress"],
        "initial_state": initial_s3["state"],
        "final_state": final_s3["state"],
        "report_gasUsed": r_read3["gasUsed"],
        "confirm_gasUsed": r_conf3["gasUsed"],
        "data_hash": Web3.to_hex(data_hash3),
    }

    (ROOT / "assets").mkdir(exist_ok=True)
    out_json = ROOT / "assets" / "lab2_local_results.json"
    out_json.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nAll Lab 2 local EVM assertions passed! Saved metrics to {out_json}")


if __name__ == "__main__":
    run_verification()
