"""
blockchain_service.py
=====================
Web3 + IPFS service layer for the IoT Blockchain Django project.

Mirrors the pattern:
    api  = ipfsapi.Client(host='http://127.0.0.1', port=5001)
    web3 = Web3(HTTPProvider('http://127.0.0.1:9545'))
    contract loaded from SmartContract.json (Truffle build artifact)

Usage inside Django views:
    from .blockchain_service import BlockchainService
    svc = BlockchainService()
    if svc.is_connected():
        result = svc.store_iot_data(...)
    status = svc.get_status()
"""

import json
import os
import traceback
from pathlib import Path

# ── optional imports (graceful degradation if packages not installed) ──────────

# Import web3 core — this is the only check for WEB3_AVAILABLE
try:
    from web3 import Web3
    WEB3_AVAILABLE = True
except ImportError:
    WEB3_AVAILABLE = False

# Import PoA middleware — web3 v7 replaced geth_poa_middleware with
# ExtraDataToPOAMiddleware.  We try both and fall back to None gracefully.
_poa_middleware = None
if WEB3_AVAILABLE:
    try:
        # web3 v7+
        from web3.middleware import ExtraDataToPOAMiddleware as _poa_middleware
    except ImportError:
        try:
            # web3 v6
            from web3.middleware import geth_poa_middleware as _poa_middleware
        except ImportError:
            _poa_middleware = None

try:
    import ipfshttpclient                   # ipfshttpclient (modern) or ipfsapi (legacy)
    IPFS_AVAILABLE = True
    IPFS_LIB = "ipfshttpclient"
except ImportError:
    try:
        import ipfsapi as ipfshttpclient    # legacy alias
        IPFS_AVAILABLE = True
        IPFS_LIB = "ipfsapi"
    except ImportError:
        IPFS_AVAILABLE = False
        IPFS_LIB = None

# ── contract ABI ──────────────────────────────────────────────────────────────

# Inline ABI so the service never errors even if the JSON build file is absent
_INLINE_ABI = [
    {
        "inputs": [],
        "stateMutability": "nonpayable",
        "type": "constructor"
    },
    {
        "anonymous": False,
        "inputs": [
            {"indexed": True,  "internalType": "address", "name": "sender",    "type": "address"},
            {"indexed": False, "internalType": "string",  "name": "dataType",  "type": "string"},
            {"indexed": False, "internalType": "uint256", "name": "timestamp", "type": "uint256"}
        ],
        "name": "DataStored",
        "type": "event"
    },
    {
        "anonymous": False,
        "inputs": [
            {"indexed": True,  "internalType": "address", "name": "sender",    "type": "address"},
            {"indexed": False, "internalType": "string",  "name": "hash",      "type": "string"},
            {"indexed": False, "internalType": "uint256", "name": "timestamp", "type": "uint256"}
        ],
        "name": "DatasetHashStored",
        "type": "event"
    },
    {
        "inputs": [{"internalType": "string", "name": "c", "type": "string"}],
        "name": "setCertificate",
        "outputs": [],
        "stateMutability": "nonpayable",
        "type": "function"
    },
    {
        "inputs": [],
        "name": "getCertificate",
        "outputs": [{"internalType": "string", "name": "", "type": "string"}],
        "stateMutability": "view",
        "type": "function"
    },
    {
        "inputs": [{"internalType": "string", "name": "data", "type": "string"}],
        "name": "setIoTData",
        "outputs": [],
        "stateMutability": "nonpayable",
        "type": "function"
    },
    {
        "inputs": [],
        "name": "getIoTData",
        "outputs": [{"internalType": "string", "name": "", "type": "string"}],
        "stateMutability": "view",
        "type": "function"
    },
    {
        "inputs": [{"internalType": "string", "name": "hash", "type": "string"}],
        "name": "setDatasetHash",
        "outputs": [],
        "stateMutability": "nonpayable",
        "type": "function"
    },
    {
        "inputs": [],
        "name": "getDatasetHash",
        "outputs": [{"internalType": "string", "name": "", "type": "string"}],
        "stateMutability": "view",
        "type": "function"
    },
    {
        "inputs": [],
        "name": "iotData",
        "outputs": [{"internalType": "string", "name": "", "type": "string"}],
        "stateMutability": "view",
        "type": "function"
    },
    {
        "inputs": [],
        "name": "datasetHash",
        "outputs": [{"internalType": "string", "name": "", "type": "string"}],
        "stateMutability": "view",
        "type": "function"
    },
    {
        "inputs": [],
        "name": "owner",
        "outputs": [{"internalType": "address", "name": "", "type": "address"}],
        "stateMutability": "view",
        "type": "function"
    }
]

# ── BlockchainService ─────────────────────────────────────────────────────────

class BlockchainService:
    """
    Connects to the deployed SmartContract via Web3 + IPFS.

    Mirrors the hello-eth pattern:
        blockchain_address = 'http://127.0.0.1:9545'
        web3 = Web3(HTTPProvider(blockchain_address))
        contract = web3.eth.contract(address=..., abi=...)
        api  = ipfsapi.Client(host='http://127.0.0.1', port=5001)
    """

    # Default config — overridden by Django settings when initialised via get_service()
    DEFAULT_RPC_URL          = 'http://127.0.0.1:9545'
    DEFAULT_CONTRACT_ADDRESS = ''          # set after truffle migrate
    DEFAULT_IPFS_HOST        = 'http://127.0.0.1'
    DEFAULT_IPFS_PORT        = 5001

    def __init__(self,
                 rpc_url=None,
                 contract_address=None,
                 abi=None,
                 ipfs_host=None,
                 ipfs_port=None,
                 abi_json_path=None):

        self.rpc_url          = rpc_url or self.DEFAULT_RPC_URL
        self.contract_address = contract_address or self.DEFAULT_CONTRACT_ADDRESS
        self.ipfs_host        = ipfs_host or self.DEFAULT_IPFS_HOST
        self.ipfs_port        = ipfs_port or self.DEFAULT_IPFS_PORT

        self.web3     = None
        self.contract = None
        self.api      = None   # IPFS client
        self._error   = None
        self._account = None   # default sender account

        # Load ABI: prefer passed-in abi → JSON file → inline
        self._abi = abi or self._load_abi(abi_json_path) or _INLINE_ABI

        self._init_web3()
        self._init_ipfs()

    # ── private helpers ───────────────────────────────────────────────────────

    def _load_abi(self, path):
        """Load ABI from a Truffle build artifact JSON file (if it exists)."""
        if path and Path(path).exists():
            try:
                with open(path) as f:
                    data = json.load(f)
                return data.get('abi', _INLINE_ABI)
            except Exception:
                pass
        # Auto-detect SmartContract.json in hello-eth build folder
        candidates = [
            Path(__file__).resolve().parent.parent
                / 'hello-eth' / 'build' / 'contracts' / 'SmartContract.json',
            Path('hello-eth') / 'build' / 'contracts' / 'SmartContract.json',
        ]
        for p in candidates:
            if p.exists():
                try:
                    with open(p) as f:
                        data = json.load(f)
                    return data.get('abi', _INLINE_ABI)
                except Exception:
                    pass
        return None

    def _init_web3(self):
        """Initialise Web3 connection following the hello-eth getContract() pattern."""
        if not WEB3_AVAILABLE:
            self._error = "web3 package not installed. Run: pip install web3"
            return
        try:
            self.web3 = Web3(Web3.HTTPProvider(self.rpc_url))

            # Inject PoA middleware if available (needed for Truffle / Ganache chains)
            if _poa_middleware is not None:
                try:
                    self.web3.middleware_onion.inject(_poa_middleware, layer=0)
                except Exception:
                    pass

            if self.web3.is_connected():
                try:
                    accounts = self.web3.eth.accounts
                    self._account = accounts[0] if accounts else None
                    self.web3.eth.default_account = self._account
                except Exception:
                    self._account = None
                    self.web3.eth.default_account = None
            else:
                self._account = None
                self.web3.eth.default_account = None

            if self.web3.is_connected() and self.contract_address:
                self.contract = self.web3.eth.contract(
                    address=self.web3.to_checksum_address(self.contract_address),
                    abi=self._abi,
                )
        except Exception as exc:
            self._error = str(exc)

    def _init_ipfs(self):
        """Connect to IPFS daemon."""
        if not IPFS_AVAILABLE:
            return   # IPFS is optional; features still work without it
        try:
            # Bypass strict version checks for older daemons like 0.4.11
            import ipfshttpclient
            if hasattr(ipfshttpclient, 'client') and hasattr(ipfshttpclient.client, 'assert_version'):
                ipfshttpclient.client.assert_version = lambda *args, **kwargs: None

            if IPFS_LIB == "ipfshttpclient":
                self.api = ipfshttpclient.connect(
                    f'/ip4/{self.ipfs_host}/tcp/{self.ipfs_port}'
                )
            else:
                self.api = ipfshttpclient.Client(
                    host=self.ipfs_host, port=self.ipfs_port
                )
        except Exception as e:
            self.api = None   # IPFS offline is non-fatal

    # ── public interface ──────────────────────────────────────────────────────

    def is_connected(self):
        """Return True if Web3 is connected to an Ethereum node."""
        if not WEB3_AVAILABLE or self.web3 is None:
            return False
        try:
            return self.web3.is_connected()
        except Exception:
            return False

    def is_ipfs_connected(self):
        """Return True if IPFS daemon is reachable."""
        return self.api is not None

    def get_status(self):
        """
        Return a dict describing the current connection state.
        Always safe to call — never raises.
        """
        status = {
            'web3_available':     WEB3_AVAILABLE,
            'ipfs_available':     IPFS_AVAILABLE,
            'connected':          self.is_connected(),
            'ipfs_connected':     self.is_ipfs_connected(),
            'rpc_url':            self.rpc_url,
            'contract_address':   self.contract_address,
            'contract_loaded':    self.contract is not None,
            'error':              self._error,
            'block_number':       None,
            'account':            None,
        }
        if self.is_connected():
            try:
                status['block_number'] = self.web3.eth.block_number
                status['account']      = self.web3.eth.default_account
            except Exception:
                pass
        return status

    def store_iot_data(self, sensor_id, location, status, confidence, block_hash=''):
        """
        Encode IoT prediction as JSON and write to the smart contract via setIoTData().
        Also pins the payload to IPFS if available.

        Returns:
            dict with keys: success, tx_hash, ipfs_cid, error
        """
        payload = {
            'sensor_id':   sensor_id,
            'location':    location,
            'status':      status,
            'confidence':  confidence,
            'block_hash':  block_hash,
        }
        payload_json = json.dumps(payload)

        if not self.is_connected():
            return {
                'success':  False,
                'tx_hash':  None,
                'ipfs_cid': None,
                'error':    'Ethereum node not connected. Start truffle develop on port 9545.',
                'payload':  payload,
            }
        if self.contract is None:
            return {
                'success':  False,
                'tx_hash':  None,
                'ipfs_cid': None,
                'error':    'Contract not loaded. Deploy via "truffle migrate" and set CONTRACT_ADDRESS.',
                'payload':  payload,
            }

        try:
            tx_opts = {'gas': 300000}
            if self._account:
                tx_opts['from'] = self._account
            tx_hash = self.contract.functions.setIoTData(payload_json).transact(tx_opts)
            tx_hash_hex = tx_hash.hex()

            # Optional IPFS pin
            ipfs_cid = None
            if self.api is not None:
                try:
                    res = self.api.add_str(payload_json)
                    ipfs_cid = res if isinstance(res, str) else res.get('Hash')
                except Exception:
                    pass

            return {
                'success':  True,
                'tx_hash':  tx_hash_hex,
                'ipfs_cid': ipfs_cid,
                'error':    None,
                'payload':  payload,
            }
        except Exception as exc:
            return {
                'success':  False,
                'tx_hash':  None,
                'ipfs_cid': None,
                'error':    str(exc),
                'payload':  payload,
            }

    def store_dataset_hash(self, sha256_hex):
        """
        Store a dataset SHA-256 hash on-chain via setDatasetHash().

        Returns:
            dict with keys: success, tx_hash, error
        """
        if not self.is_connected():
            return {'success': False, 'tx_hash': None,
                    'error': 'Ethereum node not connected.'}
        if self.contract is None:
            return {'success': False, 'tx_hash': None,
                    'error': 'Contract not loaded.'}
        try:
            tx_opts = {'gas': 300000}
            if self._account:
                tx_opts['from'] = self._account
            tx_hash = self.contract.functions.setDatasetHash(sha256_hex).transact(tx_opts)
            return {'success': True, 'tx_hash': tx_hash.hex(), 'error': None}
        except Exception as exc:
            return {'success': False, 'tx_hash': None, 'error': str(exc)}

    def get_stored_iot_data(self):
        """
        Read the latest IoT payload stored on-chain via getIoTData().

        Returns:
            dict with keys: success, data (parsed dict or raw str), error
        """
        if not self.is_connected() or self.contract is None:
            return {'success': False, 'data': None,
                    'error': 'Not connected or contract not loaded.'}
        try:
            raw = self.contract.functions.getIoTData().call()
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                data = raw
            return {'success': True, 'data': data, 'error': None}
        except Exception as exc:
            return {'success': False, 'data': None, 'error': str(exc)}

    def get_stored_dataset_hash(self):
        """Read stored dataset hash from contract."""
        if not self.is_connected() or self.contract is None:
            return {'success': False, 'data': None,
                    'error': 'Not connected or contract not loaded.'}
        try:
            raw = self.contract.functions.getDatasetHash().call()
            return {'success': True, 'data': raw, 'error': None}
        except Exception as exc:
            return {'success': False, 'data': None, 'error': str(exc)}


# ── Module-level singleton (lazy, re-created on every call to allow hot-reload) ─

_service_instance = None

def reset_service():
    """Force re-initialisation of the singleton (e.g. after settings change)."""
    global _service_instance
    _service_instance = None

def get_service():
    """
    Return the module-level BlockchainService singleton.
    Reads config from Django settings if available.
    Pattern mirrors hello-eth's global getContract() initialisation.
    """
    global _service_instance
    if _service_instance is not None:
        return _service_instance

    kwargs = {}
    try:
        from django.conf import settings
        kwargs['rpc_url']          = getattr(settings, 'ETHEREUM_RPC_URL',          BlockchainService.DEFAULT_RPC_URL)
        kwargs['contract_address'] = getattr(settings, 'ETHEREUM_CONTRACT_ADDRESS', BlockchainService.DEFAULT_CONTRACT_ADDRESS)
        kwargs['ipfs_host']        = getattr(settings, 'IPFS_HOST',                 BlockchainService.DEFAULT_IPFS_HOST)
        kwargs['ipfs_port']        = getattr(settings, 'IPFS_PORT',                 BlockchainService.DEFAULT_IPFS_PORT)
        abi_path                   = getattr(settings, 'ETHEREUM_CONTRACT_ABI_PATH', None)
        if abi_path:
            kwargs['abi_json_path'] = abi_path
    except Exception:
        pass

    _service_instance = BlockchainService(**kwargs)
    return _service_instance
