"""
Market router: discovers ALL possible conversion paths,
provides market overview, arbitrage detection, and smart suggestions.
"""
from collections import deque
from typing import List, Dict, Optional
from datetime import datetime
from sqlalchemy import select, and_, or_
from database import (
    AsyncSessionLocal, ConversionRateDB, ServiceProviderDB,
    UserProviderTierDB, UserDB,
)
from dataclasses import dataclass

@dataclass
class MarketEdge:
    from_currency: str
    to_currency: str
    provider: str
    provider_code: str
    rate: float
    fee_percent: float
    effective_fee_percent: float
    min_amount: float
    max_amount: float
    priority: int
    user_discount: float = 0.0

@dataclass
class ConversionPath:
    edges: List[MarketEdge]
    total_effective_amount: float
    total_fee_amount: float
    total_fee_percent: float
    providers: List[str]
    hops: int
    path_description: str
    is_direct: bool
    arbitrage_opportunity: bool = False

class MarketRouter:
    def __init__(self):
        self._market_graph = {}
        self._reverse_graph = {}
        self._all_currencies = set()
        self._cache_timestamp = None
        self._cache_ttl = 30

    async def _load_market_data(self, force: bool = False):
        now = datetime.utcnow()
        if not force and self._cache_timestamp and (now - self._cache_timestamp).seconds < self._cache_ttl:
            return
        async with AsyncSessionLocal() as session:
            result = await session.execute(
                select(
                    ConversionRateDB,
                    ServiceProviderDB.name,
                    ServiceProviderDB.code,
                ).join(
                    ServiceProviderDB,
                    ConversionRateDB.provider_id == ServiceProviderDB.id,
                ).where(
                    and_(
                        ConversionRateDB.is_active == True,
                        ServiceProviderDB.is_active == True,
                        ConversionRateDB.valid_from <= now,
                        or_(
                            ConversionRateDB.valid_until.is_(None),
                            ConversionRateDB.valid_until > now,
                        ),
                    )
                )
            )
            self._market_graph.clear()
            self._reverse_graph.clear()
            self._all_currencies.clear()
            for row in result.all():
                rate = row[0]
                name, code = row[1], row[2]
                edge = MarketEdge(
                    from_currency=rate.from_currency,
                    to_currency=rate.to_currency,
                    provider=name,
                    provider_code=code,
                    rate=rate.rate,
                    fee_percent=rate.fee_percent,
                    effective_fee_percent=rate.fee_percent,
                    min_amount=rate.min_amount,
                    max_amount=rate.max_amount,
                    priority=rate.priority,
                )
                self._market_graph.setdefault(rate.from_currency, {}).setdefault(rate.to_currency, []).append(edge)
                self._reverse_graph.setdefault(rate.to_currency, {}).setdefault(rate.from_currency, []).append(edge)
                self._all_currencies.update([rate.from_currency, rate.to_currency])
            # sort by priority desc
            for f in self._market_graph:
                for t in self._market_graph[f]:
                    self._market_graph[f][t].sort(key=lambda e: e.priority, reverse=True)
            self._cache_timestamp = now

    async def _get_user_discounts(self, user_role: str) -> Dict[int, float]:
        async with AsyncSessionLocal() as session:
            result = await session.execute(
                select(UserProviderTierDB).where(
                    UserProviderTierDB.user_role == user_role,
                    UserProviderTierDB.is_active == True,
                )
            )
            return {tier.provider_id: tier.discount_percent for tier in result.scalars().all()}

    async def _get_provider_id(self, code: str) -> Optional[int]:
        async with AsyncSessionLocal() as session:
            result = await session.execute(
                select(ServiceProviderDB.id).where(ServiceProviderDB.code == code)
            )
            row = result.scalar_one_or_none()
            return row

    async def find_all_paths(
        self,
        from_currency: str,
        to_currency: str,
        amount: float,
        user_role: str = "user",
        max_hops: int = 3,
        include_arbitrage: bool = False,
    ) -> List[ConversionPath]:
        await self._load_market_data()
        if from_currency not in self._market_graph:
            return []
        discounts = await self._get_user_discounts(user_role)
        all_paths = []
        seen = set()
        queue = deque()
        queue.append((from_currency, [], amount, {from_currency}))
        while queue:
            cur, path, amt, visited = queue.popleft()
            if cur == to_currency and path:
                total_fee = sum(
                    amt * (e.effective_fee_percent / 100) for e in path
                )
                desc = " → ".join(
                    f"{e.from_currency}→{e.to_currency} via {e.provider}" for e in path
                )
                key = tuple(e.provider_code for e in path)
                if key not in seen:
                    seen.add(key)
                    all_paths.append(ConversionPath(
                        edges=path.copy(),
                        total_effective_amount=round(amt, 2),
                        total_fee_amount=round(total_fee, 2),
                        total_fee_percent=round((total_fee / amount) * 100, 2),
                        providers=[e.provider for e in path],
                        hops=len(path),
                        path_description=desc,
                        is_direct=len(path) == 1,
                    ))
            if len(path) >= max_hops:
                continue
            if cur in self._market_graph:
                for nxt, edges in self._market_graph[cur].items():
                    if nxt in visited and not include_arbitrage:
                        continue
                    for edge in edges:
                        pid = await self._get_provider_id(edge.provider_code)
                        discount = discounts.get(pid, 0)
                        eff_fee = edge.fee_percent * (1 - discount / 100)
                        new_amt = amt * edge.rate * (1 - eff_fee / 100)
                        if new_amt < edge.min_amount or new_amt > edge.max_amount:
                            continue
                        new_edge = MarketEdge(
                            from_currency=edge.from_currency,
                            to_currency=edge.to_currency,
                            provider=edge.provider,
                            provider_code=edge.provider_code,
                            rate=edge.rate,
                            fee_percent=edge.fee_percent,
                            effective_fee_percent=eff_fee,
                            min_amount=edge.min_amount,
                            max_amount=edge.max_amount,
                            priority=edge.priority,
                            user_discount=discount,
                        )
                        new_vis = visited.copy()
                        new_vis.add(nxt)
                        queue.append((nxt, path + [new_edge], new_amt, new_vis))
        all_paths.sort(key=lambda x: x.total_effective_amount, reverse=True)
        # Detect arbitrage
        if include_arbitrage and len(all_paths) > 1:
            best_direct = next((p for p in all_paths if p.is_direct), None)
            if best_direct:
                for p in all_paths:
                    if not p.is_direct and p.total_effective_amount > best_direct.total_effective_amount * 1.01:
                        p.arbitrage_opportunity = True
        return all_paths

    async def get_market_overview(self) -> Dict:
        await self._load_market_data()
        overview = {
            "currencies": sorted(list(self._all_currencies)),
            "total_pairs": 0,
            "total_providers": len({e.provider_code for f in self._market_graph for t in self._market_graph[f] for e in self._market_graph[f][t]}),
            "most_liquid_pairs": [],
            "best_rates": {},
            "arbitrage_indicators": [],
        }
        pair_vol = {}
        for f in self._market_graph:
            for t in self._market_graph[f]:
                overview["total_pairs"] += 1
                edges = self._market_graph[f][t]
                pair_key = f"{f}/{t}"
                pair_vol[pair_key] = {
                    "providers": len(edges),
                    "avg_rate": sum(e.rate for e in edges) / len(edges),
                    "min_fee": min(e.fee_percent for e in edges),
                }
        overview["most_liquid_pairs"] = sorted(
            [{"pair": k, **v} for k, v in pair_vol.items()],
            key=lambda x: x["providers"], reverse=True
        )[:5]
        for f, t, _ in [("USD","EUR"), ("USD","USDT"), ("EUR","USD"), ("USDT","PHP")]:
            if f in self._market_graph and t in self._market_graph[f]:
                best = max(self._market_graph[f][t], key=lambda e: e.rate * (1 - e.fee_percent/100))
                overview["best_rates"][f"{f}/{t}"] = {
                    "provider": best.provider, "rate": best.rate,
                    "fee": best.fee_percent,
                    "effective_rate": round(best.rate * (1 - best.fee_percent/100), 4)
                }
        for c1 in self._all_currencies:
            for c2 in self._all_currencies:
                if c1 != c2 and c1 in self._market_graph and c2 in self._market_graph.get(c1, {}):
                    for c3 in self._all_currencies:
                        if c3 not in (c1, c2) and c2 in self._market_graph and c3 in self._market_graph.get(c2, {}):
                            if c1 in self._market_graph.get(c3, {}):
                                overview["arbitrage_indicators"].append(f"{c1}→{c2}→{c3}→{c1}")
        return overview

    async def smart_route_suggestion(self, from_currency, to_currency, amount, user_role="user") -> Dict:
        paths = await self.find_all_paths(from_currency, to_currency, amount, user_role)
        if not paths:
            return {"available": False, "message": f"No route from {from_currency} to {to_currency}"}
        direct = [p for p in paths if p.is_direct]
        best = paths[0]
        suggestion = {
            "available": True,
            "recommended": {
                "path": best.path_description,
                "effective_amount": best.total_effective_amount,
                "fee_percent": best.total_fee_percent,
                "providers": best.providers,
                "hops": best.hops,
            },
            "alternatives": [
                {"path": p.path_description, "effective_amount": p.total_effective_amount, "fee": p.total_fee_percent, "hops": p.hops}
                for p in paths[1:5]
            ]
        }
        if direct:
            direct_best = direct[0]
            if best.total_effective_amount > direct_best.total_effective_amount * 1.01:
                suggestion["market_insight"] = f"Multi‑hop route gives you {best.total_effective_amount - direct_best.total_effective_amount:.2f} more than direct!"
        return suggestion

market_router = MarketRouter()