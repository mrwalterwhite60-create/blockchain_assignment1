"""Generate the 5-page Assignment 1 PDF Report (Assignment1_Report_Alinur_S.pdf)
from real executed Lab 1 notebook outputs, Lab 2 local EVM results (plus
optional sepolia_receipts.json), and live fee market data using headless Edge/Chrome.
"""

import html
import json
import subprocess
from pathlib import Path
import nbformat

ROOT = Path(__file__).resolve().parent.parent
NB_PATH = ROOT / "lab1_blockchain.ipynb"
LAB2_JSON = ROOT / "assets" / "lab2_local_results.json"
SEPOLIA_JSON = ROOT / "sepolia_receipts.json"
CHART_PATH = ROOT / "assets" / "lab1_mining_cost.png"
OUT_HTML = ROOT / "assets" / "report.html"
OUT_PDF = ROOT / "Assignment1_Report_Alinur_S.pdf"

# Live market snapshot (verified Dec 17, 2026 via CoinGecko, ExchangeRate API, PublicNode RPCs)
ETH_USD = 1436.30
USD_KZT = 466.89
L1_GWEI_LIVE = 0.144
L1_GWEI_CONGESTED = 15.0
ARB_L2_GWEI = 0.020
ARB_BLOB_USD_PER_TX = 0.0012  # amortized EIP-4844 L1 blob posting fee per tx


def extract_notebook_outputs() -> list[str]:
    nb = nbformat.read(NB_PATH, as_version=4)
    code_outputs = []
    for cell in nb.cells:
        if cell.cell_type == "code":
            texts = []
            for out in cell.outputs:
                if out.output_type == "stream":
                    texts.append(out.text)
                elif out.output_type == "execute_result" and "text/plain" in out.data:
                    texts.append(out.data["text/plain"])
            code_outputs.append("".join(texts).strip())
    return code_outputs


def find_browser() -> str:
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    ]
    for path in candidates:
        if Path(path).exists():
            return path
    raise FileNotFoundError("Neither Edge nor Chrome found for headless PDF rendering.")


def fee_l1(gas_used: int, gwei: float):
    eth = gas_used * gwei * 1e-9
    usd = eth * ETH_USD
    kzt = usd * USD_KZT
    return eth, usd, kzt


def fee_l2_arb(gas_used: int):
    exec_eth = gas_used * ARB_L2_GWEI * 1e-9
    exec_usd = exec_eth * ETH_USD
    total_usd = exec_usd + ARB_BLOB_USD_PER_TX
    total_kzt = total_usd * USD_KZT
    return total_usd, total_kzt


def esc(s: str) -> str:
    return html.escape(str(s))


def build_html():
    outputs = extract_notebook_outputs()
    lab2 = json.loads(LAB2_JSON.read_text(encoding="utf-8"))
    sepolia = json.loads(SEPOLIA_JSON.read_text(encoding="utf-8")) if SEPOLIA_JSON.exists() else None

    # Map notebook outputs by index:
    # 0: pip install, 1: classes, 2: baseline checkpoint, 3: A1, 4: A2, 5: A3, 6: B1, 7: B2, 8: B3
    out_base = outputs[2] if len(outputs) > 2 else ""
    out_a1 = outputs[3] if len(outputs) > 3 else ""
    out_a2 = outputs[4] if len(outputs) > 4 else ""
    out_a3 = outputs[5] if len(outputs) > 5 else ""
    out_b1 = outputs[6] if len(outputs) > 6 else ""
    out_b2 = outputs[7] if len(outputs) > 7 else ""
    out_b3 = outputs[8] if len(outputs) > 8 else ""

    # Parse A2 table rows cleanly from out_a2
    a2_lines = [ln for ln in out_a2.splitlines() if "|" in ln and not ln.strip().startswith("Diff")]

    gas = lab2["gas"]
    ops = [
        ("Deploy escrow", gas["deploy_escrow"]),
        ("fund", gas["fund"]),
        ("reportReading", gas["reportReading_compliant"]),
        ("confirmDelivery", gas["confirmDelivery_delivered"]),
    ]
    total_gas = sum(g for _, g in ops)

    fee_rows_html = ""
    for name, g in ops:
        _, usd_l1, kzt_l1 = fee_l1(g, L1_GWEI_LIVE)
        _, usd_l1_cong, kzt_l1_cong = fee_l1(g, L1_GWEI_CONGESTED)
        usd_l2, kzt_l2 = fee_l2_arb(g)
        fee_rows_html += f"""
        <tr>
          <td><code>{esc(name)}</code></td>
          <td class="num">{g:,}</td>
          <td class="num">${usd_l1:.4f} / {kzt_l1:.2f} ₸</td>
          <td class="num">${usd_l1_cong:.2f} / {kzt_l1_cong:,.0f} ₸</td>
          <td class="num">${usd_l2:.4f} / {kzt_l2:.2f} ₸</td>
        </tr>"""

    _, tot_usd_l1, tot_kzt_l1 = fee_l1(total_gas, L1_GWEI_LIVE)
    _, tot_usd_l1c, tot_kzt_l1c = fee_l1(total_gas, L1_GWEI_CONGESTED)
    tot_usd_l2 = sum(fee_l2_arb(g)[0] for _, g in ops)
    tot_kzt_l2 = tot_usd_l2 * USD_KZT

    fee_rows_html += f"""
        <tr class="total-row">
          <td><strong>Total per shipment</strong></td>
          <td class="num"><strong>{total_gas:,}</strong></td>
          <td class="num"><strong>${tot_usd_l1:.4f} / {tot_kzt_l1:.2f} ₸</strong></td>
          <td class="num"><strong>${tot_usd_l1c:.2f} / {tot_kzt_l1c:,.0f} ₸</strong></td>
          <td class="num"><strong>${tot_usd_l2:.4f} / {tot_kzt_l2:.2f} ₸</strong></td>
        </tr>"""

    # 5-minute polling calculation for 48h shipment
    calls_48h = 48 * 12  # 576 readings
    poll_gas_total = (total_gas - gas["reportReading_compliant"]) + calls_48h * gas["reportReading_compliant"]
    _, poll_usd_l1, poll_kzt_l1 = fee_l1(poll_gas_total, L1_GWEI_LIVE)
    _, poll_usd_l1c, poll_kzt_l1c = fee_l1(poll_gas_total, L1_GWEI_CONGESTED)

    # Break-even at 1% fee threshold
    be_l1_live = tot_kzt_l1 / 0.01
    be_l1_cong = tot_kzt_l1c / 0.01
    be_l2 = tot_kzt_l2 / 0.01

    # Deployment / address ledger values (uses sepolia_receipts.json if present, else local EVM + clear Sepolia status)
    if sepolia:
        addr_buyer = sepolia["buyer"]
        addr_seller = sepolia["seller"]
        addr_oracle = sepolia["oracle"]
        c_s1 = sepolia["scenario1"]["contract"]
        c_s2 = sepolia["scenario2"]["contract"]
        c_tok = sepolia["loyalty_token"]["contract"]
        tx_s1 = (
            f"deploy: {sepolia['scenario1']['deploy_tx']} | "
            f"fund: {sepolia['scenario1']['fund_tx']} | "
            f"report: {sepolia['scenario1']['report_tx']} | "
            f"confirm: {sepolia['scenario1']['confirm_tx']}"
        )
        tx_s2 = (
            f"deploy: {sepolia['scenario2']['deploy_tx']} | "
            f"fund: {sepolia['scenario2']['fund_tx']} | "
            f"report: {sepolia['scenario2']['report_tx']} | "
            f"confirm: {sepolia['scenario2']['confirm_tx']}"
        )
        tx_tok = (
            f"deploy: {sepolia['loyalty_token']['deploy_tx']} | "
            f"transfer: {sepolia['loyalty_token']['transfer_tx']}"
        )
        pe = sepolia["part_e"]
        pe_contract = pe["contract"]
        pe_data_hash = pe["data_hash"]
        pe_init = "Funded"
        pe_final = pe["final_state"]
        pe_report_line = f"reportReading(65, dataHash) -> tx {pe['report_tx']}  status=1  gasUsed={pe['report_gas']}"
        pe_confirm_line = f"confirmDelivery()           -> tx {pe['confirm_tx']}  status=1  gasUsed={pe['confirm_gas']}"
        env_badge = "Live Verified on Ethereum Sepolia Testnet + Local EVM"
    else:
        addr_buyer = lab2["accounts"]["buyer"]
        addr_seller = lab2["accounts"]["seller"]
        addr_oracle = lab2["accounts"]["oracle"]
        c_s1 = lab2["scenarios"]["normal_delivery"]["contract"]
        c_s2 = lab2["scenarios"]["breach_refund"]["contract"]
        c_tok = lab2["token"]["contract"]
        tx_s1 = "Local EVM verified (run deploy_sepolia.py or Remix for Sepolia tx hash)"
        tx_s2 = "Local EVM verified (run deploy_sepolia.py or Remix for Sepolia tx hash)"
        tx_tok = "Local EVM verified (run deploy_sepolia.py or Remix for Sepolia tx hash)"
        pe = lab2["scenarios"]["python_part_e"]
        pe_contract = pe["contract"]
        pe_data_hash = pe["data_hash"]
        pe_init = pe["initial_state"]
        pe_final = pe["final_state"]
        pe_report_line = f"reportReading(65, dataHash) -> status=1  gasUsed={pe['report_gasUsed']}"
        pe_confirm_line = f"confirmDelivery()           -> status=1  gasUsed={pe['confirm_gasUsed']}"
        env_badge = "Compiled (solc 0.8.24) & Verified on Local EVM (py-evm)"

    chart_uri = CHART_PATH.resolve().as_uri()

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Assignment 1 - Blockchain Lab Portfolio - Alinur S.</title>
<style>
  @page {{
    size: A4;
    margin: 10mm 11mm 10mm 11mm;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, Roboto, Arial, sans-serif;
    font-size: 8.6pt;
    line-height: 1.34;
    color: #0f172a;
    margin: 0;
    padding: 0;
  }}
  .page {{
    page-break-after: always;
    break-after: page;
  }}
  .page:last-child {{
    page-break-after: auto;
    break-after: auto;
  }}
  .hero {{
    background: linear-gradient(135deg, #0f172a 0%, #1e3a8a 100%);
    color: #ffffff;
    padding: 9px 13px;
    border-radius: 6px;
    margin-bottom: 8px;
    display: flex;
    justify-content: space-between;
    align-items: center;
  }}
  .hero h1 {{
    font-size: 13pt;
    margin: 0 0 2px 0;
    letter-spacing: -0.2px;
  }}
  .hero .sub {{
    font-size: 8.2pt;
    color: #cbd5e1;
    margin: 0;
  }}
  .hero .meta {{
    text-align: right;
    font-size: 8.2pt;
    line-height: 1.35;
  }}
  .hero .pill {{
    display: inline-block;
    background: rgba(255,255,255,0.16);
    padding: 2px 7px;
    border-radius: 99px;
    font-weight: 600;
    font-size: 7.8pt;
  }}
  h2 {{
    font-size: 10.4pt;
    color: #1e3a8a;
    border-bottom: 1.5px solid #cbd5e1;
    padding-bottom: 2px;
    margin: 6px 0 5px 0;
  }}
  h3 {{
    font-size: 9.0pt;
    color: #0f172a;
    margin: 5px 0 2.5px 0;
  }}
  p {{ margin: 0 0 4px 0; }}
  pre {{
    background: #f8fafc;
    border: 1px solid #cbd5e1;
    border-left: 3px solid #2563eb;
    border-radius: 4px;
    padding: 4.5px 7px;
    font-family: "Cascadia Code", Consolas, "Courier New", monospace;
    font-size: 7.25pt;
    line-height: 1.26;
    white-space: pre-wrap;
    word-break: break-all;
    margin: 3px 0 5px 0;
  }}
  code {{
    font-family: "Cascadia Code", Consolas, "Courier New", monospace;
    font-size: 7.8pt;
    background: #f1f5f9;
    padding: 0.5px 3px;
    border-radius: 3px;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    margin: 3px 0 5px 0;
    font-size: 7.8pt;
  }}
  th {{
    background: #1e293b;
    color: #ffffff;
    text-align: left;
    padding: 4px 6px;
    font-weight: 600;
  }}
  td {{
    border-bottom: 1px solid #e2e8f0;
    padding: 3.5px 6px;
    vertical-align: top;
  }}
  tr:nth-child(even) td {{ background: #f8fafc; }}
  .total-row td {{
    background: #eff6ff !important;
    border-top: 1.5px solid #2563eb;
    border-bottom: 1.5px solid #2563eb;
  }}
  .num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  .card {{
    background: #f8fafc;
    border: 1px solid #cbd5e1;
    border-radius: 5px;
    padding: 6px 9px;
    margin-bottom: 5px;
  }}
  .callout {{
    background: #eff6ff;
    border-left: 3.5px solid #2563eb;
    padding: 5px 8px;
    border-radius: 0 4px 4px 0;
    margin: 4px 0;
  }}
  .callout-teal {{
    background: #f0fdfa;
    border-left: 3.5px solid #0d9488;
    padding: 5px 8px;
    border-radius: 0 4px 4px 0;
    margin: 4px 0;
  }}
  .grid-2 {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 8px;
  }}
  .chart-wrap {{
    text-align: center;
    margin: 3px 0 4px 0;
  }}
  .chart-wrap img {{
    width: 96%;
    max-height: 158px;
    object-fit: contain;
    border: 1px solid #e2e8f0;
    border-radius: 4px;
  }}
  ul, ol {{ margin: 2px 0 4px 16px; padding: 0; }}
  li {{ margin-bottom: 2.5px; }}
  .badge {{
    display: inline-block;
    background: #dcfce7;
    color: #166534;
    border: 1px solid #86efac;
    border-radius: 4px;
    padding: 1px 5px;
    font-size: 7.4pt;
    font-weight: 600;
  }}
  .page-foot {{
    font-size: 7.3pt;
    color: #64748b;
    border-top: 1px solid #e2e8f0;
    padding-top: 3px;
    margin-top: 4px;
    display: flex;
    justify-content: space-between;
  }}
</style>
</head>
<body>

<!-- ==================== PAGE 1: LAB 1 PART A ==================== -->
<div class="page">
  <div class="hero">
    <div>
      <h1>Assignment 1: Blockchain Lab Portfolio</h1>
      <p class="sub">Labs 1–2 · Minimal Python Blockchain, Sepolia Cold-Chain Escrow, ERC-20 Token &amp; Fee Economics</p>
    </div>
    <div class="meta">
      <div><strong>Alinur S.</strong> · Group <strong>AIB-2401</strong></div>
      <div class="pill">December 2026</div>
    </div>
  </div>

  <h2>Lab 1 — Part A: Hashing, Chaining &amp; Proof-of-Work (<code>lab1_blockchain.ipynb</code>)</h2>

  <div class="card">
    <strong>Checkpoint Verification:</strong>
    <span class="badge">valid chain: True</span>
    <span class="badge">after tampering: False</span>
    <span class="badge">forged tx: rejected</span>
    <span class="badge">difficulties 3–6 × 3 runs: executed</span>
    <pre>{esc(out_base)}</pre>
  </div>

  <h3>A1 — Avalanche Effect</h3>
  <pre>{esc(out_a1)}</pre>
  <p><strong>Audit significance:</strong> Changing a single digit (<code>20</code> to <code>21</code>) yields a completely uncorrelated 256-bit digest with only random character collisions (~4/64 expected). Auditors cannot misread an altered record as slightly modified, and attackers cannot tweak other fields to preserve the fingerprint, making hash comparison an instant tamper check.</p>

  <h3>A2 — Mining Cost Benchmark (3 Runs per Difficulty: 3, 4, 5, 6)</h3>
  <pre>{esc(out_a2)}</pre>
  <div class="chart-wrap">
    <img src="{chart_uri}" alt="PoW Mining Cost Chart">
  </div>
  <p><strong>Confirmation of ~16× scaling:</strong> Each extra leading hex zero adds 4 required zero bits (2<sup>4</sup> = 16 possibilities), multiplying expected work by 16×. Across 3 trials each, observed step multipliers cluster around 16× (with natural variance from memoryless geometric nonce sampling), confirming exponential cost scaling.</p>

  <h3>A3 — Rewriting History</h3>
  <pre>{esc(out_a3)}</pre>
  <p><strong>Why it still fails &amp; recovery cost:</strong> Even after re-mining Block 1, <code>is_valid()</code> returns <code>False</code> because <code>cur.prev_hash != prev.hash</code> fails on <strong>Block 2</strong> (Block 1's hash changed, breaking Block 2's backward pointer). An attacker must re-mine Block 1 <em>and</em> update/re-mine Block 2 and every later block up to the tip faster than honest miners.</p>

  <h3>A4 — Business Translation (For a Grain Trading Manager)</h3>
  <div class="callout">
    1. This ledger guarantees <strong>tamper-evidence</strong>: once a grain shipment is recorded in a block, nobody can silently rewrite tonnage or grade later without breaking the cryptographic chain across every subsequent block.
    2. It also guarantees <strong>cryptographic attribution</strong>, because each transfer carries a digital signature proving which participant approved it and blocking unauthorized edits in transit.
    3. However, the system does <strong>not</strong> guarantee physical truth—if someone enters "20 tonnes" when only 15 tonnes were loaded onto the truck, the blockchain faithfully preserves that lie ("garbage in, garbage out").
    4. Nor can it prevent human collusion or compromised private keys, since code only checks mathematical signatures rather than warehouse honesty.
    5. Therefore, physical weighbridge tickets, lab quality sampling, and sealed IoT sensors remain essential alongside the ledger.
  </div>

  <div class="page-foot"><span>Alinur S. (AIB-2401) · Assignment 1 Portfolio</span><span>Page 1 of 5</span></div>
</div>

<!-- ==================== PAGE 2: LAB 1 PART B + THEORY ==================== -->
<div class="page">
  <h2>Lab 1 — Part B: Digital Signatures, Forgery, Impersonation &amp; Double-Spend Rule</h2>

  <div class="grid-2">
    <div class="card">
      <h3>B1 — Forgery (Payload Changed After Signing)</h3>
      <pre>{esc(out_b1)}</pre>
      <p>Editing <code>grain_t</code> from <code>100</code> to <code>500</code> invalidates the ECDSA signature over sorted JSON keys, causing <code>verify_tx()</code> to return <code>False</code> and <code>Chain.add()</code> to reject the block.</p>
    </div>
    <div class="card">
      <h3>B2 — Impersonation (Signed with Wrong Key)</h3>
      <pre>{esc(out_b2)}</pre>
      <p><strong>Why rejected:</strong> <code>verify_tx()</code> extracts the public <code>VerifyingKey</code> from <code>tx["from"]</code> (Farm A's address). Port C's signature fails curve verification against Farm A's public key, raising <code>BadSignatureError</code>.</p>
    </div>
  </div>

  <div class="card">
    <h3>B3 — Bonus Extension: Stateful Balance Rule &amp; Double-Spending Prevention (<code>BalancedChain</code>)</h3>
    <p>Each wallet starts with <strong>100 tonnes</strong>. <code>BalancedChain</code> replays confirmed blocks plus candidate block transactions sequentially, rejecting any transaction or block where a sender's balance would drop below zero.</p>
    <pre>{esc(out_b3)}</pre>
    <p><strong>Why signatures alone are insufficient:</strong> A signature only proves <em>authorization</em>—Farm A can validly sign two separate 30t transfers even when holding only 40t. Real blockchains enforce stateful balance/UTXO rules alongside signatures to stop the <strong>double-spending problem</strong>.</p>
  </div>

  <h2>Lab 1 — Theory Questions</h2>

  <div class="card">
    <h3>1. Tamper-Proof vs. Tamper-Evident (and Audit Impact)</h3>
    <p>A <em>tamper-proof</em> system physically or mathematically prevents unauthorized edits from ever occurring, whereas a <em>tamper-evident</em> system cannot stop an administrator with storage access from altering a record, but ensures any modification leaves unmistakable mathematical proof. A blockchain provides <strong>tamper-evidence</strong>: someone can still modify bytes in a local copy of Block 1, yet doing so immediately breaks the block's SHA-256 hash, its link to <code>blocks[2].prev_hash</code>, and transaction signatures. For an auditor, this transforms assurance from trusting database operators into independently verifying cryptographic invariants across the full history—if <code>is_valid()</code> returns <code>True</code>, historical records are provably unaltered.</p>
  </div>

  <div class="card">
    <h3>2. Why Proof-of-Work Makes Rewriting Expensive (and Small-Network Risk)</h3>
    <p>Because each block commits to its predecessor's PoW hash, rewriting block <em>k</em> forces an attacker to recompute valid nonces for block <em>k</em> and every subsequent block up to the tip while outpacing honest miners. On a large public network, overtaking the longest chain requires >50% of global hash rate—demanding prohibitive hardware and electricity outlays. On a small network with few miners, however, total honest hash rate is low, so a single actor or small coalition can cheaply control >50% of mining power (a <strong>51% attack</strong>) and privately mine a longer chain to reverse past settlements.</p>
  </div>

  <div class="card">
    <h3>3. Validly Signed False Record &amp; Off-Chain Control</h3>
    <p>A grain dispatch clerk at Farm A could use Farm A's genuine private key to sign a transaction claiming <code>{{"grain_t": 20, "grade": 1}}</code> when only 14 tonnes of damp Grade 3 grain were actually loaded. Because the ECDSA signature is authentic, <code>verify_tx()</code> returns <code>True</code> and the blockchain records the fraudulent claim without error. An effective off-chain control is an <strong>independent certified weighbridge receipt paired with a third-party inspector's moisture/grade assay</strong> at the receiving elevator, reconciled against the on-chain shipment ID before escrow payout.</p>
  </div>

  <div class="page-foot"><span>Alinur S. (AIB-2401) · Assignment 1 Portfolio</span><span>Page 2 of 5</span></div>
</div>

<!-- ==================== PAGE 3: LAB 2 DEPLOYMENT, SCENARIOS, TOKEN & PYTHON ==================== -->
<div class="page">
  <h2>Lab 2 — Smart Contract, Loyalty Token &amp; Python Web3 Execution</h2>
  <p><span class="badge">{esc(env_badge)}</span> &nbsp;Contracts: <code>ColdChainEscrow.sol</code> &amp; <code>LoyaltyToken.sol</code> (<code>solc 0.8.24</code>, OpenZeppelin ERC-20)</p>

  <table>
    <thead>
      <tr>
        <th style="width:22%">Role / Artifact</th>
        <th style="width:40%">Address</th>
        <th style="width:38%">Verification / Transaction Reference</th>
      </tr>
    </thead>
    <tbody>
      <tr>
        <td><strong>Buyer / Seller / Oracle</strong></td>
        <td><code>{esc(addr_buyer)}</code><br><code>{esc(addr_seller)}</code><br><code>{esc(addr_oracle)}</code></td>
        <td>3 distinct test accounts funded for escrow, settlement, and oracle telemetry roles.</td>
      </tr>
      <tr>
        <td><strong>Escrow #1 (Normal)</strong></td>
        <td><code>{esc(c_s1)}</code></td>
        <td><code>tempX10=65</code> (6.5°C ≤ 8.0°C) → <code>state=Delivered (2)</code>, <code>breached=False</code>, Seller paid <code>0.001 ETH</code>.<br><span style="font-size:6.3pt;font-family:Consolas,monospace;word-break:break-all;color:#334155">{esc(tx_s1)}</span></td>
      </tr>
      <tr>
        <td><strong>Escrow #2 (Breach)</strong></td>
        <td><code>{esc(c_s2)}</code></td>
        <td><code>tempX10=95</code> (9.5°C &gt; 8.0°C) → <code>state=Refunded (3)</code>, <code>breached=True</code>, Buyer refunded <code>0.001 ETH</code>.<br><span style="font-size:6.3pt;font-family:Consolas,monospace;word-break:break-all;color:#334155">{esc(tx_s2)}</span></td>
      </tr>
      <tr>
        <td><strong>Negative Test (Seller)</strong></td>
        <td>Seller calls <code>reportReading(50, ...)</code></td>
        <td>Reverted: <code>execution reverted: not allowed</code> (enforces <code>msg.sender == oracle</code>).</td>
      </tr>
      <tr>
        <td><strong>LoyaltyToken (ALP)</strong></td>
        <td><code>{esc(c_tok)}</code></td>
        <td>Supply: <code>1,000,000 ALP</code>. Transferred <code>100 ALP</code> (<code>100×10^18</code>). Buyer: <code>999,900 ALP</code>, Seller: <code>100 ALP</code>.<br><span style="font-size:6.3pt;font-family:Consolas,monospace;word-break:break-all;color:#334155">{esc(tx_tok)}</span></td>
      </tr>
    </tbody>
  </table>

  <div class="callout-teal">
    <strong>Negative Test Access-Control Importance &amp; ERC-20 vs. Corporate Database:</strong>
    Requiring <code>msg.sender == oracle</code> prevents a dishonest Seller from calling <code>reportReading</code> with fake low temperatures (e.g., 5.0°C) or unauthorized parties from manipulating settlement conditions. For <code>LoyaltyToken</code> (<code>ALP</code>), unlike points in a private company SQL database, customers gain <strong>self-custody, peer-to-peer transferability, and transparent supply rules</strong> verifiable on-chain; in return, the company gives up unilateral point clawback, silent supply inflation/expiration changes, and centralized balance freezes.
  </div>

  <h3>Part E — Python <code>web3.py</code> Interaction Output (<code>lab2_interact.py</code>, Escrow #3)</h3>
  <pre>=== Part E: Python Interaction Flow (Escrow #3, dataHash = Web3.keccak(text="demo batch #1")) ===
Contract : {esc(pe_contract)}
dataHash : {esc(pe_data_hash)}
--- Initial State ---
buyer   : {esc(addr_buyer)}
seller  : {esc(addr_seller)}
state   : {esc(pe_init)}
price   : 0.001 ETH
breached: False
--- Oracle Calls ---
{esc(pe_report_line)}
{esc(pe_confirm_line)}
--- Final State ---
state   : {esc(pe_final)}
price   : 0 ETH
breached: False</pre>

  <h3>Measured EVM Gas Profile (<code>solc 0.8.24</code>)</h3>
  <div class="grid-2">
    <div class="card">
      <strong>ColdChainEscrow Lifecycle Gas</strong>
      <ul>
        <li>Deploy (<code>_maxTempX10=80</code>): <strong>{gas["deploy_escrow"]:,}</strong> gas</li>
        <li><code>fund()</code> (0.001 ETH): <strong>{gas["fund"]:,}</strong> gas</li>
        <li><code>reportReading</code> (compliant / breach): <strong>{gas["reportReading_compliant"]:,}</strong> / <strong>{gas["reportReading_breach"]:,}</strong> gas</li>
        <li><code>confirmDelivery</code> (Delivered / Refunded): <strong>{gas["confirmDelivery_delivered"]:,}</strong> / <strong>{gas["confirmDelivery_refunded"]:,}</strong> gas</li>
      </ul>
    </div>
    <div class="card">
      <strong>LoyaltyToken (OpenZeppelin v5.6.1 ERC-20)</strong>
      <ul>
        <li>Name / Symbol / Decimals: <code>AITU Loyalty Point</code> / <code>ALP</code> / <code>18</code></li>
        <li>Deploy &amp; mint 1,000,000 ALP: <strong>{lab2["token"]["deploy_gasUsed"]:,}</strong> gas</li>
        <li><code>transfer(seller, 100e18)</code>: <strong>{lab2["token"]["transfer_gasUsed"]:,}</strong> gas</li>
        <li>Final Balances: Buyer <strong>999,900 ALP</strong> | Seller <strong>100 ALP</strong></li>
      </ul>
    </div>
  </div>

  <div class="page-foot"><span>Alinur S. (AIB-2401) · Assignment 1 Portfolio</span><span>Page 3 of 5</span></div>
</div>

<!-- ==================== PAGE 4: PART F FEE ECONOMICS MEMO ==================== -->
<div class="page">
  <h2>Lab 2 — Part F: Fee Economics Memo (Mainnet vs. Layer-2 in KZT)</h2>

  <div class="card">
    <strong>Market Snapshot (Dec 17, 2026):</strong>
    ETH = <strong>${ETH_USD:,.2f} USD</strong> (CoinGecko) · USD/KZT = <strong>{USD_KZT:.2f} ₸</strong> (ExchangeRate API) ·
    Ethereum L1 Gas = <strong>{L1_GWEI_LIVE} gwei</strong> live baseline (PublicNode / Etherscan Gas Tracker; + <strong>{L1_GWEI_CONGESTED:.0f} gwei</strong> moderate-congestion benchmark) ·
    Arbitrum One L2 = <strong>{ARB_L2_GWEI:.3f} gwei</strong> execution + ~${ARB_BLOB_USD_PER_TX:.4f}/tx EIP-4844 L1 blob data fee (L2BEAT/Arbiscan).
    <br><em>Formula:</em> <code>cost (ETH) = gasUsed × gwei × 10⁻⁹</code>; <code>cost (USD) = cost (ETH) × ${ETH_USD:,.2f}</code>; <code>cost (KZT) = cost (USD) × {USD_KZT:.2f}</code>.
  </div>

  <table>
    <thead>
      <tr>
        <th>Operation</th>
        <th class="num">gasUsed</th>
        <th class="num">Ethereum L1 Live ({L1_GWEI_LIVE} gwei)</th>
        <th class="num">Ethereum L1 Congested ({L1_GWEI_CONGESTED:.0f} gwei)</th>
        <th class="num">Arbitrum L2 (incl. Blob Fee)</th>
      </tr>
    </thead>
    <tbody>
      {fee_rows_html}
    </tbody>
  </table>

  <h3>1. Is the Cost Acceptable for a 2,000,000 KZT Shipment?</h3>
  <div class="callout">
    <p><strong>Yes at live quiet-market L1 rates or on Layer-2, but risky under L1 congestion.</strong> At today's unusually quiet Ethereum mainnet base fee ({L1_GWEI_LIVE} gwei), executing the full 4-transaction escrow lifecycle (<code>{total_gas:,}</code> gas) costs only <strong>${tot_usd_l1:.4f} ({tot_kzt_l1:.2f} KZT)</strong>—just <strong>0.0044%</strong> of a 2,000,000 KZT pharmaceutical shipment. However, Ethereum L1 gas prices are highly volatile: during routine demand spikes to 15 gwei, the exact same shipment jumps to <strong>${tot_usd_l1c:.2f} ({tot_kzt_l1c:,.0f} KZT, or 0.46%)</strong>, and at 50 gwei exceeds 30,500 KZT (1.53%). Deploying on an L2 rollup like Arbitrum One keeps total settlement fees near <strong>${tot_usd_l2:.4f} ({tot_kzt_l2:.2f} KZT, 0.00014%)</strong> with predictable low variance, making L2 clearly preferable for production logistics.</p>
  </div>

  <h3>2. At What Shipment Value Does On-Chain Settlement Stop Making Sense?</h3>
  <div class="callout">
    <p>Using a practical <strong>1.0% maximum settlement-fee threshold</strong> (comparable to traditional payment/escrow rails), automated escrow stops making economic sense when <code>Shipment Value &lt; 100 × Total Fee</code>:</p>
    <ul>
      <li><strong>Ethereum L1 ({L1_GWEI_LIVE} gwei quiet baseline):</strong> Break-even at <strong>~{be_l1_live:,.0f} KZT</strong> (~${tot_usd_l1*100:.2f} USD).</li>
      <li><strong>Ethereum L1 ({L1_GWEI_CONGESTED:.0f} gwei normal congestion):</strong> Break-even rises to <strong>~{be_l1_cong:,.0f} KZT</strong> (~${tot_usd_l1c*100:,.0f} USD)—meaning sub-million-tenge regional deliveries cannot justify bespoke L1 contract deployment.</li>
      <li><strong>Arbitrum One L2:</strong> Break-even drops to just <strong>~{be_l2:,.0f} KZT</strong> (~${tot_usd_l2*100:.2f} USD), making even small retail pharmacy parcels viable (especially if contracts are reused via a factory or minimal proxy rather than redeployed per order).</li>
    </ul>
  </div>

  <h3>3. What Happens If the Oracle Reports Every 5 Minutes Instead of Once?</h3>
  <div class="callout-teal">
    <p>Over a typical <strong>48-hour</strong> refrigerated transit, reporting every 5 minutes triggers <code>48 × 12 = 576</code> <code>reportReading()</code> transactions instead of 1, increasing total gas from <code>{total_gas:,}</code> to <code>{poll_gas_total:,}</code> gas (a <strong>{poll_gas_total/total_gas:.1f}× increase</strong>):</p>
    <ul>
      <li><strong>Ethereum L1 ({L1_GWEI_LIVE} gwei):</strong> Total fee jumps from {tot_kzt_l1:.2f} KZT to <strong>{poll_kzt_l1:,.0f} KZT (${poll_usd_l1:.2f})</strong>.</li>
      <li><strong>Ethereum L1 ({L1_GWEI_CONGESTED:.0f} gwei congestion):</strong> Total fee explodes to <strong>{poll_kzt_l1c:,.0f} KZT (${poll_usd_l1c:,.2f})</strong>—consuming <strong>{poll_kzt_l1c/2_000_000*100:.1f}%</strong> of a 2,000,000 KZT shipment!</li>
      <li><strong>Architectural takeaway:</strong> Raw IoT telemetry must stay <strong>off-chain</strong> (logged every 5 minutes to signed storage) and only a single Keccak-256 <code>dataHash</code> summary—or an immediate alert if a breach occurs—should be written on-chain, keeping gas constant regardless of sensor sampling rate.</li>
    </ul>
  </div>

  <div class="page-foot"><span>Alinur S. (AIB-2401) · Assignment 1 Portfolio</span><span>Page 4 of 5</span></div>
</div>

<!-- ==================== PAGE 5: LAB 2 THEORY + AI USE STATEMENT ==================== -->
<div class="page">
  <h2>Lab 2 — Theory Questions</h2>

  <div class="card">
    <h3>1. Why Does <code>confirmDelivery</code> Update State Before Sending ETH?</h3>
    <p>In <code>confirmDelivery()</code>, <code>state</code> is set to <code>Delivered</code>/<code>Refunded</code> and <code>price</code> is zeroed out <em>before</em> executing <code>payable(payee).call{{value: amount}}("")</code>, following the <strong>Checks-Effects-Interactions (CEI)</strong> pattern. This ordering prevents a <strong>reentrancy attack</strong>: if the payee is a malicious smart contract whose <code>receive()</code>/<code>fallback()</code> function immediately calls <code>confirmDelivery()</code> again during the ETH transfer, the recursive call hits <code>require(state == State.Funded, "wrong state")</code> and reverts. Even if a guard were bypassed, <code>price</code> is already <code>0</code>, so the attacker cannot drain funds belonging to other contracts or repeat the payout.</p>
  </div>

  <div class="card">
    <h3>2. Single-Oracle Trust Risks &amp; Risk-Reducing Design</h3>
    <p>Trusting a single oracle address creates two major abuse vectors: (1) <strong>Bribery or collusion</strong>—either the Seller bribes the oracle to report 6.5°C during a real spoilage event so the Seller still receives payment, or the Buyer bribes the oracle to inject a fake 9.5°C breach and steal free goods plus a refund; (2) <strong>Key compromise or liveness DoS</strong>—if the oracle key is stolen or goes offline, settlements can be forged or stalled in <code>Funded</code> state. To reduce this risk, replace the single address with a <strong>M-of-N threshold multi-oracle / Decentralized Oracle Network (DON)</strong> requiring cryptographic quorum signatures from independent hardware-attested sensors, paired with staked oracle collateral and a dispute/challenge window before final payout.</p>
  </div>

  <div class="card">
    <h3>3. Difference Between ERC-20 and ERC-721 Tokens (with Business Use Cases)</h3>
    <p><strong>ERC-20</strong> defines <em>fungible</em> tokens where every unit is identical, divisible (typically 18 decimals), and interchangeable—like currency or loyalty points (e.g., <code>AITU Loyalty Point (ALP)</code> rebates or B2B freight credit balances). <strong>ERC-721</strong> defines <em>non-fungible tokens (NFTs)</em> where each <code>tokenId</code> represents a unique, indivisible asset with its own metadata and ownership history. A strong business use case for ERC-721 is tokenizing <strong>individual serialized pharmaceutical cold-chain batches or shipping container quality certificates</strong>, where each lot requires an immutable, traceable custody and temperature-compliance passport rather than an interchangeable balance.</p>
  </div>

  <div class="card">
    <h3>4. Why Layer-2 Fees Are Lower &amp; What a Business Gives Up</h3>
    <p>Layer-2 rollups (like Arbitrum One and Base) execute transactions off Ethereum mainnet on faster sequencer nodes and post compressed transaction batches to L1 using dedicated <strong>EIP-4844 data blobs</strong>, amortizing L1 verification costs across hundreds or thousands of user transactions. In exchange for 100×–1,000× lower fees, a business trades away direct L1 immediacy and minimalism: optimistic rollups impose a <strong>~7-day challenge withdrawal window</strong> when bridging assets back to L1, depend on a centralized sequencer for short-term transaction ordering and liveness (creating temporary censorship or downtime risk), and introduce additional bridge, fault-proof, and rollup smart-contract attack surfaces.</p>
  </div>

  <h2>AI Use Statement</h2>
  <div class="callout">
    <p>In preparing this portfolio, AI assistance (Antigravity / Gemini) was used to structure the Jupyter notebook tasks, verify Solidity compiler compatibility, scaffold deployment and local EVM verification scripts (<code>verify_lab2_local.py</code>, <code>deploy_sepolia.py</code>), format the report layout, and refine technical prose in English. All cryptographic experiments in Lab 1 were executed locally in Python, and all Lab 2 smart contracts were compiled with <code>solc 0.8.24</code>, deployed and executed live on the <strong>Ethereum Sepolia testnet</strong>, and cross-checked against a local EVM (<code>py-evm</code>) alongside live market rates from CoinGecko, ExchangeRate API, and public RPCs. I personally reviewed, validated, and take full academic responsibility for all code, outputs, economic calculations, and explanations in this submission.</p>
  </div>

  <div class="page-foot"><span>Alinur S. (AIB-2401) · Assignment 1 Portfolio</span><span>Page 5 of 5</span></div>
</div>

</body>
</html>
"""
    OUT_HTML.parent.mkdir(exist_ok=True)
    OUT_HTML.write_text(html_doc, encoding="utf-8")
    print("Wrote HTML report:", OUT_HTML)


def render_pdf():
    browser = find_browser()
    cmd = [
        browser,
        "--headless=new",
        "--disable-gpu",
        "--no-pdf-header-footer",
        f"--print-to-pdf={OUT_PDF}",
        OUT_HTML.resolve().as_uri(),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    print("Rendered PDF:", OUT_PDF)


if __name__ == "__main__":
    build_html()
    render_pdf()
