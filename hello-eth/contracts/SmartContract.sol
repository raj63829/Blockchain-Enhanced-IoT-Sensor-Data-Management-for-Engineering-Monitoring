// SPDX-License-Identifier: MIT
pragma solidity >=0.8.11 <=0.8.11;

/**
 * IoT Blockchain Smart Contract
 * Stores IoT sensor prediction records and dataset hashes on Ethereum.
 * Compatible with hello-eth Truffle project + Django IoT monitoring app.
 */
contract SmartContract {

    // ── Storage ───────────────────────────────────────────────────────────────

    // IoT data payload (JSON-encoded sensor reading + prediction)
    string public iotData;

    // Dataset integrity hash (SHA-256 of CSV file)
    string public datasetHash;

    // Contract owner
    address public owner;

    // ── Events ────────────────────────────────────────────────────────────────

    event DataStored(address indexed sender, string dataType, uint256 timestamp);
    event DatasetHashStored(address indexed sender, string hash, uint256 timestamp);

    // ── Constructor ───────────────────────────────────────────────────────────

    constructor() {
        owner = msg.sender;
        iotData = "";
        datasetHash = "";
    }

    // ── IoT Sensor Data ───────────────────────────────────────────────────────

    /**
     * Store IoT sensor prediction data as JSON string.
     * @param data JSON-encoded object with sensor_id, location, status, confidence, block_hash
     */
    function setIoTData(string memory data) public {
        iotData = data;
        emit DataStored(msg.sender, "iot_prediction", block.timestamp);
    }

    /**
     * Get the latest stored IoT prediction JSON.
     */
    function getIoTData() public view returns (string memory) {
        return iotData;
    }

    // ── Dataset Integrity ─────────────────────────────────────────────────────

    /**
     * Store the SHA-256 hash of the dataset CSV for provenance verification.
     * @param hash Hex-encoded SHA-256 digest of the dataset file
     */
    function setDatasetHash(string memory hash) public {
        datasetHash = hash;
        emit DatasetHashStored(msg.sender, hash, block.timestamp);
    }

    /**
     * Get the stored dataset hash.
     */
    function getDatasetHash() public view returns (string memory) {
        return datasetHash;
    }

    // ── Backward-Compatible Aliases (certificates API) ────────────────────────

    /**
     * @dev Alias kept for backward compatibility with original hello-eth certificate API.
     */
    function setCertificate(string memory c) public {
        iotData = c;
        emit DataStored(msg.sender, "certificate", block.timestamp);
    }

    function getCertificate() public view returns (string memory) {
        return iotData;
    }
}
