from shop import pricing


def summary(orders):
    return {name: pricing.compute_total(items) for name, items in orders.items()}
