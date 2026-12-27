from abc import ABC, abstractmethod
from typing import Any, Dict, List
from messages import ACLMessage
from bus import MessageBus


class Agent(ABC):
    """Базовый класс агента: состояние, знания, обработка сообщений."""

    def __init__(self, agent_id: str, bus: MessageBus):
        self.id = agent_id
        self.bus = bus
        self.state: str = "Idle"
        self.knowledge: Dict[str, Any] = {}
        self.inbox: List[ACLMessage] = []
        bus.register(agent_id, self.on_message)

    def send(self, performative: str, receiver: str, content: Dict[str, Any],
             conversation_id: str | None = None):
        msg = ACLMessage(performative=performative, sender=self.id,
                         receiver=receiver, content=content)
        if conversation_id:
            msg.conversation_id = conversation_id
        self.bus.send(msg)

    def on_message(self, msg: ACLMessage):
        self.inbox.append(msg)
        self.handle(msg)

    @abstractmethod
    def handle(self, msg: ACLMessage):
        ...


# ---------------------------------------------------------------- Coordinator
class CoordinatorAgent(Agent):
    """
    Диспетчер: принимает заказы, последовательно опрашивает
    WarehouseAgent -> PaymentAgent -> DeliveryAgent -> CustomerAgent.
    """

    def __init__(self, agent_id, bus, warehouse="warehouse",
                 payment="payment", delivery="delivery"):
        super().__init__(agent_id, bus)
        self.warehouse = warehouse
        self.payment = payment
        self.delivery = delivery
        self.orders: Dict[str, Dict[str, Any]] = {}
        self.pending: Dict[str, str] = {}   # conv_id -> этап

    def handle(self, msg: ACLMessage):
        if msg.performative == "request" and msg.content.get("action") == "create_order":
            order = msg.content["order"]
            oid = order["id"]
            self.orders[oid] = {"order": order, "stage": "warehouse",
                                "customer": msg.sender}
            self.state = "Dispatching"
            self.pending[msg.conversation_id] = oid
            self.send("request", self.warehouse,
                      {"action": "check_and_reserve",
                       "order_id": oid, "items": order["items"]},
                      conversation_id=msg.conversation_id)

        elif msg.performative == "inform":
            oid = self.pending.get(msg.conversation_id)
            if oid is None:
                return
            stage = self.orders[oid]["stage"]

            if stage == "warehouse":
                self.orders[oid]["stage"] = "payment"
                self.send("request", self.payment,
                          {"action": "authorize",
                           "order_id": oid,
                           "amount": self.orders[oid]["order"]["amount"]},
                          conversation_id=msg.conversation_id)

            elif stage == "payment":
                self.orders[oid]["stage"] = "delivery"
                self.send("request", self.delivery,
                          {"action": "assign_courier",
                           "order_id": oid,
                           "address": self.orders[oid]["order"]["address"]},
                          conversation_id=msg.conversation_id)

            elif stage == "delivery":
                self.orders[oid]["stage"] = "done"
                customer = self.orders[oid]["customer"]
                self.send("inform", customer,
                          {"action": "order_completed", "order_id": oid},
                          conversation_id=msg.conversation_id)
                self.state = "Idle"

        elif msg.performative == "failure":
            oid = self.pending.get(msg.conversation_id)
            if oid:
                self.orders[oid]["stage"] = "failed"
                customer = self.orders[oid]["customer"]
                self.send("inform", customer,
                          {"action": "order_failed", "order_id": oid,
                           "reason": msg.content.get("reason")},
                          conversation_id=msg.conversation_id)


# ---------------------------------------------------------------- Warehouse
class WarehouseAgent(Agent):
    """Склад: проверяет наличие и резервирует товар."""

    def __init__(self, agent_id, bus, stock: Dict[str, int]):
        super().__init__(agent_id, bus)
        self.stock = dict(stock)
        self.reserved: Dict[str, List[str]] = {}   # order_id -> [items]

    def handle(self, msg: ACLMessage):
        if msg.performative != "request":
            return
        if msg.content.get("action") == "check_and_reserve":
            oid = msg.content["order_id"]
            items = msg.content["items"]
            self.state = "Checking"

            # проверка
            need: Dict[str, int] = {}
            for it in items:
                need[it] = need.get(it, 0) + 1
            ok = all(self.stock.get(k, 0) >= v for k, v in need.items())

            if not ok:
                self.state = "Blocked"
                self.send("failure", msg.sender,
                          {"reason": "not_available", "order_id": oid},
                          conversation_id=msg.conversation_id)
                return

            for k, v in need.items():
                self.stock[k] -= v
            self.reserved[oid] = items
            self.state = "Reserved"
            self.send("inform", msg.sender,
                      {"reserved": True, "order_id": oid},
                      conversation_id=msg.conversation_id)


# ---------------------------------------------------------------- Payment
class PaymentAgent(Agent):
    """Платёжный шлюз (мок): авторизует платёж."""

    def __init__(self, agent_id, bus, decline_over: float = 1e9):
        super().__init__(agent_id, bus)
        self.decline_over = decline_over
        self.transactions: Dict[str, str] = {}

    def handle(self, msg: ACLMessage):
        if msg.performative != "request":
            return
        if msg.content.get("action") == "authorize":
            oid = msg.content["order_id"]
            amount = msg.content["amount"]
            self.state = "Processing"
            if amount > self.decline_over:
                self.transactions[oid] = "declined"
                self.state = "Failed"
                self.send("failure", msg.sender,
                          {"reason": "payment_declined", "order_id": oid},
                          conversation_id=msg.conversation_id)
                return
            self.transactions[oid] = "paid"
            self.state = "Done"
            self.send("inform", msg.sender,
                      {"paid": True, "order_id": oid},
                      conversation_id=msg.conversation_id)


# ---------------------------------------------------------------- Delivery
class DeliveryAgent(Agent):
    """Доставка: назначает курьера из реестра."""

    def __init__(self, agent_id, bus, couriers: List[str]):
        super().__init__(agent_id, bus)
        self.couriers = {c: "Free" for c in couriers}
        self.assignments: Dict[str, str] = {}

    def handle(self, msg: ACLMessage):
        if msg.performative != "request":
            return
        if msg.content.get("action") == "assign_courier":
            oid = msg.content["order_id"]
            free = [c for c, st in self.couriers.items() if st == "Free"]
            if not free:
                self.state = "Blocked"
                self.send("failure", msg.sender,
                          {"reason": "no_courier", "order_id": oid},
                          conversation_id=msg.conversation_id)
                return
            courier = free[0]
            self.couriers[courier] = "Assigned"
            self.assignments[oid] = courier
            self.state = "Assigned"
            self.send("inform", msg.sender,
                      {"assigned": courier, "order_id": oid},
                      conversation_id=msg.conversation_id)


# ---------------------------------------------------------------- Customer
class CustomerAgent(Agent):
    """Клиент: инициирует заказ и получает уведомления."""

    def __init__(self, agent_id, bus):
        super().__init__(agent_id, bus)
        self.notifications: List[Dict[str, Any]] = []

    def create_order(self, coordinator: str, order: Dict[str, Any]):
        self.send("request", coordinator,
                  {"action": "create_order", "order": order})

    def handle(self, msg: ACLMessage):
        if msg.performative == "inform":
            self.notifications.append(msg.content)
            self.state = "Notified"
            print(f"[CUSTOMER {self.id}] уведомление: {msg.content}")