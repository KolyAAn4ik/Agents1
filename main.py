from bus import MessageBus
from agents import (CoordinatorAgent, WarehouseAgent, PaymentAgent,
                    DeliveryAgent, CustomerAgent)


def build_system():
    bus = MessageBus()

    warehouse = WarehouseAgent("warehouse", bus,
                               stock={"book": 2, "pen": 5, "laptop": 1})
    payment = PaymentAgent("payment", bus, decline_over=100000)
    delivery = DeliveryAgent("delivery", bus, couriers=["c1", "c2"])
    coordinator = CoordinatorAgent("coordinator", bus)
    customer = CustomerAgent("customer", bus)

    return bus, {"warehouse": warehouse, "payment": payment,
                 "delivery": delivery, "coordinator": coordinator,
                 "customer": customer}


def demo_basic():
    print("=" * 60)
    print("СЦЕНАРИЙ 1: успешная обработка двух заказов")
    print("=" * 60)
    bus, agents = build_system()
    customer = agents["customer"]

    customer.create_order("coordinator", {
        "id": "o1", "items": ["book", "pen"], "amount": 1500,
        "address": "ул. Ленина, 1", "priority": 1,
    })
    customer.create_order("coordinator", {
        "id": "o2", "items": ["laptop"], "amount": 70000,
        "address": "ул. Пушкина, 2", "priority": 2,
    })

    bus.dispatch()
    print("\nОстатки на складе:", agents["warehouse"].stock)
    print("Курьеры:", agents["delivery"].couriers)
    print("Платежи:", agents["payment"].transactions)
    print("Уведомления клиента:", customer.notifications)
    print("Статистика шины:", bus.stats()["total"], "сообщений")
    return bus, agents


def demo_conflict():
    print("\n" + "=" * 60)
    print("СЦЕНАРИЙ 2: конфликт за последний экземпляр товара")
    print("=" * 60)
    bus, agents = build_system()
    customer = agents["customer"]

    # laptop один — два заказа претендуют на него
    customer.create_order("coordinator", {
        "id": "o3", "items": ["laptop"], "amount": 70000,
        "address": "ул. Ленина, 3", "priority": 1,
    })
    customer.create_order("coordinator", {
        "id": "o4", "items": ["laptop"], "amount": 70000,
        "address": "ул. Ленина, 4", "priority": 1,
    })

    bus.dispatch()
    print("Остатки:", agents["warehouse"].stock)
    print("Уведомления:", customer.notifications)
    return bus, agents


def demo_no_courier():
    print("\n" + "=" * 60)
    print("СЦЕНАРИЙ 3: нехватка курьеров")
    print("=" * 60)
    bus, agents = build_system()
    # оставим одного курьера
    agents["delivery"].couriers = {"c1": "Free"}
    customer = agents["customer"]

    customer.create_order("coordinator", {
        "id": "o5", "items": ["pen"], "amount": 50,
        "address": "ул. Ленина, 5", "priority": 1,
    })
    customer.create_order("coordinator", {
        "id": "o6", "items": ["pen"], "amount": 50,
        "address": "ул. Ленина, 6", "priority": 1,
    })
    bus.dispatch()
    print("Курьеры:", agents["delivery"].couriers)
    print("Уведомления:", customer.notifications)


if __name__ == "__main__":
    demo_basic()
    demo_conflict()
    demo_no_courier()