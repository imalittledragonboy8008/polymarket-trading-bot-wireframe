"""Proxy wallet utilities: balance, address derivation, gas estimation.

No specific bug being mitigated — this is just consolidated wallet handling
so each new bot doesn't redo the eth-account + web3 plumbing.

v0.1 scope: address derivation is implemented. `balance()` and
`estimate_gas()` are stubs that raise NotImplementedError so generated bots
that wire them up by accident fail loud rather than silently misreporting.

Port note: copytraderv1/src/copytrader/polymarket/wallet_rpc.py has the
production address-derivation + RPC code. Match its method signatures.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from eth_account import Account


_ETH_ADDRESS_RE = re.compile(r"0x[0-9a-fA-F]{40}")


def _validate_eth_address(addr: str) -> None:
    """Raise ValueError if `addr` is not a syntactically valid 0x-EOA.

    v0.1 deliberately skips EIP-55 checksum validation to avoid pulling
    in `eth_utils` for a wireframe — a regex check catches the common
    truncation/typo failure modes.
    """
    if not isinstance(addr, str) or not _ETH_ADDRESS_RE.fullmatch(addr):
        raise ValueError(
            f"invalid eth address: {addr!r} "
            f"(expected 0x-prefixed 40-hex-char string)"
        )


@dataclass(frozen=True)
class WalletInfo:
    eoa_address: str
    proxy_wallet: str


def derive_eoa_address(private_key: str) -> str:
    """Return the EOA address (0x...) for the given private key."""
    if not private_key:
        raise ValueError("private_key is empty")
    acct = Account.from_key(private_key)
    return acct.address


def wallet_info(private_key: str, proxy_wallet: str) -> WalletInfo:
    _validate_eth_address(proxy_wallet)
    return WalletInfo(
        eoa_address=derive_eoa_address(private_key),
        proxy_wallet=proxy_wallet,
    )


def balance(proxy_wallet: str, rpc_url: str) -> int:  # pragma: no cover
    """Return the on-chain USDC balance for `proxy_wallet`.

    NOT IMPLEMENTED in v0.1 — port from copytraderv1/wallet_rpc.py before
    generated bots can rely on it. Raises NotImplementedError so any caller
    fails loud rather than silently getting zero.
    """
    _validate_eth_address(proxy_wallet)
    raise NotImplementedError(
        "wallet_ops.balance not implemented — port from "
        "copytraderv1/src/copytrader/polymarket/wallet_rpc.py"
    )


def estimate_gas(  # pragma: no cover
    proxy_wallet: str,
    to: str,
    data: bytes,
    rpc_url: str,
) -> int:
    """Estimate gas for a tx from `proxy_wallet`.

    NOT IMPLEMENTED in v0.1 — port from copytraderv1/wallet_rpc.py before
    generated bots can rely on it. Raises NotImplementedError so any caller
    fails loud rather than silently getting zero.
    """
    _validate_eth_address(proxy_wallet)
    _validate_eth_address(to)
    raise NotImplementedError(
        "wallet_ops.estimate_gas not implemented — port from "
        "copytraderv1/src/copytrader/polymarket/wallet_rpc.py"
    )
