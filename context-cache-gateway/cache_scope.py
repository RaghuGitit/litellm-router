from __future__ import annotations

from dataclasses import dataclass

from identity import TrustedIdentity


@dataclass(frozen=True)
class TrustedCacheScope:
    user_id: str

    @property
    def scope_kind(self) -> str:
        return "USER"

    @property
    def scope_value(self) -> str:
        return self.user_id


def trusted_cache_scope(identity: TrustedIdentity) -> TrustedCacheScope | None:
    if identity.user_id:
        return TrustedCacheScope(user_id=identity.user_id)
    return None
