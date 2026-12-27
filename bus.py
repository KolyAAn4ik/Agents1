from collections import defaultdict, deque
from typing import Callable, Deque, Dict, List
from messages import ACLMessage


class MessageBus:
    """Асинхронная шина сообщений с логированием трасс."""

    def __init__(self):
        self._queues: Dict[str, Deque[ACLMessage]] = defaultdict(deque)
        self._agents: Dict[str, Callable[[ACLMessage], None]] = {}
        self.trace: List[ACLMessage] = []

    def register(self, agent_id: str, handler: Callable[[ACLMessage], None]):
        self._agents[agent_id] = handler

    def send(self, msg: ACLMessage):
        """Положить сообщение в очередь получателя и залогировать."""
        self.trace.append(msg)
        self._queues[msg.receiver].append(msg)

    def dispatch(self):
        """Доставить все сообщения получателям (синхронный шаг)."""
        delivered = 0
        while True:
            non_empty = [aid for aid, q in self._queues.items() if q]
            if not non_empty:
                break
            for aid in non_empty:
                q = self._queues[aid]
                while q:
                    msg = q.popleft()
                    handler = self._agents.get(aid)
                    if handler is None:
                        print(f"[BUS] Нет агента {aid}, сообщение потеряно: {msg}")
                        continue
                    handler(msg)
                    delivered += 1
        return delivered

    def stats(self):
        from collections import Counter
        c = Counter((m.sender, m.receiver, m.performative) for m in self.trace)
        return {
            "total": len(self.trace),
            "by_pair": dict(c),
        }