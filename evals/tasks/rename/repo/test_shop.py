from shop.cart import Cart
from shop.pricing import compute_total
from shop.report import summary


def test_total():
    assert compute_total([(2, 3), (1, 1)]) == 7


def test_cart():
    c = Cart()
    c.add(5, 2)
    assert c.total() == 10


def test_summary():
    assert summary({"a": [(1, 2)]}) == {"a": 2}
