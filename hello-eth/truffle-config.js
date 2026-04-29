/**
 * Truffle configuration for hello-eth IoT Blockchain project.
 * Connect to Truffle's built-in develop blockchain on port 9545
 * OR to a running Ganache instance on port 8545.
 *
 * Usage:
 *   truffle develop          → starts built-in blockchain on port 9545
 *   truffle migrate          → deploys contracts
 *   truffle migrate --reset  → redeploys from scratch
 */

module.exports = {
  networks: {
    // Truffle built-in development blockchain (port 9545)
    development: {
      host: "127.0.0.1",
      port: 9545,
      network_id: "*",
    },
    // Ganache GUI / ganache-cli (port 8545)
    ganache: {
      host: "127.0.0.1",
      port: 8545,
      network_id: "*",
    },
  },

  mocha: {
    timeout: 100000,
  },

  compilers: {
    solc: {
      version: "0.8.11",
    },
  },
};
