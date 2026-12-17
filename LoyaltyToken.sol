// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import "@openzeppelin/contracts/token/ERC20/ERC20.sol";

/// @title LoyaltyToken
/// @notice Simple ERC-20 loyalty token: the deployer receives the whole supply
/// and distributes tokens to ecosystem participants.
contract LoyaltyToken is ERC20 {
    constructor() ERC20("AITU Loyalty Point", "ALP") {
        _mint(msg.sender, 1_000_000 * 10 ** decimals());
    }
}
