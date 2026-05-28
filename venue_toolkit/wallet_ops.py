"""Proxy wallet utilities: balance, address derivation, gas estimation.

No specific bug being mitigated — this is just consolidated wallet handling
so each new bot doesn't redo the eth-account + web3 plumbing.

Port note: copytraderv1/src/copytrader/polymarket/wallet_rpc.py has the
production address-derivation + RPC code. Match its method signatures.
"""

from __future__ import annotations

from dataclasses import dataclass

from eth_account import Account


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
    return WalletInfo(
        eoa_address=derive_eoa_address(private_key),
        proxy_wallet=proxy_wallet,
    )
