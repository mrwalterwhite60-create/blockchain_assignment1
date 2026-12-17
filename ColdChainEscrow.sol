// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/// @title ColdChainEscrow
/// @notice Payment-on-delivery escrow for a refrigerated shipment.
/// @dev Temperatures are stored x10 because Solidity has no decimals (8.0 C = 80).
contract ColdChainEscrow {
    enum State {
        Created,
        Funded,
        Delivered,
        Refunded
    }

    address public immutable buyer;
    address public immutable seller;
    address public immutable oracle;
    int256 public immutable maxTempX10;
    uint256 public price;
    bool public breached;
    State public state;

    event Funded(uint256 amount);
    event Reading(int256 tempX10, bytes32 dataHash);
    event Settled(State outcome, uint256 amount);

    /// @param _seller Recipient paid upon compliant delivery.
    /// @param _oracle Authorized sensor/oracle address reporting readings.
    /// @param _maxTempX10 Maximum allowed temperature multiplied by 10.
    constructor(address _seller, address _oracle, int256 _maxTempX10) {
        buyer = msg.sender;
        seller = _seller;
        oracle = _oracle;
        maxTempX10 = _maxTempX10;
    }

    /// @notice Buyer locks shipment payment into escrow.
    function fund() external payable {
        require(msg.sender == buyer && state == State.Created, "not allowed");
        require(msg.value > 0, "no value");
        price = msg.value;
        state = State.Funded;
        emit Funded(msg.value);
    }

    /// @notice Oracle submits an off-chain sensor batch reading and hash.
    /// @param tempX10 Temperature reading scaled by 10 (e.g., 6.5 C = 65).
    /// @param dataHash Keccak-256 fingerprint of the off-chain sensor data batch.
    function reportReading(int256 tempX10, bytes32 dataHash) external {
        require(msg.sender == oracle && state == State.Funded, "not allowed");
        if (tempX10 > maxTempX10) breached = true;
        emit Reading(tempX10, dataHash);
    }

    /// @notice Finalize escrow and transfer funds to seller (if compliant) or buyer (if breached).
    function confirmDelivery() external {
        require(msg.sender == buyer || msg.sender == oracle, "not allowed");
        require(state == State.Funded, "wrong state");
        address payee = breached ? buyer : seller;
        state = breached ? State.Refunded : State.Delivered; // effects before interaction
        uint256 amount = price;
        price = 0;
        (bool ok, ) = payable(payee).call{value: amount}("");
        require(ok, "transfer failed");
        emit Settled(state, amount);
    }
}
